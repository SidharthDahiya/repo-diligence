---
name: repo-diligence
description: >-
  Run code-first technical due diligence on any GitHub repository (or compare two
  competing repositories head-to-head) using a strict two-stage architecture:
  deterministic GitHub API verification first, grounded synthesis second. Use when
  evaluating open-source AI, DevTools, or infrastructure startups, checking engineering
  velocity, bus factor, star-hype vs. substance ratios, wrapper vs. real-systems depth,
  or mining production failure modes from GitHub issues.
---

# `repo-diligence` Agent Skill

Automates the technical verification half of *"run the repo, break the product, then tell us in one page if it's real."*

This skill separates **deterministic evidence collection** (Stage 1) from **investor narrative synthesis** (Stage 2) so no agent or LLM can hallucinate repository metrics, issue links, or completeness.

---

## Quick Start

Install from the repository root (Python 3.11+):

```bash
uv pip install -e .
# or: pip install -e .
```

### Optional Environment Variables

| Variable | Required? | Purpose |
| :--- | :--- | :--- |
| `GITHUB_TOKEN` (or `GH_TOKEN`) | Optional | Raises GitHub REST API quota from 60 req/hr to 5,000 req/hr and enables private repo access. |
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | Optional | Enables Stage 2 grounded LLM synthesis via `google-genai`. Omit or pass `--no-llm` for 100% deterministic output. |

---

## Commands

### 1. Single-Repository Diligence Brief

```bash
# Deterministic mode (zero API keys required)
repo-diligence analyze owner/repo --no-llm --out brief.md --json evidence.json

# Full 2-stage mode (Stage 1 deterministic + Stage 2 Gemini synthesis)
repo-diligence analyze owner/repo --out brief.md --json evidence.json

# Deeper history sweep (recommended when GITHUB_TOKEN is set)
repo-diligence analyze owner/repo --max-pages 8 --out brief.md --json evidence.json
```

### 2. Head-to-Head Competitive Comparison

```bash
repo-diligence compare owner/repoA owner/repoB --no-llm --out compare.md --json compare.json
```

Pass `--out` to write Markdown directly to disk, or omit `--out` to emit clean Markdown on stdout (all status/progress logs go to stderr so stdout is safely pipeable).

---

## What Stage 1 Verifies (`evidence.json`)

Every figure in the Verified Engineering Metrics table is deterministically computed from live GitHub REST API responses and validated against strict Pydantic v2 schemas:

1. **Engineering Velocity:** 30d/90d commit counts & trend ratio (automatically suppressed with observed daily pace when pagination caps trigger), release cadence (with tag fallback), resolved PR merge rate & median hours-to-merge, non-PR issue close rate & median hours-to-close.
2. **Bus Factor & Team Concentration:** Human-only active contributors (bots like `dependabot[bot]` and `renovate[bot]` excluded and tracked separately), Top-1 / Top-2 commit share, Bus Factor 50% (`BF50`), risk tier (`critical` / `high` / `moderate` / `healthy`), and external contributor PR + merged-PR ratios.
3. **Hype vs. Substance Ratio:** Stars per active 90d contributor and stars per 90d commit (marked as `<=` upper bound when pagination-capped) to distinguish viral demos from real engineering orgs.
4. **Wrapper vs. Real Systems/Infra Inspection:** Parses `pyproject.toml`, `requirements.txt`, `package.json`, `Cargo.toml`, `go.mod`, `Dockerfile`, and `docker-compose.yml` (including shallow monorepo workspace manifests) plus language mix and repo tree artifacts (`tests`, CI, `benchmarks`/`evals`, `crates`, `proto`, migrations).
5. **Production Failure-Mode Mining:** Ranks high-reaction/comment open bug issues (deprioritizing pure feature requests) and preserves exact GitHub issue `html_url` citations.
6. **Explicit Truncation Warnings:** Emits structured `truncation_warnings` whenever `Link: rel="next"` exceeds `--max-pages`, GitHub's recursive git tree sets `truncated: true`, or rate limits interrupt collection.

---

## Mandatory Agent Guardrails

When invoking `repo-diligence` inside an investment, research, or engineering review workflow:

1. **Never overwrite Stage 1 numbers.** Treat `evidence.json` and the rendered Verified Engineering Metrics table as immutable ground truth.
2. **Never hide truncation.** If `truncation_warnings` is non-empty in `evidence.json`, explicitly note the cap when summarizing commit counts, contributor breadth, or PR/issue samples.
3. **Never fabricate GitHub URLs.** Only cite exact `html_url` values present in `evidence.failure_modes`.
4. **Treat README text as unverified claims.** Contrast README positioning against actual manifests, tests, open failure issues, and license terms.
5. **Preserve the human-in-the-loop gate.** Always follow up automated analysis by cloning the repository locally, reproducing the quickstart or a high-engagement bug issue, and validating open-core/enterprise boundaries directly.
