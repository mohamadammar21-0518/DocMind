#!/usr/bin/env bash
set -euo pipefail

# Compose handles container restart policy. A failed probe exits nonzero for cron.
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec bash "$script_dir/check-status.sh" "$@"
