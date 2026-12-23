# `repo-diligence`

**Deterministic + Agentic GitHub Technical Due Diligence CLI, Web App & Reusable AI Agent Skill**

> **Live Web App:** https://repo-diligence-574075533538.asia-south1.run.app *(instant pre-computed red-flag & green-flag briefs + live GitHub audits & head-to-head comparisons)*

`repo-diligence` automates the code-first half of *"run the repo, break the product, then tell us in one page if it's real."* Pass any GitHub repository (or two competing repositories) and get a **1-page Investor Technical Diligence Brief** built on a strict **2-stage architecture: deterministic API verification first, grounded LLM synthesis second** — zero hallucinated stats, zero hidden pagination caps.

---

## Why This Exists

Most AI diligence scripts dump a README into an LLM and ask for an investment memo. That produces polished prose with hallucinated commit counts, unverified claims, and zero visibility into where the product actually breaks in production.

`repo-diligence` flips the pipeline:

```text
GitHub REST API + Raw Manifests
             │
             ▼
┌──────────────────────────────────────────────────────────┐
│ STAGE 1 — Deterministic Collector & Analyzer (No LLM)    │
│ • Velocity (30d/90d commits, releases, PR/issue medians) │
│ • Bus Factor (human-only Top-1/Top-2, BF50, external PR) │
│ • Hype vs. Substance (stars/active dev, stars/commit)    │
│ • Wrapper vs. Systems (manifests, languages, repo tree)  │
│ • Failure-Mode Mining (high-reaction open bug URLs)      │
│ • Explicit Truncation Warnings (never silent caps)       │
└───────────────────────────┬──────────────────────────────┘
                            │ strict Pydantic `evidence.json`
                            ▼
┌──────────────────────────────────────────────────────────┐
│ STAGE 2 — Grounded Synthesizer & Deterministic Renderer  │
│ • Verified Metrics Table injected directly from Stage 1  │
│ • Optional Gemini (`google-genai`) structured synthesis  │
│   with post-LLM URL citation allowlist verification      │
│ • First-class `--no-llm` deterministic mode (0 API keys) │
└───────────────────────────┬──────────────────────────────┘
                            │
                            ▼
         1-Page Markdown Technical Diligence Brief
```

---

## Quickstart

Requires **Python 3.11+**.

```bash
git clone https://github.com/SidharthDahiya/repo-diligence.git
cd repo-diligence
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
```

### Run Zero-Key Deterministic Mode (`--no-llm`)

Works immediately with **zero API keys**:

```bash
repo-diligence analyze langfuse/langfuse --no-llm --out brief.md --json evidence.json
```

### Compare Two Competing Repos Head-to-Head

```bash
repo-diligence compare pydantic/pydantic-ai crewAIInc/crewAI --no-llm --out compare.md
```

### Enable Full Stage 2 Gemini Synthesis + Higher GitHub Limits

```bash
export GITHUB_TOKEN="ghp_..."        # Optional: raises GitHub quota from 60 -> 5,000 req/hr
export GEMINI_API_KEY="AIza..."      # Optional: enables grounded Gemini Stage 2 synthesis

repo-diligence analyze pydantic/pydantic-ai --max-pages 6 --out brief.md --json evidence.json
```

### Launch the Editorial Web UI (`repo-diligence serve`)

Run the thin FastAPI editorial web interface locally (built directly on top of the exact same Python Stage 1 + Stage 2 engine — zero duplicated logic, zero frontend build step):

```bash
repo-diligence serve --port 8000
# Open http://127.0.0.1:8000
```

- **Instant pre-computed examples (`GET /api/examples`):** Loads the checked-in Stage 1 + Stage 2 AI sample briefs in `<100ms` with zero API cost.
- **API-key safe live audits (`POST /api/analyze`, `POST /api/compare`):** Public live queries run deterministic Stage 1 telemetry by default (using an optional read-only server `GITHUB_TOKEN`), plus a collapsible **Bring Your Own Gemini API Key** field (never stored or logged) for optional live Stage 2 AI synthesis.
- **One-click exports:** Copy the full Markdown brief or download the verified Pydantic `evidence.json`.

### Free Cloud Deployment (Cloud Run / Render / Hugging Face Spaces / Docker)

- **Google Cloud Run (fast cold starts, Tier 1 Always-Free eligible):**
  ```bash
  gcloud run deploy repo-diligence --source . --region asia-south1 --allow-unauthenticated --min-instances 0 --max-instances 2 --memory 512Mi
  ```
- **Render (1-click Blueprint via [`render.yaml`](./render.yaml)):** Connect your GitHub repo on Render as a Blueprint (`Docker` runtime, free plan, health check `/api/health`) and optionally set a read-only `GITHUB_TOKEN` environment variable for 5,000 req/hr GitHub quota.
- **Hugging Face Spaces (Docker SDK):** Create a Docker Space, point to this repo's [`Dockerfile`](./Dockerfile), set `app_port: 7860` in the Space README frontmatter (`PORT=7860` is honored automatically), and optionally add a read-only `GITHUB_TOKEN` Space secret.
- **Local Docker:**
  ```bash
  docker build -t repo-diligence .
  docker run -p 8000:8000 -e GITHUB_TOKEN="$GITHUB_TOKEN" repo-diligence
  ```

### Use as a Reusable AI Agent Skill

Drop [`SKILL.md`](./SKILL.md) into your coding agent's skills directory (e.g. `.agents/skills/repo-diligence/SKILL.md`) so autonomous agents can run structured technical diligence with hard grounding guardrails.

---

## Checked-In Live Sample Reports

Inspect real live **Stage 1 + Stage 2 (`gemini-3.5-flash-lite`)** CLI output on GitHub in 15 seconds without cloning:

