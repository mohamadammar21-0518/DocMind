#!/usr/bin/env bash
set -euo pipefail

config=${1:?Usage: scripts/deploy-ec2.sh ENV_FILE}
compose=(docker compose --project-name docmind --env-file "$config")
"${compose[@]}" config --quiet
"${compose[@]}" build
"${compose[@]}" run --rm --no-deps frontend caddy validate --config /etc/caddy/Caddyfile

if docker container inspect docmind-backend >/dev/null 2>&1; then
  if [[ $(docker inspect -f '{{.State.Running}}' docmind-backend) == true ]]; then
    # Back up the legacy database from the old container into the existing volume.
    docker exec -i docmind-backend python - <<'PY'
import os
import sqlite3
from contextlib import closing
from pathlib import Path

source = Path("/app/sessions.db")
target = Path("/data/sessions.db")
if source.is_file() and not target.exists():
    pending = target.with_suffix(".migration")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as old:
        with closing(sqlite3.connect(pending)) as new:
            old.backup(new)
    os.replace(pending, target)
PY
    docker stop docmind-backend >/dev/null
  fi
fi
if [[ $(docker ps --filter 'name=^/docmind-frontend$' --format '{{.Names}}') == docmind-frontend ]]; then
  docker stop docmind-frontend >/dev/null
fi

"${compose[@]}" up -d --no-build --wait --wait-timeout 150
domain=$("${compose[@]}" config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["frontend"]["environment"]["DOCMIND_DOMAIN"])')
check_url() {
  curl --fail --silent --show-error --max-time 10 --retry 12 --retry-all-errors --retry-delay 5 \
    --resolve "$domain:443:127.0.0.1" "https://$domain$1"
}
check_url / >/dev/null
check_url /api/ready | python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin).get("ready") is True else 1)'
