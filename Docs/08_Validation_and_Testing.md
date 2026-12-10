# Validation and testing record

All results below come from executed runs on 2026-12-09/10 (US Central). Nothing listed as passed was skipped.

## 1. Environments

| Environment | Details |
| --- | --- |
| Local workstation (native) | Windows 11, 16 cores, 32 GB RAM; conda env Python 3.13.5; Java 21.0.7; PostgreSQL 17.12 (conda-forge server, loopback, SCRAM); PySpark 4.2.0 + delta-spark 4.4.0 with the `winfs` shim |
| GitHub Actions (Linux) | `ubuntu-24.04` hosted runners: PostgreSQL 17.12 service container, Temurin 21, Docker + Buildx |
| Containers | `python:3.13.13-slim-trixie` + Temurin 21 JRE (pipeline); `python:3.13.13-slim-trixie` (dashboard); `postgres:17.12-trixie`; all pinned by digest |

Docker is not installed on the workstation (no WSL or admin rights), so container builds and runs were verified on
GitHub-hosted Linux runners, which is the intended container verification environment.

## 2. Full-data pipeline runs

| Run | Command | Result |
| --- | --- | --- |
| Clean local run | wipe `data/` landing + lakehouse and drop the OLTP schemas, then `python -m retailiq.pipeline run --env-file .local/postgres.env` | exit 0 in **4 min 17 s**; acquired from the live Mendeley API; 125,751 + 284,755 rows loaded; reconciliation 40/40 |
| Local rerun (idempotency) | same command | exit 0 in 4 min 25 s; landing files reused (2); OLTP inserted 0 / upserted 0; Silver MERGE inserted 0 / updated 0 for all tables; SCD2 0 new / 0 changed; identical Gold row counts; identical forecast metrics |
| Container run 1 (GitHub Actions) | `docker compose run --rm pipeline` | success; same Gold row counts and **identical forecast WAPE** (0.416 / 0.3958 / 0.4455 / 0.396 / 0.4438) as the Windows run |
| Container run 2 (GitHub Actions) | same | success; asserted from logs: `inserted_sales: 0, upserted_inventory: 0`, Silver MERGE 0/0, landing reused for both files |

Step timings (clean local run): acquire 19.5 s, profile 9.6 s, OLTP 19.3 s, Bronze 17.8 s, Silver 21.6 s, Gold 63.1 s,
forecast 27.3 s, reconcile 17.8 s, EDA 5.0 s.

## 3. Automated tests

| Suite | Command | Local result | GitHub Actions |
| --- | --- | --- | --- |
| Lint | `ruff check .` and `ruff format --check .` | clean | pass |
| Unit (26) | `pytest Scripts/tests/unit` | 26 passed (incl. 3 dashboard-freshness tests) | pass |
| Spark + Delta integration (7) | `pytest Scripts/tests` (with Java 21 + Delta jars) | 7 passed | pass |
| PostgreSQL integration (4) | `RETAILIQ_TEST_PG_DATABASE=retailiq_test pytest Scripts/tests` | 4 passed | pass (service container) |
| **All pytest** | `pytest Scripts/tests -q -rA` | **37 passed in 6 min 6 s** | **37 passed** (release run, section 4) |
| Terraform | `terraform fmt -check`, `init -backend=false`, `validate`, `terraform test` | clean; **3/3 plan tests pass** | pass |
| TFLint (google ruleset 0.41.0) | `tflint --init && tflint` | clean | pass |
| ShellCheck 0.12.0 | `shellcheck -x Docker/up.sh Scripts/infra/gcp/deploy.sh Scripts/tools/winfs/build.sh` | clean | pass |
| hadolint 2.16.1 | `hadolint --config Docker/.hadolint.yaml Docker/*.Dockerfile` | clean | pass |
| actionlint 1.7.12 (with ShellCheck) | `actionlint -shellcheck shellcheck` | clean | pass |
| Compose | `docker compose config --quiet` | n/a locally | pass |

What the integration tests prove: layer counts on SHA-pinned fixtures; reconciliation; idempotent Bronze/Silver
reruns; SCD Type 2 closes and opens versions on a synthetic attribute change; quarantine routing of rule failures
under ANSI mode; backward-looking features; dashboard queries over the produced Gold tables; PostgreSQL reload
inserting 0 rows; and PostgreSQL rejecting overlapping intervals (EXCLUDE), wrong return signs (CHECK) and orphan
keys (FK).

