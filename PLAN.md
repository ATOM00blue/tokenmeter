# tokenmeter — Plan & Spec

## One-liner
Estimate LLM token counts and dollar cost for any text, file, or whole directory across
OpenAI, Anthropic, and Google models — offline-first, pipe-friendly, no API keys required.

## Why (competitive gap analysis)
`tokencost` (AgentOps-AI) is the closest competitor. Its gaps, which tokenmeter fills:
- **No CLI.** tokenmeter ships a first-class `tokenmeter` CLI.
- **No file / glob / directory / stdin inputs.** tokenmeter sums across whole codebases.
- **No pretty output.** tokenmeter prints rich tables + `--json`.
- **API-key-dependent for Claude/Gemini exact counts.** tokenmeter is **offline-first**:
  accurate tiktoken counts for OpenAI, well-calibrated offline estimates for Anthropic &
  Google, with *optional* exact counts via provider APIs when a key is present.
`ttok` only does OpenAI token counting (no cost, no multi-provider). tokenmeter is broader.

## Scope (MVP + standout features)
MVP:
- Count tokens for a string, file, glob/dir, or stdin.
- Compute input (and optional output) $ cost from a maintained pricing table.
- Support OpenAI (tiktoken, exact), Anthropic & Google (offline estimate, optional exact API).
- Pretty terminal table + `--json`.
- Importable library API: `count`, `cost`, `estimate`, `list_models`, `get_model`.
- `pip install tokenmeter`, console entry point `tokenmeter`.

Standout features:
- **Offline-first** — works with zero API keys/network. tiktoken bundled.
- **Directory mode** — `tokenmeter ./src` sums tokens/cost across all matching files,
  with per-file breakdown and a total row. Respects `--include`/`--exclude` globs.
- **Compare mode** — `tokenmeter "text" --compare` shows the same input priced across
  many models in one table (find the cheapest model fast).
- **Output-token budgeting** — `--output-tokens N` adds projected completion cost.
- **Pipe-friendly** — reads stdin when no input arg, exits clean for shell pipelines.
- **Self-documenting pricing** — `tokenmeter models` lists every supported model + price.

## CLI design
```
tokenmeter [INPUT] [options]

INPUT: a literal string, a file path, a directory, a glob, or "-"/omitted for stdin.

Options:
  -m, --model TEXT          Model name or alias (default: gpt-4o). Repeatable.
  -o, --output-tokens INT   Projected output tokens for cost projection (default: 0).
  -c, --compare             Price the input across a curated set of popular models.
      --include TEXT        Glob(s) of files to include in directory mode (repeatable).
      --exclude TEXT        Glob(s) of files to exclude (repeatable).
      --exact / --no-exact  Use provider APIs for exact counts when keys are present.
      --json                Emit JSON instead of a table.
      --no-cost             Only show token counts (skip pricing columns).
  -q, --quiet               Print only the grand-total token count (scripting).
      --version
      --help

Subcommands:
  tokenmeter models [--provider P] [--json]   List supported models and prices.
```

## Library API
```python
from tokenmeter import count, cost, estimate, list_models, get_model

count("hello world", model="gpt-4o")            # -> int (token count)
cost("hello world", model="gpt-4o", output_tokens=50)  # -> CostBreakdown
est = estimate("hello world", model="claude-opus-4-7") # -> Estimate (tokens+cost+meta)
list_models(provider="openai")                  # -> list[ModelInfo]
get_model("gpt-4o")                             # -> ModelInfo
```

## File layout
```
tokenmeter/
  pyproject.toml
  README.md  LICENSE  CONTRIBUTING.md  CHANGELOG.md  PLAN.md  .gitignore
  src/tokenmeter/
    __init__.py        # public API exports + __version__
    models.py          # pricing table, ModelInfo, aliases, lookup, providers
    tokenizer.py       # per-provider token counting (tiktoken + offline estimates + optional API)
    core.py            # count/cost/estimate/scan-directory orchestration + dataclasses
    cli.py             # Typer/Click CLI + rich rendering
    _data.py           # raw pricing constants (single source of truth)
  tests/
    test_models.py  test_tokenizer.py  test_core.py  test_cli.py
  .github/workflows/ci.yml
```

## Tokenization strategy
- **OpenAI:** `tiktoken` — `o200k_base` for gpt-4o/4.1/5.x/o-series, `cl100k_base` for
  gpt-4/3.5. Exact, offline.
- **Anthropic:** offline estimate using tiktoken `o200k_base` count scaled by a calibrated
  factor (~1.18, Claude tokenizes slightly denser than GPT). Optional exact via Anthropic
  `count_tokens` API when `ANTHROPIC_API_KEY` set and `--exact`.
- **Google:** offline estimate using char/word heuristic (~4.0 chars/token blended with
  tiktoken). Optional exact via `count_tokens` when `GEMINI_API_KEY`/`GOOGLE_API_KEY` set.
- Estimates are clearly labeled "~" in output and `is_estimate=True` in JSON.

## Pricing table
Stored in `_data.py` as a single dict keyed by canonical model id, with input/output USD
per 1M tokens, provider, encoding, context window, and a `last_updated` date + sources.
Aliases map common short names. Values sourced from official OpenAI pricing + reputable
2026 pricing aggregators (see _data.py header comment).

## Quality bar
- `pytest` suite green; CLI smoke-tested by running it.
- CI matrix: Python 3.9–3.13 on ubuntu + windows; ruff lint + pytest.
- Cross-platform (Windows-tested), no hard network dependency.
