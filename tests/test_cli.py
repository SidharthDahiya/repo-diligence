"""End-to-end Typer CLI tests with respx-mocked GitHub API endpoints."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import respx
from typer.testing import CliRunner

from repo_diligence.cli import app
from repo_diligence.github_client import GITHUB_API_BASE, GITHUB_RAW_BASE
from repo_diligence.models import ComparisonEvidence, EvidenceBundle
from tests.conftest import iso_ago, make_commit, make_issue, make_pr

runner = CliRunner()


def _mock_repo_endpoints(owner: str, repo: str, *, stars: int = 2400) -> None:
    full = f"{owner}/{repo}"
    base = f"{GITHUB_API_BASE}/repos/{full}"
    hdrs = {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "50"}

    respx.get(base).mock(
        return_value=httpx.Response(
            200,
            json={
                "name": repo,
                "full_name": full,
                "owner": {"login": owner},
                "html_url": f"https://github.com/{full}",
                "description": f"{repo} enterprise runtime",
                "license": {"spdx_id": "Apache-2.0"},
                "default_branch": "main",
                "created_at": iso_ago(days=300),
                "pushed_at": iso_ago(days=1),
                "stargazers_count": stars,
                "forks_count": 210,
                "open_issues_count": 15,
                "size": 4500,
                "archived": False,
                "fork": False,
                "topics": ["ai", "agents"],
            },
            headers=hdrs,
        )
    )
    respx.get(f"{base}/languages").mock(
        return_value=httpx.Response(200, json={"Python": 420_000, "Rust": 120_000}, headers=hdrs)
    )
    respx.get(f"{base}/git/trees/main").mock(
        return_value=httpx.Response(
            200,
            json={
                "truncated": False,
                "tree": [
                    {"path": "README.md"},
                    {"path": "pyproject.toml"},
                    {"path": "Dockerfile"},
                    {"path": ".github/workflows/ci.yml"},
                    {"path": "tests/test_core.py"},
                ],
            },
            headers=hdrs,
        )
    )
    respx.get(f"{base}/commits").mock(
        return_value=httpx.Response(
            200,
            json=[
                make_commit("alice", 2),
                make_commit("bob", 10),
                make_commit("carol", 20),
                make_commit("alice", 45),
            ],
            headers=hdrs,
        )
    )
    respx.get(f"{base}/pulls").mock(
        return_value=httpx.Response(
            200,
            json=[
                make_pr(10, "alice", merged=True, merge_hours=5.0, author_association="MEMBER"),
                make_pr(11, "ext", merged=True, merge_hours=15.0, author_association="CONTRIBUTOR"),
            ],
            headers=hdrs,
        )
    )
    respx.get(f"{base}/issues").mock(
        return_value=httpx.Response(
            200,
            json=[
                make_issue(
                    7,
                    "Memory leak under parallel streaming",
                    state="open",
                    comments=12,
                    reactions=9,
                    labels=["bug"],
                    repo_full_name=full,
                ),
                make_issue(
                    8,
                    "Fixed timeout race",
                    state="closed",
                    close_hours=8.0,
                    labels=["bug"],
                    repo_full_name=full,
                ),
            ],
            headers=hdrs,
        )
    )
    respx.get(f"{base}/releases").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"tag_name": "v0.9.0", "draft": False, "published_at": iso_ago(days=4)},
                {"tag_name": "v0.8.0", "draft": False, "published_at": iso_ago(days=25)},
            ],
            headers=hdrs,
        )
    )
    respx.get(f"{GITHUB_RAW_BASE}/{full}/main/pyproject.toml").mock(
        return_value=httpx.Response(
            200,
            text=(
                '[project]\nname = "demo"\n'
                'dependencies = ["opentelemetry-api>=1.25", "openai>=1.0"]\n'
            ),
        )
    )
    respx.get(f"{GITHUB_RAW_BASE}/{full}/main/Dockerfile").mock(
        return_value=httpx.Response(200, text="FROM python:3.12-slim\n")
    )
    respx.get(f"{GITHUB_RAW_BASE}/{full}/main/README.md").mock(
        return_value=httpx.Response(200, text=f"# {repo}\nProduction AI infrastructure.\n")
    )


@respx.mock
def test_cli_analyze_no_llm_writes_markdown_and_evidence_json(tmp_path: Path) -> None:
    _mock_repo_endpoints("acme", "engine")
    out_md = tmp_path / "brief.md"
    out_json = tmp_path / "evidence.json"

    result = runner.invoke(
        app,
        ["analyze", "acme/engine", "--no-llm", "--out", str(out_md), "--json", str(out_json)],
    )

    assert result.exit_code == 0, result.output
    assert out_md.exists()
    assert out_json.exists()

    bundle = EvidenceBundle.model_validate_json(out_json.read_text(encoding="utf-8"))
    assert bundle.repo.full_name == "acme/engine"
    assert bundle.bus_factor.active_contributors_90d == 3

    md_text = out_md.read_text(encoding="utf-8")
    assert "# Technical Diligence Brief: `acme/engine`" in md_text
    assert "https://github.com/acme/engine/issues/7" in md_text


@respx.mock
def test_cli_compare_no_llm(tmp_path: Path) -> None:
    _mock_repo_endpoints("acme", "alpha", stars=4200)
    _mock_repo_endpoints("acme", "beta", stars=1900)
    out_md = tmp_path / "compare.md"
    out_json = tmp_path / "compare.json"

    result = runner.invoke(
        app,
        [
            "compare",
            "acme/alpha",
            "acme/beta",
            "--no-llm",
            "--out",
            str(out_md),
            "--json",
            str(out_json),
        ],
    )

    assert result.exit_code == 0, result.output
    assert out_md.exists()
    comp = ComparisonEvidence.model_validate(json.loads(out_json.read_text(encoding="utf-8")))
    assert comp.repo_a.repo.full_name == "acme/alpha"
    assert comp.repo_b.repo.full_name == "acme/beta"
    assert "`acme/alpha` vs. `acme/beta`" in out_md.read_text(encoding="utf-8")


def test_cli_version_flag() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "repo-diligence" in result.stdout
