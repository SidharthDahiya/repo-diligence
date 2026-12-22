"""Shared mocked fixtures and payload factories for repo-diligence unit tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from repo_diligence.github_client import RawRepoData
from repo_diligence.models import RateLimitSnapshot, TruncationWarning

FIXED_NOW = datetime(2026, 12, 22, 12, 0, 0, tzinfo=UTC)


def iso_ago(days: float = 0.0, hours: float = 0.0) -> str:
    dt = FIXED_NOW - timedelta(days=days, hours=hours)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_commit(
    login: str,
    days_ago: float,
    *,
    user_type: str = "User",
    email: str | None = None,
) -> dict[str, Any]:
    ts = iso_ago(days=days_ago)
    return {
        "sha": f"sha-{login}-{days_ago}",
        "author": {"login": login, "type": user_type} if login else None,
        "commit": {
            "author": {
                "name": login or "Unknown",
                "email": email or f"{login or 'unknown'}@example.com",
                "date": ts,
            },
            "committer": {"date": ts},
        },
    }


def make_pr(
    number: int,
    login: str,
    *,
    state: str = "closed",
    merged: bool = True,
    created_days_ago: float = 10.0,
    merge_hours: float = 12.0,
    author_association: str = "MEMBER",
    user_type: str = "User",
) -> dict[str, Any]:
    created_dt = FIXED_NOW - timedelta(days=created_days_ago)
    merged_dt = created_dt + timedelta(hours=merge_hours) if merged else None
    return {
        "number": number,
        "state": state,
        "created_at": created_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "merged_at": merged_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if merged_dt else None,
        "user": {"login": login, "type": user_type},
        "author_association": author_association,
    }


def make_issue(
    number: int,
    title: str,
    *,
    state: str = "open",
    comments: int = 5,
    reactions: int = 4,
    labels: list[str] | None = None,
    created_days_ago: float = 12.0,
    close_hours: float | None = None,
    is_pr: bool = False,
    body: str = "Steps to reproduce production issue.",
    repo_full_name: str = "acme/engine",
) -> dict[str, Any]:
    created_dt = FIXED_NOW - timedelta(days=created_days_ago)
    closed_dt = (
        created_dt + timedelta(hours=close_hours)
        if state == "closed" and close_hours is not None
        else None
    )
    payload: dict[str, Any] = {
        "number": number,
        "title": title,
        "html_url": f"https://github.com/{repo_full_name}/issues/{number}",
        "state": state,
        "comments": comments,
        "reactions": {"total_count": reactions},
        "labels": [{"name": lbl} for lbl in (labels or [])],
        "created_at": created_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at": iso_ago(days=1.0),
        "closed_at": closed_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if closed_dt else None,
        "body": body,
    }
    if is_pr:
        payload["pull_request"] = {"url": f"https://api.github.com/repos/{repo_full_name}/pulls/{number}"}
    return payload


@pytest.fixture
def sample_raw_repo_data() -> RawRepoData:
    """Realistic mocked RawRepoData representing an active Enterprise AI infra repo."""
    commits = [
        # 10 commits by alice, 5 by bob, 3 by carol, 2 by dave, 2 by dependabot[bot]
        *[make_commit("alice", d) for d in [1, 3, 5, 8, 12, 18, 25, 40, 55, 70]],
        *[make_commit("bob", d) for d in [2, 9, 20, 45, 65]],
        *[make_commit("carol", d) for d in [4, 15, 50]],
        *[make_commit("dave", d) for d in [6, 35]],
        make_commit("dependabot[bot]", 7, user_type="Bot"),
        make_commit("renovate[bot]", 14, user_type="Bot"),
    ]
    pulls = [
        make_pr(101, "alice", merged=True, merge_hours=6.0, author_association="MEMBER"),
        make_pr(102, "bob", merged=True, merge_hours=24.0, author_association="MEMBER"),
        make_pr(103, "ext_dev1", merged=True, merge_hours=48.0, author_association="CONTRIBUTOR"),
        make_pr(
            104,
            "ext_dev2",
            state="closed",
            merged=False,
            author_association="FIRST_TIME_CONTRIBUTOR",
        ),
        make_pr(105, "ext_dev3", state="open", merged=False, author_association="NONE"),
        make_pr(
            106,
            "dependabot[bot]",
            merged=True,
            merge_hours=1.0,
            user_type="Bot",
            author_association="NONE",
        ),
    ]
    issues = [
        make_issue(
            1,
            "Worker OOM crash under concurrent ClickHouse flush",
            state="open",
            comments=18,
            reactions=14,
            labels=["bug", "production"],
        ),
        make_issue(
            2,
            "Add dark mode icon",
            state="open",
            comments=20,
            reactions=10,
            labels=["enhancement"],
        ),
        make_issue(
            3,
            "Deadlock on Redis queue reconnect",
            state="open",
            comments=9,
            reactions=11,
            labels=["bug", "reliability"],
        ),
        make_issue(
            4,
            "Timeout error on OTLP trace ingest",
            state="open",
            comments=6,
            reactions=5,
            labels=["performance"],
        ),
        make_issue(
            5,
            "Resolved auth bug",
            state="closed",
            comments=4,
            reactions=2,
            labels=["bug"],
            close_hours=10.0,
        ),
        make_issue(
            6,
            "Resolved schema migration bug",
            state="closed",
            comments=3,
            reactions=1,
            labels=["bug"],
            close_hours=30.0,
        ),
        # PR masquerading in GitHub's /issues endpoint — must be filtered out!
        make_issue(101, "PR #101 in issues list", state="closed", is_pr=True, close_hours=6.0),
    ]
    releases = [
        {"tag_name": "v1.4.0", "draft": False, "published_at": iso_ago(days=5)},
        {"tag_name": "v1.3.0", "draft": False, "published_at": iso_ago(days=20)},
        {"tag_name": "v1.2.0", "draft": False, "published_at": iso_ago(days=40)},
        {"tag_name": "v1.1.0", "draft": False, "published_at": iso_ago(days=120)},
        {"tag_name": "v1.5.0-draft", "draft": True, "published_at": iso_ago(days=1)},
    ]
    pyproject = """
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "acme-engine"
dependencies = [
    "opentelemetry-sdk>=1.25.0",
    "clickhouse-connect>=0.7.0",
    "redis>=5.0.0",
    "openai>=1.40.0",
]
"""
    dockerfile = """
