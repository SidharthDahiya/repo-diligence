"""Crisp 1-page Markdown Investor Technical Brief renderer with deterministic metric injection."""

from __future__ import annotations

from repo_diligence import __version__
from repo_diligence.models import (
    ComparisonEvidence,
    ComparisonSynthesis,
    EvidenceBundle,
    InvestorSynthesis,
    TruncationWarning,
)


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value * 100:.1f}%"


def _fmt_hours(hours: float | None) -> str:
    if hours is None:
        return "N/A"
    if hours < 24.0:
        return f"{hours:.1f}h"
    return f"{hours / 24.0:.1f}d"


def _fmt_commit_velocity(evidence: EvidenceBundle) -> str:
    v = evidence.velocity
    c30 = f"{v.commits_30d}{'+' if v.commits_30d_truncated else ''}"
    c90 = f"{v.commits_90d}{'+' if v.commits_90d_truncated else ''}"
    if v.commits_90d_truncated and v.observed_commit_span_days:
        return (
            f"{c30} (30d) / {c90} (90d capped) — "
            f"~{v.observed_commits_per_day:.1f}/day over {v.observed_commit_span_days:.0f}d"
        )
    trend = (
        f"{v.commit_trend_ratio:.2f}x ({v.commit_trend_label})"
        if v.commit_trend_ratio is not None
        else v.commit_trend_label.replace("_", " ")
    )
    return f"{c30} (30d) / {c90} (90d) — {trend}"


def _fmt_release_cadence(evidence: EvidenceBundle) -> str:
    v = evidence.velocity
    if v.uses_tags_fallback:
        tag = f"`{v.latest_release_tag}`" if v.latest_release_tag else "none"
        return f"No GitHub Releases; {v.releases_sampled} tag(s) sampled (latest: {tag})"
    if v.releases_sampled == 0:
        return "No releases or tags found"
    latest = f"`{v.latest_release_tag}`" if v.latest_release_tag else "N/A"
    gap = (
        f", median {v.median_days_between_releases:.1f}d cadence"
        if v.median_days_between_releases is not None
        else ""
    )
    return f"{v.releases_90d} in 90d / {v.releases_365d} in 365d (latest {latest}{gap})"


def _fmt_pr_velocity(evidence: EvidenceBundle) -> str:
    v = evidence.velocity
    if v.prs_sampled == 0:
        return "0 PRs sampled"
    return (
        f"{_fmt_pct(v.pr_merge_rate)} merged | median {_fmt_hours(v.median_pr_merge_hours)} "
        f"({v.prs_merged} merged, {v.prs_closed_unmerged} closed, {v.prs_open} open)"
    )


def _fmt_issue_velocity(evidence: EvidenceBundle) -> str:
    v = evidence.velocity
    if v.issues_sampled == 0:
        return "0 non-PR issues sampled"
    return (
        f"{_fmt_pct(v.issue_close_rate)} closed | median {_fmt_hours(v.median_issue_close_hours)} "
        f"({v.issues_closed}/{v.issues_sampled} sampled)"
    )


def _fmt_bus_factor(evidence: EvidenceBundle) -> str:
    bf = evidence.bus_factor
    v = evidence.velocity
    if bf.human_commits_sampled == 0:
        return f"0 human commits sampled (bot share: {_fmt_pct(bf.bot_commit_share)})"
    top_str = (
        f"Top-1 `{bf.top_contributors[0].login}` {_fmt_pct(bf.top_1_contributor_share)}"
        if bf.top_contributors
        else f"Top-1 {_fmt_pct(bf.top_1_contributor_share)}"
    )
    if bf.active_contributors_is_lower_bound and v.observed_commit_span_days:
        dev_str = f"{bf.active_contributors_90d}+ devs ({v.observed_commit_span_days:.0f}d cap)"
    else:
        dev_str = f"{bf.active_contributors_90d} active devs (90d)"
    return (
        f"**{bf.bus_factor_risk.upper()}** — {dev_str} | "
        f"{top_str} | Top-2 {_fmt_pct(bf.top_2_contributor_share)} | BF50={bf.bus_factor_50}"
    )


def _fmt_external_prs(evidence: EvidenceBundle) -> str:
    bf = evidence.bus_factor
    if bf.human_prs_sampled == 0:
        return "N/A (no human PRs sampled)"
    return (
        f"{_fmt_pct(bf.external_pr_ratio)} of human PRs "
        f"({_fmt_pct(bf.external_pr_merged_ratio)} of merged PRs; n={bf.human_prs_sampled})"
    )


