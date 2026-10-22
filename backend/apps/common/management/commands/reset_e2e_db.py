"""Drop and recreate the throwaway end-to-end test database.

Refuses to touch any database whose name does not end in ``_e2e`` so that it
can never be pointed at development or production data.
"""

import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from psycopg import sql


class Command(BaseCommand):
    help = "Recreate the <name>_e2e database used by Playwright."

    def add_arguments(self, parser):
        parser.add_argument("--database-name", required=True)

    def handle(self, *args, database_name: str, **options):
        if not database_name.endswith("_e2e"):
            raise CommandError("Refusing: the database name must end with '_e2e'.")
        db = settings.DATABASES["default"]
        conn = psycopg.connect(
            dbname="postgres",
            user=db["USER"],
            password=db["PASSWORD"],
            host=db["HOST"],
            port=db["PORT"],
            autocommit=True,
        )
        with conn:
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database_name)))
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name)))
        self.stdout.write(f"Recreated {database_name}")