FROM python:3.12-slim AS builder
RUN pip install uv
FROM python:3.12-slim
CMD ["python", "-m", "acme"]
"""
    return RawRepoData(
        repo_payload={
            "name": "engine",
            "full_name": "acme/engine",
            "owner": {"login": "acme"},
            "html_url": "https://github.com/acme/engine",
            "description": "High-throughput LLM observability & evaluation runtime.",
            "homepage": "https://acme.dev",
            "license": {"spdx_id": "MIT", "name": "MIT License"},
            "default_branch": "main",
            "created_at": iso_ago(days=400),
            "pushed_at": iso_ago(days=1),
            "stargazers_count": 3200,
            "forks_count": 280,
            "open_issues_count": 42,
            "size": 9500,
            "archived": False,
            "fork": False,
            "topics": ["llm", "observability", "opentelemetry"],
        },
        languages={"Python": 850_000, "Rust": 250_000, "TypeScript": 100_000},
        tree_paths=[
            "README.md",
            "pyproject.toml",
            "Dockerfile",
            "docker-compose.yml",
            ".github/workflows/ci.yml",
            "crates/core/Cargo.toml",
            "tests/test_engine.py",
            "benchmarks/bench_ingest.py",
            "src/acme/runtime.py",
        ],
        top_level_entries=[
            ".github",
            "Dockerfile",
            "README.md",
            "benchmarks",
            "crates",
            "docker-compose.yml",
            "pyproject.toml",
            "src",
            "tests",
        ],
        commits_90d=commits,
        pulls=pulls,
        issues=issues,
        open_high_engagement_issues=issues[:4],
        releases=releases,
        tags=[],
        manifests={
            "pyproject.toml": pyproject,
            "Dockerfile": dockerfile,
            "docker-compose.yml": "services:\n  postgres:\n  clickhouse:\n  redis:\n",
        },
        readme_text="# Acme Engine\nEnterprise LLM observability & tracing runtime.\n",
        rate_limit=RateLimitSnapshot(authenticated=False, limit=60, remaining=48),
        truncation_warnings=[],
    )


def make_truncation_warning(endpoint: str = "commits_90d") -> TruncationWarning:
    return TruncationWarning(
        endpoint=endpoint,
        fetched_items=300,
        pages_fetched=3,
        max_pages=3,
        estimated_total_pages=11,
        reason="pagination_cap",
        message=(
            f"{endpoint}: pagination cap reached at 3/3 page(s) of ~11 total pages (300 items)."
        ),
    )
