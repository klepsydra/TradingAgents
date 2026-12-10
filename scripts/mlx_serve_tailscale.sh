#!/usr/bin/env bash
# Launch mlx_lm.server on loopback + bearer proxy on Tailscale (macminim4pro).
#
# Usage (on the Mac, from ~/mlx-heretic or this repo):
#   export MLX_OPENAI_API_KEY='sk-mlx-…long-secret…'
#   export MLX_MODEL='huihui-ai/Huihui-gemma-4-12B-it-abliterated'   # optional
#   ./scripts/mlx_serve_tailscale.sh
#
# Then on shimazu TradingAgents/.env:
#   TRADINGAGENTS_MLX_FALLBACK=1
#   TRADINGAGENTS_MLX_BASE_URL=http://macminim4pro.brill-bicolor.ts.net:8080/v1
#   TRADINGAGENTS_MLX_API_KEY=<same as MLX_OPENAI_API_KEY>
#   TRADINGAGENTS_MLX_MODEL=<same model id>
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODEL="${MLX_MODEL:-huihui-ai/Huihui-gemma-4-12B-it-abliterated}"
UP_HOST="${MLX_UPSTREAM_HOST:-127.0.0.1}"
UP_PORT="${MLX_UPSTREAM_PORT:-18080}"
LISTEN="${MLX_PROXY_LISTEN:-0.0.0.0:8080}"
KEY="${MLX_OPENAI_API_KEY:-${TRADINGAGENTS_MLX_API_KEY:-}}"

if [[ -z "$KEY" ]]; then
  echo "Set MLX_OPENAI_API_KEY (bearer clients will present as OPENAI_COMPATIBLE_API_KEY)." >&2
  exit 2
fi

if ! command -v mlx_lm.server >/dev/null 2>&1 && ! python3 -c 'import mlx_lm' >/dev/null 2>&1; then
  echo "mlx_lm not found. pip install mlx mlx-lm  (Apple Silicon)." >&2
  exit 2
fi

cleanup() {
  [[ -n "${MLX_PID:-}" ]] && kill "$MLX_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting mlx_lm.server model=$MODEL on ${UP_HOST}:${UP_PORT}"
if command -v mlx_lm.server >/dev/null 2>&1; then
  mlx_lm.server --model "$MODEL" --host "$UP_HOST" --port "$UP_PORT" &
else
  python3 -m mlx_lm.server --model "$MODEL" --host "$UP_HOST" --port "$UP_PORT" &
fi
MLX_PID=$!

# Wait until upstream answers
for i in $(seq 1 60); do
  if curl -fsS "http://${UP_HOST}:${UP_PORT}/v1/models" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

export MLX_OPENAI_API_KEY="$KEY"
export MLX_UPSTREAM="http://${UP_HOST}:${UP_PORT}"
export MLX_PROXY_LISTEN="$LISTEN"
echo "Starting bearer proxy on $LISTEN → $MLX_UPSTREAM"
exec python3 "$ROOT/scripts/mlx_openai_bearer_proxy.py"
