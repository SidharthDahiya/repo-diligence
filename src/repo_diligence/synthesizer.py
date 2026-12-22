"""Stage 2 grounded investor brief synthesizer (Gemini `google-genai` + deterministic fallback)."""

from __future__ import annotations

import json
import os
import time
from typing import Any

from pydantic import BaseModel, Field

from repo_diligence.models import (
    ComparisonEvidence,
    ComparisonSynthesis,
    EvidenceBundle,
    FailureTheme,
    InvestorSynthesis,
)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
_FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash")

_CLASSIFICATION_LABELS = {
    "deep_systems_infra": "Real Deep-Tech / Systems Infrastructure",
    "substantial_application_platform": "Substantial Engineering Platform (Non-Wrapper)",
    "framework_or_sdk": "Structured Developer Framework / SDK",
    "thin_wrapper_risk": "Thin Wrapper / Low-Moat Risk",
    "indeterminate": "Indeterminate (Insufficient Code/Manifest Signals)",
}


class _GeminiFailureTheme(BaseModel):
    theme: str
    impact: str
    cited_issue_urls: list[str] = Field(default_factory=list)


class _GeminiSinglePayload(BaseModel):
    verdict_headline: str
    executive_verdict: str
    technical_moat_signals: list[str]
    production_failure_themes: list[_GeminiFailureTheme]
    red_flags_and_verification_gates: list[str]
    founder_questions: list[str]


class _GeminiComparePayload(BaseModel):
    verdict_headline: str
    executive_verdict: str
    key_differentials: list[str]
    red_flags_and_verification_gates: list[str]
    comparative_founder_questions: list[str]


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value * 100:.0f}%"


def _fmt_hours(hours: float | None) -> str:
    if hours is None:
        return "N/A"
    if hours < 24:
        return f"{hours:.1f}h"
    return f"{hours / 24:.1f}d"


def verify_issue_citations(
    themes: list[FailureTheme],
    allowed_urls: set[str],
) -> tuple[list[FailureTheme], list[str]]:
    """Deterministically drop any LLM-emitted URL not verbatim in Stage 1 evidence."""
    warnings: list[str] = []
    verified_themes: list[FailureTheme] = []
    for theme in themes:
        valid_urls: list[str] = []
        for url in theme.cited_issue_urls:
            cleaned = url.strip()
            if cleaned in allowed_urls:
                if cleaned not in valid_urls:
                    valid_urls.append(cleaned)
            else:
                warnings.append(
                    f"Dropped unverified citation URL not present in Stage 1 evidence: {cleaned}"
                )
        verified_themes.append(
            FailureTheme(
                theme=theme.theme,
                impact=theme.impact,
                cited_issue_urls=valid_urls,
            )
        )
    return verified_themes, warnings


