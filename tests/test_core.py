"""Tests for the core count/cost/estimate and directory-scanning logic."""

import os

import pytest

from tokenmeter import (
    CostBreakdown,
    Estimate,
    cost,
    count,
    estimate,
    expand_glob,
    scan,
)
from tokenmeter.core import iter_files


def _can_symlink(tmp_path) -> bool:
    """Return True if this platform/process can create symlinks (CI on Windows often can't)."""
    target = tmp_path / "_symlink_probe_target"
    target.write_text("x", encoding="utf-8")
    link = tmp_path / "_symlink_probe_link"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError, AttributeError):
        return False
    finally:
        if link.exists() or link.is_symlink():
            try:
                link.unlink()
            except OSError:
                pass
        target.unlink()
    return True


def test_count_returns_int():
    n = count("hello world", model="gpt-4o")
    assert isinstance(n, int)
    assert n == 2


def test_cost_breakdown_math():
    cb = cost("hello world", model="gpt-4o", output_tokens=50)
    assert isinstance(cb, CostBreakdown)
    assert cb.input_tokens == 2
    assert cb.output_tokens == 50
    # gpt-4o: $2.50/1M in, $10/1M out
    assert cb.input_cost == pytest.approx(2 / 1_000_000 * 2.5)
    assert cb.output_cost == pytest.approx(50 / 1_000_000 * 10.0)
    assert cb.total_cost == pytest.approx(cb.input_cost + cb.output_cost)


def test_cost_default_no_output():
    cb = cost("hello world", model="gpt-4o")
    assert cb.output_tokens == 0
    assert cb.output_cost == 0.0


def test_estimate_metadata():
    est = estimate("bonjour le monde", model="claude-opus-4-7")
    assert isinstance(est, Estimate)
    assert est.provider == "anthropic"
    assert est.is_estimate is True
    assert est.method == "estimate"
    d = est.as_dict()
    assert d["model"] == "claude-opus-4-7"
    assert "total_cost" in d


def test_estimate_openai_is_not_estimate():
    est = estimate("hello", model="gpt-4o")
    assert est.is_estimate is False
    assert est.method == "tiktoken"


# --- directory scanning -----------------------------------------------------


@pytest.fixture
def sample_tree(tmp_path):
    (tmp_path / "a.txt").write_text("hello world", encoding="utf-8")
    (tmp_path / "b.md").write_text("# Title\n\nSome markdown content here.", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "c.py").write_text("print('nested file')\n", encoding="utf-8")
    # things that must be skipped
    (tmp_path / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 50)
    nm = tmp_path / "node_modules"
    nm.mkdir()
    (nm / "junk.js").write_text("// should be ignored", encoding="utf-8")
    return tmp_path


def test_scan_sums_across_files(sample_tree):
    result = scan(sample_tree, model="gpt-4o")
    assert result.file_count == 3  # a.txt, b.md, sub/c.py
    assert result.total_tokens > 0
    # png and node_modules excluded
    paths = {f.path for f in result.files}
    assert not any("image.png" in p for p in paths)
    assert not any("node_modules" in p for p in paths)


def test_scan_include_filter(sample_tree):
    result = scan(sample_tree, model="gpt-4o", include=["*.py"])
    assert result.file_count == 1
    assert result.files[0].path.endswith("c.py")


def test_scan_exclude_filter(sample_tree):
    result = scan(sample_tree, model="gpt-4o", exclude=["*.md"])
    paths = {f.path for f in result.files}
    assert not any(p.endswith(".md") for p in paths)
    assert result.file_count == 2


def test_scan_single_file(sample_tree):
    f = sample_tree / "a.txt"
    result = scan(f, model="gpt-4o")
    assert result.file_count == 1
    assert result.total_tokens == count("hello world", model="gpt-4o")


def test_iter_files_prunes_excluded_dirs(sample_tree):
    files = list(iter_files(sample_tree))
    assert all("node_modules" not in p.as_posix() for p in files)


def test_expand_glob(sample_tree):
    pattern = str(sample_tree / "**" / "*.py")
    matches = expand_glob(pattern)
    assert len(matches) == 1
    assert matches[0].name == "c.py"


def test_scan_total_matches_manual_sum(sample_tree):
    result = scan(sample_tree, model="gpt-4o")
    manual = (
        count("hello world", model="gpt-4o")
        + count("# Title\n\nSome markdown content here.", model="gpt-4o")
        + count("print('nested file')\n", model="gpt-4o")
    )
    assert result.total_tokens == manual


# --- security regression tests ----------------------------------------------


