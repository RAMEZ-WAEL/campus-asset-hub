"""Deterministic demo data for local development and browser tests.

Idempotent: if the demo departments already exist the command does nothing.
Times are relative to "now" so the demo always has upcoming reservations,
a due-soon loan and an overdue loan. Never run this against production.
"""

import datetime as dt
import os
import random
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.assets.models import Asset, AssetStatus, Category
from apps.loans import services as loans
from apps.loans.models import Loan
from apps.maintenance import services as maintenance
from apps.organization.models import Department, Membership, MembershipRole
from apps.reservations import services as reservations

DEPARTMENTS = [
    ("it", "IT Services", "Central IT lending desk and staff equipment."),
    ("phys", "Physics Laboratory", "Teaching and research lab instruments."),
    ("media", "Media Center", "Cameras, audio and presentation equipment."),
]

CATEGORIES = ["Laptop", "Projector", "Camera", "Monitor", "Networking", "Lab instrument", "Audio", "Tablet"]

CATALOG = {
    "it": [
        ("Laptop", "Dell", "Latitude 7440", "Laptop"),
        ("Laptop", "Lenovo", "ThinkPad T14 Gen 4", "Laptop"),
        ("Monitor", "LG", "27UP850", "27-inch monitor"),
        ("Networking", "Cisco", "Catalyst 9200", "Access switch"),
        ("Tablet", "Apple", "iPad Air M2", "Tablet"),
    ],
    "phys": [
        ("Lab instrument", "Tektronix", "TBS2104X", "Oscilloscope"),
        ("Lab instrument", "Keysight", "E36313A", "Bench power supply"),
        ("Lab instrument", "Thorlabs", "HNL050LB", "HeNe laser"),
        ("Laptop", "HP", "EliteBook 840 G10", "Data acquisition laptop"),
    ],
    "media": [
        ("Camera", "Sony", "Alpha 7 IV", "Mirrorless camera"),
        ("Camera", "Canon", "EOS R6 Mark II", "Mirrorless camera"),
        ("Projector", "Epson", "EB-L260F", "Laser projector"),
        ("Audio", "Zoom", "H6essential", "Field recorder"),
        ("Audio", "Rode", "Wireless GO II", "Wireless microphone kit"),
    ],
}

BUILDINGS = {
    "it": ["Library Building", "Engineering Hall"],
    "phys": ["Science Center"],
    "media": ["Arts Building", "Library Building"],
}


