"""Unit tests: SQL script structure and repository packaging hygiene."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from retailiq.oltp.analytics import parse_queries
from retailiq.oltp.load import load_steps, schema_scripts

ROOT = Path(__file__).resolve().parents[3]


def test_schema_scripts_run_in_order_and_are_idempotent():
    names = [p.name for p in schema_scripts()]
    assert names == sorted(names) and names[0].startswith("01_")
    for p in schema_scripts():
        text = p.read_text(encoding="utf-8")
        creates = re.findall(r"CREATE (TABLE|INDEX|SCHEMA|EXTENSION) (?!IF NOT EXISTS)", text)
        assert not creates, f"{p.name} has non-idempotent CREATE statements: {creates}"


def test_load_steps_cover_every_table_in_dependency_order():
    steps = [name for name, _ in load_steps()]
    assert steps.index("division") < steps.index("category") < steps.index("subcategory") < steps.index("segment")
    assert steps.index("product") < steps.index("sales_line") and steps.index("store") < steps.index("inventory_state")
    for name, sql in load_steps():
        if name in ("sales_line", "inventory_state"):
            assert "ON CONFLICT" in sql and "%(batch_id)s" in sql


def test_analytics_queries_parse_and_use_windows():
    pg = parse_queries()
    lake = parse_queries(ROOT / "Scripts" / "sql" / "lakehouse" / "gold_analytics.sql")
    assert len(pg) >= 10 and len(lake) >= 10
    text = " ".join(q for _, _, q in pg + lake)
    for feature in ("OVER (", "PARTITION BY", "LAG(", "RANK()", "ROLLUP", "ROWS BETWEEN", "FILTER (WHERE"):
        assert feature in text, feature


def test_no_secrets_or_data_files_are_tracked():
    try:
        # git is resolved from PATH on developer machines and CI runners.
        result = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True)  # noqa: S607
        tracked = [f for f in result.stdout.split("\x00") if f]  # NUL-separated: names may contain spaces
    except (OSError, subprocess.CalledProcessError):
        return  # not a git checkout (e.g., unpacked submission archive)
    forbidden = [f for f in tracked if re.search(r"(^|/)\.env$|\.tfstate|credentials.*\.json|pg_password|\.pem$", f)]
    assert not forbidden, forbidden
    big_csv = [
        f
        for f in tracked
        if f.endswith(".csv") and not f.startswith("Scripts/tests/fixtures/") and not f.startswith("Docs/")
    ]
    assert not big_csv, big_csv
    patterns = re.compile(
        r"(AKIA[0-9A-Z]{16}|-----BEGIN (RSA |EC )?PRIVATE KEY-----|ghp_[A-Za-z0-9]{36}|"
        r"\"private_key\":\s*\"-----)"
    )
    for f in tracked:
        path = ROOT / f
        if path.suffix in {".py", ".sql", ".md", ".yml", ".yaml", ".tf", ".sh", ".toml", ".txt", ".example"}:
            assert not patterns.search(path.read_text(encoding="utf-8", errors="ignore")), f
