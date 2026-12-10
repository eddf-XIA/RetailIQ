#!/usr/bin/env bash
# One-command start of the RetailIQ Local Execution Environment with Docker Compose.
#
#   bash Docker/up.sh             # build images, run the full pipeline, start the dashboard
#   bash Docker/up.sh --verify    # additionally run the independent verification suite
#
# Creates a random PostgreSQL password in Docker/secrets/pg_password.txt on first use
# (git-ignored). Dashboard: http://localhost:${RETAILIQ_DASHBOARD_PORT:-8501}
set -euo pipefail

cd "$(dirname "$0")"
compose=(docker compose -f docker-compose.yml)

mkdir -p ../Docs/generated ../data/source
# The directory blocks other host users; the file itself must stay readable (0644) because the
# postgres image reads POSTGRES_PASSWORD_FILE after dropping to its own unprivileged user.
mkdir -p secrets
chmod 700 secrets
if [[ ! -s secrets/pg_password.txt ]]; then
  python3 -c 'import secrets; print(secrets.token_urlsafe(24))' > secrets/pg_password.txt 2>/dev/null \
    || head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32 > secrets/pg_password.txt
  chmod 644 secrets/pg_password.txt
  echo "Created Docker/secrets/pg_password.txt"
fi

# Run containers as the invoking user so generated reports in Docs/generated stay writable.
if [[ "$(uname -s)" == "Linux" ]]; then
  RETAILIQ_UID="$(id -u)"
  RETAILIQ_GID="$(id -g)"
  export RETAILIQ_UID RETAILIQ_GID
fi

"${compose[@]}" build
"${compose[@]}" up -d postgres
"${compose[@]}" run --rm pipeline
if [[ "${1:-}" == "--verify" ]]; then
  "${compose[@]}" --profile verify run --rm verify
fi
"${compose[@]}" up -d --no-deps dashboard
echo "RetailIQ dashboard: http://localhost:${RETAILIQ_DASHBOARD_PORT:-8501}"
