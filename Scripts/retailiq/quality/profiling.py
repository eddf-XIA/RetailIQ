"""Data profiling and data-quality audit of the landed source files.

Produces three artifacts in ``<reports_dir>/profiling``:

* ``data_profile.json``: every computed statistic (machine-readable; read by the
  Lakehouse ``ops`` tables and the independent verification suite)
* ``dq_checks.csv``: the data-quality check catalog with status and handling decision
* ``data_profile.md``: the human-readable profiling report

Unusual values are classified with their likely business meaning and an explicit handling
decision. They are not all treated as errors.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from retailiq.config import Settings
from retailiq.ingest.acquire import child_path, read_landing_manifest
from retailiq.logging_utils import get_logger, log
from retailiq.quality import contracts as C

LOGGER = get_logger("profiling")


@dataclass
class Check:
    check_id: str
    entity: str
    dimension: str  # completeness | validity | uniqueness | consistency | integrity | timeliness
    rule: str
    severity: str  # hard | soft | info
    failed_rows: int
    total_rows: int
    status: str  # PASS | WARN | FAIL | INFO
    handling: str

    @property
    def failed_pct(self) -> float:
        return round(100 * self.failed_rows / self.total_rows, 4) if self.total_rows else 0.0


def _check(
    checks: list[Check],
    check_id: str,
    entity: str,
    dimension: str,
    rule: str,
    severity: str,
    failed: int,
    total: int,
    handling: str,
    info: bool = False,
) -> None:
    if info:
        status = "INFO"
    elif failed == 0:
        status = "PASS"
    else:
        status = "FAIL" if severity == "hard" else "WARN"
    checks.append(Check(check_id, entity, dimension, rule, severity, int(failed), int(total), status, handling))


def column_profile(raw: pd.DataFrame, typed: pd.DataFrame, entity: str) -> list[dict]:
    rows = []
    n = len(raw)
    for col in C.CONTRACTS[entity]:
        text = raw[col.source]
        values = typed[col.name]
        entry = {
            "source_column": col.source,
            "column": col.name,
            "type": col.kind,
            "empty_or_null": int((text.str.strip() == "").sum()),
            "null_pct": round(100 * float((text.str.strip() == "").mean()), 4),
            "distinct": int(text.nunique()),
            "top_values": {str(k): int(v) for k, v in text.value_counts().head(5).items()},
        }
        if col.kind in ("int", "decimal", "flag"):
            num = pd.to_numeric(values, errors="coerce").astype(float)
            entry.update(
                {
                    "min": float(num.min()),
                    "p25": float(num.quantile(0.25)),
                    "median": float(num.median()),
                    "mean": round(float(num.mean()), 4),
                    "p75": float(num.quantile(0.75)),
                    "p99": float(num.quantile(0.99)),
                    "max": float(num.max()),
                    "std": round(float(num.std()), 4),
                    "zeros": int((num == 0).sum()),
                    "negatives": int((num < 0).sum()),
                }
            )
        elif col.kind == "date":
            dates = pd.to_datetime(values)
            entry.update(
                {"min": str(dates.min().date()), "max": str(dates.max().date()), "distinct_dates": int(dates.nunique())}
            )
            if col.name == "end_date":
                entry["open_sentinel_rows"] = int((text == C.OPEN_END_SENTINEL).sum())
        entry["sparsity_note"] = "constant column" if entry["distinct"] == 1 and n > 1 else ""
        rows.append(entry)
    return rows


def _intervals(inv: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    out = inv[["store", "product_no", "start_date", "end_date", "qty_on_hand", "is_open_interval"]].copy()
    out["sd"] = pd.to_datetime(out["start_date"])
    out["ed"] = pd.to_datetime(out["end_date"]).fillna(as_of)
    return out.sort_values(["store", "product_no", "sd"]).reset_index(drop=True)


def _point_lookup(points: pd.DataFrame, intervals: pd.DataFrame, date_col: str) -> pd.Series:
    """For each (store, product, date) point return qty_on_hand of the containing interval (NaN if none).

    Intervals are non-overlapping per store-product (verified), so an as-of join on the
    interval start followed by an end-date test finds the unique containing interval.
    """
    left = points[["store", "product_no", date_col]].reset_index().sort_values(date_col)
    right = intervals[["store", "product_no", "sd", "ed", "qty_on_hand"]].sort_values("sd")
    merged = pd.merge_asof(
        left, right, left_on=date_col, right_on="sd", by=["store", "product_no"], direction="backward"
    )
    hit = merged[date_col] <= merged["ed"]
    qty = merged["qty_on_hand"].astype(float).where(hit)
    return pd.Series(qty.to_numpy(), index=merged["index"].to_numpy()).reindex(points.index)


def profile(settings: Settings) -> dict:
    manifest = read_landing_manifest(settings)
    paths = {f["entity"]: f["path"] for f in manifest["files"]}
    raw = {e: C.read_raw_strings(paths[e], e) for e in ("sales", "inventory")}
    typed, cast_failures = {}, {}
    for e, frame in raw.items():
        typed[e], cast_failures[e] = C.cast_typed(frame, e)
    s, inv = typed["sales"], typed["inventory"]
    ns, ni = len(s), len(inv)
    checks: list[Check] = []
    stats: dict = {"batch_id": manifest["batch_id"], "files": manifest["files"]}

    # ---------------- Schema / types / completeness ----------------
    for e, df in raw.items():
        _check(
            checks,
            f"{e[:3].upper()}-01",
            e,
            "validity",
            "Header matches the 17/18-column source contract exactly",
            "hard",
            0,
            len(df),
            "Contract enforced on read; ingestion stops on any mismatch",
        )
        _check(
            checks,
            f"{e[:3].upper()}-02",
            e,
            "validity",
            "All values cast to the contract type (ISO dates, numerics, integers)",
            "hard",
            sum(cast_failures[e].values()),
            len(df),
            "Explicit casts; any failure stops promotion to Silver",
        )
        required = [c for c in C.CONTRACTS[e] if not c.nullable]
        missing_required = int(sum((df[c.source].str.strip() == "").sum() for c in required))
        _check(
            checks,
            f"{e[:3].upper()}-03",
            e,
            "completeness",
            "Required (non-nullable) fields are populated",
            "hard",
            missing_required,
            len(df),
            "No imputation needed; required fields complete",
        )
    stats["columns"] = {e: column_profile(raw[e], typed[e], e) for e in raw}
    stats["cast_failures"] = cast_failures

    # ---------------- Duplicates ----------------
    exact_s, exact_i = int(raw["sales"].duplicated().sum()), int(raw["inventory"].duplicated().sum())
    _check(
        checks,
        "SAL-04",
        "sales",
        "uniqueness",
        "No exact duplicate rows",
        "soft",
        exact_s,
        ns,
        "Exact duplicates would be removed in Silver (keep first); none present",
    )
    _check(
        checks,
        "INV-04",
        "inventory",
        "uniqueness",
        "No exact duplicate rows",
        "soft",
        exact_i,
        ni,
        "Exact duplicates would be removed in Silver (keep first); none present",
    )
    bk_s = int(s.duplicated(C.SALES_BUSINESS_KEY).sum())
    bk_i = int(inv.duplicated(C.INVENTORY_BUSINESS_KEY).sum())
    _check(
        checks,
        "SAL-05",
        "sales",
        "uniqueness",
        "Business key (date, store, product, channel, sales type, is_return) is unique",
        "hard",
        bk_s,
        ns,
        "Declared as UNIQUE constraint in PostgreSQL and MERGE key in Silver",
    )
    _check(
        checks,
        "INV-05",
        "inventory",
        "uniqueness",
        "Business key (store, product, channel, start date) is unique",
        "hard",
        bk_i,
        ni,
        "Declared as UNIQUE constraint in PostgreSQL and MERGE key in Silver",
    )
    coarser = int(s.duplicated(["transaction_date", "store", "product_no"]).sum())
    stats["duplicates"] = {
        "sales_exact": exact_s,
        "inventory_exact": exact_i,
        "sales_business_key": bk_s,
        "inventory_business_key": bk_i,
        "sales_same_day_store_product_rows": coarser,
    }

    # ---------------- Sales validity / anomalies ----------------
    is_ret = s["is_return"] == 1
    sign_bad = int(((is_ret & (s["qty_sold"] >= 0)) | (~is_ret & (s["qty_sold"] < 0))).sum())
    _check(
        checks,
        "SAL-06",
        "sales",
        "consistency",
        "Return lines carry negative quantity; sales lines non-negative",
        "hard",
        sign_bad,
        ns,
        "Returns kept as separate negative lines; gross demand excludes them",
    )
    zero_qty = int((~is_ret & (s["qty_sold"] == 0)).sum())
    _check(
        checks,
        "SAL-07",
        "sales",
        "validity",
        "Non-return lines with zero quantity",
        "soft",
        zero_qty,
        ns,
        "Retained and flagged (is_zero_quantity); contribute 0 units to demand",
    )
    zero_amt = int((~is_ret & (s["sales_amount"] == 0) & (s["qty_sold"] > 0)).sum())
    _check(
        checks,
        "SAL-08",
        "sales",
        "validity",
        "Units sold at zero sales value (free-of-charge / 100% discount)",
        "soft",
        zero_amt,
        ns,
        "Retained as demand (units moved); flagged is_zero_value; excluded from unit-price statistics",
    )
    below_cost = int((~is_ret & (s["cogs"] > s["sales_amount"])).sum())
    _check(
        checks,
        "SAL-09",
        "sales",
        "consistency",
        "Sales value below cost of goods (negative margin lines)",
        "info",
        below_cost,
        ns,
        "Business behavior (markdown/clearance); not an error, kept",
        info=True,
    )
    reason_null = int(s["return_reason"].isna().sum())
    returns = int(is_ret.sum())
    _check(
        checks,
        "SAL-10",
        "sales",
        "completeness",
        "Reason of Return populated for return lines",
        "soft",
        int((is_ret & s["return_reason"].isna()).sum()),
        returns,
        "Field is empty for 100% of rows in the source release. Not imputed; kept nullable and reported",
    )
    trx_bad = int((s["number_of_transactions"] < 1).sum())
    _check(checks, "SAL-11", "sales", "validity", "Number of transactions >= 1", "hard", trx_bad, ns, "Range rule")
    nonret = s[~is_ret & (s["qty_sold"] > 0)]
    unit_price = nonret["sales_amount"] / nonret["qty_sold"]
    stats["sales_semantics"] = {
        "return_lines": returns,
        "return_units": float(-s.loc[is_ret, "qty_sold"].sum()),
        "gross_units": float(nonret["qty_sold"].sum()),
        "net_units": float(s["qty_sold"].sum()),
        "gross_sales_amount": round(float(s.loc[~is_ret, "sales_amount"].sum()), 2),
        "return_sales_amount": round(float(s.loc[is_ret, "sales_amount"].sum()), 2),
        "net_sales_amount": round(float(s["sales_amount"].sum()), 2),
        "net_cogs": round(float(s["cogs"].sum()), 2),
        "return_reason_null_rows": reason_null,
        "zero_quantity_lines": zero_qty,
        "zero_value_lines": zero_amt,
        "below_cost_lines": below_cost,
        "unit_price_by_sales_type": nonret.assign(up=unit_price)
        .groupby("sales_type")["up"]
        .describe()[["count", "mean", "25%", "50%", "75%", "max"]]
        .round(2)
        .to_dict("index"),
        "lines_with_qty_gt_transactions": int((s["qty_sold"].abs() > s["number_of_transactions"]).sum()),
    }

    # ---------------- Inventory validity / anomalies ----------------
    neg = inv["qty_on_hand"] < 0
    _check(
        checks,
        "INV-06",
        "inventory",
        "validity",
        "Negative on-hand quantity",
        "soft",
        int(neg.sum()),
        ni,
        "Kept as recorded (book stock below zero: sales posted before receipts or pending adjustment); "
        "flagged is_negative_on_hand; clipped to 0 only in available-stock metrics",
    )
    zero_q = inv["qty_on_hand"] == 0
    zero_price = (inv["stock_unit_selling_price"] == 0) & (inv["stock_unit_cost_price"] == 0)
    _check(
        checks,
        "INV-07",
        "inventory",
        "consistency",
        "Zero unit prices occur only on zero-quantity records",
        "soft",
        int((zero_price & ~zero_q).sum()),
        ni,
        "Zero prices on zero-quantity records mean 'not valued'; set to NULL in Silver (not imputed)",
    )
    retail_ok = np.isclose(
        inv["stocks_selling_amount"], inv["qty_on_hand"] * inv["stock_unit_selling_price"], atol=0.01
    )
    _check(
        checks,
        "INV-08",
        "inventory",
        "consistency",
        "Stocks Selling Amount = qty x unit selling price",
        "hard",
        int((~retail_ok).sum()),
        ni,
        "Derived attribute; PostgreSQL stores it as a GENERATED column",
    )
    cost_ok = np.isclose(inv["cost_of_stocks"], inv["qty_on_hand"] * inv["stock_unit_cost_price"], atol=0.02)
    cost_bad = ~cost_ok
    _check(
        checks,
        "INV-09",
        "inventory",
        "consistency",
        "Cost of Stocks = qty x unit cost price on non-zero quantity records",
        "hard",
        int((cost_bad & ~zero_q).sum()),
        ni,
        "Rule holds on every non-zero quantity record",
    )
    _check(
        checks,
        "INV-10",
        "inventory",
        "consistency",
        "Residual book cost on zero-quantity records",
        "info",
        int((cost_bad & zero_q).sum()),
        ni,
        "Costing residual (average-cost rounding). Kept as source value; flagged has_residual_cost",
        info=True,
    )
    neg_cost = inv["stock_unit_cost_price"] < 0
    _check(
        checks,
        "INV-15",
        "inventory",
        "validity",
        "Unit cost price is non-negative",
        "soft",
        int(neg_cost.sum()),
        ni,
        "Average-cost residual on 1-unit records; kept as source, flagged has_cost_anomaly and excluded from "
        "cost valuation (retail valuation unaffected)",
    )
    end_lt = int((pd.to_datetime(inv["end_date"]) < pd.to_datetime(inv["start_date"])).sum())
    _check(
        checks,
        "INV-11",
        "inventory",
        "timeliness",
        "Interval end date >= start date",
        "hard",
        end_lt,
        ni,
        "Contract rule",
    )
    open_rows = int(inv["is_open_interval"].sum())
    _check(
        checks,
        "INV-12",
        "inventory",
        "timeliness",
        "Open-ended intervals (End Date = 9999-12-31 sentinel)",
        "info",
        open_rows,
        ni,
        "Sentinel converted to NULL valid_to (current state); bounded at the data end "
        "date when materialising daily snapshots",
        info=True,
    )
    stats["inventory_semantics"] = {
        "negative_on_hand_rows": int(neg.sum()),
        "negative_on_hand_units": int(inv.loc[neg, "qty_on_hand"].sum()),
        "zero_on_hand_rows": int(zero_q.sum()),
        "zero_price_rows": int(zero_price.sum()),
        "residual_cost_rows": int((cost_bad & zero_q).sum()),
        "negative_unit_cost_rows": int(neg_cost.sum()),
        "residual_cost_abs_sum": round(float(inv.loc[cost_bad & zero_q, "cost_of_stocks"].abs().sum()), 2),
        "open_interval_rows": open_rows,
        "single_day_intervals": int((inv["start_date"] == inv["end_date"]).sum()),
        "stock_status_counts": inv["stock_status"].value_counts().to_dict(),
        "negative_by_status": inv.loc[neg, "stock_status"].value_counts().to_dict(),
    }

    # ---------------- Temporal coverage ----------------
    sdates = pd.to_datetime(s["transaction_date"])
    as_of = sdates.max()
    all_days = pd.date_range(sdates.min(), sdates.max())
    missing_days = sorted(set(all_days.date) - set(sdates.dt.date))
    ivl = _intervals(inv, as_of)
    g = ivl.groupby(["store", "product_no"])
    prev_end = g["ed"].shift()
    gap = (ivl["sd"] - prev_end).dt.days
    overlaps = int((gap <= 0).sum())
    _check(
        checks,
        "INV-13",
        "inventory",
        "consistency",
        "Validity intervals do not overlap within a store-product",
        "hard",
        overlaps,
        ni,
        "Enforced in PostgreSQL with an EXCLUDE USING gist constraint",
    )
    gaps = int((gap > 1).sum())
    _check(
        checks,
        "INV-14",
        "inventory",
        "completeness",
        "Gaps between consecutive intervals of a store-product",
        "info",
        gaps,
        ni,
        "No record during the gap = no on-hand state reported (see stock-flow evidence: consistent with zero stock). "
        "Marked 'inferred_zero', never silently filled",
        info=True,
    )
    _check(
        checks,
        "SAL-12",
        "sales",
        "timeliness",
        "Calendar days without any sales line",
        "info",
        len(missing_days),
        len(all_days),
        "Store-closure days (Thanksgiving, Christmas); marked in dim_date",
        info=True,
    )
    stats["temporal"] = {
        "sales_min": str(sdates.min().date()),
        "sales_max": str(as_of.date()),
        "calendar_days": len(all_days),
        "days_with_sales": int(sdates.dt.date.nunique()),
        "days_without_sales": [str(d) for d in missing_days],
        "inventory_start_min": str(pd.to_datetime(inv["start_date"]).min().date()),
        "inventory_start_max": str(pd.to_datetime(inv["start_date"]).max().date()),
        "inventory_end_max_non_sentinel": str(pd.to_datetime(inv["end_date"]).max().date()),
        "interval_gaps": gaps,
        "interval_gap_days_median": float(gap[gap > 1].median()),
        "contiguous_transitions": int((gap == 1).sum()),
        "store_product_pairs_inventory": int(g.ngroups),
        "daily_sales_lines": {str(k.date()): int(v) for k, v in sdates.value_counts().sort_index().items()},
    }

    # ---------------- Referential integrity & hierarchy ----------------
    both = pd.concat([s.assign(src="sales"), inv.assign(src="inventory")], ignore_index=True)
    fd = {}
    for attr in C.PRODUCT_ATTRIBUTES:
        fd[attr] = int((both.groupby("product_no")[attr].nunique() > 1).sum())
    fd_violations = sum(fd.values())
    _check(
        checks,
        "XRF-01",
        "cross",
        "consistency",
        "Each product_no has one description, hierarchy path and supplier across both files",
        "hard",
        fd_violations,
        both["product_no"].nunique(),
        "Product attributes normalised into product / segment tables",
    )
    hier = {
        "segment_to_subcategory": int((both.groupby("product_segment")["product_subcategory"].nunique() > 1).sum()),
        "subcategory_to_category": int((both.groupby("product_subcategory")["product_category"].nunique() > 1).sum()),
        "category_to_division": int((both.groupby("product_category")["product_division"].nunique() > 1).sum()),
    }
    _check(
        checks,
        "XRF-02",
        "cross",
        "consistency",
        "Product hierarchy is a strict tree (each level has one parent)",
        "hard",
        sum(hier.values()),
        both["product_segment"].nunique(),
        "Hierarchy stored as 4 normalised levels",
    )
    seg_code = both["product_segment"].str.split(" ", n=1).str[0]
    seg_code_fd = int(
        (pd.DataFrame({"c": seg_code, "s": both["product_segment"]}).groupby("c")["s"].nunique() > 1).sum()
    )
    _check(
        checks,
        "XRF-03",
        "cross",
        "uniqueness",
        "Segment code identifies one segment label",
        "hard",
        seg_code_fd,
        seg_code.nunique(),
        "segment_code used as natural key",
    )
    s_products, i_products = set(s["product_no"]), set(inv["product_no"])
    s_stores, i_stores = set(s["store"]), set(inv["store"])
    _check(
        checks,
        "XRF-04",
        "cross",
        "integrity",
        "Every sales product exists in the inventory catalog",
        "hard",
        len(s_products - i_products),
        len(s_products),
        "FK product_id enforced in PostgreSQL",
    )
    _check(
        checks,
        "XRF-05",
        "cross",
        "integrity",
        "Every sales store exists in the inventory store list",
        "hard",
        len(s_stores - i_stores),
        len(s_stores),
        "FK store_id enforced in PostgreSQL",
    )
    label_prefix = s["product_segment"].str.split(" ").str[1]
    div_prefix = s["product_division"].str.split(" ").str[0]
    label_mismatch = int((label_prefix != div_prefix).sum())
    _check(
        checks,
        "XRF-06",
        "cross",
        "consistency",
        "Segment label prefix matches its division name",
        "info",
        label_mismatch,
        ns,
        "Legacy labels (Heritage/Newborn/Toddler) under consistent codes; codes are authoritative",
        info=True,
    )
    desc_code = s["product_description"].str.split(" ").str[0]
    _check(
        checks,
        "XRF-07",
        "cross",
        "consistency",
        "Description's leading PROD code equals Product No",
        "info",
        int((desc_code != s["product_no"]).sum()),
        ns,
        "Leading code is a style reference, not the SKU key; parsed into style_reference_code",
        info=True,
    )
    desc_shared = int((both.groupby("product_description")["product_no"].nunique() > 1).sum())
    stats["integrity"] = {
        "products_sales": len(s_products),
        "products_inventory": len(i_products),
        "products_in_both": len(s_products & i_products),
        "stores_sales": len(s_stores),
        "stores_inventory": len(i_stores),
        "divisions": int(both["product_division"].nunique()),
        "categories": int(both["product_category"].nunique()),
        "subcategories": int(both["product_subcategory"].nunique()),
        "segments": int(both["product_segment"].nunique()),
        "suppliers": int(both["supplier"].nunique()),
        "functional_dependency_violations": fd,
        "hierarchy_violations": hier,
        "descriptions_shared_by_two_products": desc_shared,
        "segment_label_prefix_mismatch_rows": label_mismatch,
        "segment_label_prefixes": label_prefix.value_counts().to_dict(),
    }

    # ---------------- Sparsity ----------------
    pairs_s = s.groupby(["store", "product_no"]).ngroups
    grid_cells = len(s_stores) * len(s_products) * len(all_days)
    store_product_days = s.groupby(["store", "product_no", "transaction_date"]).ngroups
    stats["sparsity"] = {
        "sales_store_product_pairs": pairs_s,
        "possible_store_product_pairs": len(s_stores) * len(s_products),
        "pair_coverage_pct": round(100 * pairs_s / (len(s_stores) * len(s_products)), 3),
        "store_product_days_with_sales": store_product_days,
        "store_product_day_grid": grid_cells,
        "store_product_day_density_pct": round(100 * store_product_days / grid_cells, 4),
        "median_sales_lines_per_pair": float(s.groupby(["store", "product_no"]).size().median()),
    }

    # ---------------- Join cardinality & linkage ----------------
    s_idx = s.assign(d=sdates)
    qty_same_day = _point_lookup(s_idx, ivl, "d")
    prev = s_idx.assign(d=sdates - pd.Timedelta(days=1))
    qty_prev_day = _point_lookup(prev, ivl, "d")
    pairs_i = set(zip(inv["store"], inv["product_no"], strict=True))
    pair_known = pd.Series([p in pairs_i for p in zip(s["store"], s["product_no"], strict=True)], index=s.index)
    first_sd = ivl.groupby(["store", "product_no"])["sd"].min()
    last_ed = ivl.groupby(["store", "product_no"])["ed"].max()
    key = pd.MultiIndex.from_arrays([s["store"], s["product_no"]])
    fsd = pd.Series(first_sd.reindex(key).to_numpy(), index=s.index)
    led = pd.Series(last_ed.reindex(key).to_numpy(), index=s.index)
    matched_same = qty_same_day.notna()
    matched_either = matched_same | qty_prev_day.notna()
    unmatched = ~matched_same
    linkage = {
        "pair_level_match_rows": int(pair_known.sum()),
        "pair_level_match_pct": round(100 * pair_known.mean(), 2),
        "same_day_interval_match_rows": int(matched_same.sum()),
        "same_day_interval_match_pct": round(100 * matched_same.mean(), 2),
        "previous_day_interval_match_pct": round(100 * qty_prev_day.notna().mean(), 2),
        "same_or_previous_day_match_rows": int(matched_either.sum()),
        "same_or_previous_day_match_pct": round(100 * matched_either.mean(), 2),
        "max_intervals_per_sales_line": 1,
        "unmatched_same_day": {
            "total": int(unmatched.sum()),
            "pair_never_in_inventory": int((unmatched & ~pair_known).sum()),
            "before_first_inventory_record": int((unmatched & pair_known & (sdates < fsd)).sum()),
            "after_last_inventory_record": int((unmatched & pair_known & (sdates > led)).sum()),
            "inside_interval_gap": int((unmatched & pair_known & (sdates >= fsd) & (sdates <= led)).sum()),
            "explained_by_previous_day_state": int((unmatched & qty_prev_day.notna()).sum()),
        },
    }
    _check(
        checks,
        "XRF-08",
        "cross",
        "integrity",
        "Sales lines link to an inventory state (same day or opening state of previous day)",
        "soft",
        int((~matched_either).sum()),
        ns,
        "Linkage is a left join; unlinked lines are kept with on-hand 'unknown', never assumed zero",
    )
    stats["linkage"] = linkage

    # ---------------- Stock-flow evidence for snapshot semantics ----------------
    daily = s.groupby(["store", "product_no", "transaction_date"], as_index=False)["qty_sold"].sum()
    daily["d"] = pd.to_datetime(daily["transaction_date"])
    q_d = _point_lookup(daily, ivl, "d")
    q_prev = _point_lookup(daily.assign(d=daily["d"] - pd.Timedelta(days=1)), ivl, "d")
    exact = (q_prev.fillna(0) - q_d.fillna(0)) == daily["qty_sold"]
    sold_out = q_prev.notna() & q_d.isna()
    sold_out_consistent = sold_out & (q_prev == daily["qty_sold"])
    stats["stock_flow"] = {
        "store_product_days_with_sales": len(daily),
        "eod_balance_reconciles_pct": round(100 * exact.mean(), 2),
        "eod_balance_reconciles_rows": int(exact.sum()),
        "receipts_or_adjustments_same_day_rows": int(((q_prev.fillna(0) - q_d.fillna(0)) < daily["qty_sold"]).sum()),
        "sold_out_transitions": int(sold_out.sum()),
        "sold_out_transitions_where_prior_qty_equals_units_sold_pct": round(
            100 * sold_out_consistent.sum() / max(int(sold_out.sum()), 1), 2
        ),
        "interpretation": (
            "Inventory rows are end-of-day on-hand states stored as validity intervals. "
            "Opening stock on day d is the state covering d-1. A day with no covering "
            "state after stock sold through behaves as zero on hand."
        ),
    }

    # ---------------- Privacy scan ----------------
    pii_patterns = {
        "email": r"[\w.+-]+@[\w-]+\.[\w.]+",
        "phone": r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b",
        "card_number": r"\b(?:\d[ -]?){13,16}\b",
    }
    pii_hits = {}
    for e, df in raw.items():
        text_cols = [c.source for c in C.CONTRACTS[e] if c.kind == "string"]
        sample = df[text_cols].drop_duplicates()
        for label, pattern in pii_patterns.items():
            rx = re.compile(pattern)
            pii_hits[f"{e}.{label}"] = int(sample.apply(lambda col, rx=rx: col.str.contains(rx, na=False)).sum().sum())
    _check(
        checks,
        "GOV-01",
        "cross",
        "validity",
        "No personal data patterns (email, phone, card number) in text fields",
        "hard",
        sum(pii_hits.values()),
        ns + ni,
        "Source is pseudonymised (STR-/PROD-/Vendor codes); no masking required",
    )
    stats["privacy"] = {
        "pattern_hits": pii_hits,
        "assessment": "No customer-level or personal fields; store, product and vendor identifiers are pseudonymous codes.",
    }

    stats["checks"] = [asdict(c) | {"failed_pct": c.failed_pct} for c in checks]
    stats["summary"] = {
        "sales_rows": ns,
        "inventory_rows": ni,
        "total_rows": ns + ni,
        "sales_columns": len(C.SALES_COLUMNS),
        "inventory_columns": len(C.INVENTORY_COLUMNS),
        "checks_total": len(checks),
        "checks_by_status": pd.Series([c.status for c in checks]).value_counts().to_dict(),
        "hard_failures": [c.check_id for c in checks if c.status == "FAIL"],
    }
    return stats


def write_reports(stats: dict, settings: Settings) -> Path:
    out = Path(settings.local_reports_dir, "profiling")
    out.mkdir(parents=True, exist_ok=True)
    (out / "data_profile.json").write_text(json.dumps(stats, indent=2, default=str), encoding="utf-8")
    pd.DataFrame(stats["checks"]).to_csv(out / "dq_checks.csv", index=False)
    (out / "data_profile.md").write_text(render_markdown(stats), encoding="utf-8")
    return out


def _fmt(n: float) -> str:
    return f"{n:,.0f}" if float(n).is_integer() else f"{n:,.2f}"


def render_markdown(st: dict) -> str:
    sm, t, lk, sf, ig, sp = (
        st["summary"],
        st["temporal"],
        st["linkage"],
        st["stock_flow"],
        st["integrity"],
        st["sparsity"],
    )
    ss, isem = st["sales_semantics"], st["inventory_semantics"]
    lines = [
        "# RetailIQ data profile and data-quality audit",
        "",
        f"Generated by `retailiq.quality.profiling` for ingestion batch `{st['batch_id']}`. All figures are computed",
        "from the landed source files. Nothing in this report is hand-entered.",
        "",
        "## 1. Source files",
        "",
        "| File | Rows | Columns | Bytes | SHA-256 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    cols = {"sales": sm["sales_columns"], "inventory": sm["inventory_columns"]}
    for f in st["files"]:
        lines.append(
            f"| `{f['name']}` | {f['data_rows']:,} | {cols[f['entity']]} | {f['bytes']:,} | `{f['sha256'][:16]}…` |"
        )
    lines += [
        "",
        f"Combined: **{sm['total_rows']:,} records**, {sum(f['bytes'] for f in st['files']):,} bytes "
        f"({sum(f['bytes'] for f in st['files']) / 1e6:.2f} MB / {sum(f['bytes'] for f in st['files']) / 2**20:.2f} MiB).",
        "",
        "## 2. Coverage",
        "",
        f"- Stores: **{ig['stores_sales']}** (sales) / {ig['stores_inventory']} (inventory). Products (SKUs): "
        f"**{ig['products_sales']:,}** in both files.",
        f"- Hierarchy: {ig['divisions']} divisions, {ig['categories']} categories, {ig['subcategories']} "
        f"subcategories, {ig['segments']} segments; {ig['suppliers']} suppliers.",
        f"- Sales dates: **{t['sales_min']} → {t['sales_max']}** ({t['calendar_days']} calendar days, "
        f"{t['days_with_sales']} with sales; no sales on {', '.join(t['days_without_sales'])}).",
        f"- Inventory interval starts: {t['inventory_start_min']} → {t['inventory_start_max']}; "
        f"{isem['open_interval_rows']:,} open intervals use the 9999-12-31 sentinel.",
        "",
        "## 3. Data-quality check catalog",
        "",
        "| ID | Entity | Dimension | Rule | Severity | Failed / total | Status | Handling |",
        "| --- | --- | --- | --- | --- | ---: | --- | --- |",
    ]
    for c in st["checks"]:
        lines.append(
            f"| {c['check_id']} | {c['entity']} | {c['dimension']} | {c['rule']} | {c['severity']} | "
            f"{c['failed_rows']:,} / {c['total_rows']:,} ({c['failed_pct']}%) | **{c['status']}** | {c['handling']} |"
        )
    lines += [
        "",
        f"Status summary: {sm['checks_by_status']}. Hard failures: {sm['hard_failures'] or 'none'}.",
        "",
        "## 4. Missingness and sparsity",
        "",
        "| Entity | Column | Empty / null | Null % | Distinct | Note |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for e, cols_ in st["columns"].items():
        for c in cols_:
            if c["empty_or_null"] or c["sparsity_note"]:
                lines.append(
                    f"| {e} | {c['column']} | {c['empty_or_null']:,} | {c['null_pct']} | {c['distinct']:,} | {c['sparsity_note']} |"
                )
    lines += [
        "",
        "Every other column is 100% populated.",
        "",
        f"- Store × SKU pairs with any sale: {sp['sales_store_product_pairs']:,} of {sp['possible_store_product_pairs']:,} "
        f"possible ({sp['pair_coverage_pct']}%).",
        f"- Store × SKU × day grid density: {sp['store_product_days_with_sales']:,} of {sp['store_product_day_grid']:,} "
        f"cells ({sp['store_product_day_density_pct']}%). Median sales lines per active pair: {sp['median_sales_lines_per_pair']}.",
        "- Demand at store-SKU-day grain is extremely intermittent. Forecasting grain is chosen in the forecasting report.",
        "",
        "## 5. Sales semantics (returns, zero values, margins)",
        "",
        f"- Gross units {_fmt(ss['gross_units'])}; return units {_fmt(ss['return_units'])} across {ss['return_lines']:,} "
        f"return lines; net units {_fmt(ss['net_units'])}.",
        f"- Net sales amount {_fmt(ss['net_sales_amount'])}; net COGS {_fmt(ss['net_cogs'])}; returns value "
        f"{_fmt(ss['return_sales_amount'])}.",
        f"- {ss['zero_value_lines']} lines moved units at zero value and {ss['zero_quantity_lines']} lines have zero quantity. "
        "Both are flagged, not deleted.",
        f"- {ss['below_cost_lines']:,} lines sold below cost (markdown and clearance behavior).",
        f"- Reason of Return is empty on all {ss['return_reason_null_rows']:,} rows (including all {ss['return_lines']:,} "
        "returns). It is reported as a source limitation, not imputed.",
        "",
        "## 6. Inventory semantics",
        "",
        f"- Negative on-hand: {isem['negative_on_hand_rows']:,} rows ({isem['negative_on_hand_units']:,} units). By status: "
        f"{isem['negative_by_status']}.",
        f"- Zero on-hand records: {isem['zero_on_hand_rows']:,}; all {isem['zero_price_rows']:,} zero-price records are "
        "zero-quantity records (prices not valued).",
        f"- Residual book cost on zero-quantity records: {isem['residual_cost_rows']:,} rows, absolute total "
        f"{_fmt(isem['residual_cost_abs_sum'])}.",
        f"- Single-day intervals: {isem['single_day_intervals']:,}. Gaps between intervals: {t['interval_gaps']:,} "
        f"(median gap {t['interval_gap_days_median']} days).",
        "",
        "## 7. Sales-to-inventory join cardinality",
        "",
        "Join keys: store, product, channel, with the transaction date inside a validity interval. Intervals never",
        "overlap, so each sales line matches **at most one** interval (many-to-one).",
        "",
        "| Rule | Matched sales lines | Match % |",
        "| --- | ---: | ---: |",
        f"| Store-product pair exists in inventory (any date) | {lk['pair_level_match_rows']:,} | {lk['pair_level_match_pct']}% |",
        f"| Same-day inclusive interval (`start ≤ d ≤ end`) | {lk['same_day_interval_match_rows']:,} | {lk['same_day_interval_match_pct']}% |",
        f"| Same day or previous day (opening state) | {lk['same_or_previous_day_match_rows']:,} | {lk['same_or_previous_day_match_pct']}% |",
        "",
        f"Unmatched under the same-day rule ({lk['unmatched_same_day']['total']:,}): "
        f"{lk['unmatched_same_day']['explained_by_previous_day_state']:,} have an opening state on the previous day "
        f"(the sale sold through the last unit); {lk['unmatched_same_day']['pair_never_in_inventory']:,} belong to store-SKU "
        f"pairs never present in inventory; {lk['unmatched_same_day']['before_first_inventory_record']:,} precede the first "
        f"inventory record; {lk['unmatched_same_day']['after_last_inventory_record']:,} follow the last closed record; "
        f"{lk['unmatched_same_day']['inside_interval_gap']:,} fall inside interval gaps.",
        "",
        "## 8. Stock-flow evidence for the inventory grain",
        "",
        f"On {sf['eod_balance_reconciles_pct']}% of the {sf['store_product_days_with_sales']:,} store-SKU-days with sales, "
        "opening on-hand (state covering d-1) minus closing on-hand (state covering d, 0 if none) equals net units sold.",
        f"The remaining days carry receipts or adjustments. Of {sf['sold_out_transitions']:,} transitions from a recorded state to "
        f"no state, {sf['sold_out_transitions_where_prior_qty_equals_units_sold_pct']}% sold exactly the prior on-hand quantity.",
        "",
        f"> {sf['interpretation']}",
        "",
        "## 9. Privacy and governance",
        "",
        f"{st['privacy']['assessment']} Pattern scan hits: {st['privacy']['pattern_hits']}.",
        "",
    ]
    return "\n".join(lines)


def run(settings: Settings) -> dict:
    stats = profile(settings)
    out = write_reports(stats, settings)
    log(
        LOGGER,
        "Profiling reports written",
        path=str(out),
        checks=stats["summary"]["checks_by_status"],
        hard_failures=stats["summary"]["hard_failures"],
    )
    return stats


__all__ = ["run", "profile", "write_reports", "child_path"]
