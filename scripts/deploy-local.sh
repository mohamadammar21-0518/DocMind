#!/usr/bin/env bash
set -euo pipefail

: "${EC2_HOST:?Set EC2_HOST to the SSH hostname}"
remote_config=${1:-/home/ubuntu/.docmind.env}
[[ "$remote_config" =~ ^/[a-zA-Z0-9._/-]+$ ]]
# SSH uses the caller's SSH agent or SSH configuration and pinned known_hosts.
ssh -o StrictHostKeyChecking=yes -- "ubuntu@$EC2_HOST" \
  "cd /home/ubuntu/DocMind-AI && git pull --ff-only origin main && bash scripts/deploy-ec2.sh '$remote_config'"
