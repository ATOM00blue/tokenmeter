"""Single source of truth for tokenmeter's pricing and model metadata.

Prices are USD **per 1,000,000 tokens**, split into input (prompt) and output
(completion). Figures are compiled from official provider pricing pages and
reputable 2026 pricing aggregators. Because providers update prices frequently,
treat these as estimates and verify against the provider for billing-critical use.

Sources (last reviewed 2026-05):
  - OpenAI API pricing: https://openai.com/api/pricing/
  - Anthropic pricing:  https://www.anthropic.com/pricing
  - Google Gemini API:  https://ai.google.dev/gemini-api/docs/pricing
  - Aggregators: pricepertoken.com, gptforwork.com, intuitionlabs.ai

Each entry: (input_per_1m, output_per_1m, encoding, context_window)
  * encoding is the tiktoken encoding used for counting/estimation.
  * context_window is the model's max context in tokens (informational).
"""

from __future__ import annotations

# Date this pricing table was last reviewed/updated.
PRICING_LAST_UPDATED = "2026-05-22"

# tiktoken encodings
O200K = "o200k_base"
CL100K = "cl100k_base"

# ---------------------------------------------------------------------------
# Raw pricing data, grouped by provider.
# input $/1M, output $/1M, tiktoken encoding (for counting/estimating), context.
# ---------------------------------------------------------------------------

_OPENAI = {
    # GPT-5 family
    "gpt-5.5": (5.00, 30.00, O200K, 400_000),
    "gpt-5.5-pro": (30.00, 180.00, O200K, 400_000),
    "gpt-5.4": (2.50, 15.00, O200K, 400_000),
    "gpt-5.4-mini": (0.75, 4.50, O200K, 400_000),
    "gpt-5.4-nano": (0.20, 1.25, O200K, 400_000),
    "gpt-5": (1.25, 10.00, O200K, 400_000),
    "gpt-5-mini": (0.25, 2.00, O200K, 400_000),
    "gpt-5-nano": (0.05, 0.40, O200K, 400_000),
    # GPT-4.1 family
    "gpt-4.1": (2.00, 8.00, O200K, 1_047_576),
    "gpt-4.1-mini": (0.40, 1.60, O200K, 1_047_576),
    "gpt-4.1-nano": (0.10, 0.40, O200K, 1_047_576),
    # GPT-4o family
    "gpt-4o": (2.50, 10.00, O200K, 128_000),
    "gpt-4o-mini": (0.15, 0.60, O200K, 128_000),
    # o-series reasoning
    "o1": (15.00, 60.00, O200K, 200_000),
    "o1-mini": (1.10, 4.40, O200K, 128_000),
    "o3": (2.00, 8.00, O200K, 200_000),
    "o3-mini": (1.10, 4.40, O200K, 200_000),
    "o4-mini": (1.10, 4.40, O200K, 200_000),
    # legacy
    "gpt-4-turbo": (10.00, 30.00, CL100K, 128_000),
    "gpt-4": (30.00, 60.00, CL100K, 8_192),
    "gpt-3.5-turbo": (0.50, 1.50, CL100K, 16_385),
}

_ANTHROPIC = {
    "claude-opus-4-7": (5.00, 25.00, O200K, 200_000),
    "claude-opus-4-6": (5.00, 25.00, O200K, 200_000),
    "claude-opus-4-5": (5.00, 25.00, O200K, 200_000),
    "claude-opus-4-1": (15.00, 75.00, O200K, 200_000),
    "claude-opus-4": (15.00, 75.00, O200K, 200_000),
    "claude-sonnet-4-6": (3.00, 15.00, O200K, 1_000_000),
    "claude-sonnet-4-5": (3.00, 15.00, O200K, 1_000_000),
    "claude-sonnet-4": (3.00, 15.00, O200K, 1_000_000),
    "claude-haiku-4-5": (1.00, 5.00, O200K, 200_000),
    "claude-3-7-sonnet": (3.00, 15.00, O200K, 200_000),
    "claude-3-5-sonnet": (3.00, 15.00, O200K, 200_000),
    "claude-3-5-haiku": (0.80, 4.00, O200K, 200_000),
    "claude-3-opus": (15.00, 75.00, O200K, 200_000),
    "claude-3-sonnet": (3.00, 15.00, O200K, 200_000),
    "claude-3-haiku": (0.25, 1.25, O200K, 200_000),
}