def _fmt_hype_ratio(evidence: EvidenceBundle) -> str:
    h = evidence.hype_substance
    if h.stars_per_active_contributor is None:
        per_dev = "N/A"
    elif h.stars_per_active_contributor_is_upper_bound:
        per_dev = f"<= {h.stars_per_active_contributor:,.1f} (capped)"
    else:
        per_dev = f"{h.stars_per_active_contributor:,.1f}"
    if h.stars_per_90d_commit is None:
        per_commit = "N/A"
    elif h.stars_per_90d_commit_is_upper_bound:
        per_commit = f"<= {h.stars_per_90d_commit:,.1f} (capped)"
    else:
        per_commit = f"{h.stars_per_90d_commit:,.1f}"
    return f"`{h.hype_signal}` — {per_dev} stars/active dev | {per_commit} stars/90d commit"


def _fmt_stack(evidence: EvidenceBundle) -> str:
    arch = evidence.architecture
    sig_langs = [(k, v) for k, v in arch.languages_pct.items() if v >= 1.0][:3]
    if not sig_langs:
        sig_langs = list(arch.languages_pct.items())[:3]
    langs = ", ".join(f"{k} {v:.0f}%" for k, v in sig_langs) or "N/A"
    manifests = ", ".join(m.path for m in arch.manifests_parsed[:4]) or "none"
    return (
        f"`{arch.classification}` ({arch.substance_score}/100) | {langs} | "
        f"manifests: `{manifests}`"
    )


def _render_truncation_block(
    warnings: list[TruncationWarning],
    *,
    prefix: str = "",
) -> list[str]:
    if not warnings:
        return []
    lines = [
        "> [!WARNING]",
        f"> **Partial Data / API Truncation Warning{prefix}:** Some endpoints hit pagination "
        f"caps or API limits. Affected numbers below are verified lower bounds / recent slices, "
        f"never treated as complete history:",
    ]
    for w in warnings:
        lines.append(f"> - `{w.endpoint}` ({w.reason}): {w.message}")
    lines.append("")
    return lines