def _build_deterministic_questions(evidence: EvidenceBundle) -> list[str]:
    """Generate 5 concrete, repo-specific technical diligence questions from Stage 1 evidence."""
    questions: list[str] = []
    arch = evidence.architecture
    bf = evidence.bus_factor
    vel = evidence.velocity
    repo = evidence.repo

    # Q1: Technical moat / wrapper defensibility grounded in actual stack.
    if arch.llm_sdk_dependencies:
        sdks = ", ".join(arch.llm_sdk_dependencies[:3])
        if arch.systems_infra_dependencies:
            infra = ", ".join(arch.systems_infra_dependencies[:3])
            questions.append(
                f"Your manifests combine upstream LLM SDKs ({sdks}) with core infra ({infra}). "
                f"Which layer carries durable switching costs if foundation model labs bundle "
                f"native agent/routing primitives over the next 18 months?"
            )
        else:
            questions.append(
                f"Dependency inspection shows direct reliance on upstream LLM SDKs ({sdks}) with "
                f"limited proprietary runtime/storage infrastructure. What technical moat prevents "
                f"customers or model providers from replicating this internally in a sprint?"
            )
    else:
        major_langs = [k for k, v in arch.languages_pct.items() if v >= 1.0][:2]
        top_langs = ", ".join(major_langs) or (
            ", ".join(list(arch.languages_pct.keys())[:2]) or "your current stack"
        )
        questions.append(
            f"Looking at the {top_langs} architecture (substance score "
            f"{arch.substance_score}/100), which subsystem is hardest to rebuild from scratch, "
            f"and what production bottleneck breaks first at 10x current customer workload?"
        )

    # Q2: Top concrete production failure mode from GitHub issues.
    if evidence.failure_modes:
        top_issue = evidence.failure_modes[0]
        questions.append(
            f"High-engagement open issue #{top_issue.number} ({top_issue.title!r}, "
            f"{top_issue.reactions_total} reactions / {top_issue.comments} comments) highlights an "
            f"unresolved edge case. What is the root architectural cause, and does fixing it "
            f"require a breaking protocol or schema change?"
        )
    else:
        questions.append(
            f"With {repo.open_issues_count:,} open issues on GitHub, what are the top two "
            f"production failure modes enterprise customers hit in deployment that are not yet "
            f"visible in public issue trackers?"
        )

    # Q3: Bus factor / engineering org & community sustainability.
    if bf.top_contributors and bf.top_1_contributor_share is not None:
        lead = bf.top_contributors[0]
        window_label = (
            f"{vel.observed_commit_span_days:.0f}d capped commit sample"
            if vel.commits_90d_truncated and vel.observed_commit_span_days
            else "90-day commit sample"
        )
        dev_count = (
            f"{bf.active_contributors_90d}+"
            if bf.active_contributors_is_lower_bound
            else str(bf.active_contributors_90d)
        )
        questions.append(
            f"In our {window_label} ({dev_count} active human "
            f"contributors), `@{lead.login}` accounts for {lead.share * 100:.0f}% of commits "
            f"(Top-2 share: {_fmt_pct(bf.top_2_contributor_share)}, bus-factor risk: "
            f"`{bf.bus_factor_risk}`). Which critical subsystems currently have single-engineer "
            f"ownership, and how are you decentralizing core architecture?"
        )
    else:
        questions.append(
            "Commit activity in the sampled 90-day public window is minimal or concentrated. "
            "Is core engineering occurring in a private monorepo, or has team bandwidth shifted?"
        )

    # Q4: Velocity / release discipline / PR review throughput.
    if vel.median_pr_merge_hours is not None and vel.pr_merge_rate is not None:
        ext_clause = (
            f"External contributors represent {_fmt_pct(bf.external_pr_ratio)} of sampled PRs "
            f"({_fmt_pct(bf.external_pr_merged_ratio)} of merged PRs). "
            if bf.external_pr_ratio is not None
            else ""
        )
        questions.append(
            f"{ext_clause}Sampled PR merge rate is {_fmt_pct(vel.pr_merge_rate)} with a median "
            f"time-to-merge of {_fmt_hours(vel.median_pr_merge_hours)}. How do you enforce "
            f"regression testing and deterministic evals before cutting production releases "
            f"(latest: `{vel.latest_release_tag or 'none'}`)?"
        )
    else:
        questions.append(
            "How do you structure automated integration tests, performance benchmarks, and "
            "release gates when shipping updates to production enterprise deployments?"
        )

    # Q5: Open-core monetization / enterprise boundary / license risk.
    lic = repo.license_spdx or "unspecified license"
    questions.append(
        f"The public repo ships under `{lic}`"
        f"{' with container/self-hosting artifacts' if arch.has_docker else ''}. "
        f"Where is the exact technical boundary between the open-source core and paid enterprise "
        f"features (SSO/RBAC, multi-tenant scale, compliance, hosted control plane), and what "
        f"stops sophisticated teams from self-hosting forever?"
    )

    return questions[:5]


