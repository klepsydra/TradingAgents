# Mac MLX local LLM (OpenAI-compatible fallback)

When cloud `OPENAI_API_KEY` returns **401/403** (or OpenAI is unreachable), the
TradingAgents site can switch Analyze to an OpenAI-compatible endpoint on
**macminim4pro** (Apple MLX / `mlx_lm.server`) instead of dumping a Rich
traceback.

Later the same Mac endpoint is intended for agentRobin / webbit /
[agents.quiltyapp.com](https://agents.quiltyapp.com/) registry tasks — same
bearer key and `/v1` base URL.

## Peer clones (kept current like other `~/dev` repos)

Canonical code + secrets live on **shimazu** at `/home/marckoby/dev/TradingAgents`.

| Host | Checkout | Routine git update | Secrets |
|------|----------|--------------------|---------|
| macminim4pro (`master`) | `~/dev/TradingAgents` | `~/.local/bin/update-dev-repos.sh` LaunchAgent (`com.quilty.update-dev-repos`) — includes `TradingAgents` | `scripts/sync_ta_peer_secrets.sh` from shimazu |
| yamato (`marckoby`) | `~/dev/TradingAgents` | hourly `~/.local/bin/dev-sync` over `~/dev/*` | same sync script |

After rotating keys or editing `.env` / `state/mlx_mac_serve.env` on shimazu:

```bash
# on shimazu
cd ~/dev/TradingAgents
./scripts/sync_ta_peer_secrets.sh
# dry-run first if preferred:
./scripts/sync_ta_peer_secrets.sh --dry-run
```

That rsyncs **only** gitignored necessities:

- `.env` (0600)
- `state/mlx_mac_serve.env` (0600) — `MLX_OPENAI_API_KEY`, `MLX_MODEL`, optional `MLX_MODEL_PATH`
- `state/site_install.json` when present

It does **not** push `reports/`, `data/`, `logs/`, or `.venv/`.

## Mac (macminim4pro) — LaunchAgent (preferred)

Weights live under `~/mlx-heretic` (e.g. `gemma-4-12b-abliterated-4bit`). The
OpenAI-compatible **model id** returned by `/v1/models` is the **local path**:

`/Users/master/mlx-heretic/gemma-4-12b-abliterated-4bit`

Install / refresh the keep-alive LaunchAgent (once per Mac, re-run after script
changes land via `update-dev-repos`):

```bash
# on macminim4pro as master — after sync_ta_peer_secrets.sh
~/dev/TradingAgents/scripts/install_mlx_mac_launchd.sh
```

That writes `~/.local/bin/mlx-openai-serve.sh` +
`~/Library/LaunchAgents/com.klepsydra.mlx-openai-serve.plist` (`RunAtLoad` +
`KeepAlive`), sourcing `~/dev/TradingAgents/state/mlx_mac_serve.env`.

Manual foreground alternative:

```bash
cd ~/dev/TradingAgents
set -a; source state/mlx_mac_serve.env; set +a
./scripts/mlx_serve_tailscale.sh
```

Either path starts:

1. `mlx_lm.server` on **127.0.0.1:18080** (no public auth)
2. `scripts/mlx_openai_bearer_proxy.py` on **0.0.0.0:8080** requiring
   `Authorization: Bearer $MLX_OPENAI_API_KEY`

Tailscale URL used by shimazu/yamato:

`http://macminim4pro.brill-bicolor.ts.net:8080/v1`

Smoke (local on Mac, then from Tailscale peers):

```bash
# local
curl -sS -H "Authorization: Bearer $MLX_OPENAI_API_KEY" \
  http://127.0.0.1:8080/v1/models | head
# unauth must be 401
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/v1/models

# from shimazu / yamato over Tailscale
curl -sS -H "Authorization: Bearer $MLX_OPENAI_API_KEY" \
  http://macminim4pro.brill-bicolor.ts.net:8080/v1/models | head
curl -sS -H "Authorization: Bearer $MLX_OPENAI_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"model":"/Users/master/mlx-heretic/gemma-4-12b-abliterated-4bit","messages":[{"role":"user","content":"Hi"}],"max_tokens":256}' \
  http://macminim4pro.brill-bicolor.ts.net:8080/v1/chat/completions
```

## Shimazu TradingAgents `.env`

```bash
TRADINGAGENTS_MLX_FALLBACK=1
TRADINGAGENTS_MLX_BASE_URL=http://macminim4pro.brill-bicolor.ts.net:8080/v1
TRADINGAGENTS_MLX_API_KEY=<same as MLX_OPENAI_API_KEY on the Mac>
TRADINGAGENTS_MLX_MODEL=/Users/master/mlx-heretic/gemma-4-12b-abliterated-4bit
```

`load_site_env()` probes OpenAI before each Analyze. On 401/403 it rewrites the
child env to `openai_compatible` + the MLX URL/models. If MLX is also down, the
run **fail-fasts** with an explicit “cloud key rejected + MLX unreachable”
message (no long Rich box).

`/healthz` includes an `llm` object (fingerprints only — never full keys).
Expect `llm.mlx.ok: true` when the LaunchAgent is up.

## AgentRobin / agents.quiltyapp.com (next)

Point any OpenAI-compatible client at the same Tailscale URL + bearer:

| Env | Value |
|-----|--------|
| Base URL | `http://macminim4pro.brill-bicolor.ts.net:8080/v1` |
| API key | same `MLX_OPENAI_API_KEY` |
| Model | `/Users/master/mlx-heretic/gemma-4-12b-abliterated-4bit` (id from `/v1/models`) |

Wire that into agent-ops supervisor / Cursor cloud fallbacks when cloud
provider keys go stale — same pattern as TradingAgents `mlx_fallback.py`.

## Ops notes

- Start/stop via LaunchAgent on the Mac (`launchctl kickstart -k gui/$(id -u)/com.klepsydra.mlx-openai-serve`).
- Port **5000** on the Mac is AirTunes, not MLX — use **8080** (proxy) /
  **18080** (upstream).
- Rotate the local bearer independently of OpenAI; treat it like a fleet secret,
  then re-run `sync_ta_peer_secrets.sh` and restart the LaunchAgent.
- Gemma reasoning models may burn many tokens on `reasoning` before `content`;
  use `max_tokens` ≥ ~128 for chat smokes.
