"""Source data contracts: column names, explicit types, domains and schema validation.

The contract is the single definition of the source schema. It drives typed reads in
pandas (profiling, PostgreSQL staging), the Bronze/Silver column mapping in Spark, and the
pandera schemas that enforce hard rules before data is promoted.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import pandas as pd

OPEN_END_SENTINEL = "9999-12-31"
PRICE_STATUSES = ("Full Price", "Promo", "Markdown Tier 1", "Markdown Tier 2", "Clearance")


@dataclass(frozen=True)
class Column:
    source: str
    name: str
    kind: str  # date | string | int | decimal | flag
    nullable: bool = False
    description: str = ""


SALES_COLUMNS: tuple[Column, ...] = (
    Column("Transaction Date", "transaction_date", "date", description="Business date of the sales line (ISO-8601)."),
    Column(
        "Sales Type",
        "sales_type",
        "string",
        description="Price status at sale: Full Price, Promo, Markdown Tier 1/2, Clearance.",
    ),
    Column(
        "Is Return",
        "is_return",
        "flag",
        description="1 when the line is a customer return (negative quantity and value).",
    ),
    Column(
        "Reason of Return",
        "return_reason",
        "string",
        nullable=True,
        description="Return reason code. Empty for every row in version 1.",
    ),
    Column("Supplier", "supplier", "string", description="Pseudonymised vendor code (Vendor NNNN)."),
    Column("Product No", "product_no", "string", description="SKU identifier (PROD-NNNNNN). Natural key of a product."),
    Column(
        "Product Description",
        "product_description",
        "string",
        description="Free-text description; embeds a style reference code and the segment code.",
    ),
    Column("Product Division", "product_division", "string", description="Level 1 of the product hierarchy."),
    Column("Product Category", "product_category", "string", description="Level 2 of the product hierarchy."),
    Column("Product Subcategory", "product_subcategory", "string", description="Level 3 of the product hierarchy."),
    Column(
        "Product Segment",
        "product_segment",
        "string",
        description="Level 4: segment code (SEG-NNNNNN) followed by a label.",
    ),
    Column("Store", "store", "string", description="Pseudonymised store code (STR-NNNN)."),
    Column(
        "Sales Channel",
        "sales_channel",
        "string",
        description="Sales channel. Single value 'Channel Alpha' in version 1.",
    ),
    Column("Qty Sold", "qty_sold", "decimal", description="Units on the line; negative for returns."),
    Column(
        "Sales Amount",
        "sales_amount",
        "decimal",
        description="Net sales value of the line in the source currency; negative for returns.",
    ),
    Column("Cogs", "cogs", "decimal", description="Cost of goods sold for the line; negative for returns."),
    Column(
        "Number of Transactions",
        "number_of_transactions",
        "int",
        description="Count of POS transactions aggregated into the line.",
    ),
)

INVENTORY_COLUMNS: tuple[Column, ...] = (
    Column(
        "Start Date",
        "start_date",
        "date",
        description="First business date on which the on-hand state applies (inclusive).",
    ),
    Column(
        "End Date",
        "end_date",
        "date",
        description="Last business date of the state (inclusive); 9999-12-31 marks an open (current) state.",
    ),
    Column(
        "Stock Status",
        "stock_status",
        "string",
        description="Price status of the stock: Full Price, Promo, Markdown Tier 1/2, Clearance. Not a stockout flag.",
    ),
    Column("Supplier", "supplier", "string", description="Pseudonymised vendor code."),
    Column("Product No", "product_no", "string", description="SKU identifier (PROD-NNNNNN)."),
    Column("Product Description", "product_description", "string", description="Free-text description."),
    Column("Product Division", "product_division", "string", description="Level 1 of the product hierarchy."),
    Column("Product Category", "product_category", "string", description="Level 2 of the product hierarchy."),
    Column("Product Subcategory", "product_subcategory", "string", description="Level 3 of the product hierarchy."),
    Column("Product Segment", "product_segment", "string", description="Level 4: segment code and label."),
    Column("Store", "store", "string", description="Pseudonymised store code (STR-NNNN)."),
    Column(
        "Store Type", "store_type", "string", description="Store format. Single value 'Retail Storefront' in version 1."
    ),
    Column("Sales Channel", "sales_channel", "string", description="Sales channel. Single value 'Channel Alpha'."),
    Column(
        "Qty on hand",
        "qty_on_hand",
        "int",
        description="End-of-day units on hand during the interval; can be negative.",
    ),
    Column(
        "Stocks Selling Amount",
        "stocks_selling_amount",
        "decimal",
        description="On-hand retail value = qty_on_hand x stock_unit_selling_price.",
    ),
    Column(
        "Cost of Stocks",
        "cost_of_stocks",
        "decimal",
        description="On-hand book cost; zero-quantity records can carry a residual cost.",
    ),
    Column(
        "Stock Unit Selling Price",
        "stock_unit_selling_price",
        "decimal",
        description="Current unit retail price; 0 on zero-quantity records.",
    ),
    Column(
        "Stock Unit Cost Price",
        "stock_unit_cost_price",
        "decimal",
        description="Current unit cost; 0 on zero-quantity records.",
    ),
)

CONTRACTS = {"sales": SALES_COLUMNS, "inventory": INVENTORY_COLUMNS}

SALES_BUSINESS_KEY = ["transaction_date", "store", "product_no", "sales_channel", "sales_type", "is_return"]
INVENTORY_BUSINESS_KEY = ["store", "product_no", "sales_channel", "start_date"]
PRODUCT_ATTRIBUTES = [
    "product_description",
    "product_division",
    "product_category",
    "product_subcategory",
    "product_segment",
    "supplier",
]


class ContractViolation(ValueError):
    """Raised when a source file does not satisfy its hard schema contract."""


def read_raw_strings(path: str, entity: str) -> pd.DataFrame:
    """Read a source CSV exactly as text (no inference, empty strings preserved)."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[], encoding="utf-8")
    expected = [c.source for c in CONTRACTS[entity]]
    if list(df.columns) != expected:
        raise ContractViolation(
            f"{entity}: header mismatch. Missing={sorted(set(expected) - set(df.columns))} "
            f"unexpected={sorted(set(df.columns) - set(expected))}"
        )
    return df


