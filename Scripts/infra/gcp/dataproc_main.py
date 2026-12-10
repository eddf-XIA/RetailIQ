"""Dataproc Serverless entry point for the RetailIQ Lakehouse steps.

Submitted by ``deploy.sh lakehouse`` with the packaged ``retailiq`` library in ``--py-files``:

    dataproc_main.py --env RETAILIQ_LAKEHOUSE_ROOT=gs://... [--env ...] --steps lakehouse,forecast,reconcile

Runtime 4.0 provides Spark 4.2, Delta Lake 4.4, pandas, scikit-learn, pyarrow, fsspec and
gcsfs, which is everything these steps import. Settings arrive as ``--env`` arguments because
batch drivers do not receive arbitrary environment variables.
"""

from __future__ import annotations

import argparse
import os
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", action="append", default=[], help="KEY=VALUE setting")
    parser.add_argument("--steps", default="lakehouse,forecast,reconcile")
    args = parser.parse_args()
    for pair in args.env:
        key, _, value = pair.partition("=")
        if not key.startswith("RETAILIQ_"):
            parser.error(f"only RETAILIQ_* settings are accepted, got {key!r}")
        os.environ[key] = value
    os.environ.setdefault("RETAILIQ_SPARK_MANAGED", "1")

    from retailiq import pipeline

    return pipeline.main(["run", "--steps", args.steps])


if __name__ == "__main__":
    sys.exit(main())
