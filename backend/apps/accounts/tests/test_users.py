import pytest

pytestmark = pytest.mark.django_db


def test_only_system_admins_manage_users(client_for):
    for name in ("eng_manager", "eng_staff", "eng_borrower"):
        assert client_for(name).get("/api/v1/users/").status_code == 403
        assert client_for(name).post("/api/v1/users/", {"username": "x"}).status_code == 403
    assert client_for("admin").get("/api/v1/users/").status_code == 200


def test_admin_creates_user_with_validated_password(client_for):
    admin = client_for("admin")
    weak = admin.post("/api/v1/users/", {"username": "new", "email": "new@uni.test", "password": "password12"})
    assert weak.status_code == 400 and "password" in weak.data["errors"]
    dup = admin.post(
        "/api/v1/users/", {"username": "new", "email": "ENG_STAFF@uni.test", "password": "Very-Strong-Pass-1"}
    )
    assert dup.status_code == 400 and "email" in dup.data["errors"]
    ok = admin.post("/api/v1/users/", {"username": "new", "email": "new@uni.test", "password": "Very-Strong-Pass-1"})
    assert ok.status_code == 201
    assert "password" not in ok.data


def test_admin_cannot_demote_self(client_for, users):
    response = client_for("admin").patch(f"/api/v1/users/{users['admin'].id}/", {"is_system_admin": False})
    assert response.status_code == 400


def test_users_cannot_be_deleted(client_for, users):
    assert client_for("admin").delete(f"/api/v1/users/{users['eng_staff'].id}/").status_code == 405


def test_directory_is_scoped_to_staff_departments(client_for):
    eng = client_for("eng_staff").get("/api/v1/directory/?page_size=100").data["results"]
    names = {u["username"] for u in eng}
    assert "eng_borrower" in names and "lib_borrower" not in names
    assert client_for("eng_borrower").get("/api/v1/directory/").data["results"] == []
    assert client_for("outsider").get("/api/v1/directory/").data["results"] == []
