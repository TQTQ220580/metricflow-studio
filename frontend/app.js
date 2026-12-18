/* MetricFlow Studio · Full-Stack Frontend Application */
const state = {
  page: "workbench",
  workspace: "REES46 电商双月案例",
  tasks: [],
  docs: [],
  activeDocId: null,
  kbItems: [],
  kbCategory: "all",
  taskView: "kanban",
  loadedPages: new Set(),
};

const PAGE_TITLES = {
  workbench: "策略工作台",
  diagnose: "转化诊断台",
  structure: "留存与结构",
  growth: "人群与 A/B 实验",
  tasks: "任务看板与排期",
  docs: "报告与方案中心",
  knowledge: "口径与知识库",
  chatbi: "AI 问数助手 (ChatBI)",
  eval: "AI 评测与 Bad Case 看板",
};

const STATUS_META = {
  todo: { label: "待排查", color: "gray" },
  diagnosing: { label: "归因中", color: "amber" },
  experiment: { label: "实验中", color: "indigo" },
  done: { label: "已上线", color: "green" },
};

const PRIO_COLOR = { P0: "red", P1: "amber", P2: "indigo", P3: "gray" };

// -------------------- Utils --------------------
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString("en-US");
}

function showToast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => (el.hidden = true), 2600);
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "请求失败");
  }
  return res.json();
}

