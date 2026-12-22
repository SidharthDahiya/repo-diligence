"""Tests for Stage 1 deterministic metrics: bus factor, velocity, truncation, hype, issues."""

from __future__ import annotations

import pytest

from repo_diligence.analyzer import build_evidence_bundle, is_bot_account
from tests.conftest import FIXED_NOW, make_commit, make_truncation_warning


def test_bot_detection() -> None:
    assert is_bot_account("dependabot[bot]")
    assert is_bot_account("renovate", user_type="Bot")
    assert is_bot_account("my-release-bot")
    assert not is_bot_account("alice", user_type="User", email="alice@acme.dev")


def test_bus_factor_and_velocity_math(sample_raw_repo_data) -> None:
    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)

    # Human commits: alice=10, bob=5, carol=3, dave=2 (total=20); bots=2 excluded from bus factor.
    bf = evidence.bus_factor
    assert bf.human_commits_sampled == 20
    assert bf.bot_commits_sampled == 2
    assert bf.active_contributors_90d == 4
    assert bf.top_1_contributor_share == pytest.approx(0.5, abs=0.001)
    assert bf.top_2_contributor_share == pytest.approx(0.75, abs=0.001)
    assert bf.bus_factor_50 == 1
    assert bf.bus_factor_risk == "moderate"

    # Human PRs: 5 total (alice, bob internal; ext_dev1, ext_dev2, ext_dev3 external).
    # Bot PR (#106) is excluded.
    assert bf.human_prs_sampled == 5
    assert bf.external_prs_sampled == 3
    assert bf.external_pr_ratio == pytest.approx(0.6, abs=0.001)
    # Human merged PRs: alice, bob, ext_dev1 -> 1/3 external.
    assert bf.external_pr_merged_ratio == pytest.approx(0.333, abs=0.001)

    # Velocity checks: PR #101 in `/issues` payload MUST be excluded from issue metrics.
    v = evidence.velocity
    assert v.issues_sampled == 6
    assert v.issues_closed == 2
    assert v.issue_close_rate == pytest.approx(2 / 6, abs=0.002)
    assert v.median_issue_close_hours == 20.0  # median(10.0, 30.0)

    # PR velocity: 4 merged (including bot PR in repo throughput), 1 closed unmerged, 1 open.
    assert v.prs_merged == 4
    assert v.prs_closed_unmerged == 1
    assert v.prs_open == 1
    assert v.pr_merge_rate == pytest.approx(4 / 5, abs=0.001)

    # Draft release excluded -> 4 published releases, 3 in last 90d.
    assert v.releases_sampled == 4
    assert v.releases_90d == 3
    assert v.latest_release_tag == "v1.4.0"
    assert v.median_days_between_releases == 20.0


def test_single_maintainer_triggers_critical_bus_factor(sample_raw_repo_data) -> None:
    sample_raw_repo_data.commits_90d = [make_commit("solo_founder", d) for d in range(1, 12)]
    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)

    assert evidence.bus_factor.active_contributors_90d == 1
    assert evidence.bus_factor.top_1_contributor_share == 1.0
    assert evidence.bus_factor.bus_factor_50 == 1
    assert evidence.bus_factor.bus_factor_risk == "critical"


def test_truncated_commits_never_compute_misleading_trend_ratio(sample_raw_repo_data) -> None:
    # Simulate 300 commits all occurring inside the last 15 days (pagination cap hit before 30d).
    sample_raw_repo_data.commits_90d = [
        make_commit(f"dev{i % 8}", days_ago=0.05 * i) for i in range(300)
    ]
    sample_raw_repo_data.truncation_warnings = [make_truncation_warning("commits_90d")]

    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    v = evidence.velocity

    assert v.commits_90d_truncated is True
    assert v.commits_30d_truncated is True
    assert v.commit_trend_ratio is None
    assert v.commit_trend_label == "truncated_high_velocity"
    assert v.observed_commits_per_day is not None and v.observed_commits_per_day >= 15.0
    assert evidence.hype_substance.stars_per_90d_commit_is_upper_bound is True
    assert evidence.hype_substance.stars_per_active_contributor_is_upper_bound is True
    assert evidence.bus_factor.active_contributors_is_lower_bound is True
    # High-velocity truncated repo with 8 active devs & 3,200 stars reads as engineering_heavy.
    assert evidence.hype_substance.hype_signal == "engineering_heavy"


def test_short_truncated_window_does_not_falsely_flag_high_velocity_org_as_hype(
    sample_raw_repo_data,
) -> None:
    sample_raw_repo_data.repo_payload["stargazers_count"] = 35_000
    sample_raw_repo_data.commits_90d = [
        make_commit(f"eng{i % 6}", days_ago=0.015 * i) for i in range(300)
    ]
    sample_raw_repo_data.truncation_warnings = [make_truncation_warning("commits_90d")]

    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    assert evidence.hype_substance.hype_signal == "engineering_heavy"
    assert evidence.hype_substance.stars_per_active_contributor_is_upper_bound is True


def test_private_org_frequent_committer_not_miscounted_as_external_pr(
    sample_raw_repo_data,
) -> None:
    # `alice` has 10 commits in sample_raw_repo_data; even if GitHub unauthenticated API
    # labels her PR as `CONTRIBUTOR` (private org membership), she is internal.
    sample_raw_repo_data.pulls[0]["author_association"] = "CONTRIBUTOR"
    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    assert evidence.bus_factor.external_prs_sampled == 3
    assert evidence.bus_factor.external_pr_ratio == pytest.approx(0.6, abs=0.001)


def test_dormant_viral_repo_hype_detection(sample_raw_repo_data) -> None:
    sample_raw_repo_data.repo_payload["stargazers_count"] = 18_000
    sample_raw_repo_data.commits_90d = [make_commit("founder", 80)]

    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    assert evidence.hype_substance.hype_signal == "dormant_viral"
    assert evidence.hype_substance.stars_per_active_contributor == 18_000.0


def test_failure_mode_mining_prioritizes_bugs_over_enhancements(sample_raw_repo_data) -> None:
    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    numbers = [i.number for i in evidence.failure_modes]
    # Issue #1 (OOM crash), #3 (Deadlock), #4 (Timeout error) are all bugs/failures;
    # Issue #2 ("Add dark mode icon", enhancement) must be filtered out since >=3 bugs exist.
    assert 1 in numbers
    assert 3 in numbers
    assert 4 in numbers
    assert 2 not in numbers
    assert evidence.failure_modes[0].number == 1
    assert evidence.failure_modes[0].html_url == "https://github.com/acme/engine/issues/1"
