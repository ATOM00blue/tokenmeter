# Security & Quality Review — tokenmeter

- **Reviewed version:** 0.1.0 (commit `b183b03`)
- **Date:** 2026-05-22
- **Reviewer:** autonomous application-security review
- **Scope:** `src/tokenmeter/**`, packaging, CI, tests, docs
- **Tooling:** `pip-audit`, `bandit -r src`, `ruff check`, `pytest`, manual review

## Summary

tokenmeter is a small, well-structured offline-first CLI/library. No `eval`/`exec`,
no shell invocation, no dynamic imports of attacker-controlled names. `bandit` reports
**0 issues**. The most material risks are in **directory-scan file handling**: symlinks
inside a scanned tree are followed and read (arbitrary file read), and binary files
without a recognized extension are read and counted. Provider API calls (opt-in `--exact`)
lacked explicit network timeouts. `pip-audit` flagged only the venv's bundled `setuptools`
(not a runtime/declared dependency of tokenmeter).

| Severity | Count | IDs |
|---|---|---|
| Critical | 0 | — |
| High | 1 | H1 |
| Medium | 4 | M1, M2, M3, M4 |
| Low | 3 | L1, L2, L3 |
| Info | 3 | I1, I2, I3 |

---

## High

### H1 — Symlinks followed during directory scan → arbitrary file read
- **Where:** `src/tokenmeter/core.py` `iter_files()` (`os.walk`, default `followlinks=False`) and `scan()` (`fpath.stat()` / `_read_text` follow links); also `expand_glob()` in `core.py:316`.
- **Impact:** `os.walk(followlinks=False)` does **not** recurse into symlinked *directories*, but it **still lists symlinks to files** in `filenames`. tokenmeter then `stat()`s and `read_text()`s them, following the link. A repo/dir containing a symlink such as `notes.txt -> /home/user/.ssh/id_rsa` or `-> /etc/passwd` will have that out-of-tree content read and its token count (and, in non-quiet/JSON modes, its full path) reported. On a CI runner or shared host scanning untrusted content, this is an information-disclosure / arbitrary-read primitive. (On Windows symlink creation needs privilege, but Linux/macOS — including CI — create them freely.)
- **Fix:** Do not follow symlinks during scans. Skip symlinked files/dirs in `iter_files` and `expand_glob`, recording them as skipped. Added regression tests `test_scan_skips_symlinked_file` / `test_expand_glob_skips_symlinks` (POSIX-gated).
- **Status:** FIXED.

---

## Medium

### M1 — Binary files without a recognized extension are read and counted
- **Where:** `src/tokenmeter/core.py` `scan()` / `_read_text()`; README claims "Binary files … are skipped automatically"; CLI prints "Skipped … (binary/large/unreadable)".
- **Impact:** Binary detection is **extension-only** (`DEFAULT_EXCLUDES`). A binary with no/unknown extension (`a.out`, `data`, compiled artifacts) is decoded as UTF-8 with `errors="replace"` and counted as thousands of garbage tokens, silently corrupting totals/costs. Demonstrated: a 5 KB binary `mystery` produced 4000 bogus tokens. The advertised "binary skipped" guarantee is false for these files.
- **Fix:** Added a cheap content sniff (`_looks_binary`): read a small prefix and skip files containing a NUL byte (the standard, fast heuristic). Such files are recorded in `skipped` ("binary"). Makes behavior match docs and prevents count pollution.
- **Status:** FIXED.

### M2 — Provider API calls have no explicit network timeout (`--exact`)
- **Where:** `src/tokenmeter/tokenizer.py` `_anthropic_api_count()` (`tokenizer.py:73`), `_gemini_api_count()` (`tokenizer.py:91`).
- **Impact:** The Anthropic client default timeout is long (~600 s) and the `google-genai` client applies no explicit timeout. A hung/slow endpoint can block the CLI for a long time with no feedback. Failures are caught and fall back to the offline estimate (good), but only after the (possibly very long) wait.
- **Fix:** Pass an explicit short timeout to both clients (`timeout=15.0` for Anthropic; `http_options={"timeout": 15000}` ms for genai). Bounds the worst case and preserves graceful fallback.
- **Status:** FIXED.