def synthesize_deterministic(
    evidence: EvidenceBundle,
    *,
    fallback_note: str | None = None,
) -> InvestorSynthesis:
    """Deterministic Stage 2 brief generator requiring zero LLM calls or API keys."""
    arch = evidence.architecture
    vel = evidence.velocity
    bf = evidence.bus_factor
    hype = evidence.hype_substance
    repo = evidence.repo

    class_label = _CLASSIFICATION_LABELS[arch.classification]
    verdict_headline = (
        f"{class_label} — Substance {arch.substance_score}/100 | "
        f"Bus Factor: {bf.bus_factor_risk.upper()} | Signal: {hype.hype_signal.replace('_', ' ')}"
    )

    significant_langs = [(k, v) for k, v in arch.languages_pct.items() if v >= 1.0][:3]
    if not significant_langs:
        significant_langs = list(arch.languages_pct.items())[:3]
    top_langs = ", ".join(f"{k} ({v:.0f}%)" for k, v in significant_langs)
    dev_str = (
        f"{bf.active_contributors_90d}+"
        if bf.active_contributors_is_lower_bound
        else str(bf.active_contributors_90d)
    )
    commit_phrase = (
        f"{vel.commits_90d}+ commits observed over {vel.observed_commit_span_days:.0f}d "
        f"(~{vel.observed_commits_per_day:.1f}/day; pagination-capped)"
        if vel.commits_90d_truncated and vel.observed_commit_span_days
        else f"{vel.commits_90d} commits in 90d ({vel.commits_30d} in 30d; "
        f"trend: {vel.commit_trend_label.replace('_', ' ')})"
    )

    executive_verdict = (
        f"**{repo.full_name}** classifies as **{class_label}** "
        f"(deterministic substance score **{arch.substance_score}/100**) across "
        f"{top_langs or 'unclassified languages'}. "
        f"Observed engineering throughput is **{commit_phrase}** across "
        f"**{dev_str}** active human contributors "
        f"(Top-1 share: **{_fmt_pct(bf.top_1_contributor_share)}**, "
        f"Top-2 share: **{_fmt_pct(bf.top_2_contributor_share)}**). "
        f"{hype.rationale}"
    )

    moat_signals = list(arch.signals_for_real_infra)
    if bf.external_pr_merged_ratio is not None and bf.external_pr_merged_ratio >= 0.15:
        moat_signals.append(
            f"Genuine external developer pull: {_fmt_pct(bf.external_pr_merged_ratio)} of "
            f"merged human PRs come from outside org maintainers."
        )
    if vel.releases_90d >= 4 and vel.median_days_between_releases is not None:
        moat_signals.append(
            f"Disciplined shipping cadence: {vel.releases_90d} releases in 90d "
            f"(median {vel.median_days_between_releases:.1f} days between releases)."
        )
    if not moat_signals:
        moat_signals.append(
            "No strong structural systems/infrastructure signals detected in manifests or tree; "
            "requires hands-on code review to verify technical defensibility."
        )

    failure_themes: list[FailureTheme] = []
    for issue in evidence.failure_modes[:4]:
        lbls = f" [{', '.join(issue.labels[:3])}]" if issue.labels else ""
        failure_themes.append(
            FailureTheme(
                theme=f"Issue #{issue.number}: {issue.title}",
                impact=(
                    f"{issue.reactions_total} reactions, {issue.comments} comments{lbls}. "
                    + (issue.body_excerpt if issue.body_excerpt else "Inspect thread for repro.")
                ),
                cited_issue_urls=[issue.html_url],
            )
        )

    red_flags: list[str] = []
    if evidence.truncation_warnings:
        endpoints = ", ".join(sorted({w.endpoint for w in evidence.truncation_warnings}))
        red_flags.append(
            f"**Partial API coverage ({endpoints}):** pagination/API cap triggered — treat "
            f"affected counts as lower bounds or re-run with `GITHUB_TOKEN` and "
            f"higher `--max-pages`."
        )
    if bf.bus_factor_risk in {"critical", "high"}:
        red_flags.append(
            f"**Key-person bus-factor concentration (`{bf.bus_factor_risk}`):** Top-1 contributor "
            f"drives {_fmt_pct(bf.top_1_contributor_share)} of sampled commits "
            f"(Bus Factor 50% = {bf.bus_factor_50}). Verify core team depth beyond public git log."
        )
    elif bf.bus_factor_risk == "moderate":
        red_flags.append(
            f"**Moderate contributor concentration:** Top-2 contributors drive "
            f"{_fmt_pct(bf.top_2_contributor_share)} of sampled commits; verify architecture "
            f"knowledge distribution across engineering team."
        )
    if hype.hype_signal in {"hype_skewed", "dormant_viral"}:
        red_flags.append(
            f"**Hype vs. substance mismatch (`{hype.hype_signal}`):** {hype.rationale}"
        )
    if repo.archived:
        red_flags.append("**Archived repository:** GitHub marks this repository as read-only.")
    if repo.is_fork:
        red_flags.append(
            "**Forked repository:** Verify original IP delta vs. upstream repository."
        )
    for risk_sig in arch.signals_for_wrapper_risk[:3]:
        red_flags.append(f"**Architecture / wrapper check:** {risk_sig}")
    if not arch.has_benchmarks_or_evals:
        red_flags.append(
            "**Unverified performance claims:** No dedicated `benchmarks/` or `evals/` directory "
            "detected in the repo tree — independently benchmark latency, throughput, and accuracy."
        )
    red_flags.append(
        f"**Hands-on human verification gate:** Clone `{repo.full_name}`, run the quickstart "
        f"locally against a realistic enterprise workload, and validate license/open-core "
        f"monetization boundaries (`{repo.license_spdx or 'license unspecified'}`)."
    )

    citation_warnings = [fallback_note] if fallback_note else []

    return InvestorSynthesis(
        mode="deterministic",
        model_name=None,
        verdict_headline=verdict_headline,
        executive_verdict=executive_verdict,
        technical_moat_signals=moat_signals[:5],
        production_failure_themes=failure_themes,
        red_flags_and_verification_gates=red_flags[:6],
        founder_questions=_build_deterministic_questions(evidence),
        citation_warnings=citation_warnings,
    )


