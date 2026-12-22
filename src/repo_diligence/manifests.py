"""Deterministic dependency manifest parsers and wrapper-vs-systems inspection heuristics."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import PurePosixPath

from repo_diligence.models import ArchitectureInspection, ManifestSummary

_PEP508_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_DOCKER_FROM_RE = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", re.IGNORECASE)

# Languages indicative of compiled / low-level / systems / high-throughput engineering.
SYSTEMS_LANGUAGES = frozenset(
    {
        "Rust",
        "Go",
        "C",
        "C++",
        "Zig",
        "CUDA",
        "Cython",
        "Assembly",
        "Java",
        "Scala",
        "Elixir",
        "OCaml",
        "Haskell",
    }
)

# Strictly LLM / agent provider & prompt-orchestration SDKs (used to flag thin wrappers).
LLM_SDK_PACKAGES = frozenset(
    {
        "openai",
        "anthropic",
        "google-genai",
        "google-generativeai",
        "vertexai",
        "langchain",
        "langchain-core",
        "langchain-openai",
        "langchain-anthropic",
        "langchain-community",
        "langchain-google-genai",
        "langgraph",
        "llama-index",
        "llama-index-core",
        "litellm",
        "cohere",
        "mistralai",
        "groq",
        "together",
        "replicate",
        "voyageai",
        "dspy",
        "dspy-ai",
        "instructor",
        "ollama",
        "crewai",
        "autogen",
        "pyautogen",
        "semantic-kernel",
        "ai",
        "@ai-sdk/openai",
        "@ai-sdk/anthropic",
        "@ai-sdk/google",
        "@anthropic-ai/sdk",
        "@google/generative-ai",
        "@google/genai",
        "@langchain/core",
        "@langchain/openai",
        "@langchain/anthropic",
        "tiktoken",
    }
)

# Real runtime / storage / distributed systems / ML engine / protocol / observability packages.
# Generic web wrappers (fastapi, express, pydantic alone) are intentionally excluded so thin
# FastAPI+OpenAI wrappers are not misclassified as deep infrastructure.
SYSTEMS_INFRA_PACKAGES = frozenset(
    {
        # ML / inference / GPU engines
        "torch",
        "triton",
        "vllm",
        "sglang",
        "onnxruntime",
        "onnxruntime-gpu",
        "tensorrt",
        "transformers",
        "accelerate",
        "bitsandbytes",
        "flash-attn",
        "mlx",
        "jax",
        "candle-core",
        "burn",
        # Systems / FFI / RPC / protocol / async runtimes
        "grpcio",
        "grpc",
        "@grpc/grpc-js",
        "protobuf",
        "pyo3",
        "maturin",
        "cython",
        "tokio",
        "tonic",
        "axum",
        "hyper",
        "actix-web",
        "rayon",
        "wasm-bindgen",
        "google.golang.org/grpc",
        "k8s.io/client-go",
        "mcp",
        "@modelcontextprotocol/sdk",
        # Observability & telemetry
        "opentelemetry-api",
        "opentelemetry-sdk",
        "opentelemetry-exporter-otlp",
        "@opentelemetry/api",
        "@opentelemetry/sdk-node",
        "@opentelemetry/sdk-trace-base",
        "prometheus-client",
        "prom-client",
        "logfire",
        # Storage, databases, queues, distributed compute, vector engines
        "clickhouse-connect",
        "@clickhouse/client",
        "prisma",
        "@prisma/client",
        "drizzle-orm",
        "sqlalchemy",
        "alembic",
        "asyncpg",
        "psycopg",
        "psycopg2",
        "psycopg2-binary",
        "pg",
        "redis",
        "ioredis",
        "bullmq",
        "celery",
        "temporalio",
        "kafka-python",
        "confluent-kafka",
        "kafkajs",
        "nats-py",
        "ray",
        "duckdb",
        "polars",
        "pyarrow",
        "qdrant-client",
        "weaviate-client",
        "pgvector",
        "chromadb",
        "faiss-cpu",
        "faiss-gpu",
        "lancedb",
        # Execution sandboxes, browsers, parsers, container orchestration
        "tree-sitter",
        "playwright",
        "docker",
        "kubernetes",
        "e2b",
        "modal",
        "pyodide",
    }
)

_INFRA_COMPOSE_SERVICES = frozenset(
    {
        "postgres",
        "postgresql",
        "clickhouse",
        "redis",
        "minio",
        "kafka",
        "zookeeper",
        "qdrant",
        "milvus",
        "weaviate",
        "rabbitmq",
        "nats",
        "prometheus",
        "grafana",
        "otel-collector",
        "worker",
        "temporal",
    }
)


def _normalize_pkg(name: str) -> str:
    cleaned = name.strip().lower()
    if cleaned.startswith("@"):
        return cleaned
    return cleaned.replace("_", "-")


def _extract_pep508_name(spec: str) -> str | None:
    stripped = spec.strip()
    if not stripped or stripped.startswith(("#", "-", "git+", "http://", "https://")):
        return None
    match = _PEP508_NAME_RE.match(stripped)
    if not match:
        return None
    return _normalize_pkg(match.group(1))


def parse_pyproject_toml(path: str, content: str) -> ManifestSummary:
    """Parse PEP 621 / Poetry / uv `pyproject.toml` dependencies and build backend notes."""
    deps: list[str] = []
    dev_deps: list[str] = []
    notes: list[str] = []

    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        return ManifestSummary(path=path, kind="pyproject", notes=[f"TOML parse error: {exc}"])

    project = data.get("project") or {}
    for spec in project.get("dependencies") or []:
        if isinstance(spec, str):
            name = _extract_pep508_name(spec)
            if name:
                deps.append(name)

    opt_deps = project.get("optional-dependencies") or {}
    for group_name, group_specs in opt_deps.items():
        if not isinstance(group_specs, list):
            continue
        is_dev = group_name.lower() in {"dev", "test", "tests", "lint", "docs", "typing"}
        target = dev_deps if is_dev else deps
        for spec in group_specs:
            if isinstance(spec, str):
                name = _extract_pep508_name(spec)
                if name:
                    target.append(name)

    # Hatch dynamic metadata hooks (e.g. `[tool.hatch.metadata.hooks.uv-dynamic-versioning]`)
    hatch_hooks = (((data.get("tool") or {}).get("hatch") or {}).get("metadata") or {}).get(
        "hooks"
    ) or {}
    if isinstance(hatch_hooks, dict):
        for hook_cfg in hatch_hooks.values():
            if not isinstance(hook_cfg, dict):
                continue
            for spec in hook_cfg.get("dependencies") or []:
                if isinstance(spec, str):
                    name = _extract_pep508_name(spec)
                    if name:
                        deps.append(name)
            for group_name, group_specs in (hook_cfg.get("optional-dependencies") or {}).items():
                if not isinstance(group_specs, list):
                    continue
                is_dev = group_name.lower() in {"dev", "test", "tests", "lint", "docs", "typing"}
                target = dev_deps if is_dev else deps
                for spec in group_specs:
                    if isinstance(spec, str):
                        name = _extract_pep508_name(spec)
                        if name:
                            target.append(name)

    # Poetry support
    poetry = (data.get("tool") or {}).get("poetry") or {}
    for pkg_name in (poetry.get("dependencies") or {}):
        if pkg_name.lower() != "python":
            deps.append(_normalize_pkg(str(pkg_name)))
    for group_name, group_data in (poetry.get("group") or {}).items():
        if isinstance(group_data, dict):
            target = dev_deps if group_name.lower() in {"dev", "test", "lint"} else deps
            for pkg_name in (group_data.get("dependencies") or {}):
                target.append(_normalize_pkg(str(pkg_name)))

    # PEP 735 dependency-groups
    for group_name, group_items in (data.get("dependency-groups") or {}).items():
        if isinstance(group_items, list):
            target = dev_deps if group_name.lower() in {"dev", "test", "lint"} else deps
            for item in group_items:
                if isinstance(item, str):
                    name = _extract_pep508_name(item)
                    if name:
                        target.append(name)

    build_backend = (data.get("build-system") or {}).get("build-backend")
    if isinstance(build_backend, str) and any(
        k in build_backend.lower() for k in ("maturin", "scikit_build", "meson", "cython")
    ):
        notes.append(f"Native extension build backend: {build_backend}")

    uv_workspace = ((data.get("tool") or {}).get("uv") or {}).get("workspace")
    if uv_workspace:
        notes.append("uv workspace monorepo")

    return ManifestSummary(
        path=path,
        kind="pyproject",
        dependencies=sorted(set(deps)),
        dev_dependencies=sorted(set(dev_deps)),
        notes=notes,
    )


def parse_requirements_txt(path: str, content: str) -> ManifestSummary:
    """Parse pip `requirements.txt` lines cleanly."""
    deps: list[str] = []
    for raw_line in content.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name = _extract_pep508_name(line)
        if name:
            deps.append(name)
    return ManifestSummary(path=path, kind="requirements", dependencies=sorted(set(deps)))


def parse_package_json(path: str, content: str) -> ManifestSummary:
    """Parse Node/TypeScript `package.json` dependencies and workspace markers."""
    deps: list[str] = []
    dev_deps: list[str] = []
    notes: list[str] = []
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        return ManifestSummary(path=path, kind="package_json", notes=[f"JSON parse error: {exc}"])

    if isinstance(data, dict):
        for pkg in (data.get("dependencies") or {}):
            deps.append(_normalize_pkg(str(pkg)))
        for pkg in (data.get("peerDependencies") or {}):
            deps.append(_normalize_pkg(str(pkg)))
        for pkg in (data.get("devDependencies") or {}):
            dev_deps.append(_normalize_pkg(str(pkg)))
        if data.get("workspaces"):
            notes.append("npm/yarn/pnpm workspaces monorepo")

    return ManifestSummary(
        path=path,
        kind="package_json",
        dependencies=sorted(set(deps)),
        dev_dependencies=sorted(set(dev_deps)),
        notes=notes,
    )


def parse_cargo_toml(path: str, content: str) -> ManifestSummary:
    """Parse Rust `Cargo.toml` crate dependencies and workspace metadata."""
    deps: list[str] = []
    dev_deps: list[str] = []
    notes: list[str] = []
    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        return ManifestSummary(path=path, kind="cargo", notes=[f"TOML parse error: {exc}"])

    for pkg in (data.get("dependencies") or {}):
        deps.append(_normalize_pkg(str(pkg)))
    for pkg in (data.get("dev-dependencies") or {}):
        dev_deps.append(_normalize_pkg(str(pkg)))
    ws = data.get("workspace") or {}
    for pkg in (ws.get("dependencies") or {}):
        deps.append(_normalize_pkg(str(pkg)))
    if ws.get("members"):
        notes.append(f"Cargo workspace ({len(ws['members'])} member patterns)")

    return ManifestSummary(
        path=path,
        kind="cargo",
        dependencies=sorted(set(deps)),
        dev_dependencies=sorted(set(dev_deps)),
        notes=notes,
    )


def parse_go_mod(path: str, content: str) -> ManifestSummary:
    """Parse Go `go.mod` module requirements."""
    deps: list[str] = []
    in_require_block = False
    for raw_line in content.splitlines():
        line = raw_line.split("//", 1)[0].strip()
        if not line:
            continue
        if line.startswith("require ("):
            in_require_block = True
            continue
        if in_require_block:
            if line == ")":
                in_require_block = False
                continue
            mod = line.split()[0]
            deps.append(mod.lower())
        elif line.startswith("require "):
            parts = line.split()
            if len(parts) >= 2:
                deps.append(parts[1].lower())

    return ManifestSummary(path=path, kind="go_mod", dependencies=sorted(set(deps)))


def parse_dockerfile(path: str, content: str) -> ManifestSummary:
    """Extract base images and multi-stage build signals from a `Dockerfile`."""
    stages: list[str] = []
    notes: list[str] = []
    for line in content.splitlines():
        match = _DOCKER_FROM_RE.match(line)
        if match:
            stages.append(match.group(1))

    if len(stages) > 1:
        notes.append(f"Multi-stage Docker build ({len(stages)} stages)")
    if stages:
        notes.append(f"Base images: {', '.join(stages[:4])}")
    if any("cuda" in s.lower() or "nvidia" in s.lower() for s in stages):
        notes.append("GPU/CUDA container base image")

    return ManifestSummary(path=path, kind="dockerfile", notes=notes)


def parse_docker_compose(path: str, content: str) -> ManifestSummary:
    """Detect backing infrastructure services declared in `docker-compose.yml`."""
    lower = content.lower()
    detected = sorted(svc for svc in _INFRA_COMPOSE_SERVICES if svc in lower)
    notes = [f"Compose backing services detected: {', '.join(detected)}"] if detected else []
    return ManifestSummary(path=path, kind="docker_compose", notes=notes)


def parse_manifest(path: str, content: str) -> ManifestSummary | None:
    """Dispatch a manifest file path to the appropriate deterministic parser."""
    name = PurePosixPath(path).name
    lower = name.lower()
    if lower == "pyproject.toml":
        return parse_pyproject_toml(path, content)
    if lower == "requirements.txt":
        return parse_requirements_txt(path, content)
    if lower == "package.json":
        return parse_package_json(path, content)
    if lower == "cargo.toml":
        return parse_cargo_toml(path, content)
    if lower == "go.mod":
        return parse_go_mod(path, content)
    if lower == "dockerfile" or lower.startswith("dockerfile."):
        return parse_dockerfile(path, content)
    if lower in ("docker-compose.yml", "docker-compose.yaml"):
        return parse_docker_compose(path, content)
    return None


def inspect_architecture(
    *,
    languages: dict[str, int],
    tree_paths: list[str],
    top_level_entries: list[str],
    raw_manifests: dict[str, str],
) -> ArchitectureInspection:
    """Deterministically inspect manifests, language mix, and repo tree for wrapper vs. infra."""
    total_bytes = sum(max(0, b) for b in languages.values())
    languages_pct: dict[str, float] = {}
    if total_bytes > 0:
        sorted_langs = sorted(languages.items(), key=lambda kv: kv[1], reverse=True)
        languages_pct = {lang: round((b / total_bytes) * 100.0, 1) for lang, b in sorted_langs}

    systems_bytes = sum(b for lang, b in languages.items() if lang in SYSTEMS_LANGUAGES)
    systems_languages_pct = round((systems_bytes / total_bytes) * 100.0, 1) if total_bytes else 0.0
    notebook_pct = languages_pct.get("Jupyter Notebook", 0.0)

    manifests_parsed: list[ManifestSummary] = []
    all_deps: set[str] = set()
    for path, content in sorted(raw_manifests.items()):
        parsed = parse_manifest(path, content)
        if parsed:
            manifests_parsed.append(parsed)
            all_deps.update(parsed.dependencies)

    llm_sdk_deps = sorted(d for d in all_deps if d in LLM_SDK_PACKAGES)
    systems_infra_deps = sorted(
        d
        for d in all_deps
        if d in SYSTEMS_INFRA_PACKAGES or d.startswith(("opentelemetry-", "@opentelemetry/"))
    )

    # Structural artifact detection across tree paths.
    lowered_paths = [p.lower() for p in tree_paths]
    lowered_top = {e.lower() for e in top_level_entries}

    def _has_dir_or_file(names: set[str]) -> bool:
        if lowered_top & names:
            return True
        for p in lowered_paths:
            parts = p.split("/")
            if any(seg in names for seg in parts[:3]):
                return True
        return False

    has_tests = _has_dir_or_file({"tests", "test", "__tests__", "spec", "pytest.ini"}) or any(
        p.endswith(("_test.py", "_test.go", ".spec.ts", ".test.ts")) for p in lowered_paths
    )
    has_ci = any(p.startswith(".github/workflows/") for p in lowered_paths) or (
        ".gitlab-ci.yml" in lowered_top
    )
    has_docker = any(
        PurePosixPath(p).name.startswith(("dockerfile", "docker-compose")) for p in lowered_paths
    )
    has_benchmarks_or_evals = _has_dir_or_file(
        {"benchmarks", "benchmark", "evals", "eval", "benches"}
    )
    is_monorepo = (
        bool(
            lowered_top
            & {"packages", "crates", "apps", "services", "pnpm-workspace.yaml", "turbo.json"}
        )
        or any("workspace" in n.lower() for m in manifests_parsed for n in m.notes)
        or len([m for m in manifests_parsed if m.kind in {"pyproject", "package_json", "cargo"}])
        >= 2
    )

    infra_artifacts: list[str] = []
    artifact_checks = [
        ("CI workflows (.github/workflows)", has_ci),
        ("Automated test suite", has_tests),
        ("Containerization (Dockerfile / Compose)", has_docker),
        ("Benchmarks / evals directory", has_benchmarks_or_evals),
        ("Monorepo / multi-package layout", is_monorepo),
        ("Helm / Kubernetes manifests", _has_dir_or_file({"helm", "charts", "k8s", "kubernetes"})),
        ("Terraform / IaC definitions", _has_dir_or_file({"terraform", "infra", "pulumi"})),
        ("Database migrations / schema", _has_dir_or_file({"migrations", "prisma", "drizzle"})),
        ("Protobuf / gRPC schemas", _has_dir_or_file({"proto", "protos"})),
        ("Async worker / queue service", _has_dir_or_file({"worker", "workers"})),
        ("Rust / native crates", _has_dir_or_file({"crates", "csrc", "kernels"})),
    ]
    for label, present in artifact_checks:
        if present:
            infra_artifacts.append(label)

    # Compose backing services count as strong infra signal even if client manifests are TS/Python.
    compose_services_detected = any(
        m.kind == "docker_compose" and m.notes for m in manifests_parsed
    )
    native_extension_detected = any(
        "Native extension" in n for m in manifests_parsed for n in m.notes
    )

    # Transparent additive substance scoring (0..100).
    score = 20
    signals_for_real_infra: list[str] = []
    signals_for_wrapper_risk: list[str] = []

    if systems_languages_pct >= 15.0 or native_extension_detected:
        score += 25
        signals_for_real_infra.append(
            f"Compiled/systems language footprint ({systems_languages_pct:.1f}% systems languages)."
        )
    elif systems_languages_pct >= 3.0:
        score += 10
        signals_for_real_infra.append(
            f"Partial systems-language components ({systems_languages_pct:.1f}%)."
        )

    if len(systems_infra_deps) >= 3:
        score += 20
        signals_for_real_infra.append(
            f"Deep runtime/storage/telemetry dependencies ({', '.join(systems_infra_deps[:6])})."
        )
    elif len(systems_infra_deps) >= 1:
        score += 10
        signals_for_real_infra.append(
            f"Core infra/protocol dependencies ({', '.join(systems_infra_deps[:4])})."
        )

    if total_bytes >= 1_000_000:
        score += 20
        signals_for_real_infra.append(
            f"Substantial codebase footprint ({total_bytes / 1_000_000:.2f} MB across languages)."
        )
    elif total_bytes >= 250_000:
        score += 12
        signals_for_real_infra.append(
            f"Non-trivial codebase size ({total_bytes / 1_000:.0f} KB across languages)."
        )
    elif 0 < total_bytes < 50_000:
        score -= 15
        signals_for_wrapper_risk.append(
            f"Small codebase footprint ({total_bytes / 1_000:.1f} KB total language bytes)."
        )

    if is_monorepo:
        score += 10
        signals_for_real_infra.append("Multi-package / monorepo architecture.")
    if has_docker or compose_services_detected:
        score += 10
        signals_for_real_infra.append("Self-hostable container / multi-service stack detected.")
    if has_tests:
        score += 8
    else:
        score -= 10
        signals_for_wrapper_risk.append("No dedicated test directory or test files detected.")
    if has_ci:
        score += 5
    else:
        score -= 5
        signals_for_wrapper_risk.append("No CI workflow directory (.github/workflows) detected.")
    if has_benchmarks_or_evals:
        score += 7
        signals_for_real_infra.append("Dedicated benchmarks/evals suite present in repository.")

    # Explicit wrapper-risk penalties.
    if llm_sdk_deps:
        non_llm_deps = all_deps - set(llm_sdk_deps)
        if not systems_infra_deps and not has_docker and total_bytes < 150_000:
            score -= 20
            signals_for_wrapper_risk.append(
                f"Depends on LLM provider SDKs ({', '.join(llm_sdk_deps[:5])}) with no "
                f"backing systems/storage infra and modest codebase size."
            )
        elif not systems_infra_deps and len(llm_sdk_deps) >= max(2, len(non_llm_deps)):
            score -= 15
            signals_for_wrapper_risk.append(
                "Dependency graph is dominated by LLM SDK wrappers "
                f"({', '.join(llm_sdk_deps[:5])})."
            )
        else:
            # Helpful neutral observation for investors even on real frameworks.
            signals_for_wrapper_risk.append(
                f"Integrates upstream LLM provider SDKs ({', '.join(llm_sdk_deps[:5])}); "
                f"verify defensibility beyond model routing."
            )

    if notebook_pct >= 50.0:
        score -= 20
        signals_for_wrapper_risk.append(
            f"Repository is {notebook_pct:.1f}% Jupyter Notebooks rather than "
            "packaged runtime code."
        )

    if not manifests_parsed and total_bytes > 0:
        signals_for_wrapper_risk.append(
            "No standard dependency manifest parsed at root/top workspaces."
        )

    score = max(0, min(100, score))

    # Deterministic classification buckets.
    if total_bytes == 0 and not manifests_parsed:
        classification = "indeterminate"
    elif (
        systems_languages_pct >= 15.0 or native_extension_detected
    ) and score >= 65:
        classification = "deep_systems_infra"
    elif (
        score >= 70
        and (
            len(systems_infra_deps) >= 3
            or compose_services_detected
            or (has_docker and is_monorepo and total_bytes >= 500_000)
        )
    ):
        classification = "substantial_application_platform"
    elif score >= 45:
        classification = "framework_or_sdk"
    else:
        classification = "thin_wrapper_risk"

    return ArchitectureInspection(
        classification=classification,
        substance_score=score,
        languages_pct=languages_pct,
        total_language_bytes=total_bytes,
        systems_languages_pct=systems_languages_pct,
        top_level_entries=top_level_entries,
        manifests_parsed=manifests_parsed,
        llm_sdk_dependencies=llm_sdk_deps,
        systems_infra_dependencies=systems_infra_deps,
        infra_artifacts=infra_artifacts,
        has_tests=has_tests,
        has_ci=has_ci,
        has_docker=has_docker,
        has_benchmarks_or_evals=has_benchmarks_or_evals,
        is_monorepo=is_monorepo,
        signals_for_real_infra=signals_for_real_infra,
        signals_for_wrapper_risk=signals_for_wrapper_risk,
    )
