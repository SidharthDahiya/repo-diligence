"""Tests for deterministic 1-page Markdown brief rendering (single & comparison)."""

from __future__ import annotations

from repo_diligence.analyzer import build_evidence_bundle
from repo_diligence.models import ComparisonEvidence
from repo_diligence.renderer import render_comparison_report, render_single_report
from repo_diligence.synthesizer import (
    synthesize_comparison_deterministic,
    synthesize_deterministic,
)
from tests.conftest import FIXED_NOW, make_truncation_warning


def test_single_markdown_renders_all_required_sections_and_truncation_alert(
    sample_raw_repo_data,
) -> None:
    sample_raw_repo_data.truncation_warnings = [make_truncation_warning("commits_90d")]
    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    synthesis = synthesize_deterministic(evidence)
    md = render_single_report(evidence, synthesis)

    # All 5 required sections + truncation banner + exact GitHub issue URLs.
    assert "# Technical Diligence Brief: `acme/engine`" in md
    assert "> [!WARNING]" in md
    assert "commits_90d" in md
    assert "## 1. Executive Verdict" in md
    assert "## 2. Verified Engineering Metrics (Stage 1 — Deterministic)" in md
    assert "## 3. Production Failure Modes (Verified Open Issues)" in md
    assert "## 4. Red Flags & Claims Requiring Human Verification" in md
    assert "## 5. Five Hard Technical Questions to Ask the Founder" in md
    assert "https://github.com/acme/engine/issues/1" in md
    assert "Zero LLM-generated statistics" in md


def test_comparison_markdown_renders_side_by_side_table(sample_raw_repo_data) -> None:
    ev_a = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    ev_b = ev_a.model_copy(
        deep=True,
        update={
            "repo": ev_a.repo.model_copy(
                update={
                    "full_name": "other/framework",
                    "html_url": "https://github.com/other/framework",
                }
            )
        },
    )
    comp = ComparisonEvidence(collected_at=FIXED_NOW, repo_a=ev_a, repo_b=ev_b)
    syn = synthesize_comparison_deterministic(comp)
    md = render_comparison_report(comp, syn)

    assert "# Comparative Technical Diligence: `acme/engine` vs. `other/framework`" in md
    assert "| Dimension | `acme/engine` | `other/framework` |" in md
    assert "## 6. Five Comparative Technical Questions for Both Teams" in md
