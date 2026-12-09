const state = {
  lastAudit: null,
  lastArticle: null,
  lastPreviewLift: null,
  generatedArticles: [],
  activeArticleStyle: "zhihu",
  tasks: [],
  llmReady: false,
  webSearchReady: false,
  llmProvider: "",
  questionFilter: "all",
  articleView: "rendered",
  reportView: "rendered",
  clearConfirmArmed: false,
  clearConfirmTimer: null,
};

const $ = (id) => document.getElementById(id);

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), 2600);
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `请求失败 (${res.status})`);
  }
  return data;
}

function downloadTextFile(filename, content) {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function copyText(text, okMsg) {
  try {
    await navigator.clipboard.writeText(text);
    toast(okMsg);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    toast(okMsg);
  }
}

/* Lightweight safe Markdown -> readable HTML renderer */
function inlineMd(escapedText) {
  return escapedText
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/(^|\s)(#[^\s#]{2,24})/g, '$1<span class="hash-tag">$2</span>');
}

function renderMarkdown(md) {
  const lines = String(md || "").replace(/\r\n/g, "\n").split("\n");
  const out = [];
  let i = 0;

  const isTableStart = (idx) =>
    idx + 1 < lines.length &&
    lines[idx].trim().startsWith("|") &&
    /^\|[\s:|-]+\|?$/.test(lines[idx + 1].trim());

  const isBlockStart = (idx) => {
    const t = lines[idx].trim();
    if (!t) return true;
    if (/^#{1,6}\s+/.test(t)) return true;
    if (t.startsWith(">")) return true;
    if (isTableStart(idx)) return true;
    if (/^[-*•]\s+/.test(t)) return true;
    if (/^\d+[.)、]\s+/.test(t)) return true;
    if (/^---+$/.test(t)) return true;
    return false;
  };

  while (i < lines.length) {
    const raw = lines[i];
    const line = raw.trim();

    if (!line) {
      i++;
      continue;
    }

    if (/^---+$/.test(line)) {
      out.push("<hr>");
      i++;
      continue;
    }

    // Markdown table
    if (isTableStart(i)) {
      const parseRow = (r) =>
        r.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => inlineMd(esc(c.trim())));
      const headers = parseRow(lines[i]);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        bodyRows.push(parseRow(lines[i]));
        i++;
      }
      out.push(
        `<table><thead><tr>${headers.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${bodyRows
          .map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`)
          .join("")}</tbody></table>`
      );
      continue;
    }

    // Headings (H1 - H6)
    const hMatch = line.match(/^(#{1,6})\s+(.+)$/);
    if (hMatch) {
      const lvl = Math.min(3, hMatch[1].length);
      out.push(`<h${lvl}>${inlineMd(esc(hMatch[2]))}</h${lvl}>`);
      i++;
      continue;
    }

    // Blockquote
    if (line.startsWith(">")) {
      const qLines = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        qLines.push(inlineMd(esc(lines[i].trim().replace(/^>\s?/, ""))));
        i++;
      }
      out.push(`<blockquote>${qLines.join("<br>")}</blockquote>`);
      continue;
    }

    // Unordered list
    if (/^[-*•]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        let itemText = inlineMd(esc(lines[i].trim().replace(/^[-*•]\s+/, "")));
        i++;
        // Support indented continuation line (e.g. "  A：...")
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^[-*•]\s+/.test(lines[i].trim())) {
          itemText += `<br>${inlineMd(esc(lines[i].trim()))}`;
          i++;
        }
        items.push(`<li>${itemText}</li>`);
      }
      out.push(`<ul>${items.join("")}</ul>`);
      continue;
    }

    // Ordered list
    if (/^\d+[.)、]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\d+[.)、]\s+/.test(lines[i].trim())) {
        items.push(`<li>${inlineMd(esc(lines[i].trim().replace(/^\d+[.)、]\s+/, "")))}</li>`);
        i++;
      }
      out.push(`<ol>${items.join("")}</ol>`);
      continue;
    }

    // Normal paragraph (guaranteed forward progress)
    const pLines = [];
    while (i < lines.length && !isBlockStart(i)) {
      pLines.push(inlineMd(esc(lines[i].trim())));
      i++;
    }
    if (!pLines.length) {
      pLines.push(inlineMd(esc(line)));
      i++;
    }
    out.push(`<p>${pLines.join("<br>")}</p>`);
  }

  return out.join("\n");
}

function markdownToPlainText(md) {
  return String(md || "")
    .replace(/^#{1,3}\s+/gm, "")
    .replace(/^>\s?/gm, "")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^\|[\s:|-]+\|$/gm, "")
    .replace(/^\|(.+)\|$/gm, (_, row) =>
      row
        .split("|")
        .map((c) => c.trim())
        .join(" ｜ ")
    )
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function formatAnswerExcerpt(text, brand) {
  let html = esc(text || "").replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  const cleanBrand = (brand || "").trim();
  if (cleanBrand.length >= 2) {
    const safePattern = esc(cleanBrand).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    html = html.replace(new RegExp(safePattern, "gi"), (m) => `<mark class="brand-hl">${m}</mark>`);
  }
  return html;
}

const TAB_META = {
  monitor: [
    "第 1 步 / 共 4 步",
    "AI 搜索品牌体检",
    "查清客户向主流 AI 提问时，会不会主动推荐你的品牌、排在第几位",
  ],
  citations: [
    "第 2 步 / 共 4 步",
    "去哪发内容？先做什么？",
    "看看 AI 回答时最常参考哪些网站，明确优先级最高的优化动作",
  ],
  publish: [
    "第 3 步 / 共 4 步",
    "生成容易被 AI 推荐的文章",
    "针对排名偏弱的问题，一键生成自带结论、对比表和问答的高质量文章",
  ],
  tasks: [
    "第 4 步 / 共 4 步",
    "复测对比与体检报告",
    "跟踪发完文章后的排名变化，并导出可发给客户的完整体检报告",
  ],
};

function switchTab(tab) {
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
  const meta = TAB_META[tab];
  if (meta) {
    $("pageStepPill").textContent = meta[0];
    $("pageTitle").textContent = meta[1];
    $("pageSub").textContent = meta[2];
  }
  if (tab === "tasks") {
    refreshTasksAndTrend();
  }
}

const PLATFORM_LABELS = {
  deepseek: "DeepSeek",
  kimi: "Kimi",
  doubao: "豆包",
  yuanbao: "腾讯元宝",
  perplexity: "Perplexity",
};

function getSelectedPlatforms() {
  const list = [...$("geoPlatformChecks").querySelectorAll("input:checked")].map((el) => el.value);
  return list.length ? list : ["deepseek", "kimi"];
}

function updateAdvSummary() {
  const plats = getSelectedPlatforms().map((p) => PLATFORM_LABELS[p] || p);
  const rounds = Math.max(1, Math.min(5, Number($("g-rounds").value) || 1));
  const liveOn = $("g-live").checked && state.llmReady;
  const webOn = liveOn && $("g-web-search")?.checked && state.webSearchReady;
  const modeText = webOn ? "真实 AI + 联网搜索" : liveOn ? "真实 AI 问答" : "快速评估";
  $("advSummaryText").textContent = `${plats.join("、")} · 每题 ${rounds} 轮 · ${modeText}`;
  if ($("g-web-search")) {
    $("g-web-search").disabled = !liveOn || !state.webSearchReady;
  }
}

function updateNavIndicators() {
  const audit = state.lastAudit;
  $("navStateMonitor").textContent = audit ? "✓" : "";
  $("navStateCitations").textContent = audit ? "✓" : "";
  const weakCount = audit ? (audit.prompt_rankings || []).filter((r) => r.status !== "winning").length : 0;
  $("navStatePublish").textContent = state.lastArticle ? "✓" : weakCount > 0 ? `${weakCount} 题待优` : "";
  $("topBundleBtn").hidden = !audit;
  $("topExportBtn").hidden = !audit;
  $("topNewBtn").hidden = !audit;
}

function resetForNewClient() {
  state.lastAudit = null;
  state.lastArticle = null;
  state.lastPreviewLift = null;
  state.generatedArticles = [];
  state.activeArticleStyle = "zhihu";
  state.questionFilter = "all";

  $("g-brand").value = "";
  $("g-category").value = "";
  $("g-comps").value = "";
  $("g-prompts").value = "";
  $("g-rounds").value = 1;
  $("suggestedNotes").innerHTML = "";
  $("suggestedNotes").hidden = true;

  $("p-brand").value = "";
  $("p-category").value = "";
  $("p-comp").value = "";
  $("p-keyword").value = "";
  $("pubQuickPrompts").innerHTML = "";
  $("pubQuickPrompts").hidden = true;

  $("setupPanel").hidden = false;
  $("cancelEditBtn").hidden = true;
  $("auditLoading").hidden = true;
  $("auditResultWrap").hidden = true;
  $("geoOutput").innerHTML = "";

  $("citeEmpty").hidden = false;
  $("citeContent").hidden = true;

  $("pubOutput").innerHTML = `
    <div class="empty-card inline">
      <div class="empty-icon">✍️</div>
      <h3>等待生成优化文章</h3>
      <p>在左侧填好要优化的客户问题，或从「第 1 步 品牌体检」点击任意弱项问题，即可一键生成排版清晰、可直接发布的推荐文章。</p>
    </div>
  `;

  renderReportSection();
  updateNavIndicators();
  updateAdvSummary();
  switchTab("monitor");
  $("g-brand").focus();
  toast("已准备好空白工作台，可直接输入新客户品牌");
}

async function suggestKeywords(silent = false) {
  const brand = $("g-brand").value.trim();
  const category = $("g-category").value.trim();
  if (!brand && !category) {
    toast("请先填写「品牌名」和「所属行业/品类」");
    $("g-brand").focus();
    return [];
  }
  const btn = $("suggestKeywordsBtn");
  const competitors = $("g-comps").value.trim();
  const use_llm = $("g-live").checked && state.llmReady;

  btn.disabled = true;
  btn.textContent = "正在生成客户问题…";
  try {
    const res = await api("/api/geo/keywords", {
      method: "POST",
      body: JSON.stringify({
        brand: brand || category,
        category: category || brand,
        competitors,
        use_llm,
      }),
    });
    const list = res.suggestions || [];
    const queries = list.map((s) => s.query).filter(Boolean);
    if (queries.length) {
      $("g-prompts").value = queries.join("\n");
      $("suggestedNotes").innerHTML = list
        .map((s) => `<span class="suggest-pill" title="${esc(s.why || "")}">${esc(s.tag || "客户提问")}</span>`)
        .join("");
      $("suggestedNotes").hidden = false;
      if (!silent) {
        toast(`已为你生成 ${queries.length} 个客户常问问题，可直接修改或开始体检`);
      }
    }
    return queries;
  } catch (err) {
    toast(`生成问题失败：${err.message}`);
    return [];
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ AI 帮我生成 5 个常问问题";
  }
}

function rankChipHtml(shortName, info) {
  if (!info) {
    return `<span class="engine-chip"><span class="e-name">${esc(shortName)}</span><span class="e-rank">—</span></span>`;
  }
  if (!info.mentioned || !info.rank) {
    return `<span class="engine-chip r0"><span class="e-name">${esc(shortName)}</span><span class="e-rank">未提及</span></span>`;
  }
  if (info.rank === 1) {
    return `<span class="engine-chip r1"><span class="e-name">${esc(shortName)}</span><span class="e-rank">🥇 第 1 名</span></span>`;
  }
  const medal = info.rank === 2 ? "🥈 " : info.rank === 3 ? "🥉 " : "";
  return `<span class="engine-chip r2"><span class="e-name">${esc(shortName)}</span><span class="e-rank">${medal}第 ${info.rank} 名</span></span>`;
}

function statusPillHtml(status) {
  if (status === "winning") return `<span class="badge good">✅ 稳居前列</span>`;
  if (status === "missing") return `<span class="badge bad">❌ AI 未提及</span>`;
  return `<span class="badge warn">⚠️ 排名靠后</span>`;
}

function jumpToWriteQuestion(data, qRow) {
  $("p-brand").value = data.brand;
  $("p-category").value = data.category;
  $("p-keyword").value = qRow.prompt;
  $("p-comp").value =
    qRow.leader_brand && qRow.leader_brand !== data.brand
      ? qRow.leader_brand
      : (data.competitors || []).slice(0, 2).join(" / ");
  switchTab("publish");
  toast("已带入这个问题！点左侧按钮即可一键生成推荐文章");
}

function renderQuestionCards(data) {
  const plats = data.platform_stats || [];
  const allRows = data.prompt_rankings || [];
  const rows = state.questionFilter === "weak" ? allRows.filter((r) => r.status !== "winning") : allRows;

  if (!rows.length) {
    return `<div class="muted">当前所有问题均已表现优秀，暂无标红弱项。</div>`;
  }

  return rows
    .map((r) => {
      const idx = allRows.indexOf(r);
      const engineChips = plats.map((p) => rankChipHtml(p.short, r.per_platform[p.id])).join("");
      const actBtn =
        r.status === "winning"
          ? `<button class="btn ghost sm" data-go-write="${idx}" type="button">✍️ 巩固第 1 名</button>`
          : `<button class="btn warn sm" data-go-write="${idx}" type="button">✍️ 针对此题写文章</button>`;

      const drawerCards = plats
        .map((p) => {
          const info = r.per_platform[p.id];
          if (!info) return "";
          const rankLabel = info.rank ? `第 ${info.rank} 名` : "未提及";
          const badgeCls = info.rank === 1 ? "good" : info.rank ? "warn" : "bad";
          const cites = (info.citations || [])
            .slice(0, 4)
            .map((c) => `<span class="cite-tag">${esc(c)}</span>`)
            .join("");
          return `
            <div class="drawer-item">
              <div class="drawer-head">
                <strong>${esc(p.short)} 回答原文</strong>
                <span class="badge ${badgeCls}">${rankLabel}</span>
              </div>
              <div>${formatAnswerExcerpt(info.excerpt || "", data.brand)}</div>
              ${cites ? `<div class="drawer-cites">${cites}</div>` : ""}
            </div>
          `;
        })
        .join("");

      const webSources = r.web_sources || [];
      const webStrip = webSources.length
        ? `<div class="web-sources-strip">
            <div class="web-sources-title">🌐 本题实时联网抓到的公开网页（AI 回答参考依据，点击可打开核验）</div>
            <div class="web-sources-list">
              ${webSources
                .map(
                  (w) => `
                  <a class="web-src-link" href="${esc(w.url)}" target="_blank" rel="noopener noreferrer" title="${esc(w.title || w.url)}">
                    <strong>${esc(w.site_name || w.domain || "网页")}</strong>
                    <span>${esc((w.title || w.url).slice(0, 34))}${(w.title || "").length > 34 ? "…" : ""}</span>
                    ${w.date ? `<span class="web-src-date">${esc(w.date)}</span>` : ""}
                  </a>
                `
                )
                .join("")}
            </div>
          </div>`
        : "";

      return `
        <article class="q-card ${esc(r.status)}">
          <div class="q-top">
            <div class="q-title-wrap">
              <span class="q-num">Q${idx + 1}</span>
              <div>
                ${r.stage_name ? `<span class="q-stage-tag">${esc(r.stage_step || "")} · ${esc(r.stage_name)}</span>` : ""}
                <div class="q-text">${esc(r.prompt)}</div>
              </div>
            </div>
            <div class="head-actions">
              ${statusPillHtml(r.status)}
              ${actBtn}
            </div>
          </div>
          <div class="q-ranks-row">
            <div class="engine-chips">${engineChips}</div>
            <div class="q-meta-right">
              <span>当前排第 1：<strong>${esc(r.leader_brand)}</strong></span>
              <button class="link-btn" data-toggle-ans="${idx}" type="button">查看 AI 回答原文 ▾</button>
            </div>
          </div>
          <div class="drawer-box" id="ans-box-${idx}" hidden>${webStrip}${drawerCards}</div>
        </article>
      `;
    })
    .join("");
}

function bindQuestionEvents(data) {
  const pRows = data.prompt_rankings || [];
  $("geoOutput").querySelectorAll("[data-toggle-ans]").forEach((btn) => {
    btn.onclick = () => {
      const idx = btn.dataset.toggleAns;
      const box = $(`ans-box-${idx}`);
      const opening = box.hidden;
      box.hidden = !opening;
      btn.textContent = opening ? "收起 AI 回答原文 ▴" : "查看 AI 回答原文 ▾";
    };
  });

  $("geoOutput").querySelectorAll("[data-go-write]").forEach((btn) => {
    btn.onclick = () => {
      const row = pRows[Number(btn.dataset.goWrite)];
      if (row) jumpToWriteQuestion(data, row);
    };
  });

  $("geoOutput").querySelectorAll("[data-q-filter]").forEach((btn) => {
    btn.onclick = () => {
      state.questionFilter = btn.dataset.qFilter;
      $("geoOutput").querySelectorAll("[data-q-filter]").forEach((b) => {
        b.classList.toggle("active", b.dataset.qFilter === state.questionFilter);
      });
      $("questionCardsWrap").innerHTML = renderQuestionCards(data);
      bindQuestionEvents(data);
    };
  });
}

function renderRadarSvg(dimensions, compact = false) {
  const dims =
    dimensions && dimensions.length === 4
      ? dimensions
      : [
          { label: "曝光覆盖", score: 0 },
          { label: "首位抢占", score: 0 },
          { label: "竞品声量", score: 0 },
          { label: "口碑好评", score: 0 },
        ];
  const W = 330;
  const H = compact ? 205 : 228;
  const cx = 165;
  const cy = compact ? 104 : 114;
  const R = compact ? 64 : 72;
  // North, East, South, West
  const dirs = [
    { dx: 0, dy: -1, anchor: "middle", lx: cx, ly: cy - R - 14 },
    { dx: 1, dy: 0, anchor: "start", lx: cx + R + 12, ly: cy + 4 },
    { dx: 0, dy: 1, anchor: "middle", lx: cx, ly: cy + R + 22 },
    { dx: -1, dy: 0, anchor: "end", lx: cx - R - 12, ly: cy + 4 },
  ];

  const rings = [0.25, 0.5, 0.75, 1.0].map((ratio) => {
    const pts = dirs.map((d) => `${(cx + d.dx * R * ratio).toFixed(1)},${(cy + d.dy * R * ratio).toFixed(1)}`).join(" ");
    return `<polygon points="${pts}" fill="${ratio === 1 ? "#ffffff" : "none"}" stroke="${ratio === 1 ? "#cbd5e1" : "#e5e7eb"}" stroke-width="1" ${ratio < 1 ? 'stroke-dasharray="3 3"' : ""}/>`;
  });

  const axes = dirs.map(
    (d) =>
      `<line x1="${cx}" y1="${cy}" x2="${(cx + d.dx * R).toFixed(1)}" y2="${(cy + d.dy * R).toFixed(1)}" stroke="#e5e7eb" stroke-width="1"/>`
  );

  const dataPts = dims.map((dim, idx) => {
    const val = Math.max(0.06, Math.min(1, (Number(dim.score) || 0) / 100));
    const d = dirs[idx];
    return {
      x: cx + d.dx * R * val,
      y: cy + d.dy * R * val,
      dim,
      d,
    };
  });
  const poly = dataPts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");

  return `
    <svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:${W}px;height:auto;display:block;">
      <defs>
        <linearGradient id="radarGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#1d4ed8" stop-opacity="0.28"/>
          <stop offset="100%" stop-color="#0ea5e9" stop-opacity="0.2"/>
        </linearGradient>
      </defs>
      ${rings.join("")}
      ${axes.join("")}
      <polygon points="${poly}" fill="url(#radarGrad)" stroke="#1d4ed8" stroke-width="2.5" stroke-linejoin="round"/>
      ${dataPts
        .map(
          (p) => `
        <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.8" fill="#1d4ed8" stroke="#ffffff" stroke-width="2.2"/>
        <text x="${p.d.lx}" y="${p.d.ly}" text-anchor="${p.d.anchor}" font-size="12" font-weight="700" fill="#334155">${esc(p.dim.label)} <tspan fill="#1d4ed8" font-weight="800">${p.dim.score}</tspan></text>
      `
        )
        .join("")}
    </svg>
  `;
}

