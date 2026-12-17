"""Mac MLX openai-compatible fallback when cloud OpenAI auth dies."""

from unittest.mock import patch

import pytest

from tradingagents.llm_clients import mlx_fallback as mf


@pytest.mark.unit
def test_skips_when_openai_ok():
    env = {
        "TRADINGAGENTS_LLM_PROVIDER": "openai",
        "OPENAI_API_KEY": "sk-live",
        "TRADINGAGENTS_MLX_FALLBACK": "1",
    }
    with patch.object(mf, "probe_openai_key", return_value=(200, '{"data":[]}')):
        out = mf.maybe_apply_mlx_fallback(env)
    assert mf.FALLBACK_ACTIVE not in out
    assert out["TRADINGAGENTS_LLM_PROVIDER"] == "openai"


@pytest.mark.unit
def test_switches_to_mlx_on_401():
    env = {
        "TRADINGAGENTS_LLM_PROVIDER": "openai",
        "OPENAI_API_KEY": "sk-dead",
        "TRADINGAGENTS_MLX_FALLBACK": "1",
        "TRADINGAGENTS_MLX_BASE_URL": "http://mac.example:8080/v1",
        "TRADINGAGENTS_MLX_API_KEY": "sk-mlx-secret",
        "TRADINGAGENTS_MLX_MODEL": "/Users/master/mlx-heretic/gemma-4-12b-abliterated-4bit",
        "TRADINGAGENTS_DEEP_THINK_LLM": "gpt-6-sol",
    }
    with (
        patch.object(mf, "probe_openai_key", return_value=(401, "Incorrect API key")),
        patch.object(mf, "probe_mlx_endpoint", return_value=(200, '{"data":[{"id":"m"}]}')),
    ):
        out = mf.maybe_apply_mlx_fallback(env)
    assert out[mf.FALLBACK_ACTIVE] == "1"
    assert out["TRADINGAGENTS_LLM_PROVIDER"] == "openai_compatible"
    assert out["TRADINGAGENTS_LLM_BACKEND_URL"] == "http://mac.example:8080/v1"
    assert out["OPENAI_COMPATIBLE_API_KEY"] == "sk-mlx-secret"
    assert "gemma-4-12b-abliterated-4bit" in out["TRADINGAGENTS_DEEP_THINK_LLM"]
    assert mf.AUTH_BLOCKER not in out


@pytest.mark.unit
def test_auth_blocker_when_mlx_down():
    env = {
        "TRADINGAGENTS_LLM_PROVIDER": "openai",
        "OPENAI_API_KEY": "sk-dead",
        "TRADINGAGENTS_MLX_BASE_URL": "http://mac.example:8080/v1",
    }
    with (
        patch.object(mf, "probe_openai_key", return_value=(401, "nope")),
        patch.object(mf, "probe_mlx_endpoint", return_value=(0, "Connection refused")),
    ):
        out = mf.maybe_apply_mlx_fallback(env)
    assert mf.AUTH_BLOCKER in out
    assert "401" in out[mf.AUTH_BLOCKER]
    assert "unreachable" in out[mf.AUTH_BLOCKER].lower()
    assert out["TRADINGAGENTS_LLM_PROVIDER"] == "openai"


@pytest.mark.unit
def test_disabled_flag_leaves_cloud():
    env = {
        "TRADINGAGENTS_LLM_PROVIDER": "openai",
        "OPENAI_API_KEY": "sk-dead",
        "TRADINGAGENTS_MLX_FALLBACK": "0",
    }
    with patch.object(mf, "probe_openai_key", return_value=(401, "nope")) as probe:
        out = mf.maybe_apply_mlx_fallback(env)
    probe.assert_not_called()
    assert mf.FALLBACK_ACTIVE not in out


@pytest.mark.unit
def test_llm_endpoint_health_shape():
    with (
        patch.object(mf, "probe_openai_key", return_value=(401, "bad")),
        patch.object(mf, "probe_mlx_endpoint", return_value=(200, "{}")),
    ):
        h = mf.llm_endpoint_health(
            {
                "OPENAI_API_KEY": "sk-xxxxYYYY",
                "TRADINGAGENTS_MLX_BASE_URL": "http://mac:8080/v1",
                "TRADINGAGENTS_MLX_API_KEY": "sk-mlx",
            }
        )
    assert h["openai"]["ok"] is False
    assert h["openai"]["http_status"] == 401
    assert h["mlx"]["ok"] is True
    assert "sk-xxxx" not in str(h)
