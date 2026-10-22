import pytest
from django.db import DatabaseError, connection, transaction

from apps.audit import service
from apps.audit.models import AuditEvent

pytestmark = pytest.mark.django_db


@pytest.fixture
def event(users, depts):
    return service.record(
        actor=users["eng_staff"],
        action="asset.updated",
        entity_type="asset",
        entity_id=1,
        department_id=depts["eng"].id,
        changes={"room": {"from": "A", "to": "B"}},
    )


def test_model_refuses_update_and_delete(event):
    with pytest.raises(RuntimeError):
        event.save()
    with pytest.raises(RuntimeError):
        event.delete()


def test_database_trigger_refuses_update_and_delete(event):
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditEvent.objects.filter(pk=event.pk).update(action="tampered")
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditEvent.objects.filter(pk=event.pk).delete()
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM audit_auditevent")
    assert AuditEvent.objects.get(pk=event.pk).action == "asset.updated"


def test_api_is_read_only(client_for, event):
    client = client_for("admin")
    assert client.get(f"/api/v1/audit-events/{event.pk}/").status_code == 200
    assert client.post("/api/v1/audit-events/", {"action": "x"}).status_code == 405
    assert client.patch(f"/api/v1/audit-events/{event.pk}/", {"action": "x"}).status_code == 405
    assert client.delete(f"/api/v1/audit-events/{event.pk}/").status_code == 405


def test_visibility_by_role(client_for, event, depts):
    service.record(actor=None, action="auth.login_failed", entity_type="user", entity_id="-")
    service.record(actor=None, action="asset.updated", entity_type="asset", entity_id=2, department_id=depts["lib"].id)
    assert client_for("eng_manager").get("/api/v1/audit-events/").data["count"] == 1
    assert client_for("eng_staff").get("/api/v1/audit-events/").data["count"] == 0
    assert client_for("eng_borrower").get("/api/v1/audit-events/").data["count"] == 0
    assert client_for("admin").get("/api/v1/audit-events/").data["count"] == 3


def test_sensitive_keys_are_dropped():
    assert service.diff({"password": "a", "name": "x"}, {"password": "b", "name": "y"}) == {
        "name": {"from": "x", "to": "y"}
    }


def test_filters(client_for, event):
    client = client_for("admin")
    assert client.get("/api/v1/audit-events/?action_prefix=asset.").data["count"] == 1
    assert client.get("/api/v1/audit-events/?entity_type=loan").data["count"] == 0
