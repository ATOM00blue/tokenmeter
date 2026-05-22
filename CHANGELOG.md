# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Security
- Directory scans and globs no longer follow symlinks. Previously a symlinked file inside
  a scanned tree (e.g. `notes.txt -> ~/.ssh/id_rsa`) would be read and counted, allowing
  reads of out-of-tree content. Symlinked files are skipped and symlinked directories are
  not descended into (SECURITY_REVIEW.md H1).
- A scan target that is *itself* a symlinked directory is now rejected. `os.walk`'s
  `followlinks=False` only blocks descent into descendant dirs, so passing a symlinked
  directory directly (`tokenmeter /path/to/symlink-to-dir`) previously still walked and
  read its out-of-tree contents. The scan root is now skipped if it is a symlink, matching
  the symlinked-file behavior (FINAL_REVIEW.md F1).
- Opt-in `--exact` provider API calls now use an explicit 15s network timeout so a
  hung/slow endpoint can't block the CLI; failures still fall back to the offline estimate
  (SECURITY_REVIEW.md M2).

### Fixed
- Binary files without a recognized extension are now detected by content (NUL-byte sniff)
  and skipped, instead of being decoded into garbage tokens that inflate counts/costs
  (SECURITY_REVIEW.md M1).
- `--output-tokens` now rejects negative values (exit code 2); cost helpers clamp negative
  token counts to zero so costs can never go negative (SECURITY_REVIEW.md M3).

### Changed
- CI now runs a security-audit job (`pip-audit` + `bandit -r src`).
- Added `SECURITY_REVIEW.md` documenting the full audit.

## [0.1.0] - 2026-05-22

### Added
- Initial release.
- Token counting for OpenAI (exact, via `tiktoken`), Anthropic, and Google (offline
  estimates, with optional exact counts via provider APIs).
- USD cost estimation from a maintained pricing table (OpenAI GPT-4o/4.1/5.x/o-series,
  Anthropic Claude 3.x/4.x, Google Gemini 1.5/2.x/3.x).
- CLI inputs: literal string, file, directory, glob, or stdin.
- `--compare` mode to price one input across many popular models, highlighting the cheapest.
- `--output-tokens` projection for completion cost.
- Pretty terminal tables (Rich) and `--json` output; `-q/--quiet` prints just the count.
- Per-file breakdown in directory mode with automatic skipping of binaries, build
  artifacts, and VCS directories.
- `tokenmeter models` subcommand listing supported models, prices, and context windows.
- Importable library API: `count`, `cost`, `estimate`, `scan`, `list_models`, `get_model`.
- Friendly model aliases (`opus`, `sonnet`, `haiku`, `gemini`, `gpt4o`, …).
- CI across Python 3.9–3.13 on Linux and Windows.

[Unreleased]: https://github.com/ATOM00blue/tokenmeter/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/ATOM00blue/tokenmeter/releases/tag/v0.1.0
