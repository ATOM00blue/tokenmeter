# Final Independent Security Review — tokenmeter

- **Scope:** independent, skeptical second-opinion sign-off of the security-fix pass
  documented in `SECURITY_REVIEW.md` / `CHANGELOG.md`.
- **Baseline reviewed:** commit `d3dcef5` (HEAD of `main` at review start).
- **Date:** 2026-05-22
- **Reviewer:** autonomous senior application-security review (independent).
- **Tooling:** `pip-audit`, `bandit -r src`, `ruff check`, `ruff format --check`,
  `pytest`, manual review, custom proof-of-concept harnesses.
- **Environment note:** the review host is Windows without the symlink-creation
  privilege, so real-OS symlinks cannot be created in-process (this is why the
  repo's POSIX-gated symlink tests `skip` here). All symlink claims were therefore
  verified two ways: (a) the existing POSIX-gated tests, which run on Linux CI, and
  (b) deterministic proof-of-concept harnesses that simulate a symlink by patching
  `Path.is_symlink`, exercising the exact guard branches on every platform.

## Verdict: **PASS-WITH-FIXES**

All four headline prior fixes hold. One genuine gap in the H1 symlink fix was found
and fixed during this review (directly-targeted symlinked *directory* was still
walked); a cross-platform regression test was added. After the fix, lint, format,
bandit, pip-audit, and the full test suite are all green.

---

## Prior-fix confirmation

### H1 — Symlinks followed during directory scan (arbitrary file read) — **CONFIRMED (with a gap, now fixed)**
- **Verified held:** symlinked *files* listed inside a scanned tree are skipped;
  symlinked *sub-directories* encountered during the walk are pruned from
  `dirnames` and not descended; a symlink passed directly as a single-file target
  is skipped; `expand_glob` drops symlinked results. PoC (simulated symlink via
  `Path.is_symlink` patch) confirmed the leak file is excluded from `scan()`,
  single-file `scan()`, and `expand_glob()`; the symlinked-subdir PoC confirmed
  non-descent.
- **Gap found (this review):** when the scan target is *itself* a symlinked
  directory (e.g. `tokenmeter /path/to/symlink-to-dir`), `iter_files` fell through
  to `os.walk(root, followlinks=False)`. `followlinks` only governs descent into
  *descendant* dirs that `os.walk` discovers — it does **not** stop `os.walk` from
  enumerating the contents of the root you hand it. So a symlinked directory passed
  directly as `root` was walked and its (out-of-tree) contents read and counted.
  This re-enabled the H1 read primitive for the directly-targeted case and was
  inconsistent with the symlinked-*file* case, which the prior fix already skipped
  (and tested via `test_scan_single_symlinked_file_is_skipped`).
- **Fix applied:** `iter_files` now rejects the scan root up front if it is itself a
  symlink (file or directory) before the `is_file()`/`os.walk` branches
  (`src/tokenmeter/core.py`).
- **Disposition:** FIXED + regression tests added (`test_core.py`:
  `test_scan_directly_targeted_symlinked_dir_is_skipped` (POSIX-gated, real symlink)
  and `test_iter_files_skips_symlinked_root_dir_mocked` (runs on all platforms incl.
  Windows CI)).

### M1 — Binary files without a recognized extension read and counted — **CONFIRMED**
- **Verified:** `_looks_binary` reads the first 8 KB and skips files containing a NUL
  byte. PoC: a 5 KB extensionless binary (`mystery`) and a `data` file with an early
  NUL were both skipped and recorded in `skipped` as `(binary)`; a real text file
  with **no** extension (`README`) was still counted, and `good.txt` counted. Behavior
  now matches the README/CLI "binary skipped" claim.
- **Known, acceptable tradeoffs (documented here, not bugs):** UTF-16/UTF-32 text
  contains NUL bytes and will be classified binary (same heuristic git uses); a file
  whose first NUL appears after byte 8192 is not detected. Both are standard
  limitations of the NUL-sniff heuristic and acceptable for a metering tool.

### M2 — Provider API calls lacked an explicit network timeout (`--exact`) — **CONFIRMED**
- **Verified:** PoC mocked the `anthropic` and `google.genai` SDKs and asserted the
  values that actually reach the client constructors: Anthropic receives
  `timeout=15.0`; genai receives `http_options={"timeout": 15000}` (ms). Graceful
  fallback to the offline estimate on error is preserved (broad `except` returns
  `None`).

### M3 — Negative `--output-tokens` produced negative costs — **CONFIRMED**
- **Verified:** `tokenmeter "hello world" -o -500 --json` exits with code 2 and the
  message "--output-tokens must be >= 0." `ModelInfo.input_cost(-1000)` and
  `output_cost(-1000)` both clamp to `0.0`. Defense in depth at both the CLI boundary
  and the cost helpers.

### M4 — `setuptools` CVEs (environment only) — **CONFIRMED RESOLVED**
- **Verified:** `pip-audit` on the working venv reports **"No known vulnerabilities
  found."** `setuptools` is `82.0.1` (well past the fixed releases). tokenmeter
  declares no `setuptools` runtime dependency (build backend is `hatchling`). CI has a
  dedicated `audit` job running `pip-audit` + `bandit -r src`.

### L1 (glob pruning), L2 (broad except), L3 (TOCTOU) — **reviewed, dispositions agreed**
- L1: `expand_glob` correctly drops symlinks and non-files; leaving dir-pruning to
  directory mode is reasonable for user-supplied globs. The 50 MB cap in `scan`
  still bounds memory.
- L2: the broad `except Exception` in the provider paths is intentional graceful
  fallback and, confirmed by inspection, never prints/logs the exception text — **no
  API-key leakage**. WONTFIX is reasonable.
- L3: stat/read TOCTOU is negligible for a local read-only tool. WONTFIX reasonable.

---

## Fresh audit (independent) — new findings

| ID | Area | Finding | Severity | Disposition |
|----|------|---------|----------|-------------|
| F1 | Path handling | Directly-targeted symlinked *directory* was walked (H1 gap, see above) | Medium | **FIXED** + tests |
| — | Key handling | Keys read only from env, passed only to official SDK clients, never printed/logged/serialized (verified across `src`) | Info | No action |
| — | ReDoS | No user-controlled regex. `fnmatch`/`difflib` are bounded; tiktoken uses the linear Rust engine. No ReDoS surface in tokenmeter code | Info | No action |
| — | Unbounded reads | `MAX_FILE_BYTES` (50 MB) enforced via `stat()` before read for both dir and single-file inputs; whole-tree memory bounded by file-at-a-time processing | Info | No action |
| — | Encoding | Reads use `errors="replace"` (never raises); binary sniff prevents garbage counts; Windows stdout/stderr reconfigured to UTF-8 | Info | No action |
| — | Cross-platform | `os.walk(followlinks=False)` + `is_symlink()` guards behave correctly on POSIX; on Windows symlink creation needs privilege (lower exposure). NTFS junctions are a Windows-admin-only edge and out of the practical threat model | Info | No action |
| — | Injection | No `eval`/`exec`/`shell=True`/`pickle`/dynamic-name import (confirmed); bandit 0 issues | Info | No action |

No functionality was found broken by the prior fixes, and the new fix introduced no
regression (normal directory and single-file scans still behave identically —
verified by PoC and the unchanged test suite).

---

## Verification results (post-fix, this review)

- `ruff check .` — **All checks passed!**
- `ruff format --check .` — **11 files already formatted**
- `bandit -r src` — **No issues identified** (0 by severity, 0 by confidence)
- `pip-audit` — **No known vulnerabilities found**
- `pytest` — **63 passed, 5 skipped** (the 5 skips are POSIX-only real-symlink tests
  that run on Linux CI; the new all-platform mock-based symlink test passes here)
- Prior-fix PoCs — H1 (file/dir/glob/single + symlinked-subdir + the newly-fixed
  direct symlinked-dir), M1 (binary skip + extensionless-text counted), M2
  (timeout reaches both SDK clients), M3 (CLI exit 2 + cost clamp) — all PASS
- CI on the prior HEAD `d3dcef5` — **success** (`gh run list`)

---

## Files changed in this review

- `src/tokenmeter/core.py` — `iter_files` now skips a scan root that is itself a
  symlink (closes the directly-targeted symlinked-directory gap in H1).
- `tests/test_core.py` — added `test_scan_directly_targeted_symlinked_dir_is_skipped`
  (POSIX-gated real symlink) and `test_iter_files_skips_symlinked_root_dir_mocked`
  (cross-platform, mock-based) regression tests.
- `FINAL_REVIEW.md` — this document.
