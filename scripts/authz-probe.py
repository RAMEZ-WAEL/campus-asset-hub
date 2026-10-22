#!/usr/bin/env python3
"""Live authorization probe against a running, seeded development API.

Usage: python3 scripts/authz-probe.py [base_url]     (default http://127.0.0.1:8010)

Signs in as demo users (development-only password) and checks that requests
crossing department or role boundaries are refused. All probing requests are
expected to be rejected, so the data is not modified.
"""

import http.cookiejar
import json
import sys
import urllib.error
import urllib.request

ROOT = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010").rstrip("/")
BASE = ROOT + "/api/v1"
PASSWORD = "CampusDemo-2026!"  # demo seed data only


def session(user):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def token():
        return next(c.value for c in jar if c.name == "cah_csrftoken")

    def call(method, path, body=None):
        request = urllib.request.Request(
            BASE + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", "X-CSRFToken": token(), "Referer": ROOT + "/"},
        )
        try:
            response = opener.open(request)
            return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    opener.open(BASE + "/auth/csrf/")
    status, _ = call("POST", "/auth/login/", {"username": user, "password": PASSWORD})
    if status != 200:
        sys.exit(f"login as {user} failed ({status}); is the demo data seeded?")
    return call


def first_id(call, path):
    return json.loads(call("GET", path)[1])["results"][0]["id"]


def count(response):
    return json.loads(response[1])["count"]


admin = session("admin")
it_asset = first_id(admin, "/assets/?search=IT-LAP-003")
phys_loan = first_id(admin, "/loans/?search=PHYS-LAB-001")
reservation = first_id(admin, "/reservations/?search=Thesis")
noah = session("student.noah")  # borrower in Media Center only
it_staff = session("it.staff")
future = {"starts_at": "2099-01-01T10:00:00Z", "ends_at": "2099-01-01T11:00:00Z", "purpose": "x"}

checks = [
    ("borrower GET other-department asset", noah("GET", f"/assets/{it_asset}/")[0], 404),
    ("borrower PATCH other-department asset", noah("PATCH", f"/assets/{it_asset}/", {"name": "x"})[0], 404),
    ("borrower reserves other-department asset", noah("POST", "/reservations/", {"asset": it_asset, **future})[0], 400),
    ("borrower GET someone else's reservation", noah("GET", f"/reservations/{reservation}/")[0], 404),
    ("borrower approves reservation", noah("POST", f"/reservations/{reservation}/approve/")[0], 404),
    ("borrower sees no audit events", count(noah("GET", "/audit-events/")), 0),
    ("borrower exports CSV", noah("GET", "/assets/export/")[0], 403),
    ("borrower lists user accounts", noah("GET", "/users/")[0], 403),
    ("IT staff GET Physics loan", it_staff("GET", f"/loans/{phys_loan}/")[0], 404),
    (
        "IT staff returns Physics loan",
        it_staff("POST", f"/loans/{phys_loan}/return/", {"return_condition": "good"})[0],
        404,
    ),
    (
        "IT staff dashboard for another department",
        json.loads(it_staff("GET", "/dashboard/?department=2")[1])["assets_total"],
        0,
    ),
    ("IT staff creates department", it_staff("POST", "/departments/", {"code": "x", "name": "X"})[0], 403),
    ("IT staff deletes audit event", it_staff("DELETE", "/audit-events/1/")[0], 405),
    ("admin deletes audit event", admin("DELETE", "/audit-events/1/")[0], 405),
    ("admin deletes asset", admin("DELETE", f"/assets/{it_asset}/")[0], 405),
]

failures = 0
for name, got, expected in checks:
    ok = got == expected
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {got}" + ("" if ok else f" (expected {expected})"))
print(f"{len(checks) - failures}/{len(checks)} passed")
sys.exit(1 if failures else 0)
