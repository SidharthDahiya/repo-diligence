"""Tests for the thin FastAPI editorial web layer (`repo_diligence.web`)."""

from __future__ import annotations

from pathlib import Path

import httpx
import respx
from fastapi.testclient import TestClient

from repo_diligence.analyzer import build_evidence_bundle
from repo_diligence.github_client import GITHUB_API_BASE
from repo_diligence.renderer import render_single_report
from repo_diligence.synthesizer import synthesize_deterministic
from repo_diligence.web import (
    ExampleBriefItem,
    SingleBriefResponse,
    clear_examples_cache,
    create_app,
)
from tests.conftest import FIXED_NOW
from tests.test_cli import _mock_repo_endpoints


def test_index_and_health_include_security_headers() -> None:
    client = TestClient(create_app())

    resp = client.get("/")
    assert resp.status_code == 200
    assert "<title>Repo Diligence</title>" in resp.text
    assert "/static/favicon.svg" in resp.text
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"

    fav = client.get("/favicon.ico")
    assert fav.status_code == 200
    assert "<svg" in fav.text

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"


def test_api_examples_serves_precomputed_bundles(
    tmp_path: Path, sample_raw_repo_data, monkeypatch
) -> None:
    bundles_dir = tmp_path / "bundles"
    bundles_dir.mkdir(parents=True)

    ev = build_evidence_bundle(sample_raw_repo_data, collected_at=FIXED_NOW)
    syn = synthesize_deterministic(ev)
    md = render_single_report(ev, syn)
    item = ExampleBriefItem(
        id="acme-engine",
        label="acme/engine",
        category="Observability",
        kind="single",
        payload=SingleBriefResponse(evidence=ev, synthesis=syn, markdown=md),
    )
    (bundles_dir / "01-acme.json").write_text(item.model_dump_json(), encoding="utf-8")

    monkeypatch.setenv("REPO_DILIGENCE_EXAMPLES_DIR", str(tmp_path))
    clear_examples_cache()
    try:
        client = TestClient(create_app())
        resp = client.get("/api/examples")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["examples"]) == 1
        assert body["examples"][0]["id"] == "acme-engine"
        assert body["examples"][0]["payload"]["evidence"]["repo"]["full_name"] == "acme/engine"
    finally:
        clear_examples_cache()


@respx.mock
def test_api_analyze_defaults_to_deterministic_even_if_server_gemini_env_set(
    monkeypatch,
) -> None:
    # Public hosting safety: server GEMINI_API_KEY must NEVER be burned by live web requests
    # unless the caller explicitly provides their own BYOK `gemini_api_key`.
    monkeypatch.setenv("GEMINI_API_KEY", "server-secret-should-not-be-used")
    _mock_repo_endpoints("acme", "engine")

    client = TestClient(create_app())
    resp = client.post("/api/analyze", json={"repo": "acme/engine", "max_pages": 2})

    assert resp.status_code == 200
    data = resp.json()
    assert data["kind"] == "single"
    assert data["synthesis"]["mode"] == "deterministic"
    assert data["evidence"]["repo"]["full_name"] == "acme/engine"
    assert "server-secret-should-not-be-used" not in resp.text


@respx.mock
def test_api_compare_returns_structured_comparison() -> None:
    _mock_repo_endpoints("acme", "alpha", stars=4200)
    _mock_repo_endpoints("acme", "beta", stars=1900)

    client = TestClient(create_app())
    resp = client.post(
        "/api/compare",
        json={"repo_a": "acme/alpha", "repo_b": "acme/beta", "max_pages": 2},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["kind"] == "compare"
    assert data["comparison"]["repo_a"]["repo"]["full_name"] == "acme/alpha"
    assert data["comparison"]["repo_b"]["repo"]["full_name"] == "acme/beta"
    assert "`acme/alpha` vs. `acme/beta`" in data["markdown"]


@respx.mock
def test_api_error_status_mapping() -> None:
    client = TestClient(create_app())

    bad = client.post("/api/analyze", json={"repo": "not-a-valid-repo"})
    assert bad.status_code == 400

    respx.get(f"{GITHUB_API_BASE}/repos/acme/missing").mock(
        return_value=httpx.Response(404, json={"message": "Not Found"})
    )
    missing = client.post("/api/analyze", json={"repo": "acme/missing"})
    assert missing.status_code == 404
