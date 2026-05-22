# Contributing to tokenmeter

Thanks for your interest in improving tokenmeter! Contributions of all sizes are welcome —
bug reports, docs, new model/pricing updates, and features.

## Pricing updates (the most valuable contribution)

Provider prices change frequently. To update them:

1. Edit `src/tokenmeter/_data.py` — the single source of truth for models and prices.
   Each entry is `(input_per_1m, output_per_1m, encoding, context_window)`.
2. Update `PRICING_LAST_UPDATED` to today's date.
3. Cite your source in the PR description (official pricing page preferred).
4. Run the tests: `pytest`.

## Development setup

```bash
git clone https://github.com/ATOM00blue/tokenmeter
cd tokenmeter
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Unix:     source .venv/bin/activate
pip install -e ".[dev]"
```

## Running checks

```bash
ruff check .          # lint
ruff format .         # format
pytest                # tests
pytest --cov=tokenmeter   # with coverage
```

Please make sure `ruff check .` and `pytest` are green before opening a PR. CI runs the same
checks across Python 3.9–3.13 on Linux and Windows.

## Adding a new model

1. Add it to the appropriate provider dict in `src/tokenmeter/_data.py`.
2. If users commonly refer to it by another name, add an entry to `ALIASES`.
3. Add a quick assertion to `tests/test_models.py` if it exercises new behavior.

## Code style

- Idiomatic, typed Python (3.9+ compatible — use `from __future__ import annotations`).
- Keep the library dependency-light; heavy/optional deps go under `[exact]`.
- Public functions get docstrings.

## Reporting bugs

Open an issue with: the command you ran, what you expected, what happened, and your
`tokenmeter --version` + Python/OS. Minimal repros are gold.

## Code of Conduct

Be kind and constructive. We follow the spirit of the
[Contributor Covenant](https://www.contributor-covenant.org/).