def cast_typed(raw: pd.DataFrame, entity: str) -> tuple[pd.DataFrame, dict[str, int]]:
    """Cast raw strings to explicit types. Returns the typed frame and per-column cast failures."""
    out = pd.DataFrame(index=raw.index)
    failures: dict[str, int] = {}
    for col in CONTRACTS[entity]:
        values = raw[col.source].str.strip()
        empty = values == ""
        if col.kind == "date":
            text = values.where(values != OPEN_END_SENTINEL) if col.name == "end_date" else values
            typed = pd.to_datetime(text, format="%Y-%m-%d", errors="coerce")
            bad = typed.isna() & ~empty & ~(values == OPEN_END_SENTINEL)
            out[col.name] = typed.dt.date
        elif col.kind in ("int", "flag"):
            typed = pd.to_numeric(values.where(~empty), errors="coerce")
            bad = (typed.isna() & ~empty) | (typed.notna() & (typed % 1 != 0))
            out[col.name] = typed.astype("Int64")
        elif col.kind == "decimal":
            typed = pd.to_numeric(values.where(~empty), errors="coerce")
            bad = typed.isna() & ~empty
            out[col.name] = typed.astype("float64")
        else:
            out[col.name] = values.where(~empty, None)
            bad = pd.Series(False, index=raw.index)
        failures[col.name] = int(bad.sum())
    if entity == "inventory":
        out["is_open_interval"] = raw["End Date"].str.strip() == OPEN_END_SENTINEL
    return out, failures


