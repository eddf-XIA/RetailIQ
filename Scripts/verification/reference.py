"""Independent reference computations from the raw source files.

Uses only the Python standard library (csv, decimal, datetime, bisect). It shares no code with
the pipeline's pandas/Spark transformations, so agreement between the two is evidence of
correctness rather than of a shared bug.
"""

from __future__ import annotations

import bisect
import csv
import hashlib
import io
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

import fsspec

SENTINEL = "9999-12-31"


def _d(text: str) -> date:
    y, m, d = text.split("-")
    return date(int(y), int(m), int(d))


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@dataclass
class Reference:
    sales_rows: int = 0
    inventory_rows: int = 0
    sha256: dict = field(default_factory=dict)
    header: dict = field(default_factory=dict)
    net_units: int = 0
    gross_units: int = 0
    return_units: int = 0
    return_lines: int = 0
    net_sales: Decimal = Decimal("0")
    net_cogs: Decimal = Decimal("0")
    exact_dup_sales: int = 0
    exact_dup_inventory: int = 0
    bk_dup_sales: int = 0
    bk_dup_inventory: int = 0
    empty_return_reason: int = 0
    stores: set = field(default_factory=set)
    products: set = field(default_factory=set)
    division_of: dict = field(default_factory=dict)
    first_date: date | None = None
    last_date: date | None = None
    monthly_net_sales: dict = field(default_factory=lambda: defaultdict(Decimal))
    store_net_sales: dict = field(default_factory=lambda: defaultdict(Decimal))
    weekly_units: dict = field(default_factory=lambda: defaultdict(int))  # (store, division, monday) -> gross
    weekly_net_sales: dict = field(default_factory=lambda: defaultdict(Decimal))
    open_intervals: int = 0
    negative_on_hand_rows: int = 0
    snapshot_days: int = 0
    intervals: dict = field(default_factory=lambda: defaultdict(list))  # (store, product) -> [(start, end, qty)]
    sales_lines: list = field(default_factory=list)  # (store, product, date, qty, is_return)
    margin: Decimal = Decimal("0")


def _read(path: str) -> tuple[bytes, list[list[str]]]:
    with fsspec.open(path, "rb") as fh:
        data = fh.read()
    rows = list(csv.reader(io.StringIO(data.decode("utf-8"))))
    return data, rows


def build(manifest: dict) -> Reference:
    ref = Reference()
    files = {f["entity"]: f for f in manifest["files"]}

    data, rows = _read(files["sales"]["path"])
    ref.sha256["sales"] = hashlib.sha256(data).hexdigest()
    head, body = rows[0], rows[1:]
    ref.header["sales"] = head
    ix = {name: i for i, name in enumerate(head)}
    ref.sales_rows = len(body)
    ref.exact_dup_sales = len(body) - len({tuple(r) for r in body})
    keys = Counter()
    for r in body:
        d = _d(r[ix["Transaction Date"]])
        store, product = r[ix["Store"]], r[ix["Product No"]]
        is_ret = r[ix["Is Return"]] == "1"
        qty = int(Decimal(r[ix["Qty Sold"]]))
        amount, cogs = Decimal(r[ix["Sales Amount"]]), Decimal(r[ix["Cogs"]])
        division = r[ix["Product Division"]]
        keys[(d, store, product, r[ix["Sales Channel"]], r[ix["Sales Type"]], is_ret)] += 1
        ref.net_units += qty
        ref.net_sales += amount
        ref.net_cogs += cogs
        if is_ret:
            ref.return_lines += 1
            ref.return_units += -qty
        else:
            ref.gross_units += qty
            ref.weekly_units[(store, division, monday(d))] += qty
        ref.weekly_net_sales[(store, division, monday(d))] += amount
        ref.empty_return_reason += r[ix["Reason of Return"]] == ""
        ref.stores.add(store)
        ref.products.add(product)
        ref.division_of[product] = division
        ref.first_date = d if ref.first_date is None or d < ref.first_date else ref.first_date
        ref.last_date = d if ref.last_date is None or d > ref.last_date else ref.last_date
        ref.monthly_net_sales[d.strftime("%Y-%m")] += amount
        ref.store_net_sales[store] += amount
        ref.sales_lines.append((store, product, d, qty, is_ret))
    ref.bk_dup_sales = sum(c - 1 for c in keys.values() if c > 1)
    ref.margin = ref.net_sales - ref.net_cogs

    data, rows = _read(files["inventory"]["path"])
    ref.sha256["inventory"] = hashlib.sha256(data).hexdigest()
    head, body = rows[0], rows[1:]
    ref.header["inventory"] = head
    ix = {name: i for i, name in enumerate(head)}
    ref.inventory_rows = len(body)
    ref.exact_dup_inventory = len(body) - len({tuple(r) for r in body})
    keys = Counter()
    assert ref.last_date is not None
    for r in body:
        start = _d(r[ix["Start Date"]])
        end_text = r[ix["End Date"]]
        is_open = end_text == SENTINEL
        end = ref.last_date if is_open else _d(end_text)
        qty = int(r[ix["Qty on hand"]])
        store, product = r[ix["Store"]], r[ix["Product No"]]
        keys[(store, product, r[ix["Sales Channel"]], start)] += 1
        ref.open_intervals += is_open
        ref.negative_on_hand_rows += qty < 0
        if start <= ref.last_date:
            ref.snapshot_days += (min(end, ref.last_date) - start).days + 1
        ref.intervals[(store, product)].append((start, end, qty))
        ref.division_of.setdefault(product, r[ix["Product Division"]])
    ref.bk_dup_inventory = sum(c - 1 for c in keys.values() if c > 1)
    for v in ref.intervals.values():
        v.sort()
    return ref


