import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.assets.models import Asset
from apps.audit.models import AuditEvent
from apps.transfers import csv_io
from apps.transfers.models import ImportJob

pytestmark = pytest.mark.django_db

HEADER = "inventory_tag,name,category,serial_number,purchase_date,purchase_cost,warranty_expires,is_loanable\n"


def upload(client, dept, text, name="assets.csv"):
    data = text.encode() if isinstance(text, str) else text
    return client.post(
        "/api/v1/imports/",
        {"department": dept.id, "file": SimpleUploadedFile(name, data, "text/csv")},
        format="multipart",
    )


def test_template_download(client_for):
    response = client_for("eng_manager").get("/api/v1/imports/template/")
    assert response.status_code == 200
    assert response.content.decode().splitlines()[0] == ",".join(csv_io.COLUMNS)


def test_successful_import(client_for, depts, category):
    text = HEADER + "lab-1,Scope,laptop,S1,2025-01-10,100.5,2027-01-10,true\nlab-2,Camera,Laptop,,,,,false\n"
    response = upload(client_for("eng_manager"), depts["eng"], text)
    assert response.status_code == 201, response.data
    assert response.data["status"] == "succeeded" and response.data["created_count"] == 2
    assert set(Asset.objects.values_list("inventory_tag", flat=True)) == {"LAB-1", "LAB-2"}
    assert not Asset.objects.get(inventory_tag="LAB-2").is_loanable
    assert Asset.objects.get(inventory_tag="LAB-1").department == depts["eng"]
    assert AuditEvent.objects.filter(action="import.completed").exists()
    assert ImportJob.objects.get().payload == ""


def test_import_is_atomic_and_reports_rows(client_for, depts, category, make_asset):
    make_asset(inventory_tag="EXISTS-1")
    text = HEADER + (
        "ok-1,Fine,Laptop,,,,,\n"
        "exists-1,Dup existing,Laptop,,,,,\n"
        "ok-1,Dup in file,Laptop,,,,,\n"
        ",No tag,Drone,,not-a-date,-4,,maybe\n"
    )
    before = Asset.objects.count()
    response = upload(client_for("eng_manager"), depts["eng"], text)
    assert response.data["status"] == "failed"
    assert Asset.objects.count() == before  # nothing written
    errors = {(e["row"], e["column"]) for e in response.data["errors"]}
    assert {
        (3, "inventory_tag"),
        (4, "inventory_tag"),
        (5, "inventory_tag"),
        (5, "category"),
        (5, "purchase_date"),
        (5, "purchase_cost"),
        (5, "is_loanable"),
    } <= errors


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (b"name,category\nx,y\n", "Missing required column"),
        (HEADER.replace("is_loanable", "evil").encode(), "Unknown column"),
        (HEADER.encode(), "no data rows"),
        ("inventory_tag,name,category\n\xff\xfe".encode("latin-1"), "UTF-8"),
        (b"\x89PNG\r\n\x1a\n\x00\x00binary", "text CSV"),
        (b"inventory_tag,name,category\na,b,c,d,e\n", "more values"),
    ],
)
def test_malformed_files(client_for, depts, category, payload, message):
    response = upload(client_for("eng_manager"), depts["eng"], payload)
    assert response.data["status"] == "failed"
    assert message in response.data["errors"][0]["message"]


def test_empty_upload_rejected_by_validation(client_for, depts, category):
    response = upload(client_for("eng_manager"), depts["eng"], b"")
    assert response.status_code == 400 and "file" in response.data["errors"]
    assert ImportJob.objects.count() == 0


def test_oversized_file(client_for, depts, category, settings):
    settings.CAH_IMPORT_MAX_BYTES = 100
    response = upload(client_for("eng_manager"), depts["eng"], HEADER + "x,y,Laptop,,,,,\n" * 20)
    assert response.data["status"] == "failed" and "larger" in response.data["errors"][0]["message"]


def test_row_limit(client_for, depts, category, settings):
    settings.CAH_IMPORT_MAX_ROWS = 3
    text = HEADER + "".join(f"t{i},n,Laptop,,,,,\n" for i in range(5))
    assert "more than 3 rows" in upload(client_for("eng_manager"), depts["eng"], text).data["errors"][0]["message"]


def test_only_managers_of_department_import(client_for, depts, category):
    text = HEADER + "t1,n,Laptop,,,,,\n"
    assert upload(client_for("eng_staff"), depts["eng"], text).status_code == 403
    assert upload(client_for("lib_manager"), depts["eng"], text).status_code == 403
    assert Asset.objects.count() == 0


def test_import_history_scoped(client_for, depts, category):
    upload(client_for("eng_manager"), depts["eng"], HEADER + "t1,n,Laptop,,,,,\n")
    assert client_for("eng_manager").get("/api/v1/imports/").data["count"] == 1
    assert client_for("lib_manager").get("/api/v1/imports/").data["count"] == 0
    assert "payload" not in client_for("eng_manager").get("/api/v1/imports/").data["results"][0]


def test_large_import_goes_through_celery(client_for, depts, category, settings, django_capture_on_commit_callbacks):
    settings.CAH_IMPORT_ASYNC_THRESHOLD = 2
    text = HEADER + "".join(f"bulk-{i},Item {i},Laptop,,,,,\n" for i in range(5))
    with django_capture_on_commit_callbacks(execute=True):
        response = upload(client_for("eng_manager"), depts["eng"], text)
    assert response.status_code == 201
    job = ImportJob.objects.get()
    assert job.status == "succeeded" and job.created_count == 5
    # re-running the task is a no-op (idempotent)
    from apps.transfers.tasks import run_import

    assert run_import.delay(job.pk).get() == "succeeded"
    assert Asset.objects.count() == 5


def test_sanitize_cell():
    assert csv_io.sanitize_cell("=1+1") == "'=1+1"
    assert csv_io.sanitize_cell("@SUM(A1)") == "'@SUM(A1)"
    assert csv_io.sanitize_cell("-3") == "'-3"
    assert csv_io.sanitize_cell("Normal") == "Normal"
    assert csv_io.sanitize_cell(None) == ""
