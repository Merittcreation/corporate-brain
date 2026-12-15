# Restart proof: load in one process, exit, then ask in a brand-new process.
# The second process has no in-memory state; any answer must come from Cognee's on-disk storage.
# Requires a real LLM key in .env (see .env.example). Run from the repo root.
param([string]$Python = "python")  # pass your venv python, e.g. -Python .\.venv\Scripts\python.exe
$ErrorActionPreference = "Continue"  # native stderr (Cognee logs) must not abort the script
function Run($a) { & $Python agent.py @a 2>$null; if ($LASTEXITCODE -ne 0) { Write-Error "agent.py $a failed (exit $LASTEXITCODE)"; exit 1 } }
if (-not (Test-Path .env)) { Write-Error "No .env found - copy .env.example to .env and add your key. Refusing to fake the proof."; exit 1 }

Write-Host "== Process 1: load, then exit =="
Run @("forget")
Run @("load")
Write-Host "== Process 1 has exited. Storage on disk: =="
Get-ChildItem .cognee_system -Recurse -File | Select-Object -First 5 FullName, Length

Write-Host "== Process 2 (brand-new): ask =="
Run @("ask","Order A-2001: buyer is Malee, but the name on the prayer card reads Somsri. Can we send the photo?")
Write-Host "== Process 3 (brand-new): matching names =="
Run @("ask","Order A-2002: buyer is Malee and the prayer card also reads Malee. Can we send it?")
