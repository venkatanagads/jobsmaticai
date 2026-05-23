#!/bin/bash
# ============================================================
# JobsmaticAI Local Agent — Installer
# Supports macOS and Linux
# Usage: curl -sSL https://api.jobsmaticai.com/install.sh | bash
# Or:    curl -sSL https://api.jobsmaticai.com/install.sh | bash -s -- --user-id YOUR_USER_ID
# ============================================================
set -e

API_URL="https://api.jobsmaticai.com"
AGENT_VERSION="1.0.0"
AGENT_DIR="$HOME/.jobsmaticai/agent"
DATA_DIR="$HOME/.jobsmaticai"
VENV="$AGENT_DIR/.venv"
REPO="https://github.com/venkatanagads/jobsmaticai"

# Parse optional --user-id flag (passed by onboarding page)
USER_ID=""
while [[ "$#" -gt 0 ]]; do
  case $1 in
    --user-id) USER_ID="$2"; shift ;;
  esac
  shift
done

# Detect OS
OS_TYPE="unknown"
if [[ "$OSTYPE" == "darwin"* ]]; then OS_TYPE="mac"
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then OS_TYPE="linux"
elif [[ "$OSTYPE" == "msys"* || "$OSTYPE" == "cygwin"* ]]; then OS_TYPE="windows"
fi

# ── Reporting helper ──────────────────────────────────────────
report() {
  local STEP="$1"; local EXTRA="${2:-}"
  if [ -n "$USER_ID" ]; then
    curl -sS -X POST "$API_URL/onboarding/progress" \
      -H "Content-Type: application/json" \
      -d "{\"user_id\":\"$USER_ID\",\"step\":\"$STEP\",\"os_platform\":\"$OS_TYPE\",\"agent_version\":\"$AGENT_VERSION\"$EXTRA}" \
      >/dev/null 2>&1 || true
  fi
}

log_event() {
  local EVENT="$1"; local DETAIL="${2:-{\}}"
  if [ -n "$USER_ID" ]; then
    curl -sS -X POST "$API_URL/onboarding/event" \
      -H "Content-Type: application/json" \
      -d "{\"user_id\":\"$USER_ID\",\"event\":\"$EVENT\",\"detail\":$DETAIL}" \
      >/dev/null 2>&1 || true
  fi
}

report_error() {
  local MSG="$1"
  if [ -n "$USER_ID" ]; then
    curl -sS -X POST "$API_URL/onboarding/progress" \
      -H "Content-Type: application/json" \
      -d "{\"user_id\":\"$USER_ID\",\"step\":\"error\",\"install_error\":\"$MSG\"}" \
      >/dev/null 2>&1 || true
  fi
}

# ── Trap errors and report them ───────────────────────────────
trap 'report_error "Install failed at line $LINENO: $BASH_COMMAND"' ERR

echo ""
echo "  ╔═══════════════════════════════════════╗"
echo "  ║     JobsmaticAI Agent Installer       ║"
echo "  ║     jobsmaticai.com · v$AGENT_VERSION      ║"
echo "  ╚═══════════════════════════════════════╝"
echo ""

mkdir -p "$DATA_DIR" "$AGENT_DIR"
mkdir -p "$DATA_DIR/logs" "$DATA_DIR/certs" "$DATA_DIR/profiles"

report "downloading"
log_event "install_started" "{\"os\":\"$OS_TYPE\"}"

# ── 1. Check Python ───────────────────────────────────────────
echo "→ [1/8] Checking Python 3.11+..."
if ! command -v python3 &>/dev/null; then
  report_error "Python 3 not found"
  echo "✗ Python 3 not found. Install from https://python.org"; exit 1
fi
PY_VER=$(python3 -c "import sys; print(sys.version_info.minor)")
if [ "$PY_VER" -lt 11 ]; then
  report_error "Python 3.11+ required, found 3.$PY_VER"
  echo "✗ Python 3.11+ required (found 3.$PY_VER)"; exit 1
fi
echo "  ✓ Python 3.$PY_VER"
log_event "python_ok" "{\"version\":\"3.$PY_VER\"}"

# ── 2. Install Ollama ─────────────────────────────────────────
echo "→ [2/8] Installing Ollama (local AI engine)..."
if ! command -v ollama &>/dev/null; then
  curl -fsSL https://ollama.com/install.sh | sh
  log_event "ollama_installed" "{}"
else
  log_event "ollama_already_present" "{}"
fi
echo "  ✓ Ollama ready"

# ── 3. Start Ollama service ───────────────────────────────────
echo "→ [3/8] Starting Ollama service..."
ollama serve >/dev/null 2>&1 &
sleep 3
log_event "ollama_service_started" "{}"

# ── 4. Pull LLM model ─────────────────────────────────────────
echo "→ [4/8] Downloading Llama 3.1 8B model (~5GB — first time only)..."
echo "  This may take 5–15 minutes depending on your internet speed."
report "installing" ",\"ollama_model\":\"llama3.1\""
log_event "model_download_started" "{\"model\":\"llama3.1\"}"
ollama pull llama3.1
log_event "model_download_complete" "{\"model\":\"llama3.1\"}"
echo "  ✓ Llama 3.1 8B ready"

# ── 4b. Pull secondary LLM: Qwen2.5 7B ───────────────────────
echo "→ [4b/8] Downloading Qwen2.5 7B (~4.7GB — second LLM for parallel job processing)..."
echo "  Enables dual-LLM mode: both models process jobs simultaneously, halving pipeline time."
log_event "model_download_started" "{\"model\":\"qwen2.5:7b\"}"
ollama pull qwen2.5:7b
log_event "model_download_complete" "{\"model\":\"qwen2.5:7b\"}"
echo "  ✓ Qwen2.5 7B ready"

