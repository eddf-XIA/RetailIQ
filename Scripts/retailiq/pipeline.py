"""RetailIQ pipeline orchestrator.

    python -m retailiq.pipeline run                 # all steps, in order
    python -m retailiq.pipeline run --steps oltp,lakehouse
    python -m retailiq.pipeline run --env-file .local/postgres.env

Steps
-----
acquire    Mendeley Data API -> landing zone (SHA-256 verified, idempotent)
profile    data contracts + profiling + data-quality catalog (hard failures stop the run)
oltp       PostgreSQL normalized load (transactional, idempotent)
lakehouse  Spark + Delta Lake Bronze -> Silver -> Gold (MERGE-based, idempotent)
forecast   demand forecasting backtest + forward forecasts -> Gold Delta tables
reconcile  cross-layer reconciliation (source vs PostgreSQL vs Bronze/Silver/Gold) -> ops tables
eda        exploratory analysis report and figures (source files + Gold weekly mart)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from retailiq.config import load_settings
from retailiq.logging_utils import RUN_ID, configure_logging, get_logger, log, timed_step

STEPS = ("acquire", "profile", "oltp", "lakehouse", "forecast", "reconcile", "eda")
LOGGER = get_logger("pipeline")


def load_env_file(path: str) -> None:
    """Minimal KEY=VALUE loader (quotes stripped). Existing environment variables win."""
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def sync_reports(settings, direction: str) -> None:
    """Mirror the local reports directory to/from an object-store ``RETAILIQ_REPORTS_DIR``."""
    import fsspec

    fs, remote = fsspec.core.url_to_fs(settings.reports_dir)
    local = settings.local_reports_dir
    if direction == "down":
        Path(local).mkdir(parents=True, exist_ok=True)
        if fs.exists(remote):
            fs.get(remote.rstrip("/") + "/", local, recursive=True)
    elif Path(local).exists():
        fs.put(local.rstrip("/\\") + "/", remote, recursive=True)


class DataQualityGateError(RuntimeError):
    """Raised when a hard data-quality rule fails; nothing is promoted downstream."""


def run(steps: list[str]) -> dict:
    settings = load_settings()
    configure_logging(settings.log_dir)
    results: dict = {"run_id": RUN_ID, "steps": steps}
    log(
        LOGGER,
        "Pipeline run started",
        steps=steps,
        source_mode=settings.source_mode,
        lakehouse_root=settings.lakehouse_root,
    )

    if settings.reports_are_remote:
        sync_reports(settings, "down")
    manifest = None
    profile_stats = None
    spark = None
    status = "failed"
    try:
        if "acquire" in steps:
            from retailiq.ingest.acquire import acquire

            with timed_step(LOGGER, "acquire") as info:
                manifest = acquire(settings)
                info["batch_id"] = manifest["batch_id"]
        if manifest is None:
            from retailiq.ingest.acquire import read_landing_manifest

            manifest = read_landing_manifest(settings)

        if "profile" in steps:
            from retailiq.quality import profiling

            with timed_step(LOGGER, "profile") as info:
                profile_stats = profiling.run(settings)
                info["checks"] = profile_stats["summary"]["checks_by_status"]
            if profile_stats["summary"]["hard_failures"]:
                raise DataQualityGateError(f"Hard DQ failures: {profile_stats['summary']['hard_failures']}")
        if profile_stats is None:
            profile_path = Path(settings.local_reports_dir, "profiling", "data_profile.json")
            if profile_path.exists():
                profile_stats = json.loads(profile_path.read_text(encoding="utf-8"))

        if "oltp" in steps:
            from retailiq.oltp import load as oltp_load

            with timed_step(LOGGER, "oltp") as info:
                results["oltp"] = oltp_load.run(settings, manifest, (profile_stats or {}).get("checks"))
                info["counts"] = results["oltp"]["counts_after"]

        if {"lakehouse", "forecast", "reconcile"} & set(steps):
            from retailiq.lakehouse.spark_session import get_spark

            spark = get_spark(settings)

        if "lakehouse" in steps:
            from retailiq.lakehouse import bronze, gold, silver

            with timed_step(LOGGER, "lakehouse.bronze") as info:
                info.update(bronze.run(spark, settings, manifest))
            with timed_step(LOGGER, "lakehouse.silver") as info:
                info.update(silver.run(spark, settings, manifest))
            with timed_step(LOGGER, "lakehouse.gold") as info:
                info.update(gold.run(spark, settings, profile_stats))

        if "forecast" in steps:
            from retailiq.forecasting import train

            with timed_step(LOGGER, "forecast") as info:
                info.update(train.run(spark, settings))

        if "reconcile" in steps:
            from retailiq.lakehouse import reconcile

            with timed_step(LOGGER, "reconcile") as info:
                info.update(reconcile.run(spark, settings, manifest))
        if "eda" in steps:
            from retailiq.quality import eda

            with timed_step(LOGGER, "eda") as info:
                info.update(eda.run(settings))
        status = "completed"
    finally:
        if spark is not None:
            from retailiq.lakehouse import ops

            ops.record_run(spark, settings, RUN_ID, steps, status)
            spark.stop()
        if settings.reports_are_remote:
            sync_reports(settings, "up")
    log(LOGGER, "Pipeline run finished", steps=steps)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="retailiq.pipeline", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="run pipeline steps")
    run_p.add_argument("--steps", default=",".join(STEPS), help=f"comma-separated subset of {','.join(STEPS)}")
    run_p.add_argument("--env-file", action="append", default=[], help="KEY=VALUE file(s) to load first")
    args = parser.parse_args(argv)
    for env_file in args.env_file:
        load_env_file(env_file)
    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    unknown = sorted(set(steps) - set(STEPS))
    if unknown:
        parser.error(f"unknown steps: {unknown}")
    ordered = [s for s in STEPS if s in steps]
    run(ordered)
    return 0


if __name__ == "__main__":
    sys.exit(main())
