"""Core orchestration: count, cost, estimate, and directory scanning.

These are the building blocks the CLI renders and the public functions users
import. Everything here is pure-Python and side-effect free except file reads.
"""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .models import get_model
from .tokenizer import TokenCount, count_tokens

# Files we never want to read in directory mode (binaries, lockfiles, vcs, etc.).
DEFAULT_EXCLUDES: Sequence[str] = (
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.bmp",
    "*.ico",
    "*.webp",
    "*.svg",
    "*.pdf",
    "*.zip",
    "*.gz",
    "*.tar",
    "*.tgz",
    "*.7z",
    "*.rar",
    "*.exe",
    "*.dll",
    "*.so",
    "*.dylib",
    "*.bin",
    "*.o",
    "*.a",
    "*.pyc",
    "*.pyo",
    "*.class",
    "*.jar",
    "*.wasm",
    "*.mp3",
    "*.mp4",
    "*.mov",
    "*.avi",
    "*.wav",
    "*.flac",
    "*.ogg",
    "*.woff",
    "*.woff2",
    "*.ttf",
    "*.eot",
    "*.otf",
    "*.lock",
    "*.sqlite",
    "*.db",
    "*.parquet",
    "*.npy",
    "*.npz",
)

DEFAULT_EXCLUDE_DIRS: Sequence[str] = (
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".env",
    "dist",
    "build",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".idea",
    ".vscode",
    "target",
    ".next",
    ".cache",
)

MAX_FILE_BYTES = 50 * 1024 * 1024  # skip absurdly large files (>50 MB)

# Bytes to sniff from the start of a file to decide whether it is binary.
_BINARY_SNIFF_BYTES = 8192


@dataclass
class CostBreakdown:
    """USD cost breakdown for a token count under a given model."""

    model: str
    input_tokens: int
    output_tokens: int
    input_cost: float
    output_cost: float

    @property
    def total_cost(self) -> float:
        return self.input_cost + self.output_cost

    def as_dict(self) -> dict:
        return {
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "input_cost": round(self.input_cost, 8),
            "output_cost": round(self.output_cost, 8),
            "total_cost": round(self.total_cost, 8),
        }


@dataclass
class Estimate:
    """Full token + cost estimate for one input under one model."""

    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    input_cost: float
    output_cost: float
    is_estimate: bool
    method: str

    @property
    def total_cost(self) -> float:
        return self.input_cost + self.output_cost

    def as_dict(self) -> dict:
        return {
            "model": self.model,
            "provider": self.provider,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "input_cost": round(self.input_cost, 8),
            "output_cost": round(self.output_cost, 8),
            "total_cost": round(self.total_cost, 8),
            "is_estimate": self.is_estimate,
            "method": self.method,
        }


@dataclass
class FileResult:
    """Per-file result used in directory/glob mode."""

    path: str
    tokens: int
    error: str | None = None


@dataclass
class ScanResult:
    """Aggregate of scanning multiple files."""

    files: list[FileResult] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return sum(f.tokens for f in self.files if f.error is None)

    @property
    def file_count(self) -> int:
        return sum(1 for f in self.files if f.error is None)


# --- public, importable API -------------------------------------------------


def count(text: str, model: str = "gpt-4o", exact: bool = False) -> int:
    """Return the token count of ``text`` for ``model``.

    >>> from tokenmeter import count
    >>> count("hello world", model="gpt-4o")
    2
    """
    return count_tokens(text, model, exact=exact).tokens


def cost(
    text: str,
    model: str = "gpt-4o",
    output_tokens: int = 0,
    exact: bool = False,
) -> CostBreakdown:
    """Return a :class:`CostBreakdown` for ``text`` (input) plus optional output.

    ``output_tokens`` lets you project the cost of a completion of a given size.
    """
    info = get_model(model)
    tc = count_tokens(text, info, exact=exact)
    return CostBreakdown(
        model=info.name,
        input_tokens=tc.tokens,
        output_tokens=output_tokens,
        input_cost=info.input_cost(tc.tokens),
        output_cost=info.output_cost(output_tokens),
    )


def estimate(
    text: str,
    model: str = "gpt-4o",
    output_tokens: int = 0,
    exact: bool = False,
) -> Estimate:
    """Return a full :class:`Estimate` (tokens + cost + metadata) for ``text``."""
    info = get_model(model)
    tc: TokenCount = count_tokens(text, info, exact=exact)
    return Estimate(
        model=info.name,
        provider=info.provider,
        input_tokens=tc.tokens,
        output_tokens=output_tokens,
        input_cost=info.input_cost(tc.tokens),
        output_cost=info.output_cost(output_tokens),
        is_estimate=tc.is_estimate,
        method=tc.method,
    )


