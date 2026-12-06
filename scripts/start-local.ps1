$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$frontendPath = Join-Path $projectRoot 'frontend'
$backendPath = Join-Path $projectRoot 'backend'
$vitePath = Join-Path $frontendPath 'node_modules/vite/bin/vite.js'
$venvPython = Join-Path $backendPath '.venv/Scripts/python.exe'

if (-not (Test-Path -LiteralPath $vitePath)) {
    throw 'Frontend dependencies are missing. Run bun install --frozen-lockfile in frontend first.'
}
$docmindPython = if (Test-Path -LiteralPath $venvPython) { $venvPython } else { 'python' }
@'
from importlib.util import find_spec
from sys import exit

missing = [name for name in ("fastapi", "uvicorn", "chromadb", "jwt", "ragas") if find_spec(name) is None]
if missing:
    exit("Install backend/requirements.txt first (missing: " + ", ".join(missing) + ")")
'@ | & $docmindPython -
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Push-Location -LiteralPath $frontendPath
$originalApiUrl = $env:VITE_API_URL
try {
    $env:VITE_API_URL = '/api'
    node $vitePath build --mode standalone
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    $env:VITE_API_URL = $originalApiUrl
    Pop-Location
}

Push-Location -LiteralPath $backendPath
try {
    & $docmindPython -X utf8 -m uvicorn local:app --host 127.0.0.1 --port 5173
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
