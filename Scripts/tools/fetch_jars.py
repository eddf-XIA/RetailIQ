"""Download the Delta Lake jars for local Spark from Maven Central with SHA-1 verification.

    python Scripts/tools/fetch_jars.py [target_dir]     (default: .local/jars)

Used by the Local Execution Environment and the pipeline Docker image so that Spark
never resolves packages at runtime. Managed Spark (Dataproc Serverless runtime 4.0)
already ships Delta Lake 4.4.0 and does not use these jars.
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

MAVEN = "https://repo1.maven.org/maven2"
DELTA_VERSION = "4.4.0"
ARTIFACTS = (
    ("io/delta", "delta-spark_2.13", DELTA_VERSION),
    ("io/delta", "delta-storage", DELTA_VERSION),
)


def fetch(target: Path) -> list[Path]:
    target.mkdir(parents=True, exist_ok=True)
    out = []
    for group, artifact, version in ARTIFACTS:
        name = f"{artifact}-{version}.jar"
        url = f"{MAVEN}/{group}/{artifact}/{version}/{name}"
        dest = target / name
        with urllib.request.urlopen(url + ".sha1", timeout=60) as resp:  # noqa: S310 - fixed https URL
            expected = resp.read().decode().split()[0].strip()
        if not dest.exists() or hashlib.sha1(dest.read_bytes()).hexdigest() != expected:  # noqa: S324
            with urllib.request.urlopen(url, timeout=300) as resp:  # noqa: S310
                data = resp.read()
            actual = hashlib.sha1(data).hexdigest()  # noqa: S324 - Maven Central publishes SHA-1
            if actual != expected:
                raise RuntimeError(f"{name}: sha1 {actual} != {expected}")
            dest.write_bytes(data)
        print(f"verified {dest}")
        out.append(dest)
    return out


if __name__ == "__main__":
    fetch(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / ".local" / "jars")
