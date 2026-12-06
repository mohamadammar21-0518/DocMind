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
