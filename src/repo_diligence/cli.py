"""Typer CLI entry point for `repo-diligence analyze` and `repo-diligence compare`."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import typer
from rich.console import Console

from repo_diligence import __version__
from repo_diligence.analyzer import build_evidence_bundle
from repo_diligence.github_client import (
    GitHubAPIError,
    GitHubClient,
    RateLimitError,
    RepoNotFoundError,
    parse_repo_spec,
)
from repo_diligence.models import ComparisonEvidence, EvidenceBundle
from repo_diligence.renderer import render_comparison_report, render_single_report
from repo_diligence.synthesizer import (
    DEFAULT_GEMINI_MODEL,
    synthesize_comparison,
    synthesize_single,
)

app = typer.Typer(
    name="repo-diligence",
    help=(
        "Two-stage GitHub technical due diligence CLI: deterministic API verification first, "
        "grounded LLM synthesis second."
    ),
    no_args_is_help=True,
    add_completion=False,
)

stderr_console = Console(stderr=True)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"repo-diligence {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="Show version and exit.",
    ),
) -> None:
    """Two-stage GitHub technical due diligence CLI."""


def _collect_single(
    client: GitHubClient,
    repo_spec: str,
    *,
    max_pages: int,
    collected_at: datetime,
) -> EvidenceBundle:
    owner, repo = parse_repo_spec(repo_spec)
    stderr_console.print(
        f"[cyan]Stage 1:[/cyan] Collecting GitHub telemetry for [bold]{owner}/{repo}[/bold]..."
    )
    raw = client.collect_repo_data(owner, repo, collected_at=collected_at, max_pages=max_pages)
    evidence = build_evidence_bundle(raw, collected_at=collected_at)
    if evidence.truncation_warnings:
        stderr_console.print(
            f"[yellow]Warning:[/yellow] {len(evidence.truncation_warnings)} truncation/"
            f"partial-data warning(s) surfaced for {owner}/{repo}."
        )
    return evidence


def _write_output(text: str, out_path: Path | None) -> None:
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        stderr_console.print(f"[green]Wrote brief:[/green] {out_path}")
    else:
        typer.echo(text)


@app.command()
def analyze(
    repo: str = typer.Argument(
        ...,
        help="Target GitHub repository (`owner/repo` or full GitHub URL).",
    ),
    out: Path | None = typer.Option(
        None,
        "--out",
        "-o",
        help="Output path for the 1-page Markdown brief (prints to stdout if omitted).",
    ),
    json_out: Path | None = typer.Option(
        None,
        "--json",
        help="Optional output path for the Stage 1 Pydantic `evidence.json` artifact.",
    ),
    no_llm: bool = typer.Option(
        False,
        "--no-llm",
        help="Skip Gemini Stage 2 synthesis and generate a deterministic Markdown brief.",
    ),
    max_pages: int = typer.Option(
        3,
        "--max-pages",
        min=1,
        max=20,
        help="Maximum pagination pages per list endpoint (100 items/page).",
    ),
    model: str = typer.Option(
        DEFAULT_GEMINI_MODEL,
        "--model",
        help="Gemini model used for Stage 2 synthesis when LLM mode is enabled.",
    ),
) -> None:
    """Analyze a single GitHub repository and produce a 1-page Technical Diligence Brief."""
    now = datetime.now(tz=UTC)
    try:
        with GitHubClient() as client:
            evidence = _collect_single(client, repo, max_pages=max_pages, collected_at=now)
    except (ValueError, RepoNotFoundError, RateLimitError, GitHubAPIError) as exc:
        stderr_console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(evidence.model_dump_json(indent=2) + "\n", encoding="utf-8")
        stderr_console.print(f"[green]Wrote evidence JSON:[/green] {json_out}")

    stage2_msg = (
        "deterministic Markdown brief (--no-llm)..." if no_llm else f"grounded brief ({model})..."
    )
    stderr_console.print(f"[cyan]Stage 2:[/cyan] Generating {stage2_msg}")
    synthesis = synthesize_single(evidence, use_llm=not no_llm, model=model)
    if synthesis.citation_warnings:
        for cw in synthesis.citation_warnings:
            stderr_console.print(f"[yellow]Notice:[/yellow] {cw}")

    markdown = render_single_report(evidence, synthesis)
    _write_output(markdown, out)


@app.command()
def compare(
    repo_a: str = typer.Argument(
        ...,
        help="First GitHub repository (`owner/repoA` or URL).",
    ),
    repo_b: str = typer.Argument(
        ...,
        help="Second GitHub repository (`owner/repoB` or URL).",
    ),
    out: Path | None = typer.Option(
        None,
        "--out",
        "-o",
        help="Output path for the comparative Markdown brief (prints to stdout if omitted).",
    ),
    json_out: Path | None = typer.Option(
        None,
        "--json",
        help="Optional output path for the Stage 1 `comparison.json` evidence bundle.",
    ),
    no_llm: bool = typer.Option(
        False,
        "--no-llm",
        help="Skip Gemini Stage 2 synthesis and generate a deterministic comparison brief.",
    ),
    max_pages: int = typer.Option(
        3,
        "--max-pages",
        min=1,
        max=20,
        help="Maximum pagination pages per list endpoint (100 items/page).",
    ),
    model: str = typer.Option(
        DEFAULT_GEMINI_MODEL,
        "--model",
        help="Gemini model used for Stage 2 synthesis when LLM mode is enabled.",
    ),
) -> None:
    """Compare two competing GitHub repositories head-to-head."""
    now = datetime.now(tz=UTC)
    try:
        with GitHubClient() as client:
            ev_a = _collect_single(client, repo_a, max_pages=max_pages, collected_at=now)
            ev_b = _collect_single(client, repo_b, max_pages=max_pages, collected_at=now)
    except (ValueError, RepoNotFoundError, RateLimitError, GitHubAPIError) as exc:
        stderr_console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    comparison = ComparisonEvidence(collected_at=now, repo_a=ev_a, repo_b=ev_b)

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(comparison.model_dump_json(indent=2) + "\n", encoding="utf-8")
        stderr_console.print(f"[green]Wrote comparison JSON:[/green] {json_out}")

    stderr_console.print(
        "[cyan]Stage 2:[/cyan] Generating comparative brief"
        + (" (--no-llm)..." if no_llm else f" ({model})...")
    )
    synthesis = synthesize_comparison(comparison, use_llm=not no_llm, model=model)
    if synthesis.citation_warnings:
        for cw in synthesis.citation_warnings:
            stderr_console.print(f"[yellow]Notice:[/yellow] {cw}")

    markdown = render_comparison_report(comparison, synthesis)
    _write_output(markdown, out)


@app.command()
def serve(
    host: str = typer.Option(
        "127.0.0.1",
        "--host",
        help="Host interface to bind the editorial web UI.",
    ),
    port: int = typer.Option(
        8000,
        "--port",
        "-p",
        min=1,
        max=65535,
        help="Port for the local FastAPI server.",
    ),
    reload: bool = typer.Option(
        False,
        "--reload",
        help="Enable auto-reload for local UI development.",
    ),
) -> None:
    """Launch the thin editorial web UI (`http://127.0.0.1:8000`)."""
    import uvicorn

    stderr_console.print(
        f"[cyan]Repo Diligence Web UI:[/cyan] Serving at [bold]http://{host}:{port}[/bold]"
    )
    uvicorn.run("repo_diligence.web:app", host=host, port=port, reload=reload)


if __name__ == "__main__":
    app()
