"""Explicit, order-independent setup for disposable PostgreSQL tests.

Never use a real database URL for this test suite. CI provides a fresh
PostgreSQL service; migration replay is exercised by the migration test.
"""
import os
from pathlib import Path

import psycopg
import pytest


@pytest.fixture(scope="session")
def migrated_postgres():
    url = os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL")
    directory = Path(__file__).resolve().parent.parent / "migrations"
    migrations = sorted(directory.glob("[0-9][0-9][0-9]_*.sql"))
    assert [p.name[:3] for p in migrations] == [f"{i:03d}" for i in range(1, 11)]
    with psycopg.connect(url, autocommit=True) as conn:
        # Never initialize an existing database from this fixture. The test
        # session owns a fresh CI database and invokes the fixture once.
        assert conn.execute("SELECT to_regclass('public.evo_workspaces')").fetchone() == (None,), (
            "Migration tests require a fresh disposable PostgreSQL database"
        )
        for path in migrations:
            conn.execute(path.read_text(), prepare=False)
    return url
