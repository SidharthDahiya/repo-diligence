"""Tests for GitHubClient pagination, truncation warnings, retries, and URL parsing."""

from __future__ import annotations

import httpx
import pytest
import respx

from repo_diligence.github_client import (
    GITHUB_API_BASE,
    GitHubClient,
    RateLimitError,
    RepoNotFoundError,
    extract_page_number,
    parse_link_header,
    parse_repo_spec,
)


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("langfuse/langfuse", ("langfuse", "langfuse")),
        ("https://github.com/pydantic/pydantic-ai", ("pydantic", "pydantic-ai")),
        ("https://github.com/pydantic/pydantic-ai.git", ("pydantic", "pydantic-ai")),
        ("github.com/SidharthDahiya/repo-diligence/", ("SidharthDahiya", "repo-diligence")),
        ("https://github.com/owner/repo/tree/main/src", ("owner", "repo")),
    ],
)
def test_parse_repo_spec_valid(spec: str, expected: tuple[str, str]) -> None:
    assert parse_repo_spec(spec) == expected


@pytest.mark.parametrize("bad_spec", ["", "only-one-part", "https://gitlab.com/a/b", "a/b c"])
def test_parse_repo_spec_invalid(bad_spec: str) -> None:
    with pytest.raises(ValueError):
        parse_repo_spec(bad_spec)


def test_parse_link_header_and_extract_page() -> None:
    hdr = (
        '<https://api.github.com/repos/a/b/commits?per_page=100&page=2>; rel="next", '
        '<https://api.github.com/repos/a/b/commits?per_page=100&page=14>; rel="last"'
    )
    links = parse_link_header(hdr)
    assert links["next"].endswith("page=2")
    assert extract_page_number(links["last"]) == 14


@respx.mock
def test_pagination_emits_explicit_truncation_warning() -> None:
    page1_url = f"{GITHUB_API_BASE}/repos/acme/engine/commits?per_page=2"
    page2_url = f"{GITHUB_API_BASE}/repos/acme/engine/commits?per_page=2&page=2"
    page3_url = f"{GITHUB_API_BASE}/repos/acme/engine/commits?per_page=2&page=3"
    page9_url = f"{GITHUB_API_BASE}/repos/acme/engine/commits?per_page=2&page=9"

    respx.get(url__eq=page1_url).mock(
        return_value=httpx.Response(
            200,
            json=[{"sha": "1"}, {"sha": "2"}],
            headers={
                "Link": f'<{page2_url}>; rel="next", <{page9_url}>; rel="last"',
                "X-RateLimit-Limit": "60",
                "X-RateLimit-Remaining": "58",
            },
        )
    )
    respx.get(url__eq=page2_url).mock(
        return_value=httpx.Response(
            200,
            json=[{"sha": "3"}, {"sha": "4"}],
            headers={
                "Link": f'<{page3_url}>; rel="next", <{page9_url}>; rel="last"',
                "X-RateLimit-Limit": "60",
                "X-RateLimit-Remaining": "57",
            },
        )
    )

    with GitHubClient(token="", sleep_fn=lambda _: None) as client:
        items, warning = client.get_paginated(
            "/repos/acme/engine/commits",
            endpoint_name="commits_90d",
            params={"per_page": 2},
            max_pages=2,
        )

    assert len(items) == 4
    assert warning is not None
    assert warning.endpoint == "commits_90d"
    assert warning.reason == "pagination_cap"
    assert warning.pages_fetched == 2
    assert warning.max_pages == 2
    assert warning.estimated_total_pages == 9
    assert "lower bound" in warning.message.lower()


@respx.mock
def test_git_tree_truncated_emits_explicit_warning() -> None:
    base = f"{GITHUB_API_BASE}/repos/acme/monorepo"
    hdrs = {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "55"}
    respx.get(base).mock(
        return_value=httpx.Response(
            200,
            json={
                "name": "monorepo",
                "full_name": "acme/monorepo",
                "owner": {"login": "acme"},
                "default_branch": "main",
                "created_at": "2024-01-01T00:00:00Z",
                "stargazers_count": 500,
                "forks_count": 50,
                "open_issues_count": 10,
                "size": 9000,
            },
            headers=hdrs,
        )
    )
    respx.get(f"{base}/languages").mock(
        return_value=httpx.Response(200, json={"TypeScript": 500_000}, headers=hdrs)
    )
    respx.get(f"{base}/git/trees/main").mock(
        return_value=httpx.Response(
            200,
            json={"truncated": True, "tree": [{"path": "package.json"}, {"path": "README.md"}]},
            headers=hdrs,
        )
    )
    respx.get(f"{base}/commits").mock(return_value=httpx.Response(200, json=[], headers=hdrs))
    respx.get(f"{base}/pulls").mock(return_value=httpx.Response(200, json=[], headers=hdrs))
    respx.get(f"{base}/issues").mock(return_value=httpx.Response(200, json=[], headers=hdrs))
    respx.get(f"{base}/releases").mock(return_value=httpx.Response(200, json=[], headers=hdrs))
    respx.get(f"{base}/tags").mock(return_value=httpx.Response(200, json=[], headers=hdrs))
    respx.get("https://raw.githubusercontent.com/acme/monorepo/main/package.json").mock(
        return_value=httpx.Response(200, text='{"dependencies": {}}')
    )
    respx.get("https://raw.githubusercontent.com/acme/monorepo/main/README.md").mock(
        return_value=httpx.Response(200, text="# Monorepo")
    )

    with GitHubClient(token="", sleep_fn=lambda _: None) as client:
        raw = client.collect_repo_data("acme", "monorepo", max_pages=1)

    assert any(
        w.endpoint == "git_tree" and w.reason == "git_tree_truncated"
        for w in raw.truncation_warnings
    )


@respx.mock
def test_retry_backoff_recovers_from_503() -> None:
    url = f"{GITHUB_API_BASE}/repos/acme/engine"
    route = respx.get(url).mock(
        side_effect=[
            httpx.Response(503, json={"message": "Service Unavailable"}),
            httpx.Response(200, json={"full_name": "acme/engine"}),
        ]
    )
    sleeps: list[float] = []
    with GitHubClient(token="", sleep_fn=sleeps.append, backoff_base=0.5) as client:
        data = client.get_json("/repos/acme/engine")

    assert data["full_name"] == "acme/engine"
    assert route.call_count == 2
    assert sleeps == [0.5]


@respx.mock
def test_primary_rate_limit_fails_fast_with_hint() -> None:
    url = f"{GITHUB_API_BASE}/repos/acme/engine"
    respx.get(url).mock(
        return_value=httpx.Response(
            403,
            json={"message": "API rate limit exceeded"},
            headers={
                "X-RateLimit-Limit": "60",
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": "1797944922",
            },
        )
    )
    with (
        GitHubClient(token="", sleep_fn=lambda _: None) as client,
        pytest.raises(RateLimitError) as exc_info,
    ):
        client.get_json("/repos/acme/engine")

    assert "GITHUB_TOKEN" in str(exc_info.value)


@respx.mock
def test_404_raises_repo_not_found() -> None:
    url = f"{GITHUB_API_BASE}/repos/acme/missing"
    respx.get(url).mock(return_value=httpx.Response(404, json={"message": "Not Found"}))

    with (
        GitHubClient(token="", sleep_fn=lambda _: None) as client,
        pytest.raises(RepoNotFoundError),
    ):
        client.get_json("/repos/acme/missing")
