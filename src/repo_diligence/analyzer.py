"""Stage 1 deterministic metrics engine for engineering velocity, bus factor, and failure modes."""

from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Any

from repo_diligence.github_client import RawRepoData
from repo_diligence.manifests import inspect_architecture
from repo_diligence.models import (
    BusFactorMetrics,
    ContributorShare,
    EvidenceBundle,
    FailureModeIssue,
    HypeSubstanceMetrics,
    RepoMetadata,
    TruncationWarning,
    VelocityMetrics,
)

_KNOWN_BOT_LOGINS = frozenset(
    {
        "dependabot",
        "dependabot-preview",
        "renovate",
        "renovate-bot",
        "github-actions",
        "mergify",
        "pre-commit-ci",
        "codecov",
        "allcontributors",
        "snyk-bot",
        "semantic-release-bot",
        "release-please",
        "changeset-bot",
        "greenkeeper",
        "copilot-swe-agent",
        "coderabbitai",
        "graphite-app",
    }
)

_INTERNAL_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
_EXTERNAL_ASSOCIATIONS = frozenset(
    {"NONE", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "CONTRIBUTOR"}
)

_BUG_LABEL_KEYWORDS = (
    "bug",
    "defect",
    "crash",
    "regression",
    "performance",
    "security",
    "production",
    "critical",
    "blocker",
    "memory",
    "reliability",
    "incident",
    "p0",
    "p1",
)

_NON_BUG_LABEL_KEYWORDS = (
    "enhancement",
    "feature",
    "proposal",
    "rfc",
    "question",
    "documentation",
    "docs",
    "good first issue",
    "discussion",
    "roadmap",
    "chore",
)

_FAILURE_TITLE_TERMS = (
    "bug",
    "error",
    "fail",
    "failing",
    "failure",
    "crash",
    "leak",
    "timeout",
    "timed out",
    "hang",
    "stuck",
    "broken",
    "oom",
    "500",
    "502",
    "503",
    "429",
    "deadlock",
    "regression",
    "corrupt",
    "exception",
    "panic",
    "infinite",
    "slow",
    "latency",
    "memory",
    "race condition",
    "cannot",
    "unable to",
    "doesn't work",
    "not working",
    "invalid",
    "mismatch",
)

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_WHITESPACE_RE = re.compile(r"\s+")


def parse_gh_datetime(value: str | None) -> datetime | None:
    """Parse ISO-8601 UTC timestamps returned by the GitHub REST API."""
    if not value:
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def is_bot_account(
    login: str | None,
    user_type: str | None = None,
    email: str | None = None,
    name: str | None = None,
) -> bool:
    """Identify automated bots so they do not distort human bus-factor or PR ratios."""
    if user_type and user_type.lower() == "bot":
        return True
    if login:
        low = login.strip().lower()
        if low.endswith("[bot]") or low.endswith("-bot") or low in _KNOWN_BOT_LOGINS:
            return True
    if email:
        low_email = email.strip().lower()
        if "[bot]@" in low_email or low_email.startswith(("dependabot@", "renovate@")):
            return True
    if name:
        low_name = name.strip().lower()
        if low_name.endswith("[bot]") or low_name in _KNOWN_BOT_LOGINS:
            return True
    return False


def _sanitize_excerpt(text: str | None, max_chars: int = 280) -> str:
    if not text:
        return ""
    cleaned = _HTML_COMMENT_RE.sub(" ", text)
    cleaned = _MD_IMAGE_RE.sub(" ", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 1].rstrip() + "…"


