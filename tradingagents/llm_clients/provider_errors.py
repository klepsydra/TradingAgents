"""Turn provider SDK / Rich traceback noise into actionable auth messages."""

from __future__ import annotations

import re
from typing import Any


_AUTH_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"Incorrect API key provided|invalid[_ ]api[_ ]key|"
            r"OpenAIAuthenticationError|authentication_error|"
            r"Error code:\s*401\b",
            re.I,
        ),
        (
            "OpenAI rejected the API key (HTTP 401 — key missing, revoked, or stale). "
            "Rotate OPENAI_API_KEY in TradingAgents/.env (platform.openai.com → API keys), "
            "or enable the Mac MLX fallback (TRADINGAGENTS_MLX_FALLBACK=1 + "
            "TRADINGAGENTS_MLX_BASE_URL / TRADINGAGENTS_MLX_API_KEY)."
        ),
    ),
    (
        re.compile(
            r"PermissionDeniedError|Error code:\s*403\b|"
            r"does not have access to model|model_not_found",
            re.I,
        ),
        (
            "OpenAI denied access (HTTP 403 — project/org permission or model not enabled "
            "for this key). Check the project’s model allowlist and billing, or switch "
            "TRADINGAGENTS_DEEP_THINK_LLM / QUICK_THINK_LLM to a model this key can use."
        ),
    ),
    (
        re.compile(
            r"insufficient_quota|exceeded your current quota|"
            r"billing|Error code:\s*402\b",
            re.I,
        ),
        (
            "OpenAI billing/quota exhausted (HTTP 402 / insufficient_quota). "
            "Add credits or raise the project limit at platform.openai.com, "
            "or fall back to Mac MLX (TRADINGAGENTS_MLX_*)."
        ),
    ),
    (
        re.compile(r"RateLimitError|Error code:\s*429\b|rate[_ ]limit", re.I),
        (
            "OpenAI rate-limited this key (HTTP 429). Wait and retry, raise the "
            "tier limit, or use Mac MLX fallback while the cloud key cools down."
        ),
    ),
    (
        re.compile(
            r"Anthropic|invalid x-api-key|authentication_error.*"
            r"anthropic|ANTHROPIC_API_KEY",
            re.I,
        ),
        (
            "Anthropic rejected ANTHROPIC_API_KEY (invalid or revoked). "
            "Rotate the key at console.anthropic.com, or disable Anthropic panelists."
        ),
    ),
]


def fingerprint_api_key(key: str | None) -> str:
    """Safe short fingerprint for logs (never the full secret)."""
    if not key:
        return "(unset)"
    key = key.strip()
    if len(key) < 12:
        return f"(len={len(key)})"
    return f"len={len(key)} …{key[-4:]}"


def humanize_provider_failure(
    text: str | None,
    *,
    provider: str | None = None,
    key_fingerprint: str | None = None,
) -> str | None:
    """Return a short operator message, or None if text is not a known provider fault."""
    if not text:
        return None
    blob = str(text)
    # Prefer the last matching pattern so nested Rich traces still hit auth.
    matched: str | None = None
    for pat, msg in _AUTH_PATTERNS:
        if pat.search(blob):
            matched = msg
    if not matched:
        return None
    bits = [matched]
    if provider:
        bits.append(f"Configured provider: {provider}.")
    if key_fingerprint:
        bits.append(f"Key fingerprint: {key_fingerprint}.")
    return " ".join(bits)


def summarize_run_failure(
    *,
    error: str | None,
    stderr: str | None = None,
    stdout: str | None = None,
    provider: str | None = None,
    api_key: str | None = None,
    fallback_note: str | None = None,
) -> str:
    """Best human summary for a failed Analyze run (stored on run['error'])."""
    chunks = [c for c in (error, stderr, stdout) if c]
    joined = "\n".join(chunks)
    human = humanize_provider_failure(
        joined,
        provider=provider,
        key_fingerprint=fingerprint_api_key(api_key) if api_key is not None else None,
    )
    if human:
        if fallback_note:
            return f"{human} Fallback note: {fallback_note}"
        return human
    # Strip Rich box art so Recent Runs is scannable.
    cleaned = _strip_rich_noise(joined).strip()
    if cleaned:
        return cleaned[-1500:]
    return "Analyze failed with no stderr (check site unit journal)."


def _strip_rich_noise(text: str) -> str:
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if set(s) <= set("─│╭╮╯╰━┃┏┓┗┛═║╔╗╚╝┌┐└┘├┤┬┴┼█▓▒░▶▷◆◇•· "):
            continue
        if s.startswith("│") or s.endswith("│"):
            s = s.strip("│").strip()
        if "━━" in s or s.startswith("╭") or s.startswith("╰"):
            continue
        lines.append(s)
    return "\n".join(lines)


def as_jsonable(note: str | None) -> dict[str, Any] | None:
    if not note:
        return None
    return {"message": note}