class Command(BaseCommand):
    help = "Create deterministic demo departments, users, assets, reservations, loans and tickets."

    def add_arguments(self, parser):
        parser.add_argument("--password", default=os.environ.get("CAH_SEED_PASSWORD", "CampusDemo-2026!"))

    @transaction.atomic
    def handle(self, *args, password: str, **options):
        if not settings.DEBUG and os.environ.get("CAH_ALLOW_SEED") != "1":
            raise CommandError("Refusing to seed with DEBUG off. Set CAH_ALLOW_SEED=1 if you really mean it.")
        if Department.objects.filter(code="it").exists():
            self.stdout.write("Demo data already present; nothing to do.")
            return
        rng = random.Random(20261022)  # noqa: S311 - deterministic demo data, not security
        now = timezone.now().replace(minute=0, second=0, microsecond=0)

        depts = {
            code: Department.objects.create(code=code, name=name, description=desc) for code, name, desc in DEPARTMENTS
        }
        cats = {name: Category.objects.create(name=name) for name in CATEGORIES}

        def user(username, first, last, *, admin=False, **roles):
            u = User.objects.create_user(
                username=username,
                email=f"{username}@campus.example",
                password=password,
                first_name=first,
                last_name=last,
                is_system_admin=admin,
            )
            for code, role in roles.items():
                Membership.objects.create(user=u, department=depts[code], role=role)
            return u

        M, S, B = MembershipRole.MANAGER, MembershipRole.STAFF, MembershipRole.BORROWER
        admin = user("admin", "Ada", "Admin", admin=True)
        people = {
            "it.manager": user("it.manager", "Omar", "Haddad", it=M),
            "it.staff": user("it.staff", "Lina", "Mansour", it=S),
            "phys.manager": user("phys.manager", "Grace", "Okafor", phys=M),
            "phys.staff": user("phys.staff", "Daniel", "Kim", phys=S),
            "media.manager": user("media.manager", "Sofia", "Rossi", media=M),
            "media.staff": user("media.staff", "Yusuf", "Demir", media=S, it=B),
            "student.ali": user("student.ali", "Ali", "Hassan", it=B, media=B),
            "student.maya": user("student.maya", "Maya", "Chen", it=B, phys=B),
            "student.noah": user("student.noah", "Noah", "Schmidt", media=B),
            "prof.sara": user("prof.sara", "Sara", "Nasser", phys=B, media=B),
        }

        assets: dict[str, list[Asset]] = {code: [] for code in depts}
        for code, items in CATALOG.items():
            prefix = code.upper()
            n = 0
            for category, maker, model, label in items:
                for _ in range(4 if category in ("Laptop", "Camera", "Lab instrument") else 2):
                    n += 1
                    purchased = dt.date(2022, 1, 1) + dt.timedelta(days=rng.randint(0, 1200))
                    asset = Asset.objects.create(
                        inventory_tag=f"{prefix}-{category[:3].upper()}-{n:03d}",
                        name=f"{maker} {model}",
                        description=label,
                        category=cats[category],
                        manufacturer=maker,
                        model_number=model,
                        serial_number=f"{maker[:3].upper()}{rng.randint(10**7, 10**8 - 1)}",
                        department=depts[code],
                        building=rng.choice(BUILDINGS[code]),
                        room=f"{rng.choice('ABC')}-{rng.randint(100, 320)}",
                        purchase_date=purchased,
                        purchase_cost=Decimal(rng.randint(150, 3200)),
                        warranty_expires=purchased + dt.timedelta(days=365 * 3),
                        is_loanable=category != "Networking",
                        status_changed_at=now,
                    )
                    assets[code].append(asset)

        it, phys, media = assets["it"], assets["phys"], assets["media"]
        # lifecycle variety
        it[-1].status = AssetStatus.RETIRED
        it[-1].save()
        media[-1].status = AssetStatus.LOST
        media[-1].save()

        # loans: active, due soon, overdue (historical rows), returned
        loans.issue_loan(
            people["it.staff"],
            it[0],
            people["student.ali"],
            now + dt.timedelta(days=5),
            checkout_notes="Charger included",
        )
        loans.issue_loan(people["it.staff"], it[1], people["student.maya"], now + dt.timedelta(hours=20))
        loans.issue_loan(people["media.staff"], media[0], people["student.noah"], now + dt.timedelta(days=2))
        overdue = loans.issue_loan(people["phys.staff"], phys[0], people["student.maya"], now + dt.timedelta(hours=1))
        Loan.objects.filter(pk=overdue.pk).update(
            issued_at=now - dt.timedelta(days=9), due_at=now - dt.timedelta(days=2)
        )
        returned = loans.issue_loan(people["media.staff"], media[1], people["prof.sara"], now + dt.timedelta(days=1))
        loans.return_loan(people["media.staff"], returned, "good", "Returned early")

        # reservations: pending, approved, rejected
        def window(day, hour, length):
            start = now + dt.timedelta(days=day)
            start = start.replace(hour=hour)
            return start, start + dt.timedelta(hours=length)

        r1 = reservations.request_reservation(
            people["student.ali"], media[2], *window(2, 9, 3), "Thesis interview filming"
        )
        reservations.request_reservation(people["prof.sara"], media[3], *window(3, 13, 4), "Guest lecture recording")
        r3 = reservations.request_reservation(
            people["student.maya"], phys[4], *window(1, 10, 2), "Optics lab practical"
        )
        reservations.approve(people["phys.staff"], r3)
        reservations.request_reservation(people["student.maya"], it[4], *window(4, 8, 6), "Field data collection")
        r5 = reservations.request_reservation(people["student.noah"], media[2], *window(5, 9, 2), "Club event")
        reservations.reject(people["media.manager"], r5, "Equipment reserved for exam recordings that week.")
        reservations.approve(people["media.manager"], r1)

        # maintenance
        t1 = maintenance.open_ticket(
            people["it.staff"],
            it[6],
            title="Battery swelling",
            description="Bottom case lifts on the left side.",
            priority="critical",
            assignee=people["it.staff"],
        )
        maintenance.transition(people["it.staff"], t1, "in_progress", note="Ordered replacement battery")
        maintenance.open_ticket(people["phys.staff"], phys[8], title="Calibration due", priority="medium")
        t3 = maintenance.open_ticket(people["media.staff"], media[5], title="Lens autofocus stutter", priority="high")
        maintenance.transition(
            people["media.staff"], t3, "resolved", resolution_notes="Firmware update fixed AF.", cost=Decimal("0")
        )
        maintenance.open_ticket(
            people["student.ali"],
            media[6],
            title="Projector fan is loud",
            description="Reported after a lecture.",
            priority="low",
        )

        total = sum(len(v) for v in assets.values())
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(depts)} departments, {len(people) + 1} users, {total} assets. "
                f"Log in as admin, it.manager, it.staff or student.ali (password from --password / CAH_SEED_PASSWORD)."
            )
        )
        del admin
