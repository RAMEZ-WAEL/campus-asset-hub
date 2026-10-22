import pytest
from django.db import IntegrityError, transaction

from apps.assets.models import Asset, AssetStatus
from apps.audit.models import AuditEvent

pytestmark = pytest.mark.django_db


def payload(depts, category, **extra):
    data = {
        "inventory_tag": "eng-new-1",
        "name": "Epson projector",
        "category": category.id,
        "department": depts["eng"].id,
        "serial_number": "PRJ-001",
        "purchase_cost": "899.00",
    }
    data.update(extra)
    return data


def test_staff_creates_asset_and_it_is_audited(client_for, depts, category):
    response = client_for("eng_staff").post("/api/v1/assets/", payload(depts, category))
    assert response.status_code == 201, response.data
    assert response.data["inventory_tag"] == "ENG-NEW-1"
    assert response.data["status"] == "in_service"
    assert response.data["is_available"] is True
    event = AuditEvent.objects.get(action="asset.created")
    assert event.department_id == depts["eng"].id
    assert event.changes["inventory_tag"]["to"] == "ENG-NEW-1"


def test_status_cannot_be_mass_assigned(client_for, depts, category):
    response = client_for("eng_staff").post("/api/v1/assets/", payload(depts, category, status="disposed"))
    assert response.status_code == 201
    assert Asset.objects.get().status == AssetStatus.IN_SERVICE


def test_borrower_and_other_department_cannot_create(client_for, depts, category):
    assert client_for("eng_borrower").post("/api/v1/assets/", payload(depts, category)).status_code == 403
    assert client_for("lib_staff").post("/api/v1/assets/", payload(depts, category)).status_code == 403


def test_inventory_tag_and_serial_unique_case_insensitive(client_for, depts, category, make_asset):
    make_asset(inventory_tag="ENG-NEW-1", serial_number="prj-001")
    response = client_for("eng_staff").post("/api/v1/assets/", payload(depts, category))
    assert response.status_code == 409
    assert "inventory_tag" in response.data["errors"]
    response = client_for("eng_staff").post("/api/v1/assets/", payload(depts, category, inventory_tag="other"))
    assert response.status_code == 409
    assert "serial_number" in response.data["errors"]


def test_empty_serials_do_not_collide(make_asset):
    make_asset(serial_number="")
    make_asset(serial_number="")
    assert Asset.objects.filter(serial_number="").count() == 2


def test_db_rejects_duplicate_tag_and_negative_cost(make_asset):
    make_asset(inventory_tag="DUP-1")
    with pytest.raises(IntegrityError), transaction.atomic():
        make_asset(inventory_tag="dup-1")
    with pytest.raises(IntegrityError), transaction.atomic():
        make_asset(purchase_cost=-1)


def test_department_isolation_list_and_detail(client_for, make_asset):
    eng = make_asset("eng")
    lib = make_asset("lib")
    tags = {a["inventory_tag"] for a in client_for("eng_staff").get("/api/v1/assets/").data["results"]}
    assert tags == {eng.inventory_tag}
    # IDOR: guessing another department's id returns 404, not the asset
    assert client_for("eng_staff").get(f"/api/v1/assets/{lib.id}/").status_code == 404
    assert client_for("eng_staff").patch(f"/api/v1/assets/{lib.id}/", {"name": "pwned"}).status_code == 404
    assert client_for("outsider").get("/api/v1/assets/").data["count"] == 0
    assert client_for("admin").get("/api/v1/assets/").data["count"] == 2


def test_filter_by_foreign_department_returns_nothing(client_for, depts, make_asset):
    make_asset("lib")
    response = client_for("eng_staff").get(f"/api/v1/assets/?department={depts['lib'].id}")
    assert response.data["count"] == 0


def test_borrower_sees_limited_fields_and_active_fleet(client_for, make_asset):
    visible = make_asset("eng", purchase_cost=500, notes="internal")
    make_asset("eng", status=AssetStatus.RETIRED)
    response = client_for("eng_borrower").get("/api/v1/assets/")
    assert response.data["count"] == 1
    item = response.data["results"][0]
    assert item["id"] == visible.id
    assert "purchase_cost" not in item and "notes" not in item and "serial_number" not in item
    assert item["can_manage"] is False


def test_borrower_cannot_edit(client_for, make_asset):
    asset = make_asset("eng")
    assert client_for("eng_borrower").patch(f"/api/v1/assets/{asset.id}/", {"name": "x"}).status_code == 403


