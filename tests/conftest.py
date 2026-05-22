"""Shared pytest configuration.

Rich determines table width from the terminal. Under pytest the capture manager
forces a narrow width, which folds/truncates table cells and makes substring
assertions on rendered output flaky. To make rendered-output tests deterministic
on every platform, we pin the CLI consoles to a fixed, wide width for the test
session. This affects only the test process, not library behavior.
"""

from __future__ import annotations

import pytest

from tokenmeter import cli

_FIXED_WIDTH = 200


@pytest.fixture(autouse=True)
def _wide_console():
    """Pin the CLI Rich consoles to a wide, fixed width during each test."""
    prev_out = cli.out_console.width
    prev_err = cli.err_console.width
    cli.out_console.width = _FIXED_WIDTH
    cli.err_console.width = _FIXED_WIDTH
    try:
        yield
    finally:
        cli.out_console.width = prev_out
        cli.err_console.width = prev_err
