/* Repo Diligence Editorial UI — Zero-XSS Safe DOM Renderer + Live API Client */
(() => {
  "use strict";

  const state = {
    mode: "single",
    examples: [],
    activeExampleId: null,
    currentPayload: null,
    isSampleView: false,
    redPickIdx: 0,
    greenPickIdx: 0,
  };

  // Curated public repos for 1-click live testing across clear red-flag & green-flag profiles.
  const RANDOM_RED_REPOS = [
    "yoheinakajima/babyagi",
    "reworkd/AgentGPT",
    "AntonOsika/gpt-engineer",
    "imartinez/privateGPT",
    "mckaywrigley/chatbot-ui",
  ];

  const RANDOM_GREEN_REPOS = [
    "astral-sh/uv",
    "vllm-project/vllm",
    "langfuse/langfuse",
    "pydantic/pydantic-ai",
    "qdrant/qdrant",
    "duckdb/duckdb",
    "ollama/ollama",
  ];

  const RANDOM_RED_COMPARE_PAIRS = [
    ["yoheinakajima/babyagi", "pydantic/pydantic-ai"],
    ["reworkd/AgentGPT", "langfuse/langfuse"],
    ["AntonOsika/gpt-engineer", "astral-sh/uv"],
  ];

  const RANDOM_GREEN_COMPARE_PAIRS = [
    ["pydantic/pydantic-ai", "crewAIInc/crewAI"],
    ["vllm-project/vllm", "sgl-project/sglang"],
    ["langfuse/langfuse", "Arize-ai/phoenix"],
  ];

  const LANG_COLORS = [
    "#1A73E8",
    "#34A853",
    "#F9AB00",
    "#9334E6",
    "#E37400",
    "#5F6368",
  ];

  const CLASS_LABELS = {
    deep_systems_infra: "Deep Systems Infra",
    substantial_application_platform: "Real Engineering Platform",
    framework_or_sdk: "Developer Framework / SDK",
    thin_wrapper_risk: "Thin Wrapper Risk",
    indeterminate: "Insufficient Code Signals",
  };

  const BUS_FACTOR_LABELS = {
    healthy: "Distributed Team",
    moderate: "Concentrated Team",
    high: "Key-Person Risk",
    critical: "Single-Person Risk",
    unknown: "No Active Maintainers",
  };

  const HYPE_LABELS = {
    engineering_heavy: "Substance-Led",
    balanced: "Balanced Adoption",
    hype_skewed: "Hype Outpacing Team",
    dormant_viral: "Viral Hype · Inactive",
    early_stage: "Early Stage",
  };

  const CONTRIB_COLORS = ["#1A73E8", "#669DF6", "#DADCE0"];

  const els = {
    tabs: Array.from(document.querySelectorAll(".mode-tab")),
    form: document.getElementById("audit-form"),
    inputOuterLabel: document.getElementById("input-outer-label"),
    inputFormatHint: document.getElementById("input-format-hint"),
    singleGroup: document.getElementById("single-input-group"),
    compareGroup: document.getElementById("compare-input-group"),
    repoInput: document.getElementById("repo-input"),
    repoAInput: document.getElementById("repo-a-input"),
    repoBInput: document.getElementById("repo-b-input"),
    repoError: document.getElementById("repo-input-error"),
    compareError: document.getElementById("compare-input-error"),
    randomRedBtn: document.getElementById("random-red-btn"),
    randomGreenBtn: document.getElementById("random-green-btn"),
    quickFillHint: document.getElementById("quick-fill-hint"),
    geminiKeyInput: document.getElementById("gemini-key-input"),
    maxPagesSelect: document.getElementById("max-pages-select"),
    runSingleBtn: document.getElementById("run-single-btn"),
    runCompareBtn: document.getElementById("run-compare-btn"),
    exampleChips: document.getElementById("example-chips"),
    statusBanner: document.getElementById("status-banner"),
    loadingPanel: document.getElementById("loading-panel"),
    loadingTitle: document.getElementById("loading-title"),
    loadingSubtitle: document.getElementById("loading-subtitle"),
    reportRoot: document.getElementById("report-root"),
    announcer: document.getElementById("aria-announcer"),
  };

  /* ---------------- Safe DOM & Formatting Helpers ---------------- */

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "class") {
        node.className = String(value);
      } else if (key === "text") {
        node.textContent = String(value);
      } else if (key === "dataset" && typeof value === "object") {
        for (const [dk, dv] of Object.entries(value)) {
          node.dataset[dk] = String(dv);
        }
      } else if (key.startsWith("on") && typeof value === "function") {
        node.addEventListener(key.slice(2), value);
      } else {
        node.setAttribute(key, String(value));
      }
    }
    const list = Array.isArray(children) ? children : [children];
    for (const child of list) {
      if (child === null || child === undefined || child === false) continue;
      if (typeof child === "string" || typeof child === "number") {
        node.appendChild(document.createTextNode(String(child)));
      } else {
        node.appendChild(child);
      }
    }
    return node;
  }

  function safeHref(url) {
    try {
      const parsed = new URL(String(url));
      if (parsed.protocol === "https:" || parsed.protocol === "http:") {
        return parsed.href;
      }
    } catch {
      return null;
    }
    return null;
  }

  function extLink(url, text, className = "") {
    const href = safeHref(url);
    if (!href) return el("span", { class: className, text });
    return el("a", {
      href,
      target: "_blank",
      rel: "noopener noreferrer",
      class: className,
      text,
    });
  }

  function fmtInt(n) {
    return typeof n === "number" ? n.toLocaleString("en-US") : "N/A";
  }

  function fmtPct(v, digits = 1) {
    if (typeof v !== "number") return "N/A";
    return `${(v * 100).toFixed(digits)}%`;
  }

  function fmtHours(h) {
    if (typeof h !== "number") return "N/A";
    return h < 24 ? `${h.toFixed(1)}h` : `${(h / 24).toFixed(1)}d`;
  }

  function fmtDateUtc(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return `${d.toISOString().slice(0, 16).replace("T", " ")} UTC`;
  }

  function stripSimpleMarkdownBold(text) {
    const frag = document.createDocumentFragment();
    const parts = String(text || "").split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    for (const part of parts) {
      if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
        frag.appendChild(el("strong", { text: part.slice(2, -2) }));
      } else if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
        frag.appendChild(el("code", { text: part.slice(1, -1) }));
      } else if (part) {
        frag.appendChild(document.createTextNode(part));
      }
    }
    return frag;
  }

  function pillClassForClassification(classification) {
    if (classification === "deep_systems_infra" || classification === "substantial_application_platform") {
      return "pill-healthy";
    }
    if (classification === "framework_or_sdk") return "pill-watch";
    if (classification === "thin_wrapper_risk") return "pill-danger";
    return "pill-neutral";
  }

  function pillClassForBusFactor(risk) {
    if (risk === "healthy") return "pill-healthy";
    if (risk === "moderate") return "pill-watch";
    if (risk === "high" || risk === "critical") return "pill-danger";
    return "pill-neutral";
  }

  function pillClassForHype(signal) {
    if (signal === "engineering_heavy") return "pill-healthy";
    if (signal === "balanced" || signal === "early_stage") return "pill-accent";
    return "pill-danger";
  }

  function announce(msg) {
    els.announcer.textContent = "";
    window.setTimeout(() => {
      els.announcer.textContent = msg;
    }, 60);
  }

  /* ---------------- Mode Switching & Validation ---------------- */

  function setMode(mode) {
    state.mode = mode;
    for (const tab of els.tabs) {
      const active = tab.dataset.mode === mode;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
    }
    const isSingle = mode === "single";
    els.singleGroup.hidden = !isSingle;
    els.compareGroup.hidden = isSingle;
    els.repoInput.required = isSingle;
    els.repoAInput.required = !isSingle;
    els.repoBInput.required = !isSingle;
    if (els.inputOuterLabel) {
      els.inputOuterLabel.textContent = isSingle
        ? "Enter a GitHub repository to audit"
        : "Enter two GitHub repositories to compare";
      els.inputOuterLabel.setAttribute("for", isSingle ? "repo-input" : "repo-a-input");
    }
    if (els.inputFormatHint) {
      els.inputFormatHint.replaceChildren(
        isSingle ? "Format: " : "Format: ",
        el("code", { text: isSingle ? "owner/repo" : "owner/repoA" }),
        isSingle ? " or full GitHub URL" : " vs. ",
        isSingle ? null : el("code", { text: "owner/repoB" })
      );
    }
    if (els.quickFillHint) els.quickFillHint.textContent = "";
    clearErrors();
  }

  function quickFillRandom(tone) {
    clearErrors();
    if (state.mode === "single") {
      const pool = tone === "red" ? RANDOM_RED_REPOS : RANDOM_GREEN_REPOS;
      const idxKey = tone === "red" ? "redPickIdx" : "greenPickIdx";
      // Cycle without repeating back-to-back so every click shows a fresh repo.
      const chosen = pool[state[idxKey] % pool.length];
      state[idxKey] += 1;
      els.repoInput.value = chosen;
      els.repoInput.focus();
      els.quickFillHint.textContent = `Filled ${chosen} — click Run Audit to test live.`;
      announce(`Filled input with ${chosen}. Press Run Audit to analyze live.`);
      return;
    }

    const pairs = tone === "red" ? RANDOM_RED_COMPARE_PAIRS : RANDOM_GREEN_COMPARE_PAIRS;
    const idxKey = tone === "red" ? "redPickIdx" : "greenPickIdx";
    const [a, b] = pairs[state[idxKey] % pairs.length];
    state[idxKey] += 1;
    els.repoAInput.value = a;
    els.repoBInput.value = b;
    els.repoAInput.focus();
    els.quickFillHint.textContent = `Filled ${a} vs. ${b} — click Run Audit to compare live.`;
    announce(`Filled comparison inputs with ${a} and ${b}.`);
  }

  function clearErrors() {
    els.repoError.classList.remove("is-visible");
    els.compareError.classList.remove("is-visible");
    els.singleGroup.classList.remove("has-error");
    els.compareGroup.classList.remove("has-error");
    els.statusBanner.hidden = true;
    for (const inp of [els.repoInput, els.repoAInput, els.repoBInput]) {
      inp.setAttribute("aria-invalid", "false");
      inp.removeAttribute("aria-describedby");
    }
  }

  function flagFieldError(inputEl, groupEl, errorEl) {
    groupEl.classList.add("has-error");
    errorEl.classList.add("is-visible");
    inputEl.setAttribute("aria-invalid", "true");
    inputEl.setAttribute("aria-describedby", errorEl.id);
    inputEl.focus();
  }

  function syncFieldAria(inputEl) {
    if (!inputEl.matches("input")) return;
    const invalid = inputEl.matches(":user-invalid");
    const errorId = inputEl.dataset.error;
    const errorEl = errorId ? document.getElementById(errorId) : null;
    if (invalid) {
      inputEl.setAttribute("aria-invalid", "true");
      if (errorEl) {
        inputEl.setAttribute("aria-describedby", errorId);
        errorEl.classList.add("is-visible");
      }
    } else {
      inputEl.setAttribute("aria-invalid", "false");
      inputEl.removeAttribute("aria-describedby");
      if (errorEl) errorEl.classList.remove("is-visible");
      inputEl.closest(".input-pill-shell")?.classList.remove("has-error");
    }
  }

  /* ---------------- Clipboard & JSON Download Actions ---------------- */

  function downloadEvidenceJson(payload) {
    const isCompare = payload.kind === "compare";
    const jsonObj = isCompare ? payload.comparison : payload.evidence;
    const rawName = isCompare
      ? `${payload.comparison.repo_a.repo.name}-vs-${payload.comparison.repo_b.repo.name}-evidence.json`
      : `${payload.evidence.repo.full_name.replace("/", "-")}-evidence.json`;
    const filename = rawName.toLowerCase().replace(/[^a-z0-9._-]+/g, "-");

    const blob = new Blob([`${JSON.stringify(jsonObj, null, 2)}\n`], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = el("a", { href: url, download: filename });
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    announce(`Downloaded ${filename}`);
  }

  async function copyMarkdownBrief(markdown, btnEl) {
    let copied = false;
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try {
        await Promise.race([
          navigator.clipboard.writeText(markdown),
          new Promise((_, reject) => window.setTimeout(() => reject(new Error("timeout")), 350)),
        ]);
        copied = true;
      } catch {
        copied = false;
      }
    }
    if (!copied) {
      try {
        const ta = el("textarea", { "aria-hidden": "true" });
        ta.value = markdown;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        ta.style.pointerEvents = "none";
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        copied = Boolean(document.execCommand("copy"));
        ta.remove();
      } catch {
        copied = false;
      }
    }
    const prev = btnEl.dataset.defaultLabel || btnEl.textContent;
    btnEl.dataset.defaultLabel = prev;
    btnEl.textContent = copied ? "Copied Brief!" : "Copy Ready (Select)";
    announce(copied ? "Markdown diligence brief copied to clipboard." : "Brief prepared for copying.");
    window.setTimeout(() => {
      btnEl.textContent = prev;
    }, 1800);
  }

  /* ---------------- Shared Report Sub-Components ---------------- */

  function renderTruncationCallout(warnings, labelPrefix = "") {
    if (!warnings || warnings.length === 0) return null;
    const isHardError = warnings.some(
      (w) => w.reason === "rate_limited" || w.reason === "endpoint_error"
    );
    const baseTitle = isHardError
      ? "Partial Data / API Error Warning"
      : "Bounded API Window (High-Velocity Lower Bound)";
    const title = labelPrefix ? `${baseTitle} — ${labelPrefix}` : baseTitle;
    return el(
      "div",
      {
        class: `truncation-callout${isHardError ? " truncation-callout-error" : ""}`,
        role: "note",
      },
      [
        el("p", { class: "truncation-title", text: title }),
        el(
          "ul",
          { class: "truncation-list" },
          warnings.map((w) =>
            el("li", {}, [
              el("code", { text: w.endpoint }),
              `: ${w.message}`,
            ])
          )
        ),
      ]
    );
  }

  function renderToolbar(payload, titleNode, timestampIso, synthesis) {
    const isGemini = synthesis.mode === "gemini";
    const modeText = isGemini
      ? `AI Synthesis · ${synthesis.model_name || "Gemini"}`
      : "Deterministic · Stage 1 Only";

    const copyBtn = el("button", {
      type: "button",
      class: "btn-secondary",
      text: "Copy Markdown Brief",
    });
    copyBtn.addEventListener("click", () => copyMarkdownBrief(payload.markdown, copyBtn));

    const dlBtn = el("button", {
      type: "button",
      class: "btn-secondary",
      text: "Download evidence.json",
    });
    dlBtn.addEventListener("click", () => downloadEvidenceJson(payload));

    const metaPills = [
      el("span", {
        class: `pill ${state.isSampleView ? "pill-watch" : "pill-healthy"}`,
        text: state.isSampleView ? "Pre-computed Sample" : "Live Audit",
      }),
      el("span", {
        class: `pill ${isGemini ? "pill-accent" : "pill-neutral"}`,
        text: modeText,
      }),
      el("span", {
        class: "report-timestamp",
        text: fmtDateUtc(timestampIso),
      }),
    ];

    return el("div", { class: "report-toolbar" }, [
      el("div", { class: "report-meta-stack" }, [
        titleNode,
        el("div", { class: "report-meta-group" }, metaPills),
      ]),
      el("div", { class: "report-actions" }, [copyBtn, dlBtn]),
    ]);
  }

  function renderChecklistCard(items, title = "Red Flags & Human Verification Gate") {
    return el("section", { class: "editorial-card" }, [
      el("div", { class: "card-header" }, [
        el("h3", { class: "card-title", text: title }),
        el("span", { class: "card-kicker", text: "Human-in-the-loop" }),
      ]),
      el(
        "ul",
        { class: "checklist" },
        (items || []).map((item) =>
          el("li", { class: "checklist-item" }, [
            el("label", {}, [
              el("input", { type: "checkbox" }),
              el("span", {}, [stripSimpleMarkdownBold(item)]),
            ]),
          ])
        )
      ),
    ]);
  }

  function renderQuestionsCard(questions, title = "5 Hard Technical Questions for the Founder") {
    return el("section", { class: "editorial-card" }, [
      el("div", { class: "card-header" }, [
        el("h3", { class: "card-title", text: title }),
        el("span", { class: "card-kicker", text: "Partner Call Prep" }),
      ]),
      el(
        "ol",
        { class: "questions-list" },
        (questions || []).slice(0, 5).map((q, idx) =>
          el("li", { class: "question-item" }, [
            el("span", { class: "question-num", text: String(idx + 1).padStart(2, "0") }),
            el("p", { class: "question-text" }, [stripSimpleMarkdownBold(q)]),
          ])
        )
      ),
    ]);
  }

  /* ---------------- Single-Repository Brief Renderer ---------------- */

  function paceSummary(vel) {
    if (!vel.commits_90d) {
      return {
        pct: 4,
        tone: "danger",
        stat: "0 / 90d",
        label: "Dormant — no commits in 90 days",
        kpiVal: "0 / 90d",
        isDanger: true,
      };
    }
    const perDay = vel.observed_commits_per_day || vel.commits_90d / 90;
    if (perDay >= 15) {
      return {
        pct: 98,
        tone: "healthy",
        stat: `~${perDay.toFixed(0)}/day`,
        label: `Very high velocity (${fmtInt(vel.commits_90d)}+ in ${Math.round(vel.observed_commit_span_days || 90)}d)`,
        kpiVal: `~${perDay.toFixed(1)}/day`,
        isDanger: false,
      };
    }
    if (perDay >= 3) {
      return {
        pct: 80,
        tone: "healthy",
        stat: `~${perDay.toFixed(1)}/day`,
        label: `Active shipping (${fmtInt(vel.commits_90d)}${vel.commits_90d_truncated ? "+" : ""} recent commits)`,
        kpiVal: `~${perDay.toFixed(1)}/day`,
        isDanger: false,
      };
    }
    if (perDay >= 0.5) {
      return {
        pct: 52,
        tone: "accent",
        stat: `${fmtInt(vel.commits_90d)} / 90d`,
        label: `Steady pace (~${perDay.toFixed(1)} commits/day)`,
        kpiVal: `${fmtInt(vel.commits_90d)} / 90d`,
        isDanger: false,
      };
    }
    return {
      pct: 22,
      tone: "watch",
      stat: `${fmtInt(vel.commits_90d)} / 90d`,
      label: `Slow pace (${vel.commits_30d} in last 30 days)`,
      kpiVal: `${fmtInt(vel.commits_90d)} / 90d`,
      isDanger: false,
    };
  }

  function teamResilienceSummary(bf, vel) {
    if (!bf.active_contributors_90d) {
      return {
        pct: 6,
        tone: "danger",
        stat: "0 devs",
        label: "No active human contributors in 90d",
      };
    }
    const devs = `${bf.active_contributors_90d}${bf.active_contributors_is_lower_bound ? "+" : ""}`;
    const top1Pct = bf.top_1_contributor_share ? `${Math.round(bf.top_1_contributor_share * 100)}%` : "N/A";
    const span = bf.active_contributors_is_lower_bound && vel.observed_commit_span_days
      ? `${Math.round(vel.observed_commit_span_days)}d slice`
      : "90d";
    const map = {
      healthy: { pct: 90, tone: "healthy", label: `${devs} devs (${span}) · Top dev writes ${top1Pct}` },
      moderate: { pct: 58, tone: "watch", label: `${devs} devs (${span}) · Top dev writes ${top1Pct}` },
      high: { pct: 30, tone: "danger", label: `Key-person risk · 1 dev writes ${top1Pct}` },
      critical: { pct: 14, tone: "danger", label: `Single-maintainer risk (${top1Pct})` },
    };
    const picked = map[bf.bus_factor_risk] || { pct: 40, tone: "watch", label: `${devs} active devs` };
    return { ...picked, stat: `${devs} devs` };
  }

  function inferIssueCategory(themeText) {
    const t = String(themeText || "").toLowerCase();
    if (/security|poison|vuln|cve|oom|sandbox|permission|auth|guardrail/.test(t)) {
      return { label: "Security / Safety", cls: "pill-danger" };
    }
    if (/cost|token|billing|price/.test(t)) {
      return { label: "Cost & Accounting", cls: "pill-watch" };
    }
    if (/self-host|docker|deploy|pod|startup|404|routing|dashboard|storage|gcs/.test(t)) {
      return { label: "Deployment & Ops", cls: "pill-watch" };
    }
    if (/durab|state|memory|replay|hang|deadlock|retry|idempoten|crash/.test(t)) {
      return { label: "Reliability & State", cls: "pill-danger" };
    }
    return { label: "Runtime / API", cls: "pill-accent" };
  }

  function groupCapabilities(arch) {
    const groups = [];
    const infra = arch.systems_infra_dependencies || [];
    const llm = arch.llm_sdk_dependencies || [];

    const buckets = [
      {
        title: "Observability & Telemetry",
        match: (d) => /opentelemetry|logfire|prometheus|prom-client/.test(d),
        chipCls: "dep-chip dep-chip-infra",
      },
      {
        title: "Databases, Storage & Queues",
        match: (d) => /clickhouse|prisma|drizzle|sql|psycopg|asyncpg|pg|redis|bullmq|celery|kafka|nats|temporal|qdrant|chroma|lancedb|weaviate|faiss|duckdb|polars|pyarrow/.test(d),
        chipCls: "dep-chip dep-chip-infra",
      },
      {
        title: "Sandboxes, RPC & Runtimes",
        match: (d) => /e2b|modal|mcp|playwright|docker|kubernetes|grpc|protobuf|tokio|tonic|axum|pyo3|maturin|torch|vllm|triton|onnx|tree-sitter/.test(d),
        chipCls: "dep-chip dep-chip-infra",
      },
    ];

    const used = new Set();
    for (const b of buckets) {
      const matched = infra.filter((d) => b.match(d));
      if (matched.length) {
        matched.forEach((d) => used.add(d));
        groups.push({ title: b.title, items: matched.slice(0, 5), extra: Math.max(0, matched.length - 5), chipCls: b.chipCls });
      }
    }

    const otherInfra = infra.filter((d) => !used.has(d));
    if (otherInfra.length) {
      groups.push({ title: "Core Runtime Libraries", items: otherInfra.slice(0, 5), extra: Math.max(0, otherInfra.length - 5), chipCls: "dep-chip dep-chip-infra" });
    }

    if (llm.length) {
      groups.push({ title: "Upstream AI Model APIs", items: llm.slice(0, 6), extra: Math.max(0, llm.length - 6), chipCls: "dep-chip dep-chip-llm" });
    }

    return groups;
  }

  function speedTag(hours, fastMax, slowMin) {
    if (typeof hours !== "number") return "";
    if (hours <= fastMax) return " (Fast)";
    if (hours >= slowMin) return " (Slow)";
    return " (Moderate)";
  }

  function renderHealthScorecard(ev) {
    const arch = ev.architecture;
    const vel = ev.velocity;
    const bf = ev.bus_factor;

    const archTone =
      arch.substance_score >= 70 ? "healthy" : arch.substance_score >= 45 ? "watch" : "danger";
    const pace = paceSummary(vel);
    const team = teamResilienceSummary(bf, vel);

    const makeMeter = (name, stat, pct, tone, caption) =>
      el("div", { class: "meter-card" }, [
        el("div", { class: "meter-top" }, [
          el("span", { class: "meter-name", text: name }),
          el("span", { class: "meter-stat", text: stat }),
        ]),
        el("div", { class: "meter-track", "aria-hidden": "true" }, [
          el("div", {
            class: `meter-fill meter-fill-${tone}`,
            style: `width: ${Math.max(4, Math.min(100, pct))}%;`,
          }),
        ]),
        el("span", { class: "meter-caption", text: caption }),
      ]);

    const checks = [
      ["Automated Tests", arch.has_tests],
      ["CI Pipeline", arch.has_ci],
      ["Docker / Self-Host", arch.has_docker],
      ["Benchmarks / Evals", arch.has_benchmarks_or_evals],
    ];

    return el("div", { class: "health-scorecard" }, [
      el("div", { class: "meter-grid" }, [
        makeMeter(
          "Tech Depth",
          `${arch.substance_score}/100`,
          arch.substance_score,
          archTone,
          CLASS_LABELS[arch.classification] || arch.classification
        ),
        makeMeter("Shipping Pace", pace.stat, pace.pct, pace.tone, pace.label),
        makeMeter("Team Depth", team.stat, team.pct, team.tone, team.label),
      ]),
      el("div", { class: "readiness-strip", "aria-label": "Production readiness checks" }, [
        el("span", { class: "readiness-label", text: "Hygiene:" }),
        ...checks.map(([label, ok]) =>
          el("span", {
            class: `readiness-pill ${ok ? "readiness-pass" : "readiness-miss"}`,
            text: `${ok ? "✓" : "✗"} ${label}`,
          })
        ),
      ]),
    ]);
  }

  function renderSingleBrief(payload) {
    const ev = payload.evidence;
    const syn = payload.synthesis;
    const repo = ev.repo;
    const vel = ev.velocity;
    const bf = ev.bus_factor;
    const hype = ev.hype_substance;
    const arch = ev.architecture;
    const pace = paceSummary(vel);

    const root = document.createDocumentFragment();

    // 1. Toolbar
    root.appendChild(
      renderToolbar(
        payload,
        extLink(repo.html_url, repo.full_name, "report-repo-link"),
        ev.collected_at,
        syn
      )
    );

    // 2. Tight Executive Verdict Banner + 3-Bar Visual Scorecard
    const classLabel = CLASS_LABELS[arch.classification] || arch.classification;
    const bfLabel = BUS_FACTOR_LABELS[bf.bus_factor_risk] || bf.bus_factor_risk;
    const hypeLabel = HYPE_LABELS[hype.hype_signal] || hype.hype_signal;

    const bannerChildren = [
      el("div", { class: "verdict-badges" }, [
        el("span", {
          class: `pill ${pillClassForClassification(arch.classification)}`,
          text: classLabel,
        }),
        el("span", {
          class: `pill ${pillClassForHype(hype.hype_signal)}`,
          text: hypeLabel,
        }),
        el("span", {
          class: `pill ${pillClassForBusFactor(bf.bus_factor_risk)}`,
          text: bfLabel,
        }),
        el("span", {
          class: "pill pill-neutral pill-mono",
          text: `${fmtInt(repo.stars)} stars · ${repo.license_spdx || "No license"}`,
        }),
      ]),
      el("h2", { class: "verdict-headline", text: syn.verdict_headline }),
      el("p", { class: "verdict-thesis" }, [stripSimpleMarkdownBold(syn.executive_verdict)]),
      renderHealthScorecard(ev),
    ];

    const truncCallout = renderTruncationCallout(ev.truncation_warnings);
    if (truncCallout) bannerChildren.push(truncCallout);

    root.appendChild(el("section", { class: "verdict-banner" }, bannerChildren));

    // 3. 4-Card Verified KPI Row (human-first plain English + deterministic numbers)
    const commitsSub = !vel.commits_90d
      ? "Inactive repository · no recent releases"
      : vel.commits_90d_truncated && vel.observed_commit_span_days
        ? `${fmtInt(vel.commits_90d)}+ commits in ${Math.round(vel.observed_commit_span_days)}d · ${vel.releases_90d} releases (90d)`
        : `${fmtInt(vel.commits_30d)} in last 30d · ${vel.releases_90d} releases (90d)`;

    const top1Name = bf.top_contributors?.[0]?.login ? `@${bf.top_contributors[0].login}` : null;
    const top1KpiVal = bf.active_contributors_90d ? fmtPct(bf.top_1_contributor_share, 0) : "0 active";
    const top1Sub = top1Name
      ? `${top1Name} writes ${fmtPct(bf.top_1_contributor_share, 0)} of code · Top 2 write ${fmtPct(bf.top_2_contributor_share, 0)}`
      : "No active human commits sampled in last 90 days";

    const devPrimary = `${fmtInt(bf.active_contributors_90d)}${bf.active_contributors_is_lower_bound ? "+" : ""}`;
    const devWindow =
      bf.active_contributors_is_lower_bound && vel.observed_commit_span_days
        ? `${Math.round(vel.observed_commit_span_days)}d slice`
        : "last 90d";

    root.appendChild(
      el("section", { class: "kpi-grid", "aria-label": "Verified engineering KPIs" }, [
        el("div", { class: "kpi-card" }, [
          el("span", { class: "kpi-label", text: "Shipping Pace" }),
          el("div", { class: "kpi-value-row" }, [
            el("span", {
              class: `kpi-value${pace.isDanger ? " kpi-value-danger" : ""}`,
              text: pace.kpiVal,
            }),
          ]),
          el("span", { class: "kpi-sub", text: commitsSub }),
        ]),
        el("div", { class: "kpi-card" }, [
          el("span", { class: "kpi-label", text: "Top Engineer Share" }),
          el("div", { class: "kpi-value-row" }, [
            el("span", {
              class: `kpi-value${!bf.active_contributors_90d ? " kpi-value-danger" : ""}`,
              text: top1KpiVal,
            }),
            el("span", {
              class: `pill ${pillClassForBusFactor(bf.bus_factor_risk)}`,
              text: bfLabel,
            }),
          ]),
          el("span", { class: "kpi-sub", text: top1Sub }),
        ]),
        el("div", { class: "kpi-card" }, [
          el("span", { class: "kpi-label", text: "Active Engineers" }),
          el("div", { class: "kpi-value-row" }, [
            el("span", {
              class: `kpi-value${!bf.active_contributors_90d ? " kpi-value-danger" : ""}`,
              text: devPrimary,
            }),
          ]),
          el("span", {
            class: "kpi-sub",
            text: `${devWindow} · External PRs ${fmtPct(bf.external_pr_ratio, 0)} (${fmtPct(bf.external_pr_merged_ratio, 0)} merged)`,
          }),
        ]),
        el("div", { class: "kpi-card" }, [
          el("span", { class: "kpi-label", text: "Tech Substance Score" }),
          el("div", { class: "kpi-value-row" }, [
            el("span", {
              class: `kpi-value${arch.substance_score < 45 ? " kpi-value-danger" : ""}`,
              text: `${arch.substance_score}/100`,
            }),
          ]),
          el("span", {
            class: "kpi-sub",
            text: `${classLabel} · ${hypeLabel}`,
          }),
        ]),
      ])
    );

    // 4. Tech Stack & Team/Velocity 2-Column Row
    const langEntries = Object.entries(arch.languages_pct || {}).filter(([, pct]) => pct >= 0.5);
    const displayLangs = langEntries.length
      ? langEntries.slice(0, 6)
      : Object.entries(arch.languages_pct || {}).slice(0, 4);

    const stackCardChildren = [
      el("div", { class: "card-header" }, [
        el("h3", { class: "card-title", text: "What It's Built On" }),
        el("span", {
          class: "card-kicker",
          text: `Codebase · ${(arch.total_language_bytes / 1_000_000).toFixed(2)} MB`,
        }),
      ]),
    ];

    if (displayLangs.length) {
      stackCardChildren.push(
        el(
          "div",
          { class: "lang-bar", "aria-hidden": "true" },
          displayLangs.map(([lang, pct], i) =>
            el("div", {
              class: "lang-segment",
              style: `width: ${Math.max(pct, 1)}%; background: ${LANG_COLORS[i % LANG_COLORS.length]};`,
              title: `${lang}: ${pct}%`,
            })
          )
        ),
        el(
          "div",
          { class: "lang-legend" },
          displayLangs.map(([lang, pct], i) =>
            el("span", { class: "lang-legend-item" }, [
              el("span", {
                class: "lang-dot",
                style: `background: ${LANG_COLORS[i % LANG_COLORS.length]};`,
              }),
              `${lang} ${pct.toFixed(0)}%`,
            ])
          )
        )
      );
    }

    const capGroups = groupCapabilities(arch);
    if (capGroups.length) {
      stackCardChildren.push(
        el(
          "div",
          { class: "capability-list" },
          capGroups.map((g) =>
            el("div", { class: "capability-row" }, [
              el("span", { class: "capability-title", text: g.title }),
              ...g.items.map((dep) => el("span", { class: g.chipCls, text: dep })),
              g.extra > 0
                ? el("span", { class: "dep-chip", text: `+${g.extra} more` })
                : null,
            ])
          )
        )
      );
    }

    if (arch.manifests_parsed?.length) {
      stackCardChildren.push(
        el("details", { class: "inline-disclosure" }, [
          el("summary", {
            class: "inline-disclosure-summary",
            text: `Inspect ${arch.manifests_parsed.length} parsed manifest file(s)`,
          }),
          el("div", { class: "inline-disclosure-body tag-cloud" }, [
            ...arch.manifests_parsed.map((m) => el("span", { class: "dep-chip", text: m.path })),
          ]),
        ])
      );
    }

    // Contributor concentration visual bar inside Velocity & Team Health card
    const velocityCardChildren = [
      el("div", { class: "card-header" }, [
        el("h3", { class: "card-title", text: "Team & Delivery Health" }),
        el("span", { class: "card-kicker", text: "Stage 1 Verified" }),
      ]),
    ];

    if (bf.top_contributors?.length) {
      const c1 = bf.top_contributors[0];
      const c2 = bf.top_contributors[1];
      const share1 = Math.round((c1.share || 0) * 100);
      const share2 = c2 ? Math.round((c2.share || 0) * 100) : 0;
      const rest = Math.max(0, 100 - share1 - share2);
      const segments = [
        { label: `@${c1.login} (${share1}%)`, pct: share1, color: CONTRIB_COLORS[0] },
      ];
      if (c2 && share2 > 0) {
        segments.push({ label: `@${c2.login} (${share2}%)`, pct: share2, color: CONTRIB_COLORS[1] });
      }
      if (rest > 0) {
        segments.push({ label: `Rest of team (${rest}%)`, pct: rest, color: CONTRIB_COLORS[2] });
      }
      velocityCardChildren.push(
        el("div", { class: "contrib-block" }, [
          el("div", { class: "contrib-header" }, [
            el("span", { class: "dep-group-label", text: "Commit Share Across Engineers" }),
          ]),
          el(
            "div",
            { class: "contrib-bar", "aria-hidden": "true" },
            segments.map((s) =>
              el("div", {
                class: "contrib-seg",
                style: `width: ${Math.max(s.pct, 2)}%; background: ${s.color};`,
                title: s.label,
              })
            )
          ),
          el(
            "div",
            { class: "contrib-legend" },
            segments.map((s) =>
              el("span", { class: "lang-legend-item" }, [
                el("span", { class: "lang-dot", style: `background: ${s.color};` }),
                s.label,
              ])
            )
          ),
        ])
      );
    }

    const velocityRows = [
      [
        "Release Cadence",
        vel.uses_tags_fallback
          ? `${vel.releases_sampled} tag(s) · latest ${vel.latest_release_tag || "none"}`
          : vel.median_days_between_releases
            ? `Every ~${vel.median_days_between_releases}d (${vel.latest_release_tag || "none"})`
            : `${vel.releases_90d} in 90d (${vel.latest_release_tag || "none"})`,
      ],
      [
        "PR Review Speed",
        `${fmtHours(vel.median_pr_merge_hours)}${speedTag(vel.median_pr_merge_hours, 24, 120)} · ${fmtPct(vel.pr_merge_rate, 0)} merged`,
      ],
      [
        "Issue Resolution",
        `${fmtHours(vel.median_issue_close_hours)}${speedTag(vel.median_issue_close_hours, 72, 336)} · ${fmtPct(vel.issue_close_rate, 0)} closed`,
      ],
      [
        "Stars vs. Team Size",
        hype.stars_per_active_contributor
          ? `${hype.stars_per_active_contributor_is_upper_bound ? "<= " : ""}${fmtInt(Math.round(hype.stars_per_active_contributor))} stars/dev`
          : "No active devs (dormant)",
      ],
      [
        "Automation Noise",
        `${fmtPct(bf.bot_commit_share, 0)} bot commits (excluded)`,
      ],
    ];

    velocityCardChildren.push(
      el(
        "dl",
        { class: "metric-dl" },
        velocityRows.map(([k, v]) =>
          el("div", { class: "metric-row" }, [el("dt", { text: k }), el("dd", { text: v })])
        )
      )
    );

    root.appendChild(
      el("div", { class: "card-grid-2" }, [
        el("section", { class: "editorial-card" }, stackCardChildren),
        el("section", { class: "editorial-card" }, velocityCardChildren),
      ])
    );

    // 5. Production Failure Modes (deduplicated: 3 crisp risk cards + collapsible raw table in AI mode)
    const hasAiThemes = syn.mode === "gemini" && syn.production_failure_themes?.length > 0;
    const failureChildren = [
      el("div", { class: "card-header" }, [
        el("h3", { class: "card-title", text: "Where It Breaks in Production" }),
        el("span", {
          class: "card-kicker",
          text: `${ev.failure_modes?.length || 0} verified open GitHub issues`,
        }),
      ]),
    ];

    if (hasAiThemes) {
      failureChildren.push(
        el(
          "ul",
          { class: "theme-list" },
          syn.production_failure_themes.map((t) => {
            const cat = inferIssueCategory(`${t.theme} ${t.impact}`);
            return el("li", { class: "theme-item" }, [
              el("div", { class: "theme-head-row" }, [
                el("p", { class: "theme-item-title", text: t.theme }),
                el("span", { class: `pill ${cat.cls}`, text: cat.label }),
              ]),
              el("p", { class: "theme-item-impact", text: t.impact }),
              t.cited_issue_urls?.length
                ? el(
                    "div",
                    { class: "theme-citations" },
                    t.cited_issue_urls.map((u) => {
                      const num = u.replace(/\/$/, "").split("/").pop();
                      return extLink(u, `GitHub #${num}`, "issue-link-pill");
                    })
                  )
                : null,
            ]);
          })
        )
      );
    }

    if (ev.failure_modes?.length) {
      const issueTableEl = el(
        "div",
        {
          class: "table-wrapper",
          tabindex: "0",
          role: "region",
          "aria-labelledby": "failure-table-caption",
        },
        [
          el("table", { class: "data-table" }, [
            el("caption", {
              id: "failure-table-caption",
              text: "Verified open GitHub bug & reliability issues (exact citations)",
            }),
            el("thead", {}, [
              el("tr", {}, [
                el("th", { scope: "col", text: "Issue" }),
                el("th", { scope: "col", text: "Failure / Bug Title" }),
                el("th", { scope: "col", text: "Reactions" }),
                el("th", { scope: "col", text: "Comments" }),
                el("th", { scope: "col", text: "Labels" }),
              ]),
            ]),
            el(
              "tbody",
              {},
              ev.failure_modes.slice(0, 6).map((issue) =>
                el("tr", {}, [
                  el("th", { scope: "row" }, [
                    extLink(issue.html_url, `#${issue.number}`, "issue-link-pill"),
                  ]),
                  el("td", { dataset: { label: "Issue" }, text: issue.title }),
                  el("td", {
                    class: "num-cell",
                    dataset: { label: "Reactions" },
                    text: fmtInt(issue.reactions_total),
                  }),
                  el("td", {
                    class: "num-cell",
                    dataset: { label: "Comments" },
                    text: fmtInt(issue.comments),
                  }),
                  el(
                    "td",
                    { dataset: { label: "Labels" } },
                    issue.labels?.length
                      ? el(
                          "div",
                          { class: "tag-cloud" },
                          issue.labels
                            .slice(0, 3)
                            .map((l) => el("span", { class: "dep-chip", text: l }))
                        )
                      : "—"
                  ),
                ])
              )
            ),
          ]),
        ]
      );

      if (hasAiThemes) {
        failureChildren.push(
          el("details", { class: "inline-disclosure" }, [
            el("summary", {
              class: "inline-disclosure-summary",
              text: `Inspect raw issue table (${Math.min(6, ev.failure_modes.length)} verified open issues)`,
            }),
            el("div", { class: "inline-disclosure-body" }, [issueTableEl]),
          ])
        );
      } else {
        failureChildren.push(issueTableEl);
      }
    } else {
      failureChildren.push(
        el("p", {
          class: "verdict-thesis",
          text: "No high-engagement open bug or reliability issues surfaced in the sampled window.",
        })
      );
    }

    root.appendChild(
      el("section", { class: "editorial-card editorial-card-full" }, failureChildren)
    );

    // 6. Red Flags Checklist & 5 Hard Technical Questions
    root.appendChild(
      el("div", { class: "card-grid-2" }, [
        renderChecklistCard(syn.red_flags_and_verification_gates),
        renderQuestionsCard(syn.founder_questions),
      ])
    );

    return root;
  }

  /* ---------------- Comparative Brief Renderer ---------------- */

  function renderCompareBrief(payload) {
    const comp = payload.comparison;
    const a = comp.repo_a;
    const b = comp.repo_b;
    const syn = payload.synthesis;

    const root = document.createDocumentFragment();

    const titleNode = el("div", { class: "report-meta-group" }, [
      extLink(a.repo.html_url, a.repo.full_name, "report-repo-link"),
      el("span", { class: "vs-badge", text: "vs" }),
      extLink(b.repo.html_url, b.repo.full_name, "report-repo-link"),
    ]);
    root.appendChild(renderToolbar(payload, titleNode, comp.collected_at, syn));

    // Executive Comparison Banner + 2-Card Visual Head-to-Head Summary
    const paceA = a.velocity.observed_commits_per_day || 0;
    const paceB = b.velocity.observed_commits_per_day || 0;
    const makeCompareCard = (bundle) => {
      const score = bundle.architecture.substance_score;
      const tone = score >= 70 ? "healthy" : score >= 45 ? "watch" : "danger";
      const p = paceSummary(bundle.velocity);
      return el("div", { class: "meter-card" }, [
        el("div", { class: "meter-top" }, [
          el("span", { class: "meter-name", text: bundle.repo.full_name }),
          el("span", { class: "meter-stat", text: `${score}/100` }),
        ]),
        el("div", { class: "meter-track", "aria-hidden": "true" }, [
          el("div", {
            class: `meter-fill meter-fill-${tone}`,
            style: `width: ${Math.max(4, score)}%;`,
          }),
        ]),
        el("span", {
          class: "meter-caption",
          text: `${p.stat} · ${fmtInt(bundle.repo.stars)} stars · ${BUS_FACTOR_LABELS[bundle.bus_factor.bus_factor_risk] || bundle.bus_factor.bus_factor_risk}`,
        }),
      ]);
    };

    const bannerChildren = [
      el("div", { class: "verdict-badges" }, [
        el("span", {
          class: `pill ${pillClassForClassification(a.architecture.classification)} pill-mono`,
          text: `${a.repo.name}: ${a.architecture.substance_score}/100`,
        }),
        el("span", {
          class: `pill ${pillClassForClassification(b.architecture.classification)} pill-mono`,
          text: `${b.repo.name}: ${b.architecture.substance_score}/100`,
        }),
      ]),
      el("h2", { class: "verdict-headline", text: syn.verdict_headline }),
      el("p", { class: "verdict-thesis" }, [stripSimpleMarkdownBold(syn.executive_verdict)]),
      el("div", { class: "compare-visual-bars" }, [makeCompareCard(a), makeCompareCard(b)]),
    ];

    const truncA = renderTruncationCallout(a.truncation_warnings, a.repo.full_name);
    const truncB = renderTruncationCallout(b.truncation_warnings, b.repo.full_name);
    if (truncA) bannerChildren.push(truncA);
    if (truncB) bannerChildren.push(truncB);

    root.appendChild(el("section", { class: "verdict-banner" }, bannerChildren));

    // Side-by-Side Verified Metrics Table with plain-English "Edge" pills
    const fmtCommits = (ev) => {
      const p = paceSummary(ev.velocity);
      return `${p.stat} · ${ev.velocity.commits_90d_truncated ? `${fmtInt(ev.velocity.commits_90d)}+` : fmtInt(ev.velocity.commits_90d)} recent`;
    };
    const fmtBf = (ev) => {
      const bf = ev.bus_factor;
      const lbl = BUS_FACTOR_LABELS[bf.bus_factor_risk] || bf.bus_factor_risk;
      return `${lbl} · ${bf.active_contributors_90d}${bf.active_contributors_is_lower_bound ? "+" : ""} devs (Top-1 ${fmtPct(bf.top_1_contributor_share, 0)})`;
    };
    const fmtHype = (ev) => {
      const h = ev.hype_substance;
      const lbl = HYPE_LABELS[h.hype_signal] || h.hype_signal;
      const sDev = h.stars_per_active_contributor
        ? `${h.stars_per_active_contributor_is_upper_bound ? "<= " : ""}${fmtInt(Math.round(h.stars_per_active_contributor))} stars/dev`
        : "dormant";
      return `${lbl} · ${sDev}`;
    };

    const edgePace =
      paceA > paceB * 1.3
        ? { text: `${a.repo.name} · ${paceB > 0 ? `${(paceA / paceB).toFixed(1)}x faster` : "Active"}`, cls: "pill-healthy" }
        : paceB > paceA * 1.3
          ? { text: `${b.repo.name} · ${paceA > 0 ? `${(paceB / paceA).toFixed(1)}x faster` : "Active"}`, cls: "pill-healthy" }
          : { text: "Even pace", cls: "pill-neutral" };

    const prA = a.velocity.pr_merge_rate;
    const prB = b.velocity.pr_merge_rate;
    const edgePr =
      typeof prA === "number" && typeof prB === "number" && Math.abs(prA - prB) >= 0.08
        ? {
            text: `${prA > prB ? a.repo.name : b.repo.name} · +${Math.round(Math.abs(prA - prB) * 100)}pp merged`,
            cls: "pill-healthy",
          }
        : { text: "Comparable", cls: "pill-neutral" };

    const issA = a.velocity.median_issue_close_hours;
    const issB = b.velocity.median_issue_close_hours;
    const edgeIss =
      typeof issA === "number" && typeof issB === "number" && Math.max(issA, issB) / Math.max(0.1, Math.min(issA, issB)) >= 1.5
        ? {
            text: `${issA < issB ? a.repo.name : b.repo.name} · faster triage`,
            cls: "pill-healthy",
          }
        : { text: "Comparable", cls: "pill-neutral" };

    const edgeTeam =
      a.bus_factor.active_contributors_90d > b.bus_factor.active_contributors_90d * 1.5
        ? { text: `${a.repo.name} · broader team`, cls: "pill-accent" }
        : b.bus_factor.active_contributors_90d > a.bus_factor.active_contributors_90d * 1.5
          ? { text: `${b.repo.name} · broader team`, cls: "pill-accent" }
          : { text: "Similar depth", cls: "pill-neutral" };

    const diffScore = a.architecture.substance_score - b.architecture.substance_score;
    const edgeArch =
      Math.abs(diffScore) >= 5
        ? {
            text: `${diffScore > 0 ? a.repo.name : b.repo.name} · +${Math.abs(diffScore)} pts`,
            cls: "pill-healthy",
          }
        : { text: "Parity", cls: "pill-neutral" };

    const compareRows = [
      ["Stars / Forks", `${fmtInt(a.repo.stars)} / ${fmtInt(a.repo.forks)}`, `${fmtInt(b.repo.stars)} / ${fmtInt(b.repo.forks)}`, { text: a.repo.stars >= b.repo.stars ? `${a.repo.name} more stars` : `${b.repo.name} more stars`, cls: "pill-neutral" }],
      ["Shipping Pace", fmtCommits(a), fmtCommits(b), edgePace],
      ["Release Cadence", `${a.velocity.releases_90d} in 90d (${a.velocity.latest_release_tag || "none"})`, `${b.velocity.releases_90d} in 90d (${b.velocity.latest_release_tag || "none"})`, { text: "Verified", cls: "pill-neutral" }],
      ["PR Review Velocity", `${fmtPct(a.velocity.pr_merge_rate, 0)} merged · ${fmtHours(a.velocity.median_pr_merge_hours)}`, `${fmtPct(b.velocity.pr_merge_rate, 0)} merged · ${fmtHours(b.velocity.median_pr_merge_hours)}`, edgePr],
      ["Issue Resolution", `${fmtPct(a.velocity.issue_close_rate, 0)} closed · ${fmtHours(a.velocity.median_issue_close_hours)}`, `${fmtPct(b.velocity.issue_close_rate, 0)} closed · ${fmtHours(b.velocity.median_issue_close_hours)}`, edgeIss],
      ["Team Depth", fmtBf(a), fmtBf(b), edgeTeam],
      ["External PRs", `${fmtPct(a.bus_factor.external_pr_ratio, 0)} (${fmtPct(a.bus_factor.external_pr_merged_ratio, 0)} merged)`, `${fmtPct(b.bus_factor.external_pr_ratio, 0)} (${fmtPct(b.bus_factor.external_pr_merged_ratio, 0)} merged)`, { text: "Community pull", cls: "pill-neutral" }],
      ["Hype vs. Substance", fmtHype(a), fmtHype(b), { text: "Signal check", cls: "pill-neutral" }],
      ["Tech Substance", `${a.architecture.substance_score}/100 · ${CLASS_LABELS[a.architecture.classification] || a.architecture.classification}`, `${b.architecture.substance_score}/100 · ${CLASS_LABELS[b.architecture.classification] || b.architecture.classification}`, edgeArch],
      ["License", a.repo.license_spdx || "Unspecified", b.repo.license_spdx || "Unspecified", { text: "Open-core check", cls: "pill-neutral" }],
    ];

    root.appendChild(
      el("section", { class: "editorial-card editorial-card-full" }, [
        el("div", { class: "card-header" }, [
          el("h3", { class: "card-title", text: "Verified Side-by-Side Comparison" }),
          el("span", { class: "card-kicker", text: "Stage 1 Deterministic" }),
        ]),
        el(
          "div",
          {
            class: "table-wrapper",
            tabindex: "0",
            role: "region",
            "aria-labelledby": "compare-table-caption",
          },
          [
            el("table", { class: "data-table compare-table" }, [
              el("caption", {
                id: "compare-table-caption",
                text: `Head-to-head GitHub telemetry: ${a.repo.full_name} vs. ${b.repo.full_name}`,
              }),
              el("thead", {}, [
                el("tr", {}, [
                  el("th", { scope: "col", text: "Dimension" }),
                  el("th", { scope: "col", text: a.repo.full_name }),
                  el("th", { scope: "col", text: b.repo.full_name }),
                  el("th", { scope: "col", text: "Edge" }),
                ]),
              ]),
              el(
                "tbody",
                {},
                compareRows.map(([dim, valA, valB, edge]) =>
                  el("tr", {}, [
                    el("th", { scope: "row", text: dim }),
                    el("td", { dataset: { label: a.repo.full_name }, text: valA }),
                    el("td", { dataset: { label: b.repo.full_name }, text: valB }),
                    el("td", { class: "edge-cell", dataset: { label: "Edge" } }, [
                      el("span", { class: `pill ${edge.cls}`, text: edge.text }),
                    ]),
                  ])
                )
              ),
            ]),
          ]
        ),
      ])
    );

    // Key Technical Differentials
    if (syn.key_differentials?.length) {
      root.appendChild(
        el("section", { class: "editorial-card editorial-card-full" }, [
          el("div", { class: "card-header" }, [
            el("h3", { class: "card-title", text: "Key Technical Differentials" }),
            el("span", { class: "card-kicker", text: "Architecture & Execution" }),
          ]),
          el(
            "ul",
            { class: "diff-list" },
            syn.key_differentials.map((d) => el("li", {}, [stripSimpleMarkdownBold(d)]))
          ),
        ])
      );
    }

    // Side-by-side Production Failure Modes
    const renderIssueCol = (bundle) =>
      el("section", { class: "editorial-card" }, [
        el("div", { class: "card-header" }, [
          el("h3", { class: "card-title", text: `${bundle.repo.full_name} — Open Failure Modes` }),
          el("span", { class: "card-kicker", text: "Verified Issues" }),
        ]),
        bundle.failure_modes?.length
          ? el(
              "ul",
              { class: "compare-issue-list" },
              bundle.failure_modes.slice(0, 4).map((iss) =>
                el("li", { class: "compare-issue-item" }, [
                  el("div", { class: "compare-issue-head" }, [
                    extLink(iss.html_url, `#${iss.number}`, "issue-link-pill"),
                    el("span", {
                      class: "compare-issue-stats",
                      text: `${iss.reactions_total} reactions · ${iss.comments} comments`,
                    }),
                  ]),
                  el("p", { class: "compare-issue-title", text: iss.title }),
                ])
              )
            )
          : el("p", { class: "verdict-thesis", text: "No open failure issues sampled." }),
      ]);

    root.appendChild(
      el("div", { class: "card-grid-2" }, [renderIssueCol(a), renderIssueCol(b)])
    );

    // Red Flags & 5 Comparative Founder Questions
    root.appendChild(
      el("div", { class: "card-grid-2" }, [
        renderChecklistCard(syn.red_flags_and_verification_gates),
        renderQuestionsCard(
          syn.comparative_founder_questions,
          "5 Comparative Technical Questions for Both Teams"
        ),
      ])
    );

    return root;
  }

  function renderPayload(payload) {
    state.currentPayload = payload;
    els.reportRoot.replaceChildren(
      payload.kind === "compare" ? renderCompareBrief(payload) : renderSingleBrief(payload)
    );
  }

  /* ---------------- Pre-loaded Examples & Live API Calls ---------------- */

  function renderExampleChips() {
    els.exampleChips.replaceChildren();
    if (!state.examples.length) {
      els.exampleChips.appendChild(
        el("span", { class: "chip-loading", text: "Enter any public GitHub repo above." })
      );
      return;
    }

    for (const item of state.examples) {
      const tone = item.tone || "neutral";
      const tagClass =
        tone === "red"
          ? "chip-tag chip-tag-red"
          : tone === "green"
            ? "chip-tag chip-tag-green"
            : "chip-tag";
      const btn = el(
        "button",
        {
          type: "button",
          class: `example-chip${state.activeExampleId === item.id ? " is-selected" : ""}`,
          dataset: { id: item.id },
        },
        [
          el("span", { class: `tone-dot tone-dot-${tone}`, "aria-hidden": "true" }),
          el("span", { text: item.label }),
          el("span", { class: tagClass, text: item.category }),
        ]
      );
      btn.addEventListener("click", () => selectExample(item, { switchMode: true }));
      els.exampleChips.appendChild(btn);
    }
  }

  function selectExample(item, { switchMode = false } = {}) {
    state.activeExampleId = item.id;
    state.isSampleView = true;
    clearErrors();
    if (switchMode) {
      setMode(item.kind === "compare" ? "compare" : "single");
    }
    // Keep the search/audit input clean with its placeholder so visitors never confuse
    // a pre-computed sample below with their own live query.
    renderExampleChips();
    renderPayload(item.payload);
    announce(`Loaded pre-computed brief for ${item.label}.`);
  }

  async function loadExamples() {
    try {
      const resp = await fetch("/api/examples");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      state.examples = Array.isArray(data.examples) ? data.examples : [];
      renderExampleChips();
      if (state.examples.length) {
        selectExample(state.examples[0], { switchMode: false });
      }
    } catch {
      els.exampleChips.replaceChildren(
        el("span", { class: "chip-loading", text: "Pre-computed samples unavailable — run a live audit above." })
      );
    }
  }

  function setLoading(isLoading, titleText = "", subtitleText = "") {
    els.loadingPanel.hidden = !isLoading;
    els.runSingleBtn.disabled = isLoading;
    els.runCompareBtn.disabled = isLoading;
    if (isLoading) {
      els.loadingTitle.textContent = titleText;
      els.loadingSubtitle.textContent = subtitleText;
    }
  }

  async function handleFormSubmit(event) {
    event.preventDefault();
    clearErrors();

    const geminiKey = els.geminiKeyInput.value.trim() || null;
    const maxPages = Number(els.maxPagesSelect.value) || 3;

    if (state.mode === "single") {
      const repoVal = els.repoInput.value.trim();
      if (!repoVal || !els.repoInput.validity.valid) {
        flagFieldError(els.repoInput, els.singleGroup, els.repoError);
        return;
      }

      state.activeExampleId = null;
      state.isSampleView = false;
      if (els.quickFillHint) els.quickFillHint.textContent = "";
      renderExampleChips();
      setLoading(
        true,
        `Auditing ${repoVal}…`,
        geminiKey
          ? "Stage 1: GitHub REST telemetry → Stage 2: Grounded Gemini synthesis (using your ephemeral key)."
          : "Stage 1: Fetching live commits, PRs, releases, manifests, and open bug issues from GitHub."
      );

      try {
        const resp = await fetch("/api/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            repo: repoVal,
            gemini_api_key: geminiKey,
            max_pages: maxPages,
          }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          throw new Error(data.detail || `Request failed with status ${resp.status}`);
        }
        renderPayload(data);
        announce(`Completed technical diligence brief for ${data.evidence.repo.full_name}.`);
      } catch (err) {
        els.statusBanner.textContent = `Audit failed: ${err.message}`;
        els.statusBanner.hidden = false;
      } finally {
        setLoading(false);
      }
      return;
    }

    // Compare mode
    const repoA = els.repoAInput.value.trim();
    const repoB = els.repoBInput.value.trim();
    if (!repoA || !els.repoAInput.validity.valid) {
      flagFieldError(els.repoAInput, els.compareGroup, els.compareError);
      return;
    }
    if (!repoB || !els.repoBInput.validity.valid) {
      flagFieldError(els.repoBInput, els.compareGroup, els.compareError);
      return;
    }

    state.activeExampleId = null;
    state.isSampleView = false;
    if (els.quickFillHint) els.quickFillHint.textContent = "";
    renderExampleChips();
    setLoading(
      true,
      `Comparing ${repoA} vs. ${repoB}…`,
      geminiKey
        ? "Collecting live GitHub telemetry for both repos, then running grounded Gemini synthesis."
        : "Collecting deterministic Stage 1 telemetry for both repositories via GitHub REST API."
    );

    try {
      const resp = await fetch("/api/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          repo_a: repoA,
          repo_b: repoB,
          gemini_api_key: geminiKey,
          max_pages: maxPages,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        throw new Error(data.detail || `Request failed with status ${resp.status}`);
      }
      renderPayload(data);
      announce(`Completed comparative brief for ${repoA} versus ${repoB}.`);
    } catch (err) {
      els.statusBanner.textContent = `Comparison failed: ${err.message}`;
      els.statusBanner.hidden = false;
    } finally {
      setLoading(false);
    }
  }

  /* ---------------- Wire Events & Boot ---------------- */

  for (const tab of els.tabs) {
    tab.addEventListener("click", () => setMode(tab.dataset.mode));
  }

  document.getElementById("brand-link")?.addEventListener("click", (e) => {
    e.preventDefault();
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  els.randomRedBtn?.addEventListener("click", () => quickFillRandom("red"));
  els.randomGreenBtn?.addEventListener("click", () => quickFillRandom("green"));

  els.form.addEventListener("submit", handleFormSubmit);
  document.addEventListener("blur", (e) => syncFieldAria(e.target), true);
  document.addEventListener("input", (e) => {
    if (e.target.hasAttribute?.("aria-invalid")) syncFieldAria(e.target);
  });

  loadExamples();
})();
