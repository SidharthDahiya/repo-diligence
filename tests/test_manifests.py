"""Tests for manifest parsing and wrapper-vs-real-systems architecture heuristics."""

from __future__ import annotations

from repo_diligence.manifests import (
    inspect_architecture,
    parse_cargo_toml,
    parse_dockerfile,
    parse_go_mod,
    parse_package_json,
    parse_pyproject_toml,
    parse_requirements_txt,
)


def test_parse_all_manifest_formats() -> None:
    py = parse_pyproject_toml(
        "pyproject.toml",
        """
[build-system]
requires = ["maturin>=1.0"]
build-backend = "maturin"

[project]
dependencies = ["openai>=1.0", "opentelemetry_sdk>=1.25; python_version >= '3.11'"]
[project.optional-dependencies]
dev = ["pytest>=8.0"]
""",
    )
    assert "openai" in py.dependencies
    assert "opentelemetry-sdk" in py.dependencies
    assert "pytest" in py.dev_dependencies
    assert any("Native extension" in n for n in py.notes)

    hatch_dyn = parse_pyproject_toml(
        "pydantic_ai_slim/pyproject.toml",
        """
[project]
name = "pydantic-ai-slim"
dynamic = ["version", "dependencies", "optional-dependencies"]

[tool.hatch.metadata.hooks.uv-dynamic-versioning]
dependencies = ["opentelemetry-api>=1.28.0", "pydantic>=2.12"]

[tool.hatch.metadata.hooks.uv-dynamic-versioning.optional-dependencies]
openai = ["openai>=1.50.0"]
dev = ["pytest>=8.0"]
""",
    )
    assert "opentelemetry-api" in hatch_dyn.dependencies
    assert "openai" in hatch_dyn.dependencies
    assert "pytest" in hatch_dyn.dev_dependencies

    req = parse_requirements_txt(
        "requirements.txt",
        "# comment\n-r base.txt\nanthropic==0.40.0\nredis[hiredis]>=5.0 # cache\n",
    )
    assert req.dependencies == ["anthropic", "redis"]

    pkg = parse_package_json(
        "package.json",
        (
            '{"dependencies": {"@clickhouse/client": "^1.0", "ai": "^3.0"}, '
            '"workspaces": ["web", "worker"]}'
        ),
    )
    assert "@clickhouse/client" in pkg.dependencies
    assert "ai" in pkg.dependencies
    assert any("workspaces" in n for n in pkg.notes)

    cargo = parse_cargo_toml(
        "Cargo.toml",
        '[dependencies]\ntokio = "1"\ntonic = "0.12"\n[workspace]\nmembers = ["crates/*"]\n',
    )
    assert cargo.dependencies == ["tokio", "tonic"]
    assert any("Cargo workspace" in n for n in cargo.notes)

    gomod = parse_go_mod(
        "go.mod",
        """
module github.com/acme/proxy
go 1.23
require (
    google.golang.org/grpc v1.65.0
    k8s.io/client-go v0.31.0 // indirect
)
""",
    )
    assert "google.golang.org/grpc" in gomod.dependencies
    assert "k8s.io/client-go" in gomod.dependencies

    df = parse_dockerfile(
        "Dockerfile",
        "FROM nvidia/cuda:12.4-runtime AS base\nFROM python:3.12-slim\n",
    )
    assert any("Multi-stage" in n for n in df.notes)
    assert any("GPU/CUDA" in n for n in df.notes)


def test_thin_llm_wrapper_is_flagged_accurately() -> None:
    arch = inspect_architecture(
        languages={"Python": 14_000},
        tree_paths=["README.md", "requirements.txt", "app.py", "prompts.py"],
        top_level_entries=["README.md", "app.py", "prompts.py", "requirements.txt"],
        raw_manifests={
            "requirements.txt": "openai>=1.50\nlangchain>=0.3\nfastapi>=0.115\nuvicorn\n",
        },
    )
    assert arch.classification == "thin_wrapper_risk"
    assert arch.substance_score < 45
    assert "openai" in arch.llm_sdk_dependencies
    assert arch.systems_infra_dependencies == []
    assert arch.signals_for_wrapper_risk


def test_deep_rust_systems_infra_scores_high() -> None:
    arch = inspect_architecture(
        languages={"Rust": 920_000, "Python": 310_000, "Shell": 15_000},
        tree_paths=[
            "Cargo.toml",
            "pyproject.toml",
            "Dockerfile",
            ".github/workflows/ci.yml",
            "crates/engine/Cargo.toml",
            "tests/test_runtime.py",
            "benchmarks/latency.py",
            "proto/runtime.proto",
        ],
        top_level_entries=[
            ".github",
            "Cargo.toml",
            "Dockerfile",
            "benchmarks",
            "crates",
            "proto",
            "pyproject.toml",
            "tests",
        ],
        raw_manifests={
            "Cargo.toml": '[dependencies]\ntokio = "1"\ntonic = "0.12"\nrayon = "1.10"\n',
            "pyproject.toml": (
                '[build-system]\nbuild-backend = "maturin"\n'
                '[project]\ndependencies = ["grpcio>=1.60", "pyarrow>=17.0"]\n'
            ),
        },
    )
    assert arch.classification == "deep_systems_infra"
    assert arch.substance_score >= 80
    assert arch.systems_languages_pct > 70.0
    assert arch.has_tests and arch.has_ci and arch.has_docker and arch.has_benchmarks_or_evals


def test_typescript_monorepo_platform_scores_substantial() -> None:
    arch = inspect_architecture(
        languages={"TypeScript": 4_200_000, "SQL": 180_000, "Dockerfile": 12_000},
        tree_paths=[
            "package.json",
            "pnpm-workspace.yaml",
            "docker-compose.yml",
            "web/package.json",
            "worker/package.json",
            "packages/shared/prisma/schema.prisma",
            ".github/workflows/test.yml",
            "web/src/__tests__/api.test.ts",
        ],
        top_level_entries=[
            ".github",
            "docker-compose.yml",
            "package.json",
            "packages",
            "pnpm-workspace.yaml",
            "web",
            "worker",
        ],
        raw_manifests={
            "package.json": '{"workspaces": ["web", "worker", "packages/*"]}',
            "web/package.json": (
                '{"dependencies": {"@clickhouse/client": "^1.0", "@prisma/client": "^5.0", '
                '"ioredis": "^5.0", "bullmq": "^5.0"}}'
            ),
            "docker-compose.yml": "services:\n  postgres:\n  clickhouse:\n  redis:\n  minio:\n",
        },
    )
    assert arch.classification == "substantial_application_platform"
    assert arch.substance_score >= 70
    assert arch.is_monorepo
    assert arch.has_docker