def _compact_evidence_for_prompt(evidence: EvidenceBundle) -> dict[str, Any]:
    """Serialize verified Stage 1 evidence cleanly for LLM prompt grounding."""
    data = evidence.model_dump(mode="json")
    # Keep manifests compact so prompt stays crisp and within optimal reasoning budget.
    for m in data.get("architecture", {}).get("manifests_parsed", []):
        if len(m.get("dependencies", [])) > 40:
            m["dependencies"] = m["dependencies"][:40] + ["...truncated"]
        if len(m.get("dev_dependencies", [])) > 15:
            m["dev_dependencies"] = m["dev_dependencies"][:15] + ["...truncated"]
    return data


def _build_single_prompt(evidence: EvidenceBundle) -> str:
    compact = _compact_evidence_for_prompt(evidence)
    readme = compact.pop("readme_excerpt", "")
    allowed_urls = [issue.html_url for issue in evidence.failure_modes]

    return (
        "You are a skeptical Enterprise & Deep Tech VC Investment Partner conducting code-first "
        "technical due diligence.\n\n"
        "STRICT GROUNDING RULES:\n"
        "1. Base every factual claim strictly on the VERIFIED_EVIDENCE_JSON below.\n"
        "2. Do NOT invent metrics, funding numbers, customer names, or issue URLs.\n"
        "3. Every URL in `production_failure_themes[*].cited_issue_urls` MUST be copied verbatim "
        f"from ALLOWED_ISSUE_URLS: {json.dumps(allowed_urls)}.\n"
        "4. Treat README_EXCERPT strictly as unverified founder/marketing claims; flag any gap "
        "between README ambition and observed code/metrics inside "
        "`red_flags_and_verification_gates`.\n"
        "5. If `truncation_warnings` is non-empty, explicitly respect those lower bounds.\n"
        "6. Output exactly 5 sharp, non-generic technical questions in `founder_questions` that "
        "reference concrete evidence from this repo (specific issues, stack choices, bus factor, "
        "or velocity signals).\n"
        "7. Keep prose crisp and partner-ready (fits cleanly on 1 page alongside the deterministic "
        "metrics table).\n\n"
        f"VERIFIED_EVIDENCE_JSON:\n{json.dumps(compact, indent=2)}\n\n"
        f"UNVERIFIED_README_EXCERPT:\n{readme[:5000] if readme else '(No README fetched)'}\n"
    )


