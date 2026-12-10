# Data provenance, reconciliation of project materials, and governance

## 1. Source

| Item | Value (verified against the Mendeley Data public API on 2026-12-09) |
| --- | --- |
| Title | Retail Transactions and Stocks Data, version 1 |
| Contributor / publisher | Jimmy Smith / Mendeley Data (Elsevier) |
| DOI | [10.17632/27x8mjm8k4.1](https://doi.org/10.17632/27x8mjm8k4.1), published 2026-04-27 |
| License | CC BY 4.0 (share and adapt with attribution, link to the license, and indication of changes) |
| Description (publisher) | "Daily transaction-level sales and stock keeping unit (On hand) from a retail business that holds the four-level product hierarchy (Division -> Category -> Subcategory -> Segment). Trimmed to a stratified ML-ready sample of 40 retail storefront stores and 2,326 SKUs across three divisions." |
| Files | `retail_sales_ml_apl.csv`: 39,072,489 bytes, SHA-256 `da476393...a2`; `retail_inventory_ml_apl.csv`: 99,994,250 bytes, SHA-256 `c765678a...7d` |
| API | `https://data.mendeley.com/public-api/datasets/27x8mjm8k4/files?folder_id=root&version=1` |

The pipeline pins these digests in `Scripts/retailiq/ingest/source_manifest.yaml`. Every run compares (1) the
digest the API reports, (2) the digest of the bytes actually received, and (3) the pinned digest, and it stops if
the upstream file ever changes. The supplied files in `Data/Retail Transactions and Stocks Data/` have the same
digests as the API copies.

**Redistribution decision.** CC BY 4.0 permits redistribution, but the repository does not commit the raw data.
The files are large (one is close to GitHub's 100 MB limit), and retrieving from the official source keeps one
authoritative copy. The test fixtures are a 3-store x 30-SKU unmodified row subset with attribution.

## 2. Reconciling the earlier project materials

The Week 4 materials mixed two different datasets. The table records what was claimed and what the data shows.

| Claim | Where | Verified result |
| --- | --- | --- |
| Data source "Kaggle Corporación Favorita Store Sales" with holidays and transactions files | Planning note p.3, proposal slides 6, 8, 9 | **Not the supplied data.** The supplied files are the Mendeley dataset, and Favorita is not used |
| Industry "Retail / Grocery" | Planning note p.1 | **Corrected to retail apparel and footwear** (divisions Scholar Footwear, Femme Footwear, Junior Apparel) |
| Snowflake warehouse | Planning note p.3, slides 3, 6, 9 | Replaced by Spark + Delta Lake (ADR-02) |
| `FACT_TRANSACTIONS` (date x store transaction counts), `onpromotion` | Slide 8 | Not in this data. Transaction counts are a column of sales lines. Promotions appear as the `Sales Type` price status |
| 410,506 input records | Slide 1 | **Verified:** 125,751 + 284,755 |
| 40 stores, 2,326 SKUs, 3 divisions | Slides 1, 4; planning note | **Verified** (also 27 categories, 51 subcategories, 600 segments, 30 suppliers) |
| Size "approximately 132.7 MB" | Planning note p.4, slide 6 | **Unit correction:** 139.07 MB decimal = 132.62 MiB binary |
| Inventory 100.0 MB / sales 39.1 MB / combined 139.1 MB | Slide 4 | **Verified** (decimal MB) |
| 97.84% of sales rows match inventory on product + store | Slide 4 | **Verified** (123,034 rows), but this is pair-level only and ignores dates |
| 73.63% match under an inclusive interval join | Style guide | **Verified** (92,591 rows). With the end-of-day semantics (opening state = state on d-1) linkage is **96.02%** |
| 0 exact duplicates | Slide 4 | **Verified** for both files; the business keys are also unique |
| 1,380 negative on-hand rows | Slide 4 | **Verified** (0.48%), kept and flagged |
| 100% of Reason of Return missing | Slide 4 | **Verified** (7,491 return lines) |
| 22,701 open intervals (9999-12-31) | Style guide | **Verified** |
| Stock Status is not a stockout indicator | Style guide | **Confirmed:** it is a price status sharing the Sales Type vocabulary |
| Team member name "Leo Wang" | Earlier deck | Uses **Guozheng Wang**, per the latest roster in the style guide |

New findings that the earlier materials did not have: residual book cost on 7,542 zero-quantity records, 25
negative unit costs (average-cost residuals), left-censored inventory coverage (90% of eventually-observed store-SKUs
only by 2026-01-12), two store-closure days, and the end-of-day stock-flow identity behind ADR-05.

## 3. Governance controls

| Control | Implementation |
| --- | --- |
| Raw data preservation | Landing files are immutable: an existing file with a different digest stops the run. The GCS landing bucket is versioned. Bronze keeps every value as delivered text |
| Lineage | `_batch_id`, `_source_file`, `_source_sha256`, `_source_row_number`, `_ingested_at` on Bronze/Silver; `batch_id` + `source_row_number` on PostgreSQL rows; Delta commit metadata `retailiq_run=<run id>`; `ops/pipeline_runs`, `ops/table_versions`; `audit.ingestion_batch/file` |
| Schema validation | pandera hard contract + explicit casts; Spark Silver re-applies rules with ANSI-safe `try_cast` and routes failures to `silver.quarantine` |
| Data-quality catalog | 36 checks (completeness, validity, uniqueness, consistency, integrity, timeliness, privacy), each with severity, status and documented handling, stored in `audit.dq_check_result` and `gold.ops_dq_results` |
| Imputation policy | No values are imputed. Empty return reasons stay NULL; unvalued zero-quantity prices become NULL; no-state days are labeled `inferred_zero`; negative stock is kept and clipped only for availability metrics |
| Privacy | No personal data. Stores, products and vendors are pseudonymous codes. An automated pattern scan (email, phone, card numbers) found 0 hits. No masking is needed (check GOV-01) |
| Secrets | Never in code or git. Local: random password in a git-ignored file; Compose: Docker secret file; GCP: Secret Manager mounted as a file. A CI test and the verification suite scan tracked files for credential patterns |
| Access (cloud) | One service account per workload: the dashboard can only read the Lakehouse bucket. Buckets enforce public access prevention. Cloud SQL accepts only connector traffic |

## 4. Unusual values and their treatment

| Observation | Count | Likely business meaning | Treatment |
| --- | ---: | --- | --- |
| Return lines (negative qty and value) | 7,491 lines / 7,547 units | customer returns | kept as separate lines; excluded from gross demand; return rate reported |
| Zero-quantity non-return lines | 2 | void or adjustment lines | kept, flagged `is_zero_quantity`; contribute 0 units |
| Units sold at zero value | 7 | free-of-charge or 100% discount | kept as demand, flagged `is_zero_value`, excluded from price statistics |
| Sales below cost | 7,045 | markdown and clearance | kept; this is business behavior, not an error |
| Negative on-hand | 1,380 rows (321 store-SKUs at data end) | sales posted before receipts, or pending adjustments | kept as book stock; flagged; clipped to 0 for availability; surfaced as an exceptions queue |
| Zero-quantity states with zero prices | 13,869 | sold-out states, not valued | prices set to NULL in Silver |
| Residual cost on zero-quantity states | 7,542 | average-cost rounding residual | kept as source; `has_residual_cost`; excluded from cost valuation |
| Negative unit cost | 25 | average-cost residual on 1-unit states | kept as source; `has_cost_anomaly` |
| Gaps between intervals | 8,607 | sold out, then replenished | `inferred_zero` days; sell-through events counted |
| Segment labels with another division's prefix | 9.9% of lines | legacy labels (Heritage, Newborn, Toddler) | codes are authoritative; labels kept as text |
| Description's leading PROD code differs from the SKU | 100% | style reference, not a key | parsed into `style_reference_code` |
