"""Shared test configuration.

Tests never touch the full-data Lakehouse or the main database. Every test session gets
its own temporary data root, the SHA-256 pinned fixture files and fixture manifest, and
(for PostgreSQL tests) a dedicated test database named by RETAILIQ_TEST_PG_DATABASE.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def fixture_env(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    root = tmp_path_factory.mktemp("retailiq")
    env = {
        "RETAILIQ_DATA_ROOT": str(root / "data"),
        "RETAILIQ_REPORTS_DIR": str(root / "reports"),
        "RETAILIQ_SOURCE_MODE": "local",
        "RETAILIQ_SOURCE_DIR": str(FIXTURES),
        "RETAILIQ_SOURCE_MANIFEST": str(FIXTURES / "fixture_manifest.yaml"),
        "RETAILIQ_SHUFFLE_PARTITIONS": "4",
        "RETAILIQ_SPARK_DRIVER_MEMORY": "2g",
    }
    test_db = os.environ.get("RETAILIQ_TEST_PG_DATABASE")
    if test_db:
        env["RETAILIQ_PG_DATABASE"] = test_db
    else:
        # No test database configured: point at an unreachable port so reconciliation reports
        # PostgreSQL as NOT_CHECKED instead of reading any real database.
        env["RETAILIQ_PG_HOST"] = "127.0.0.1"
        env["RETAILIQ_PG_PORT"] = "1"
    os.environ.update(env)
    return env


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip PostgreSQL tests unless a test database is configured."""
    if os.environ.get("RETAILIQ_TEST_PG_DATABASE"):
        return
    skip = pytest.mark.skip(reason="set RETAILIQ_TEST_PG_DATABASE (and RETAILIQ_PG_*) to run PostgreSQL tests")
    for item in items:
        if "postgres" in item.keywords:
            item.add_marker(skip)