def test_update_is_audited_with_diff(client_for, make_asset):
    asset = make_asset("eng")
    response = client_for("eng_staff").patch(f"/api/v1/assets/{asset.id}/", {"room": "B-12"})
    assert response.status_code == 200
    event = AuditEvent.objects.get(action="asset.updated")
    assert event.changes == {"room": {"from": "", "to": "B-12"}}


def test_moving_department_requires_manager_of_both(client_for, users, depts, make_asset):
    from apps.organization.models import Membership

    asset = make_asset("eng")
    assert (
        client_for("eng_staff").patch(f"/api/v1/assets/{asset.id}/", {"department": depts["lib"].id}).status_code == 403
    )
    assert (
        client_for("eng_manager").patch(f"/api/v1/assets/{asset.id}/", {"department": depts["lib"].id}).status_code
        == 403
    )
    Membership.objects.create(user=users["eng_manager"], department=depts["lib"], role="manager")
    users["eng_manager"].__dict__.pop("_cah_roles_cache", None)
    assert (
        client_for("eng_manager").patch(f"/api/v1/assets/{asset.id}/", {"department": depts["lib"].id}).status_code
        == 200
    )


def test_search_filter_ordering_pagination(client_for, make_asset):
    for i in range(30):
        make_asset("eng", name=f"Camera {i:02d}" if i % 2 else f"Laptop {i:02d}")
    client = client_for("eng_staff")
    page = client.get("/api/v1/assets/?search=camera&ordering=-name&page_size=10")
    assert page.data["count"] == 15
    assert len(page.data["results"]) == 10
    assert page.data["results"][0]["name"] == "Camera 29"
    assert client.get("/api/v1/assets/?page_size=1000").data["results"].__len__() == 30  # capped at 100
    assert client.get("/api/v1/assets/?available=true").data["count"] == 30


def test_assets_cannot_be_deleted(client_for, make_asset):
    asset = make_asset("eng")
    assert client_for("admin").delete(f"/api/v1/assets/{asset.id}/").status_code == 405


def test_lifecycle_retire_requires_manager_and_reason(client_for, make_asset):
    asset = make_asset("eng")
    url = f"/api/v1/assets/{asset.id}/lifecycle/"
    assert client_for("eng_staff").post(url, {"status": "retired", "reason": "old"}).status_code == 403
    assert client_for("eng_manager").post(url, {"status": "retired"}).status_code == 409
    response = client_for("eng_manager").post(url, {"status": "retired", "reason": "End of life"})
    assert response.status_code == 200 and response.data["status"] == "retired"
    assert client_for("eng_manager").post(url, {"status": "in_maintenance"}).status_code == 409
    assert client_for("eng_manager").post(url, {"status": "disposed", "reason": "Recycled"}).status_code == 200
    assert client_for("eng_manager").post(url, {"status": "in_service"}).status_code == 409
    assert AuditEvent.objects.filter(action="asset.status_changed", entity_id=str(asset.id)).count() == 2


def test_list_query_count_is_constant(client_for, make_asset, django_assert_max_num_queries):
    for _ in range(20):
        make_asset("eng")
    client = client_for("eng_staff")
    with django_assert_max_num_queries(6):
        response = client.get("/api/v1/assets/?page_size=50")
    assert response.data["count"] == 20


def test_categories_are_global_and_admin_managed(client_for):
    assert client_for("eng_staff").post("/api/v1/categories/", {"name": "Drone"}).status_code == 403
    assert client_for("eng_manager").post("/api/v1/categories/", {"name": "Drone"}).status_code == 403
    assert client_for("admin").post("/api/v1/categories/", {"name": "Drone"}).status_code == 201
    assert client_for("eng_borrower").get("/api/v1/categories/").status_code == 200


def test_export_is_staff_only_scoped_and_formula_safe(client_for, make_asset):
    make_asset("eng", name='=HYPERLINK("http://evil")', description="+cmd")
    make_asset("lib", name="Library secret")
    assert client_for("eng_borrower").get("/api/v1/assets/export/").status_code == 403
    response = client_for("eng_staff").get("/api/v1/assets/export/")
    assert response.status_code == 200
    body = b"".join(response.streaming_content).decode()
    assert "Library secret" not in body
    assert "'=HYPERLINK" in body and "'+cmd" in body
    assert AuditEvent.objects.filter(action="asset.exported").exists()


def test_history_endpoint(client_for, make_asset):
    asset = make_asset("eng")
    client_for("eng_staff").patch(f"/api/v1/assets/{asset.id}/", {"room": "A1"})
    response = client_for("eng_staff").get(f"/api/v1/assets/{asset.id}/history/")
    assert [e["action"] for e in response.data["results"]] == ["asset.updated"]
    assert client_for("eng_borrower").get(f"/api/v1/assets/{asset.id}/history/").status_code == 403
