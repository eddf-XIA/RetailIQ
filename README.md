# RetailIQ Data Platform

**Retail demand forecasting and inventory planning**, by RetailIQ Analytics (Byron Xia, Alex Mao, Guozheng Wang).
UChicago ADSP 31011 Cloud-Native Data Engineering final project.

RetailIQ ingests 410,506 real sales and inventory records from 40 apparel and footwear stores, models them in a
normalized PostgreSQL store and a Spark + Delta Lake Medallion Lakehouse, forecasts weekly demand for each store and
division, and gives planners a Streamlit dashboard that shows where stock is short, excessive or idle.

![Architecture](Docs/diagrams/architecture.png)

| Layer | Implementation (local, verified) | Production Deployment Profile (Google Cloud) |
| --- | --- | --- |
| Ingestion | Python `requests` against the Mendeley Data REST API, SHA-256 pinned contract, immutable landing zone | Cloud Run job writing to a versioned GCS bucket |
| Data quality | pandera contracts + a 36-check data-quality catalog with documented handling | same code (Cloud Run job) |
| OLTP | PostgreSQL 17, 3NF schema with PK/FK/UNIQUE/CHECK/EXCLUDE constraints | Cloud SQL for PostgreSQL 17 |
| Lakehouse | Apache Spark 4.2 + Delta Lake 4.4, Bronze/Silver/Gold, SCD Type 2 | Dataproc Serverless runtime 4.0 (Spark 4.2, Delta 4.4) on GCS |
| Forecasting | scikit-learn gradient boosting vs. baselines, rolling-origin backtest | same code inside the Dataproc batch |
| Dashboard | Streamlit + Plotly over Gold Delta tables (delta-rs + DuckDB SQL) | Cloud Run service (scale to zero) |
| DevOps | Docker, Docker Compose, GitHub Actions CI + end-to-end, pytest | Terraform, Cloud Build, Artifact Registry, Secret Manager, IAM |

The local and container profiles run end to end on the full dataset. The Google Cloud profile is configured and
statically validated (Terraform validate, TFLint, mocked-provider plan tests, ShellCheck, deploy-script dry run) but
has not been deployed: no authorized GCP project was available, and no cloud resources were created. See
[Docs/07_Cloud_Deployment.md](Docs/07_Cloud_Deployment.md).

## Deliverables

| Deliverable | Location |
| --- | --- |
| Executive slide deck | [Docs/presentation/RetailIQ_Final_Presentation.pptx](Docs/presentation/RetailIQ_Final_Presentation.pptx) and [.pdf](Docs/presentation/RetailIQ_Final_Presentation.pdf) |
| Recorded briefing (MP4, 14 min 57 s) | `Video/RetailIQ_Final_Presentation.mp4` in the submission ZIP (not stored on GitHub because of its size) |
| Interactive dashboard | [BI/app.py](BI/app.py) (Streamlit; screenshots in [Docs/generated/dashboard/](Docs/generated/dashboard/)) |
| Week 4 scope approval materials | [Docs/scope_approval/](Docs/scope_approval/) (planning note and proposal deck, unchanged) |
| Executive summary and recommendations | [Docs/00_Executive_Summary.md](Docs/00_Executive_Summary.md) |
| References (APA) | [References.md](References.md) |
| Source repository | <https://github.com/eddf-XIA/RetailIQ> |

## Key results (from the full dataset)