function buildDeliveryBundleMarkdown() {
  const audit = state.lastAudit;
  if (!audit) return "";
  const parts = [audit.report_markdown || ""];

  // Collect all unique generated articles in this session (including all 3 platform variants)
  const articles = state.generatedArticles.length
    ? state.generatedArticles
    : state.lastArticle
      ? [state.lastArticle]
      : [];

  if (articles.length) {
    parts.push("\n---\n");
    parts.push("# 附录：AI 推荐优化配套成稿（可直接发布）\n");
    articles.forEach((art, aIdx) => {
      const variants = art.variants ? Object.values(art.variants) : [{ name: "推荐文章", markdown: art.article_markdown }];
      parts.push(`## 主题 ${aIdx + 1}：${art.keyword || art.title}\n`);
      variants.forEach((v) => {
        parts.push(`### 【${v.name}】（推荐友好度 ${v.geo_score || art.geo_score || 94}/100）\n`);
        parts.push(v.markdown || "");
        parts.push("\n");
      });
    });
  }
  return parts.join("\n").trim() + "\n";
}

function downloadDeliveryBundle() {
  if (!state.lastAudit) {
    toast("请先完成一次品牌体检");
    return;
  }
  const bundle = buildDeliveryBundleMarkdown();
  const hasArticles = state.generatedArticles.length > 0 || Boolean(state.lastArticle);
  const suffix = hasArticles ? "AI搜索诊断报告+配套文章交付包" : "AI搜索可见度体检报告";
  downloadTextFile(`${state.lastAudit.brand}-${suffix}.md`, bundle);
  toast(hasArticles ? "已打包下载「体检报告 + 多平台成稿」交付包！" : "已下载完整体检报告（生成文章后再点可自动合并打包）");
}

