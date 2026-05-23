# ==============================================================
# JobsmaticAI Local Agent — Windows Installer (PowerShell)
# Gap Fix: Windows native support (no WSL2 required)
#
# Run in PowerShell as Administrator:
#   irm https://api.jobsmaticai.com/install_windows.ps1 | iex
# Or with user ID tracking:
#   & ([scriptblock]::Create((irm https://api.jobsmaticai.com/install_windows.ps1))) --user-id YOUR_ID
# ==============================================================

param([string]$UserId = "")

$API_URL      = "https://api.jobsmaticai.com"
$AGENT_VER    = "1.0.0"
$DATA_DIR     = "$env:USERPROFILE\.jobsmaticai"
$AGENT_DIR    = "$DATA_DIR\agent"
$VENV_DIR     = "$AGENT_DIR\.venv"
$REPO_URL     = "https://github.com/venkatanagads/jobsmaticai/archive/main.zip"

$ErrorActionPreference = "Stop"

function Report($Step, $Extra = "") {
    if ($UserId) {
        $body = "{`"user_id`":`"$UserId`",`"step`":`"$Step`",`"os_platform`":`"windows`",`"agent_version`":`"$AGENT_VER`"$Extra}"
        try { Invoke-RestMethod -Uri "$API_URL/onboarding/progress" -Method POST -Body $body -ContentType "application/json" -TimeoutSec 5 | Out-Null } catch {}
    }
}

function LogEvent($Event, $Detail = "{}") {
    if ($UserId) {
        $body = "{`"user_id`":`"$UserId`",`"event`":`"$Event`",`"detail`":$Detail}"
        try { Invoke-RestMethod -Uri "$API_URL/onboarding/event" -Method POST -Body $body -ContentType "application/json" -TimeoutSec 5 | Out-Null } catch {}
    }
}

function ReportError($Msg) {
    if ($UserId) {
        $escaped = $Msg -replace '"', '\"'
        $body = "{`"user_id`":`"$UserId`",`"step`":`"error`",`"install_error`":`"$escaped`"}"
        try { Invoke-RestMethod -Uri "$API_URL/onboarding/progress" -Method POST -Body $body -ContentType "application/json" -TimeoutSec 5 | Out-Null } catch {}
    }
}

Write-Host ""
Write-Host "  ╔═══════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "  ║   JobsmaticAI Agent Installer         ║" -ForegroundColor Cyan
Write-Host "  ║   Windows · jobsmaticai.com · v$AGENT_VER   ║" -ForegroundColor Cyan
Write-Host "  ╚═══════════════════════════════════════╝" -ForegroundColor Cyan
Write-Host ""

New-Item -ItemType Directory -Force -Path $DATA_DIR, $AGENT_DIR, "$DATA_DIR\logs", "$DATA_DIR\certs", "$DATA_DIR\profiles" | Out-Null
Report "downloading"
LogEvent "install_started" "{`"os`":`"windows`"}"

# ── 1. Check Python ──────────────────────────────────────────
Write-Host "→ [1/8] Checking Python 3.11+..." -ForegroundColor Yellow
try {
    $pyVer = (python --version 2>&1).ToString()
    $minor = [int]($pyVer -replace '.*3\.(\d+).*','$1')
    if ($minor -lt 11) { throw "Python 3.11+ required, found $pyVer" }
    Write-Host "  ✓ $pyVer" -ForegroundColor Green
    LogEvent "python_ok" "{`"version`":`"$pyVer`"}"
} catch {
    # Try winget install
    Write-Host "  Installing Python 3.12 via winget..." -ForegroundColor Yellow
    winget install --id Python.Python.3.12 --silent --accept-package-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
    LogEvent "python_installed" "{}"
}

# ── 2. Install Ollama ────────────────────────────────────────
Write-Host "→ [2/8] Installing Ollama..." -ForegroundColor Yellow
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    $ollamaInstaller = "$env:TEMP\ollama_setup.exe"
    Invoke-WebRequest -Uri "https://ollama.com/download/OllamaSetup.exe" -OutFile $ollamaInstaller
    Start-Process -FilePath $ollamaInstaller -ArgumentList "/S" -Wait
    $env:Path += ";$env:LOCALAPPDATA\Programs\Ollama"
    LogEvent "ollama_installed" "{}"
}
Write-Host "  ✓ Ollama ready" -ForegroundColor Green

# ── 3. Start Ollama + pull model ─────────────────────────────
Write-Host "→ [3/8] Starting Ollama service..." -ForegroundColor Yellow
Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden
Start-Sleep -Seconds 3
LogEvent "ollama_service_started" "{}"

Write-Host "→ [4/8] Downloading Llama 3.1 8B model (~5GB)..." -ForegroundColor Yellow
Write-Host "  This may take 5-15 minutes. Please wait." -ForegroundColor Gray
Report "installing" ",`"ollama_model`":`"llama3.1`""
ollama pull llama3.1
LogEvent "model_download_complete" "{`"model`":`"llama3.1`"}"
Write-Host "  ✓ Model ready" -ForegroundColor Green

