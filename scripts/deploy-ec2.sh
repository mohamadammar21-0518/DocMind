#!/usr/bin/env bash
set -euo pipefail

repo="$HOME/DocMind-AI"
settings="$HOME/.config/docmind-deploy"
state="$HOME/.local/state/docmind-deploy"
app=docmind-unified
backup=docmind-unified-previous
# The numeric ID stays the same if the GitHub repository is renamed.
github_repo_id=1244071804

mkdir -p "$state"
exec 9>"$state/lock"
flock -n 9 || exit 0

exists() {
  docker container inspect "$1" >/dev/null 2>&1
}

ready() {
  curl -fsS --max-time 3 http://127.0.0.1:8180/api/ready | \
    python3 -c 'import json, sys; sys.exit(json.load(sys.stdin).get("ready") is not True)' &&
    curl -fsS --max-time 3 http://127.0.0.1:8180/ >/dev/null
}

restore() {
  if exists "$backup"; then
    if exists "$app"; then
      docker rm -f "$app" >/dev/null || return
    fi
    docker rename "$backup" "$app" &&
      docker start "$app" >/dev/null
  fi
}

# Recover an interrupted replacement before considering another release.
if exists "$backup"; then
  if exists "$app" && ready; then
    docker rm "$backup" >/dev/null
  else
    restore
  fi
fi

test -s "$settings/clerk-publishable-key"
test -s "$HOME/.docmind.env"
test -s "$settings/runtime.env"
docker network inspect docmind-release >/dev/null
docker volume inspect docmind-release-data >/dev/null
exists "$app"

git -C "$repo" fetch --no-tags origin main
sha=$(git -C "$repo" rev-parse FETCH_HEAD)
image="docmind-unified:$sha"
current=$(docker inspect --format '{{.Config.Image}}' "$app")
if [[ "$current" == "$image" ]] && ready; then
  exit 0
fi

runs_url="https://api.github.com/repositories/$github_repo_id/actions/workflows/ci.yml/runs"
run=$(curl -fsS --retry 2 --max-time 15 \
  -H 'Accept: application/vnd.github+json' \
  "$runs_url?branch=main&head_sha=$sha&per_page=1" |
  python3 -c '
import json, sys
runs = json.load(sys.stdin)["workflow_runs"]
if (runs and runs[0]["event"] in {"push", "workflow_dispatch"}
        and runs[0]["conclusion"] == "success" and runs[0]["head_sha"] == sys.argv[1]):
    print(str(runs[0]["id"]) + "." + str(runs[0]["run_attempt"]))
' "$sha")

if [[ -z "$run" || "$(cat "$state/failed-run" 2>/dev/null || true)" == "$run" ]]; then
  exit 0
fi

clerk_hash=$(sha256sum "$settings/clerk-publishable-key")

# Build only the files the image needs, excluding environment files and Git metadata.
git -C "$repo" archive "$sha" Dockerfile.ec2 Dockerfile.ec2.dockerignore 'backend/*.py' backend/requirements.txt \
  frontend/package.json frontend/bun.lock frontend/index.html frontend/vite.config.js \
  frontend/src frontend/public |
  docker build --file Dockerfile.ec2 --tag "$image" \
    --build-arg "CLERK_CONFIG_HASH=${clerk_hash%% *}" \
    --secret "id=clerk_publishable_key,src=$settings/clerk-publishable-key" -

remote_tip=$(git -C "$repo" ls-remote origin refs/heads/main)
if [[ "${remote_tip%%$'\t'*}" != "$sha" ]]; then
  echo "A newer push arrived during the build. Waiting for its CI result."
  exit 0
fi

rollback_on_exit() {
  status=$?
  trap - EXIT
  if (( status != 0 )); then
    printf '%s\n' "$run" > "$state/failed-run"
    if ! restore; then
      echo "Automatic rollback failed. Check Docker on EC2." >&2
    fi
  fi
  exit "$status"
}

trap rollback_on_exit EXIT
trap 'exit 1' INT TERM
docker rename "$app" "$backup"
docker stop "$backup" >/dev/null
docker run -d --name "$app" --restart unless-stopped --network docmind-release \
  --env-file "$HOME/.docmind.env" --env-file "$settings/runtime.env" \
  -e DATABASE_URL=sqlite:////data/sessions.db -e CHROMA_PERSIST_DIR=/data/chroma_db \
  -v docmind-release-data:/data -p 127.0.0.1:8180:8080 "$image" >/dev/null

for ((attempt = 1; attempt <= 20; attempt++)); do
  if ready 2>/dev/null; then
    trap - EXIT INT TERM
    docker rm "$backup" >/dev/null
    if [[ "$current" =~ ^docmind-unified:[0-9a-f]{40}$ && "$current" != "$image" ]]; then
      docker image rm "$current" >/dev/null 2>&1 || true
    fi
    rm -f "$state/failed-run"
    echo "Deployed $sha"
    exit 0
  fi
  sleep 3
done

docker logs --tail 40 "$app" >&2
echo "Release did not become ready. Restoring the previous container." >&2
exit 1
