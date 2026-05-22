"""tokenmeter command-line interface (Typer + Rich).

Routing note: ``tokenmeter`` has a "default" action (count/cost the given input) plus a
``models`` subcommand. Mixing a Typer callback that takes positional args/options with a
subcommand group makes Click ambiguous about where options belong. To keep both
``tokenmeter "text" -m gpt-4o`` and ``tokenmeter models`` ergonomic, we use two separate
single-command Typer apps and dispatch between them in :func:`run`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

from . import __version__, _data
from .core import Estimate, expand_glob
from .core import estimate as estimate_fn
from .core import scan as scan_fn
from .models import UnknownModelError, get_model, list_models

# stderr console for human messages so stdout stays clean for --json / pipes.
err_console = Console(stderr=True)
out_console = Console()


# --- formatting helpers -----------------------------------------------------


def _fmt_cost(value: float) -> str:
    """Format a USD amount with adaptive precision."""
    if value == 0:
        return "$0.00"
    if value < 0.01:
        return f"${value:.6f}"
    if value < 1:
        return f"${value:.4f}"
    return f"${value:,.2f}"


def _fmt_int(n: int) -> str:
    return f"{n:,}"


# --- input resolution -------------------------------------------------------


def _resolve_input(input_arg: str | None):
    """Determine the input kind and value.

    Returns ``(kind, value)`` where kind is one of:
      "stdin" -> value is piped text (str)
      "dir"   -> value is a directory Path
      "file"  -> value is a file Path
      "glob"  -> value is the glob pattern (str)
      "text"  -> value is the literal string (str)
    """
    if input_arg is None or input_arg == "-":
        data = sys.stdin.read() if not sys.stdin.isatty() else ""
        return "stdin", data

    p = Path(input_arg)
    if any(ch in input_arg for ch in "*?[") and not p.exists():
        return "glob", input_arg
    if p.is_dir():
        return "dir", p
    if p.is_file():
        return "file", p
    return "text", input_arg


def _version_callback(value: bool) -> None:
    if value:
        out_console.print(f"tokenmeter {__version__}")
        raise typer.Exit()


# --- main "count" app -------------------------------------------------------

count_app = typer.Typer(
    add_completion=False,
    help="Estimate LLM token counts and $ cost for text, files, or directories.",
    rich_markup_mode="rich",
)


@count_app.command()
def count_cmd(
    input_arg: Optional[str] = typer.Argument(
        None,
        metavar="[INPUT]",
        help="A string, file, directory, glob, or '-' / omitted for stdin.",
    ),
    model: List[str] = typer.Option(
        ["gpt-4o"], "--model", "-m", help="Model name or alias (repeatable)."
    ),
    output_tokens: int = typer.Option(
        0, "--output-tokens", "-o", help="Projected output tokens for cost projection."
    ),
    compare: bool = typer.Option(
        False, "--compare", "-c", help="Price the input across many popular models."
    ),
    include: Optional[List[str]] = typer.Option(
        None, "--include", help="Glob(s) of files to include in directory mode."
    ),
    exclude: Optional[List[str]] = typer.Option(
        None, "--exclude", help="Glob(s) of files to exclude in directory mode."
    ),
    exact: bool = typer.Option(
        False,
        "--exact/--no-exact",
        help="Use provider APIs for exact counts (needs keys).",
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON instead of a table."),
    no_cost: bool = typer.Option(
        False, "--no-cost", help="Show token counts only (skip pricing columns)."
    ),
    quiet: bool = typer.Option(
        False, "--quiet", "-q", help="Print only the grand-total token count."
    ),
    _version: Optional[bool] = typer.Option(
        None,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show version and exit.",
    ),
) -> None:
    """Count tokens and estimate cost for the given input."""
    if output_tokens < 0:
        err_console.print("[red]--output-tokens must be >= 0.[/red]")
        raise typer.Exit(2)

    models = list(_data.COMPARE_DEFAULTS) if compare else model

    kind, value = _resolve_input(input_arg)

    if kind in ("dir", "glob", "file"):
        _run_files(
            kind,
            value,
            models,
            include,
            exclude,
            exact,
            as_json,
            no_cost,
            quiet,
            output_tokens,
        )
    else:
        text = value  # str
        if kind == "stdin" and not text:
            err_console.print(
                "[yellow]No input provided.[/yellow] Pass a string, file, directory, "
                "or pipe text via stdin. See [bold]tokenmeter --help[/bold]."
            )
            raise typer.Exit(1)
        _run_text(text, models, output_tokens, exact, as_json, no_cost, quiet)


def _safe_estimate(text, m, output_tokens, exact) -> Estimate:
    try:
        return estimate_fn(text, model=m, output_tokens=output_tokens, exact=exact)
    except UnknownModelError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None


def _run_text(text, models, output_tokens, exact, as_json, no_cost, quiet) -> None:
    results = [_safe_estimate(text, m, output_tokens, exact) for m in models]

    if quiet:
        out_console.print(results[0].input_tokens)
        return

    if as_json:
        payload = {
            "input_chars": len(text),
            "output_tokens": output_tokens,
            "results": [r.as_dict() for r in results],
        }
        print(json.dumps(payload, indent=2))
        return

    _print_results_table(results, output_tokens, no_cost, header=f"{len(text):,} chars")


def _make_estimate(info, total_tokens, output_tokens) -> Estimate:
    return Estimate(
        model=info.name,
        provider=info.provider,
        input_tokens=total_tokens,
        output_tokens=output_tokens,
        input_cost=info.input_cost(total_tokens),
        output_cost=info.output_cost(output_tokens),
        is_estimate=info.count_method != "tiktoken",
        method=info.count_method,
    )


def _run_files(
    kind, value, models, include, exclude, exact, as_json, no_cost, quiet, output_tokens
) -> None:
    if kind == "glob":
        paths = expand_glob(value)
        if not paths:
            err_console.print(f"[yellow]No files matched glob:[/yellow] {value}")
            raise typer.Exit(1)
        targets = paths
    else:
        targets = [value]  # dir or single file Path

    # Scan once per model (token counts differ across providers/encodings).
    scans = {}
    for m in models:
        try:
            get_model(m)
        except UnknownModelError as exc:
            err_console.print(f"[red]{exc}[/red]")
            raise typer.Exit(2) from None
        agg_files, skipped = [], []
        for t in targets:
            sr = scan_fn(t, model=m, include=include, exclude=exclude, exact=exact)
            agg_files.extend(sr.files)
            skipped.extend(sr.skipped)
        scans[m] = (agg_files, skipped)

    primary_model = models[0]
    primary_files, primary_skipped = scans[primary_model]
    total_tokens_primary = sum(f.tokens for f in primary_files if f.error is None)

    if quiet:
        out_console.print(total_tokens_primary)
        return

    if as_json:
        models_payload = []
        for m in models:
            files, _ = scans[m]
            info = get_model(m)
            total = sum(f.tokens for f in files if f.error is None)
            models_payload.append(
                {
                    "model": info.name,
                    "provider": info.provider,
                    "total_tokens": total,
                    "output_tokens": output_tokens,
                    "input_cost": round(info.input_cost(total), 8),
                    "output_cost": round(info.output_cost(output_tokens), 8),
                    "total_cost": round(
                        info.input_cost(total) + info.output_cost(output_tokens), 8
                    ),
                    "is_estimate": info.count_method != "tiktoken",
                }
            )
        payload = {
            "file_count": sum(1 for f in primary_files if f.error is None),
            "skipped": primary_skipped,
            "files": [
                {"path": f.path, "tokens": f.tokens, "error": f.error} for f in primary_files
            ],
            "models": models_payload,
        }
        print(json.dumps(payload, indent=2))
        return

    _print_file_breakdown(primary_files, primary_model)

    results = []
    for m in models:
        files, _ = scans[m]
        total = sum(f.tokens for f in files if f.error is None)
        results.append(_make_estimate(get_model(m), total, output_tokens))

    n_files = sum(1 for f in primary_files if f.error is None)
    _print_results_table(results, output_tokens, no_cost, header=f"{n_files:,} files")

    if primary_skipped:
        err_console.print(
            f"[dim]Skipped {len(primary_skipped)} file(s) (binary/large/unreadable).[/dim]"
        )


# --- rich rendering ---------------------------------------------------------


def _print_file_breakdown(files, model_name) -> None:
    real = [f for f in files if f.error is None]
    if len(real) <= 1:
        return
    table = Table(
        title=f"Per-file tokens [dim]({model_name})[/dim]",
        title_justify="left",
        header_style="bold cyan",
    )
    table.add_column("File", overflow="fold", style="white")
    table.add_column("Tokens", justify="right", style="green")
    ranked = sorted(real, key=lambda f: f.tokens, reverse=True)
    shown = ranked[:25]
    for f in shown:
        table.add_row(f.path, _fmt_int(f.tokens))
    if len(ranked) > len(shown):
        remainder = sum(f.tokens for f in ranked[len(shown) :])
        table.add_row(
            Text(f"... {len(ranked) - len(shown)} more files", style="dim"),
            Text(_fmt_int(remainder), style="dim"),
        )
    out_console.print(table)


def _print_results_table(results, output_tokens, no_cost, header) -> None:
    show_output = output_tokens > 0
    any_estimate = any(r.is_estimate for r in results)

    table = Table(
        title=f"tokenmeter  [dim]input: {header}[/dim]",
        title_justify="left",
        header_style="bold cyan",
        expand=False,
    )
    table.add_column("Model", style="bold white")
    table.add_column("Provider", style="magenta")
    table.add_column("Tokens", justify="right", style="green")
    if not no_cost:
        table.add_column("Input $", justify="right", style="yellow")
        if show_output:
            table.add_column(
                f"Output $ ({_fmt_int(output_tokens)} tok)",
                justify="right",
                style="yellow",
            )
            table.add_column("Total $", justify="right", style="bold yellow")

    cheapest = None
    if not no_cost and len(results) > 1:
        cheapest = min(results, key=lambda r: r.total_cost)

    for r in results:
        tok = _fmt_int(r.input_tokens)
        if r.is_estimate:
            tok = f"~{tok}"
        model_label = r.model
        if cheapest is not None and r is cheapest:
            model_label = f"{r.model} [green](cheapest)[/green]"
        row = [model_label, r.provider, tok]
        if not no_cost:
            row.append(_fmt_cost(r.input_cost))
            if show_output:
                row.append(_fmt_cost(r.output_cost))
                row.append(_fmt_cost(r.total_cost))
        table.add_row(*row)

    out_console.print(table)
    if any_estimate:
        out_console.print(
            "[dim]~ = offline estimate (Anthropic/Google). Use --exact with an API "
            "key for official counts.[/dim]"
        )


# --- "models" app -----------------------------------------------------------

models_app = typer.Typer(add_completion=False, rich_markup_mode="rich")


@models_app.command()
def models_cmd(
    provider: Optional[str] = typer.Option(
        None, "--provider", "-p", help="Filter by provider (openai/anthropic/google)."
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON instead of a table."),
) -> None:
    """List supported models and their pricing."""
    try:
        items = list_models(provider=provider)
    except ValueError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None

    if as_json:
        payload = {
            "pricing_last_updated": _data.PRICING_LAST_UPDATED,
            "models": [
                {
                    "name": m.name,
                    "provider": m.provider,
                    "input_per_1m": m.input_per_1m,
                    "output_per_1m": m.output_per_1m,
                    "encoding": m.encoding,
                    "context_window": m.context_window,
                    "count_method": m.count_method,
                }
                for m in items
            ],
        }
        print(json.dumps(payload, indent=2))
        return

    table = Table(
        title=f"Supported models [dim](pricing as of {_data.PRICING_LAST_UPDATED}, "
        f"USD per 1M tokens)[/dim]",
        title_justify="left",
        header_style="bold cyan",
    )
    table.add_column("Model", style="bold white")
    table.add_column("Provider", style="magenta")
    table.add_column("Input $/1M", justify="right", style="yellow")
    table.add_column("Output $/1M", justify="right", style="yellow")
    table.add_column("Context", justify="right", style="green")
    table.add_column("Count", style="dim")

    for m in items:
        method = "exact" if m.count_method == "tiktoken" else "estimate"
        table.add_row(
            m.name,
            m.provider,
            f"${m.input_per_1m:g}",
            f"${m.output_per_1m:g}",
            _fmt_int(m.context_window),
            method,
        )
    out_console.print(table)
    out_console.print(
        "[dim]Prices are estimates; verify with the provider for billing-critical use.[/dim]"
    )


# --- dispatch ---------------------------------------------------------------


def _ensure_utf8_stdio() -> None:
    """Best-effort: switch stdout/stderr to UTF-8 so box-drawing/`~` render on Windows.

    Legacy Windows consoles default to cp1252, which cannot encode the table glyphs
    Rich emits. ``reconfigure`` is available on Python 3.7+ TextIO wrappers.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):  # pragma: no cover - exotic streams
                pass


def run(argv: list[str] | None = None) -> None:
    """Console-script entry point.

    Dispatches the ``models`` subcommand to its own app; everything else goes to the
    default count/cost app. This keeps option parsing unambiguous for both.
    """
    _ensure_utf8_stdio()
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "models":
        models_app(args[1:], standalone_mode=True)
    else:
        count_app(args, standalone_mode=True)


if __name__ == "__main__":  # pragma: no cover
    run()
