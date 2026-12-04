const state = {
  presets: {},
  lastAudit: null,
  lastArticle: null,
  tasks: [],
  llmReady: false,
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
  el._t = setTimeout(() => el.classList.remove("show"), 2500);
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  return res.json();
}

const TAB_META = {
  monitor: ["STEP 01 · MULTI-ENGINE AI SEARCH MONITORING", "AI 搜索引擎可见度实时监测台"],
  citations: ["STEP 02 · RAG CITATION ATTRIBUTION", "RAG 引用源溯源与优化处方"],
  publish: ["STEP 03 · RAG-OPTIMIZED CONTENT & PUBLISHING", "GEO 高引用抢位文章生成与 6 端分发"],
  tasks: ["STEP 04 · RANKING TREND & DIAGNOSTIC REPORT", "排名上涨趋势复测、历史任务与诊断报告"],
};

function switchTab(tab) {
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
  if (TAB_META[tab]) {
    $("pageEyebrow").textContent = TAB_META[tab][0];
    $("pageTitle").textContent = TAB_META[tab][1];
  }
  if (tab === "tasks") refreshTasksAndTrend();
}

function getSelectedPlatforms() {
  const list = [...$("geoPlatformChecks").querySelectorAll("input:checked")].map((el) => el.value);
  return list.length ? list : ["deepseek", "kimi"];
}

function applyPreset(key) {
  const p = state.presets[key];
  if (!p) return;
  document.querySelectorAll(".chip[data-geopreset]").forEach((c) => {
    c.classList.toggle("active", c.dataset.geopreset === key);
  });
  $("g-brand").value = p.brand;
  $("g-category").value = p.category;
  $("g-comps").value = (p.competitors || []).join(", ");
  $("g-rounds").value = p.query_count || 1;
  $("g-prompts").value = (p.prompts || []).join("\n");
  // Sync publish form defaults too
  $("p-brand").value = p.brand;
  $("p-category").value = p.category;
  $("p-comp").value = (p.competitors || []).slice(0, 2).join(" / ");
  if (p.prompts?.length) $("p-keyword").value = p.prompts[0];
}

async function suggestKeywords() {
  const btn = $("suggestKeywordsBtn");
  const brand = $("g-brand").value.trim() || "三顿半";
  const category = $("g-category").value.trim() || "黑咖啡";
  const competitors = $("g-comps").value.trim();
  const use_llm = $("g-live").checked && state.llmReady;
  btn.disabled = true;
  btn.textContent = "正在挑词…";
  try {
    const res = await api("/api/geo/keywords", {
      method: "POST",
      body: JSON.stringify({ brand, category, competitors, use_llm }),
    });
    const queries = (res.suggestions || []).map((s) => s.query);
    if (queries.length) {
      $("g-prompts").value = queries.join("\n");
      toast(`已为「${brand}」智能挑好 ${queries.length} 个消费者常问词`);
    }
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ AI 帮挑 5 个好词";
  }
}

function rankBadge(info) {
  if (!info) return `<span style="color:var(--muted)">—</span>`;
  if (!info.mentioned || !info.rank) return `<span class="badge r0">❌ 未提及</span>`;
  if (info.rank === 1) return `<span class="badge r1">🥇 第 1 名</span>`;
  if (info.rank === 2) return `<span class="badge r2">🥈 第 2 名</span>`;
  if (info.rank === 3) return `<span class="badge r2">🥉 第 3 名</span>`;
  return `<span class="badge r2">第 ${info.rank} 名</span>`;
}