# ── 5. Download agent code ────────────────────────────────────
echo "→ [5/8] Downloading JobsmaticAI agent..."
if command -v git &>/dev/null; then
  if [ -d "$AGENT_DIR/src/.git" ]; then
    cd "$AGENT_DIR/src" && git pull --quiet
  else
    git clone --depth 1 "$REPO" "$AGENT_DIR/src" --quiet
  fi
else
  curl -sSL "$REPO/archive/main.tar.gz" | tar -xz -C "$AGENT_DIR"
  mv "$AGENT_DIR/jobsmaticai-main" "$AGENT_DIR/src" 2>/dev/null || true
fi
log_event "agent_downloaded" "{\"version\":\"$AGENT_VERSION\"}"
echo "  ✓ Agent code downloaded"

# ── 6. Python virtual environment ────────────────────────────
echo "→ [6/8] Setting up Python environment..."
python3 -m venv "$VENV"
source "$VENV/bin/activate"
pip install --quiet --upgrade pip
pip install --quiet -r "$AGENT_DIR/src/agent/requirements.txt"
playwright install chromium --with-deps >/dev/null 2>&1 || true
log_event "python_env_ready" "{}"
echo "  ✓ Python environment ready"

# ── 7. Generate mTLS certificates ────────────────────────────
echo "→ [7/8] Generating security certificates..."
python3 -c "
import sys; sys.path.insert(0,'$AGENT_DIR/src/agent')
from app.config import settings
from app.security.mtls import generate_certs_if_missing
generate_certs_if_missing()
"
log_event "certs_generated" "{}"
echo "  ✓ Certificates generated at $DATA_DIR/certs/"

# ── 8. Create config + start script ──────────────────────────
echo "→ [8/8] Creating config and startup..."
ENV_FILE="$DATA_DIR/.env"
if [ ! -f "$ENV_FILE" ]; then
cat > "$ENV_FILE" << ENVEOF
DOMAIN=jobsmaticai.com
APP_URL=https://app.jobsmaticai.com
AGENT_PORT=7432
OLLAMA_MODEL=llama3.1
OLLAMA_FALLBACK=mistral
DAILY_RUN_HOUR=7
MAX_APPLICATIONS_PER_DAY=50
MIN_MATCH_SCORE=60.0
DEV_MODE=false
ENVEOF
fi

START_SCRIPT="$DATA_DIR/start.sh"
cat > "$START_SCRIPT" << STARTEOF
#!/bin/bash
source $VENV/bin/activate
ollama serve >/dev/null 2>&1 &
sleep 2
cd $AGENT_DIR/src/agent
uvicorn app.main:app \\
  --host 127.0.0.1 \\
  --port 7432 \\
  --ssl-keyfile $DATA_DIR/certs/server.key \\
  --ssl-certfile $DATA_DIR/certs/server.crt \\
  --log-level info >> $DATA_DIR/logs/agent.log 2>&1
STARTEOF
chmod +x "$START_SCRIPT"

# ── macOS: LaunchAgent (auto-start on login) ──────────────────
if [[ "$OS_TYPE" == "mac" ]]; then
  PLIST="$HOME/Library/LaunchAgents/com.jobsmaticai.agent.plist"
  cat > "$PLIST" << PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobsmaticai.agent</string>
  <key>ProgramArguments</key>
  <array><string>$START_SCRIPT</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DATA_DIR/logs/agent.log</string>
  <key>StandardErrorPath</key><string>$DATA_DIR/logs/agent_error.log</string>
</dict></plist>
PLISTEOF
  launchctl unload "$PLIST" 2>/dev/null || true
  launchctl load "$PLIST"
  log_event "autostart_registered" "{\"method\":\"launchagent\"}"
  echo "  ✓ Auto-start registered (macOS LaunchAgent)"
fi

# ── Linux: systemd ────────────────────────────────────────────
if [[ "$OS_TYPE" == "linux" ]]; then
  SERVICE_DIR="$HOME/.config/systemd/user"
  mkdir -p "$SERVICE_DIR"
  cat > "$SERVICE_DIR/jobsmaticai.service" << SVCEOF
[Unit]
Description=JobsmaticAI Local Agent
After=network.target

[Service]
ExecStart=$START_SCRIPT
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
SVCEOF
  systemctl --user daemon-reload 2>/dev/null || true
  systemctl --user enable jobsmaticai 2>/dev/null || true
  systemctl --user start  jobsmaticai 2>/dev/null || true
  log_event "autostart_registered" "{\"method\":\"systemd\"}"
  echo "  ✓ Auto-start registered (systemd)"
fi

# ── Start agent now ───────────────────────────────────────────
echo "  Starting agent..."
bash "$START_SCRIPT" &
sleep 4

# ── Report success ────────────────────────────────────────────
report "installed" ",\"agent_installed\":true,\"agent_version\":\"$AGENT_VERSION\",\"models\":\"llama3.1+qwen2.5:7b\""
log_event "agent_started" "{\"port\":7432}"

echo ""
echo "  ╔══════════════════════════════════════════════════════╗"
echo "  ║  ✅ JobsmaticAI installed and running!               ║"
echo "  ╚══════════════════════════════════════════════════════╝"
echo ""
echo "  Next — install the browser certificate:"
echo "  1. Open: $DATA_DIR/certs/client.p12"
echo "  2. Password: jobsmaticai"
echo "  3. On macOS: open Keychain → find JobsmaticAI-Browser → Always Trust"
echo ""
echo "  Then go to: https://app.jobsmaticai.com/onboarding"
echo "  Agent logs: $DATA_DIR/logs/agent.log"
echo ""
