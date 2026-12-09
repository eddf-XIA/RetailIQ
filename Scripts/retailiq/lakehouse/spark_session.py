"""SparkSession factory for every execution profile.

* Local Execution Environment (workstation, Docker, CI): ``local[*]`` master with the
  Delta jars on the driver classpath (``RETAILIQ_SPARK_JARS_DIR``, default ``.local/jars``),
  so nothing is resolved at runtime.
* Native Windows hosts additionally load ``Scripts/tools/winfs/retailiq-winfs.jar`` (see
  its README); Linux never uses it.
* Production Deployment Profile (``RETAILIQ_SPARK_MANAGED=1``): Dataproc Serverless
  runtime 4.0 supplies Spark 4.2 and Delta Lake 4.4; only session settings are applied.
"""

from __future__ import annotations

import glob
import os
import sys
from pathlib import Path

from pyspark.sql import SparkSession

from retailiq.config import REPO_ROOT, Settings
from retailiq.logging_utils import RUN_ID, get_logger, log

LOGGER = get_logger("spark")
WINFS_JAR = REPO_ROOT / "Scripts" / "tools" / "winfs" / "retailiq-winfs.jar"

SESSION_CONF = {
    "spark.sql.extensions": "io.delta.sql.DeltaSparkSessionExtension",
    "spark.sql.catalog.spark_catalog": "org.apache.spark.sql.delta.catalog.DeltaCatalog",
    "spark.sql.session.timeZone": "UTC",
    "spark.sql.adaptive.enabled": "true",
    "spark.sql.sources.partitionOverwriteMode": "dynamic",
    "spark.databricks.delta.schema.autoMerge.enabled": "false",
    # Record the pipeline run id in every Delta commit for lineage (DESCRIBE HISTORY).
    "spark.databricks.delta.commitInfo.userMetadata": f"retailiq_run={RUN_ID}",
}


def _local_jars(settings: Settings) -> list[str]:
    jars_dir = settings.spark_jars_dir or str(REPO_ROOT / ".local" / "jars")
    jars = sorted(glob.glob(os.path.join(jars_dir, "*.jar")))
    if not jars:
        raise FileNotFoundError(
            f"No Delta jars in {jars_dir}. Run `python Scripts/tools/fetch_jars.py` first.")
    return jars


def get_spark(settings: Settings) -> SparkSession:
    builder = SparkSession.builder.appName("retailiq-lakehouse")
    for key, value in SESSION_CONF.items():
        builder = builder.config(key, value)
    if not settings.spark_managed:
        os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
        os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)
        jars = _local_jars(settings)
        if os.name == "nt":
            jars.append(str(WINFS_JAR))
            builder = (builder
                       .config("spark.hadoop.fs.file.impl", "edu.uchicago.retailiq.hadoop.WindowsLocalFileSystem")
                       .config("spark.hadoop.fs.AbstractFileSystem.file.impl",
                               "edu.uchicago.retailiq.hadoop.WindowsLocalFs")
                       .config("spark.hadoop.fs.file.impl.disable.cache", "true"))
        builder = (builder.master(settings.spark_master)
                   .config("spark.driver.extraClassPath", os.pathsep.join(jars))
                   .config("spark.driver.memory", settings.spark_driver_memory)
                   .config("spark.sql.shuffle.partitions", os.environ.get("RETAILIQ_SHUFFLE_PARTITIONS", "16"))
                   .config("spark.ui.enabled", "false")
                   .config("spark.ui.showConsoleProgress", "false")
                   .config("spark.sql.warehouse.dir", str(Path(settings.data_root, "spark-warehouse"))))
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    log(LOGGER, "Spark session ready", version=spark.version, managed=settings.spark_managed,
        master=spark.sparkContext.master)
    return spark
