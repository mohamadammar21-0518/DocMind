#!/usr/bin/env bash
set -euo pipefail

domain=${1:-${DOCMIND_DOMAIN:?Pass the DocMind HTTPS hostname or set DOCMIND_DOMAIN}}
[[ "$domain" =~ ^[a-zA-Z0-9.-]+$ ]]
curl --fail --silent --show-error --max-time 10 "https://$domain/" >/dev/null
curl --fail --silent --show-error --max-time 10 "https://$domain/api/ready" |
  python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin).get("ready") is True else 1)'