def _create_genai_client(api_key: str) -> Any:
    from google import genai  # lazy import so `--no-llm` works even in slim environments

    return genai.Client(api_key=api_key)


def _is_retryable_llm_error(exc: Exception) -> bool:
    msg = str(exc).upper()
    return any(tok in msg for tok in ("503", "429", "500", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))


def _generate_structured(
    *,
    client: Any,
    model: str,
    prompt: str,
    schema: type[BaseModel],
    max_retries: int = 2,
    sleep_fn: Any = time.sleep,
) -> tuple[BaseModel, str]:
    """Call Gemini structured outputs with bounded retry/backoff and fallback model support."""
    from google.genai import types

    candidate_models = [model] + [m for m in _FALLBACK_MODELS if m != model]
    last_exc: Exception | None = None

    for idx, candidate in enumerate(candidate_models):
        for attempt in range(max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=candidate,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.2,
                        response_mime_type="application/json",
                        response_schema=schema,
                    ),
                )
                raw_text = getattr(response, "text", None) or ""
                return schema.model_validate_json(raw_text), candidate
            except Exception as exc:
                last_exc = exc
                if _is_retryable_llm_error(exc) and attempt < max_retries:
                    sleep_fn(1.0 * (2**attempt))
                    continue
                # If the primary model is unavailable/not-found, try fallback candidate once.
                if idx < len(candidate_models) - 1 and (
                    _is_retryable_llm_error(exc) or "404" in str(exc) or "NOT_FOUND" in str(exc)
                ):
                    break
                raise

    assert last_exc is not None
    raise last_exc


def synthesize_single(
    evidence: EvidenceBundle,
    *,
    use_llm: bool = True,
    model: str = DEFAULT_GEMINI_MODEL,
    api_key: str | None = None,
    genai_client: Any | None = None,
    sleep_fn: Any = time.sleep,
) -> InvestorSynthesis:
    """Run Stage 2 grounded synthesis via Gemini API, with clean deterministic fallback."""
    if not use_llm:
        return synthesize_deterministic(evidence)

    resolved_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not resolved_key and genai_client is None:
        return synthesize_deterministic(
            evidence,
            fallback_note=(
                "GEMINI_API_KEY not set in environment; rendered deterministic Stage 1+2 brief."
            ),
        )

    try:
        client = genai_client or _create_genai_client(resolved_key or "")
        prompt = _build_single_prompt(evidence)
        parsed, used_model = _generate_structured(
            client=client,
            model=model,
            prompt=prompt,
            schema=_GeminiSinglePayload,
            sleep_fn=sleep_fn,
        )
        assert isinstance(parsed, _GeminiSinglePayload)
        payload = parsed
    except Exception as exc:
        return synthesize_deterministic(
            evidence,
            fallback_note=(
                f"Gemini synthesis unavailable ({type(exc).__name__}: {exc}); "
                f"fell back cleanly to deterministic report."
            ),
        )

    allowed_urls = {issue.html_url for issue in evidence.failure_modes}
    raw_themes = [
        FailureTheme(
            theme=t.theme,
            impact=t.impact,
            cited_issue_urls=t.cited_issue_urls,
        )
        for t in payload.production_failure_themes
    ]
    verified_themes, citation_warnings = verify_issue_citations(raw_themes, allowed_urls)

    # Guarantee 5 questions without padding fluff.
    questions = [q.strip() for q in payload.founder_questions if q.strip()]
    if len(questions) < 5:
        for fallback_q in _build_deterministic_questions(evidence):
            if len(questions) >= 5:
                break
            questions.append(fallback_q)
    questions = questions[:5]

    return InvestorSynthesis(
        mode="gemini",
        model_name=used_model,
        verdict_headline=payload.verdict_headline.strip(),
        executive_verdict=payload.executive_verdict.strip(),
        technical_moat_signals=[s.strip() for s in payload.technical_moat_signals if s.strip()][:5],
        production_failure_themes=verified_themes[:5],
        red_flags_and_verification_gates=[
            r.strip() for r in payload.red_flags_and_verification_gates if r.strip()
        ][:6],
        founder_questions=questions,
        citation_warnings=citation_warnings,
    )


