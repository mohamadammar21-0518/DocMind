#!/usr/bin/env bash
set -euo pipefail

# Run from the project checkout with Docker Engine and the Compose plugin installed.
docker compose version
docker info --format '{{.ServerVersion}}'
exec bash scripts/deploy-ec2.sh "${1:-/home/ubuntu/.docmind.env}"