def _escape_md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render_single_report(
    evidence: EvidenceBundle,
    synthesis: InvestorSynthesis,
) -> str:
    """Render a crisp, 1-page Investor Technical Diligence Brief in GitHub-Flavored Markdown."""
    repo = evidence.repo
    arch = evidence.architecture
    collected_str = evidence.collected_at.strftime("%Y-%m-%d %H:%M UTC")
    mode_label = (
        f"Gemini (`{synthesis.model_name}`)"
        if synthesis.mode == "gemini"
        else "Deterministic (`--no-llm`)"
    )

    lines: list[str] = [
        f"# Technical Diligence Brief: `{repo.full_name}`",
        "",
        (
            f"**Repository:** {repo.html_url}  \n"
            f"**Snapshot:** {repo.stars:,} stars · {repo.forks:,} forks · "
            f"{repo.open_issues_count:,} open issues · "
            f"License: `{repo.license_spdx or 'Unspecified'}` · "
            f"Collected: `{collected_str}`  \n"
            f"**Synthesis Mode:** {mode_label}"
        ),
        "",
    ]

    if repo.description:
        lines.extend([f"> {repo.description}", ""])

    lines.extend(_render_truncation_block(evidence.truncation_warnings))

    if synthesis.citation_warnings:
        lines.append("> [!NOTE]")
        for cw in synthesis.citation_warnings:
            lines.append(f"> {cw}")
        lines.append("")

    # 1. Executive Verdict
    lines.extend(
        [
            "## 1. Executive Verdict",
            "",
            f"**{synthesis.verdict_headline}**",
            "",
            synthesis.executive_verdict,
            "",
            "**Technical Moat & Architecture Signals:**",
        ]
    )
    for sig in synthesis.technical_moat_signals:
        lines.append(f"- {sig}")

    if arch.systems_infra_dependencies or arch.llm_sdk_dependencies:
        infra_str = (
            ", ".join(f"`{d}`" for d in arch.systems_infra_dependencies[:8]) or "_none detected_"
        )
        llm_str = ", ".join(f"`{d}`" for d in arch.llm_sdk_dependencies[:8]) or "_none detected_"
        lines.append(f"- **Core systems/runtime deps:** {infra_str}")
        lines.append(f"- **Upstream LLM SDK deps:** {llm_str}")
    lines.append("")

    # 2. Deterministic Metrics Table (ALWAYS injected from Stage 1 — NEVER LLM-generated)
    lines.extend(
        [
            "## 2. Verified Engineering Metrics (Stage 1 — Deterministic)",
            "",
            "| Dimension | Verified Signal (GitHub REST API) |",
            "| :--- | :--- |",
            f"| **Commit Velocity** | {_escape_md_cell(_fmt_commit_velocity(evidence))} |",
            f"| **Release Cadence** | {_escape_md_cell(_fmt_release_cadence(evidence))} |",
            f"| **PR Velocity** | {_escape_md_cell(_fmt_pr_velocity(evidence))} |",
            f"| **Issue Resolution** | {_escape_md_cell(_fmt_issue_velocity(evidence))} |",
            f"| **Bus Factor & Concentration** | {_escape_md_cell(_fmt_bus_factor(evidence))} |",
            f"| **External Contributor PRs** | {_escape_md_cell(_fmt_external_prs(evidence))} |",
            f"| **Hype vs. Substance** | {_escape_md_cell(_fmt_hype_ratio(evidence))} |",
            f"| **Architecture & Stack** | {_escape_md_cell(_fmt_stack(evidence))} |",
            "",
        ]
    )

    # 3. Production Failure Modes
    lines.extend(["## 3. Production Failure Modes (Verified Open Issues)", ""])
    if synthesis.mode == "gemini" and synthesis.production_failure_themes:
        for theme in synthesis.production_failure_themes:
            url_links = ", ".join(
                f"[#{u.rstrip('/').split('/')[-1]}]({u})" for u in theme.cited_issue_urls
            )
            suffix = f" ({url_links})" if url_links else ""
            lines.append(f"- **{theme.theme}:** {theme.impact}{suffix}")
        lines.append("")

    if evidence.failure_modes:
        lines.extend(
            [
                "| Issue | Production Failure / Bug Title | Reactions | Comments | Labels |",
                "| :--- | :--- | :---: | :---: | :--- |",
            ]
        )
        for issue in evidence.failure_modes[:6]:
            title_cell = _escape_md_cell(issue.title[:88] + ("…" if len(issue.title) > 88 else ""))
            labels_cell = _escape_md_cell(", ".join(issue.labels[:3]) or "—")
            lines.append(
                f"| [#{issue.number}]({issue.html_url}) | {title_cell} | "
                f"{issue.reactions_total} | {issue.comments} | `{labels_cell}` |"
            )
        lines.append("")
    else:
        lines.extend(
            [
                "_No open high-engagement bug or failure-mode issues surfaced "
                "in the sampled window._",
                "",
            ]
        )

    # 4. Red Flags & Human Verification Gate
    lines.extend(["## 4. Red Flags & Claims Requiring Human Verification", ""])
    for flag in synthesis.red_flags_and_verification_gates:
        lines.append(f"- [ ] {flag}")
    lines.append("")

    # 5. Five Hard Technical Questions
    lines.extend(["## 5. Five Hard Technical Questions to Ask the Founder", ""])
    for idx, question in enumerate(synthesis.founder_questions[:5], start=1):
        lines.append(f"{idx}. {question}")
    lines.append("")

    # Reproducibility Footer
    auth_state = "authenticated" if evidence.rate_limit.authenticated else "unauthenticated"
    rem = evidence.rate_limit.remaining
    rem_str = str(rem) if rem is not None else "N/A"
    lines.extend(
        [
            "---",
            (
                f"*Generated by `repo-diligence` v{__version__} · Stage 1 metrics "
                f"deterministically verified via GitHub REST API ({auth_state}, "
                f"remaining quota: {rem_str}) · Zero LLM-generated statistics.*"
            ),
            "",
        ]
    )

    return "\n".join(lines)