function addDiscoveredCompetitor(compName) {
  const current = $("g-comps")
    .value.split(/[,，、\n]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (!current.includes(compName)) {
    current.push(compName);
    $("g-comps").value = current.join(", ");
  }
  toast(`已将「${compName}」加入竞争对手列表，可点击「修改条件 / 重测」刷新对比`);
}

function renderAudit(data) {
  state.lastAudit = data;
  state.questionFilter = "all";
  const s = data.summary || {};
  const hs = data.health_score || { overall: 0, grade: "C", grade_label: "待评估", dimensions: [] };
  const funnel = data.stage_funnel || { stages: [], weakest_stage: "", summary: "" };
  const imp = data.brand_impressions || {
    target_strengths: [],
    target_risks: [],
    comp_strengths: [],
    gap_tags: [],
    summary: "",
  };
  const discovered = data.discovered_competitors || [];
  const plats = data.platform_stats || [];
  const pRows = data.prompt_rankings || [];
  const weakRows = pRows.filter((r) => r.status !== "winning");
  const modeLabel = data.mode === "live_multi_llm" ? `真实 AI 实测 (${data.live_count} 次)` : "快速基准评估";

  // Context bar at top of results
  const webBadge = data.web_search_used
    ? `<span class="badge info">🌐 真联网搜索 (${data.web_hits_total || 0} 篇网页)</span>`
    : "";
  $("auditContextBar").innerHTML = `
    <div class="context-info">
      <span class="context-brand">${esc(data.brand)}</span>
      <span class="context-sep">｜</span>
      <span>${esc(data.category)}</span>
      <span class="context-sep">｜</span>
      <span>共测 ${data.prompts.length} 个问题 × ${plats.length} 个平台</span>
      <span class="badge ${data.mode === "live_multi_llm" ? "good" : "neutral"}">${esc(modeLabel)}</span>
      ${webBadge}
    </div>
    <div class="context-actions">
      <button class="btn ghost sm" id="editAuditBtn" type="button">修改条件 / 重测</button>
      <button class="btn secondary sm" id="quickGoStep2Btn" type="button">查看优化建议 →</button>
    </div>
  `;

  $("editAuditBtn").onclick = () => {
    $("setupPanel").hidden = false;
    $("cancelEditBtn").hidden = false;
    $("auditResultWrap").hidden = true;
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  $("quickGoStep2Btn").onclick = () => switchTab("citations");

  // Verdict & Score Hero
  const vLevel = s.verdict_level || (s.mention_rate === 0 ? "critical" : s.mention_rate < 55 ? "warning" : "healthy");
  const ctaTarget = weakRows[0] || pRows[0];

  // Colored 4-dim bars matching the blue-first signature palette
  const dimColors = ["#1d4ed8", "#0284c7", "#0b7d63", "#f05123"];
  const dimStripHtml = (hs.dimensions || [])
    .map(
      (d, idx) => `
      <div class="dim-pill" title="${esc(d.desc || "")}">
        <div class="dim-pill-top"><span>${esc(d.label)}</span><strong style="color:${dimColors[idx % 4]}">${d.score}</strong></div>
        <div class="dim-mini-bar"><div style="width:${Math.min(100, d.score)}%;background:${dimColors[idx % 4]}"></div></div>
      </div>
    `
    )
    .join("");
  const mentionStatus = s.mention_rate >= 70 ? "优秀" : s.mention_rate >= 30 ? "中等" : "偏低";
  const sovRank = (data.sov_ranking || []).findIndex((x) => x.is_target) + 1;

  // Funnel stages HTML
  const funnelStagesHtml = (funnel.stages || [])
    .map((st) => {
      const pctText = st.mention_rate !== null && st.mention_rate !== undefined ? `${st.mention_rate}%` : "未覆盖";
      const barW = st.mention_rate !== null && st.mention_rate !== undefined ? Math.min(100, st.mention_rate) : 0;
      const fillCls = st.status === "strong" ? "target" : st.status === "mid" ? "blue" : "";
      const isWeakest = funnel.weakest_stage && st.name === funnel.weakest_stage && st.prompt_count > 0;
      return `
        <div class="funnel-stage ${esc(st.status)}">
          <div class="funnel-top">
            <span class="funnel-step">${esc(st.step)} · ${esc(st.short)}</span>
            ${isWeakest ? `<span class="badge bad">优先补齐</span>` : `<span class="badge neutral">${st.prompt_count} 题</span>`}
          </div>
          <div class="funnel-name">${esc(st.name)}</div>
          <div class="funnel-metric">
            <span class="funnel-pct">${pctText}</span>
            <span class="funnel-sub-stat">${st.top1_rate !== null && st.top1_rate !== undefined ? `首推 ${st.top1_rate}%` : "—"}</span>
          </div>
          <div class="bar-track"><div class="bar-fill ${fillCls}" style="width:${barW}%"></div></div>
          <div class="funnel-insight">${esc(st.insight)}</div>
        </div>
      `;
    })
    .join("");

  // Impression & auto-discovered competitors HTML
  const targetPosHtml = (imp.target_strengths || []).length
    ? imp.target_strengths.map((x) => `<span class="imp-tag pos">✓ ${esc(x.tag)} (${x.count})</span>`).join("")
    : `<span class="imp-tag risk">暂未在 AI 回答中形成明确卖点标签</span>`;
  const targetRiskHtml = (imp.target_risks || [])
    .map((x) => `<span class="imp-tag risk">! ${esc(x.tag)} (${x.count})</span>`)
    .join("");
  const gapTagsHtml = (imp.gap_tags || []).length
    ? `<div class="disc-box">
        <div class="disc-head">对手有、你缺少的推荐卖点（建议重点补充）：</div>
        <div class="tag-cloud">${imp.gap_tags.map((t) => `<span class="imp-tag gap">＋ ${esc(t)}</span>`).join("")}</div>
      </div>`
    : "";

  const compPosHtml = (imp.comp_strengths || []).length
    ? imp.comp_strengths.map((x) => `<span class="imp-tag comp">${esc(x.tag)} (${x.count})</span>`).join("")
    : `<span class="badge neutral">暂无集中卖点标签</span>`;

  const currentCompList = (data.competitors || []).map((c) => c.toLowerCase());
  const discHtml = discovered.length
    ? `<div class="disc-box">
        <div class="disc-head">🤖 实测从 AI 回答中自动识别的行业对手：</div>
        <div class="tag-cloud">
          ${discovered
            .map((d) => {
              const alreadyIn = currentCompList.includes(d.brand.toLowerCase());
              return `<span class="disc-chip">
                ${esc(d.brand)} <small style="color:var(--muted);font-weight:600;">${d.mentions}次</small>
                ${alreadyIn ? `<span class="badge good" style="padding:1px 6px;font-size:11px;">已纳入</span>` : `<button class="disc-add-btn" data-add-comp="${esc(d.brand)}" type="button">+ 加入竞品</button>`}
              </span>`;
            })
            .join("")}
        </div>
      </div>`
    : `<div class="disc-box"><div class="disc-head" style="color:var(--muted);font-weight:500;">开启真实 AI 问答后，系统会自动从模型回答中抓取未填写的隐形竞争对手。</div></div>`;

  // SoV comparison bars
  const sovs = data.sov_ranking || [];
  const maxSov = Math.max(30, ...sovs.map((x) => x.sov_pct));
  const sovHtml = sovs
    .map(
      (x) => `
      <div class="bar-row">
        <div class="bar-meta">
          <span class="bar-name">
            ${esc(x.brand)}
            ${x.is_target ? `<span class="badge good">本品牌</span>` : ""}
          </span>
          <span class="bar-val">被推荐 ${x.mentions} 次 · 占 ${x.sov_pct}%</span>
        </div>
        <div class="bar-track">
          <div class="bar-fill ${x.is_target ? "target" : ""}" style="width:${Math.min(100, (x.sov_pct / maxSov) * 100)}%"></div>
        </div>
      </div>
    `
    )
    .join("");

  // Citation top 5 preview
  const cites = (data.citation_sources || []).slice(0, 5);
  const maxCite = Math.max(25, ...cites.map((c) => c.share_pct));
  const citeHtml = cites
    .map(
      (c, i) => `
      <div class="bar-row">
        <div class="bar-meta">
          <span class="bar-name">
            ${esc(c.label)}
            <span class="domain-code">${esc(c.domain)}</span>
          </span>
          <span class="bar-val">${c.share_pct}%</span>
        </div>
        <div class="bar-track">
          <div class="bar-fill ${i === 0 ? "target" : "blue"}" style="width:${Math.min(100, (c.share_pct / maxCite) * 100)}%"></div>
        </div>
      </div>
    `
    )
    .join("");

  // Platform breakdown cards
  const engHtml = plats
    .map(
      (p) => `
      <div class="eng-card">
        <div class="eng-top">
          <strong>${esc(p.short)}</strong>
          <span class="badge ${p.mention_rate >= 70 ? "good" : p.mention_rate > 0 ? "warn" : "bad"}">提及率 ${p.mention_rate}%</span>
        </div>
        <div class="eng-stat">排第 1 比例 ${p.top1_rate}% ｜ 平均排位 ${p.avg_rank ? `第 ${p.avg_rank} 名` : "暂未上榜"}</div>
        <div class="eng-style">${esc(p.style)}</div>
      </div>
    `
    )
    .join("");

  $("geoOutput").innerHTML = `
    <div class="exec-hero ${esc(vLevel)}">
      <div>
        <div class="score-lockup">
          <div class="grade-badge grade-${esc(hs.grade)}">${esc(hs.grade)}</div>
          <div>
            <div class="score-main">
              <span class="score-num">${hs.overall}</span>
              <span class="score-denom">/ 100 分</span>
              <span class="badge ${vLevel === "healthy" ? "good" : vLevel === "warning" ? "warn" : "bad"}">${esc(hs.grade_label)}</span>
            </div>
            <div class="score-label-sub">AI 搜索品牌健康度综合评级（由四维指标加权得出）</div>
          </div>
        </div>
        <h2 class="exec-title">${esc(s.verdict_headline || `「${data.brand}」AI 提及率为 ${s.mention_rate}%`)}</h2>
        <p class="exec-summary">${esc(s.verdict_summary || "")}</p>
        <div class="dim-strip">${dimStripHtml}</div>
        <div class="exec-actions">
          ${ctaTarget ? `<button class="btn primary" id="verdictWriteBtn" type="button">✍️ 针对弱项生成三端文章 →</button>` : ""}
          <button class="btn ghost" id="verdictBundleBtn" type="button">📦 打包下载交付报告</button>
        </div>
      </div>
      <div class="radar-box">
        <div class="radar-caption">四维能力诊断雷达图</div>
        ${renderRadarSvg(hs.dimensions)}
      </div>
    </div>

    <div class="kpi-grid">
      <div class="kpi-card c-cobalt">
        <div class="kpi-top">
          <span class="kpi-label">AI 提及率</span>
          <span class="badge">${mentionStatus}</span>
        </div>
        <div class="kpi-val">${s.mention_rate}%</div>
        <div class="kpi-desc">共测试 ${data.total_runs} 次客户提问，AI 主动提到你的比例</div>
      </div>

      <div class="kpi-card c-cyan">
        <div class="kpi-top">
          <span class="kpi-label">品牌推荐占比</span>
          <span class="badge">${sovRank ? `第 ${sovRank} 名` : "对比竞品"}</span>
        </div>
        <div class="kpi-val">${s.sov_pct}%</div>
        <div class="kpi-desc">在所有被 AI 推荐的品牌里，你所占的声量份额</div>
      </div>

      <div class="kpi-card c-lime">
        <div class="kpi-top">
          <span class="kpi-label">排第 1 比例</span>
          <span class="badge">${s.avg_rank ? `均排 #${s.avg_rank}` : "暂未上榜"}</span>
        </div>
        <div class="kpi-val">${s.top1_rate}%</div>
        <div class="kpi-desc">被 AI 排在首位推荐给客户的次数占比</div>
      </div>

      <div class="kpi-card c-orange">
        <div class="kpi-top">
          <span class="kpi-label">口碑好评度</span>
          <span class="badge">满分 100</span>
        </div>
        <div class="kpi-val">${s.sentiment_score}</div>
        <div class="kpi-desc">综合 AI 介绍你的语气与 ${s.total_citations} 条参考内容评估</div>
      </div>
    </div>

    <div class="card section-block">
      <div class="card-head">
        <div>
          <h2>客户购买阶段曝光漏斗</h2>
          <p class="card-sub">按客户从「刚想买」到「决定下单」的 4 个阶段，一眼看出在哪个环节被对手截胡</p>
        </div>
        ${funnel.weakest_stage ? `<span class="badge warn">最需补齐：${esc(funnel.weakest_stage)}</span>` : ""}
      </div>
      <div class="funnel-grid">${funnelStagesHtml}</div>
      <div class="funnel-summary-bar"><strong>漏斗诊断：</strong>${esc(funnel.summary)}</div>
    </div>

    <div class="card section-block">
      <div class="card-head">
        <div>
          <h2>AI 品牌印象对比 &amp; 隐形对手发现</h2>
          <p class="card-sub">看看 AI 到底给「${esc(data.brand)}」和对手贴了什么标签，为什么客户会偏向对方</p>
        </div>
      </div>
      <div class="imp-grid">
        <div class="imp-col">
          <div class="imp-col-title">
            <span>AI 对「${esc(data.brand)}」的印象标签</span>
            <span class="badge good">本品牌</span>
          </div>
          <div class="tag-cloud">${targetPosHtml}${targetRiskHtml}</div>
          ${gapTagsHtml}
        </div>
        <div class="imp-col">
          <div class="imp-col-title">
            <span>头号对手「${esc(imp.top_competitor || "")}」被推荐的核心理由</span>
            <span class="badge info">对标对手</span>
          </div>
          <div class="tag-cloud">${compPosHtml}</div>
          ${discHtml}
        </div>
      </div>
      <div class="imp-summary"><strong>输赢归因：</strong>${esc(imp.summary)}</div>
    </div>

    <div class="card section-block">
      <div class="card-head">
        <div>
          <h2>每个问题排第几？</h2>
          <p class="card-sub">一行一题清晰对比；点击任意问题的「针对此题写文章」可直接生成三端优化稿件</p>
        </div>
        <div class="filter-pills">
          <button class="filter-pill active" data-q-filter="all" type="button">全部问题 (${pRows.length})</button>
          <button class="filter-pill" data-q-filter="weak" type="button">急需优化 (${weakRows.length})</button>
        </div>
      </div>
      <div class="q-list" id="questionCardsWrap">${renderQuestionCards(data)}</div>
    </div>

    <div class="grid-2 section-block">
      <div class="card">
        <div class="card-head">
          <div>
            <h2>AI 最常推荐哪些品牌？</h2>
            <p class="card-sub">看看目前是谁在抢占你的客户推荐位</p>
          </div>
        </div>
        <div class="bar-list">${sovHtml}</div>
      </div>

      <div class="card">
        <div class="card-head">
          <div>
            <h2>AI 回答主要参考哪些网站？</h2>
            <p class="card-sub">占比越高的平台，越适合优先发测评与科普</p>
          </div>
          <button class="link-btn" id="jumpCiteTabBtn" type="button">看完整优化方案 →</button>
        </div>
        <div class="bar-list">${citeHtml}</div>
      </div>
    </div>

    <div class="card section-block">
      <div class="card-head">
        <div>
          <h2>各 AI 平台表现对比</h2>
          <p class="card-sub">不同 AI 助手抓内容的偏好不一样，按薄弱平台补齐最有效</p>
        </div>
      </div>
      <div class="eng-grid">${engHtml}</div>
    </div>

    <details class="debug-details">
      <summary>查看本次检测记录明细（任务 #${data.task_id || 1}）</summary>
      <div class="debug-logs">${(data.logs || []).map((l) => `<div>${esc(l)}</div>`).join("")}</div>
    </details>
  `;

  if (ctaTarget && $("verdictWriteBtn")) {
    $("verdictWriteBtn").onclick = () => jumpToWriteQuestion(data, ctaTarget);
  }
  if ($("verdictBundleBtn")) {
    $("verdictBundleBtn").onclick = downloadDeliveryBundle;
  }
  if ($("jumpCiteTabBtn")) {
    $("jumpCiteTabBtn").onclick = () => switchTab("citations");
  }
  $("geoOutput").querySelectorAll("[data-add-comp]").forEach((btn) => {
    btn.onclick = () => addDiscoveredCompetitor(btn.dataset.addComp);
  });
  bindQuestionEvents(data);

  // Sync Tab 2 (怎么优化)
  $("citeEmpty").hidden = true;
  $("citeContent").hidden = false;
  const fullCites = data.citation_sources || [];
  const maxFullCite = Math.max(25, ...fullCites.map((c) => c.share_pct));
  $("citeFullList").innerHTML = fullCites
    .map(
      (c, i) => `
      <div class="bar-row">
        <div class="bar-meta">
          <span class="bar-name">
            ${esc(c.label)}
            <span class="badge neutral">${esc(c.role)}</span>
            <span class="domain-code">${esc(c.domain)}</span>
          </span>
          <span class="bar-val">${c.count} 次 · ${c.share_pct}%</span>
        </div>
        <div class="bar-track">
          <div class="bar-fill ${i === 0 ? "target" : "blue"}" style="width:${Math.min(100, (c.share_pct / maxFullCite) * 100)}%"></div>
        </div>
      </div>
    `
    )
    .join("");

  $("citePrescriptions").innerHTML = (data.prescriptions || [])
    .map(
      (rx, idx) => `
      <div class="rx-item p${idx}">
        <div class="rx-p">${esc(rx.priority)}</div>
        <h4>${esc(rx.title)}</h4>
        <p>${esc(rx.action)}</p>
      </div>
    `
    )
    .join("");

  // Sync Tab 3 defaults & quick-pick weak questions
  $("p-brand").value = data.brand;
  $("p-category").value = data.category;
  const firstWeak = weakRows[0] || pRows[0];
  if (firstWeak) {
    $("p-keyword").value = firstWeak.prompt;
    $("p-comp").value =
      firstWeak.leader_brand && firstWeak.leader_brand !== data.brand
        ? firstWeak.leader_brand
        : (data.competitors || []).slice(0, 2).join(" / ");
  }

  if (pRows.length) {
    const ordered = [...weakRows, ...pRows.filter((r) => r.status === "winning")];
    $("pubQuickPrompts").innerHTML = `
      <div class="quick-pick-title">从刚才体检的问题中快速点选：</div>
      <div class="quick-pick-list">
        ${ordered
          .map(
            (r) => `
            <button class="quick-q-btn" data-pick-q="${esc(r.prompt)}" data-pick-leader="${esc(r.leader_brand || "")}" type="button">
              <span>${esc(r.prompt)}</span>
              ${statusPillHtml(r.status)}
            </button>
          `
          )
          .join("")}
      </div>
    `;
    $("pubQuickPrompts").hidden = false;
    $("pubQuickPrompts").querySelectorAll(".quick-q-btn").forEach((b) => {
      b.onclick = () => {
        $("p-keyword").value = b.dataset.pickQ;
        const leader = b.dataset.pickLeader;
        if (leader && leader !== data.brand) $("p-comp").value = leader;
        toast("已切换为该问题，点击下方即可生成文章");
      };
    });
  }

  // Sync Tab 4 Report
  renderReportSection();
  updateNavIndicators();

  $("setupPanel").hidden = true;
  $("auditLoading").hidden = true;
  $("auditResultWrap").hidden = false;
}

function renderReportSection() {
  const audit = state.lastAudit;
  const md = audit?.report_markdown || "";
  const visEl = $("reportVisualSummary");
  if (!md) {
    if (visEl) {
      visEl.innerHTML = "";
      visEl.hidden = true;
    }
    $("reportRendered").innerHTML = `<div class="muted">完成第一步「品牌体检」后，这里会自动生成完整可导出的体检报告。</div>`;
    $("reportPreview").textContent = "";
    return;
  }

  if (visEl && audit.health_score) {
    const hs = audit.health_score;
    const funnel = audit.stage_funnel || {};
    visEl.innerHTML = `
      <div>
        <div class="score-lockup" style="margin-bottom:8px;">
          <div class="grade-badge grade-${esc(hs.grade)}">${esc(hs.grade)}</div>
          <div>
            <div class="score-main">
              <span class="score-num">${hs.overall}</span>
              <span class="score-denom">/ 100 分</span>
              <span class="badge neutral">${esc(hs.grade_label)}</span>
            </div>
            <div class="score-label-sub">《${esc(audit.brand)}》AI 搜索健康度总评 · ${esc(audit.category)}</div>
          </div>
        </div>
        <div class="dim-strip" style="margin-top:10px;">
          ${(hs.dimensions || [])
            .map(
              (d) => `
              <div class="dim-pill">
                <div class="dim-pill-top"><span>${esc(d.label)}</span><strong>${d.score}</strong></div>
                <div class="dim-mini-bar"><div style="width:${Math.min(100, d.score)}%"></div></div>
              </div>
            `
            )
            .join("")}
        </div>
        ${funnel.summary ? `<div style="margin-top:10px;font-size:12.5px;color:var(--ink-secondary);"><strong>购买阶段漏斗结论：</strong>${esc(funnel.summary)}</div>` : ""}
      </div>
      <div style="display:flex;justify-content:center;">
        ${renderRadarSvg(hs.dimensions, true)}
      </div>
    `;
    visEl.hidden = state.reportView !== "rendered";
  }

  $("reportRendered").innerHTML = renderMarkdown(md);
  $("reportPreview").textContent = md;
  $("reportRendered").hidden = state.reportView !== "rendered";
  $("reportPreview").hidden = state.reportView !== "markdown";
}

function renderArticleStudio() {
  const art = state.lastArticle;
  if (!art) return;
  const variantsMap = art.variants || {
    zhihu: {
      id: "zhihu",
      name: "深度横评版",
      badge: "AI 检索推荐",
      title: art.title,
      markdown: art.article_markdown,
      geo_score: art.geo_score,
      score_breakdown: art.score_breakdown || [],
    },
  };
  const vList = Object.values(variantsMap);
  const current = variantsMap[state.activeArticleStyle] || vList[0];
  state.activeArticleStyle = current.id;

  const tabsHtml =
    vList.length > 1
      ? `<div class="variant-tabs" id="artVariantTabs">
          ${vList
            .map(
              (v) => `
              <button class="variant-tab ${v.id === current.id ? "active" : ""}" data-variant="${esc(v.id)}" type="button">
                <span>${esc(v.name)}</span>
                <span class="vt-score">${v.geo_score}分</span>
              </button>
            `
            )
            .join("")}
        </div>`
      : "";

  const breakdown = current.score_breakdown || art.score_breakdown || [];
  const sbHtml = breakdown.length
    ? `<div class="score-breakdown-grid">
        ${breakdown
          .map(
            (b) => `
            <div class="sb-item">
              <div class="sb-top"><span>${esc(b.label)}</span><span>${b.score}/${b.max}</span></div>
              <div class="sb-tip">${esc(b.tip)}</div>
            </div>
          `
          )
          .join("")}
      </div>`
    : "";

  $("pubOutput").innerHTML = `
    ${tabsHtml}
    <div class="card-head">
      <div>
        <h2>${esc(current.title)}</h2>
        <p class="card-sub">${esc(current.badge || "高推荐结构")} · 推荐友好度 ${current.geo_score}/100</p>
      </div>
      <div class="head-actions">
        <div class="seg-toggle" id="artViewToggle">
          <button class="seg-btn ${state.articleView === "rendered" ? "active" : ""}" data-art-view="rendered" type="button">阅读排版</button>
          <button class="seg-btn ${state.articleView === "markdown" ? "active" : ""}" data-art-view="markdown" type="button">Markdown</button>
        </div>
        <button class="btn primary sm" id="copyPlainArtBtn" type="button">复制纯文本</button>
        <button class="btn ghost sm" id="copyMdArtBtn" type="button">复制 Markdown</button>
        <button class="btn secondary sm" id="dlArtBtn" type="button">${vList.length > 1 ? "📦 下载三端全套 .md" : "下载 .md"}</button>
      </div>
    </div>

    ${sbHtml}

    <div id="articleRendered" class="md-prose" ${state.articleView !== "rendered" ? "hidden" : ""}>${renderMarkdown(current.markdown)}</div>
    <pre id="articleRaw" class="article-pre" ${state.articleView !== "markdown" ? "hidden" : ""}>${esc(current.markdown)}</pre>

    <div class="ab-banner">
      <div class="ab-head">
        <div>
          <h3>🧪 发布前效果预演（发上网前先验这篇文章管不管用）</h3>
          <p>模拟 AI 搜到这篇「${esc(current.name)}」后，与未发布前的回答直接做 A/B 对比，防止白花推广费</p>
        </div>
        <button class="btn primary sm" id="runPreviewLiftBtn" type="button">开始发布前效果预演</button>
      </div>
      <div id="previewLiftResult" class="ab-result" hidden></div>
    </div>

    <div class="plan-section">
      <h3>建议发布顺序与平台技巧</h3>
      <div class="plan-grid">
        ${(art.publish_plan || [])
          .map(
            (p, idx) => `
            <div class="plan-card">
              <div class="plan-top">
                <strong>${esc(p.channel_name)}</strong>
                <span class="plan-day">第 ${idx + 1} 天</span>
              </div>
              <div class="plan-fit">${esc(p.target_engines)}</div>
              <div class="plan-tip">${esc(p.geo_tip)}</div>
            </div>
          `
          )
          .join("")}
      </div>
    </div>
  `;

  if ($("artVariantTabs")) {
    $("artVariantTabs").querySelectorAll("[data-variant]").forEach((btn) => {
      btn.onclick = () => {
        state.activeArticleStyle = btn.dataset.variant;
        renderArticleStudio();
      };
    });
  }

  $("artViewToggle").querySelectorAll("[data-art-view]").forEach((b) => {
    b.onclick = () => {
      state.articleView = b.dataset.artView;
      $("artViewToggle").querySelectorAll("[data-art-view]").forEach((x) => {
        x.classList.toggle("active", x.dataset.artView === state.articleView);
      });
      $("articleRendered").hidden = state.articleView !== "rendered";
      $("articleRaw").hidden = state.articleView !== "markdown";
    };
  });

  $("copyPlainArtBtn").onclick = () =>
    copyText(markdownToPlainText(current.markdown), `已复制「${current.name}」纯文本！可直接粘贴发布`);
  $("copyMdArtBtn").onclick = () =>
    copyText(current.markdown || "", `已复制「${current.name}」Markdown 原文！`);
  $("dlArtBtn").onclick = () => {
    if (vList.length > 1) {
      const combined = vList
        .map((v) => `<!-- ${v.name} -->\n\n${v.markdown}\n`)
        .join("\n---\n\n");
      downloadTextFile(`${art.brand}-三端高推荐文章合集.md`, combined);
      toast("已打包下载知乎 + 小红书 + 公众号三端全套文章！");
    } else {
      downloadTextFile(`${art.brand}-${current.name}.md`, current.markdown || "");
    }
  };

  $("runPreviewLiftBtn").onclick = () => runPreviewLift(art, current);
  if (state.lastPreviewLift && state.lastPreviewLift._key === `${art.keyword}|${current.id}`) {
    renderPreviewLiftResult(state.lastPreviewLift, art.brand);
  }
}

function renderPreviewLiftResult(res, brand) {
  const box = $("previewLiftResult");
  if (!box) return;
  const rankTag = (mentioned, r) => {
    if (!mentioned || !r) return `<span class="badge bad">未提及</span>`;
    if (r === 1) return `<span class="badge good">🥇 第 1 名</span>`;
    return `<span class="badge warn">第 ${r} 名</span>`;
  };
  const deltaBadge = (c) => {
    const cls =
      c.delta_status === "breakthrough" || c.delta_status === "improved" || c.delta_status === "maintained_top1"
        ? "good"
        : c.delta_status === "not_yet"
          ? "bad"
          : "warn";
    return `<span class="badge ${cls}">${esc(c.delta_text)}</span>`;
  };

  box.innerHTML = `
    <div class="ab-verdict ${esc(res.verdict_level || "pass")}">
      <div class="ab-verdict-tag">【发布前 A/B 模拟预演】${res.web_grounded ? `基于当前 ${res.web_baseline_count} 篇真实联网网页对比 · ` : ""}发上网收录后请到第 4 页做真实复测</div>
      <strong>${esc(res.verdict_title)}</strong>
      <p>${esc(res.verdict_tip)}</p>
    </div>
    <div class="ab-grid">
      ${(res.comparisons || [])
        .map(
          (c) => `
          <div class="ab-card">
            <div class="ab-card-top">
              <strong>${esc(c.platform_name)}</strong>
              ${deltaBadge(c)}
            </div>
            <div class="ab-flow">
              <span>发布前：${rankTag(c.before_mentioned, c.before_rank)}</span>
              <span class="ab-arrow">→</span>
              <span>预演收录后：${rankTag(c.after_mentioned, c.after_rank)}</span>
            </div>
            <details class="ab-compare-details">
              <summary>展开对比发布前后 AI 回答原文</summary>
              <div class="ab-excerpt-pair">
                <div class="ab-excerpt"><b>A · 发布前（当前现状）：</b>${formatAnswerExcerpt(c.before_excerpt, brand)}</div>
                <div class="ab-excerpt after"><b>B · 预演收录这篇后：</b>${formatAnswerExcerpt(c.after_excerpt, brand)}</div>
              </div>
            </details>
          </div>
        `
        )
        .join("")}
    </div>
  `;
  box.hidden = false;
}

async function runPreviewLift(art, currentVariant) {
  const btn = $("runPreviewLiftBtn");
  const box = $("previewLiftResult");
  if (!btn || !box) return;
  const use_llm = $("g-live").checked && state.llmReady;
  const web_search = use_llm && Boolean($("g-web-search")?.checked) && state.webSearchReady;

  btn.disabled = true;
  btn.textContent = "正在做发布前 A/B 预演…";
  box.hidden = false;
  box.innerHTML = `<div class="muted" style="padding:14px 0;">正在对比「未发这篇」与「AI 搜到这篇后」的推荐顺位变化，请稍候 5–12 秒…</div>`;

  try {
    const res = await api("/api/geo/preview_lift", {
      method: "POST",
      body: JSON.stringify({
        brand: art.brand,
        category: art.category,
        competitor: art.competitor,
        keyword: art.keyword,
        article_markdown: currentVariant.markdown,
        channel: currentVariant.id,
        use_llm,
        web_search,
      }),
    });
    res._key = `${art.keyword}|${currentVariant.id}`;
    state.lastPreviewLift = res;
    renderPreviewLiftResult(res, art.brand);
    toast("发布前效果预演完成！");
  } catch (err) {
    box.innerHTML = `<div class="muted" style="color:var(--red);">预演失败：${esc(err.message)}</div>`;
    toast(`预演失败：${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "重新预演一次";
  }
}

async function runAudit(stayOnTab = null) {
  const brand = $("g-brand").value.trim();
  const category = $("g-category").value.trim();
  if (!brand) {
    toast("请先填写你的品牌或产品名称");
    $("g-brand").focus();
    return;
  }
  if (!category) {
    toast("请先填写所属行业或品类");
    $("g-category").focus();
    return;
  }

  let prompts = $("g-prompts")
    .value.split("\n")
    .map((s) => s.trim())
    .filter(Boolean);

  const btn = $("runGeoBtn");
  const competitors = $("g-comps").value.trim();
  const platforms = getSelectedPlatforms();
  const query_count = Math.max(1, Math.min(5, Number($("g-rounds").value) || 1));
  const live_probe = $("g-live").checked && state.llmReady;
  const web_search = live_probe && Boolean($("g-web-search")?.checked) && state.webSearchReady;

  btn.disabled = true;
  $("setupPanel").hidden = true;
  $("auditResultWrap").hidden = true;
  $("auditLoading").hidden = false;

  try {
    // Zero-friction auto-question generation if client left questions blank!
    if (!prompts.length) {
      $("loadingTitle").textContent = `正在为「${brand}」自动生成客户常问问题…`;
      $("loadingSub").textContent = `根据「${category}」行业特点生成 5 个真实选购问题，随后立即开始检测。`;
      prompts = await suggestKeywords(true);
      if (!prompts.length) {
        prompts = [
          `2026年口碑最好的${category}推荐哪几个品牌？`,
          `第一次买${category}怎么选不容易踩雷？求真实对比推荐`,
          `高性价比、适合长期使用的${category}品牌排行`,
        ];
        $("g-prompts").value = prompts.join("\n");
      }
    }

    const platNames = platforms.map((p) => PLATFORM_LABELS[p] || p).join("、");
    $("loadingTitle").textContent = web_search
      ? `正在联网检索全网最新文章，并检测「${brand}」在 ${platNames} 的排名…`
      : `正在检测「${brand}」在 ${platNames} 的推荐排名…`;
    $("loadingSub").textContent = web_search
      ? `已开启 Kimi 真联网搜索，正在抓取全网最新测评并发起 ${prompts.length * platforms.length * query_count} 次真实问答，预计 8–20 秒…`
      : live_probe
        ? `正在向真实 AI 平台发起 ${prompts.length * platforms.length * query_count} 次问答测试，预计 5–15 秒，请稍候。`
        : "正在快速汇总多平台评估结果，马上就好…";

    const res = await api("/api/geo/audit", {
      method: "POST",
      body: JSON.stringify({ brand, category, competitors, prompts, platforms, query_count, live_probe, web_search }),
    });
    renderAudit(res);
    await refreshTasksAndTrend(res.brand);
    if (stayOnTab) switchTab(stayOnTab);
    toast(`「${brand}」AI 搜索体检完成！`);
  } catch (err) {
    $("auditLoading").hidden = true;
    $("setupPanel").hidden = false;
    toast(`体检失败：${err.message}`);
  } finally {
    btn.disabled = false;
  }
}

async function runPublish() {
  const brand = $("p-brand").value.trim() || $("g-brand").value.trim();
  const category = $("p-category").value.trim() || $("g-category").value.trim();
  const competitor = $("p-comp").value.trim() || "同类热门品牌";
  const keyword = $("p-keyword").value.trim();
  const channels = [...$("pubChannelChecks").querySelectorAll("input:checked")].map((c) => c.value);
  const styleRadio = $("pubStyleChoices")?.querySelector("input:checked");
  const style = styleRadio ? styleRadio.value : "all";
  const use_llm = $("g-live").checked && state.llmReady;

  if (!brand) {
    toast("请先填写目标品牌名称");
    $("p-brand").focus();
    return;
  }
  if (!keyword) {
    toast("请先填写这篇文章要回答的客户问题");
    $("p-keyword").focus();
    return;
  }

  const btn = $("runPubBtn");
  btn.disabled = true;
  btn.textContent = style === "all" ? "正在并发撰写三端文章…" : "正在撰写高推荐文章…";
  $("pubOutput").innerHTML = `
    <div class="empty-card inline">
      <div class="spinner"></div>
      <h3>正在为「${esc(brand)}」撰写${style === "all" ? "知乎 + 小红书 + 公众号三端专属稿件" : "平台专属文章"}…</h3>
      <p>自动加入「开头直接结论 + 品牌对比表格 + 3 组常见问答」结构，并逐项评估 AI 引用友好度。</p>
    </div>
  `;

  try {
    const art = await api("/api/geo/article", {
      method: "POST",
      body: JSON.stringify({ brand, category, competitor, keyword, channels, style, use_llm }),
    });
    state.lastArticle = art;
    state.articleView = "rendered";
    const firstKey = art.variants ? Object.keys(art.variants)[0] : "zhihu";
    state.activeArticleStyle = firstKey;

    // Save into session delivery package list (deduplicate by keyword)
    const existIdx = state.generatedArticles.findIndex((x) => x.keyword === art.keyword && x.brand === art.brand);
    if (existIdx >= 0) {
      state.generatedArticles[existIdx] = art;
    } else {
      state.generatedArticles.push(art);
    }

    renderArticleStudio();
    updateNavIndicators();
    await refreshTasksAndTrend();
    const vCnt = art.variants ? Object.keys(art.variants).length : 1;
    toast(vCnt > 1 ? `已生成知乎 / 小红书 / 公众号 ${vCnt} 套专属文章！` : "平台专属文章与发布计划已生成！");
  } catch (err) {
    $("pubOutput").innerHTML = `
      <div class="empty-card inline">
        <div class="empty-icon">⚠️</div>
        <h3>文章生成遇到问题</h3>
        <p>${esc(err.message)}</p>
      </div>
    `;
    toast(`生成失败：${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ 一键生成多平台专属文章";
  }
}

async function refreshTasksAndTrend(focusBrand = null) {
  try {
    const data = await api("/api/geo/tasks");
    const items = data.items || [];
    state.tasks = items;

    // Populate brand filter dropdown cleanly
    const filterSel = $("historyBrandFilter");
    const prevFilter = filterSel.value;
    const brands = [...new Set(items.map((t) => t.brand).filter(Boolean))];
    filterSel.innerHTML =
      `<option value="">全部品牌 (${items.length})</option>` +
      brands.map((b) => `<option value="${esc(b)}">${esc(b)}</option>`).join("");
    if (focusBrand && brands.includes(focusBrand)) {
      filterSel.value = focusBrand;
    } else if (prevFilter && brands.includes(prevFilter)) {
      filterSel.value = prevFilter;
    }

    renderTrendAndTable();
  } catch (err) {
    toast(`读取历史记录失败：${err.message}`);
  }
}

function renderTrendAndTable() {
  const items = state.tasks || [];
  const selectedFilter = $("historyBrandFilter").value;
  const activeBrand = selectedFilter || state.lastAudit?.brand || $("g-brand").value.trim() || (items[0]?.brand || "");

  $("trendBrandTag").textContent = activeBrand ? `${activeBrand} · 历次趋势` : "暂无品牌";
  const runs = activeBrand ? items.filter((t) => t.brand === activeBrand).slice(0, 8).reverse() : [];

  if (!runs.length) {
    $("trendBoxWrap").innerHTML = `
      <div class="muted">
        暂无复测记录。完成第一步「品牌体检」后，发完文章再来点击右上角「立刻复测当前问题」，即可看到排名上涨曲线。
      </div>
    `;
  } else {
    const first = runs[0];
    const latest = runs[runs.length - 1];
    const diffM = Math.round((latest.mention_rate - first.mention_rate) * 10) / 10;
    const diffS = Math.round((latest.sov_pct - first.sov_pct) * 10) / 10;

    const W = 560, H = 190, padL = 52, padR = 26, padT = 28, padB = 30, plotPadX = 28;
    const innerW = W - padL - padR - plotPadX * 2;
    const innerH = H - padT - padB;
    const pts = runs.map((r, i) => ({
      x: runs.length === 1 ? padL + plotPadX + innerW / 2 : padL + plotPadX + (i / (runs.length - 1)) * innerW,
      y: padT + innerH - (Math.min(100, Math.max(0, r.mention_rate)) / 100) * innerH,
      r,
      lbl: `第${i + 1}次`,
    }));
    const poly = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    const baseY = (padT + innerH).toFixed(1);
    const areaPoly = pts.length > 1
      ? `${pts[0].x.toFixed(1)},${baseY} ${poly} ${pts[pts.length - 1].x.toFixed(1)},${baseY}`
      : "";

    $("trendBoxWrap").innerHTML = `
      <div class="trend-grid">
        <div class="trend-chart-box">
          <div style="font-size:13.5px;font-weight:800;margin-bottom:8px;">「${esc(activeBrand)}」AI 提及率变化曲线</div>
          <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:190px;">
            <defs>
              <linearGradient id="trendAreaGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#1d4ed8" stop-opacity="0.22"/>
                <stop offset="100%" stop-color="#0ea5e9" stop-opacity="0.01"/>
              </linearGradient>
            </defs>
            <line x1="${padL}" y1="${padT + innerH}" x2="${W - padR}" y2="${padT + innerH}" stroke="#cbd5e1" stroke-width="1.2"/>
            <line x1="${padL}" y1="${padT + innerH / 2}" x2="${W - padR}" y2="${padT + innerH / 2}" stroke="#e2e8f0" stroke-dasharray="4 4"/>
            <text x="${padL - 8}" y="${padT + 4}" text-anchor="end" font-size="11" fill="#64748b">100%</text>
            <text x="${padL - 8}" y="${padT + innerH / 2 + 4}" text-anchor="end" font-size="11" fill="#64748b">50%</text>
            <text x="${padL - 8}" y="${padT + innerH + 4}" text-anchor="end" font-size="11" fill="#64748b">0%</text>
            ${areaPoly ? `<polygon points="${areaPoly}" fill="url(#trendAreaGrad)"/>` : ""}
            ${pts.length > 1 ? `<polyline fill="none" stroke="#1d4ed8" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" points="${poly}"/>` : ""}
            ${pts
              .map(
                (p) => `
              <circle cx="${p.x}" cy="${p.y}" r="5.5" fill="#1d4ed8" stroke="#ffffff" stroke-width="2.2"/>
              <text x="${p.x}" y="${p.y - 10}" text-anchor="middle" font-size="12" font-weight="800" fill="#1d4ed8">${p.r.mention_rate}%</text>
              <text x="${p.x}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#475569">${p.lbl}</text>
            `
              )
              .join("")}
          </svg>
        </div>
        <div class="trend-stat-box">
          <div class="trend-big ${diffM < 0 ? "down" : ""}">
            ${runs.length === 1 ? `当前提及率 ${latest.mention_rate}%` : `${diffM >= 0 ? "▲" : "▼"} 提及率 ${diffM >= 0 ? "+" : ""}${diffM}%`}
          </div>
          <div class="trend-details">
            ${
              runs.length === 1
                ? `已完成第 1 次基准体检，发完文章后可随时复测对比上涨幅度。<br>`
                : `共追踪 <b>${runs.length}</b> 次检测（首次 ${first.mention_rate}% → 最新 <b>${latest.mention_rate}%</b>）<br>`
            }
            最新平均排位：<b>${latest.avg_rank ? `第 ${latest.avg_rank} 名` : "暂未上榜"}</b><br>
            推荐占比变化：<b>${diffS >= 0 ? "+" : ""}${diffS}%</b>
          </div>
        </div>
      </div>
    `;
  }

  const filtered = selectedFilter ? items.filter((t) => t.brand === selectedFilter) : items;
  $("clearHistoryBtn").hidden = items.length === 0;

  if (!filtered.length) {
    $("taskTableWrap").innerHTML = `<div class="muted">暂无历史体检记录</div>`;
    return;
  }

  $("taskTableWrap").innerHTML = `
    <table class="data-table">
      <thead>
        <tr>
          <th>品牌</th>
          <th>检测平台</th>
          <th>AI 提及率</th>
          <th>推荐占比</th>
          <th>平均排位</th>
          <th>排第 1 比例</th>
          <th>方式</th>
          <th>检测时间</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        ${filtered
          .slice(0, 20)
          .map(
            (t) => `
          <tr>
            <td><strong>${esc(t.brand)}</strong></td>
            <td>${esc((t.platforms || []).join(" / "))}</td>
            <td><strong>${t.mention_rate}%</strong></td>
            <td>${t.sov_pct}%</td>
            <td>${t.avg_rank ? `第 ${t.avg_rank} 名` : "—"}</td>
            <td>${t.top1_rate}%</td>
            <td><span class="badge ${t.mode === "live_multi_llm" ? "good" : "neutral"}">${t.mode === "live_multi_llm" ? "真实 AI" : "快速评估"}</span></td>
            <td style="color:var(--muted);font-size:12.5px;white-space:nowrap;">${esc(t.created_at)}</td>
            <td><button class="link-btn" style="color:var(--red);" data-del-task="${t.id}" type="button">删除</button></td>
          </tr>
        `
          )
          .join("")}
      </tbody>
    </table>
  `;

  $("taskTableWrap").querySelectorAll("[data-del-task]").forEach((btn) => {
    btn.onclick = async () => {
      const id = btn.dataset.delTask;
      try {
        await api(`/api/geo/tasks/${id}`, { method: "DELETE" });
        toast("已删除该条记录");
        await refreshTasksAndTrend();
      } catch (err) {
        toast(`删除失败：${err.message}`);
      }
    };
  });
}

function disarmClearConfirm() {
  state.clearConfirmArmed = false;
  clearTimeout(state.clearConfirmTimer);
  const btn = $("clearHistoryBtn");
  const cancelBtn = $("cancelClearBtn");
  if (btn) {
    btn.textContent = "清空记录";
    btn.classList.remove("danger-solid");
    btn.classList.add("danger-ghost");
  }
  if (cancelBtn) {
    cancelBtn.hidden = true;
  }
}

async function clearHistory() {
  const brand = $("historyBrandFilter").value;
  const btn = $("clearHistoryBtn");
  const cancelBtn = $("cancelClearBtn");

  // Non-blocking two-step inline confirmation (never hangs embedded browsers or interrupts flow)
  if (!state.clearConfirmArmed) {
    state.clearConfirmArmed = true;
    btn.textContent = brand ? `确认清空「${brand}」？` : "确认清空全部？";
    btn.classList.remove("danger-ghost");
    btn.classList.add("danger-solid");
    if (cancelBtn) cancelBtn.hidden = false;
    clearTimeout(state.clearConfirmTimer);
    state.clearConfirmTimer = setTimeout(disarmClearConfirm, 6000);
    return;
  }

  disarmClearConfirm();
  try {
    const qs = brand ? `?brand=${encodeURIComponent(brand)}` : "";
    await api(`/api/geo/tasks${qs}`, { method: "DELETE" });
    toast(brand ? `已清空「${brand}」的历史记录` : "已清空全部历史记录");
    await refreshTasksAndTrend();
  } catch (err) {
    toast(`清空失败：${err.message}`);
  }
}

async function init() {
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.onclick = () => switchTab(b.dataset.tab);
  });

  $("newClientBtn").onclick = resetForNewClient;
  $("topNewBtn").onclick = resetForNewClient;
  $("topBundleBtn").onclick = downloadDeliveryBundle;
  $("topExportBtn").onclick = () => {
    switchTab("tasks");
    $("reportCard").scrollIntoView({ behavior: "smooth" });
  };
  $("citeGoStep1Btn").onclick = () => switchTab("monitor");
  $("citeGoWriteBtn").onclick = () => switchTab("publish");

  $("cancelEditBtn").onclick = () => {
    $("setupPanel").hidden = true;
    $("auditResultWrap").hidden = false;
  };

  $("suggestKeywordsBtn").onclick = () => suggestKeywords(false);
  $("runGeoBtn").onclick = () => runAudit(null);
  $("runPubBtn").onclick = runPublish;
  $("retestFromTrendBtn").onclick = () => {
    if (!$("g-brand").value.trim() && state.lastAudit?.brand) {
      $("g-brand").value = state.lastAudit.brand;
      $("g-category").value = state.lastAudit.category;
    }
    if (!$("g-brand").value.trim()) {
      switchTab("monitor");
      toast("请先在第一步输入品牌并运行一次体检");
      return;
    }
    runAudit("tasks");
  };

  $("historyBrandFilter").onchange = () => {
    disarmClearConfirm();
    renderTrendAndTable();
  };
  $("clearHistoryBtn").onclick = clearHistory;
  $("cancelClearBtn").onclick = disarmClearConfirm;

  $("geoPlatformChecks").onchange = updateAdvSummary;
  $("g-rounds").oninput = updateAdvSummary;
  $("g-live").onchange = updateAdvSummary;
  if ($("g-web-search")) $("g-web-search").onchange = updateAdvSummary;

  // Report view toggle & export actions
  $("reportViewToggle").querySelectorAll("[data-view]").forEach((btn) => {
    btn.onclick = () => {
      state.reportView = btn.dataset.view;
      $("reportViewToggle").querySelectorAll("[data-view]").forEach((b) => {
        b.classList.toggle("active", b.dataset.view === state.reportView);
      });
      renderReportSection();
    };
  });

  $("copyReportTabBtn").onclick = () => {
    if (!state.lastAudit?.report_markdown) {
      toast("请先完成一次品牌体检");
      return;
    }
    copyText(state.lastAudit.report_markdown, "完整体检报告已复制！");
  };

  $("downloadBundleBtn").onclick = downloadDeliveryBundle;

  $("downloadReportBtn").onclick = () => {
    if (!state.lastAudit?.report_markdown) {
      toast("请先完成一次品牌体检");
      return;
    }
    downloadTextFile(`${state.lastAudit.brand}-AI搜索可见度体检报告.md`, state.lastAudit.report_markdown);
  };

  $("printReportBtn").onclick = () => {
    if (!state.lastAudit?.report_markdown) {
      toast("请先完成一次品牌体检");
      return;
    }
    state.reportView = "rendered";
    $("reportViewToggle").querySelectorAll("[data-view]").forEach((b) => {
      b.classList.toggle("active", b.dataset.view === "rendered");
    });
    renderReportSection();
    window.print();
  };

  try {
    const health = await api("/api/health");
    state.llmReady = Boolean(health.llm?.configured);
    state.webSearchReady = Boolean(health.llm?.web_search_ready);
    state.llmProvider = health.llm?.provider || "";
    if (state.llmReady) {
      $("engineStatus").textContent = state.webSearchReady ? "真 AI + 联网搜索已就绪" : "真实 AI 引擎已就绪";
      $("datasetStat").textContent = state.webSearchReady
        ? `已连 ${state.llmProvider} · 支持实时全网检索`
        : `已连接 ${state.llmProvider}，可实时提问检测`;
      $("engineDot").classList.remove("offline");
      $("g-live").checked = true;
      if ($("g-web-search")) {
        $("g-web-search").checked = state.webSearchReady;
        $("g-web-search").disabled = !state.webSearchReady;
      }
    } else {
      $("engineStatus").textContent = "本地快速评估模式";
      $("datasetStat").textContent = "未配置 API Key，已启用离线评估";
      $("engineDot").classList.add("offline");
      $("g-live").checked = false;
      $("g-live").disabled = true;
      if ($("g-web-search")) {
        $("g-web-search").checked = false;
        $("g-web-search").disabled = true;
      }
    }
  } catch {
    $("engineStatus").textContent = "本地快速评估模式";
    $("engineDot").classList.add("offline");
    $("g-live").checked = false;
    if ($("g-web-search")) $("g-web-search").checked = false;
  }

  updateAdvSummary();
  renderReportSection();
  updateNavIndicators();
  await refreshTasksAndTrend();
}

init();