@lru_cache(maxsize=1)
def schemas() -> dict:
    """pandera schemas for the hard contract (imported lazily: the Spark runtime does not need pandera)."""
    import pandera.pandas as pa

    def _regex(pattern: str) -> pa.Check:
        return pa.Check.str_matches(pattern)

    SALES_SCHEMA = pa.DataFrameSchema(
        {
            "transaction_date": pa.Column(object, nullable=False),
            "sales_type": pa.Column(str, pa.Check.isin(PRICE_STATUSES)),
            "is_return": pa.Column("Int64", pa.Check.isin([0, 1])),
            "return_reason": pa.Column(object, nullable=True),
            "supplier": pa.Column(str, _regex(r"^Vendor \d{4}$")),
            "product_no": pa.Column(str, _regex(r"^PROD-\d{6}$")),
            "product_description": pa.Column(str),
            "product_division": pa.Column(str),
            "product_category": pa.Column(str),
            "product_subcategory": pa.Column(str),
            "product_segment": pa.Column(str, _regex(r"^SEG-\d{6} .+$")),
            "store": pa.Column(str, _regex(r"^STR-\d{4}$")),
            "sales_channel": pa.Column(str),
            "qty_sold": pa.Column(float, pa.Check.in_range(-1000, 1000)),
            "sales_amount": pa.Column(float),
            "cogs": pa.Column(float),
            "number_of_transactions": pa.Column("Int64", pa.Check.ge(1)),
        },
        checks=[
            pa.Check(
                lambda df: (df["is_return"] == 1) == (df["qty_sold"] < 0),
                error="returns carry negative quantity; sales carry non-negative quantity",
            ),
        ],
        strict=True,
        name="silver_sales_line_contract",
    )

    INVENTORY_SCHEMA = pa.DataFrameSchema(
        {
            "start_date": pa.Column(object, nullable=False),
            "end_date": pa.Column(object, nullable=True),
            "stock_status": pa.Column(str, pa.Check.isin(PRICE_STATUSES)),
            "supplier": pa.Column(str, _regex(r"^Vendor \d{4}$")),
            "product_no": pa.Column(str, _regex(r"^PROD-\d{6}$")),
            "product_description": pa.Column(str),
            "product_division": pa.Column(str),
            "product_category": pa.Column(str),
            "product_subcategory": pa.Column(str),
            "product_segment": pa.Column(str, _regex(r"^SEG-\d{6} .+$")),
            "store": pa.Column(str, _regex(r"^STR-\d{4}$")),
            "store_type": pa.Column(str),
            "sales_channel": pa.Column(str),
            "qty_on_hand": pa.Column("Int64", pa.Check.in_range(-10_000, 10_000)),
            "stocks_selling_amount": pa.Column(float),
            "cost_of_stocks": pa.Column(float),
            "stock_unit_selling_price": pa.Column(float, pa.Check.ge(0)),
            # Unit cost is an average-cost derivative and can turn negative through costing
            # residuals (soft check INV-15), so only selling price is range-checked here.
            "stock_unit_cost_price": pa.Column(float),
            "is_open_interval": pa.Column(bool),
        },
        checks=[
            pa.Check(
                lambda df: df["end_date"].isna() == df["is_open_interval"],
                error="only the 9999-12-31 sentinel may leave end_date open",
            ),
            pa.Check(
                lambda df: df["end_date"].isna() | (pd.to_datetime(df["end_date"]) >= pd.to_datetime(df["start_date"])),
                error="interval end precedes start",
            ),
        ],
        strict=True,
        name="silver_inventory_snapshot_contract",
    )

    return {"sales": SALES_SCHEMA, "inventory": INVENTORY_SCHEMA}


def validate(typed: pd.DataFrame, entity: str) -> None:
    """Enforce the hard contract (lazy mode reports every failing rule at once)."""
    import pandera.errors

    try:
        schemas()[entity].validate(typed, lazy=True)
    except pandera.errors.SchemaErrors as exc:
        summary = exc.failure_cases.groupby(["column", "check"], dropna=False).size().to_dict()
        raise ContractViolation(f"{entity}: schema contract failed: {summary}") from exc


def load_typed(path: str, entity: str) -> pd.DataFrame:
    raw = read_raw_strings(path, entity)
    typed, failures = cast_typed(raw, entity)
    bad = {k: v for k, v in failures.items() if v}
    if bad:
        raise ContractViolation(f"{entity}: type cast failures {bad}")
    validate(typed, entity)
    return typed
