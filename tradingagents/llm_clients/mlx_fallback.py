"""OpenAI cloud → Mac MLX (openai-compatible) fallback for Analyze.

When ``OPENAI_API_KEY`` is rejected (401/403), switch the unattended site env
to ``openai_compatible`` pointed at the Tailscale MLX server on macminim4pro
(or whatever ``TRADINGAGENTS_MLX_BASE_URL`` says).

The Mac side should run ``mlx_lm.server`` (bound on Tailscale) behind
``scripts/mlx_openai_bearer_proxy.py`` so a dedicated bearer key is required.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urljoin

from .provider_errors import fingerprint_api_key

DEFAULT_MLX_BASE_URL = "http://macminim4pro.brill-bicolor.ts.net:8080/v1"
DEFAULT_MLX_MODEL = "/Users/master/mlx-heretic/gemma-4-12b-abliterated-4bit"

# Env keys written when fallback engages (also readable by site_server).
FALLBACK_ACTIVE = "TRADINGAGENTS_MLX_FALLBACK_ACTIVE"
FALLBACK_NOTE = "TRADINGAGENTS_MLX_FALLBACK_NOTE"
AUTH_BLOCKER = "TRADINGAGENTS_LLM_AUTH_BLOCKER"


def _truthy(raw: str | None, default: bool = True) -> bool:
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _http_json(
    url: str,
    *,
    api_key: str | None,
    timeout: float = 8.0,
    method: str = "GET",
    body: dict[str, Any] | None = None,
) -> tuple[int, str]:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        try:
            payload = exc.read().decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            payload = str(exc)
        return int(exc.code), payload
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc)


def probe_openai_key(api_key: str | None, *, timeout: float = 8.0) -> tuple[int, str]:
    """Return (http_status, body). status 0 = network/DNS failure."""
    if not api_key or not api_key.strip():
        return 401, "OPENAI_API_KEY unset"
    return _http_json(
        "https://api.openai.com/v1/models",
        api_key=api_key.strip(),
        timeout=timeout,
    )


def probe_mlx_endpoint(
    base_url: str,
    api_key: str | None,
    *,
    timeout: float = 5.0,
) -> tuple[int, str]:
    """Hit ``{base}/models`` (OpenAI-compatible)."""
    root = base_url.rstrip("/") + "/"
    url = urljoin(root, "models")
    return _http_json(url, api_key=api_key, timeout=timeout)


def maybe_apply_mlx_fallback(env: dict[str, str]) -> dict[str, str]:
    """Mutate a copy of *env* when OpenAI auth is dead and MLX is reachable.

    Always clears previous fallback markers first. Sets ``AUTH_BLOCKER`` when
    OpenAI is rejected **and** MLX cannot be used, so the site can fail fast
    with a specific message instead of a Rich traceback.
    """
    out = dict(env)
    for k in (FALLBACK_ACTIVE, FALLBACK_NOTE, AUTH_BLOCKER):
        out.pop(k, None)

    if not _truthy(out.get("TRADINGAGENTS_MLX_FALLBACK"), default=True):
        return out

    provider = (out.get("TRADINGAGENTS_LLM_PROVIDER") or "openai").strip().lower()
    if provider not in ("openai", "chatgpt"):
        return out

    openai_key = (out.get("OPENAI_API_KEY") or "").strip() or None
    status, body = probe_openai_key(openai_key)
    if status == 200:
        return out
    if status not in (401, 403) and status != 0:
        # 429 / 5xx: leave cloud path; Analyze may still succeed after retries.
        return out
    # status 0 (unreachable) or 401/403 → try MLX
    fp = fingerprint_api_key(openai_key)
    cloud_reason = (
        f"OpenAI API key rejected (HTTP {status}, fingerprint {fp})."
        if status
        else f"OpenAI API unreachable ({body[:160]}); fingerprint {fp}."
    )

    base = (
        out.get("TRADINGAGENTS_MLX_BASE_URL")
        or out.get("MLX_OPENAI_BASE_URL")
        or DEFAULT_MLX_BASE_URL
    ).strip()
    mlx_key = (
        out.get("TRADINGAGENTS_MLX_API_KEY")
        or out.get("OPENAI_COMPATIBLE_API_KEY")
        or out.get("MLX_OPENAI_API_KEY")
        or "mlx-local"
    ).strip()
    model = (
        out.get("TRADINGAGENTS_MLX_MODEL")
        or out.get("MLX_OPENAI_MODEL")
        or DEFAULT_MLX_MODEL
    ).strip()

    mlx_status, mlx_body = probe_mlx_endpoint(base, mlx_key)
    if mlx_status not in (200, 401):
        # 401 from MLX means the server is up but our bearer is wrong — still
        # actionable. 0 / connection refused → blocker.
        out[AUTH_BLOCKER] = (
            f"{cloud_reason} MLX fallback at {base} is unreachable "
            f"(HTTP {mlx_status}: {mlx_body[:200]}). On macminim4pro run "
            f"`scripts/mlx_serve_tailscale.sh` (mlx_lm.server + bearer proxy) "
            f"and set TRADINGAGENTS_MLX_API_KEY to match."
        )
        return out

    if mlx_status == 401:
        out[AUTH_BLOCKER] = (
            f"{cloud_reason} MLX server at {base} rejected TRADINGAGENTS_MLX_API_KEY "
            f"(HTTP 401, fingerprint {fingerprint_api_key(mlx_key)}). "
            f"Align the bearer with the Mac proxy’s MLX_OPENAI_API_KEY."
        )
        return out

    out["TRADINGAGENTS_LLM_PROVIDER"] = "openai_compatible"
    out["TRADINGAGENTS_LLM_BACKEND_URL"] = base
    out["OPENAI_COMPATIBLE_API_KEY"] = mlx_key
    # Keep gpt-* names from cloud defaults from leaking into a local model id.
    out["TRADINGAGENTS_DEEP_THINK_LLM"] = model
    out["TRADINGAGENTS_QUICK_THINK_LLM"] = model
    out[FALLBACK_ACTIVE] = "1"
    out[FALLBACK_NOTE] = (
        f"{cloud_reason} Using Mac MLX openai-compatible endpoint {base} "
        f"model={model}."
    )
    return out


def llm_endpoint_health(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Compact /healthz payload: cloud OpenAI + MLX reachability (no secrets)."""
    src = dict(env) if env is not None else dict(os.environ)
    openai_key = (src.get("OPENAI_API_KEY") or "").strip() or None
    o_status, o_body = probe_openai_key(openai_key, timeout=4.0)
    base = (
        src.get("TRADINGAGENTS_MLX_BASE_URL")
        or src.get("MLX_OPENAI_BASE_URL")
        or DEFAULT_MLX_BASE_URL
    ).strip()
    mlx_key = (
        src.get("TRADINGAGENTS_MLX_API_KEY")
        or src.get("OPENAI_COMPATIBLE_API_KEY")
        or src.get("MLX_OPENAI_API_KEY")
        or ""
    ).strip() or None
    m_status, m_body = probe_mlx_endpoint(base, mlx_key, timeout=3.0)
    fallback_on = _truthy(src.get("TRADINGAGENTS_MLX_FALLBACK"), default=True)
    return {
        "openai": {
            "ok": o_status == 200,
            "http_status": o_status,
            "key_fingerprint": fingerprint_api_key(openai_key),
            "detail": (o_body or "")[:240],
        },
        "mlx": {
            "ok": m_status == 200,
            "http_status": m_status,
            "base_url": base,
            "fallback_enabled": fallback_on,
            "key_fingerprint": fingerprint_api_key(mlx_key),
            "detail": (m_body or "")[:240],
        },
        "provider": (src.get("TRADINGAGENTS_LLM_PROVIDER") or "openai").strip(),
    }