function renderSimpleMd(md) {
  const lines = String(md || "").split("\n");
  let html = "";
  let inCode = false;
  let inList = false;
  let inTable = false;

  const inline = (s) =>
    esc(s)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");

  for (const raw of lines) {
    if (raw.trim().startsWith("```")) {
      if (inCode) {
        html += "</code></pre>";
        inCode = false;
      } else {
        if (inList) { html += "</ul>"; inList = false; }
        html += "<pre><code>";
        inCode = true;
      }
      continue;
    }
    if (inCode) {
      html += esc(raw) + "\n";
      continue;
    }
    if (raw.trim().startsWith("|") && raw.trim().endsWith("|")) {
      if (raw.includes("---")) continue;
      const cells = raw.trim().slice(1, -1).split("|").map((c) => c.trim());
      if (!inTable) {
        html += '<div class="table-wrap"><table><thead><tr>' + cells.map((c) => `<th>${inline(c)}</th>`).join("") + "</tr></thead><tbody>";
        inTable = true;
      } else {
        html += "<tr>" + cells.map((c) => `<td>${inline(c)}</td>`).join("") + "</tr>";
      }
      continue;
    } else if (inTable) {
      html += "</tbody></table></div>";
      inTable = false;
    }

    if (raw.startsWith("# ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<h1>${inline(raw.slice(2))}</h1>`;
    } else if (raw.startsWith("## ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<h2>${inline(raw.slice(3))}</h2>`;
    } else if (raw.startsWith("> ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<blockquote>${inline(raw.slice(2))}</blockquote>`;
    } else if (/^[-*]\s+/.test(raw.trim()) || /^\d+\.\s+/.test(raw.trim())) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${inline(raw.trim().replace(/^([-*]|\d+\.)\s+/, ""))}</li>`;
    } else if (raw.trim() === "") {
      if (inList) { html += "</ul>"; inList = false; }
    } else {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<p style="margin:6px 0;color:var(--ink);">${inline(raw)}</p>`;
    }
  }
  if (inList) html += "</ul>";
  if (inTable) html += "</tbody></table></div>";
  if (inCode) html += "</code></pre>";
  return html;
}

// -------------------- Navigation --------------------
function goPage(page) {
  state.page = page;
  $$(".nav").forEach((b) => {
    if (b.dataset.page === page) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $$(".screen").forEach((s) => (s.hidden = s.id !== `page-${page}`));
  $("#crumb-title").textContent = PAGE_TITLES[page] || page;

  if (page === "workbench") loadWorkbench();
  if (page === "diagnose") loadDiagnostics();
  if (page === "structure") loadStructure();
  if (page === "growth") loadGrowth();
  if (page === "tasks") loadTasksPage();
  if (page === "docs") loadDocsPage();
  if (page === "knowledge") loadKnowledgePage();
  if (page === "chatbi") loadChatBIPage();
  if (page === "eval") loadEvalPage();
}

// -------------------- 1. Workbench --------------------
async function loadWorkbench() {
  const data = await api("/api/workbench/summary");
  state.tasks = data.tasks;
  const k = data.kpis;
  $("#nav-alert-badge").textContent = k.open_alerts;
  $("#nav-win-badge").textContent = k.anomaly_windows;
  $("#nav-task-badge").textContent = k.total_tasks;

  $("#wb-kpis").innerHTML = [
    { label: "11 月记录购买金额", val: `$${k.nov_amount}亿`, cls: "indigo", sub: `较 10 月 +${k.rev_growth_pct}%`, hl: true },
    { label: "排除空窗后加购转化率", val: `${k.clean_conv_pct}%`, cls: "green", sub: `原始 ${k.raw_conv_pct}% · 检出 ${k.anomaly_windows} 处空窗` },
    { label: "进行中排查与实验", val: `${k.active_tasks}`, cls: "", sub: `含 ${k.experiments_running} 项运行中 A/B 实验` },
    { label: "高分人群购买 Lift", val: `${k.top_lift}x`, cls: "green", sub: "LightGBM 测试集 AUC 0.784" },
  ]
    .map(
      (c) => `<div class="kpi-card ${c.hl ? "highlight" : ""}">
        <span class="kpi-label">${c.label}</span>
        <strong class="kpi-val ${c.cls}">${c.val}</strong>
        <span class="kpi-sub">${c.sub}</span>
      </div>`
    )
    .join("");

  const activeList = data.tasks.filter((t) => t.status !== "done").slice(0, 5);
  $("#wb-active-tasks").innerHTML = `<table><thead><tr><th>任务</th><th>阶段</th><th>优先级</th><th class="num">进度</th></tr></thead><tbody>${activeList
    .map(
      (t) => `<tr style="cursor:pointer;" onclick="openTaskDrawer(${t.id})">
        <td><strong>${esc(t.title)}</strong><div style="font-size:0.74rem;color:var(--muted);">${esc(t.code)} · ${esc(t.category)}</div></td>
        <td><span class="tag ${STATUS_META[t.status]?.color || "gray"}">${STATUS_META[t.status]?.label || t.status}</span></td>
        <td><span class="tag ${PRIO_COLOR[t.priority] || "gray"}">${esc(t.priority)}</span></td>
        <td class="num" style="font-weight:600;color:var(--indigo);">${t.progress}%</td>
      </tr>`
    )
    .join("")}</tbody></table>`;

  renderTodos($("#wb-todos"), data.todos);
  renderPriorityDonut($("#wb-priority-chart"), data.priority_dist);

  $("#wb-module-progress").innerHTML = data.module_progress
    .slice(0, 4)
    .map(
      (m) => `<div>
        <div style="display:flex;justify-content:space-between;font-size:0.8rem;margin-bottom:5px;">
          <span>${esc(m.name)}</span>
          <span style="color:var(--muted);">${m.pct}%</span>
        </div>
        <div class="prog-track"><div class="prog-fill ${m.pct >= 90 ? "green" : ""}" style="width:${m.pct}%"></div></div>
      </div>`
    )
    .join("");

  $("#wb-alerts").innerHTML = data.alerts
    .map((a) => {
      const sevCls = a.severity === "high" ? "red" : a.severity === "medium" ? "amber" : "indigo";
      return `<div class="feed-item">
        <div>
          <div style="display:flex;gap:8px;align-items:center;margin-bottom:4px;">
            <span class="tag ${sevCls}">${esc(a.source)}</span>
            <strong>${esc(a.title)}</strong>
          </div>
          <p style="font-size:0.81rem;">${esc(a.summary)}</p>
        </div>
        <div style="flex-shrink:0;">
          ${
            a.status === "converted"
              ? `<span class="tag green">已转排查单</span>`
              : `<button class="btn secondary sm" onclick="convertAlert(${a.id})">一键转为排查单</button>`
          }
        </div>
      </div>`;
    })
    .join("");
}

window.convertAlert = async function (alertId) {
  try {
    const res = await api(`/api/alerts/${alertId}/convert`, { method: "POST" });
    showToast(`已创建排查单 ${res.task.code} 并写入看板`);
    loadWorkbench();
  } catch (e) {
    showToast(e.message);
  }
};

function renderTodos(el, todos) {
  el.innerHTML = todos
    .map(
      (t) => `<div class="todo-item">
        <label class="todo-left ${t.done ? "done" : ""}" style="cursor:pointer;">
          <input type="checkbox" ${t.done ? "checked" : ""} onchange="toggleTodo(${t.id})">
          <span>${esc(t.title)}</span>
        </label>
        <div style="display:flex;gap:6px;align-items:center;">
          <span class="tag gray">${esc(t.tag)}</span>
          <small>${esc(t.due_time)}</small>
        </div>
      </div>`
    )
    .join("");
}

window.toggleTodo = async function (id) {
  await api(`/api/todos/${id}/toggle`, { method: "POST" });
  loadWorkbench();
};

function renderKanban(container, tasks, maxPerCol = 99) {
  const cols = ["todo", "diagnosing", "experiment", "done"];
  container.innerHTML = cols
    .map((st) => {
      const items = tasks.filter((t) => t.status === st);
      const shown = items.slice(0, maxPerCol);
      return `<div class="kanban-col">
        <div class="kanban-col-head">
          <span>${STATUS_META[st].label}</span>
          <span class="tag ${STATUS_META[st].color}">${items.length}</span>
        </div>
        ${
          shown.length
            ? shown
                .map(
                  (t) => `<div class="kanban-card" onclick="openTaskDrawer(${t.id})">
                    <div class="kanban-meta">
                      <span>${esc(t.code)}</span>
                      <span class="tag ${PRIO_COLOR[t.priority] || "gray"}">${esc(t.priority)}</span>
                    </div>
                    <div class="kanban-card-title">${esc(t.title)}</div>
                    <div class="prog-track"><div class="prog-fill ${t.progress >= 90 ? "green" : ""}" style="width:${t.progress}%"></div></div>
                    <div class="kanban-meta">
                      <span>${esc(t.category)}</span>
                      <span>${t.progress}% · ${esc(t.owner)}</span>
                    </div>
                  </div>`
                )
                .join("")
            : `<small style="text-align:center;padding:12px 0;">暂无任务</small>`
        }
      </div>`;
    })
    .join("");
}

function renderGantt(container, tasks) {
  if (!tasks.length) {
    container.innerHTML = "<small>暂无排期任务</small>";
    return;
  }
  const minTs = new Date("2026-12-01").getTime();
  const maxTs = new Date("2026-12-31").getTime();
  const span = maxTs - minTs;
  container.innerHTML = tasks
    .map((t) => {
      const s = Math.max(minTs, new Date(t.start_date || "2026-12-10").getTime());
      const e = Math.min(maxTs, Math.max(s + 86400000 * 3, new Date(t.end_date || "2026-12-25").getTime()));
      const left = ((s - minTs) / span) * 100;
      const width = Math.max(12, ((e - s) / span) * 100);
      return `<div class="gantt-row" style="cursor:pointer;" onclick="openTaskDrawer(${t.id})">
        <div style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
          <span class="tag ${PRIO_COLOR[t.priority] || "gray"}" style="margin-right:5px;">${esc(t.priority)}</span>
          <strong>${esc(t.title)}</strong>
        </div>
        <div class="gantt-track">
          <div class="gantt-bar" style="left:${left.toFixed(1)}%;width:${Math.min(100 - left, width).toFixed(1)}%;">${esc(t.start_date?.slice(5) || "")} – ${esc(t.end_date?.slice(5) || "")}</div>
        </div>
        <div style="text-align:right;font-weight:600;color:var(--indigo);">${t.progress}%</div>
      </div>`;
    })
    .join("");
}

function renderPriorityDonut(container, dist) {
  const entries = [
    { key: "P0", label: "P0 · 紧急", color: "#a53e46", val: dist.P0 || 0 },
    { key: "P1", label: "P1 · 高优", color: "#d4943a", val: dist.P1 || 0 },
    { key: "P2", label: "P2 · 中优", color: "#6246c9", val: dist.P2 || 0 },
    { key: "P3", label: "P3 · 低优", color: "#b6aec9", val: dist.P3 || 0 },
  ];
  const total = entries.reduce((a, b) => a + b.val, 0) || 1;
  const r = 46;
  const C = 2 * Math.PI * r;
  let offset = 0;
  const segs = entries
    .map((e) => {
      const len = (e.val / total) * C;
      const svg = `<circle cx="64" cy="64" r="${r}" fill="none" stroke="${e.color}" stroke-width="16" stroke-dasharray="${len} ${C}" stroke-dashoffset="${-offset}" transform="rotate(-90 64 64)"/>`;
      offset += len;
      return svg;
    })
    .join("");

  container.innerHTML = `<div style="display:flex;align-items:center;gap:24px;flex-wrap:wrap;">
    <svg width="128" height="128" viewBox="0 0 128 128">
      <circle cx="64" cy="64" r="${r}" fill="none" stroke="#f1f5f9" stroke-width="16"/>
      ${segs}
      <text x="64" y="61" text-anchor="middle" font-size="20" font-weight="700" fill="#0f172a">${total}</text>
      <text x="64" y="77" text-anchor="middle" font-size="11" fill="#64748b">总任务</text>
    </svg>
    <div style="flex:1;display:grid;gap:8px;min-width:160px;">
      ${entries
        .map(
          (e) => `<div style="display:flex;justify-content:space-between;align-items:center;font-size:0.82rem;">
            <span style="display:flex;align-items:center;gap:8px;"><i style="width:9px;height:9px;border-radius:99px;background:${e.color};display:inline-block;"></i>${e.label}</span>
            <span><strong>${e.val}</strong> <small>(${Math.round((e.val / total) * 100)}%)</small></span>
          </div>`
        )
        .join("")}
    </div>
  </div>`;
}

// -------------------- 2. Diagnostics --------------------
async function loadDiagnostics() {
  const start = $("#diag-start").value;
  const end = $("#diag-end").value;
  const excl = $("#diag-exclude").checked;
  const d = await api(`/api/diagnostics?start=${start}&end=${end}&exclude_anomaly=${excl}`);
  const s = d.summary;

  $("#diag-kpis").innerHTML = [
    { label: "有效加购会话", val: fmtNum(s.eff_carted), cls: "", sub: excl ? `已排除 ${fmtNum(s.excluded_carted)}` : "全量口径" },
    { label: "有序购买会话", val: fmtNum(s.eff_purchased), cls: "", sub: `11 月记录金额 $${(s.nov_amount / 1e8).toFixed(2)} 亿` },
    { label: excl ? "排除后转化率" : "原始加购转化率", val: `${s.eff_rate_pct}%`, cls: "indigo", sub: `原始 ${s.raw_rate_pct}%`, hl: true },
    { label: "较 10 月基期变化", val: `${s.delta_pp >= 0 ? "+" : ""}${s.delta_pp} pp`, cls: s.delta_pp < 0 ? "red" : "green", sub: `10 月基期 ${s.oct_rate_pct}%` },
  ]
    .map(
      (c) => `<div class="kpi-card ${c.hl ? "highlight" : ""}">
        <span class="kpi-label">${c.label}</span>
        <strong class="kpi-val ${c.cls}">${c.val}</strong>
        <span class="kpi-sub">${c.sub}</span>
      </div>`
    )
    .join("");

  $("#diag-scope-tag").textContent = excl ? "已排除 11/14–17" : "全量口径";
  $("#diag-headline").textContent = `检测到 ${d.windows.length} 段连续零购买窗口（最长 ${d.windows[0]?.hours || 37} 小时）`;
  $("#diag-subline").textContent = `排除 11/14–17 后加购转化由 ${s.raw_rate_pct}% 回升至 ${s.eff_rate_pct}%`;

  // Bridge Waterfall SVG
  const b = d.bridge;
  const bars = [
    { name: "10月基期", val: b.base_amount / 1e8, label: `$${(b.base_amount / 1e8).toFixed(2)}亿`, color: "#8c87a3", base: 0 },
    { name: "月活拉动", val: b.traffic_effect / 1e8, label: `+$${(b.traffic_effect / 1e4).toFixed(0)}万`, color: "#177565", base: b.base_amount / 1e8 },
    { name: "购买率贡献", val: b.conversion_effect / 1e8, label: `+$${(b.conversion_effect / 1e4).toFixed(0)}万`, color: "#6246c9", base: (b.base_amount + b.traffic_effect) / 1e8 },
    { name: "单客金额", val: b.spend_effect / 1e8, label: `$${(b.spend_effect / 1e4).toFixed(0)}万`, color: "#a53e46", base: (b.base_amount + b.traffic_effect + b.conversion_effect) / 1e8 },
    { name: "11月实际", val: b.comparison_amount / 1e8, label: `$${(b.comparison_amount / 1e8).toFixed(2)}亿`, color: "#39295a", base: 0 },
  ];
  const maxVal = 3.1;
  const W = 540, H = 200;
  const yOf = (v) => 170 - (v / maxVal) * 145;
  $("#diag-bridge-chart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;">
    ${[0, 1, 2, 3].map((t) => `<line x1="36" y1="${yOf(t)}" x2="${W - 10}" y2="${yOf(t)}" stroke="#e2e8f0" stroke-dasharray="3 3"/><text x="30" y="${yOf(t) + 4}" text-anchor="end" font-size="10" fill="#94a3b8">$${t}亿</text>`).join("")}
    ${bars
      .map((bar, i) => {
        const x = 58 + i * 96;
        const y1 = yOf(Math.max(bar.base, bar.base + bar.val));
        const y2 = yOf(Math.min(bar.base, bar.base + bar.val));
        const h = Math.max(8, y2 - y1);
        return `<rect x="${x}" y="${y1}" width="54" height="${h}" rx="6" fill="${bar.color}"/>
          <text x="${x + 27}" y="${y1 - 6}" text-anchor="middle" font-size="11" font-weight="600" fill="${bar.color}">${bar.label}</text>
          <text x="${x + 27}" y="190" text-anchor="middle" font-size="11" fill="#475569">${bar.name}</text>`;
      })
      .join("")}
  </svg>`;

  // Funnel
  const lost = Math.max(0, s.eff_carted - s.eff_purchased);
  const lostPct = s.eff_carted ? ((lost / s.eff_carted) * 100).toFixed(2) : "0.00";
  $("#diag-funnel").innerHTML = [
    { label: "有效加购会话", num: fmtNum(s.eff_carted), pct: 100, color: "#6246c9" },
    { label: "有序购买会话", num: fmtNum(s.eff_purchased), pct: s.eff_rate_pct, color: "#177565" },
    { label: "加购未购流失", num: fmtNum(lost), pct: Number(lostPct), color: "#d4943a" },
  ]
    .map(
      (f) => `<div style="margin-bottom:16px;">
        <div style="display:flex;justify-content:space-between;font-size:0.83rem;margin-bottom:6px;">
          <strong>${f.label}</strong>
          <span>${f.num} <small>(${f.pct}%)</small></span>
        </div>
        <div class="prog-track" style="height:12px;"><div class="prog-fill" style="width:${f.pct}%;background:${f.color};"></div></div>
      </div>`
    )
    .join("");

  // Hourly Heatmap
  const byDay = {};
  for (const r of d.hourly_focus) {
    const day = r.hour_utc.slice(5, 10);
    const hr = Number(r.hour_utc.slice(11, 13));
    if (!byDay[day]) byDay[day] = Array(24).fill(null);
    byDay[day][hr] = r;
  }
  $("#diag-heatmap").innerHTML = Object.entries(byDay)
    .map(([day, hrs]) => {
      const cells = hrs
        .map((r, h) => {
          if (!r) return `<div class="hm-cell"></div>`;
          const rate = r.cart_events > 0 ? r.purchase_events / r.cart_events : 0;
          const cls = r.cart_events > 0 && r.purchase_events === 0 ? "zero" : rate > 0.55 ? "high" : rate > 0.35 ? "mid" : "low";
          return `<div class="hm-cell ${cls}" title="${day} ${String(h).padStart(2, "0")}:00 UTC | 加购 ${fmtNum(r.cart_events)} | 购买 ${fmtNum(r.purchase_events)}"></div>`;
        })
        .join("");
      return `<div class="hm-row"><span class="hm-label">${day}</span>${cells}</div>`;
    })
    .join("");

  // Windows
  $("#diag-win-count").textContent = `${d.windows.length} 处`;
  $("#diag-windows").innerHTML = d.windows
    .map(
      (w, idx) => `<div class="feed-item">
        <div>
          <div style="display:flex;gap:8px;align-items:center;margin-bottom:4px;">
            <span class="tag amber">${idx === 0 ? "主窗口" : "次窗口"}</span>
            <strong>连续 ${w.hours} 小时零购买</strong>
          </div>
          <small>${w.start.slice(5, 16).replace("T", " ")} — ${w.end.slice(5, 16).replace("T", " ")} UTC</small>
          <p style="font-size:0.79rem;margin-top:3px;">窗口内加购事件 ${fmtNum(w.cart_events)} 次 · 购买事件 0 次</p>
        </div>
      </div>`
    )
    .join("");
}

// -------------------- 3. Structure --------------------
async function loadStructure() {
  const month = $("#struct-month").value;
  const q = $("#struct-search").value;
  const d = await api(`/api/structure?month=${encodeURIComponent(month)}&search=${encodeURIComponent(q)}`);

  $("#ret-kpis").innerHTML = d.retention_summary
    .map(
      (r) => `<div class="kpi-card">
        <span class="kpi-label">D${r.day_n} 加权留存率 (observable=TRUE)</span>
        <strong class="kpi-val indigo">${r.rate_pct}%</strong>
        <span class="kpi-sub">留存 ${fmtNum(r.retained_users)} / 队列 ${fmtNum(r.cohort_users)}</span>
      </div>`
    )
    .join("");

  const d1 = d.retention_series.filter((x) => x.day_n === 1);
  const d7 = d.retention_series.filter((x) => x.day_n === 7);
  const maxR = Math.max(...d1.map((x) => x.rate_pct), 25);
  const poly = (arr, color) => {
    if (!arr.length) return "";
    const pts = arr
      .map((p, i) => `${(36 + (i / Math.max(arr.length - 1, 1)) * 680).toFixed(1)},${(155 - (p.rate_pct / maxR) * 130).toFixed(1)}`)
      .join(" ");
    return `<polyline fill="none" stroke="${color}" stroke-width="2.4" points="${pts}"/>`;
  };
  $("#ret-chart").innerHTML = `<svg viewBox="0 0 740 175" style="width:100%;height:auto;">
    <line x1="36" y1="155" x2="720" y2="155" stroke="#e2e8f0"/>
    ${poly(d1, "#6246c9")}
    ${poly(d7, "#177565")}
    <text x="40" y="18" font-size="11" fill="#6246c9" font-weight="600">● D1 次日留存</text>
    <text x="140" y="18" font-size="11" fill="#177565" font-weight="600">● D7 七日留存</text>
  </svg>`;

  const renderTbl = (rows, keyName, keyLabel) =>
    `<table><thead><tr><th>${keyLabel}</th><th class="num">加购</th><th class="num">购买</th><th class="num">记录金额 ($)</th><th class="num">加购转化率</th></tr></thead><tbody>` +
    rows
      .map(
        (r) => `<tr><td><strong>${esc(r[keyName])}</strong></td><td class="num">${fmtNum(r.carts)}</td><td class="num">${fmtNum(r.purchases)}</td><td class="num">$${fmtNum(Math.round(r.amount))}</td><td class="num"><span class="tag indigo">${r.cart_to_buy_pct ?? 0}%</span></td></tr>`
      )
      .join("") +
    "</tbody></table>";

  $("#struct-cats").innerHTML = renderTbl(d.top_categories, "category", "品类");
  $("#struct-brands").innerHTML = renderTbl(d.top_brands, "brand", "品牌");
}

// -------------------- 4. Growth & A/B Lab --------------------
async function loadGrowth() {
  if (!state.loadedPages.has("growth")) {
    const d = await api("/api/growth");
    $("#growth-segments").innerHTML = `<table><thead><tr><th>运营分层</th><th class="num">簇</th><th class="num">买家数</th><th class="num">中位距今天数</th><th class="num">中位金额 ($)</th></tr></thead><tbody>${d.segments
      .map(
        (s) => `<tr><td><strong>${esc(s.segment)}</strong></td><td class="num">C${s.cluster}</td><td class="num">${fmtNum(s.users)}</td><td class="num">${s.median_recency_days}d</td><td class="num">$${Number(s.median_amount).toFixed(1)}</td></tr>`
      )
      .join("")}</tbody></table>`;

    const maxShap = Math.max(...d.shap.map((x) => x.mean_abs_shap), 0.1);
    $("#growth-shap").innerHTML = d.shap
      .slice(0, 8)
      .map(
        (s) => `<div>
          <div style="display:flex;justify-content:space-between;font-size:0.8rem;margin-bottom:4px;">
            <code>${esc(s.feature)}</code>
            <span>|SHAP| = <strong>${Number(s.mean_abs_shap).toFixed(4)}</strong></span>
          </div>
          <div class="prog-track"><div class="prog-fill" style="width:${Math.round((s.mean_abs_shap / maxShap) * 100)}%"></div></div>
        </div>`
      )
      .join("");

    state.loadedPages.add("growth");
    calcSampleSize();
    calcSignificance();
  }
}

async function calcSampleSize() {
  try {
    const res = await api("/api/ab/sample-size", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        baseline_rate: Number($("#ab-base").value),
        mde: Number($("#ab-mde").value),
        alpha: Number($("#ab-alpha").value),
        power: Number($("#ab-power").value),
        daily_traffic: Number($("#ab-traffic").value),
      }),
    });
    $("#ab-sample-out").innerHTML = `<div class="grid-3">
      <div><small>每组最小样本量</small><div style="font-size:1.3rem;font-weight:700;color:var(--indigo);">${fmtNum(res.n_per_group)}</div></div>
      <div><small>实验总样本量 (1:1)</small><div style="font-size:1.3rem;font-weight:700;">${fmtNum(res.total_sample)}</div></div>
      <div><small>预计所需天数</small><div style="font-size:1.3rem;font-weight:700;color:var(--teal);">${res.estimated_days} 天</div></div>
    </div><small style="display:block;margin-top:8px;">目标转化率 ${(res.target_rate * 100).toFixed(2)}%（相对提升 +${res.relative_lift_pct}%）</small>`;
  } catch (e) {
    showToast(e.message);
  }
}

async function calcSignificance() {
  try {
    const res = await api("/api/ab/significance", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ctrl_n: Number($("#sig-cn").value),
        ctrl_conv: Number($("#sig-cc").value),
        treat_n: Number($("#sig-tn").value),
        treat_conv: Number($("#sig-tc").value),
      }),
    });
    $("#ab-sig-out").innerHTML = `<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
      <span class="tag ${res.significant ? "green" : "amber"}">${res.significant ? "统计显著 (p < 0.05)" : "暂不显著"}</span>
      <span class="tag ${res.srm_ok ? "green" : "red"}">${res.srm_ok ? "SRM 分流正常" : "SRM 分流异常！"} (p=${res.srm_p_value})</span>
    </div>
    <div style="font-size:0.83rem;display:grid;gap:4px;">
      <div>对照组 <strong>${res.ctrl_rate_pct}%</strong> vs 实验组 <strong>${res.treat_rate_pct}%</strong>（绝对提升 <strong>${res.abs_diff_pp >= 0 ? "+" : ""}${res.abs_diff_pp}pp</strong>，相对 <strong>${res.rel_lift_pct >= 0 ? "+" : ""}${res.rel_lift_pct}%</strong>）</div>
      <div>双侧 Z = <code>${res.z_score}</code> · p-value = <code>${res.p_value}</code> · 95% CI = <code>[${res.ci_95_pp[0]}pp, ${res.ci_95_pp[1]}pp]</code></div>
    </div>`;
  } catch (e) {
    showToast(e.message);
  }
}

// -------------------- 5. Tasks Page & Slide-over Drawer --------------------
async function loadTasksPage() {
  state.tasks = await api("/api/tasks");
  $("#nav-task-badge").textContent = state.tasks.length;
  renderTasksView();
}

function renderTasksView() {
  const kw = ($("#task-search").value || "").trim().toLowerCase();
  const filtered = state.tasks.filter(
    (t) => !kw || t.title.toLowerCase().includes(kw) || t.code.toLowerCase().includes(kw) || t.category.toLowerCase().includes(kw)
  );
  $("#tasks-kanban-wrap").hidden = state.taskView !== "kanban";
  $("#tasks-list-wrap").hidden = state.taskView !== "list";
  $("#tasks-gantt-wrap").hidden = state.taskView !== "gantt";

  if (state.taskView === "kanban") {
    renderKanban($("#tasks-kanban-wrap"), filtered, 99);
  } else if (state.taskView === "list") {
    $("#tasks-list-wrap").innerHTML = `<table><thead><tr><th>编号</th><th>任务标题</th><th>类型</th><th>优先级</th><th>阶段</th><th>进度</th><th>截止</th></tr></thead><tbody>${filtered
      .map(
        (t) => `<tr style="cursor:pointer;" onclick="openTaskDrawer(${t.id})">
          <td><code>${esc(t.code)}</code></td>
          <td><strong>${esc(t.title)}</strong></td>
          <td>${esc(t.category)}</td>
          <td><span class="tag ${PRIO_COLOR[t.priority] || "gray"}">${esc(t.priority)}</span></td>
          <td><span class="tag ${STATUS_META[t.status]?.color || "gray"}">${STATUS_META[t.status]?.label || t.status}</span></td>
          <td>${t.progress}%</td>
          <td>${esc(t.end_date)}</td>
        </tr>`
      )
      .join("")}</tbody></table>`;
  } else {
    renderGantt($("#tasks-gantt-wrap"), filtered);
  }
}

window.openTaskDrawer = function (taskId) {
  const t = state.tasks.find((x) => x.id === taskId);
  if (!t) return;
  $("#drawer-tag").textContent = `${t.code} · ${t.category}`;
  $("#drawer-title").textContent = t.title;
  $("#drawer-body").innerHTML = `
    <div class="grid-2">
      <div><label class="field-label">当前阶段</label>
        <select id="dr-status" class="select">
          <option value="todo" ${t.status === "todo" ? "selected" : ""}>待排查</option>
          <option value="diagnosing" ${t.status === "diagnosing" ? "selected" : ""}>归因中</option>
          <option value="experiment" ${t.status === "experiment" ? "selected" : ""}>实验中</option>
          <option value="done" ${t.status === "done" ? "selected" : ""}>已上线</option>
        </select>
      </div>
      <div><label class="field-label">优先级</label>
        <select id="dr-prio" class="select">
          ${["P0", "P1", "P2", "P3"].map((p) => `<option value="${p}" ${t.priority === p ? "selected" : ""}>${p}</option>`).join("")}
        </select>
      </div>
    </div>
    <div><label class="field-label">完成进度 (<span id="dr-prog-val">${t.progress}</span>%)</label>
      <input id="dr-prog" type="range" min="0" max="100" step="5" value="${t.progress}" style="width:100%;" oninput="$('#dr-prog-val').textContent=this.value">
    </div>
    <div><label class="field-label">关联指标口径</label><input id="dr-metric" class="input" value="${esc(t.linked_metric)}"></div>
    <div><label class="field-label">详细描述与排查记录</label><textarea id="dr-desc" class="textarea" style="min-height:140px;">${esc(t.description)}</textarea></div>
    <small>负责人：${esc(t.owner)} · 创建于 ${esc(t.created_at)}</small>
  `;
  $("#drawer-foot").innerHTML = `
    <button class="btn danger sm" onclick="deleteTask(${t.id})">删除任务</button>
    <div style="display:flex;gap:8px;">
      <button class="btn secondary sm" onclick="closeDrawer()">取消</button>
      <button class="btn primary sm" onclick="saveTaskDrawer(${t.id})">保存更新</button>
    </div>
  `;
  $("#drawer-backdrop").hidden = false;
};

window.saveTaskDrawer = async function (taskId) {
  await api(`/api/tasks/${taskId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      status: $("#dr-status").value,
      priority: $("#dr-prio").value,
      progress: Number($("#dr-prog").value),
      linked_metric: $("#dr-metric").value,
      description: $("#dr-desc").value,
    }),
  });
  closeDrawer();
  showToast("任务已更新并保存到 SQLite");
  if (state.page === "tasks") loadTasksPage();
  else loadWorkbench();
};

window.deleteTask = async function (taskId) {
  await api(`/api/tasks/${taskId}`, { method: "DELETE" });
  closeDrawer();
  showToast("任务已删除");
  if (state.page === "tasks") loadTasksPage();
  else loadWorkbench();
};

window.closeDrawer = function () {
  $("#drawer-backdrop").hidden = true;
};

// -------------------- 6. Docs Center --------------------
async function loadDocsPage() {
  state.docs = await api("/api/docs");
  if (!state.activeDocId && state.docs.length) state.activeDocId = state.docs[0].id;
  renderDocsList();
  renderActiveDoc();
}

function renderDocsList() {
  const stLabel = { draft: "草稿", review: "评审中", approved: "已定稿" };
  $("#doc-list").innerHTML = state.docs
    .map(
      (d) => `<button class="doc-item ${d.id === state.activeDocId ? "active" : ""}" onclick="selectDoc(${d.id})">
        <strong style="font-size:0.84rem;">${esc(d.title)}</strong>
        <div style="display:flex;justify-content:space-between;font-size:0.73rem;color:var(--muted);">
          <span>${esc(d.category)} · ${stLabel[d.status] || d.status}</span>
          <span>${esc(d.updated_at.slice(5, 16))}</span>
        </div>
      </button>`
    )
    .join("");
}

window.selectDoc = function (id) {
  state.activeDocId = id;
  $("#doc-editor-wrap").hidden = true;
  $("#doc-preview").hidden = false;
  renderDocsList();
  renderActiveDoc();
};

function renderActiveDoc() {
  const doc = state.docs.find((d) => d.id === state.activeDocId);
  if (!doc) return;
  $("#doc-view-title").textContent = doc.title;
  $("#doc-view-meta").textContent = `${doc.category} · 负责人：${doc.owner} · 更新于 ${doc.updated_at}`;
  $("#doc-status-sel").value = doc.status;
  $("#doc-preview").innerHTML = renderSimpleMd(doc.content_md);
  $("#doc-editor").value = doc.content_md;
}

// -------------------- 7. Knowledge Base --------------------
async function loadKnowledgePage() {
  const d = await api("/api/knowledge");
  state.kbItems = d.items;
  const cats = [
    { key: "all", label: "全部知识", count: d.counts.all },
    { key: "业务口径", label: "业务口径（防幻觉）", count: d.counts["业务口径"] },
    { key: "数仓表结构", label: "DuckDB 表字典", count: d.counts["数仓表结构"] },
    { key: "分析 SOP", label: "分析与实验 SOP", count: d.counts["分析 SOP"] },
  ];
  $("#kb-filters").innerHTML = cats
    .map(
      (c) => `<button class="doc-item ${state.kbCategory === c.key ? "active" : ""}" onclick="setKbCat('${c.key}')">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong style="font-size:0.83rem;">${c.label}</strong>
          <span class="tag gray">${c.count}</span>
        </div>
      </button>`
    )
    .join("");
  renderKbList();
}

window.setKbCat = function (cat) {
  state.kbCategory = cat;
  loadKnowledgePage();
};

function renderKbList() {
  const kw = ($("#kb-search").value || "").trim().toLowerCase();
  const rows = state.kbItems.filter((i) => {
    const catOk = state.kbCategory === "all" || i.type === state.kbCategory;
    const kwOk = !kw || i.title.toLowerCase().includes(kw) || i.summary.toLowerCase().includes(kw) || i.detail.toLowerCase().includes(kw);
    return catOk && kwOk;
  });
  $("#kb-list").innerHTML = `<table><thead><tr><th>名称</th><th>分类</th><th>摘要</th><th>标签</th></tr></thead><tbody>${rows
    .map(
      (i) => `<tr style="cursor:pointer;" onclick="openKbDrawer('${i.id}')">
        <td><strong>${esc(i.title)}</strong></td>
        <td><span class="tag indigo">${esc(i.type)}</span></td>
        <td style="color:var(--muted);">${esc(i.summary.slice(0, 68))}</td>
        <td>${(i.tags || []).slice(0, 2).map((t) => `<span class="tag gray" style="margin-right:4px;">${esc(t)}</span>`).join("")}</td>
      </tr>`
    )
    .join("")}</tbody></table>`;
}

window.openKbDrawer = function (id) {
  const item = state.kbItems.find((x) => x.id === id);
  if (!item) return;
  $("#drawer-tag").textContent = item.type;
  $("#drawer-title").textContent = item.title;
  $("#drawer-body").innerHTML = `<div class="doc-preview">${renderSimpleMd(item.detail)}</div>`;
  $("#drawer-foot").innerHTML = `<small>更新于 ${item.updated_at}</small><button class="btn primary sm" onclick="closeDrawer()">关闭</button>`;
  $("#drawer-backdrop").hidden = false;
};

// -------------------- 8. ChatBI --------------------
async function loadChatBIPage() {
  if (state.loadedPages.has("chatbi")) return;
  const st = await api("/api/chatbi/status");
  $("#chatbi-mode-tag").textContent = st.env_key_configured ? "LLM 实时模式已就绪" : "离线语义 + 真实 DuckDB";
  $("#chatbi-presets").innerHTML = st.presets
    .map(
      (p, idx) => `<button class="doc-item" type="button" onclick="askPreset(${idx})">
        <span class="tag indigo" style="width:fit-content;">${esc(p.tag)}</span>
        <span style="font-size:0.8rem;color:var(--ink);">${esc(p.question)}</span>
      </button>`
    )
    .join("");
  state._presets = st.presets;
  state.loadedPages.add("chatbi");
}

window.askPreset = function (idx) {
  const q = state._presets[idx].question;
  $("#chatbi-input").value = q;
  submitChatBI(q);
};

async function submitChatBI(question) {
  const box = $("#chat-messages");
  box.insertAdjacentHTML("beforeend", `<div class="msg user"><strong>你：</strong>${esc(question)}</div>`);
  box.scrollTop = box.scrollHeight;
  $("#chatbi-send").disabled = true;

  try {
    const res = await api("/api/chatbi/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        version: $("#chatbi-version").value,
        api_key: $("#chatbi-apikey").value.trim() || null,
      }),
    });

    const modeTags = {
      llm_live: "DeepSeek Live",
      direct_sql: "直接 SQL 沙箱",
      jdsearch_case: "京东 JDsearch · 真实 DuckDB",
    };
    const modeTag = modeTags[res.mode] || "离线语义 · 真实 DuckDB";
    const tblHtml =
      res.ok && res.columns.length
        ? `<div class="table-wrap" style="margin-top:8px;"><table><thead><tr>${res.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${res.rows
            .slice(0, 15)
            .map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`)
            .join("")}</tbody></table></div>`
        : `<p style="color:var(--red);">${esc(res.error || "无返回结果")}</p>`;

    const ctxBadges = [
      ...(res.retrieved_tables || []).map((t) => `<span class="tag gray">表:${esc(t)}</span>`),
      ...(res.retrieved_metrics || []).map((m) => `<span class="tag green">口径:${esc(m)}</span>`),
    ].join("");

    box.insertAdjacentHTML(
      "beforeend",
      `<div class="msg">
        <div class="msg-meta">
          <span class="tag indigo">${modeTag} · ${esc(res.version)}</span>
          <span>耗时 ${res.latency_ms} ms</span>
          <span>返回 ${res.row_count} 行</span>
          ${res.cost_cny ? `<span>费用 ¥${res.cost_cny}</span>` : ""}
        </div>
        ${ctxBadges ? `<div style="display:flex;gap:5px;flex-wrap:wrap;margin-bottom:8px;">${ctxBadges}</div>` : ""}
        <p style="color:var(--ink);margin-bottom:6px;">${esc(res.insight)}</p>
        <pre><code>${esc(res.sql)}</code></pre>
        ${tblHtml}
      </div>`
    );
  } catch (e) {
    box.insertAdjacentHTML("beforeend", `<div class="msg" style="border-color:#fecdd3;color:var(--red);">查询出错：${esc(e.message)}</div>`);
  } finally {
    $("#chatbi-send").disabled = false;
    box.scrollTop = box.scrollHeight;
  }
}

// -------------------- 9. AI Eval & Bad Case Dashboard --------------------
const TIER_LABELS = {
  L1_single_table: "L1 单表聚合",
  L2_multi_table: "L2 多表环比",
  L3_metric_pitfall: "L3 口径陷阱",
  L4_diagnosis_attribution: "L4 异动归因",
};

const BAD_CASE_LABELS = {
  empty_result_filter_error: "空结果过滤错误",
  aggregation_or_value_mismatch: "聚合/粒度数值偏差",
  metric_definition_error: "指标口径定义错误",
  filter_or_grain_mismatch: "条件/时间粒度偏差",
  schema_hallucination: "Schema 字段幻觉",
};

async function loadEvalPage() {
  if (!state.loadedPages.has("eval")) {
    const d = await api("/api/eval/summary");
    const v0 = d.summary.V0;
    const v1 = d.summary.V1;
    const v2 = d.summary.V2;
    const gain = (v2.exec_accuracy_pct - v0.exec_accuracy_pct).toFixed(2);

    $("#eval-model-tag").textContent = `${d.model} · 120 题全量实测`;
    $("#eval-kpis").innerHTML = [
      { label: "V2 最终结果准确率 (EX)", val: `${v2.exec_accuracy_pct}%`, cls: "indigo", sub: `SQL 执行成功率 ${v2.exec_success_pct}%`, hl: true },
      { label: "较 V0 基线净提升", val: `+${gain} pp`, cls: "green", sub: `V0 基线 ${v0.exec_accuracy_pct}% → V1 ${v1.exec_accuracy_pct}%` },
      { label: "V2 单次平均延迟", val: `${Math.round(v2.avg_latency_ms)} ms`, cls: "", sub: `Prompt 均值 ${Math.round(v2.avg_prompt_tokens)} tokens` },
      { label: "120 题全量推理成本", val: `¥${v2.total_cost_cny.toFixed(2)}`, cls: "green", sub: `单次查询仅约 ¥${(v2.total_cost_cny / 120).toFixed(4)}` },
    ]
      .map(
        (c) => `<div class="kpi-card ${c.hl ? "highlight" : ""}">
          <span class="kpi-label">${c.label}</span>
          <strong class="kpi-val ${c.cls}">${c.val}</strong>
          <span class="kpi-sub">${c.sub}</span>
        </div>`
      )
      .join("");

    const tiers = Object.keys(TIER_LABELS);
    $("#eval-tier-table").innerHTML = `<table><thead><tr><th>难度层级</th><th class="num">V0 基线</th><th class="num">V1 语义增强</th><th class="num">V2 闭环优化</th><th class="num">净提升</th></tr></thead><tbody>${tiers
      .map((t) => {
        const a0 = v0.tier_accuracy_pct[t] || 0;
        const a1 = v1.tier_accuracy_pct[t] || 0;
        const a2 = v2.tier_accuracy_pct[t] || 0;
        const diff = (a2 - a0).toFixed(1);
        return `<tr>
          <td><strong>${TIER_LABELS[t]}</strong></td>
          <td class="num">${a0}%</td>
          <td class="num">${a1}%</td>
          <td class="num"><span class="tag indigo">${a2}%</span></td>
          <td class="num" style="color:var(--teal);font-weight:700;">+${diff}pp</td>
        </tr>`;
      })
      .join("")}</tbody></table>`;

    const allBcKeys = Object.keys(BAD_CASE_LABELS);
    $("#eval-badcases").innerHTML = allBcKeys
      .map((k) => {
        const c0 = (v0.bad_cases && v0.bad_cases[k]) || 0;
        const c2 = (v2.bad_cases && v2.bad_cases[k]) || 0;
        const maxC = 28;
        return `<div>
          <div style="display:flex;justify-content:space-between;font-size:0.81rem;margin-bottom:4px;">
            <span><strong>${BAD_CASE_LABELS[k]}</strong></span>
            <span>V0: <strong style="color:var(--red);">${c0}</strong> → V2: <strong style="color:var(--teal);">${c2}</strong></span>
          </div>
          <div style="display:grid;gap:4px;">
            <div class="prog-track"><div class="prog-fill" style="width:${Math.round((c0 / maxC) * 100)}%;background:#a53e46;"></div></div>
            <div class="prog-track"><div class="prog-fill green" style="width:${Math.round((c2 / maxC) * 100)}%;"></div></div>
          </div>
        </div>`;
      })
      .join("");

    state.loadedPages.add("eval");
  }
  loadEvalCases();
}

async function loadEvalCases() {
  const tier = $("#eval-tier-sel").value;
  const status = $("#eval-status-sel").value;
  const q = $("#eval-search").value;
  const d = await api(`/api/eval/cases?tier=${encodeURIComponent(tier)}&status=${encodeURIComponent(status)}&search=${encodeURIComponent(q)}`);
  state._evalCases = d.cases;
  $("#eval-cases-table").innerHTML = `<table><thead><tr><th>题号</th><th>难度层</th><th>业务问题</th><th>V0</th><th>V1</th><th>V2</th><th>V2 归因标签</th></tr></thead><tbody>${d.cases
    .map(
      (c) => `<tr style="cursor:pointer;" onclick="openEvalCaseDrawer('${c.id}')">
        <td><code>${esc(c.id)}</code></td>
        <td><span class="tag gray">${TIER_LABELS[c.tier] || esc(c.tier)}</span></td>
        <td><strong>${esc(c.question)}</strong></td>
        <td><span class="tag ${c.v0_pass ? "green" : "red"}">${c.v0_pass ? "通过" : "失败"}</span></td>
        <td><span class="tag ${c.v1_pass ? "green" : "red"}">${c.v1_pass ? "通过" : "失败"}</span></td>
        <td><span class="tag ${c.v2_pass ? "green" : "red"}">${c.v2_pass ? "通过" : "失败"}</span></td>
        <td>${c.v2_bad_case ? `<span class="tag amber">${BAD_CASE_LABELS[c.v2_bad_case] || esc(c.v2_bad_case)}</span>` : `<span class="tag green">精准匹配</span>`}</td>
      </tr>`
    )
    .join("")}</tbody></table>`;
}

window.openEvalCaseDrawer = function (qid) {
  const c = (state._evalCases || []).find((x) => x.id === qid);
  if (!c) return;
  $("#drawer-tag").textContent = `${c.id} · ${TIER_LABELS[c.tier] || c.tier}`;
  $("#drawer-title").textContent = c.question;
  $("#drawer-body").innerHTML = `
    <div style="display:flex;gap:8px;flex-wrap:wrap;">
      <span class="tag ${c.v0_pass ? "green" : "red"}">V0: ${c.v0_pass ? "通过" : BAD_CASE_LABELS[c.v0_bad_case] || "失败"}</span>
      <span class="tag ${c.v2_pass ? "green" : "red"}">V2: ${c.v2_pass ? "通过" : BAD_CASE_LABELS[c.v2_bad_case] || "失败"}</span>
      <span class="tag gray">耗时 ${Math.round(c.v2_latency_ms)} ms</span>
    </div>
    <div><label class="field-label">标准答案 Gold SQL</label><pre><code>${esc(c.gold_sql)}</code></pre></div>
    <div><label class="field-label">V0 基线生成 SQL</label><pre><code>${esc(c.v0_sql)}</code></pre></div>
    <div><label class="field-label">V2 语义增强 + 自修复 SQL</label><pre><code>${esc(c.v2_sql)}</code></pre></div>
  `;
  $("#drawer-foot").innerHTML = `<small>来自 120 题分层基准测试集实测记录</small><button class="btn primary sm" onclick="closeDrawer()">关闭</button>`;
  $("#drawer-backdrop").hidden = false;
};

// -------------------- Event Bindings --------------------
document.addEventListener("DOMContentLoaded", () => {
  $$(".nav").forEach((b) => b.addEventListener("click", () => goPage(b.dataset.page)));
  $$("[data-goto]").forEach((b) => b.addEventListener("click", () => goPage(b.dataset.goto)));

  $("#ws-select").addEventListener("change", (e) => {
    state.workspace = e.target.value;
    $("#crumb-ws").textContent = state.workspace;
    showToast(`已切换工作区：${state.workspace}`);
  });

  // Modals & Drawer
  const openModal = (id) => ($(`#${id}`).hidden = false);
  const closeModal = (id) => ($(`#${id}`).hidden = true);
  $$("[data-close-modal]").forEach((b) => b.addEventListener("click", () => closeModal(b.dataset.closeModal)));
  $("#btn-open-new-task").addEventListener("click", () => openModal("modal-task"));
  $("#hero-new-task").addEventListener("click", () => openModal("modal-task"));
  $("#tasks-new-btn").addEventListener("click", () => openModal("modal-task"));
  $("#btn-open-csv").addEventListener("click", () => openModal("modal-csv"));
  $("#drawer-close").addEventListener("click", closeDrawer);
  $("#drawer-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "drawer-backdrop") closeDrawer();
  });

  // Create Task
  $("#form-new-task").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const body = Object.fromEntries(fd.entries());
    body.workspace = state.workspace;
    const created = await api("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    e.target.reset();
    closeModal("modal-task");
    showToast(`已新建任务 ${created.code}`);
    if (state.page === "tasks") loadTasksPage();
    else loadWorkbench();
  });

  // Upload CSV
  $("#csv-upload-btn").addEventListener("click", async () => {
    const file = $("#csv-file-input").files[0];
    if (!file) return showToast("请先选择一个 CSV 文件");
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api("/api/diagnostics/upload-csv", { method: "POST", body: fd });
      const out = $("#csv-result");
      out.hidden = false;
      out.innerHTML = `<strong>${esc(res.filename)}</strong>（共 ${res.row_count} 天）<br>
        原始转化率：<strong>${res.raw_rate_pct}%</strong> → 排除异常日后：<strong>${res.clean_rate_pct}%</strong><br>
        自动检出低转化异常日：<code>${res.detected_anomaly_days.join(", ") || "无"}</code>`;
      showToast("CSV 后端重算完成");
    } catch (e) {
      showToast(e.message);
    }
  });

  // Diagnostics controls
  $$("[data-preset]").forEach((b) =>
    b.addEventListener("click", () => {
      $$("[data-preset]").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      const p = b.dataset.preset;
      if (p === "nov") { $("#diag-start").value = "2019-11-01"; $("#diag-end").value = "2019-11-30"; }
      if (p === "anomaly") { $("#diag-start").value = "2019-11-12"; $("#diag-end").value = "2019-11-18"; }
      if (p === "oct") { $("#diag-start").value = "2019-10-01"; $("#diag-end").value = "2019-10-31"; }
      if (p === "all") { $("#diag-start").value = "2019-10-01"; $("#diag-end").value = "2019-11-30"; }
      loadDiagnostics();
    })
  );
  $("#diag-apply").addEventListener("click", loadDiagnostics);
  $("#diag-exclude").addEventListener("change", loadDiagnostics);
  $("#diag-to-task").addEventListener("click", () => openModal("modal-task"));

  // Structure controls
  $("#struct-filter-btn").addEventListener("click", loadStructure);
  $("#struct-month").addEventListener("change", loadStructure);

  // Growth A/B controls
  $("#ab-calc-sample").addEventListener("click", calcSampleSize);
  $("#ab-calc-sig").addEventListener("click", calcSignificance);

  // Tasks view switch
  $$("[data-task-view]").forEach((b) =>
    b.addEventListener("click", () => {
      $$("[data-task-view]").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.taskView = b.dataset.taskView;
      renderTasksView();
    })
  );
  $("#task-search").addEventListener("input", renderTasksView);

  // Docs controls
  const genLiveDoc = async () => {
    const doc = await api("/api/docs/generate-diagnostic", { method: "POST" });
    state.activeDocId = doc.id;
    showToast("已基于最新 DuckDB 数据生成诊断快报");
    goPage("docs");
  };
  $("#btn-gen-report").addEventListener("click", genLiveDoc);
  $("#doc-gen-live-btn").addEventListener("click", genLiveDoc);
  $("#doc-new-btn").addEventListener("click", async () => {
    const title = prompt("请输入新文档标题：", "《新分析复盘 / 实验方案》");
    if (!title) return;
    const doc = await api("/api/docs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, category: "策略方案", status: "draft", content_md: `# ${title}\n\n## 1. 背景与目标\n\n## 2. 数据诊断结论\n` }),
    });
    state.activeDocId = doc.id;
    loadDocsPage();
    showToast("文档已创建");
  });
  $("#doc-status-sel").addEventListener("change", async (e) => {
    if (!state.activeDocId) return;
    await api(`/api/docs/${state.activeDocId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: e.target.value }),
    });
    loadDocsPage();
    showToast("文档评审状态已更新");
  });
  $("#doc-toggle-edit").addEventListener("click", () => {
    $("#doc-preview").hidden = true;
    $("#doc-editor-wrap").hidden = false;
  });
  $("#doc-cancel-edit").addEventListener("click", () => {
    $("#doc-editor-wrap").hidden = true;
    $("#doc-preview").hidden = false;
  });
  $("#doc-save-edit").addEventListener("click", async () => {
    await api(`/api/docs/${state.activeDocId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content_md: $("#doc-editor").value }),
    });
    $("#doc-editor-wrap").hidden = true;
    $("#doc-preview").hidden = false;
    loadDocsPage();
    showToast("文档已保存");
  });
  $("#doc-download-md").addEventListener("click", () => {
    const doc = state.docs.find((d) => d.id === state.activeDocId);
    if (!doc) return;
    const blob = new Blob([doc.content_md], { type: "text/markdown;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${doc.title.replace(/[《》\s]/g, "")}.md`;
    a.click();
  });

  // KB search
  $("#kb-search").addEventListener("input", renderKbList);

  // Eval filters
  $("#eval-tier-sel").addEventListener("change", loadEvalCases);
  $("#eval-status-sel").addEventListener("change", loadEvalCases);
  $("#eval-search").addEventListener("input", loadEvalCases);

  // ChatBI form
  $("#chatbi-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const q = $("#chatbi-input").value.trim();
    if (!q) return;
    $("#chatbi-input").value = "";
    submitChatBI(q);
  });
  $("#chatbi-clear").addEventListener("click", () => {
    $("#chat-messages").innerHTML = `<div class="msg"><div class="msg-meta"><span class="tag indigo">MetricFlow ChatBI</span><span>对话已清空</span></div><div>请输入业务问题或点击左侧快捷问题。</div></div>`;
  });

  // Initial load
  goPage("workbench");
});
