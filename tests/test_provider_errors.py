"""Actionable provider-auth messages for Analyze failures."""

import pytest

from tradingagents.llm_clients.provider_errors import (
    fingerprint_api_key,
    humanize_provider_failure,
    summarize_run_failure,
)


@pytest.mark.unit
def test_fingerprint_hides_secret():
    assert fingerprint_api_key(None) == "(unset)"
    assert fingerprint_api_key("sk-abc") == "(len=6)"
    fp = fingerprint_api_key("sk-proj-" + ("x" * 40) + "Z9ab")
    assert "Z9ab" in fp
    assert "sk-proj" not in fp


@pytest.mark.unit
def test_openai_401_is_specific():
    msg = humanize_provider_failure(
        "openai.AuthenticationError: Error code: 401 - Incorrect API key provided",
        provider="openai",
        key_fingerprint="len=51 …abcd",
    )
    assert msg is not None
    assert "401" in msg
    assert "OPENAI_API_KEY" in msg
    assert "MLX" in msg
    assert "abcd" in msg


@pytest.mark.unit
def test_quota_and_rate_limit():
    assert "quota" in (humanize_provider_failure("insufficient_quota") or "").lower()
    assert "429" in (humanize_provider_failure("RateLimitError Error code: 429") or "")


@pytest.mark.unit
def test_summarize_prefers_human_over_rich_trace():
    stderr = (
        "╭───────────────────────────────╮\n"
        "│ OpenAIAuthenticationError     │\n"
        "╰───────────────────────────────╯\n"
        "Error code: 401 - Incorrect API key provided: sk-***\n"
    )
    out = summarize_run_failure(
        error="failed",
        stderr=stderr,
        provider="openai",
        api_key="sk-" + ("y" * 48),
        fallback_note="MLX unreachable",
    )
    assert "401" in out
    assert "Fallback note" in out
    assert "╭" not in out