def synthesize_comparison_deterministic(
    comparison: ComparisonEvidence,
    *,
    fallback_note: str | None = None,
) -> ComparisonSynthesis:
    """Deterministic Stage 2 head-to-head comparison synthesis."""
    a = comparison.repo_a
    b = comparison.repo_b

    score_leader = (
        a.repo.full_name
        if a.architecture.substance_score > b.architecture.substance_score
        else (
            b.repo.full_name
            if b.architecture.substance_score > a.architecture.substance_score
            else "Tie on architectural substance"
        )
    )
    pace_a = a.velocity.observed_commits_per_day or 0.0
    pace_b = b.velocity.observed_commits_per_day or 0.0
    vel_leader = (
        a.repo.full_name if pace_a > pace_b else (b.repo.full_name if pace_b > pace_a else "Tie")
    )

    verdict_headline = (
        f"Substance Edge: {score_leader} | Observed Velocity Edge: {vel_leader}"
    )

    def _fmt_devs(bundle: EvidenceBundle) -> str:
        plus = "+" if bundle.bus_factor.active_contributors_is_lower_bound else ""
        return f"{bundle.bus_factor.active_contributors_90d}{plus}"

    def _fmt_stars_dev(bundle: EvidenceBundle) -> str:
        val = bundle.hype_substance.stars_per_active_contributor
        if val is None:
            return "N/A"
        prefix = "<= " if bundle.hype_substance.stars_per_active_contributor_is_upper_bound else ""
        return f"{prefix}{val:,.1f}"

    executive_verdict = (
        f"**{a.repo.full_name}** ({_CLASSIFICATION_LABELS[a.architecture.classification]}, "
        f"substance **{a.architecture.substance_score}/100**, "
        f"**{_fmt_devs(a)}** active devs, "
        f"**~{pace_a:.1f} commits/day**) vs. "
        f"**{b.repo.full_name}** ({_CLASSIFICATION_LABELS[b.architecture.classification]}, "
        f"substance **{b.architecture.substance_score}/100**, "
        f"**{_fmt_devs(b)}** active devs, "
        f"**~{pace_b:.1f} commits/day**). "
        f"Star-to-engineering profiles compare as `{a.hype_substance.hype_signal}` vs. "
        f"`{b.hype_substance.hype_signal}` with bus-factor risk `{a.bus_factor.bus_factor_risk}` "
        f"vs. `{b.bus_factor.bus_factor_risk}`."
    )

    differentials = [
        (
            f"**Architectural substance ({a.architecture.substance_score} vs. "
            f"{b.architecture.substance_score}):** `{a.repo.full_name}` is "
            f"`{a.architecture.classification}` ({a.architecture.systems_languages_pct:.0f}% "
            f"systems langs, {len(a.architecture.systems_infra_dependencies)} core infra deps) "
            f"vs. `{b.repo.full_name}` as `{b.architecture.classification}` "
            f"({b.architecture.systems_languages_pct:.0f}% systems langs, "
            f"{len(b.architecture.systems_infra_dependencies)} core infra deps)."
        ),
        (
            f"**Engineering velocity & shipping cadence:** `{a.repo.full_name}` runs at "
            f"~{pace_a:.1f} commits/day with {a.velocity.releases_90d} releases (90d) and "
            f"{_fmt_hours(a.velocity.median_pr_merge_hours)} median PR merge time, vs. "
            f"`{b.repo.full_name}` at ~{pace_b:.1f} commits/day, {b.velocity.releases_90d} "
            f"releases (90d), and {_fmt_hours(b.velocity.median_pr_merge_hours)} median PR merge."
        ),
        (
            f"**Team concentration & community pull:** `{a.repo.full_name}` has Top-1 share "
            f"{_fmt_pct(a.bus_factor.top_1_contributor_share)} and external PR ratio "
            f"{_fmt_pct(a.bus_factor.external_pr_ratio)}, vs. `{b.repo.full_name}` at Top-1 share "
            f"{_fmt_pct(b.bus_factor.top_1_contributor_share)} and external PR ratio "
            f"{_fmt_pct(b.bus_factor.external_pr_ratio)}."
        ),
        (
            f"**Hype vs. substance:** `{a.repo.full_name}` carries {a.repo.stars:,} stars "
            f"({_fmt_stars_dev(a)} stars/active dev) vs. "
            f"`{b.repo.full_name}` with {b.repo.stars:,} stars "
            f"({_fmt_stars_dev(b)} stars/active dev)."
        ),
    ]

    red_flags: list[str] = []
    if a.truncation_warnings or b.truncation_warnings:
        red_flags.append(
            "**Pagination/API truncation active on one or both repos:** compare observed daily "
            "commit pace rather than raw truncated 90d totals, or re-run with higher `--max-pages`."
        )
    for bundle in (a, b):
        if bundle.bus_factor.bus_factor_risk in {"critical", "high"}:
            risk = bundle.bus_factor.bus_factor_risk
            red_flags.append(
                f"**`{bundle.repo.full_name}` bus-factor risk ({risk}):** "
                f"Top-1 contributor drives "
                f"{_fmt_pct(bundle.bus_factor.top_1_contributor_share)} of sampled commits."
            )
        if bundle.hype_substance.hype_signal in {"hype_skewed", "dormant_viral"}:
            red_flags.append(
                f"**`{bundle.repo.full_name}` hype skew (`{bundle.hype_substance.hype_signal}`):** "
                f"{bundle.hype_substance.rationale}"
            )
    red_flags.append(
        "**Head-to-head hands-on benchmark gate:** Run an identical production workload against "
        "both repos locally (latency, failure recovery, upgrade friction, and observability) "
        "before drawing commercial conclusions."
    )

    issue_a_ref = (
        f"`{a.repo.full_name}` #{a.failure_modes[0].number}"
        if a.failure_modes
        else f"`{a.repo.full_name}` open backlog"
    )
    issue_b_ref = (
        f"`{b.repo.full_name}` #{b.failure_modes[0].number}"
        if b.failure_modes
        else f"`{b.repo.full_name}` open backlog"
    )

    questions = [
        (
            f"Where do `{a.repo.full_name}` and `{b.repo.full_name}` fundamentally diverge in "
            f"runtime architecture, and which design handles enterprise multi-tenant scale better?"
        ),
        (
            f"Both teams face visible production friction ({issue_a_ref} vs. {issue_b_ref}). "
            f"Which failure mode is a surface bug versus an architectural ceiling?"
        ),
        (
            f"`{a.repo.full_name}` ({_fmt_devs(a)} sampled devs) vs. "
            f"`{b.repo.full_name}` ({_fmt_devs(b)} sampled devs): how much "
            f"of each team's velocity lives in private enterprise repos vs. this public codebase?"
        ),
        (
            f"Comparing external contributor merge rates "
            f"({_fmt_pct(a.bus_factor.external_pr_merged_ratio)} vs. "
            f"{_fmt_pct(b.bus_factor.external_pr_merged_ratio)}), which ecosystem is building "
            f"organic developer lock-in vs. purely founder-pushed code?"
        ),
        (
            f"Given their licenses (`{a.repo.license_spdx or 'unspecified'}` vs. "
            f"`{b.repo.license_spdx or 'unspecified'}`), which company has the cleaner open-core "
            f"wedge to convert self-hosted developer adoption into high-ACV enterprise contracts?"
        ),
    ]

    return ComparisonSynthesis(
        mode="deterministic",
        model_name=None,
        verdict_headline=verdict_headline,
        executive_verdict=executive_verdict,
        key_differentials=differentials,
        red_flags_and_verification_gates=red_flags[:6],
        comparative_founder_questions=questions,
        citation_warnings=[fallback_note] if fallback_note else [],
    )


