import pytest

from apps.organization.models import Membership

pytestmark = pytest.mark.django_db


def test_manager_adds_borrower_by_username(client_for, depts, users):
    response = client_for("eng_manager").post(
        "/api/v1/memberships/", {"username": "outsider", "department": depts["eng"].id, "role": "borrower"}
    )
    assert response.status_code == 201
    assert Membership.objects.filter(user=users["outsider"], department=depts["eng"], role="borrower").exists()


def test_manager_cannot_grant_manager_role(client_for, depts):
    response = client_for("eng_manager").post(
        "/api/v1/memberships/", {"username": "outsider", "department": depts["eng"].id, "role": "manager"}
    )
    assert response.status_code == 403


def test_manager_cannot_change_own_membership(client_for, users, depts):
    own = Membership.objects.get(user=users["eng_manager"])
    response = client_for("eng_manager").patch(f"/api/v1/memberships/{own.id}/", {"role": "staff"})
    assert response.status_code == 403
    assert client_for("eng_manager").delete(f"/api/v1/memberships/{own.id}/").status_code == 403


def test_manager_cannot_touch_other_department(client_for, users, depts):
    response = client_for("eng_manager").post(
        "/api/v1/memberships/", {"username": "outsider", "department": depts["lib"].id, "role": "borrower"}
    )
    assert response.status_code == 403
    lib_membership = Membership.objects.get(user=users["lib_borrower"])
    assert (
        client_for("eng_manager").patch(f"/api/v1/memberships/{lib_membership.id}/", {"role": "staff"}).status_code
        == 404
    )


def test_staff_cannot_manage_memberships(client_for, depts):
    response = client_for("eng_staff").post(
        "/api/v1/memberships/", {"username": "outsider", "department": depts["eng"].id, "role": "staff"}
    )
    assert response.status_code == 403


def test_manager_promotes_borrower_to_staff_and_it_is_audited(client_for, users):
    from apps.audit.models import AuditEvent

    membership = Membership.objects.get(user=users["eng_borrower"])
    response = client_for("eng_manager").patch(f"/api/v1/memberships/{membership.id}/", {"role": "staff"})
    assert response.status_code == 200
    event = AuditEvent.objects.get(action="membership.updated")
    assert event.changes == {"role": {"from": "borrower", "to": "staff"}}


def test_manager_cannot_demote_another_manager(client_for, users, depts):
    other = Membership.objects.create(user=users["outsider"], department=depts["eng"], role="manager")
    assert client_for("eng_manager").patch(f"/api/v1/memberships/{other.id}/", {"role": "borrower"}).status_code == 403


def test_duplicate_membership_rejected(client_for, depts):
    response = client_for("admin").post(
        "/api/v1/memberships/", {"username": "eng_staff", "department": depts["eng"].id, "role": "borrower"}
    )
    assert response.status_code == 400


def test_departments_visible_only_to_members(client_for):
    codes = {d["code"] for d in client_for("eng_borrower").get("/api/v1/departments/").data["results"]}
    assert codes == {"eng"}
    assert client_for("eng_manager").post("/api/v1/departments/", {"code": "x", "name": "X"}).status_code == 403
    assert client_for("admin").post("/api/v1/departments/", {"code": "x", "name": "X"}).status_code == 201


def test_memberships_in_inactive_departments_grant_nothing(client_for, depts):
    depts["eng"].is_active = False
    depts["eng"].save()
    assert client_for("eng_staff").get("/api/v1/assets/").data["count"] == 0
