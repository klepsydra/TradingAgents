#!/usr/bin/env bash
# Install / refresh the macminim4pro LaunchAgent that keeps the OpenAI-compatible
# MLX proxy listening on Tailscale :8080 (ROBIN-2079 / docs/MLX_LOCAL_LLM.md).
#
# Run on the Mac as user `master`:
#   ~/dev/TradingAgents/scripts/install_mlx_mac_launchd.sh
#   launchctl kickstart -k "gui/$(id -u)/com.klepsydra.mlx-openai-serve"
#
# Requires:
#   - ~/dev/TradingAgents checkout (updated by update-dev-repos)
#   - ~/dev/TradingAgents/state/mlx_mac_serve.env (from sync_ta_peer_secrets.sh)
#   - ~/mlx-heretic/.venv with mlx_lm + model weights
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HERETIC="${MLX_HERETIC_ROOT:-$HOME/mlx-heretic}"
LABEL="com.klepsydra.mlx-openai-serve"
BIN="$HOME/.local/bin/mlx-openai-serve.sh"
PLIST="$HOME/Library/LaunchAgents/${LABEL}.plist"
MODEL_PATH="${MLX_MODEL_PATH:-$HERETIC/gemma-4-12b-abliterated-4bit}"
UID_NUM="$(id -u)"

mkdir -p "$HOME/.local/bin" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs" \
  "$HOME/.local/share/mlx-openai"

if [[ ! -f "$ROOT/state/mlx_mac_serve.env" ]]; then
  echo "missing $ROOT/state/mlx_mac_serve.env — run sync_ta_peer_secrets.sh from shimazu first" >&2
  exit 1
fi
if [[ ! -x "$HERETIC/.venv/bin/mlx_lm.server" && ! -f "$HERETIC/.venv/bin/mlx_lm.server" ]]; then
  echo "missing $HERETIC/.venv mlx_lm.server" >&2
  exit 1
fi

cat >"$BIN" <<'EOF'
#!/bin/bash
set -euo pipefail
export PATH="$HOME/mlx-heretic/.venv/bin:$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin"
ROOT="$HOME/dev/TradingAgents"
HERETIC="$HOME/mlx-heretic"
LOGDIR="$HOME/Library/Logs"
mkdir -p "$LOGDIR" "$HOME/.local/share/mlx-openai"

if [ -f "$ROOT/state/mlx_mac_serve.env" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$ROOT/state/mlx_mac_serve.env"
  set +a
elif [ -f "$HERETIC/mlx_mac_serve.env" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$HERETIC/mlx_mac_serve.env"
  set +a
fi
: "${MLX_OPENAI_API_KEY:?MLX_OPENAI_API_KEY missing}"

MODEL_PATH="${MLX_MODEL_PATH:-$HERETIC/gemma-4-12b-abliterated-4bit}"
UP_HOST=127.0.0.1
UP_PORT=18080
LISTEN=0.0.0.0:8080

if [ -f "$HOME/.local/share/mlx-openai/upstream.pid" ]; then
  kill "$(cat "$HOME/.local/share/mlx-openai/upstream.pid")" 2>/dev/null || true
fi

echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) starting mlx_lm.server model=$MODEL_PATH" >>"$LOGDIR/mlx-openai-upstream.log"
nohup "$HERETIC/.venv/bin/mlx_lm.server" --model "$MODEL_PATH" --host "$UP_HOST" --port "$UP_PORT" \
  >>"$LOGDIR/mlx-openai-upstream.log" 2>&1 &
echo $! >"$HOME/.local/share/mlx-openai/upstream.pid"

for _ in $(seq 1 180); do
  if curl -fsS "http://${UP_HOST}:${UP_PORT}/v1/models" >/dev/null 2>&1; then
    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) upstream ready" >>"$LOGDIR/mlx-openai-upstream.log"
    break
  fi
  sleep 1
done

export MLX_OPENAI_API_KEY MLX_UPSTREAM="http://${UP_HOST}:${UP_PORT}" MLX_PROXY_LISTEN="$LISTEN"
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) starting bearer proxy on $LISTEN" >>"$LOGDIR/mlx-openai-proxy.log"
exec "$HERETIC/.venv/bin/python3" "$ROOT/scripts/mlx_openai_bearer_proxy.py" \
  >>"$LOGDIR/mlx-openai-proxy.log" 2>&1
EOF
chmod 755 "$BIN"

cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${BIN}</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>WorkingDirectory</key>
  <string>${HERETIC}</string>
  <key>StandardOutPath</key>
  <string>${HOME}/Library/Logs/mlx-openai-launchd.out.log</string>
  <key>StandardErrorPath</key>
  <string>${HOME}/Library/Logs/mlx-openai-launchd.err.log</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key>
    <string>${HOME}</string>
    <key>PATH</key>
    <string>${HERETIC}/.venv/bin:${HOME}/.local/bin:/opt/homebrew/bin:/usr/bin:/bin</string>
    <key>MLX_MODEL_PATH</key>
    <string>${MODEL_PATH}</string>
  </dict>
</dict>
</plist>
EOF

launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
launchctl bootstrap "gui/${UID_NUM}" "$PLIST"
launchctl enable "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
launchctl kickstart -k "gui/${UID_NUM}/${LABEL}"

echo "installed $LABEL"
echo "smoke: curl -sS -H \"Authorization: Bearer \$MLX_OPENAI_API_KEY\" http://127.0.0.1:8080/v1/models"
