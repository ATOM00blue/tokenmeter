"""Model registry: lookups, aliases, and pricing metadata.

This module turns the raw constants in :mod:`tokenmeter._data` into a clean,
typed registry with friendly lookup and helpful errors.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass

from . import _data


class UnknownModelError(KeyError):
    """Raised when a model name cannot be resolved to a known model."""


@dataclass(frozen=True)
class ModelInfo:
    """Pricing and tokenizer metadata for a single model."""

    name: str
    provider: str
    input_per_1m: float
    output_per_1m: float
    encoding: str
    context_window: int
    count_method: str  # "tiktoken" | "estimate"

    @property
    def is_exact_offline(self) -> bool:
        """True if offline counts are exact (OpenAI/tiktoken)."""
        return self.count_method == "tiktoken"

    def input_cost(self, tokens: int) -> float:
        """USD cost for ``tokens`` input tokens (negatives clamped to 0)."""
        return max(0, tokens) / 1_000_000 * self.input_per_1m

    def output_cost(self, tokens: int) -> float:
        """USD cost for ``tokens`` output tokens (negatives clamped to 0)."""
        return max(0, tokens) / 1_000_000 * self.output_per_1m


def _build_registry() -> dict[str, ModelInfo]:
    registry: dict[str, ModelInfo] = {}
    for provider, table in _data.PROVIDERS.items():
        method = _data.COUNT_METHOD[provider]
        for name, (inp, out, enc, ctx) in table.items():
            registry[name] = ModelInfo(
                name=name,
                provider=provider,
                input_per_1m=inp,
                output_per_1m=out,
                encoding=enc,
                context_window=ctx,
                count_method=method,
            )
    return registry


# Canonical id -> ModelInfo
_REGISTRY: dict[str, ModelInfo] = _build_registry()


def _normalize(name: str) -> str:
    return name.strip().lower()


def resolve_alias(name: str) -> str:
    """Resolve a possibly-aliased model name to its canonical id (best effort)."""
    key = _normalize(name)
    if key in _REGISTRY:
        return key
    if key in _data.ALIASES:
        return _data.ALIASES[key]
    return key


def get_model(name: str) -> ModelInfo:
    """Look up a :class:`ModelInfo` by name or alias.

    Raises :class:`UnknownModelError` with suggestions if not found.
    """
    canonical = resolve_alias(name)
    if canonical in _REGISTRY:
        return _REGISTRY[canonical]

    suggestions = difflib.get_close_matches(
        canonical, list(_REGISTRY) + list(_data.ALIASES), n=3, cutoff=0.4
    )
    hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
    raise UnknownModelError(
        f"Unknown model {name!r}.{hint} Run `tokenmeter models` to see all supported models."
    )


def list_models(provider: str | None = None) -> list[ModelInfo]:
    """Return all known models, optionally filtered by provider.

    Results are sorted by provider then name for stable display.
    """
    items = list(_REGISTRY.values())
    if provider is not None:
        prov = _normalize(provider)
        valid = set(_data.PROVIDERS)
        if prov not in valid:
            raise ValueError(
                f"Unknown provider {provider!r}. Choose from: {', '.join(sorted(valid))}."
            )
        items = [m for m in items if m.provider == prov]
    return sorted(items, key=lambda m: (m.provider, m.name))


def list_providers() -> list[str]:
    """Return the supported provider names."""
    return sorted(_data.PROVIDERS)


def is_known(name: str) -> bool:
    """True if ``name`` (or its alias) resolves to a known model."""
    return resolve_alias(name) in _REGISTRY
