"""Token counting for each provider.

Design goals:
  * **Offline-first.** No network or API keys required. OpenAI counts are exact
    (via tiktoken); Anthropic and Google counts are well-calibrated estimates.
  * **Optional exact counts.** When ``exact=True`` and the relevant provider API
    key is set in the environment, we call the provider's official token-counting
    endpoint and fall back gracefully to the offline estimate on any error.
"""

from __future__ import annotations

import functools
import os
from dataclasses import dataclass

from . import _data
from .models import ModelInfo, get_model

# Bound opt-in provider API calls so a slow/hung endpoint can't block the CLI.
_API_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class TokenCount:
    """Result of counting tokens for a piece of text."""

    tokens: int
    is_estimate: bool
    method: str  # "tiktoken", "estimate", "anthropic-api", "gemini-api"


@functools.lru_cache(maxsize=8)
def _get_encoding(encoding_name: str):
    """Return a cached tiktoken encoding, importing lazily for fast startup."""
    try:
        import tiktoken
    except ImportError as exc:  # pragma: no cover - dependency is required
        raise RuntimeError(
            "tiktoken is required for token counting. Install with "
            "`pip install tokenmeter` (it is a declared dependency)."
        ) from exc
    return tiktoken.get_encoding(encoding_name)


def _tiktoken_count(text: str, encoding_name: str) -> int:
    enc = _get_encoding(encoding_name)
    # disallowed_special=() so special tokens in user text are counted as text,
    # never raising. This matches how raw user content gets tokenized.
    return len(enc.encode(text, disallowed_special=()))


def _estimate_count(text: str, model: ModelInfo) -> int:
    """Offline estimate for non-OpenAI providers.

    We start from an exact tiktoken o200k_base count (a strong baseline for modern
    BPE tokenizers) and apply a per-provider calibration factor measured against
    each provider's published tokenizer behavior.
    """
    base = _tiktoken_count(text, model.encoding)
    factor = _data.ESTIMATE_FACTOR.get(model.provider, 1.0)
    return max(0, round(base * factor))


# --- optional exact provider APIs ------------------------------------------


def _anthropic_api_count(text: str, model: ModelInfo) -> int | None:
    """Exact Anthropic count via the official API. Returns None on any failure."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return None
    try:  # pragma: no cover - network/optional dependency path
        import anthropic

        client = anthropic.Anthropic(api_key=api_key, timeout=_API_TIMEOUT_SECONDS)
        resp = client.messages.count_tokens(
            model=model.name,
            messages=[{"role": "user", "content": text}],
        )
        return int(resp.input_tokens)
    except Exception:
        return None


def _gemini_api_count(text: str, model: ModelInfo) -> int | None:
    """Exact Gemini count via the official API. Returns None on any failure."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return None
    try:  # pragma: no cover - network/optional dependency path
        from google import genai

        client = genai.Client(
            api_key=api_key,
            http_options={"timeout": int(_API_TIMEOUT_SECONDS * 1000)},  # milliseconds
        )
        resp = client.models.count_tokens(model=model.name, contents=text)
        return int(resp.total_tokens)
    except Exception:
        return None


# --- public counting entry point -------------------------------------------


def count_tokens(text: str, model: str | ModelInfo, exact: bool = False) -> TokenCount:
    """Count tokens in ``text`` for ``model``.

    Args:
        text: The text to tokenize.
        model: A model name/alias or a :class:`ModelInfo`.
        exact: If True, attempt the provider's official token-counting API
            (requires the relevant API key in the environment). Falls back to
            the offline estimate if unavailable.

    Returns:
        A :class:`TokenCount` with the count, whether it is an estimate, and the
        method used.
    """
    info = model if isinstance(model, ModelInfo) else get_model(model)

    if info.count_method == "tiktoken":
        return TokenCount(_tiktoken_count(text, info.encoding), False, "tiktoken")

    # estimate-based provider (anthropic / google)
    if exact:
        if info.provider == "anthropic":
            exact_n = _anthropic_api_count(text, info)
            if exact_n is not None:
                return TokenCount(exact_n, False, "anthropic-api")
        elif info.provider == "google":
            exact_n = _gemini_api_count(text, info)
            if exact_n is not None:
                return TokenCount(exact_n, False, "gemini-api")

    return TokenCount(_estimate_count(text, info), True, "estimate")
