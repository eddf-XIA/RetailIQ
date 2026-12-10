"""Build the consolidated submission ZIP from the committed repository tree.

    python Scripts/tools/package_submission.py [--out ../RetailIQ_Final_Submission.zip]

Uses ``git archive`` on HEAD, so only committed files are included and untracked secrets, data and
local state cannot leak in. The archive is then audited: the required top-level layout must be
present, and no secret-like or raw-data files are allowed.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = ["README.md", "References.md", "Docs/", "Scripts/", "Docker/", ".github/workflows/", "BI/", "Video/"]
FORBIDDEN = re.compile(
    r"(^|/)(\.env|deploy\.env|terraform\.tfvars|pg_password(\.txt)?)$|\.tfstate|\.pem$|credentials.*\.json"
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT.parent / "RetailIQ_Final_Submission.zip"))
    out = Path(parser.parse_args().out)
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    if dirty:
        print("Refusing to package: commit or stash local changes first.\n" + dirty)
        return 1
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    subprocess.run(
        ["git", "archive", "--format=zip", "--prefix=RetailIQ/", "-o", str(out), "HEAD"], cwd=ROOT, check=True
    )
    with zipfile.ZipFile(out) as zf:
        names = [n.removeprefix("RetailIQ/") for n in zf.namelist()]
    missing = [r for r in REQUIRED if not any(n == r or n.startswith(r) for n in names)]
    forbidden = [n for n in names if FORBIDDEN.search(n)]
    raw_csv = [n for n in names if n.endswith(".csv") and not n.startswith(("Scripts/tests/fixtures/", "Docs/"))]
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"{out} ({out.stat().st_size / 1e6:.1f} MB, {len(names)} entries) commit {commit[:12]} sha256 {digest[:16]}")
    for label, items in (("missing required paths", missing), ("forbidden files", forbidden), ("raw data", raw_csv)):
        if items:
            print(f"ERROR {label}: {items}")
    return 1 if (missing or forbidden or raw_csv) else 0


if __name__ == "__main__":
    sys.exit(main())
