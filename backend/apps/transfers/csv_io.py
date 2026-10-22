"""CSV import parsing/validation and safe CSV export.

Import policy: **atomic**. All rows are validated before anything is written.
If any row fails, nothing is imported and the job reports each error with its
1-based row number (the header is row 1, so the first data row is row 2).
"""

from __future__ import annotations

import csv
import datetime as dt
import decimal
import io
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction
from django.db.models.functions import Lower, Upper
from django.utils import timezone

from apps.assets.models import Asset, AssetStatus, Category
from apps.audit import service as audit

COLUMNS = [
    "inventory_tag",
    "name",
    "category",
    "manufacturer",
    "model_number",
    "serial_number",
    "building",
    "room",
    "purchase_date",
    "purchase_cost",
    "warranty_expires",
    "is_loanable",
    "description",
    "notes",
]
REQUIRED = {"inventory_tag", "name", "category"}
MAX_LENGTHS = {
    "inventory_tag": 40,
    "name": 160,
    "manufacturer": 120,
    "model_number": 120,
    "serial_number": 120,
    "building": 120,
    "room": 60,
}
TRUE = {"true", "yes", "1", "y"}
FALSE = {"false", "no", "0", "n", ""}

EXAMPLE_ROW = {
    "inventory_tag": "IT-LAP-0001",
    "name": "Dell Latitude 7440",
    "category": "Laptop",
    "manufacturer": "Dell",
    "model_number": "Latitude 7440",
    "serial_number": "SN-EXAMPLE-001",
    "building": "Engineering Hall",
    "room": "B-104",
    "purchase_date": "2025-09-01",
    "purchase_cost": "1249.00",
    "warranty_expires": "2028-09-01",
    "is_loanable": "true",
    "description": "14-inch laptop for lending desk",
    "notes": "",
}

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


class ImportFileError(Exception):
    """The file itself is unusable (encoding, size, header)."""


@dataclass
class ValidationResult:
    rows: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)

    def add(self, row: int, column: str, message: str) -> None:
        self.errors.append({"row": row, "column": column, "message": message})


def sanitize_cell(value) -> str:
    """Neutralize spreadsheet formula injection (CWE-1236)."""
    text = "" if value is None else str(value)
    if text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def template_csv() -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS)
    writer.writeheader()
    writer.writerow(EXAMPLE_ROW)
    return buf.getvalue()