def render_comparison_report(
    comparison: ComparisonEvidence,
    synthesis: ComparisonSynthesis,
) -> str:
    """Render a head-to-head Comparative Technical Diligence Brief in Markdown."""
    a = comparison.repo_a
    b = comparison.repo_b
    collected_str = comparison.collected_at.strftime("%Y-%m-%d %H:%M UTC")
    mode_label = (
        f"Gemini (`{synthesis.model_name}`)"
        if synthesis.mode == "gemini"
        else "Deterministic (`--no-llm`)"
    )

    lines: list[str] = [
        f"# Comparative Technical Diligence: `{a.repo.full_name}` vs. `{b.repo.full_name}`",
        "",
        (
            f"**Repos:** [{a.repo.full_name}]({a.repo.html_url}) vs. "
            f"[{b.repo.full_name}]({b.repo.html_url})  \n"
            f"**Collected:** `{collected_str}` · **Synthesis Mode:** {mode_label}"
        ),
        "",
    ]

    if a.truncation_warnings:
        lines.extend(
            _render_truncation_block(a.truncation_warnings, prefix=f" ({a.repo.full_name})")
        )
    if b.truncation_warnings:
        lines.extend(
            _render_truncation_block(b.truncation_warnings, prefix=f" ({b.repo.full_name})")
        )

    if synthesis.citation_warnings:
        lines.append("> [!NOTE]")
        for cw in synthesis.citation_warnings:
            lines.append(f"> {cw}")
        lines.append("")

    # 1. Executive Verdict
    lines.extend(
        [
            "## 1. Executive Comparison Verdict",
            "",
            f"**{synthesis.verdict_headline}**",
            "",
            synthesis.executive_verdict,
            "",
        ]
    )

    # 2. Deterministic Side-by-Side Metrics Table
    rows = [
        (
            "Stars / Forks",
            f"{a.repo.stars:,} / {a.repo.forks:,}",
            f"{b.repo.stars:,} / {b.repo.forks:,}",
        ),
        (
            "License",
            f"`{a.repo.license_spdx or 'Unspecified'}`",
            f"`{b.repo.license_spdx or 'Unspecified'}`",
        ),
        ("Commit Velocity", _fmt_commit_velocity(a), _fmt_commit_velocity(b)),
        ("Release Cadence", _fmt_release_cadence(a), _fmt_release_cadence(b)),
        ("PR Velocity", _fmt_pr_velocity(a), _fmt_pr_velocity(b)),
        ("Issue Resolution", _fmt_issue_velocity(a), _fmt_issue_velocity(b)),
        ("Bus Factor", _fmt_bus_factor(a), _fmt_bus_factor(b)),
        ("External PRs", _fmt_external_prs(a), _fmt_external_prs(b)),
        ("Hype vs. Substance", _fmt_hype_ratio(a), _fmt_hype_ratio(b)),
        ("Architecture & Stack", _fmt_stack(a), _fmt_stack(b)),
    ]
    lines.extend(
        [
            "## 2. Verified Side-by-Side Metrics (Stage 1 — Deterministic)",
            "",
            f"| Dimension | `{a.repo.full_name}` | `{b.repo.full_name}` |",
            "| :--- | :--- | :--- |",
        ]
    )
    for label, val_a, val_b in rows:
        lines.append(
            f"| **{label}** | {_escape_md_cell(val_a)} | {_escape_md_cell(val_b)} |"
        )
    lines.append("")

    # 3. Key Technical Differentials
    lines.extend(["## 3. Key Technical Differentials", ""])
    for diff in synthesis.key_differentials:
        lines.append(f"- {diff}")
    lines.append("")

    # 4. Production Failure Modes Comparison
    lines.extend(["## 4. Production Failure Modes (Verified Open GitHub Issues)", ""])
    for bundle in (a, b):
        lines.append(f"### `{bundle.repo.full_name}`")
        if bundle.failure_modes:
            for issue in bundle.failure_modes[:4]:
                title_short = issue.title[:92] + ("…" if len(issue.title) > 92 else "")
                lines.append(
                    f"- [#{issue.number}]({issue.html_url}) **{title_short}** "
                    f"({issue.reactions_total} reactions, {issue.comments} comments)"
                )
        else:
            lines.append("- _No high-engagement open failure issues sampled._")
        lines.append("")

    # 5. Red Flags & Human Verification Gate
    lines.extend(["## 5. Red Flags & Claims Requiring Human Verification", ""])
    for flag in synthesis.red_flags_and_verification_gates:
        lines.append(f"- [ ] {flag}")
    lines.append("")

    # 6. Five Comparative Questions
    lines.extend(["## 6. Five Comparative Technical Questions for Both Teams", ""])
    for idx, q in enumerate(synthesis.comparative_founder_questions[:5], start=1):
        lines.append(f"{idx}. {q}")
    lines.append("")

    lines.extend(
        [
            "---",
            (
                f"*Generated by `repo-diligence` v{__version__} · All comparative metrics "
                f"deterministically verified from GitHub REST API.*"
            ),
            "",
        ]
    )

    return "\n".join(lines)
