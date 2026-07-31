#!/usr/bin/env bash
set -euo pipefail

# Wrapper around scripts/create_superadmin.py that loads api/.env first, matching
# run_migrate.sh. Arguments are forwarded, e.g.
#   ./scripts/run_create_superadmin.sh --email admin@example.com
#   ./scripts/run_create_superadmin.sh --promote someone@example.com

BASE_DIR="$(cd "$(dirname "$(dirname "${BASH_SOURCE[0]}")")" && pwd)"
ENV_FILE="$BASE_DIR/api/.env"

if [[ -f "$ENV_FILE" ]]; then
  set -a && . "$ENV_FILE" && set +a
fi

cd "$BASE_DIR"
exec python -m scripts.create_superadmin "$@"
