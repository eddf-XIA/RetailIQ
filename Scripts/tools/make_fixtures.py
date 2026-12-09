"""Build the small test fixtures from the landed source files.

    python Scripts/tools/make_fixtures.py

Keeps every source line for 3 stores x the 30 best-selling SKUs in those stores, verbatim
(byte-for-byte), so the fixtures exercise the real formats: 9999-12-31 sentinels, negative
on-hand, returns, decimal text. Writes Scripts/tests/fixtures/*.csv plus a source manifest
with their SHA-256 digests. Data: Smith (2026), doi:10.17632/27x8mjm8k4.1, CC BY 4.0.
"""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "landing" / "mendeley_27x8mjm8k4_v1"
OUT = ROOT / "Scripts" / "tests" / "fixtures"
STORES = {"STR-1006", "STR-1010", "STR-1198"}
N_SKUS = 30


def _rows(path: Path) -> tuple[str, list[tuple[dict, str]]]:
    with path.open(encoding="utf-8", newline="") as fh:
        lines = fh.read().splitlines(keepends=True)
    header = lines[0]
    names = next(csv.reader([header]))
    return header, [(dict(zip(names, next(csv.reader([ln])), strict=True)), ln) for ln in lines[1:]]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    s_head, sales = _rows(SRC / "retail_sales_ml_apl.csv")
    i_head, inv = _rows(SRC / "retail_inventory_ml_apl.csv")
    units = Counter()
    for r, _ in sales:
        if r["Store"] in STORES and r["Is Return"] == "0":
            units[r["Product No"]] += float(r["Qty Sold"])
    # Top SKUs per division so every division is represented.
    division = {r["Product No"]: r["Product Division"] for r, _ in sales}
    skus: set[str] = set()
    for div in sorted(set(division.values())):
        ranked = [p for p, _ in units.most_common() if division[p] == div]
        skus.update(ranked[: N_SKUS // 3])
    files = []
    for name, head, rows, entity in (
        ("retail_sales_ml_apl.csv", s_head, sales, "sales"),
        ("retail_inventory_ml_apl.csv", i_head, inv, "inventory"),
    ):
        keep = [ln for r, ln in rows if r["Store"] in STORES and r["Product No"] in skus]
        data = (head + "".join(keep)).encode("utf-8")
        (OUT / name).write_bytes(data)
        files.append(
            {
                "name": name,
                "entity": entity,
                "mendeley_file_id": "fixture",
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "expected_rows": len(keep),
                "expected_columns": len(next(csv.reader([head]))),
            }
        )
        print(f"{name}: {len(keep)} rows")
    manifest = yaml.safe_load((ROOT / "Scripts" / "retailiq" / "ingest" / "source_manifest.yaml").read_text())
    manifest["dataset"]["note"] = "Test fixture: verbatim subset of 3 stores x 30 SKUs of the source files"
    manifest["files"] = files
    (OUT / "fixture_manifest.yaml").write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")


if __name__ == "__main__":
    main()