def test_scan_skips_binary_file_without_extension(tmp_path):
    """M1: a binary file with an unrecognized extension must be skipped, not counted."""
    (tmp_path / "good.txt").write_text("hello world", encoding="utf-8")
    # No recognized binary extension; detection must be content-based (NUL byte).
    (tmp_path / "mystery").write_bytes(b"\x00\x01\x02\xff\xfe" * 1000)

    result = scan(tmp_path, model="gpt-4o")
    paths = {f.path for f in result.files}
    assert not any(p.endswith("mystery") for p in paths)
    assert any("mystery" in s for s in result.skipped)
    # Only the real text file is counted.
    assert result.file_count == 1


def test_scan_skips_symlinked_file(tmp_path):
    """H1: symlinks must not be followed (no out-of-tree arbitrary read)."""
    if not _can_symlink(tmp_path):
        pytest.skip("symlinks not creatable on this platform/process")

    # Secret lives OUTSIDE the scanned tree.
    secret_dir = tmp_path / "secret_area"
    secret_dir.mkdir()
    secret = secret_dir / "secret.txt"
    secret.write_text("SUPER SECRET CONTENT " * 50, encoding="utf-8")

    scan_dir = tmp_path / "scan_root"
    scan_dir.mkdir()
    (scan_dir / "normal.txt").write_text("normal content", encoding="utf-8")
    os.symlink(secret, scan_dir / "leak.txt")

    result = scan(scan_dir, model="gpt-4o")
    paths = {f.path for f in result.files}
    assert not any("leak.txt" in p for p in paths)
    assert result.file_count == 1


def test_scan_does_not_descend_symlinked_dir(tmp_path):
    """H1: symlinked directories must not be descended into."""
    if not _can_symlink(tmp_path):
        pytest.skip("symlinks not creatable on this platform/process")

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret " * 100, encoding="utf-8")

    scan_dir = tmp_path / "scan_root"
    scan_dir.mkdir()
    (scan_dir / "normal.txt").write_text("normal content", encoding="utf-8")
    os.symlink(outside, scan_dir / "linkdir", target_is_directory=True)

    result = scan(scan_dir, model="gpt-4o")
    paths = {f.path for f in result.files}
    assert not any("secret.txt" in p for p in paths)
    assert result.file_count == 1


def test_scan_single_symlinked_file_is_skipped(tmp_path):
    """H1: pointing scan directly at a symlink yields nothing read."""
    if not _can_symlink(tmp_path):
        pytest.skip("symlinks not creatable on this platform/process")

    real = tmp_path / "real.txt"
    real.write_text("payload " * 20, encoding="utf-8")
    link = tmp_path / "link.txt"
    os.symlink(real, link)

    result = scan(link, model="gpt-4o")
    assert result.file_count == 0


def test_scan_directly_targeted_symlinked_dir_is_skipped(tmp_path):
    """H1 (final review): pointing scan directly at a symlinked *directory* must read nothing.

    ``os.walk(followlinks=False)`` only governs descent into *descendant* dirs, so a
    symlinked directory passed as the scan root was previously walked, re-enabling the
    out-of-tree read primitive. The root itself must be rejected when it is a symlink.
    """
    if not _can_symlink(tmp_path):
        pytest.skip("symlinks not creatable on this platform/process")

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret " * 100, encoding="utf-8")

    link_root = tmp_path / "link_root"
    os.symlink(outside, link_root, target_is_directory=True)

    result = scan(link_root, model="gpt-4o")
    assert result.file_count == 0
    paths = {f.path for f in result.files}
    assert not any("secret.txt" in p for p in paths)


def test_iter_files_skips_symlinked_root_dir_mocked(tmp_path, monkeypatch):
    """H1 (final review): symlinked-root skip is exercised on every platform.

    Real symlinks cannot be created on Windows CI without privilege, so we simulate a
    symlinked root via ``Path.is_symlink`` to guarantee the guard is covered everywhere.
    """
    from pathlib import Path

    link_root = tmp_path / "link_root"
    link_root.mkdir()
    (link_root / "inside.txt").write_text("would-be out-of-tree content " * 20, encoding="utf-8")

    real_islink = Path.is_symlink

    def fake_islink(self):
        return self.name == "link_root" or real_islink(self)

    monkeypatch.setattr(Path, "is_symlink", fake_islink)
    assert list(iter_files(link_root)) == []
    assert scan(link_root, model="gpt-4o").file_count == 0


def test_expand_glob_skips_symlinks(tmp_path):
    """H1: globbing must not return symlinked files."""
    if not _can_symlink(tmp_path):
        pytest.skip("symlinks not creatable on this platform/process")

    real = tmp_path / "real.py"
    real.write_text("print('hi')\n", encoding="utf-8")
    os.symlink(real, tmp_path / "link.py")

    matches = expand_glob(str(tmp_path / "*.py"))
    names = {p.name for p in matches}
    assert "real.py" in names
    assert "link.py" not in names