# ── 4. Download agent ────────────────────────────────────────
Write-Host "→ [5/8] Downloading JobsmaticAI agent..." -ForegroundColor Yellow
$zipPath = "$env:TEMP\jobsmaticai.zip"
Invoke-WebRequest -Uri $REPO_URL -OutFile $zipPath
Expand-Archive -Path $zipPath -DestinationPath $AGENT_DIR -Force
$extracted = Get-ChildItem -Path $AGENT_DIR -Directory | Select-Object -First 1
if ($extracted.Name -ne "src") { Rename-Item $extracted.FullName "src" }
LogEvent "agent_downloaded" "{`"version`":`"$AGENT_VER`"}"
Write-Host "  ✓ Agent downloaded" -ForegroundColor Green

# ── 5. Python virtual env ────────────────────────────────────
Write-Host "→ [6/8] Setting up Python environment..." -ForegroundColor Yellow
python -m venv $VENV_DIR
& "$VENV_DIR\Scripts\pip.exe" install --quiet --upgrade pip
& "$VENV_DIR\Scripts\pip.exe" install --quiet -r "$AGENT_DIR\src\agent\requirements.txt"
& "$VENV_DIR\Scripts\playwright.exe" install chromium --with-deps 2>$null
LogEvent "python_env_ready" "{}"
Write-Host "  ✓ Environment ready" -ForegroundColor Green

# ── 6. Generate certificates ─────────────────────────────────
Write-Host "→ [7/8] Generating security certificates..." -ForegroundColor Yellow
& "$VENV_DIR\Scripts\python.exe" -c @"
import sys; sys.path.insert(0, '$($AGENT_DIR -replace '\\','/')/src/agent')
from app.config import settings
from app.security.mtls import generate_certs_if_missing
generate_certs_if_missing()
"@
LogEvent "certs_generated" "{}"
Write-Host "  ✓ Certificates generated" -ForegroundColor Green

# ── 7. Create .env and start script ──────────────────────────
Write-Host "→ [8/8] Creating config and startup..." -ForegroundColor Yellow
$envFile = "$DATA_DIR\.env"
if (-not (Test-Path $envFile)) {
@"
DOMAIN=jobsmaticai.com
APP_URL=https://app.jobsmaticai.com
AGENT_PORT=7432
OLLAMA_MODEL=llama3.1
OLLAMA_FALLBACK=mistral
DAILY_RUN_HOUR=7
MAX_APPLICATIONS_PER_DAY=50
MIN_MATCH_SCORE=60.0
DEV_MODE=false
"@ | Out-File -FilePath $envFile -Encoding UTF8
}

$startScript = "$DATA_DIR\start.ps1"
@"
Start-Process ollama -ArgumentList 'serve' -WindowStyle Hidden
Start-Sleep -Seconds 2
Set-Location '$AGENT_DIR\src\agent'
& '$VENV_DIR\Scripts\uvicorn.exe' app.main:app ``
  --host 127.0.0.1 ``
  --port 7432 ``
  --ssl-keyfile '$DATA_DIR\certs\server.key' ``
  --ssl-certfile '$DATA_DIR\certs\server.crt' ``
  --log-level info
"@ | Out-File -FilePath $startScript -Encoding UTF8

# ── Register as Windows startup task ─────────────────────────
$action  = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-WindowStyle Hidden -File `"$startScript`""
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings_task = New-ScheduledTaskSettingsSet -RestartOnIdle -ExecutionTimeLimit (New-TimeSpan -Hours 0)
Register-ScheduledTask -TaskName "JobsmaticAI Agent" -Action $action -Trigger $trigger -Settings $settings_task -Force | Out-Null
LogEvent "autostart_registered" "{`"method`":`"task_scheduler`"}"
Write-Host "  ✓ Auto-start registered (Windows Task Scheduler)" -ForegroundColor Green

# ── Start now ─────────────────────────────────────────────────
Start-Process powershell -ArgumentList "-WindowStyle Hidden -File `"$startScript`""
Start-Sleep -Seconds 5

Report "installed" ",`"agent_installed`":true,`"agent_version`":`"$AGENT_VER`""
LogEvent "agent_started" "{`"port`":7432}"

Write-Host ""
Write-Host "  ╔══════════════════════════════════════════════════════╗" -ForegroundColor Green
Write-Host "  ║  ✅ JobsmaticAI installed and running!               ║" -ForegroundColor Green
Write-Host "  ╚══════════════════════════════════════════════════════╝" -ForegroundColor Green
Write-Host ""
Write-Host "  Next — install the browser certificate:" -ForegroundColor Cyan
Write-Host "  1. Open: $DATA_DIR\certs\client.p12" -ForegroundColor White
Write-Host "  2. Password: jobsmaticai" -ForegroundColor White
Write-Host "  3. Store: Current User → Personal" -ForegroundColor White
Write-Host ""
Write-Host "  Then visit: https://app.jobsmaticai.com/onboarding" -ForegroundColor Cyan
Write-Host ""