- [`examples/yoheinakajima-babyagi.md`](./examples/yoheinakajima-babyagi.md) — **Red-Flag showcase:** viral dormant wrapper (`22.3k` stars, `0` commits in 90d, `27/100` thin-wrapper risk, no tests/CI)
- [`examples/langfuse-langfuse.md`](./examples/langfuse-langfuse.md) — **Green-Flag showcase:** Enterprise LLM observability & eval platform (`langfuse/langfuse`, `100/100`)
- [`examples/pydantic-pydantic-ai.md`](./examples/pydantic-pydantic-ai.md) — **Green-Flag showcase:** Typed Python agent framework (`pydantic/pydantic-ai`, `90/100`)
- [`examples/pydantic-ai-vs-crewai.md`](./examples/pydantic-ai-vs-crewai.md) — **Head-to-head comparison:** `pydantic/pydantic-ai` vs. `crewAIInc/crewAI`

### Sample Output Snippet (Live Head-to-Head Comparison)

```markdown
| Dimension | `pydantic/pydantic-ai` | `crewAIInc/crewAI` |
| :--- | :--- | :--- |
| **Stars / Forks** | 21,867 / 3,559 | 62,134 / 9,616 |
| **Commit Velocity** | 500+ (90d capped) — ~70.4/day over 7d | 500+ (90d capped) — ~7.1/day over 71d |
| **PR Velocity** | 94.3% merged | median 1.2d | 56.7% merged | median 4.2h (396 open) |
| **Issue Resolution** | 23.8% closed | median 2.8d | 16.0% closed | median 36.2d |
| **Bus Factor** | MODERATE — 5+ devs (7d cap) | Top-1 51.9% | MODERATE — 93+ devs (71d cap) | Top-1 36.5% |
| **Architecture & Stack** | substantial_application_platform (90/100) | substantial_application_platform (83/100) |
```

And live production failure modes surfaced with clickable citations:
- `pydantic/pydantic-ai` [#19373](https://github.com/pydantic/pydantic-ai/issues/19373) & [#19468](https://github.com/pydantic/pydantic-ai/issues/19468): *AWS Lambda durability hangs on replay-patch markers; `BubblewrapWorkspace` `/tmp` fill can OOM-kill the host app*
- `crewAIInc/crewAI` [#5802](https://github.com/crewAIInc/crewAI/issues/5802): *Tool re-execution on task retry has no idempotency guard — duplicate payments, emails, trades (222 comments)*
- `langfuse/langfuse` [#16077](https://github.com/langfuse/langfuse/issues/16077): *v4 unified Tracing table cannot display trace total cost — root SPAN rows show $0.00 (13 reactions, 28 comments)*

---

## Engineering Choices & Trade-Offs

1. **Strict decoupling of deterministic facts from LLM prose (with graceful degradation):**
   The Verified Engineering Metrics table and open issue reference table are **always rendered in Python directly from Stage 1 `evidence.json`**. Even when Gemini synthesis is enabled (`gemini-3.5-flash-lite` default, with bounded retry/backoff on transient `503`/`429` spikes, model fallback, and automatic degradation to deterministic mode if the LLM is unavailable), the LLM never writes the metrics table, and every `cited_issue_urls` entry is checked against a strict deterministic allowlist of Stage 1 GitHub issue URLs (any fabricated URL is stripped and logged).
2. **Loud truncation over silent completeness:**
   High-velocity enterprise repos regularly exceed 300 commits inside 90 days, and GitHub's recursive git tree API truncates very large monorepos. Rather than silently treating 3 pages of commits as "total 90-day velocity," `GitHubClient` parses RFC 5988 `Link` headers (`rel="next"`, `rel="last"`), emits structured `TruncationWarning` objects, refuses to calculate distorted 30d/90d trend ratios when the 90-day baseline is capped, reports observed commits/day over the actual covered span, and renders a prominent `> [!WARNING]` banner at the top of every brief.
3. **Quota-conscious raw manifest fetching:**
   Fetching `README.md`, root manifests, and shallow monorepo workspace manifests via `raw.githubusercontent.com` consumes **zero** GitHub REST API rate-limit quota on public repos, keeping a full repository analysis to ~9–12 REST calls so unauthenticated runs work cleanly within GitHub's 60 req/hr cap (while automatically falling back to the authenticated Contents API for private repos).
4. **Bot exclusion in bus-factor math:**
   Automated accounts (`dependabot[bot]`, `renovate[bot]`, `github-actions`, `type == "Bot"`) are separated from human committers and PR authors so CI automation does not mask a single-engineer bus factor or inflate external contributor ratios.
5. **Conservative wrapper-vs-systems heuristics (transparent over black-box):**
   Generic web packages (`fastapi`, `pydantic`, `next`) are intentionally excluded from `SYSTEMS_INFRA_PACKAGES` so a thin FastAPI + OpenAI wrapper is still flagged as `thin_wrapper_risk`. Every positive and negative signal is emitted explicitly in `evidence.json` so partners inspect the evidence rather than trusting an opaque score.
6. **Known limitations:**
   - Public GitHub repos can understate real engineering velocity when a startup keeps proprietary enterprise features or core inference kernels in private repositories.
   - Commit count does not equal code quality (squash merges vs. granular commits vary by team culture); always pair commit velocity with PR merge metrics, release discipline, and hands-on local execution.
   - Open-source issue counts correlate with adoption — high reaction counts on a bug often reflect *real production usage* as much as technical debt.

---

## Development & Tests

```bash
ruff check src tests
pytest -v --cov=repo_diligence
```

---

## License

[MIT](./LICENSE)
