"""End-to-end CLI tests using Typer's CliRunner."""

import json

import pytest
from typer.testing import CliRunner

from tokenmeter import __version__
from tokenmeter.cli import count_app, models_app

runner = CliRunner()

# A stable, wide terminal size is pinned session-wide in conftest.py so that
# rendered-table substring assertions below are deterministic on every platform.


def test_version():
    result = runner.invoke(count_app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_string_default_model():
    result = runner.invoke(count_app, ["hello world"])
    assert result.exit_code == 0
    assert "gpt-4o" in result.stdout
    assert "openai" in result.stdout


def test_quiet_prints_only_number():
    result = runner.invoke(count_app, ["hello world", "-q"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "2"


def test_json_output_is_valid():
    result = runner.invoke(count_app, ["hello world", "-m", "gpt-4o", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["input_chars"] == 11
    assert payload["results"][0]["model"] == "gpt-4o"
    assert payload["results"][0]["input_tokens"] == 2
    assert payload["results"][0]["is_estimate"] is False


def test_multiple_models():
    result = runner.invoke(count_app, ["hello world", "-m", "gpt-4o", "-m", "claude-opus-4-7"])
    assert result.exit_code == 0
    assert "gpt-4o" in result.stdout
    assert "claude-opus-4-7" in result.stdout


def test_compare_mode():
    result = runner.invoke(count_app, ["hello world", "--compare", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    names = {r["model"] for r in payload["results"]}
    assert "gpt-4o-mini" in names
    assert "claude-opus-4-7" in names
    assert "gemini-3-pro" in names


def test_output_tokens_projection_json():
    result = runner.invoke(count_app, ["hello world", "-m", "gpt-4o", "-o", "500", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    r = payload["results"][0]
    assert r["output_tokens"] == 500
    assert r["output_cost"] == pytest.approx(500 / 1_000_000 * 10.0)


def test_unknown_model_exits_2():
    result = runner.invoke(count_app, ["hi", "-m", "gpt-9000"])
    assert result.exit_code == 2


def test_negative_output_tokens_rejected():
    # M3: negative --output-tokens must error out, not produce negative cost.
    result = runner.invoke(count_app, ["hello world", "-m", "gpt-4o", "-o", "-500"])
    assert result.exit_code == 2


def test_no_cost_flag_omits_cost_columns():
    result = runner.invoke(count_app, ["hello world", "--no-cost"])
    assert result.exit_code == 0
    assert "Input $" not in result.stdout


def test_stdin_input():
    result = runner.invoke(count_app, ["-", "-q"], input="hello world")
    assert result.exit_code == 0
    assert result.stdout.strip() == "2"


# --- file / directory modes -------------------------------------------------


@pytest.fixture
def sample_dir(tmp_path):
    (tmp_path / "a.txt").write_text("hello world", encoding="utf-8")
    (tmp_path / "b.txt").write_text("another file with more words here", encoding="utf-8")
    return tmp_path


def test_single_file(sample_dir):
    f = sample_dir / "a.txt"
    result = runner.invoke(count_app, [str(f), "-q"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "2"


def test_directory_json(sample_dir):
    result = runner.invoke(count_app, [str(sample_dir), "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["file_count"] == 2
    assert payload["models"][0]["total_tokens"] > 0


def test_directory_quiet_total(sample_dir):
    result = runner.invoke(count_app, [str(sample_dir), "-q"])
    assert result.exit_code == 0
    total = int(result.stdout.strip())
    assert total > 0


def test_glob_no_match_exits_1(tmp_path):
    pattern = str(tmp_path / "*.nonexistent")
    result = runner.invoke(count_app, [pattern])
    assert result.exit_code == 1


def test_directory_table_renders_with_breakdown(sample_dir):
    # Multiple files -> per-file breakdown table + aggregate table render.
    result = runner.invoke(count_app, [str(sample_dir), "-m", "gpt-4o"])
    assert result.exit_code == 0
    assert "Per-file tokens" in result.stdout
    assert "a.txt" in result.stdout
    assert "tokenmeter" in result.stdout


def test_directory_multi_model_table(sample_dir):
    result = runner.invoke(count_app, [str(sample_dir), "-m", "gpt-4o", "-m", "claude-opus-4-7"])
    assert result.exit_code == 0
    assert "openai" in result.stdout
    assert "anthropic" in result.stdout


def test_directory_unknown_model_exits_2(sample_dir):
    result = runner.invoke(count_app, [str(sample_dir), "-m", "bogus-model"])
    assert result.exit_code == 2


def test_directory_include_filter_json(sample_dir):
    result = runner.invoke(count_app, [str(sample_dir), "--include", "a.txt", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["file_count"] == 1


def test_string_table_renders():
    # Exercise the rich table rendering path for plain string input.
    result = runner.invoke(count_app, ["hello world", "-m", "gpt-4o", "-o", "100"])
    assert result.exit_code == 0
    assert "Total $" in result.stdout
    assert "gpt-4o" in result.stdout


# --- models subcommand ------------------------------------------------------


def test_models_table():
    result = runner.invoke(models_app, [])
    assert result.exit_code == 0
    assert "gpt-4o" in result.stdout
    assert "anthropic" in result.stdout


def test_models_json():
    result = runner.invoke(models_app, ["--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert "pricing_last_updated" in payload
    assert len(payload["models"]) > 20


def test_models_provider_filter():
    result = runner.invoke(models_app, ["-p", "google", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert all(m["provider"] == "google" for m in payload["models"])


def test_models_bad_provider_exits_2():
    result = runner.invoke(models_app, ["-p", "acme"])
    assert result.exit_code == 2
