"""Tests for the core count/cost/estimate and directory-scanning logic."""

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