def state_on(ref: Reference, store: str, product: str, day: date) -> int | None:
    """On-hand quantity of the interval covering ``day`` (None if no interval), via bisect."""
    ivs = ref.intervals.get((store, product))
    if not ivs:
        return None
    i = bisect.bisect_right(ivs, (day, date.max, 10**9)) - 1
    if i >= 0 and ivs[i][0] <= day <= ivs[i][1]:
        return ivs[i][2]
    return None


def linkage(ref: Reference) -> dict:
    same = prev = either = 0
    for store, product, d, _, _ in ref.sales_lines:
        a = state_on(ref, store, product, d) is not None
        b = state_on(ref, store, product, d - timedelta(days=1)) is not None
        same += a
        prev += b
        either += a or b
    return {"same_day": same, "previous_day": prev, "same_or_previous": either}


def position_at_end(ref: Reference) -> dict:
    """Store-SKU position at the data end date and the out-of-stock-with-recent-demand count."""
    d_end = ref.last_date
    recent = defaultdict(int)
    for store, product, d, qty, is_ret in ref.sales_lines:
        if not is_ret and d > d_end - timedelta(days=28):
            recent[(store, product)] += qty
    available = 0
    oos_recent = negative = 0
    for (store, product), _ in ref.intervals.items():
        q = state_on(ref, store, product, d_end)
        qty = 0 if q is None else q
        available += max(qty, 0)
        if qty < 0:
            negative += 1
        elif qty <= 0 and recent.get((store, product), 0) > 0:
            oos_recent += 1
    # Transfer opportunity: an out-of-stock pair whose SKU is idle (no sale in 8 weeks) or in excess (>26 weeks
    # of cover at the 8-week rate) with stock on hand at another store.
    sold8 = defaultdict(int)
    for store, product, d, qty, is_ret in ref.sales_lines:
        if not is_ret and d > d_end - timedelta(days=56):
            sold8[(store, product)] += qty
    idle_at = defaultdict(set)
    oos_pairs = []
    for store, product in ref.intervals:
        q = state_on(ref, store, product, d_end)
        qty = 0 if q is None else q
        rate = sold8.get((store, product), 0) / 8
        if qty > 0 and (rate == 0 or qty / rate > 26):
            idle_at[product].add(store)
        if qty == 0 and recent.get((store, product), 0) > 0:
            oos_pairs.append((store, product))
    with_idle = sum(1 for s, p in oos_pairs if idle_at[p] - {s})
    return {
        "available_units": available,
        "oos_recent_demand": oos_recent,
        "negative_book_stock": negative,
        "store_sku_pairs": len(ref.intervals),
        "oos_with_idle_elsewhere": with_idle,
    }