### M3 — Negative `--output-tokens` produces nonsensical negative costs
- **Where:** `src/tokenmeter/cli.py` `output_tokens` option (`cli.py:103`); flows into `ModelInfo.output_cost`.
- **Impact:** `tokenmeter "hi" -o -500 --json` returns `output_cost: -0.005` and a negative total — clearly invalid output that could mislead tooling that consumes the JSON.
- **Fix:** Reject negative `--output-tokens` at the CLI with a clear error and exit code 2; clamp negatives to 0 defensively in `ModelInfo.output_cost`/`input_cost`. Added test.
- **Status:** FIXED.

### M4 — `setuptools` CVEs reported by `pip-audit` (environment, not a declared dep)
- **Where:** review environment / `.venv` bundled `setuptools 65.5.0`.
- **Findings:** `CVE-2024-6345` (RCE via `package_index` download), `PYSEC-2025-49` (ReDoS in `PackageIndex`), `PYSEC-2022-43012`.
- **Impact:** tokenmeter declares **no** dependency on `setuptools` (build backend is `hatchling`); these are not pulled into a user install of tokenmeter. Risk is limited to a dev/build environment that uses the vulnerable setuptools to *download* packages.
- **Fix:** Upgraded `setuptools` in the working venv to a fixed release so `pip-audit` is clean; added a `pip-audit` job to CI to catch future dependency CVEs. No change needed to tokenmeter's runtime deps.
- **Status:** RESOLVED (environment) + CI guard added.

---

## Low

### L1 — `expand_glob` does not apply the directory-scan dir/binary pruning
- **Where:** `core.py:316`.
- **Impact:** A user glob like `**/*` matches everything the pattern reaches (including files under `node_modules`/`.git` that directory mode prunes), and previously could match symlinks. User-supplied globs are intentional, so this is low risk, but the size cap (applied in `scan`) still protects memory, and the H1 symlink fix now also covers glob results.
- **Fix:** `expand_glob` now drops symlinks (shared with H1). Dir-pruning intentionally left to directory mode; documented.
- **Status:** PARTIALLY FIXED (symlink) / documented.

### L2 — Broad `except Exception` in provider paths can mask real bugs
- **Where:** `tokenizer.py:79`, `tokenizer.py:94`, plus `core.py:306` (`pragma: no cover`).
- **Impact:** Intentional graceful fallback, but a blanket catch can hide programming errors and complicate debugging. Confirmed it does **not** leak API keys (errors are swallowed, never printed).
- **Fix:** Left as-is by design (documented). The CLI never logs the exception text, so no key leakage. Narrowing further risks breaking the documented "always fall back" guarantee.
- **Status:** WONTFIX (documented rationale).

### L3 — TOCTOU between `stat()` size check and `read_text()`
- **Where:** `core.py:297-300`.
- **Impact:** A file could grow past `MAX_FILE_BYTES` between the size check and the read. Negligible for a local read-only metering tool; worst case is reading a larger-than-cap file once.
- **Fix:** Not fixed (negligible, local-only). Documented.
- **Status:** WONTFIX (documented rationale).

---

## Info

### I1 — API key handling is correct
Keys are read from env (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`/`GOOGLE_API_KEY`), passed only to the official SDK client, used solely for opt-in `--exact`, and **never logged, printed, or written to JSON**. Verified by inspection. No action.

### I2 — No `eval`/`exec`/`shell=True`/`pickle`/dynamic-name import
Confirmed across `src`. `bandit -r src` → 0 issues. tiktoken's tokenizer regex is the Rust `fancy-regex`/linear engine and `fnmatch`/`difflib` patterns are bounded → no ReDoS surface in tokenmeter's own code.

### I3 — Memory bounds
`MAX_FILE_BYTES = 50 MB` is enforced **before** read in `scan()` for both directory and single-file inputs (verified). Per-file reads are therefore bounded; whole-tree memory is bounded by file-at-a-time processing. Empty files and empty directories handled gracefully.

---

## Verification (post-fix)

- `ruff check .` and `ruff format --check .` — clean
- `pytest` — all tests green (including new regression tests)
- `pip-audit` — clean after `setuptools` upgrade; CI `pip-audit` job added
- `bandit -r src` — 0 issues
- E2E smoke: string, stdin, single file, directory scan, `--json`, `models` — all pass
