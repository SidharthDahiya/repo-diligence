# Comparative Technical Diligence: `pydantic/pydantic-ai` vs. `crewAIInc/crewAI`

**Repos:** [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai) vs. [crewAIInc/crewAI](https://github.com/crewAIInc/crewAI)  
**Collected:** `2026-12-22 12:22 UTC` · **Synthesis Mode:** Deterministic (`--no-llm`)

> [!WARNING]
> **Partial Data / API Truncation Warning (pydantic/pydantic-ai):** Some endpoints hit pagination caps or API limits. Affected numbers below are verified lower bounds / recent slices, never treated as complete history:
> - `commits_90d` (pagination_cap): Pagination cap reached at 2/2 page(s) of ~45 total pages (200 items fetched). Affected metrics represent a lower bound / recent slice; re-run with higher --max-pages (and GITHUB_TOKEN) for fuller history.
> - `pull_requests` (pagination_cap): Pagination cap reached at 2/2 page(s) of ~112 total pages (200 items fetched). Affected metrics represent a lower bound / recent slice; re-run with higher --max-pages (and GITHUB_TOKEN) for fuller history.
> - `issues` (pagination_cap): Pagination cap reached at 2/2 page(s) (more pages exist) (200 items fetched). Affected metrics represent a lower bound / recent slice; re-run with higher --max-pages (and GITHUB_TOKEN) for fuller history.

> [!WARNING]
> **Partial Data / API Truncation Warning (crewAIInc/crewAI):** Some endpoints hit pagination caps or API limits. Affected numbers below are verified lower bounds / recent slices, never treated as complete history:
> - `commits_90d` (pagination_cap): Pagination cap reached at 2/2 page(s) of ~6 total pages (200 items fetched). Affected metrics represent a lower bound / recent slice; re-run with higher --max-pages (and GITHUB_TOKEN) for fuller history.
> - `pull_requests` (pagination_cap): Pagination cap reached at 2/2 page(s) of ~72 total pages (200 items fetched). Affected metrics represent a lower bound / recent slice; re-run with higher --max-pages (and GITHUB_TOKEN) for fuller history.
> - `issues` (pagination_cap): Pagination cap reached at 2/2 page(s) (more pages exist) (200 items fetched). Affected metrics represent a lower bound / recent slice; re-run with higher --max-pages (and GITHUB_TOKEN) for fuller history.

## 1. Executive Comparison Verdict

**Substance Edge: pydantic/pydantic-ai | Observed Velocity Edge: pydantic/pydantic-ai**

**pydantic/pydantic-ai** (Substantial Engineering Platform (Non-Wrapper), substance **90/100**, **4+** active devs, **~117.7 commits/day**) vs. **crewAIInc/crewAI** (Substantial Engineering Platform (Non-Wrapper), substance **83/100**, **47+** active devs, **~6.8 commits/day**). Star-to-engineering profiles compare as `balanced` vs. `balanced` with bus-factor risk `high` vs. `healthy`.

## 2. Verified Side-by-Side Metrics (Stage 1 — Deterministic)

| Dimension | `pydantic/pydantic-ai` | `crewAIInc/crewAI` |
| :--- | :--- | :--- |
| **Stars / Forks** | 21,867 / 3,559 | 62,134 / 9,616 |
| **License** | `MIT` | `MIT` |
| **Commit Velocity** | 200+ (30d) / 200+ (90d capped) — ~117.7/day over 2d | 200+ (30d) / 200+ (90d capped) — ~6.8/day over 29d |
| **Release Cadence** | 30 in 90d / 30 in 365d (latest `v2.83.0`, median 1.4d cadence) | 30 in 90d / 30 in 365d (latest `1.15.54`, median 1.7d cadence) |
| **PR Velocity** | 96.4% merged \| median 11.1h (107 merged, 4 closed, 89 open) | 57.5% merged \| median 3.5h (23 merged, 17 closed, 160 open) |
| **Issue Resolution** | 12.3% closed \| median 3.8h (7/57 sampled) | 18.8% closed \| median 36.4d (13/69 sampled) |
| **Bus Factor** | **HIGH** — 4+ devs (2d cap) \| Top-1 `DouweM` 67.7% \| Top-2 86.0% \| BF50=1 | **HEALTHY** — 47+ devs (29d cap) \| Top-1 `joaomdmoura` 32.0% \| Top-2 42.5% \| BF50=3 |
| **External PRs** | 2.7% of human PRs (0.0% of merged PRs; n=185) | 45.3% of human PRs (8.7% of merged PRs; n=192) |
| **Hype vs. Substance** | `balanced` — <= 5,466.8 (capped) stars/active dev \| <= 109.3 (capped) stars/90d commit | `balanced` — <= 1,322.0 (capped) stars/active dev \| <= 310.7 (capped) stars/90d commit |
| **Architecture & Stack** | `substantial_application_platform` (90/100) \| Python 99% \| manifests: `clai/pyproject.toml, pydantic_ai_slim/pyproject.toml, pydantic_evals/pyproject.toml, pydantic_graph/pyproject.toml` | `substantial_application_platform` (83/100) \| Python 100% \| manifests: `lib/cli/pyproject.toml, lib/crewai-core/pyproject.toml, lib/crewai-files/pyproject.toml, lib/crewai-tools/pyproject.toml` |

## 3. Key Technical Differentials

- **Architectural substance (90 vs. 83):** `pydantic/pydantic-ai` is `substantial_application_platform` (0% systems langs, 9 core infra deps) vs. `crewAIInc/crewAI` as `substantial_application_platform` (0% systems langs, 11 core infra deps).
- **Engineering velocity & shipping cadence:** `pydantic/pydantic-ai` runs at ~117.7 commits/day with 30 releases (90d) and 11.1h median PR merge time, vs. `crewAIInc/crewAI` at ~6.8 commits/day, 30 releases (90d), and 3.5h median PR merge.
- **Team concentration & community pull:** `pydantic/pydantic-ai` has Top-1 share 68% and external PR ratio 3%, vs. `crewAIInc/crewAI` at Top-1 share 32% and external PR ratio 45%.
- **Hype vs. substance:** `pydantic/pydantic-ai` carries 21,867 stars (<= 5,466.8 stars/active dev) vs. `crewAIInc/crewAI` with 62,134 stars (<= 1,322.0 stars/active dev).

## 4. Production Failure Modes (Verified Open GitHub Issues)

### `pydantic/pydantic-ai`
- [#19478](https://github.com/pydantic/pydantic-ai/issues/19478) **[P2] [BUG] ReinjectSystemPrompt loses run metadata when resuming a conversation** (0 reactions, 3 comments)
- [#19468](https://github.com/pydantic/pydantic-ai/issues/19468) **`BubblewrapWorkspace`: a command that fills `/tmp` can get the host app OOM-killed** (0 reactions, 2 comments)
- [#19499](https://github.com/pydantic/pydantic-ai/issues/19499) **[BUG] Approved sub-agent resume sends only the task text to InputGuardrail** (0 reactions, 1 comments)
- [#19469](https://github.com/pydantic/pydantic-ai/issues/19469) **[P2] [BUG] Shared Permissions are missing when SubAgents delegates to a remote worker** (0 reactions, 1 comments)

### `crewAIInc/crewAI`
- [#5802](https://github.com/crewAIInc/crewAI/issues/5802) **Tool re-execution on task retry has no idempotency guard — duplicate payments, emails, trade…** (0 reactions, 222 comments)
- [#8069](https://github.com/crewAIInc/crewAI/issues/8069) **[BUG] Restore Flow.chat() configuration when trace finalization fails** (0 reactions, 7 comments)
- [#8665](https://github.com/crewAIInc/crewAI/issues/8665) **[BUG]There are multiple critical vulnerabilities in latest version of Crew AI 1.3.41 which a…** (0 reactions, 5 comments)
- [#8091](https://github.com/crewAIInc/crewAI/issues/8091) **[BUG] result_as_answer discards after-tool hook replacement** (0 reactions, 5 comments)

## 5. Red Flags & Claims Requiring Human Verification

- [ ] **Pagination/API truncation active on one or both repos:** compare observed daily commit pace rather than raw truncated 90d totals, or re-run with higher `--max-pages`.
- [ ] **`pydantic/pydantic-ai` bus-factor risk (high):** Top-1 contributor drives 68% of sampled commits.
- [ ] **Head-to-head hands-on benchmark gate:** Run an identical production workload against both repos locally (latency, failure recovery, upgrade friction, and observability) before drawing commercial conclusions.

## 6. Five Comparative Technical Questions for Both Teams

1. Where do `pydantic/pydantic-ai` and `crewAIInc/crewAI` fundamentally diverge in runtime architecture, and which design handles enterprise multi-tenant scale better?
2. Both teams face visible production friction (`pydantic/pydantic-ai` #19478 vs. `crewAIInc/crewAI` #5802). Which failure mode is a surface bug versus an architectural ceiling?
3. `pydantic/pydantic-ai` (4+ sampled devs) vs. `crewAIInc/crewAI` (47+ sampled devs): how much of each team's velocity lives in private enterprise repos vs. this public codebase?
4. Comparing external contributor merge rates (0% vs. 9%), which ecosystem is building organic developer lock-in vs. purely founder-pushed code?
5. Given their licenses (`MIT` vs. `MIT`), which company has the cleaner open-core wedge to convert self-hosted developer adoption into high-ACV enterprise contracts?

---
*Generated by `repo-diligence` v0.1.0 · All comparative metrics deterministically verified from GitHub REST API.*
