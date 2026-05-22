"""Tests for the model registry, aliases, and pricing lookups."""

import pytest

from tokenmeter import get_model, is_known, list_models, list_providers
from tokenmeter.models import ModelInfo, UnknownModelError, resolve_alias


def test_known_models_have_sane_pricing():
    for m in list_models():
        assert isinstance(m, ModelInfo)
        assert m.input_per_1m >= 0
        assert m.output_per_1m >= 0
        # output is generally >= input for these providers; allow equality
        assert m.output_per_1m >= m.input_per_1m or m.input_per_1m == 0
        assert m.context_window > 0
        assert m.encoding in ("o200k_base", "cl100k_base")
        assert m.count_method in ("tiktoken", "estimate")


def test_providers_present():
    provs = set(list_providers())
    assert {"openai", "anthropic", "google"} <= provs


def test_filter_by_provider():
    openai_models = list_models(provider="openai")
    assert openai_models
    assert all(m.provider == "openai" for m in openai_models)
    assert all(m.count_method == "tiktoken" for m in openai_models)


def test_filter_unknown_provider_raises():
    with pytest.raises(ValueError):
        list_models(provider="acme")


def test_get_model_canonical():
    m = get_model("gpt-4o")
    assert m.name == "gpt-4o"
    assert m.provider == "openai"
    assert m.input_per_1m == 2.5


@pytest.mark.parametrize(
    "alias,expected",
    [
        ("opus", "claude-opus-4-7"),
        ("sonnet", "claude-sonnet-4-6"),
        ("haiku", "claude-haiku-4-5"),
        ("gpt4o", "gpt-4o"),
        ("gemini", "gemini-3-pro"),
        ("GPT-4O", "gpt-4o"),  # case-insensitive
        ("  gpt-4o  ", "gpt-4o"),  # whitespace tolerant
    ],
)
def test_aliases_resolve(alias, expected):
    assert resolve_alias(alias) == expected
    assert get_model(alias).name == expected


def test_unknown_model_raises_with_suggestions():
    with pytest.raises(UnknownModelError) as exc:
        get_model("gpt-9000")
    assert "Unknown model" in str(exc.value)


def test_is_known():
    assert is_known("gpt-4o")
    assert is_known("opus")
    assert not is_known("totally-not-a-model")


def test_cost_helpers_on_modelinfo():
    m = get_model("gpt-4o")  # $2.50 in / $10 out per 1M
    assert m.input_cost(1_000_000) == pytest.approx(2.5)
    assert m.output_cost(1_000_000) == pytest.approx(10.0)
    assert m.input_cost(0) == 0
    assert m.is_exact_offline is True

    claude = get_model("claude-opus-4-7")
    assert claude.is_exact_offline is False


def test_cost_helpers_clamp_negative_tokens():
    # M3: negative token counts must never yield a negative cost.
    m = get_model("gpt-4o")
    assert m.input_cost(-1000) == 0.0
    assert m.output_cost(-1000) == 0.0