def _build_repo_metadata(payload: dict[str, Any], now: datetime) -> RepoMetadata:
    owner_obj = payload.get("owner") or {}
    owner = str(owner_obj.get("login") or payload.get("full_name", "/").split("/")[0])
    name = str(payload.get("name") or payload.get("full_name", "/").split("/")[-1])
    full_name = str(payload.get("full_name") or f"{owner}/{name}")

    created_at = parse_gh_datetime(payload.get("created_at")) or now
    pushed_at = parse_gh_datetime(payload.get("pushed_at"))
    age_days = max(0, int((now - created_at).total_seconds() // 86400))
    days_since_push = (
        max(0, int((now - pushed_at).total_seconds() // 86400)) if pushed_at else None
    )

    license_obj = payload.get("license")
    license_spdx: str | None = None
    if isinstance(license_obj, dict):
        spdx = license_obj.get("spdx_id")
        if isinstance(spdx, str) and spdx.upper() != "NOASSERTION":
            license_spdx = spdx
        elif isinstance(license_obj.get("name"), str):
            license_spdx = str(license_obj["name"])

    raw_topics = payload.get("topics") or []
    topics = [str(t) for t in raw_topics if isinstance(t, str)]

    return RepoMetadata(
        owner=owner,
        name=name,
        full_name=full_name,
        html_url=str(payload.get("html_url") or f"https://github.com/{full_name}"),
        description=payload.get("description") or None,
        homepage=payload.get("homepage") or None,
        license_spdx=license_spdx,
        default_branch=str(payload.get("default_branch") or "main"),
        created_at=created_at,
        pushed_at=pushed_at,
        stars=int(payload.get("stargazers_count") or 0),
        forks=int(payload.get("forks_count") or 0),
        open_issues_count=int(payload.get("open_issues_count") or 0),
        size_kb=int(payload.get("size") or 0),
        archived=bool(payload.get("archived", False)),
        is_fork=bool(payload.get("fork", False)),
        topics=topics,
        age_days=age_days,
        days_since_last_push=days_since_push,
    )


def _compute_velocity(
    raw: RawRepoData,
    repo_meta: RepoMetadata,
    now: datetime,
) -> VelocityMetrics:
    cutoff_30d = now - timedelta(days=30)
    cutoff_90d = now - timedelta(days=90)
    cutoff_365d = now - timedelta(days=365)

    truncated_endpoints = {w.endpoint for w in raw.truncation_warnings}
    commits_90d_truncated = "commits_90d" in truncated_endpoints

    commit_dates: list[datetime] = []
    commits_30d = 0
    commits_90d = 0
    for c in raw.commits_90d:
        commit_obj = c.get("commit") or {}
        author_date = parse_gh_datetime((commit_obj.get("author") or {}).get("date"))
        committer_date = parse_gh_datetime((commit_obj.get("committer") or {}).get("date"))
        dt = committer_date or author_date
        if dt is None:
            continue
        commit_dates.append(dt)
        if dt >= cutoff_90d:
            commits_90d += 1
        if dt >= cutoff_30d:
            commits_30d += 1

    oldest_commit_at = min(commit_dates) if commit_dates else None
    commits_30d_truncated = bool(
        commits_90d_truncated and oldest_commit_at is not None and oldest_commit_at > cutoff_30d
    )

    if commits_90d_truncated and oldest_commit_at is not None:
        observed_span_days = max(1.0, round((now - oldest_commit_at).total_seconds() / 86400.0, 1))
    else:
        observed_span_days = float(min(90, max(1, repo_meta.age_days)))

    observed_commits_per_day = (
        round(commits_90d / observed_span_days, 2) if commits_90d > 0 else 0.0
    )

    commit_trend_ratio: float | None = None
    if commits_90d_truncated:
        commit_trend_label = (
            "truncated_high_velocity" if observed_commits_per_day >= 2.0 else "insufficient_data"
        )
    elif commits_90d == 0:
        commit_trend_label = "dormant"
    elif commits_90d < 5:
        commit_trend_label = "dormant" if commits_30d == 0 else "insufficient_data"
    else:
        monthly_avg = commits_90d / 3.0
        commit_trend_ratio = round(commits_30d / monthly_avg, 2)
        if commit_trend_ratio >= 1.25:
            commit_trend_label = "accelerating"
        elif commit_trend_ratio <= 0.75:
            commit_trend_label = "decelerating"
        else:
            commit_trend_label = "steady"

    # Release cadence.
    published_releases = [r for r in raw.releases if not r.get("draft", False)]
    release_dates: list[datetime] = []
    latest_release_tag: str | None = None
    latest_release_at: datetime | None = None
    uses_tags_fallback = False

    if published_releases:
        dated_releases: list[tuple[datetime, str]] = []
        for rel in published_releases:
            dt = parse_gh_datetime(rel.get("published_at") or rel.get("created_at"))
            tag = str(rel.get("tag_name") or rel.get("name") or "")
            if dt is not None:
                dated_releases.append((dt, tag))
        dated_releases.sort(key=lambda item: item[0], reverse=True)
        if dated_releases:
            latest_release_at, latest_release_tag = dated_releases[0]
            release_dates = [d for d, _ in dated_releases]
        elif published_releases:
            latest_release_tag = str(published_releases[0].get("tag_name") or "") or None
    elif raw.tags:
        uses_tags_fallback = True
        first_tag = raw.tags[0].get("name")
        latest_release_tag = str(first_tag) if first_tag else None

    releases_90d = sum(1 for d in release_dates if d >= cutoff_90d)
    releases_365d = sum(1 for d in release_dates if d >= cutoff_365d)
    median_release_gap: float | None = None
    if len(release_dates) >= 2:
        gaps_days = [
            max(0.0, (release_dates[i] - release_dates[i + 1]).total_seconds() / 86400.0)
            for i in range(len(release_dates) - 1)
        ]
        median_release_gap = round(float(median(gaps_days)), 1)

    # Pull Request velocity.
    prs_merged = 0
    prs_closed_unmerged = 0
    prs_open = 0
    pr_merge_hours: list[float] = []
    for pr in raw.pulls:
        merged_at = parse_gh_datetime(pr.get("merged_at"))
        created_at = parse_gh_datetime(pr.get("created_at"))
        if merged_at is not None:
            prs_merged += 1
            if created_at is not None and merged_at >= created_at:
                pr_merge_hours.append((merged_at - created_at).total_seconds() / 3600.0)
        elif pr.get("state") == "closed":
            prs_closed_unmerged += 1
        else:
            prs_open += 1

    resolved_prs = prs_merged + prs_closed_unmerged
    pr_merge_rate = round(prs_merged / resolved_prs, 3) if resolved_prs > 0 else None
    median_pr_merge_hours = round(float(median(pr_merge_hours)), 1) if pr_merge_hours else None

    # Issue velocity (strictly excluding PRs returned by GitHub's /issues endpoint).
    non_pr_issues = [item for item in raw.issues if "pull_request" not in item]
    issues_closed = 0
    issues_open = 0
    issue_close_hours: list[float] = []
    for issue in non_pr_issues:
        if issue.get("state") == "closed":
            issues_closed += 1
            created_at = parse_gh_datetime(issue.get("created_at"))
            closed_at = parse_gh_datetime(issue.get("closed_at"))
            if created_at is not None and closed_at is not None and closed_at >= created_at:
                issue_close_hours.append((closed_at - created_at).total_seconds() / 3600.0)
        else:
            issues_open += 1

    issues_sampled = len(non_pr_issues)
    issue_close_rate = round(issues_closed / issues_sampled, 3) if issues_sampled > 0 else None
    median_issue_close_hours = (
        round(float(median(issue_close_hours)), 1) if issue_close_hours else None
    )

    return VelocityMetrics(
        commits_30d=commits_30d,
        commits_90d=commits_90d,
        commits_30d_truncated=commits_30d_truncated,
        commits_90d_truncated=commits_90d_truncated,
        oldest_commit_fetched_at=oldest_commit_at,
        observed_commit_span_days=observed_span_days,
        observed_commits_per_day=observed_commits_per_day,
        commit_trend_ratio=commit_trend_ratio,
        commit_trend_label=commit_trend_label,
        releases_sampled=len(published_releases) if published_releases else len(raw.tags),
        releases_90d=releases_90d,
        releases_365d=releases_365d,
        latest_release_tag=latest_release_tag,
        latest_release_at=latest_release_at,
        median_days_between_releases=median_release_gap,
        uses_tags_fallback=uses_tags_fallback,
        prs_sampled=len(raw.pulls),
        prs_merged=prs_merged,
        prs_closed_unmerged=prs_closed_unmerged,
        prs_open=prs_open,
        pr_merge_rate=pr_merge_rate,
        median_pr_merge_hours=median_pr_merge_hours,
        issues_sampled=issues_sampled,
        issues_closed=issues_closed,
        issues_open=issues_open,
        issue_close_rate=issue_close_rate,
        median_issue_close_hours=median_issue_close_hours,
    )


def _compute_bus_factor(
    raw: RawRepoData,
    *,
    commits_90d_truncated: bool = False,
) -> BusFactorMetrics:
    human_counts: Counter[str] = Counter()
    bot_commits = 0

    for c in raw.commits_90d:
        gh_author = c.get("author") or {}
        commit_author = (c.get("commit") or {}).get("author") or {}
        login = gh_author.get("login")
        user_type = gh_author.get("type")
        email = commit_author.get("email")
        name = commit_author.get("name")

        if is_bot_account(login, user_type=user_type, email=email, name=name):
            bot_commits += 1
            continue

        identity = (
            str(login)
            if login
            else (
                str(email).strip().lower()
                if email
                else (str(name).strip() if name else "unknown")
            )
        )
        human_counts[identity] += 1

    human_total = sum(human_counts.values())
    all_commits = human_total + bot_commits
    bot_share = round(bot_commits / all_commits, 3) if all_commits > 0 else 0.0
    active_contributors = len(human_counts)

    ranked = human_counts.most_common()
    top_1_share: float | None = None
    top_2_share: float | None = None
    bus_factor_50 = 0
    top_contributors: list[ContributorShare] = []

    if human_total > 0 and ranked:
        top_1_share = round(ranked[0][1] / human_total, 3)
        top_2_total = ranked[0][1] + (ranked[1][1] if len(ranked) > 1 else 0)
        top_2_share = round(top_2_total / human_total, 3)

        cumulative = 0
        for idx, (_, count) in enumerate(ranked, start=1):
            cumulative += count
            if cumulative / human_total >= 0.5:
                bus_factor_50 = idx
                break

        top_contributors = [
            ContributorShare(login=login, commits=count, share=round(count / human_total, 3))
            for login, count in ranked[:5]
        ]

    if human_total == 0:
        risk = "unknown"
    elif active_contributors <= 1 or (top_1_share is not None and top_1_share >= 0.80):
        risk = "critical"
    elif (top_1_share is not None and top_1_share >= 0.60) or (
        top_2_share is not None and top_2_share >= 0.85 and active_contributors <= 4
    ):
        risk = "high"
    elif (top_1_share is not None and top_1_share >= 0.40) or bus_factor_50 <= 2:
        risk = "moderate"
    else:
        risk = "healthy"

    # External contributor PR ratio (excluding bots).
    # Note: In unauthenticated GitHub REST calls, org members with private membership appear
    # as `CONTRIBUTOR` rather than `MEMBER`. Cross-check against frequent sampled committers
    # (>= 2 commits) so core engineers aren't miscounted as external community contributors.
    frequent_committers = {login.lower() for login, count in human_counts.items() if count >= 2}
    human_prs = 0
    external_prs = 0
    human_merged_prs = 0
    external_merged_prs = 0

    for pr in raw.pulls:
        user = pr.get("user") or {}
        login = user.get("login")
        if is_bot_account(login, user_type=user.get("type")):
            continue
        assoc = str(pr.get("author_association") or "").upper()
        if assoc not in _INTERNAL_ASSOCIATIONS and assoc not in _EXTERNAL_ASSOCIATIONS:
            continue

        human_prs += 1
        is_core_by_commits = bool(login and str(login).lower() in frequent_committers)
        is_external = (assoc in _EXTERNAL_ASSOCIATIONS) and not is_core_by_commits
        if is_external:
            external_prs += 1

        if pr.get("merged_at"):
            human_merged_prs += 1
            if is_external:
                external_merged_prs += 1

    external_pr_ratio = round(external_prs / human_prs, 3) if human_prs > 0 else None
    external_pr_merged_ratio = (
        round(external_merged_prs / human_merged_prs, 3) if human_merged_prs > 0 else None
    )

    return BusFactorMetrics(
        human_commits_sampled=human_total,
        bot_commits_sampled=bot_commits,
        bot_commit_share=bot_share,
        active_contributors_90d=active_contributors,
        active_contributors_is_lower_bound=commits_90d_truncated,
        top_1_contributor_share=top_1_share,
        top_2_contributor_share=top_2_share,
        bus_factor_50=bus_factor_50,
        top_contributors=top_contributors,
        bus_factor_risk=risk,
        human_prs_sampled=human_prs,
        external_prs_sampled=external_prs,
        external_pr_ratio=external_pr_ratio,
        external_pr_merged_ratio=external_pr_merged_ratio,
    )


def _compute_hype_substance(
    repo_meta: RepoMetadata,
    velocity: VelocityMetrics,
    bus_factor: BusFactorMetrics,
) -> HypeSubstanceMetrics:
    stars = repo_meta.stars
    active = bus_factor.active_contributors_90d
    commits_90d = velocity.commits_90d

    stars_per_contrib = round(stars / active, 1) if active > 0 else None
    stars_per_contrib_is_upper_bound = (
        bus_factor.active_contributors_is_lower_bound and stars_per_contrib is not None
    )
    stars_per_commit = round(stars / commits_90d, 2) if commits_90d > 0 else None
    is_upper_bound = velocity.commits_90d_truncated and stars_per_commit is not None

    # For classification when commit history is truncated by pagination cap, estimate effective
    # 90d commit volume from observed daily pace so hyper-active orgs aren't mislabeled as hype.
    effective_90d_commits = (
        max(float(commits_90d), (velocity.observed_commits_per_day or 0.0) * 90.0)
        if velocity.commits_90d_truncated
        else float(commits_90d)
    )
    effective_stars_per_commit = (
        stars / effective_90d_commits if effective_90d_commits > 0 else float("inf")
    )
    # When commit history was truncated to a short window (<30d), `active` only captures
    # contributors active inside those few days — never use that capped count to accuse a
    # high-velocity org of being hype-skewed.
    short_truncated_window = bool(
        velocity.commits_90d_truncated
        and velocity.observed_commit_span_days is not None
        and velocity.observed_commit_span_days < 30.0
    )

    if stars >= 1000 and (commits_90d < 5 or active == 0):
        signal = "dormant_viral"
        rationale = (
            f"{stars:,} stars paired with only {commits_90d} commit(s) and {active} active "
            f"contributor(s) in the last 90 days indicates stalled or dormant momentum."
        )
    elif stars < 200:
        signal = "early_stage"
        rationale = (
            f"Early-stage visibility ({stars:,} stars) with {commits_90d}"
            f"{'+' if velocity.commits_90d_truncated else ''} recent commits across "
            f"{active}{'+' if bus_factor.active_contributors_is_lower_bound else ''} "
            f"active contributor(s)."
        )
    elif short_truncated_window and effective_stars_per_commit <= 50.0 and active >= 5:
        signal = "engineering_heavy"
        rationale = (
            f"High-velocity engineering org (~{velocity.observed_commits_per_day:.1f} "
            f"commits/day; {active}+ human contributors inside a "
            f"{velocity.observed_commit_span_days:.0f}d capped slice; "
            f"~{effective_stars_per_commit:.1f} est. stars per 90d commit)."
        )
    elif stars >= 1000 and (
        (
            not short_truncated_window
            and stars_per_contrib is not None
            and stars_per_contrib > 2000.0
        )
        or effective_stars_per_commit > 150.0
    ):
        signal = "hype_skewed"
        rationale = (
            f"High star-to-engineering concentration ({stars_per_contrib:,.0f} stars/active dev; "
            f"~{effective_stars_per_commit:.1f} stars per 90d commit) suggests viral attention "
            f"outpacing core contributor depth."
            if stars_per_contrib is not None
            else "High star count with zero active human contributors in the sampled window."
        )
    elif (
        active >= 5
        and stars_per_contrib is not None
        and stars_per_contrib <= 600.0
        and (commits_90d >= 60 or velocity.commits_90d_truncated)
    ):
        signal = "engineering_heavy"
        rationale = (
            f"Active engineering organization ({active} active human contributors, "
            f"{commits_90d}{'+' if velocity.commits_90d_truncated else ''} recent commits) "
            f"with grounded {stars_per_contrib:,.0f} stars/active dev."
        )
    else:
        signal = "balanced"
        contrib_str = (
            f"<= {stars_per_contrib:,.0f}"
            if stars_per_contrib is not None and stars_per_contrib_is_upper_bound
            else (f"{stars_per_contrib:,.0f}" if stars_per_contrib is not None else "N/A")
        )
        rationale = (
            f"Balanced star adoption relative to active output ({contrib_str} stars/active dev, "
            f"{commits_90d}{'+' if velocity.commits_90d_truncated else ''} sampled 90d commits)."
        )

    return HypeSubstanceMetrics(
        stars=stars,
        stars_per_active_contributor=stars_per_contrib,
        stars_per_active_contributor_is_upper_bound=stars_per_contrib_is_upper_bound,
        stars_per_90d_commit=stars_per_commit,
        stars_per_90d_commit_is_upper_bound=is_upper_bound,
        hype_signal=signal,
        rationale=rationale,
    )


def _mine_failure_modes(raw: RawRepoData, max_issues: int = 8) -> list[FailureModeIssue]:
    """Extract and rank high-engagement open bug/production-failure issues with exact URLs."""
    seen: dict[int, dict[str, Any]] = {}
    for item in (*raw.open_high_engagement_issues, *raw.issues):
        if "pull_request" in item:
            continue
        if item.get("state") != "open":
            continue
        num = item.get("number")
        if isinstance(num, int) and num not in seen:
            seen[num] = item

    bug_candidates: list[FailureModeIssue] = []
    fallback_candidates: list[FailureModeIssue] = []

    for num, item in seen.items():
        title = str(item.get("title") or "").strip()
        html_url = str(item.get("html_url") or "")
        if not title or not html_url:
            continue

        raw_labels = item.get("labels") or []
        labels = [
            str(lbl["name"])
            for lbl in raw_labels
            if isinstance(lbl, dict) and lbl.get("name")
        ]
        low_labels = [lbl.lower() for lbl in labels]
        low_title = title.lower()

        is_bug_labeled = any(
            any(kw in lbl for kw in _BUG_LABEL_KEYWORDS) for lbl in low_labels
        )
        is_non_bug_labeled = any(
            any(kw in lbl for kw in _NON_BUG_LABEL_KEYWORDS) for lbl in low_labels
        )
        has_failure_term = any(term in low_title for term in _FAILURE_TITLE_TERMS)

        comments = int(item.get("comments") or 0)
        reactions_obj = item.get("reactions") or {}
        reactions_total = (
            int(reactions_obj.get("total_count") or 0)
            if isinstance(reactions_obj, dict)
            else 0
        )

        base_engagement = reactions_total * 2.5 + comments
        score = base_engagement
        if is_bug_labeled:
            score += 15.0
        if has_failure_term:
            score += 8.0
        if is_non_bug_labeled and not is_bug_labeled and not has_failure_term:
            score *= 0.25

        created_at = parse_gh_datetime(item.get("created_at")) or datetime.now(tz=UTC)
        updated_at = parse_gh_datetime(item.get("updated_at")) or created_at

        issue_model = FailureModeIssue(
            number=num,
            title=title,
            html_url=html_url,
            created_at=created_at,
            updated_at=updated_at,
            comments=comments,
            reactions_total=reactions_total,
            labels=labels,
            is_bug_labeled=is_bug_labeled,
            priority_score=round(score, 2),
            body_excerpt=_sanitize_excerpt(item.get("body")),
        )

        if is_bug_labeled or has_failure_term:
            bug_candidates.append(issue_model)
        elif not is_non_bug_labeled:
            fallback_candidates.append(issue_model)

    bug_candidates.sort(
        key=lambda i: (i.priority_score, i.reactions_total, i.comments), reverse=True
    )
    fallback_candidates.sort(
        key=lambda i: (i.priority_score, i.reactions_total, i.comments), reverse=True
    )

    if len(bug_candidates) >= 3:
        return bug_candidates[:max_issues]
    combined = bug_candidates + fallback_candidates
    return combined[:max_issues]


def build_evidence_bundle(
    raw: RawRepoData,
    *,
    collected_at: datetime | None = None,
) -> EvidenceBundle:
    """Compute the complete Stage 1 deterministic `EvidenceBundle` from raw GitHub payloads."""
    now = collected_at or datetime.now(tz=UTC)
    repo_meta = _build_repo_metadata(raw.repo_payload, now)
    velocity = _compute_velocity(raw, repo_meta, now)
    bus_factor = _compute_bus_factor(raw, commits_90d_truncated=velocity.commits_90d_truncated)
    hype_substance = _compute_hype_substance(repo_meta, velocity, bus_factor)
    architecture = inspect_architecture(
        languages=raw.languages,
        tree_paths=raw.tree_paths,
        top_level_entries=raw.top_level_entries,
        raw_manifests=raw.manifests,
    )
    failure_modes = _mine_failure_modes(raw)

    readme_excerpt = raw.readme_text[:6000].strip() if raw.readme_text else ""

    # Preserve truncation warnings in stable order.
    warnings: list[TruncationWarning] = list(raw.truncation_warnings)

    return EvidenceBundle(
        collected_at=now,
        repo=repo_meta,
        rate_limit=raw.rate_limit,
        truncation_warnings=warnings,
        velocity=velocity,
        bus_factor=bus_factor,
        hype_substance=hype_substance,
        architecture=architecture,
        failure_modes=failure_modes,
        readme_excerpt=readme_excerpt,
    )
