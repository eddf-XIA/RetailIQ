"""Automated acquisition of the Mendeley Data source files into the landing zone.

Two retrieval modes share one verification path:

* ``remote`` (default): list files through the Mendeley Data public REST API, compare the
  API-reported SHA-256 with the pinned source manifest, stream each file, and verify the
  digest of the bytes actually received.
* ``local``: copy previously downloaded originals from ``RETAILIQ_SOURCE_DIR`` (offline use),
  with the same SHA-256 verification.

Landed files are immutable: a file whose digest already matches is never rewritten, so
reruns are idempotent. A ``_manifest.json`` records provenance for every landed file and
the deterministic ingestion batch id used by all downstream layers.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import fsspec
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from retailiq.config import Settings
from retailiq.logging_utils import get_logger, log

LOGGER = get_logger("ingest")
MANIFEST_PATH = Path(__file__).with_name("source_manifest.yaml")
CHUNK = 1 << 20


class SourceIntegrityError(RuntimeError):
    """Raised when retrieved bytes do not match the pinned source contract."""


@dataclass
class LandedFile:
    name: str
    entity: str
    path: str
    bytes: int
    sha256: str
    data_rows: int
    retrieval: str
    source_url: str
    retrieved_at: str
    reused_existing: bool


def child_path(directory: str, name: str) -> str:
    """Join a file name onto a local directory or an object-store prefix."""
    if "://" in directory:
        return f"{directory.rstrip('/')}/{name}"
    return str(Path(directory, name))


def load_source_manifest() -> dict:
    """Pinned source contract. RETAILIQ_SOURCE_MANIFEST may point to an alternative contract
    (used by the automated tests with small fixture files)."""
    import yaml

    override = os.environ.get("RETAILIQ_SOURCE_MANIFEST")
    path = Path(override) if override else MANIFEST_PATH
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def batch_id_for(digests: list[str]) -> str:
    """Deterministic batch id: identical source content always maps to the same batch."""
    combined = hashlib.sha256("".join(sorted(digests)).encode()).hexdigest()[:12]
    return f"mendeley-27x8mjm8k4-v1-{combined}"


def _session() -> requests.Session:
    retry = Retry(total=5, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=("GET",))
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers["User-Agent"] = "RetailIQ-Data-Platform/1.0 (UChicago ADSP 31011 course project)"
    return session


def _sha256_and_rows(fs: fsspec.AbstractFileSystem, path: str) -> tuple[str, int, int]:
    digest = hashlib.sha256()
    newlines = 0
    size = 0
    with fs.open(path, "rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
            newlines += chunk.count(b"\n")
            size += len(chunk)
    # Files end with a trailing newline; subtract the header line.
    return digest.hexdigest(), newlines - 1, size


def _fetch_remote_listing(session: requests.Session, url: str) -> dict[str, dict]:
    response = session.get(url, timeout=60)
    response.raise_for_status()
    listing = response.json()
    return {item["filename"]: item for item in listing}


def _download(session: requests.Session, url: str, expected_sha: str, destination: Path) -> None:
    digest = hashlib.sha256()
    with session.get(url, stream=True, timeout=300) as response:
        response.raise_for_status()
        with destination.open("wb") as out:
            for chunk in response.iter_content(CHUNK):
                digest.update(chunk)
                out.write(chunk)
    if digest.hexdigest() != expected_sha:
        raise SourceIntegrityError(
            f"Downloaded {destination.name} has sha256 {digest.hexdigest()}, expected {expected_sha}"
        )


def acquire(settings: Settings) -> dict:
    """Land both source files and return the landing manifest."""
    manifest = load_source_manifest()
    dataset = manifest["dataset"]
    target_dir = settings.landing_dataset_dir
    fs, _ = fsspec.core.url_to_fs(target_dir)
    fs.makedirs(target_dir, exist_ok=True)

    session = _session() if settings.source_mode == "remote" else None
    listing: dict[str, dict] = {}
    if session is not None:
        listing = _fetch_remote_listing(session, dataset["api_files_url"])
        log(LOGGER, "Mendeley API listing retrieved", files=sorted(listing))

    landed: list[LandedFile] = []
    for spec in manifest["files"]:
        name, expected_sha = spec["name"], spec["sha256"]
        target = child_path(target_dir, name)
        reused = False
        if fs.exists(target):
            sha, rows, size = _sha256_and_rows(fs, target)
            if sha == expected_sha:
                reused = True
                log(LOGGER, "Landing file already verified; reusing", file=name, sha256=sha)
            else:
                raise SourceIntegrityError(
                    f"Existing landed file {target} has sha256 {sha}; landing files are immutable. "
                    "Remove it explicitly to re-land."
                )

        if not reused:
            with tempfile.TemporaryDirectory() as tmp:
                staged = Path(tmp, name)
                if settings.source_mode == "remote":
                    if session is None:
                        raise RuntimeError("HTTP session not initialised for remote acquisition")
                    item = listing.get(name)
                    if item is None:
                        raise SourceIntegrityError(f"{name} is not listed by the Mendeley API")
                    api_sha = item["content_details"]["sha256_hash"]
                    if api_sha != expected_sha:
                        raise SourceIntegrityError(
                            f"Upstream {name} changed: API sha256 {api_sha} != pinned {expected_sha}"
                        )
                    url = item["content_details"]["download_url"]
                    log(LOGGER, "Downloading source file", file=name, bytes=spec["bytes"])
                    _download(session, url, expected_sha, staged)
                elif settings.source_mode == "local":
                    if not settings.source_dir:
                        raise ValueError("RETAILIQ_SOURCE_DIR is required when RETAILIQ_SOURCE_MODE=local")
                    source = Path(settings.source_dir, name)
                    if not source.is_file():
                        raise FileNotFoundError(source)
                    shutil.copyfile(source, staged)
                else:
                    raise ValueError(f"Unknown RETAILIQ_SOURCE_MODE {settings.source_mode!r}")
                local_fs = fsspec.filesystem("file")
                sha, _, _ = _sha256_and_rows(local_fs, str(staged))
                if sha != expected_sha:
                    raise SourceIntegrityError(f"{name}: sha256 {sha} != pinned {expected_sha}")
                # Atomic publish: write to a temporary name, then rename into place.
                partial = target + ".partial"
                fs.put_file(str(staged), partial)
                fs.mv(partial, target)
            sha, rows, size = _sha256_and_rows(fs, target)

        if size != spec["bytes"] or rows != spec["expected_rows"]:
            raise SourceIntegrityError(
                f"{name}: {size} bytes / {rows} rows, expected {spec['bytes']} / {spec['expected_rows']}"
            )
        source_url = listing.get(name, {}).get("content_details", {}).get("download_url") or dataset["landing_page"]
        landed.append(
            LandedFile(
                name=name,
                entity=spec["entity"],
                path=target,
                bytes=size,
                sha256=sha,
                data_rows=rows,
                retrieval=settings.source_mode,
                source_url=source_url,
                retrieved_at=datetime.now(UTC).isoformat(timespec="seconds"),
                reused_existing=reused,
            )
        )
        log(LOGGER, "Source file landed and verified", file=name, rows=rows, bytes=size, sha256=sha, reused=reused)

    result = {
        "dataset": dataset,
        "batch_id": batch_id_for([f.sha256 for f in landed]),
        "files": [asdict(f) for f in landed],
    }
    manifest_target = child_path(target_dir, "_manifest.json")
    with fs.open(manifest_target, "w") as handle:
        json.dump(result, handle, indent=2)
    log(LOGGER, "Landing manifest written", batch_id=result["batch_id"], path=manifest_target)
    return result


def read_landing_manifest(settings: Settings) -> dict:
    target = child_path(settings.landing_dataset_dir, "_manifest.json")
    with fsspec.open(target, "r") as handle:
        return json.load(handle)
