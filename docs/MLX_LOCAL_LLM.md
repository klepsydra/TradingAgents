# Mac MLX local LLM (OpenAI-compatible fallback)

When cloud `OPENAI_API_KEY` returns **401/403** (or OpenAI is unreachable), the
TradingAgents site can switch Analyze to an OpenAI-compatible endpoint on
**macminim4pro** (Apple MLX / `mlx_lm.server`) instead of dumping a Rich
traceback.

Later the same Mac endpoint is intended for agentRobin / webbit /
[agents.quiltyapp.com](https://agents.quiltyapp.com/) registry tasks — same
bearer key and `/v1` base URL.

## Mac (macminim4pro)

Models live under `~/mlx-heretic` (Hugging Face / `mlx-lm`), e.g.
`huihui-ai/Huihui-gemma-4-12B-it-abliterated`.

```bash
cd ~/mlx-heretic   # or a TradingAgents checkout that has scripts/
export MLX_OPENAI_API_KEY='sk-mlx-…long-secret…'   # your own local key
export MLX_MODEL='huihui-ai/Huihui-gemma-4-12B-it-abliterated'
# From this repo:
./scripts/mlx_serve_tailscale.sh
```

That starts:

1. `mlx_lm.server` on **127.0.0.1:18080** (no public auth)
2. `scripts/mlx_openai_bearer_proxy.py` on **0.0.0.0:8080** requiring
   `Authorization: Bearer $MLX_OPENAI_API_KEY`

Tailscale name used by shimazu/yamato:

`http://macminim4pro.brill-bicolor.ts.net:8080/v1`

Smoke:

```bash
curl -sS -H "Authorization: Bearer $MLX_OPENAI_API_KEY" \
  http://127.0.0.1:8080/v1/models | head
```

## Shimazu TradingAgents `.env`

```bash
TRADINGAGENTS_MLX_FALLBACK=1
TRADINGAGENTS_MLX_BASE_URL=http://macminim4pro.brill-bicolor.ts.net:8080/v1
TRADINGAGENTS_MLX_API_KEY=<same as MLX_OPENAI_API_KEY on the Mac>
TRADINGAGENTS_MLX_MODEL=huihui-ai/Huihui-gemma-4-12B-it-abliterated
```

`load_site_env()` probes OpenAI before each Analyze. On 401/403 it rewrites the
child env to `openai_compatible` + the MLX URL/models. If MLX is also down, the
run **fail-fasts** with an explicit “cloud key rejected + MLX unreachable”
message (no long Rich box).

`/healthz` includes an `llm` object (fingerprints only — never full keys).

## AgentRobin / agents.quiltyapp.com (next)

Point any OpenAI-compatible client at the same Tailscale URL + bearer:

| Env | Value |
|-----|--------|
| Base URL | `http://macminim4pro.brill-bicolor.ts.net:8080/v1` |
| API key | same `MLX_OPENAI_API_KEY` |
| Model | HF id served by `mlx_lm.server` |

Wire that into agent-ops supervisor / Cursor cloud fallbacks when cloud
provider keys go stale — same pattern as TradingAgents `mlx_fallback.py`.

## Ops notes

- This host cannot SSH to the Mac (Tailscale ACL). Start/stop the serve script
  on the Mac itself (or open SSH from an allowed node).
- Port **5000** on the Mac is AirTunes, not MLX — use **8080** (proxy) /
  **18080** (upstream).
- Rotate the local bearer independently of OpenAI; treat it like a fleet secret.