function renderAudit(data) {
  state.lastAudit = data;
  const s = data.summary;
  const liveTag = data.mode === "live_multi_llm"
    ? `LIVE · 双真引擎 (${data.live_count}次)`
    : "快速模拟基准";
  $("geoModeTag").textContent = liveTag;

  // Execution logs
  $("geoLogs").innerHTML = `<b>LIVE EXECUTION LOGS · 任务 #${data.task_id || 1}</b>` +
    (data.logs || []).map((l) => `<div>${esc(l)}</div>`).join("");

  // Per-word ranking table (high readability!)
  const plats = data.platform_stats || [];
  const pRows = data.prompt_rankings || [];
  const thPlats = plats.map((p) => `<th>${esc(p.short)}</th>`).join("");
  const trWords = pRows.map((r, idx) => {
    const pTds = plats.map((p) => `<td>${rankBadge(r.per_platform[p.id])}</td>`).join("");
    const actBtn = r.status === "winning"
      ? `<button class="btn ghost sm" data-go-write="${idx}">✍️ 巩固第1</button>`
      : `<button class="btn warn sm" data-go-write="${idx}">✍️ 写文抢第1</button>`;
    const drawerCards = plats.map((p) => {
      const info = r.per_platform[p.id];
      if (!info) return "";
      return `<div class="drawer-item"><strong>${esc(p.short)} ${info.actual_model ? `(${esc(info.actual_model)})` : ""} · ${info.rank ? `第 ${info.rank} 名` : "未提及"}</strong>${esc(info.excerpt || "")}</div>`;
    }).join("");
    return `
      <tr>
        <td>
          <div style="font-weight:700;color:var(--ink);">${esc(r.prompt)}</div>
          <button class="link-btn" data-toggle-ans="${idx}">查看 AI 回答原文 ▾</button>
        </td>
        ${pTds}
        <td style="white-space:nowrap;"><strong>${esc(r.leader_brand)}</strong></td>
        <td>${actBtn}</td>
      </tr>
      <tr id="ans-row-${idx}" hidden>
        <td colspan="${plats.length + 3}" style="background:#f8fafc;">
          <div class="drawer-box">${drawerCards}</div>
        </td>
      </tr>
    `;
  }).join("");

  // SoV bars
  const sovs = data.sov_ranking || [];
  const maxSov = Math.max(35, ...sovs.map((x) => x.sov_pct));
  const sovHtml = sovs.map((x) => `
    <div class="bar-row">
      <div class="bar-meta">
        <span>${esc(x.brand)} ${x.is_target ? `<span class="badge r1" style="margin-left:4px;">本品牌</span>` : ""}</span>
        <span>${x.mentions} 次 · ${x.sov_pct}%</span>
      </div>
      <div class="bar-track"><div class="bar-fill ${x.is_target ? "target" : ""}" style="width:${Math.min(100, x.sov_pct / maxSov * 100)}%"></div></div>
    </div>
  `).join("");

  // RAG citations preview
  const cites = (data.citation_sources || []).slice(0, 5);
  const citeHtml = cites.map((c) => `
    <div class="cite-row">
      <div><strong>${esc(c.label)}</strong><code>${esc(c.domain)}</code></div>
      <span class="cite-pct">${c.share_pct}%</span>
    </div>
  `).join("");

  // Engine native cards
  const engHtml = plats.map((p) => `
    <div class="eng-card">
      <div class="eng-top">
        <strong>${esc(p.short)}</strong>
        <span class="badge ${p.mention_rate >= 80 ? "r1" : p.mention_rate > 0 ? "r2" : "r0"}">${p.mention_rate}% 提及</span>
      </div>
      <div class="eng-stat">首位率 ${p.top1_rate}% · 均排 ${p.avg_rank ? `#${p.avg_rank}` : "未上榜"} ${p.native_model ? `· ⚡${esc(p.native_model)}` : ""}</div>
      <div class="eng-style">${esc(p.style)}</div>
    </div>
  `).join("");

  $("geoOutput").innerHTML = `
    <div class="kpi-4">
      <div class="kpi green">
        <div class="k-lbl">品牌总提及率（被推荐比例）</div>
        <div class="k-val">${s.mention_rate}%</div>
        <div class="k-sub">共实测 ${data.total_runs} 次 AI 回答</div>
      </div>
      <div class="kpi blue">
        <div class="k-lbl">AI 声量占比 (SoV)</div>
        <div class="k-val">${s.sov_pct}%</div>
        <div class="k-sub">对比 ${data.competitors.length} 个核心竞品</div>
      </div>
      <div class="kpi lime">
        <div class="k-lbl">Top-1 首位推荐率</div>
        <div class="k-val">${s.top1_rate}%</div>
        <div class="k-sub">平均推荐顺位 ${s.avg_rank ? `第 #${s.avg_rank} 名` : "暂未上榜"}</div>
      </div>
      <div class="kpi orange">
        <div class="k-lbl">口碑情感健康分</div>
        <div class="k-val">${s.sentiment_score}</div>
        <div class="k-sub">解析 ${s.total_citations} 条参考信源</div>
      </div>
    </div>

    <div class="sub-card">
      <div class="sub-head">
        <h3>逐词排名明细（一词一行 · 看每个词到底排第几）</h3>
        <span>点击弱词「写文抢第1」直接跳第 3 步出稿</span>
      </div>
      <table class="data-table">
        <thead><tr><th style="width:36%;">消费者提问词</th>${thPlats}<th>首位品牌</th><th>行动</th></tr></thead>
        <tbody>${trWords}</tbody>
      </table>
    </div>

    <div class="split-2">
      <div class="sub-card" style="margin-bottom:0;">
        <div class="sub-head"><h3>品牌 vs 竞品 AI 声量 (SoV)</h3><span>谁被推荐最多</span></div>
        ${sovHtml}
      </div>
      <div class="sub-card" style="margin-bottom:0;">
        <div class="sub-head"><h3>RAG 引用源溯源（AI 在抄谁）</h3><span>文章优先发这几个站</span></div>
        ${citeHtml}
      </div>
    </div>

    <div class="sub-card" style="margin-bottom:0;">
      <div class="sub-head"><h3>各 AI 引擎原生可见度对比</h3><span>不同 AI 推荐偏好差异</span></div>
      <div class="eng-grid">${engHtml}</div>
    </div>
  `;

  // Bind answer drawer toggles
  $("geoOutput").querySelectorAll("[data-toggle-ans]").forEach((btn) => {
    btn.onclick = () => {
      const idx = btn.dataset.toggleAns;
      const tr = $(`ans-row-${idx}`);
      const open = tr.hidden;
      tr.hidden = !open;
      btn.textContent = open ? "收起 AI 回答原文 ▴" : "查看 AI 回答原文 ▾";
    };
  });

  // Bind one-click "写文抢第1" -> Tab 03
  $("geoOutput").querySelectorAll("[data-go-write]").forEach((btn) => {
    btn.onclick = () => {
      const r = pRows[Number(btn.dataset.goWrite)];
      $("p-brand").value = data.brand;
      $("p-category").value = data.category;
      $("p-keyword").value = r.prompt;
      $("p-comp").value = r.leader_brand && r.leader_brand !== data.brand
        ? r.leader_brand
        : (data.competitors || []).slice(0, 2).join(" / ");
      switchTab("publish");
      toast("已带入该弱词！点击「调用大模型生成高引用测评文」即可出稿");
    };
  });

  // Update Tab 02 Citations & Prescriptions
  const maxCite = Math.max(30, ...(data.citation_sources || []).map((c) => c.share_pct));
  $("citeFullList").innerHTML = (data.citation_sources || []).map((c, i) => `
    <div class="bar-row" style="margin-bottom:14px;">
      <div class="bar-meta">
        <span>${esc(c.label)} <code style="color:var(--cobalt);font-weight:500;">(${esc(c.domain)})</code> · <small style="color:var(--muted);">${esc(c.role)}</small></span>
        <span style="color:var(--orange);">${c.count} 次 · ${c.share_pct}%</span>
      </div>
      <div class="bar-track" style="height:10px;"><div class="bar-fill ${i === 0 ? "target" : "blue"}" style="width:${Math.min(100, c.share_pct / maxCite * 100)}%"></div></div>
    </div>
  `).join("");

  $("citePrescriptions").innerHTML = (data.prescriptions || []).map((rx, idx) => `
    <div class="rx-item p${idx}">
      <div class="rx-p">${esc(rx.priority)}</div>
      <h4>${esc(rx.title)}</h4>
      <p>${esc(rx.action)}</p>
    </div>
  `).join("");

  // Update Tab 04 Report preview
  $("reportPreview").textContent = data.report_markdown || "";
}

async function runAudit(stayOnTab = null) {
  const btn = $("runGeoBtn");
  const brand = $("g-brand").value.trim() || "三顿半";
  const category = $("g-category").value.trim() || "消费品";
  const competitors = $("g-comps").value.trim();
  const prompts = $("g-prompts").value.split("\n").map((s) => s.trim()).filter(Boolean);
  const platforms = getSelectedPlatforms();
  const query_count = Number($("g-rounds").value) || 1;
  const live_probe = $("g-live").checked && state.llmReady;

  btn.disabled = true;
  btn.textContent = live_probe ? "正在并发裸测 DeepSeek + Kimi…" : "测算中…";
  try {
    const res = await api("/api/geo/audit", {
      method: "POST",
      body: JSON.stringify({ brand, category, competitors, prompts, platforms, query_count, live_probe }),
    });
    renderAudit(res);
    await refreshTasksAndTrend();
    if (stayOnTab) switchTab(stayOnTab);
    toast(`「${brand}」GEO 监测完成，已落盘 SQLite`);
  } finally {
    btn.disabled = false;
    btn.textContent = "开始多引擎 GEO 监测";
  }
}

async function runPublish() {
  const btn = $("runPubBtn");
  const brand = $("p-brand").value.trim() || $("g-brand").value.trim();
  const category = $("p-category").value.trim() || $("g-category").value.trim();
  const competitor = $("p-comp").value.trim() || "同类热门品牌";
  const keyword = $("p-keyword").value.trim();
  const channels = [...$("pubChannelChecks").querySelectorAll("input:checked")].map((c) => c.value);
  const use_llm = $("g-live").checked && state.llmReady;

  btn.disabled = true;
  btn.textContent = "正在生成高引用测评文…";
  try {
    const art = await api("/api/geo/article", {
      method: "POST",
      body: JSON.stringify({ brand, category, competitor, keyword, channels, use_llm }),
    });
    state.lastArticle = art;
    $("pubOutput").innerHTML = `
      <div class="card-head">
        <h2>${esc(art.title)}</h2>
        <div style="display:flex;gap:8px;align-items:center;">
          <span class="tag accent">GEO 评分 ${art.geo_score}/100</span>
          <button class="btn primary sm" id="copyArtBtn">复制全文</button>
        </div>
      </div>
      <div class="check-chips">${(art.geo_checks || []).map((c) => `<span class="check-chip">✓ ${esc(c)}</span>`).join("")}</div>
      <pre class="article-pre">${esc(art.article_markdown)}</pre>
      <div style="margin-top:14px;">
        <div style="font-size:13.5px;font-weight:800;margin-bottom:8px;">多渠道分发排期队列（已入库）</div>
        <table class="data-table">
          <thead><tr><th>排期</th><th>渠道</th><th>目标命中引擎</th><th>发布建议</th></tr></thead>
          <tbody>
            ${(art.publish_plan || []).map((p) => `
              <tr>
                <td><strong>${esc(p.scheduled_day)}</strong></td>
                <td><strong>${esc(p.channel_name)}</strong> <code style="font-size:11px;color:var(--cobalt);">${esc(p.domain)}</code></td>
                <td>${esc(p.target_engines)}</td>
                <td style="color:var(--soft);">${esc(p.geo_tip)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
    $("copyArtBtn").onclick = async () => {
      await navigator.clipboard.writeText(art.article_markdown || "");
      toast("测评文已复制！可直接发布到知乎 / 小红书");
    };
    await refreshTasksAndTrend();
    toast("高引用测评文与 6 端排期已生成！");
  } finally {
    btn.disabled = false;
    btn.textContent = "⚡ 调用大模型生成高引用测评文 & 排期";
  }
}

async function refreshTasksAndTrend() {
  const data = await api("/api/geo/tasks");
  const items = data.items || [];
  state.tasks = items;
  $("topTaskCount").textContent = data.stats?.total ?? items.length;
  $("topPubCount").textContent = data.stats?.publish_total ?? 0;
  $("taskTotalTag").textContent = `${items.length} TASKS`;

  const curBrand = $("g-brand").value.trim() || state.lastAudit?.brand || "三顿半";
  $("trendBrandTag").textContent = `${curBrand} · 历次趋势`;
  const runs = items.filter((t) => t.brand === curBrand).slice(0, 8).reverse();

  // Render SVG trend chart inside Tab 04
  if (!runs.length) {
    $("trendBoxWrap").innerHTML = `<div class="muted">暂无「${esc(curBrand)}」历史追踪记录，跑一次监测后即可生成上涨趋势图。</div>`;
  } else {
    const first = runs[0], latest = runs[runs.length - 1];
    const diffM = Math.round((latest.mention_rate - first.mention_rate) * 10) / 10;
    const diffS = Math.round((latest.sov_pct - first.sov_pct) * 10) / 10;
    const W = 560, H = 185, padL = 44, padR = 24, padT = 24, padB = 30;
    const innerW = W - padL - padR, innerH = H - padT - padB;
    const pts = runs.map((r, i) => ({
      x: runs.length === 1 ? padL + innerW / 2 : padL + (i / (runs.length - 1)) * innerW,
      y: padT + innerH - (Math.min(100, Math.max(0, r.mention_rate)) / 100) * innerH,
      r,
      lbl: `第${i + 1}次`,
    }));
    const poly = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    $("trendBoxWrap").innerHTML = `
      <div class="trend-grid">
        <div class="trend-chart-box">
          <div style="font-size:13px;font-weight:800;margin-bottom:6px;">「${esc(curBrand)}」AI 提及率历次复测走势</div>
          <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:185px;">
            <line x1="${padL}" y1="${padT + innerH}" x2="${W - padR}" y2="${padT + innerH}" stroke="#cbd5e1" stroke-width="1.2"/>
            <line x1="${padL}" y1="${padT + innerH/2}" x2="${W - padR}" y2="${padT + innerH/2}" stroke="#e2e8f0" stroke-dasharray="4 4"/>
            <text x="${padL - 7}" y="${padT + 4}" text-anchor="end" font-size="11" fill="#6c7c8e">100%</text>
            <text x="${padL - 7}" y="${padT + innerH/2 + 4}" text-anchor="end" font-size="11" fill="#6c7c8e">50%</text>
            <text x="${padL - 7}" y="${padT + innerH + 4}" text-anchor="end" font-size="11" fill="#6c7c8e">0%</text>
            ${pts.length > 1 ? `<polyline fill="none" stroke="#0b7d63" stroke-width="3" points="${poly}"/>` : ""}
            ${pts.map((p) => `
              <circle cx="${p.x}" cy="${p.y}" r="5.5" fill="#0b7d63" stroke="#fff" stroke-width="2"/>
              <text x="${p.x}" y="${p.y - 10}" text-anchor="middle" font-size="12" font-weight="800" fill="#0b7d63">${p.r.mention_rate}%</text>
              <text x="${p.x}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#435366">${p.lbl}</text>
            `).join("")}
          </svg>
        </div>
        <div class="trend-stat-box">
          <div class="trend-big ${diffM < 0 ? "down" : ""}">${diffM >= 0 ? "▲" : "▼"} 提及率 ${diffM >= 0 ? "+" : ""}${diffM}%</div>
          <div style="font-size:13px;color:var(--soft);line-height:1.6;">
            共追踪 <b>${runs.length}</b> 次复测（首次 ${first.mention_rate}% → 最新 <b>${latest.mention_rate}%</b>）<br>
            最新平均顺位：<b>${latest.avg_rank ? `第 #${latest.avg_rank} 名` : "—"}</b><br>
            竞品声量占比 (SoV) 变化：<b>${diffS >= 0 ? "+" : ""}${diffS}%</b>
          </div>
        </div>
      </div>
    `;
  }

  // Render history table
  $("taskTableWrap").innerHTML = !items.length
    ? `<div class="muted">暂无监测记录</div>`
    : `<table class="data-table">
        <thead><tr><th>ID</th><th>品牌</th><th>引擎</th><th>提及率</th><th>SoV</th><th>平均顺位</th><th>首位率</th><th>模式</th><th>时间</th></tr></thead>
        <tbody>
          ${items.slice(0, 12).map((t) => `
            <tr>
              <td>#${t.id}</td>
              <td><strong>${esc(t.brand)}</strong></td>
              <td>${(t.platforms || []).join(" / ")}</td>
              <td><strong>${t.mention_rate}%</strong></td>
              <td>${t.sov_pct}%</td>
              <td>${t.avg_rank ? `#${t.avg_rank}` : "—"}</td>
              <td>${t.top1_rate}%</td>
              <td><span class="tag ${t.mode === "live_multi_llm" ? "accent" : ""}">${t.mode === "live_multi_llm" ? "⚡ Live 裸测" : "快速模拟"}</span></td>
              <td style="color:var(--muted);font-size:12px;">${esc(t.created_at)}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>`;
}

async function init() {
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.onclick = () => switchTab(b.dataset.tab);
  });

  const [health, presetData] = await Promise.all([
    api("/api/health"),
    api("/api/geo/presets"),
  ]);
  state.presets = presetData.presets || {};
  state.llmReady = Boolean(health.llm?.configured);
  $("engineStatus").textContent = state.llmReady ? "已直连 DeepSeek + Kimi K3" : "本地离线演示模式";
  $("topModeLabel").textContent = state.llmReady ? "DeepSeek + Kimi K3 Live" : "Local Benchmark";
  if (!state.llmReady) $("g-live").checked = false;

  document.querySelectorAll(".chip[data-geopreset]").forEach((c) => {
    c.onclick = () => applyPreset(c.dataset.geopreset);
  });
  $("suggestKeywordsBtn").onclick = suggestKeywords;
  $("runGeoBtn").onclick = () => runAudit(null);
  $("runPubBtn").onclick = runPublish;
  $("retestFromTrendBtn").onclick = () => runAudit("tasks");

  const copyReport = async () => {
    if (!state.lastAudit?.report_markdown) {
      toast("请先运行一次监测");
      return;
    }
    await navigator.clipboard.writeText(state.lastAudit.report_markdown);
    toast("完整 Markdown《GEO 诊断报告》已复制！");
  };
  $("copyGeoReport").onclick = copyReport;
  $("copyReportTabBtn").onclick = copyReport;

  applyPreset("coffee_real_2026");
  // Fast initial demo render so page opens full & vibrant immediately!
  const initLive = $("g-live").checked;
  $("g-live").checked = false;
  await runAudit(null);
  $("g-live").checked = initLive;
}

init();
