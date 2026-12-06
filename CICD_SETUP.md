# Run DocMind locally

The local launcher builds the frontend and serves it with FastAPI at `http://127.0.0.1:5173`. The same server handles document uploads, streaming chat, summaries, study notes, and RAGAS evaluation under `/api`.

## First-time setup

From the project root in PowerShell, install the dependencies:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
Push-Location frontend
bun install --frozen-lockfile
Pop-Location
```

Use the values in [.env.example](.env.example) to configure `backend/.env`. Set `GROQ_API_KEY` and `CLERK_ISSUER` and include `http://127.0.0.1:5173` in `CLERK_AUTHORIZED_PARTIES`. Use the publishable key from the same Clerk instance in `frontend/.env.local`. The local launcher uses a relative `/api` path, so leave `VITE_API_URL` unset.

## Start the app

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-local.ps1
```

Open [DocMind](http://127.0.0.1:5173). The [readiness endpoint](http://127.0.0.1:5173/api/ready) checks the backend configuration and storage. Press **Ctrl+C** in the launcher window to stop DocMind.

Use a Clerk development instance for loopback sign-in. Keep `backend/.env` private. With the example storage settings, SQLite and ChromaDB persist in the backend folder.

## Automatic EC2 deployment

Push to `main` to run **DocMind CI**. The EC2 timer checks GitHub every two minutes, builds the exact `main` commit after CI passes, and verifies the new app before removing the previous container. If the new app fails its readiness check, the timer restores the previous container. Deployments reuse the existing Caddy HTTPS proxy and `docmind-release-data` volume. The site can briefly interrupt requests while the container is replaced.

### Enable once on EC2

1. Commit and push these files to `main`. In GitHub, open **Actions** and check that **DocMind CI** passes.
2. Open the existing EC2 Ubuntu terminal in the AWS console. Run the following as `ubuntu`. This reads the Clerk settings from the current deployment and keeps them on EC2.

   ```bash
   (
   set -euo pipefail
   umask 077
   mkdir -p "$HOME/.config/docmind-deploy"
   sed -n 's/^VITE_CLERK_PUBLISHABLE_KEY=//p' "$HOME/docmind-release/frontend/.env.local" |
     tr -d '\r' > "$HOME/.config/docmind-deploy/clerk-publishable-key"
   grep -Eq '^pk_(test|live)_[A-Za-z0-9._-]+$' "$HOME/.config/docmind-deploy/clerk-publishable-key"
   docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' docmind-unified |
     grep -E '^CLERK_(ISSUER|AUTHORIZED_PARTIES)=' > "$HOME/.config/docmind-deploy/runtime.env"
   grep -q '^CLERK_ISSUER=.' "$HOME/.config/docmind-deploy/runtime.env"
   grep -q '^CLERK_AUTHORIZED_PARTIES=.' "$HOME/.config/docmind-deploy/runtime.env"
   grep -q '^GROQ_API_KEY=.' "$HOME/.docmind.env"
   )
   ```

   The setup assumes the existing `~/DocMind-AI` clone, the public GitHub repository, and the running `docmind-unified` container. If the Clerk file is elsewhere, substitute its location before running the `sed` command. On the existing small instance, keep its build swap enabled across reboots if builds exhaust memory.

3. Still in the EC2 terminal, install and start the timer. The temporary checkout leaves the existing checkout and its local edits alone.

   ```bash
   git -C "$HOME/DocMind-AI" fetch origin main
   setup_dir=$(mktemp -d)
   git -C "$HOME/DocMind-AI" archive FETCH_HEAD scripts/deploy-ec2.sh scripts/docmind-deploy.service scripts/docmind-deploy.timer |
     tar -x -C "$setup_dir"
   sudo install -D -m 755 "$setup_dir/scripts/deploy-ec2.sh" /usr/local/lib/docmind/deploy-ec2.sh
   sudo install -m 644 "$setup_dir/scripts/docmind-deploy.service" "$setup_dir/scripts/docmind-deploy.timer" /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now docmind-deploy.timer
   sudo systemctl start --no-block docmind-deploy.service
   ```

4. Check the first deployment in the EC2 terminal. Look for `Deployed <commit>`, then open your HTTPS site and try a PDF upload.

   ```bash
   sudo journalctl -u docmind-deploy.service -f
   ```

After setup, push changes to `main` as usual. GitHub Actions shows the CI result, and the EC2 journal shows the deployment result. To retry a release that rolled back, fix the cause and rerun **DocMind CI** for that commit or push a new commit. To pause future deployments, run `sudo systemctl disable --now docmind-deploy.timer`.