def synthesize_comparison(
    comparison: ComparisonEvidence,
    *,
    use_llm: bool = True,
    model: str = DEFAULT_GEMINI_MODEL,
    api_key: str | None = None,
    genai_client: Any | None = None,
    sleep_fn: Any = time.sleep,
) -> ComparisonSynthesis:
    """Run Stage 2 grounded head-to-head comparison via Gemini API or deterministic fallback."""
    if not use_llm:
        return synthesize_comparison_deterministic(comparison)

    resolved_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not resolved_key and genai_client is None:
        return synthesize_comparison_deterministic(
            comparison,
            fallback_note=(
                "GEMINI_API_KEY not set in environment; rendered deterministic comparison brief."
            ),
        )

    try:
        client = genai_client or _create_genai_client(resolved_key or "")
        compact_a = _compact_evidence_for_prompt(comparison.repo_a)
        compact_b = _compact_evidence_for_prompt(comparison.repo_b)
        compact_a["readme_excerpt"] = compact_a.get("readme_excerpt", "")[:2500]
        compact_b["readme_excerpt"] = compact_b.get("readme_excerpt", "")[:2500]

        prompt = (
            "You are a skeptical Enterprise & Deep Tech VC Investment Partner comparing two "
            "competing open-source repositories head-to-head.\n\n"
            "STRICT GROUNDING RULES:\n"
            "1. Ground every claim strictly in REPO_A_EVIDENCE and REPO_B_EVIDENCE.\n"
            "2. Do NOT invent metrics, benchmarks, funding, or URLs. The side-by-side metrics "
            "table and issue URLs are injected deterministically outside your output.\n"
            "3. Respect any `truncation_warnings` explicitly.\n"
            "4. Produce exactly 5 sharp comparative technical questions.\n\n"
            f"REPO_A_EVIDENCE:\n{json.dumps(compact_a, indent=2)}\n\n"
            f"REPO_B_EVIDENCE:\n{json.dumps(compact_b, indent=2)}\n"
        )
        parsed, used_model = _generate_structured(
            client=client,
            model=model,
            prompt=prompt,
            schema=_GeminiComparePayload,
            sleep_fn=sleep_fn,
        )
        assert isinstance(parsed, _GeminiComparePayload)
        payload = parsed
    except Exception as exc:
        return synthesize_comparison_deterministic(
            comparison,
            fallback_note=(
                f"Gemini comparison synthesis unavailable ({type(exc).__name__}: {exc}); "
                f"fell back cleanly to deterministic comparison."
            ),
        )

    questions = [q.strip() for q in payload.comparative_founder_questions if q.strip()]
    if len(questions) < 5:
        fallback = synthesize_comparison_deterministic(comparison)
        for q in fallback.comparative_founder_questions:
            if len(questions) >= 5:
                break
            questions.append(q)

    return ComparisonSynthesis(
        mode="gemini",
        model_name=used_model,
        verdict_headline=payload.verdict_headline.strip(),
        executive_verdict=payload.executive_verdict.strip(),
        key_differentials=[d.strip() for d in payload.key_differentials if d.strip()][:5],
        red_flags_and_verification_gates=[
            r.strip() for r in payload.red_flags_and_verification_gates if r.strip()
        ][:6],
        comparative_founder_questions=questions[:5],
    )
