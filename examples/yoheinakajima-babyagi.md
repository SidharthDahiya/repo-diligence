# Technical Diligence Brief: `yoheinakajima/babyagi`

**Repository:** https://github.com/yoheinakajima/babyagi  
**Snapshot:** 22,367 stars · 2,833 forks · 29 open issues · License: `Unspecified` · Collected: `2026-12-22 14:50 UTC`  
**Synthesis Mode:** Gemini (`gemini-3.5-flash-lite`)

> [!WARNING]
> **Partial Data / API Truncation Warning:** Some endpoints hit pagination caps or API limits. Affected numbers below are verified lower bounds / recent slices, never treated as complete history:
> - `pull_requests` (pagination_cap): Pagination cap reached at 2/2 page(s) of ~3 total pages (200 items fetched). Affected metrics represent a lower bound / recent slice; re-run with higher --max-pages (and GITHUB_TOKEN) for fuller history.
> - `issues` (pagination_cap): Pagination cap reached at 2/2 page(s) (more pages exist) (200 items fetched). Affected metrics represent a lower bound / recent slice; re-run with higher --max-pages (and GITHUB_TOKEN) for fuller history.

## 1. Executive Verdict

**Dormant Viral Prototype with Zero Active Maintainers and No Production Guardrails**

BabyAGI boasts massive community attention with over 22,000 GitHub stars, but code-first due diligence confirms the repository is completely dormant with zero commits or active contributors in the last 90 days. Architecturally, it is classified as a thin wrapper risk, lacking unit tests, continuous integration workflows, and execution benchmarks. The absence of automated verification and basic production security controls makes this codebase unsuitable for enterprise deployment.

**Technical Moat & Architecture Signals:**
- Pioneered the minimal three-node task-driven autonomous agent pattern (Create, Execute, Prioritize).
- Integrates functional graph management via the 'functionz' framework for tracking imports, dependencies, and secrets.
- Non-trivial Python and web-based asset distribution (366 KB codebase across Python, HTML, JS, and CSS).
- **Core systems/runtime deps:** `sqlalchemy`
- **Upstream LLM SDK deps:** `litellm`, `openai`

## 2. Verified Engineering Metrics (Stage 1 — Deterministic)

| Dimension | Verified Signal (GitHub REST API) |
| :--- | :--- |
| **Commit Velocity** | 0 (30d) / 0 (90d) — dormant |
| **Release Cadence** | No GitHub Releases; 1 tag(s) sampled (latest: `v0.1.0`) |
| **PR Velocity** | 53.8% merged \| median 17.3h (100 merged, 86 closed, 14 open) |
| **Issue Resolution** | 88.3% closed \| median 527.0d (113/128 sampled) |
| **Bus Factor & Concentration** | 0 human commits sampled (bot share: 0.0%) |
| **External Contributor PRs** | 99.5% of human PRs (99.0% of merged PRs; n=200) |
| **Hype vs. Substance** | `dormant_viral` — N/A stars/active dev \| N/A stars/90d commit |
| **Architecture & Stack** | `thin_wrapper_risk` (27/100) \| Python 66%, HTML 20%, JavaScript 12% \| manifests: `pyproject.toml, requirements.txt` |

## 3. Production Failure Modes (Verified Open Issues)

- **Routing and Dashboard Availability Failures:** Users consistently encounter 404 Not Found errors when attempting to access the root URL and web dashboard across multiple operating systems and virtual environments. ([#400](https://github.com/yoheinakajima/babyagi/issues/400), [#390](https://github.com/yoheinakajima/babyagi/issues/390))
- **Memory Poisoning and State Security Risks:** The shared task memory and execution lists represent an unmitigated attack surface for memory poisoning and malicious prompt injections. ([#421](https://github.com/yoheinakajima/babyagi/issues/421))
- **Hardcoded Model Dependencies and Configuration Rigidity:** Upstream LLM provider calls hardcode model bindings across functions, preventing systemwide configuration updates via standard environment variables. ([#397](https://github.com/yoheinakajima/babyagi/issues/397))

| Issue | Production Failure / Bug Title | Reactions | Comments | Labels |
| :--- | :--- | :---: | :---: | :--- |
| [#421](https://github.com/yoheinakajima/babyagi/issues/421) | Security: Memory poisoning protection for BabyAGI task memory | 0 | 2 | `—` |
| [#400](https://github.com/yoheinakajima/babyagi/issues/400) | 404 error when accessing the root URL | 0 | 1 | `—` |
| [#409](https://github.com/yoheinakajima/babyagi/issues/409) | Community visual identity for BabyAGI at agentavatar.dev | 3 | 0 | `—` |
| [#397](https://github.com/yoheinakajima/babyagi/issues/397) | option to set the model this app uses | 0 | 6 | `—` |
| [#415](https://github.com/yoheinakajima/babyagi/issues/415) | Tool: DeFi Token Safety Check for Agent Tasks | 0 | 4 | `—` |
| [#390](https://github.com/yoheinakajima/babyagi/issues/390) | dashboard not loading | 0 | 3 | `—` |

## 4. Red Flags & Claims Requiring Human Verification

- [ ] Total maintenance dormancy: 0 commits and 0 active contributors observed over the trailing 90-day window.
- [ ] Complete lack of quality assurance infrastructure: zero test files, test directories, or CI/CD pipelines exist in the repository.
- [ ] High architectural wrapper risk: relies directly on upstream provider SDKs like litellm and openai without proprietary execution guardrails.
- [ ] Founder disclaimer explicitly notes the project was built without professional developer oversight and warns against production use ('use with cautioun').

## 5. Five Hard Technical Questions to Ask the Founder

1. Given that the repository shows zero commits and zero active contributors over the last 90 days, what is the current ownership and maintenance roadmap for babyagi?
2. How does the framework prevent memory poisoning and unauthorized task injection in production environments, as highlighted in issue #421?
3. Why does the codebase lack a dedicated test suite, CI/CD workflow, and evaluation benchmarks to verify agent execution safety?
4. How do you plan to resolve systemic routing failures like the root URL 404 errors reported in issues #400 and #390?
5. Can model selections be dynamically overridden via standard environment variables to address the hardcoding limitations noted in issue #397?

---
*Generated by `repo-diligence` v0.1.0 · Stage 1 metrics deterministically verified via GitHub REST API (authenticated, remaining quota: 4918) · Zero LLM-generated statistics.*
