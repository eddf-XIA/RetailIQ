"""Unit tests: acquisition integrity, data contracts and configuration."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pandas as pd
import pytest
from retailiq.config import load_settings
from retailiq.ingest import acquire as A
from retailiq.pipeline import load_env_file
from retailiq.quality import contracts as C

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def test_batch_id_is_deterministic_and_order_independent():
    assert A.batch_id_for(["b", "a"]) == A.batch_id_for(["a", "b"])
    assert A.batch_id_for(["a", "b"]) != A.batch_id_for(["a", "c"])
    assert A.batch_id_for(["x"]).startswith("mendeley-27x8mjm8k4-v1-")


def test_child_path_handles_local_and_object_store():
    assert A.child_path("gs://bucket/landing", "f.csv") == "gs://bucket/landing/f.csv"
    assert Path(A.child_path("landing", "f.csv")) == Path("landing/f.csv")


def test_pinned_manifest_matches_published_contract():
    import yaml

    m = yaml.safe_load(A.MANIFEST_PATH.read_text(encoding="utf-8"))
    files = {f["name"]: f for f in m["files"]}
    assert m["dataset"]["doi"] == "10.17632/27x8mjm8k4.1"
    assert m["dataset"]["license"] == "CC BY 4.0"
    assert files["retail_sales_ml_apl.csv"]["expected_rows"] == 125751
    assert files["retail_inventory_ml_apl.csv"]["sha256"].startswith("c765678a")


def _local_settings(tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RETAILIQ_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("RETAILIQ_SOURCE_MODE", "local")
    monkeypatch.setenv("RETAILIQ_SOURCE_DIR", str(source))
    monkeypatch.setenv("RETAILIQ_SOURCE_MANIFEST", str(FIX / "fixture_manifest.yaml"))
    return load_settings()


def test_local_acquisition_verifies_and_is_idempotent(tmp_path, monkeypatch):
    settings = _local_settings(tmp_path, FIX, monkeypatch)
    first = A.acquire(settings)
    assert {f["reused_existing"] for f in first["files"]} == {False}
    second = A.acquire(settings)
    assert {f["reused_existing"] for f in second["files"]} == {True}
    assert first["batch_id"] == second["batch_id"]
    assert A.read_landing_manifest(settings)["batch_id"] == first["batch_id"]


def test_tampered_source_is_rejected(tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    for f in FIX.glob("*.csv"):
        shutil.copy(f, src / f.name)
    with (src / "retail_sales_ml_apl.csv").open("ab") as fh:
        fh.write(b"tampered\n")
    settings = _local_settings(tmp_path, src, monkeypatch)
    with pytest.raises(A.SourceIntegrityError):
        A.acquire(settings)


def test_fixture_contracts_validate():
    for entity, name in (("sales", "retail_sales_ml_apl.csv"), ("inventory", "retail_inventory_ml_apl.csv")):
        df = C.load_typed(str(FIX / name), entity)
        assert len(df) > 1000


def test_sentinel_end_date_becomes_open_interval():
    raw = C.read_raw_strings(str(FIX / "retail_inventory_ml_apl.csv"), "inventory")
    typed, failures = C.cast_typed(raw, "inventory")
    assert sum(failures.values()) == 0
    sentinel = raw["End Date"] == C.OPEN_END_SENTINEL
    assert typed.loc[sentinel, "end_date"].isna().all()
    assert typed["is_open_interval"].sum() == sentinel.sum() > 0


def test_contract_rejects_bad_types_and_return_sign():
    raw = C.read_raw_strings(str(FIX / "retail_sales_ml_apl.csv"), "sales").head(20).copy()
    raw.loc[raw.index[0], "Transaction Date"] = "2025/13/45"
    _, failures = C.cast_typed(raw, "sales")
    assert failures["transaction_date"] == 1
    raw = C.read_raw_strings(str(FIX / "retail_sales_ml_apl.csv"), "sales").head(20).copy()
    raw.loc[raw.index[0], "Is Return"] = "1"  # a return with positive quantity violates the sign rule
    typed, _ = C.cast_typed(raw, "sales")
    with pytest.raises(C.ContractViolation):
        C.validate(typed, "sales")


def test_header_mismatch_is_a_contract_violation(tmp_path):
    bad = tmp_path / "bad.csv"
    pd.DataFrame({"a": [1]}).to_csv(bad, index=False)
    with pytest.raises(C.ContractViolation):
        C.read_raw_strings(str(bad), "sales")


def test_env_file_loader_strips_quotes_and_keeps_existing(tmp_path, monkeypatch):
    env = tmp_path / "x.env"
    env.write_text('RETAILIQ_TEST_A="quoted value"\n# comment\nRETAILIQ_TEST_B=keep\n', encoding="utf-8")
    monkeypatch.setenv("RETAILIQ_TEST_B", "existing")
    monkeypatch.delenv("RETAILIQ_TEST_A", raising=False)
    load_env_file(str(env))
    assert os.environ["RETAILIQ_TEST_A"] == "quoted value"
    assert os.environ["RETAILIQ_TEST_B"] == "existing"


def test_password_file_takes_precedence(tmp_path, monkeypatch):
    pw = tmp_path / "pw"
    pw.write_text("from-file\n", encoding="utf-8")
    monkeypatch.setenv("RETAILIQ_PG_PASSWORD_FILE", str(pw))
    monkeypatch.setenv("RETAILIQ_PG_PASSWORD", "from-env")
    s = load_settings()
    assert s.postgres.password == "from-file"  # noqa: S105 - test value, not a credential
    assert "from-file" not in repr(s.postgres)  # secrets are excluded from repr / logs


def test_conninfo_escapes_quotes_and_backslashes():
    import psycopg
    from retailiq.config import PostgresSettings

    tricky = "a'b\\c d"
    info = PostgresSettings(password=tricky).conninfo()
    assert psycopg.conninfo.conninfo_to_dict(info)["password"] == tricky
