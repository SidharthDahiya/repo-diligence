"""Strict Pydantic v2 schemas for Stage 1 evidence and Stage 2 grounded synthesis."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class TruncationWarning(BaseModel):
    """Explicit warning emitted whenever an API pagination cap or limit truncates data."""

    endpoint: str
    fetched_items: int = Field(ge=0)
    pages_fetched: int = Field(ge=0)
    max_pages: int | None = None
    estimated_total_pages: int | None = None
    reason: Literal[
        "pagination_cap",
        "git_tree_truncated",
        "rate_limited",
        "endpoint_error",
    ]
    message: str


class RateLimitSnapshot(BaseModel):
    """GitHub REST API rate-limit status observed during collection."""

    authenticated: bool
    limit: int | None = None
    remaining: int | None = None
    reset_at: datetime | None = None


class RepoMetadata(BaseModel):
    """Core repository metadata from GET /repos/{owner}/{repo}."""

    owner: str
    name: str
    full_name: str
    html_url: str
    description: str | None = None
    homepage: str | None = None
    license_spdx: str | None = None
    default_branch: str = "main"
    created_at: datetime
    pushed_at: datetime | None = None
    stars: int = Field(ge=0)
    forks: int = Field(ge=0)
    open_issues_count: int = Field(ge=0)
    size_kb: int = Field(ge=0)
    archived: bool = False
    is_fork: bool = False
    topics: list[str] = Field(default_factory=list)
    age_days: int = Field(ge=0)
    days_since_last_push: int | None = None


class VelocityMetrics(BaseModel):
    """Engineering velocity metrics computed strictly from GitHub REST responses."""

    commits_30d: int = Field(ge=0)
    commits_90d: int = Field(ge=0)
    commits_30d_truncated: bool = False
    commits_90d_truncated: bool = False
    oldest_commit_fetched_at: datetime | None = None
    observed_commit_span_days: float | None = None
    observed_commits_per_day: float | None = None
    commit_trend_ratio: float | None = Field(
        default=None,
        description="30d commit count divided by 90d monthly average (commits_90d / 3). "
        "None when commits_90d is truncated or zero.",
    )
    commit_trend_label: Literal[
        "accelerating",
        "steady",
        "decelerating",
        "dormant",
        "truncated_high_velocity",
        "insufficient_data",
    ] = "insufficient_data"

    releases_sampled: int = Field(ge=0, default=0)
    releases_90d: int = Field(ge=0, default=0)
    releases_365d: int = Field(ge=0, default=0)
    latest_release_tag: str | None = None
    latest_release_at: datetime | None = None
    median_days_between_releases: float | None = None
    uses_tags_fallback: bool = False

    prs_sampled: int = Field(ge=0, default=0)
    prs_merged: int = Field(ge=0, default=0)
    prs_closed_unmerged: int = Field(ge=0, default=0)
    prs_open: int = Field(ge=0, default=0)
    pr_merge_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    median_pr_merge_hours: float | None = None

    issues_sampled: int = Field(ge=0, default=0)
    issues_closed: int = Field(ge=0, default=0)
    issues_open: int = Field(ge=0, default=0)
    issue_close_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    median_issue_close_hours: float | None = None


class ContributorShare(BaseModel):
    """Commit share of an individual human contributor in the sampled window."""

    login: str
    commits: int = Field(ge=1)
    share: float = Field(ge=0.0, le=1.0)


class BusFactorMetrics(BaseModel):
    """Team concentration and external community contribution metrics."""

    human_commits_sampled: int = Field(ge=0, default=0)
    bot_commits_sampled: int = Field(ge=0, default=0)
    bot_commit_share: float = Field(ge=0.0, le=1.0, default=0.0)
    active_contributors_90d: int = Field(ge=0, default=0)
    active_contributors_is_lower_bound: bool = False
    top_1_contributor_share: float | None = Field(default=None, ge=0.0, le=1.0)
    top_2_contributor_share: float | None = Field(default=None, ge=0.0, le=1.0)
    bus_factor_50: int = Field(
        ge=0,
        default=0,
        description="Minimum number of top human contributors accounting for >=50% of commits.",
    )
    top_contributors: list[ContributorShare] = Field(default_factory=list)
    bus_factor_risk: Literal["critical", "high", "moderate", "healthy", "unknown"] = "unknown"

    human_prs_sampled: int = Field(ge=0, default=0)
    external_prs_sampled: int = Field(ge=0, default=0)
    external_pr_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    external_pr_merged_ratio: float | None = Field(default=None, ge=0.0, le=1.0)


class HypeSubstanceMetrics(BaseModel):
    """Ratios separating viral GitHub star hype from active engineering organizations."""

    stars: int = Field(ge=0)
    stars_per_active_contributor: float | None = None
    stars_per_active_contributor_is_upper_bound: bool = False
    stars_per_90d_commit: float | None = None
    stars_per_90d_commit_is_upper_bound: bool = False
    hype_signal: Literal[
        "engineering_heavy",
        "balanced",
        "hype_skewed",
        "dormant_viral",
        "early_stage",
    ] = "early_stage"
    rationale: str


class ManifestSummary(BaseModel):
    """Parsed dependency manifest extracted from the repository."""

    path: str
    kind: Literal[
        "pyproject",
        "requirements",
        "package_json",
        "cargo",
        "go_mod",
        "dockerfile",
        "docker_compose",
    ]
    dependencies: list[str] = Field(default_factory=list)
    dev_dependencies: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ArchitectureInspection(BaseModel):
    """Deterministic inspection distinguishing thin API wrappers from real infra/systems code."""

    classification: Literal[
        "deep_systems_infra",
        "substantial_application_platform",
        "framework_or_sdk",
        "thin_wrapper_risk",
        "indeterminate",
    ]
    substance_score: int = Field(ge=0, le=100)
    languages_pct: dict[str, float] = Field(default_factory=dict)
    total_language_bytes: int = Field(ge=0, default=0)
    systems_languages_pct: float = Field(ge=0.0, le=100.0, default=0.0)
    top_level_entries: list[str] = Field(default_factory=list)
    manifests_parsed: list[ManifestSummary] = Field(default_factory=list)
    llm_sdk_dependencies: list[str] = Field(default_factory=list)
    systems_infra_dependencies: list[str] = Field(default_factory=list)
    infra_artifacts: list[str] = Field(default_factory=list)
    has_tests: bool = False
    has_ci: bool = False
    has_docker: bool = False
    has_benchmarks_or_evals: bool = False
    is_monorepo: bool = False
    signals_for_real_infra: list[str] = Field(default_factory=list)
    signals_for_wrapper_risk: list[str] = Field(default_factory=list)


class FailureModeIssue(BaseModel):
    """High-engagement open bug/production-failure issue with exact GitHub citation URL."""

    number: int
    title: str
    html_url: str
    created_at: datetime
    updated_at: datetime
    comments: int = Field(ge=0)
    reactions_total: int = Field(ge=0)
    labels: list[str] = Field(default_factory=list)
    is_bug_labeled: bool = False
    priority_score: float = Field(ge=0.0)
    body_excerpt: str = ""


class EvidenceBundle(BaseModel):
    """Complete Stage 1 deterministic evidence artifact (`evidence.json`)."""

    schema_version: str = "1.0.0"
    collected_at: datetime
    repo: RepoMetadata
    rate_limit: RateLimitSnapshot
    truncation_warnings: list[TruncationWarning] = Field(default_factory=list)
    velocity: VelocityMetrics
    bus_factor: BusFactorMetrics
    hype_substance: HypeSubstanceMetrics
    architecture: ArchitectureInspection
    failure_modes: list[FailureModeIssue] = Field(default_factory=list)
    readme_excerpt: str = ""


class ComparisonEvidence(BaseModel):
    """Stage 1 deterministic evidence bundle for comparing two repositories."""

    schema_version: str = "1.0.0"
    collected_at: datetime
    repo_a: EvidenceBundle
    repo_b: EvidenceBundle


# ---------------------------------------------------------------------------
# Stage 2 — Structured Synthesis Schemas (shared by Gemini LLM & --no-llm)
# ---------------------------------------------------------------------------


class FailureTheme(BaseModel):
    """Synthesized production failure theme grounded in verified GitHub issue URLs."""

    theme: str
    impact: str
    cited_issue_urls: list[str] = Field(default_factory=list)


class InvestorSynthesis(BaseModel):
    """Structured Stage 2 synthesis for a single repository."""

    mode: Literal["gemini", "deterministic"] = "deterministic"
    model_name: str | None = None
    verdict_headline: str
    executive_verdict: str
    technical_moat_signals: list[str] = Field(default_factory=list)
    production_failure_themes: list[FailureTheme] = Field(default_factory=list)
    red_flags_and_verification_gates: list[str] = Field(default_factory=list)
    founder_questions: list[str] = Field(default_factory=list)
    citation_warnings: list[str] = Field(default_factory=list)


class ComparisonSynthesis(BaseModel):
    """Structured Stage 2 synthesis for a head-to-head repository comparison."""

    mode: Literal["gemini", "deterministic"] = "deterministic"
    model_name: str | None = None
    verdict_headline: str
    executive_verdict: str
    key_differentials: list[str] = Field(default_factory=list)
    red_flags_and_verification_gates: list[str] = Field(default_factory=list)
    comparative_founder_questions: list[str] = Field(default_factory=list)
    citation_warnings: list[str] = Field(default_factory=list)