# --- input resolution & directory scanning ----------------------------------


def _read_text(path: Path) -> str:
    """Read a file as UTF-8 text, tolerating encoding issues."""
    return path.read_text(encoding="utf-8", errors="replace")


def _looks_binary(path: Path) -> bool:
    """Return True if ``path`` appears to be a binary file.

    Uses the standard, fast heuristic: a NUL byte in the first few KB strongly
    indicates a non-text file. This complements the extension-based excludes so
    binaries *without* a recognized extension are skipped instead of being
    decoded into garbage tokens.
    """
    try:
        with path.open("rb") as fh:
            chunk = fh.read(_BINARY_SNIFF_BYTES)
    except OSError:
        # Let the caller's read attempt surface/record the error.
        return False
    return b"\x00" in chunk


def _is_excluded(path: Path, excludes: Sequence[str]) -> bool:
    name = path.name
    posix = path.as_posix()
    for pat in excludes:
        if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(posix, pat):
            return True
    return False


def _matches_includes(path: Path, includes: Sequence[str]) -> bool:
    if not includes:
        return True
    name = path.name
    posix = path.as_posix()
    return any(fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(posix, pat) for pat in includes)


def iter_files(
    root: str | Path,
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
) -> Iterable[Path]:
    """Yield text files under ``root`` (a dir or single file), honoring filters.

    Symlinks are never followed: symlinked files are skipped and symlinked
    directories are not descended into. This prevents a scanned tree from
    causing reads of out-of-tree content (e.g. a ``notes.txt -> ~/.ssh/id_rsa``
    link) — see SECURITY_REVIEW.md (H1).
    """
    root = Path(root)
    includes = list(include or [])
    excludes = list(exclude or []) + list(DEFAULT_EXCLUDES)

    # Never follow a symlink that is itself the scan target. ``os.walk`` only
    # honors ``followlinks`` for *descendant* directories it encounters, so a
    # symlinked directory passed directly as ``root`` would otherwise be walked
    # and leak out-of-tree content. Skipping it here keeps the directly-targeted
    # case consistent with the symlinked-file case (SECURITY_REVIEW.md H1).
    if root.is_symlink():
        return

    if root.is_file():
        if _matches_includes(root, includes) and not _is_excluded(root, excludes):
            yield root
        return

    # followlinks=False (the default) avoids descending into symlinked dirs, but
    # os.walk still lists symlinks-to-files in ``filenames``; we filter those out
    # explicitly below. We also drop symlinked subdirectories from ``dirnames``.
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        # prune noisy and symlinked directories in-place for speed/safety
        dirnames[:] = [
            d for d in dirnames if d not in DEFAULT_EXCLUDE_DIRS and not (base / d).is_symlink()
        ]
        for fname in sorted(filenames):
            fpath = base / fname
            if fpath.is_symlink():
                continue
            if _is_excluded(fpath, excludes):
                continue
            if not _matches_includes(fpath, includes):
                continue
            yield fpath


def scan(
    target: str | Path,
    model: str = "gpt-4o",
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
    exact: bool = False,
) -> ScanResult:
    """Count tokens across all matching files under ``target``.

    ``target`` may be a directory or a single file. Binary/oversized files and
    unreadable files are recorded in :attr:`ScanResult.skipped`.
    """
    info = get_model(model)
    result = ScanResult()
    for fpath in iter_files(target, include=include, exclude=exclude):
        try:
            if fpath.stat().st_size > MAX_FILE_BYTES:
                result.skipped.append(f"{fpath} (too large)")
                continue
            if _looks_binary(fpath):
                result.skipped.append(f"{fpath} (binary)")
                continue
            text = _read_text(fpath)
        except OSError as exc:
            result.skipped.append(f"{fpath} ({exc})")
            continue
        try:
            tc = count_tokens(text, info, exact=exact)
        except Exception as exc:  # pragma: no cover - defensive
            result.files.append(FileResult(str(fpath), 0, error=str(exc)))
            continue
        result.files.append(FileResult(str(fpath), tc.tokens))
    return result


# --- glob support -----------------------------------------------------------


def expand_glob(pattern: str) -> list[Path]:
    """Expand a glob pattern (supports ``**``) into a sorted list of files.

    Symlinks are excluded so a glob cannot pull in out-of-tree content via a
    link (see SECURITY_REVIEW.md, H1).
    """
    from glob import glob

    matches = [Path(p) for p in glob(pattern, recursive=True)]
    return sorted(p for p in matches if p.is_file() and not p.is_symlink())