| Measure | Value | Source |
| --- | --- | --- |
| Records ingested | 125,751 sales lines + 284,755 inventory states = **410,506** | [data profile](Docs/generated/profiling/data_profile.md) |
| Coverage | 40 stores, 2,326 SKUs, 3 divisions, 2025-06-01 to 2026-04-24 | [data profile](Docs/generated/profiling/data_profile.md) |
| Data-quality checks | 36 checks: 23 pass, 6 warn (kept and flagged), 7 informational, **0 hard failures** | [DQ catalog](Docs/generated/profiling/data_profile.md#3-data-quality-check-catalog) |
| Cross-layer reconciliation | **40/40** metrics equal from source to PostgreSQL, Bronze, Silver and Gold | [reconciliation](Docs/generated/reconciliation/reconciliation.md) |
| Independent verification | **58/58** checks pass against standard-library recomputation | [verification report](Docs/generated/validation/verification_report.md) |
| Net sales / gross margin / return rate | $10.48M / 44.2% / 6.1% | dashboard, Gold fact |
| Forecast accuracy (store x division x week, 1-4 weeks ahead) | Test window: 41.6% WAPE vs. 39.6% for the 8-week average (slightly better); validation + test combined: 44.7% vs. 53.8% | [forecast report](Docs/generated/forecasting/forecast_report.md) |
| Inventory position (2026-04-24) | 37,576 available units ($3.62M retail value at current selling price, not cost): **19.0 weeks** of forecast cover | dashboard |
| Idle stock | 69.1% of available units sit in store-SKUs with **no sale in 8 weeks** | dashboard |
| Availability gaps | **3,191** store-SKUs sold in the last 4 weeks but have nothing on hand; 2,893 have a potential transfer source (same SKU idle elsewhere) | dashboard |

These are planning indicators computed from recorded stock and observed sales. The source data cannot measure lost
sales or realized savings, and none are claimed.

## Reproduce

### Option A: one command with Docker (recommended)

Requires Docker Engine or Docker Desktop with Compose v2 and about 8 GB of memory for containers.

```bash
git clone https://github.com/eddf-XIA/RetailIQ.git && cd RetailIQ
bash Docker/up.sh            # builds images, runs the full pipeline, starts the dashboard
# open http://localhost:8501
bash Docker/up.sh --verify   # same, plus the independent verification suite
```

`up.sh` creates a random database password in `Docker/secrets/pg_password.txt` (git-ignored), starts PostgreSQL 17,
runs every pipeline step in the pipeline container (the data is downloaded from Mendeley Data and checked against
pinned SHA-256 digests), then starts the dashboard. Reports are written to `Docs/generated/`. To run steps
individually:

```bash
docker compose -f Docker/docker-compose.yml run --rm pipeline run --steps lakehouse,forecast
docker compose -f Docker/docker-compose.yml --profile verify run --rm verify
docker compose -f Docker/docker-compose.yml down -v   # remove containers and volumes
```

To work offline from the original CSV files, set `RETAILIQ_SOURCE_MODE=local` and
`RETAILIQ_HOST_SOURCE_DIR=<folder with the two CSVs>`. The same SHA-256 checks apply.

### Option B: native Python (no Docker)

Requires Python 3.13, Java 17+ (21 tested), and PostgreSQL 17 (conda-forge provides server binaries).

```bash
conda create -n retailiq -c conda-forge python=3.13 postgresql=17.12
conda activate retailiq
pip install -r requirements/dev.txt
python Scripts/tools/local_postgres.py init       # local cluster in .local/ (loopback, SCRAM auth)
python Scripts/tools/fetch_jars.py                # Delta Lake jars, SHA-1 verified
export PYTHONPATH=Scripts:BI                      # Windows PowerShell: $env:PYTHONPATH="Scripts;BI"
python -m retailiq.pipeline run --env-file .local/postgres.env
python -m verification.verify_all --env-file .local/postgres.env
streamlit run BI/app.py                           # http://localhost:8501
```

The full pipeline took 4 min 17 s from an empty environment on a 16-core, 32 GB workstation. A rerun inserts zero rows.
On native Windows, Spark uses a two-class Hadoop file-system shim (`Scripts/tools/winfs`) instead of the unsigned
`winutils.exe` binaries, enabled only when `os.name == "nt"`.

### Tests

```bash
pytest Scripts/tests/unit -q                       # 26 unit tests, no services needed
RETAILIQ_TEST_PG_DATABASE=retailiq_test pytest Scripts/tests -q   # + Spark/Delta and PostgreSQL integration tests
terraform -chdir=Scripts/infra/terraform test      # credential-free Terraform plan tests (mocked providers)
```

GitHub Actions runs lint, unit, integration (Spark + Delta + PostgreSQL 17 service), Terraform/TFLint, ShellCheck,
hadolint and actionlint on every push ([ci.yml](.github/workflows/ci.yml)). It also runs a full-data Docker
end-to-end workflow: build both images, run the pipeline twice, assert idempotency, run verification, start the
dashboard and smoke-test every page in headless Chrome ([e2e.yml](.github/workflows/e2e.yml)). Results are listed in
[Docs/08_Validation_and_Testing.md](Docs/08_Validation_and_Testing.md).

## Pipeline steps

`python -m retailiq.pipeline run --steps <list>` runs any subset, in order:

| Step | What it does | Outputs |
| --- | --- | --- |
| `acquire` | Lists files with the Mendeley API, compares API and pinned SHA-256, streams, verifies, publishes atomically. Reruns reuse verified files | `data/landing/...`, `_manifest.json` |
| `profile` | Contract validation, 36-check DQ catalog, profiling. Hard failures stop the run | `Docs/generated/profiling/` |
| `oltp` | Idempotent DDL, COPY to staging, set-based upserts into 3NF tables in one transaction, reconciliation | PostgreSQL `retail`, `audit` |
| `lakehouse` | Bronze (raw + lineage) -> Silver (typed, quarantine, MERGE) -> Gold (star schema, marts, features) | Delta tables |
| `forecast` | Rolling-origin backtest of 5 models, champion selection on validation, forward forecasts, replenishment mart | Gold forecast tables, report |
| `reconcile` | 40 metrics compared across source, PostgreSQL, Bronze, Silver and Gold | `ops/reconciliation`, report |
| `eda` | Distributions, seasonality, concentration, correlations, anomalies | `Docs/generated/eda/` |

## Repository layout

```
README.md                  this file
References.md              APA citations for data, software and documentation
Docs/                      technical documentation (00-08) and diagrams
Docs/generated/            pipeline outputs: profiling, data dictionaries, ERD, EDA, SQL results, forecasts,
                           reconciliation, verification, dashboard screenshots
Docs/presentation/         final executive deck (PPTX and PDF)
Docs/scope_approval/       Week 4 scope approval materials
Scripts/retailiq/          pipeline package (ingest, quality, oltp, lakehouse, forecasting)
Scripts/sql/               PostgreSQL DDL/DML/analytics and Spark SQL analytics
Scripts/verification/      independent verification suite
Scripts/tests/             pytest unit and integration tests (+ SHA-pinned fixtures)
Scripts/infra/             Terraform (GCP) and gcloud deployment scripts
Scripts/tools/             local PostgreSQL, Delta jar download, catalog docs, dashboard screenshots, fixtures,
                           Windows file-system shim
Docker/                    Dockerfiles, docker-compose.yml, one-command start script
.github/workflows/         CI and end-to-end workflows
BI/                        Streamlit dashboard
Video/                     recorded executive briefing (MP4; in the submission ZIP only)
```

Runtime state is not part of the repository: `data/` (landing files, Delta tables, JSON logs), `.local/` (native
PostgreSQL cluster and Delta jars) and `Docker/secrets/` (generated database password) are created on first run and
are git-ignored.

## Documentation

| Document | Content |
| --- | --- |
| [Docs/00_Executive_Summary.md](Docs/00_Executive_Summary.md) | Business problem, stakeholders, questions, findings, recommendations |
| [Docs/01_Requirements_Traceability.md](Docs/01_Requirements_Traceability.md) | Every specification requirement mapped to implementation and evidence |
| [Docs/02_Architecture_and_Decisions.md](Docs/02_Architecture_and_Decisions.md) | Architecture, decision records (incl. Snowflake -> Spark/Delta), OLTP vs. Lakehouse trade-offs |
| [Docs/03_Data_Provenance_and_Governance.md](Docs/03_Data_Provenance_and_Governance.md) | Source, license, differences from the Week 4 scope, governance controls, privacy |
| [Docs/04_Data_Model_and_Dictionary.md](Docs/04_Data_Model_and_Dictionary.md) | ERD, 3NF rationale, generated data dictionaries |
| [Docs/05_Lakehouse_Design.md](Docs/05_Lakehouse_Design.md) | Medallion tables, grains, keys, partitioning, SCD2, incremental processing |
| [Docs/06_Forecasting_Methodology.md](Docs/06_Forecasting_Methodology.md) | Grain choice, leakage controls, models, evaluation |
| [Docs/07_Cloud_Deployment.md](Docs/07_Cloud_Deployment.md) | GCP architecture, Terraform, deployment runbook, cost controls |
| [Docs/08_Validation_and_Testing.md](Docs/08_Validation_and_Testing.md) | Commands, test results, CI runs, verification, known limitations |

## Team

| Member | Area in the briefing |
| --- | --- |
| Byron Xia | Ingestion, data quality, PostgreSQL, Lakehouse, DevOps |
| Alex Mao | Business case, findings, recommendations |
| Guozheng Wang | Forecasting, dashboard, Google Cloud deployment configuration |

## AI assistance

The team used an AI coding assistant (Claude Code) to help design, implement, test and document the platform,
including code, SQL, infrastructure configuration, documentation and draft presentation material. All reported
figures come from executed runs on the full dataset; the evidence is in `Docs/generated/` and the GitHub Actions run
logs listed in [Docs/08_Validation_and_Testing.md](Docs/08_Validation_and_Testing.md).

## Data and license

Smith, J. (2026). *Retail Transactions and Stocks Data* (Version 1) [Data set]. Mendeley Data.
<https://doi.org/10.17632/27x8mjm8k4.1>. Licensed CC BY 4.0. The pipeline retrieves the files from the official API
and does not redistribute them in this repository. The test fixtures are a small, unmodified row subset with
attribution (see `Scripts/tests/fixtures/README.md`).
