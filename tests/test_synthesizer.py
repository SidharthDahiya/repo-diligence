"""Tests for Stage 2 synthesis, post-LLM citation verification gate, and fallback logic."""

from __future__ import annotations

import json
from types import SimpleNamespace

from repo_diligence.analyzer import build_evidence_bundle
from repo_diligence.models import ComparisonEvidence
from repo_diligence.synthesizer import (
    synthesize_comparison,
    synthesize_single,
)
from tests.conftest import FIXED_NOW


class _FakeGeminiClient:
    def __init__(self, response_payload: dict | Exception) -> None:
        self._payload = response_payload
        self.models = self

    def generate_content(self, **_kwargs):
        if isinstance(self._payload, Exception):
            raise self._payload
        return SimpleNamespace(text=json.dumps(self._payload))


def test_gemini_synthesis_drops_hallucinated_issue_urls(sample_raw_repo_data) -> None:
    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    real_url = evidence.failure_modes[0].html_url
    fake_url = "https://github.com/acme/engine/issues/999999"

    fake_client = _FakeGeminiClient(
        {
            "verdict_headline": "Real Systems Runtime — Strong Observability Core",
            "executive_verdict": "Acme Engine pairs Rust + Python runtime code with ClickHouse.",
            "technical_moat_signals": ["Rust + Python hybrid runtime", "Native OTLP ingestion"],
            "production_failure_themes": [
                {
                    "theme": "ClickHouse flush memory pressure",
                    "impact": "Workers OOM under concurrent load.",
                    "cited_issue_urls": [real_url, fake_url],
                }
            ],
            "red_flags_and_verification_gates": ["Validate self-hosted ClickHouse ops overhead."],
            "founder_questions": ["Q1?", "Q2?", "Q3?", "Q4?", "Q5?"],
        }
    )

    synthesis = synthesize_single(
        evidence,
        use_llm=True,
        model="gemini-3.5-flash",
        api_key="test-key",
        genai_client=fake_client,
    )

    assert synthesis.mode == "gemini"
    assert synthesis.production_failure_themes[0].cited_issue_urls == [real_url]
    assert len(synthesis.citation_warnings) == 1
    assert fake_url in synthesis.citation_warnings[0]
    assert len(synthesis.founder_questions) == 5


def test_missing_api_key_falls_back_cleanly_to_deterministic(
    sample_raw_repo_data, monkeypatch
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)

    synthesis = synthesize_single(evidence, use_llm=True)
    assert synthesis.mode == "deterministic"
    assert len(synthesis.founder_questions) == 5
    assert any("GEMINI_API_KEY" in w for w in synthesis.citation_warnings)


def test_gemini_runtime_error_falls_back_cleanly(sample_raw_repo_data) -> None:
    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    failing_client = _FakeGeminiClient(RuntimeError("upstream 503"))

    synthesis = synthesize_single(
        evidence,
        use_llm=True,
        api_key="test-key",
        genai_client=failing_client,
        sleep_fn=lambda _: None,
    )
    assert synthesis.mode == "deterministic"
    assert any("upstream 503" in w for w in synthesis.citation_warnings)


def test_gemini_retries_and_recovers_on_fallback_model(sample_raw_repo_data) -> None:
    evidence = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    real_url = evidence.failure_modes[0].html_url
    calls: list[str] = []

    class _FallbackClient:
        def __init__(self) -> None:
            self.models = self

        def generate_content(self, **kwargs):
            mdl = kwargs["model"]
            calls.append(mdl)
            if mdl == "gemini-3.5-flash":
                raise RuntimeError("503 UNAVAILABLE")
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "verdict_headline": "Recovered on fallback model",
                        "executive_verdict": "Grounded verdict.",
                        "technical_moat_signals": ["Rust runtime"],
                        "production_failure_themes": [
                            {
                                "theme": "OOM crash",
                                "impact": "Flush spike.",
                                "cited_issue_urls": [real_url],
                            }
                        ],
                        "red_flags_and_verification_gates": ["Verify locally."],
                        "founder_questions": ["Q1?", "Q2?", "Q3?", "Q4?", "Q5?"],
                    }
                )
            )

    synthesis = synthesize_single(
        evidence,
        use_llm=True,
        model="gemini-3.5-flash",
        api_key="test-key",
        genai_client=_FallbackClient(),
        sleep_fn=lambda _: None,
    )
    assert synthesis.mode == "gemini"
    assert synthesis.model_name == "gemini-3.5-flash-lite"
    assert "gemini-3.5-flash-lite" in calls


def test_deterministic_comparison_synthesis(sample_raw_repo_data) -> None:
    ev_a = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    sample_raw_repo_data.repo_payload["full_name"] = "rival/wrapper"
    sample_raw_repo_data.repo_payload["name"] = "wrapper"
    sample_raw_repo_data.languages = {"Python": 12_000}
    sample_raw_repo_data.manifests = {"requirements.txt": "openai>=1.0\nlangchain>=0.2\n"}
    ev_b = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)

    comp = ComparisonEvidence(collected_at=FIXED_NOW, repo_a=ev_a, repo_b=ev_b)
    syn = synthesize_comparison(comp, use_llm=False)

    assert syn.mode == "deterministic"
    assert "acme/engine" in syn.verdict_headline
    assert len(syn.comparative_founder_questions) == 5


def test_gemini_comparison_synthesis_structured_output(sample_raw_repo_data) -> None:
    ev_a = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    ev_b = ev_a.model_copy(
        deep=True,
        update={"repo": ev_a.repo.model_copy(update={"full_name": "rival/engine"})},
    )
    comp = ComparisonEvidence(collected_at=FIXED_NOW, repo_a=ev_a, repo_b=ev_b)
    fake_client = _FakeGeminiClient(
        {
            "verdict_headline": "Tight Race — Architecture Parity, Velocity Favors Repo A",
            "executive_verdict": "Both teams ship real runtime code.",
            "key_differentials": ["Rust core parity", "Similar OTLP pipelines"],
            "red_flags_and_verification_gates": ["Run local throughput benchmark."],
            "comparative_founder_questions": ["Q1?", "Q2?", "Q3?", "Q4?", "Q5?"],
        }
    )

    syn = synthesize_comparison(
        comp,
        use_llm=True,
        model="gemini-3.5-flash",
        api_key="test-key",
        genai_client=fake_client,
    )
    assert syn.mode == "gemini"
    assert len(syn.comparative_founder_questions) == 5