_GOOGLE = {
    "gemini-3-pro": (2.00, 12.00, O200K, 1_000_000),
    "gemini-3-flash": (0.50, 3.00, O200K, 1_000_000),
    "gemini-2.5-pro": (1.25, 10.00, O200K, 1_000_000),
    "gemini-2.5-flash": (0.30, 2.50, O200K, 1_000_000),
    "gemini-2.5-flash-lite": (0.10, 0.40, O200K, 1_000_000),
    "gemini-2.0-flash": (0.10, 0.40, O200K, 1_000_000),
    "gemini-2.0-flash-lite": (0.075, 0.30, O200K, 1_000_000),
    "gemini-1.5-pro": (1.25, 5.00, O200K, 2_000_000),
    "gemini-1.5-flash": (0.075, 0.30, O200K, 1_000_000),
    "gemini-1.5-flash-8b": (0.0375, 0.15, O200K, 1_000_000),
}

# provider -> {model_id: (in, out, encoding, ctx)}
PROVIDERS = {
    "openai": _OPENAI,
    "anthropic": _ANTHROPIC,
    "google": _GOOGLE,
}

# How each provider's tokens are counted.
#   "tiktoken"  -> exact, offline (OpenAI)
#   "estimate"  -> offline approximation (Anthropic, Google), optional exact via API
COUNT_METHOD = {
    "openai": "tiktoken",
    "anthropic": "estimate",
    "google": "estimate",
}

# Calibration multipliers applied to a baseline tiktoken o200k_base count to
# approximate each provider's tokenizer when counting offline. 1.0 == identical.
# Anthropic's tokenizer runs a bit denser than OpenAI's; Gemini a bit lighter.
ESTIMATE_FACTOR = {
    "anthropic": 1.18,
    "google": 0.95,
}

# Convenient aliases -> canonical model id. Users often pass short/dated names.
ALIASES = {
    # openai
    "gpt4o": "gpt-4o",
    "gpt-4o-2024-08-06": "gpt-4o",
    "gpt-4o-2024-11-20": "gpt-4o",
    "gpt4o-mini": "gpt-4o-mini",
    "gpt-4o-mini-2024-07-18": "gpt-4o-mini",
    "gpt4": "gpt-4",
    "gpt-3.5": "gpt-3.5-turbo",
    "gpt35": "gpt-3.5-turbo",
    "chatgpt": "gpt-4o",
    "gpt-5-chat": "gpt-5",
    "gpt5": "gpt-5",
    # anthropic
    "claude": "claude-opus-4-7",
    "opus": "claude-opus-4-7",
    "sonnet": "claude-sonnet-4-6",
    "haiku": "claude-haiku-4-5",
    "claude-3-5-sonnet-latest": "claude-3-5-sonnet",
    "claude-3-5-sonnet-20241022": "claude-3-5-sonnet",
    "claude-3-5-haiku-latest": "claude-3-5-haiku",
    "claude-3-opus-latest": "claude-3-opus",
    "claude-opus-4-7-20260101": "claude-opus-4-7",
    # google
    "gemini": "gemini-3-pro",
    "gemini-pro": "gemini-2.5-pro",
    "gemini-flash": "gemini-2.5-flash",
    "gemini-2.5-pro-latest": "gemini-2.5-pro",
    "gemini-1.5-pro-latest": "gemini-1.5-pro",
    "gemini-1.5-flash-latest": "gemini-1.5-flash",
}

# Curated set used by `--compare` (a representative spread across providers/tiers).
COMPARE_DEFAULTS = [
    "gpt-5.4",
    "gpt-4o",
    "gpt-4o-mini",
    "o3",
    "claude-opus-4-7",
    "claude-sonnet-4-6",
    "claude-haiku-4-5",
    "gemini-3-pro",
    "gemini-2.5-flash",
]