## 4. GitHub Actions evidence

| Workflow | Run | Commit | Result |
| --- | --- | --- | --- |
| **CI (release, after the final quality revision)** | [48450869977](https://github.com/eddf-XIA/RetailIQ/actions/runs/48450869977) | `0fc02fc` | success: lint + unit (1 min 14 s), static/IaC (43 s), integration (5 min 36 s) |
| **End-to-end (release, after the final quality revision)** | [48450870140](https://github.com/eddf-XIA/RetailIQ/actions/runs/48450870140) | `0fc02fc` | success in 16 min 9 s; container verification 54 PASS / 2 SKIP; replenishment counts 67/26/4/19 and forecast metrics identical to the local run |
| CI | [48442881105](https://github.com/eddf-XIA/RetailIQ/actions/runs/48442881105) | `e32a8a2` | success: lint + unit (1 min 17 s), static/IaC (29 s), integration (6 min 22 s) |
| End-to-end | [48442881008](https://github.com/eddf-XIA/RetailIQ/actions/runs/48442881008) | `e32a8a2` | success in 21 min 46 s: build images, pipeline twice, idempotency assertions, verification container, dashboard health, smoke test of 6 pages; evidence artifact `e2e-evidence` |
| CI | [48440062393](https://github.com/eddf-XIA/RetailIQ/actions/runs/48440062393) | `048b354` | success |
| End-to-end | [48440062583](https://github.com/eddf-XIA/RetailIQ/actions/runs/48440062583) | `048b354` | success in 15 min 23 s |

Earlier failing runs in the Actions history (actionlint findings, missing `pipefail`, and volume or UID permissions
in containers) are listed in section 6 together with their fixes.

The repository is private, so the links open only for accounts with access.

## 5. Independent verification

`python -m verification.verify_all --env-file .local/postgres.env` -> **58/58 PASS** (about 11 s). Reference values
are recomputed from the raw CSVs with the Python standard library only (`csv`, `Decimal`, `bisect`), Delta tables are
read with delta-rs instead of Spark, and PostgreSQL is checked with its own SQL.

| Category | Checks |
| --- | --- |
| Source integrity | SHA-256 and row counts vs pinned contract; SHA-256 vs the live Mendeley API |
| Row counts | Bronze, Silver and Gold sales and inventory; snapshot rows = summed interval days |
| Schema | Bronze columns map 1:1 to the source header (one documented rename); Silver Arrow types |
| Duplicates, nulls, lineage | exact and business-key duplicates; NULLs vs empty source values; sentinel -> NULL; distinct lineage rows |
| Aggregates | net sales, COGS, gross/return/net units; monthly net sales; **every non-zero store x division x week cell** of the weekly mart |
| Joins | sales-inventory linkage recomputed with bisect (= pandas merge_asof results); fact -> dimension join grain |
| Idempotency | Bronze/Silver row counts identical across every recorded run; 2+ completed Lakehouse runs |
| Forecasting | no training target after the origin (all 37,120 forecasts); target = origin + 7h; actuals = raw weekly sums; 400 sampled lag/rolling features = raw history; WAPE recomputed from backtest rows |
| Dashboard | net sales, gross units, return rate and margin KPIs; available units; out-of-stock count; negative book stock; transfer-opportunity count; top-5 store ranking; division filter |
| PostgreSQL | row counts, net sales, products and stores; orphan FKs = 0; overlapping intervals = 0; business-key duplicates = 0; weekly aggregation through the 3NF hierarchy = raw |
| Security and packaging | no secret or state files tracked; no credential patterns; no raw data committed; compose uses secret files only |

Inside the pipeline container (E2E) the suite reports 54 PASS and 2 SKIP: the git-tracked-file and compose-file checks
do not apply in an image without a checkout. Both pass locally.

## 6. Defects found by testing and fixed

| Found by | Defect | Fix |
| --- | --- | --- |
| Data contract | 25 negative unit costs violated the planned `unit_cost >= 0` rule | identified as average-cost residuals; made a soft check (INV-15) with a flag |
| Integration test | SCD2 change counts computed lazily after MERGE (reported 0) | checkpoint staged rows and count before MERGE |
| Integration test | malformed values would crash Spark under ANSI mode instead of being quarantined | `try_cast` / `try_to_timestamp` in Silver |
| Unit test | libpq conninfo broke on passwords containing `'` or `\` | proper escaping |
| actionlint (Linux) | `mkdir -p -m`, pipefail race in `grep -q` assertions | rewritten |
| Review of workflow | GitHub's default shell lacks `pipefail`, so `cmd \| tee` hid failures | `shell: bash` for every job |
| E2E | named volume owned by root; Hadoop refused an unnamed UID | init container prepares mounts; containers run as the image user |
| Dashboard inspection | Streamlit cache keys ignored underscore parameters (query collisions); DuckDB `register()` views invisible to cursors | renamed parameters; materialized tables |
| Dashboard inspection | store-level 80% intervals too narrow for mid-size series | scaled-residual intervals; out-of-sample coverage **82.7%** (nominal 80%) |
| Verification | two checks with wrong expectations (documented rename; arro3 type names) | corrected, made explicit |

## 7. Known limitations (not defects)

- Google Cloud deployment is statically validated only (see `07_Cloud_Deployment.md` section 6).
- The pipeline image is large (Spark + JRE), which is acceptable for batch jobs.
- Forecast accuracy is limited by about 46 weeks of history and low per-series volume. Sales are availability-censored.
- Inventory history is left-censored before about January 2026.

## 8. Final quality revision (2026-12-10)

| Area | Change | Verification |
| --- | --- | --- |
| Dashboard freshness | Connection and query caches are keyed on a Delta-version fingerprint of all served tables (`data.lakehouse_fingerprint`), re-read every 30 s (`RETAILIQ_DASHBOARD_FRESHNESS_SECONDS`) or on the new sidebar "Refresh data" button; superseded in-memory copies are evicted (`max_entries=2`); the sidebar shows the current Lakehouse version | 3 new unit tests (fingerprint changes only on writes; a materialized connection is a snapshot; the cached query path serves new data after a rerun). Live check on the running app: the displayed version changed from `882f1b9178022826` to `12a5505c648f59b3` after `--steps forecast`, without a restart |
| Forecast horizon alignment | Weeks of cover and forward demand now use only target weeks starting after the stock date (2026-04-27 to 2026-05-17, horizons 2-4); the week of 2026-04-20 (5 of 7 days before the snapshot) is excluded | mart columns `forecast_units_next_3w`, `forecast_weeks_used`, `demand_window_start`; all series use 3 weeks starting 2026-04-27 |
| Interval aggregation | Removed summed weekly bounds (`forecast_lo80/hi80_next_4w`) from the replenishment mart and dashboard; documentation states that marginal weekly bounds are not aggregate intervals and that the chain interval (16 chain-weeks per horizon) is indicative only | reports and dashboard regenerated |
| Forecast terminology | Test-only WAPE (out-of-sample) separated from validation + test combined WAPE; stated that the 8-week moving average is slightly better in the test window (39.6% vs 41.6%); coverage (82.7% of 3,712 test cells) described with its sample, dependence and marginal-coverage limitations | text review of README, Docs 00/06/09, forecast report, deck slide 11 |
| Transfer claims | "Rebalancing" and "could be refilled" changed to potential transfer sources (a screen, not a feasible allocation plan) on the dashboard, slide 14 and in the docs | verification check of the 2,893 count still passes |
| Financial terms | Dollar figures labeled as retail value at the current selling price, not cost; "capital at stake" wording removed. A one-off check confirms the recorded book cost of idle stock is lower than its retail value | text review |
| Presentation readability | Chart axes 15 pt, legends 16 pt, slide 10 date labels every 4th week at 14 pt, entity map labels 14 pt; figures on slides 2, 11, 13, 14 and 16 computed from data | rendered with PowerPoint and inspected |

Changed business figures (old -> new): weeks of cover 19.1 -> **19.0**; forward demand 7,873 units over 4 weeks ->
**5,924 units over the 3 full weeks after 2026-04-24**; hold/reduce inbound 66 -> **67** series; markdown/transfer
review 27 -> **26**. Unchanged: forecast accuracy, 93 series above 12 weeks of cover, idle stock (69.1%, $2.58M
retail value), 3,191 out-of-stock store-SKUs, 2,893 with a potential transfer source.

Results after the revision: ruff clean; **37/37 pytest** (26 unit, 7 Spark/Delta, 4 PostgreSQL) in 6 min 6 s;
independent verification **58/58**; GitHub Actions runs listed in `ci_runs.json` and section 4.
