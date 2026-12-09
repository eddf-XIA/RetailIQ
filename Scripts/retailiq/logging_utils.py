"""Structured JSON logging shared by every pipeline step."""

from __future__ import annotations

import json
import logging
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

RUN_ID = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "run_id": RUN_ID,
            "msg": record.getMessage(),
        }
        extra = getattr(record, "fields", None)
        if extra:
            payload.update(extra)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(log_dir: str | None = None, level: int = logging.INFO) -> None:
    root = logging.getLogger("retailiq")
    if root.handlers:
        return
    root.setLevel(level)
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(JsonFormatter())
    root.addHandler(stream)
    if log_dir and "://" not in log_dir:
        Path(log_dir).mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(Path(log_dir) / "pipeline.jsonl", encoding="utf-8")
        file_handler.setFormatter(JsonFormatter())
        root.addHandler(file_handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"retailiq.{name}")


def log(logger: logging.Logger, msg: str, level: int = logging.INFO, **fields: object) -> None:
    logger.log(level, msg, extra={"fields": fields})


@contextmanager
def timed_step(logger: logging.Logger, step: str, **fields: object) -> Iterator[dict]:
    """Log start/finish/failure of a pipeline step with its duration."""
    info: dict = {}
    start = time.perf_counter()
    log(logger, f"{step} started", step=step, event="start", **fields)
    try:
        yield info
    except Exception:
        log(
            logger,
            f"{step} failed",
            logging.ERROR,
            step=step,
            event="failed",
            seconds=round(time.perf_counter() - start, 2),
            **fields,
        )
        raise
    log(
        logger,
        f"{step} finished",
        step=step,
        event="finish",
        seconds=round(time.perf_counter() - start, 2),
        **fields,
        **info,
    )
