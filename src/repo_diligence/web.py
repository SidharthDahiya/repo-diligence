"""Thin FastAPI web layer on top of the exact Stage 1 + Stage 2 repo_diligence engine."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from repo_diligence import __version__
from repo_diligence.analyzer import build_evidence_bundle
from repo_diligence.github_client import (
    GitHubAPIError,
    GitHubClient,
    RateLimitError,
    RepoNotFoundError,
    parse_repo_spec,
)
from repo_diligence.models import (
    ComparisonEvidence,
    ComparisonSynthesis,
    EvidenceBundle,
    InvestorSynthesis,
)
from repo_diligence.renderer import render_comparison_report, render_single_report
from repo_diligence.synthesizer import (
    DEFAULT_GEMINI_MODEL,
    synthesize_comparison,
    synthesize_single,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


class AnalyzeRequest(BaseModel):
    """Payload for POST /api/analyze."""

    repo: str = Field(..., min_length=3, max_length=256)
    gemini_api_key: str | None = Field(default=None, max_length=256)
    max_pages: int = Field(default=3, ge=1, le=10)
    model: str = Field(default=DEFAULT_GEMINI_MODEL, max_length=128)


class CompareRequest(BaseModel):
    """Payload for POST /api/compare."""

    repo_a: str = Field(..., min_length=3, max_length=256)
    repo_b: str = Field(..., min_length=3, max_length=256)
    gemini_api_key: str | None = Field(default=None, max_length=256)
    max_pages: int = Field(default=3, ge=1, le=10)
    model: str = Field(default=DEFAULT_GEMINI_MODEL, max_length=128)


class SingleBriefResponse(BaseModel):
    """Unified Stage 1 + Stage 2 payload for a single-repository diligence brief."""

    kind: Literal["single"] = "single"
    evidence: EvidenceBundle
    synthesis: InvestorSynthesis
    markdown: str


class CompareBriefResponse(BaseModel):
    """Unified Stage 1 + Stage 2 payload for a comparative diligence brief."""

    kind: Literal["compare"] = "compare"
    comparison: ComparisonEvidence
    synthesis: ComparisonSynthesis
    markdown: str


class ExampleBriefItem(BaseModel):
    """Pre-computed example brief served instantaneously by GET /api/examples."""

    id: str
    label: str
    category: str
    tone: Literal["red", "green", "neutral"] = "neutral"
    kind: Literal["single", "compare"]
    payload: SingleBriefResponse | CompareBriefResponse


class ExamplesResponse(BaseModel):
    """Response envelope for GET /api/examples."""

    examples: list[ExampleBriefItem]


def resolve_examples_dir() -> Path:
    """Locate the `examples/` directory across local dev, installed editable, and Docker."""
    env_override = os.environ.get("REPO_DILIGENCE_EXAMPLES_DIR")
    if env_override:
        return Path(env_override)

    candidates = [
        Path.cwd() / "examples",
        Path(__file__).resolve().parents[2] / "examples",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


@lru_cache(maxsize=4)
def _load_examples_cached(bundles_dir_str: str) -> list[ExampleBriefItem]:
    bundles_dir = Path(bundles_dir_str)
    if not bundles_dir.is_dir():
        return []

    items: list[ExampleBriefItem] = []
    for path in sorted(bundles_dir.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            items.append(ExampleBriefItem.model_validate(raw))
        except Exception:
            continue
    return items


def clear_examples_cache() -> None:
    """Reset the in-memory examples cache (useful for tests or hot reloads)."""
    _load_examples_cached.cache_clear()


def _run_single_audit(req: AnalyzeRequest) -> SingleBriefResponse:
    now = datetime.now(tz=UTC)
    owner, repo = parse_repo_spec(req.repo)
    with GitHubClient() as client:
        raw = client.collect_repo_data(owner, repo, collected_at=now, max_pages=req.max_pages)
    evidence = build_evidence_bundle(raw, collected_at=now)

    # Public-host safety: live web queries run deterministic Stage 1+2 by default and ONLY
    # invoke Gemini when the visitor explicitly supplies a Bring-Your-Own-Key (`gemini_api_key`).
    user_key = (req.gemini_api_key or "").strip() or None
    synthesis = synthesize_single(
        evidence,
        use_llm=bool(user_key),
        model=req.model,
        api_key=user_key,
    )
    markdown = render_single_report(evidence, synthesis)
    return SingleBriefResponse(evidence=evidence, synthesis=synthesis, markdown=markdown)


def _run_compare_audit(req: CompareRequest) -> CompareBriefResponse:
    now = datetime.now(tz=UTC)
    owner_a, repo_a = parse_repo_spec(req.repo_a)
    owner_b, repo_b = parse_repo_spec(req.repo_b)
    with GitHubClient() as client:
        raw_a = client.collect_repo_data(owner_a, repo_a, collected_at=now, max_pages=req.max_pages)
        raw_b = client.collect_repo_data(owner_b, repo_b, collected_at=now, max_pages=req.max_pages)

    ev_a = build_evidence_bundle(raw_a, collected_at=now)
    ev_b = build_evidence_bundle(raw_b, collected_at=now)
    comparison = ComparisonEvidence(collected_at=now, repo_a=ev_a, repo_b=ev_b)

    user_key = (req.gemini_api_key or "").strip() or None
    synthesis = synthesize_comparison(
        comparison,
        use_llm=bool(user_key),
        model=req.model,
        api_key=user_key,
    )
    markdown = render_comparison_report(comparison, synthesis)
    return CompareBriefResponse(comparison=comparison, synthesis=synthesis, markdown=markdown)


def create_app() -> FastAPI:
    """Create and configure the thin FastAPI application."""
    application = FastAPI(
        title="Repo Diligence",
        description="Two-stage GitHub technical due diligence brief generator.",
        version=__version__,
    )

    @application.middleware("http")
    async def add_security_headers(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    if STATIC_DIR.is_dir():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @application.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        index_path = STATIC_DIR / "index.html"
        if not index_path.is_file():
            raise HTTPException(status_code=404, detail="Web UI assets not found.")
        return FileResponse(index_path)

    @application.get("/favicon.ico", include_in_schema=False)
    def serve_favicon() -> FileResponse:
        icon_path = STATIC_DIR / "favicon.svg"
        if not icon_path.is_file():
            raise HTTPException(status_code=404, detail="Favicon not found.")
        return FileResponse(icon_path, media_type="image/svg+xml")

    @application.get("/api/health")
    def api_health() -> dict[str, Any]:
        has_gh_token = bool(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
        return {
            "status": "ok",
            "version": __version__,
            "github_authenticated": has_gh_token,
            "default_model": DEFAULT_GEMINI_MODEL,
        }

    @application.get("/api/examples", response_model=ExamplesResponse)
    def api_examples() -> ExamplesResponse:
        bundles_dir = resolve_examples_dir() / "bundles"
        return ExamplesResponse(examples=_load_examples_cached(str(bundles_dir)))

    @application.post("/api/analyze", response_model=SingleBriefResponse)
    def api_analyze(req: AnalyzeRequest) -> SingleBriefResponse:
        try:
            return _run_single_audit(req)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RepoNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail=f"Repository not found or inaccessible on GitHub: {req.repo}",
            ) from exc
        except RateLimitError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except GitHubAPIError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @application.post("/api/compare", response_model=CompareBriefResponse)
    def api_compare(req: CompareRequest) -> CompareBriefResponse:
        try:
            return _run_compare_audit(req)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RepoNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail=f"One or both repositories were not found on GitHub: {exc}",
            ) from exc
        except RateLimitError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except GitHubAPIError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    return application


app = create_app()
