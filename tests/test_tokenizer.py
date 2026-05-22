"""Tests for token counting across providers."""

import tiktoken

from tokenmeter import count_tokens
from tokenmeter.models import get_model
from tokenmeter.tokenizer import TokenCount, _estimate_count


def test_openai_count_is_exact_and_matches_tiktoken():
    text = "The quick brown fox jumps over the lazy dog."
    enc = tiktoken.get_encoding("o200k_base")
    expected = len(enc.encode(text))
    tc = count_tokens(text, "gpt-4o")
    assert isinstance(tc, TokenCount)
    assert tc.tokens == expected
    assert tc.is_estimate is False
    assert tc.method == "tiktoken"


def test_legacy_model_uses_cl100k():
    text = "Hello, world! This is a tokenization test."
    enc = tiktoken.get_encoding("cl100k_base")
    expected = len(enc.encode(text))
    tc = count_tokens(text, "gpt-3.5-turbo")
    assert tc.tokens == expected
    assert tc.is_estimate is False


def test_empty_string_is_zero_tokens():
    assert count_tokens("", "gpt-4o").tokens == 0
    assert count_tokens("", "claude-opus-4-7").tokens == 0


def test_anthropic_is_estimate_and_denser_than_openai():
    text = "Anthropic uses a slightly different tokenizer than OpenAI does."
    base = count_tokens(text, "gpt-4o").tokens
    tc = count_tokens(text, "claude-opus-4-7")
    assert tc.is_estimate is True
    assert tc.method == "estimate"
    # calibration factor for anthropic is > 1, so estimate >= base
    assert tc.tokens >= base


def test_google_is_estimate():
    text = "Gemini estimation path should be flagged as an estimate."
    tc = count_tokens(text, "gemini-3-pro")
    assert tc.is_estimate is True
    assert tc.method == "estimate"
    assert tc.tokens > 0


def test_estimate_count_scales_with_factor():
    info = get_model("claude-opus-4-7")
    text = "a" * 200
    base = count_tokens(text, "gpt-4o").tokens
    est = _estimate_count(text, info)
    # estimate should be base * ~1.18 (rounded), never negative
    assert est >= base
    assert est >= 0


def test_count_tokens_accepts_modelinfo():
    info = get_model("gpt-4o")
    tc = count_tokens("hello world", info)
    assert tc.tokens == 2


def test_unicode_and_emoji_count():
    # Should not raise and should produce a positive count.
    tc = count_tokens("héllo wörld 🌍 日本語", "gpt-4o")
    assert tc.tokens > 0


def test_special_tokens_in_text_do_not_raise():
    # The literal text "<|endoftext|>" must be counted as text, not error.
    tc = count_tokens("here is <|endoftext|> in the middle", "gpt-4o")
    assert tc.tokens > 0