def decode(raw: bytes) -> str:
    if len(raw) > settings.CAH_IMPORT_MAX_BYTES:
        raise ImportFileError(f"The file is larger than {settings.CAH_IMPORT_MAX_BYTES // 1024} KB.")
    if b"\x00" in raw[:4096]:
        raise ImportFileError("The file does not look like a text CSV file.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportFileError("The file must be UTF-8 encoded.") from exc


def read_rows(text: str) -> list[dict[str, str]]:
    try:
        reader = csv.DictReader(io.StringIO(text, newline=""))
        header = [h.strip().lower() for h in (reader.fieldnames or [])]
    except csv.Error as exc:
        raise ImportFileError(f"The CSV could not be parsed: {exc}") from exc
    if not header:
        raise ImportFileError("The file is empty.")
    missing = REQUIRED - set(header)
    if missing:
        raise ImportFileError(f"Missing required column(s): {', '.join(sorted(missing))}.")
    unknown = set(header) - set(COLUMNS)
    if unknown:
        raise ImportFileError(f"Unknown column(s): {', '.join(sorted(unknown))}. Download the template.")
    reader.fieldnames = header
    rows = []
    try:
        for raw_row in reader:
            if None in raw_row:
                raise ImportFileError(f"Row {reader.line_num} has more values than the header.")
            rows.append({k: (v or "").strip() for k, v in raw_row.items()})
            if len(rows) > settings.CAH_IMPORT_MAX_ROWS:
                raise ImportFileError(f"The file has more than {settings.CAH_IMPORT_MAX_ROWS} rows.")
    except csv.Error as exc:
        raise ImportFileError(f"The CSV could not be parsed: {exc}") from exc
    if not rows:
        raise ImportFileError("The file has a header but no data rows.")
    return rows


def _parse_date(value: str) -> dt.date | None:
    if not value:
        return None
    return dt.date.fromisoformat(value)


def validate_rows(rows: list[dict[str, str]]) -> ValidationResult:
    result = ValidationResult()
    categories = {name.lower(): pk for pk, name in Category.objects.values_list("pk", "name")}
    tags_in_file: dict[str, int] = {}
    serials_in_file: dict[str, int] = {}

    tags = {r.get("inventory_tag", "").upper() for r in rows if r.get("inventory_tag")}
    serials = {r.get("serial_number", "").lower() for r in rows if r.get("serial_number")}
    existing_tags = set(Asset.objects.annotate(t=Upper("inventory_tag")).filter(t__in=tags).values_list("t", flat=True))
    existing_serials = set(
        Asset.objects.annotate(s=Lower("serial_number")).filter(s__in=serials).values_list("s", flat=True)
    )

    for index, row in enumerate(rows, start=2):
        clean: dict = {}
        for column in REQUIRED:
            if not row.get(column):
                result.add(index, column, "This value is required.")
        for column, limit in MAX_LENGTHS.items():
            if len(row.get(column, "")) > limit:
                result.add(index, column, f"Must be at most {limit} characters.")

        tag = row.get("inventory_tag", "").upper()
        if tag:
            if tag in tags_in_file:
                result.add(index, "inventory_tag", f"Duplicate of row {tags_in_file[tag]}.")
            elif tag in existing_tags:
                result.add(index, "inventory_tag", "An asset with this tag already exists.")
            tags_in_file.setdefault(tag, index)
        serial = row.get("serial_number", "")
        if serial:
            key = serial.lower()
            if key in serials_in_file:
                result.add(index, "serial_number", f"Duplicate of row {serials_in_file[key]}.")
            elif key in existing_serials:
                result.add(index, "serial_number", "An asset with this serial number already exists.")
            serials_in_file.setdefault(key, index)

        category_name = row.get("category", "")
        if category_name and category_name.lower() not in categories:
            result.add(index, "category", f"Unknown category '{category_name}'.")
        clean["category_id"] = categories.get(category_name.lower())

        for column in ("purchase_date", "warranty_expires"):
            try:
                clean[column] = _parse_date(row.get(column, ""))
            except ValueError:
                result.add(index, column, "Use the YYYY-MM-DD date format.")
        purchased, warranty = clean.get("purchase_date"), clean.get("warranty_expires")
        if purchased and warranty and warranty < purchased:
            result.add(index, "warranty_expires", "Warranty cannot expire before the purchase date.")

        cost = row.get("purchase_cost", "")
        clean["purchase_cost"] = None
        if cost:
            try:
                value = decimal.Decimal(cost)
                if not value.is_finite() or value < 0 or value >= decimal.Decimal("1e10"):
                    raise decimal.InvalidOperation
                clean["purchase_cost"] = value.quantize(decimal.Decimal("0.01"))
            except decimal.InvalidOperation:
                result.add(index, "purchase_cost", "Must be a non-negative number.")

        loanable = row.get("is_loanable", "").lower()
        if loanable == "":
            clean["is_loanable"] = True  # default when the column is blank
        elif loanable in TRUE:
            clean["is_loanable"] = True
        elif loanable in FALSE:
            clean["is_loanable"] = False
        else:
            result.add(index, "is_loanable", "Use true or false.")

        for column in (
            "name",
            "manufacturer",
            "model_number",
            "serial_number",
            "building",
            "room",
            "description",
            "notes",
        ):
            clean[column] = row.get(column, "")
        clean["inventory_tag"] = tag
        result.rows.append(clean)
    return result


@transaction.atomic
def apply_import(job, rows: list[dict]) -> int:
    """Create every asset or none (caller has validated)."""
    now = timezone.now()
    assets = [
        Asset(department_id=job.department_id, status=AssetStatus.IN_SERVICE, status_changed_at=now, **row)
        for row in rows
    ]
    Asset.objects.bulk_create(assets, batch_size=500)
    audit.record(
        actor=job.created_by,
        action="import.completed",
        entity=job,
        label=job.filename,
        department_id=job.department_id,
        metadata={"created": len(assets), "tags_sample": [a.inventory_tag for a in assets[:20]]},
    )
    return len(assets)


EXPORT_COLUMNS = COLUMNS[:1] + ["status", "department"] + COLUMNS[1:]


def export_rows(queryset):
    yield EXPORT_COLUMNS
    for asset in queryset.select_related("category", "department").iterator(chunk_size=1000):
        yield [
            sanitize_cell(v)
            for v in (
                asset.inventory_tag,
                asset.status,
                asset.department.code,
                asset.name,
                asset.category.name,
                asset.manufacturer,
                asset.model_number,
                asset.serial_number,
                asset.building,
                asset.room,
                asset.purchase_date.isoformat() if asset.purchase_date else "",
                asset.purchase_cost if asset.purchase_cost is not None else "",
                asset.warranty_expires.isoformat() if asset.warranty_expires else "",
                "true" if asset.is_loanable else "false",
                asset.description,
                asset.notes,
            )
        ]


class Echo:
    def write(self, value):
        return value


def stream_csv(rows):
    writer = csv.writer(Echo())
    for row in rows:
        yield writer.writerow(row)
