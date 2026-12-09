"""Environment-driven configuration.

Every setting can be overridden with a ``RETAILIQ_*`` environment variable so the
same code runs in the Local Execution Environment (workstation or Docker Compose)
and the Production Deployment Profile (Cloud Run + Dataproc Serverless + Cloud SQL).
Secrets are never hard-coded: the PostgreSQL password is read from
``RETAILIQ_PG_PASSWORD`` or from the file named by ``RETAILIQ_PG_PASSWORD_FILE``
(Docker secret / Secret Manager volume mount).
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(f"RETAILIQ_{name}")
    return value if value not in (None, "") else default


def _join(root: str, *parts: str) -> str:
    """Join path segments for both local paths and object-store URIs (gs://)."""
    if "://" in root:
        return "/".join([root.rstrip("/"), *parts])
    return str(Path(root, *parts))


def _libpq_quote(value: str) -> str:
    """Escape a value for a single-quoted libpq conninfo field."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


@dataclass(frozen=True)
class PostgresSettings:
    host: str = "localhost"
    port: int = 5432
    database: str = "retailiq"
    user: str = "retailiq"
    password: str | None = field(default=None, repr=False)
    sslmode: str = "prefer"

    def conninfo(self) -> str:
        parts = {
            "host": self.host,
            "port": str(self.port),
            "dbname": self.database,
            "user": self.user,
            "sslmode": self.sslmode,
            "application_name": "retailiq-pipeline",
        }
        if self.password:
            parts["password"] = self.password
        # libpq conninfo quoting: backslash and single quote must be escaped inside '...'.
        return " ".join(f"{k}='{_libpq_quote(v)}'" for k, v in parts.items())


@dataclass(frozen=True)
class Settings:
    data_root: str
    landing_root: str
    lakehouse_root: str
    reports_dir: str
    source_mode: str
    source_dir: str | None
    postgres: PostgresSettings
    spark_master: str
    spark_managed: bool
    spark_jars_dir: str | None
    spark_driver_memory: str
    log_dir: str

    def lake_path(self, layer: str, table: str) -> str:
        return _join(self.lakehouse_root, layer, table)

    @property
    def local_reports_dir(self) -> str:
        """Writable local directory for reports. When ``reports_dir`` is an object-store URI,
        the pipeline syncs this directory down before a run and up afterwards."""
        if "://" in self.reports_dir:
            return str(Path(tempfile.gettempdir(), "retailiq-reports"))
        return self.reports_dir

    @property
    def reports_are_remote(self) -> bool:
        return "://" in self.reports_dir

    @property
    def landing_dataset_dir(self) -> str:
        return _join(self.landing_root, "mendeley_27x8mjm8k4_v1")


def _read_password() -> str | None:
    password_file = _env("PG_PASSWORD_FILE")
    if password_file and Path(password_file).is_file():
        return Path(password_file).read_text(encoding="utf-8").strip()
    return _env("PG_PASSWORD")


def load_settings() -> Settings:
    data_root = _env("DATA_ROOT", str(REPO_ROOT / "data")) or str(REPO_ROOT / "data")
    return Settings(
        data_root=data_root,
        landing_root=_env("LANDING_ROOT", _join(data_root, "landing")),
        lakehouse_root=_env("LAKEHOUSE_ROOT", _join(data_root, "lakehouse")),
        reports_dir=_env("REPORTS_DIR", str(REPO_ROOT / "Docs" / "generated")),
        source_mode=_env("SOURCE_MODE", "remote"),
        source_dir=_env("SOURCE_DIR"),
        postgres=PostgresSettings(
            host=_env("PG_HOST", "localhost"),
            port=int(_env("PG_PORT", "5432")),
            database=_env("PG_DATABASE", "retailiq"),
            user=_env("PG_USER", "retailiq"),
            password=_read_password(),
            sslmode=_env("PG_SSLMODE", "prefer"),
        ),
        spark_master=_env("SPARK_MASTER", "local[*]"),
        spark_managed=_env("SPARK_MANAGED", "0") == "1",
        spark_jars_dir=_env("SPARK_JARS_DIR"),
        spark_driver_memory=_env("SPARK_DRIVER_MEMORY", "6g"),
        log_dir=_env("LOG_DIR", _join(data_root, "logs")),
    )
