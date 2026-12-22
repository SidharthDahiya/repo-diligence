"""Resilient GitHub REST + raw file client with explicit pagination and truncation tracking."""

from __future__ import annotations

import base64
import os
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from repo_diligence.models import RateLimitSnapshot, TruncationWarning

GITHUB_API_BASE = "https://api.github.com"
GITHUB_RAW_BASE = "https://raw.githubusercontent.com"
USER_AGENT = "repo-diligence/0.1.0 (+https://github.com/SidharthDahiya/repo-diligence)"

_REPO_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_LINK_ITEM_RE = re.compile(r'<([^>]+)>;\s*rel="([^"]+)"')

_ROOT_MANIFEST_CANDIDATES = (
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
)

_SUBPACKAGE_MANIFEST_NAMES = {
    "pyproject.toml",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "Dockerfile",
}


class GitHubAPIError(RuntimeError):
    """Base error raised for fatal GitHub API failures."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RepoNotFoundError(GitHubAPIError):
    """Raised when a GitHub repository does not exist or is inaccessible."""


class RateLimitError(GitHubAPIError):
    """Raised when the GitHub REST API primary rate limit is exhausted."""

    def __init__(self, message: str, reset_at: datetime | None = None) -> None:
        super().__init__(message, status_code=403)
        self.reset_at = reset_at


@dataclass
class RawRepoData:
    """Raw Stage 1 API payloads collected prior to metric computation."""

    repo_payload: dict[str, Any]
    languages: dict[str, int]
    tree_paths: list[str]
    top_level_entries: list[str]
    commits_90d: list[dict[str, Any]]
    pulls: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    open_high_engagement_issues: list[dict[str, Any]]
    releases: list[dict[str, Any]]
    tags: list[dict[str, Any]]
    manifests: dict[str, str]
    readme_text: str
    rate_limit: RateLimitSnapshot
    truncation_warnings: list[TruncationWarning] = field(default_factory=list)


def parse_repo_spec(spec: str) -> tuple[str, str]:
    """Parse `owner/repo` or a GitHub URL into a validated `(owner, repo)` tuple."""
    cleaned = spec.strip()
    if not cleaned:
        raise ValueError("Repository specifier cannot be empty.")

    if "://" in cleaned or cleaned.startswith("github.com/"):
        normalized = cleaned if "://" in cleaned else f"https://{cleaned}"
        parsed = urlparse(normalized)
        if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
            raise ValueError(f"Unsupported GitHub host in '{spec}'. Expected github.com.")
        parts = [p for p in parsed.path.strip("/").split("/") if p]
    else:
        parts = [p for p in cleaned.strip("/").split("/") if p]

    if len(parts) < 2:
        raise ValueError(
            f"Invalid repository specifier '{spec}'. Expected 'owner/repo' or GitHub URL."
        )

    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not _REPO_SEGMENT_RE.match(owner) or not _REPO_SEGMENT_RE.match(repo):
        raise ValueError(f"Invalid GitHub owner/repo characters in '{spec}'.")

    return owner, repo


def parse_link_header(header: str | None) -> dict[str, str]:
    """Parse RFC 5988 GitHub `Link` header into `{rel: url}`."""
    if not header:
        return {}
    return {rel: url for url, rel in _LINK_ITEM_RE.findall(header)}


def extract_page_number(url: str | None) -> int | None:
    """Extract integer `page` query param from a pagination URL, if present."""
    if not url:
        return None
    qs = parse_qs(urlparse(url).query)
    raw = qs.get("page")
    if not raw:
        return None
    try:
        return int(raw[0])
    except ValueError:
        return None


class GitHubClient:
    """Synchronous httpx GitHub API client with retries, backoff, and truncation visibility."""

    def __init__(
        self,
        token: str | None = None,
        timeout: float = 20.0,
        max_retries: int = 3,
        backoff_base: float = 1.0,
        http_client: httpx.Client | None = None,
        sleep_fn: Any = time.sleep,
    ) -> None:
        resolved_token = token
        if resolved_token is None:
            resolved_token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        self.token = resolved_token.strip() if resolved_token else None
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self._sleep = sleep_fn
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(timeout=timeout, follow_redirects=True)
        self.rate_limit = RateLimitSnapshot(authenticated=bool(self.token))

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> GitHubClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _api_headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _update_rate_limit(self, response: httpx.Response) -> None:
        limit_hdr = response.headers.get("X-RateLimit-Limit")
        remaining_hdr = response.headers.get("X-RateLimit-Remaining")
        reset_hdr = response.headers.get("X-RateLimit-Reset")

        limit = int(limit_hdr) if limit_hdr and limit_hdr.isdigit() else self.rate_limit.limit
        remaining = (
            int(remaining_hdr)
            if remaining_hdr and remaining_hdr.isdigit()
            else self.rate_limit.remaining
        )
        reset_at = self.rate_limit.reset_at
        if reset_hdr and reset_hdr.isdigit():
            reset_at = datetime.fromtimestamp(int(reset_hdr), tz=UTC)

        self.rate_limit = RateLimitSnapshot(
            authenticated=bool(self.token),
            limit=limit,
            remaining=remaining,
            reset_at=reset_at,
        )

    def _request_api(
        self,
        url: str,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Issue a GET request against the GitHub REST API with bounded retry/backoff."""
        full_url = url if url.startswith("http") else f"{GITHUB_API_BASE}{url}"
        last_exc: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                response = self._client.get(full_url, params=params, headers=self._api_headers())
            except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    self._sleep(self.backoff_base * (2**attempt))
                    continue
                raise GitHubAPIError(f"Network error contacting GitHub API: {exc}") from exc

            self._update_rate_limit(response)

            if response.status_code == 404:
                raise RepoNotFoundError(
                    f"GitHub resource not found (404): {full_url}", status_code=404
                )

            # Primary rate limit exhausted — fail fast with clear reset info rather than hanging.
            if response.status_code in (403, 429) and self.rate_limit.remaining == 0:
                reset_str = (
                    self.rate_limit.reset_at.strftime("%Y-%m-%d %H:%M:%S UTC")
                    if self.rate_limit.reset_at
                    else "unknown"
                )
                auth_hint = (
                    "Set GITHUB_TOKEN to raise limit from 60 to 5,000 req/hr."
                    if not self.token
                    else "Authenticated GitHub rate limit exhausted."
                )
                raise RateLimitError(
                    f"GitHub API rate limit exceeded (resets at {reset_str}). {auth_hint}",
                    reset_at=self.rate_limit.reset_at,
                )

            # Transient server error or secondary rate limit with short Retry-After.
            if response.status_code in (429, 500, 502, 503, 504):
                if attempt < self.max_retries:
                    retry_after = response.headers.get("Retry-After")
                    delay = self.backoff_base * (2**attempt)
                    if retry_after and retry_after.isdigit():
                        delay = min(float(retry_after), 15.0)
                    self._sleep(delay)
                    continue
                raise GitHubAPIError(
                    f"GitHub API returned HTTP {response.status_code} after "
                    f"{self.max_retries + 1} attempts for {full_url}.",
                    status_code=response.status_code,
                )

            if response.status_code >= 400:
                detail = ""
                try:
                    payload = response.json()
                    if isinstance(payload, dict) and payload.get("message"):
                        detail = f": {payload['message']}"
                except ValueError:
                    pass
                raise GitHubAPIError(
                    f"GitHub API HTTP {response.status_code} for {full_url}{detail}",
                    status_code=response.status_code,
                )

            return response

        raise GitHubAPIError(f"Failed GitHub API request to {full_url}: {last_exc}")

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        response = self._request_api(path, params=params)
        return response.json()

    def get_paginated(
        self,
        path: str,
        *,
        endpoint_name: str,
        params: dict[str, Any] | None = None,
        max_pages: int = 3,
        allow_partial_on_error: bool = True,
    ) -> tuple[list[dict[str, Any]], TruncationWarning | None]:
        """Fetch paginated list endpoints and emit an explicit TruncationWarning when capped."""
        items: list[dict[str, Any]] = []
        pages_fetched = 0
        next_url: str | None = path
        next_params: dict[str, Any] | None = dict(params) if params else None
        last_links: dict[str, str] = {}

        while next_url and pages_fetched < max_pages:
            try:
                response = self._request_api(next_url, params=next_params)
            except RateLimitError as exc:
                if not allow_partial_on_error:
                    raise
                warning = TruncationWarning(
                    endpoint=endpoint_name,
                    fetched_items=len(items),
                    pages_fetched=pages_fetched,
                    max_pages=max_pages,
                    estimated_total_pages=extract_page_number(last_links.get("last")),
                    reason="rate_limited",
                    message=(
                        f"Stopped after {pages_fetched} page(s) "
                        f"({len(items)} items) due to rate limit ({exc})."
                    ),
                )
                return items, warning
            except GitHubAPIError as exc:
                if not allow_partial_on_error:
                    raise
                warning = TruncationWarning(
                    endpoint=endpoint_name,
                    fetched_items=len(items),
                    pages_fetched=pages_fetched,
                    max_pages=max_pages,
                    estimated_total_pages=extract_page_number(last_links.get("last")),
                    reason="endpoint_error",
                    message=(
                        f"Partial data ({len(items)} items across "
                        f"{pages_fetched} page(s)); request failed: {exc}"
                    ),
                )
                return items, warning

            payload = response.json()
            if not isinstance(payload, list):
                break

            pages_fetched += 1
            items.extend(payload)
            last_links = parse_link_header(response.headers.get("Link"))

            if not payload:
                next_url = None
                break

            next_url = last_links.get("next")
            next_params = None  # `Link` URLs already carry full query parameters.

        if next_url:
            est_pages = extract_page_number(last_links.get("last"))
            est_clause = f" of ~{est_pages} total pages" if est_pages else " (more pages exist)"
            warning = TruncationWarning(
                endpoint=endpoint_name,
                fetched_items=len(items),
                pages_fetched=pages_fetched,
                max_pages=max_pages,
                estimated_total_pages=est_pages,
                reason="pagination_cap",
                message=(
                    f"Fetched {len(items)} items across {pages_fetched}/{max_pages} "
                    f"page(s){est_clause}. Affected metrics represent a verified recent-slice "
                    f"lower bound rather than the full 90-day window."
                ),
            )
            return items, warning

        return items, None

    def fetch_raw_text(
        self,
        owner: str,
        repo: str,
        default_branch: str,
        file_path: str,
        *,
        is_private: bool = False,
        max_chars: int = 100_000,
    ) -> str | None:
        """Fetch raw file text without consuming REST API quota for public repositories."""
        if not is_private:
            raw_url = f"{GITHUB_RAW_BASE}/{owner}/{repo}/{default_branch}/{file_path}"
            try:
                resp = self._client.get(raw_url, headers={"User-Agent": USER_AGENT})
                if resp.status_code == 200:
                    return resp.text[:max_chars]
            except httpx.HTTPError:
                return None
            if not self.token:
                return None

        # Private repo or authenticated fallback via Contents API.
        try:
            data = self.get_json(f"/repos/{owner}/{repo}/contents/{file_path}")
        except GitHubAPIError:
            return None
        if isinstance(data, dict) and data.get("encoding") == "base64" and data.get("content"):
            try:
                decoded = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
                return decoded[:max_chars]
            except Exception:
                return None
        return None

    def _select_manifest_paths(self, tree_paths: list[str]) -> list[str]:
        """Select root manifests plus up to 4 shallow workspace manifests for monorepos."""
        selected: list[str] = []
        path_set = set(tree_paths)

        for candidate in _ROOT_MANIFEST_CANDIDATES:
            if candidate in path_set:
                selected.append(candidate)

        # Monorepo subpackage manifests (depth 2, e.g., `web/package.json`, `packages/core/...`).
        sub_candidates: list[str] = []
        for path in tree_paths:
            if path in selected:
                continue
            parts = path.split("/")
            if len(parts) in (2, 3) and parts[-1] in _SUBPACKAGE_MANIFEST_NAMES:
                # Skip test fixtures, examples, docs, and vendored code.
                lowered_dirs = {p.lower() for p in parts[:-1]}
                if lowered_dirs & {
                    "test",
                    "tests",
                    "fixtures",
                    "examples",
                    "example",
                    "docs",
                    "benchmarks",
                    "node_modules",
                    "vendor",
                }:
                    continue
                sub_candidates.append(path)

        # Prioritize dependency manifests ahead of subpackage Dockerfiles.
        sub_candidates.sort(
            key=lambda p: (
                1 if p.endswith("Dockerfile") else 0,
                p.count("/"),
                len(p),
                p,
            )
        )
        selected.extend(sub_candidates[:6])
        return selected

    def _find_readme_path(self, top_level_entries: list[str]) -> str | None:
        preferred = ("readme.md", "readme.mdx", "readme.rst", "readme.txt", "readme")
        lower_map = {entry.lower(): entry for entry in top_level_entries}
        for candidate in preferred:
            if candidate in lower_map:
                return lower_map[candidate]
        for entry in top_level_entries:
            if entry.lower().startswith("readme"):
                return entry
        return None

    def collect_repo_data(
        self,
        owner: str,
        repo: str,
        *,
        collected_at: datetime | None = None,
        max_pages: int = 3,
    ) -> RawRepoData:
        """Collect all Stage 1 repository payloads via GitHub REST + raw endpoints."""
        now = collected_at or datetime.now(tz=UTC)
        truncation_warnings: list[TruncationWarning] = []

        # 1. Core metadata (fatal if missing or rate-limited).
        repo_payload = self.get_json(f"/repos/{owner}/{repo}")
        if not isinstance(repo_payload, dict):
            raise GitHubAPIError(f"Unexpected repo payload for {owner}/{repo}.")

        default_branch = str(repo_payload.get("default_branch") or "main")
        is_private = bool(repo_payload.get("private", False))

        # 2. Language byte breakdown.
        languages: dict[str, int] = {}
        try:
            lang_payload = self.get_json(f"/repos/{owner}/{repo}/languages")
            if isinstance(lang_payload, dict):
                languages = {str(k): int(v) for k, v in lang_payload.items() if isinstance(v, int)}
        except GitHubAPIError as exc:
            truncation_warnings.append(
                TruncationWarning(
                    endpoint="languages",
                    fetched_items=0,
                    pages_fetched=0,
                    reason="rate_limited" if isinstance(exc, RateLimitError) else "endpoint_error",
                    message=f"languages: failed to fetch language breakdown ({exc}).",
                )
            )

        # 3. Git tree (recursive=1 gives full structure in 1 API call; surfaces `truncated` flag).
        tree_paths: list[str] = []
        top_level_entries: list[str] = []
        try:
            tree_payload = self.get_json(
                f"/repos/{owner}/{repo}/git/trees/{default_branch}",
                params={"recursive": "1"},
            )
            if isinstance(tree_payload, dict):
                raw_tree = tree_payload.get("tree") or []
                for node in raw_tree:
                    path = node.get("path")
                    if not isinstance(path, str):
                        continue
                    tree_paths.append(path)
                    if "/" not in path:
                        top_level_entries.append(path)
                if tree_payload.get("truncated"):
                    truncation_warnings.append(
                        TruncationWarning(
                            endpoint="git_tree",
                            fetched_items=len(tree_paths),
                            pages_fetched=1,
                            max_pages=1,
                            reason="git_tree_truncated",
                            message=(
                                f"git_tree: GitHub truncated the recursive file tree at "
                                f"{len(tree_paths)} entries; deep subdirectories may be omitted."
                            ),
                        )
                    )
        except GitHubAPIError as exc:
            # Fallback to top-level /contents if tree endpoint fails (e.g. empty repo 409).
            try:
                contents_payload = self.get_json(f"/repos/{owner}/{repo}/contents")
                if isinstance(contents_payload, list):
                    for item in contents_payload:
                        name = item.get("name")
                        if isinstance(name, str):
                            tree_paths.append(name)
                            top_level_entries.append(name)
            except GitHubAPIError:
                pass
            truncation_warnings.append(
                TruncationWarning(
                    endpoint="git_tree",
                    fetched_items=len(tree_paths),
                    pages_fetched=0,
                    reason="rate_limited" if isinstance(exc, RateLimitError) else "endpoint_error",
                    message=f"git_tree: recursive tree unavailable ({exc}); used shallow fallback.",
                )
            )

        # 4. Commits over the last 90 days.
        since_90d = (now - timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
        commits_90d, commit_warn = self.get_paginated(
            f"/repos/{owner}/{repo}/commits",
            endpoint_name="commits_90d",
            params={"since": since_90d, "per_page": 100},
            max_pages=max_pages,
        )
        if commit_warn:
            truncation_warnings.append(commit_warn)

        # 5. Recent Pull Requests (bounded recent sample for current merge rate, median time,
        # and external PR ratio — only emit warnings if rate-limited or errored).
        secondary_max_pages = max(1, min(max_pages, 2)) if max_pages <= 3 else max_pages
        pulls, pr_warn = self.get_paginated(
            f"/repos/{owner}/{repo}/pulls",
            endpoint_name="pull_requests",
            params={"state": "all", "sort": "updated", "direction": "desc", "per_page": 100},
            max_pages=secondary_max_pages,
        )
        if pr_warn and pr_warn.reason != "pagination_cap":
            truncation_warnings.append(pr_warn)

        # 6. Recent Issues (bounded recent sample for current issue close velocity — only emit
        # warnings if rate-limited or errored).
        issues, issue_warn = self.get_paginated(
            f"/repos/{owner}/{repo}/issues",
            endpoint_name="issues",
            params={"state": "all", "sort": "updated", "direction": "desc", "per_page": 100},
            max_pages=secondary_max_pages,
        )
        if issue_warn and issue_warn.reason != "pagination_cap":
            truncation_warnings.append(issue_warn)

        # 7. High-engagement open bug issues (query `labels=bug` first so top-commented PRs
        # or feature requests do not crowd out real production bugs; fall back if repo has
        # fewer than 3 `bug`-labeled open issues).
        open_high_issues, open_warn = self.get_paginated(
            f"/repos/{owner}/{repo}/issues",
            endpoint_name="open_failure_issues",
            params={
                "state": "open",
                "labels": "bug",
                "sort": "comments",
                "direction": "desc",
                "per_page": 30,
            },
            max_pages=1,
        )
        non_pr_bugs = [i for i in open_high_issues if "pull_request" not in i]
        if len(non_pr_bugs) < 3 and (open_warn is None or open_warn.reason == "pagination_cap"):
            fallback_open, fallback_warn = self.get_paginated(
                f"/repos/{owner}/{repo}/issues",
                endpoint_name="open_failure_issues",
                params={"state": "open", "sort": "comments", "direction": "desc", "per_page": 50},
                max_pages=1,
            )
            open_high_issues = open_high_issues + fallback_open
            if fallback_warn and fallback_warn.reason != "pagination_cap":
                open_warn = fallback_warn
        if open_warn and open_warn.reason != "pagination_cap":
            truncation_warnings.append(open_warn)

        # 8. Releases (with tags fallback when repos do not publish GitHub Releases).
        releases, rel_warn = self.get_paginated(
            f"/repos/{owner}/{repo}/releases",
            endpoint_name="releases",
            params={"per_page": 30},
            max_pages=1,
        )
        if rel_warn and rel_warn.reason != "pagination_cap":
            truncation_warnings.append(rel_warn)

        tags: list[dict[str, Any]] = []
        if not releases:
            tags, tag_warn = self.get_paginated(
                f"/repos/{owner}/{repo}/tags",
                endpoint_name="tags",
                params={"per_page": 30},
                max_pages=1,
            )
            if tag_warn and tag_warn.reason != "pagination_cap":
                truncation_warnings.append(tag_warn)

        # 9. Manifests & README via raw.githubusercontent.com (0 REST quota for public repos).
        manifests: dict[str, str] = {}
        for manifest_path in self._select_manifest_paths(tree_paths):
            content = self.fetch_raw_text(
                owner, repo, default_branch, manifest_path, is_private=is_private
            )
            if content is not None:
                manifests[manifest_path] = content

        readme_text = ""
        readme_path = self._find_readme_path(top_level_entries)
        if readme_path:
            fetched_readme = self.fetch_raw_text(
                owner, repo, default_branch, readme_path, is_private=is_private, max_chars=24_000
            )
            if fetched_readme:
                readme_text = fetched_readme

        return RawRepoData(
            repo_payload=repo_payload,
            languages=languages,
            tree_paths=tree_paths,
            top_level_entries=sorted(top_level_entries),
            commits_90d=commits_90d,
            pulls=pulls,
            issues=issues,
            open_high_engagement_issues=open_high_issues,
            releases=releases,
            tags=tags,
            manifests=manifests,
            readme_text=readme_text,
            rate_limit=self.rate_limit,
            truncation_warnings=truncation_warnings,
        )
