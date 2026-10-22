"""Helpers for writing audit events from domain services."""

from __future__ import annotations

import datetime as dt
import decimal
from typing import Any

from django.db import models

from .models import AuditEvent

# Never persisted, even if a caller passes them in a diff.
SENSITIVE_FIELDS = {"password", "token", "secret", "session", "csrf"}


def _jsonable(value: Any) -> Any:
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, models.Model):
        return value.pk
    return value


def snapshot(instance: models.Model, fields: list[str]) -> dict[str, Any]:
    return {f: _jsonable(getattr(instance, f"{f}_id" if _is_fk(instance, f) else f)) for f in fields}


def _is_fk(instance: models.Model, field: str) -> bool:
    try:
        return instance._meta.get_field(field).is_relation
    except Exception:  # noqa: BLE001
        return False


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        key: {"from": before.get(key), "to": after.get(key)}
        for key in sorted(set(before) | set(after))
        if before.get(key) != after.get(key) and not any(s in key.lower() for s in SENSITIVE_FIELDS)
    }


def record(
    *,
    actor,
    action: str,
    entity: models.Model | None = None,
    entity_type: str | None = None,
    entity_id: Any = None,
    label: str = "",
    department_id: int | None = None,
    changes: dict | None = None,
    metadata: dict | None = None,
) -> AuditEvent:
    if entity is not None:
        entity_type = entity_type or entity._meta.model_name
        entity_id = entity.pk
        label = label or str(entity)[:200]
        if department_id is None:
            department_id = getattr(entity, "department_id", None)
    clean_meta = {k: _jsonable(v) for k, v in (metadata or {}).items() if k.lower() not in SENSITIVE_FIELDS}
    return AuditEvent.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        entity_type=entity_type or "unknown",
        entity_id=str(entity_id),
        entity_label=label[:200],
        department_id=department_id,
        changes=changes or {},
        metadata=clean_meta,
    )
