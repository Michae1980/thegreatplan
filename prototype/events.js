/* 「五年规划通」政策动态与宏观事件追踪台引擎（P2a 基础视图）
 * 覆盖：首屏 KPI 条与三栏「本期速览」、A–E 五泳道时间轴（含外部冲击窄带、D层压缩刻度与修订警示）、
 *       事件详情抽屉（召开/发布日分离、原文摘录、四库直达、前序/后续链与标准引用复制），以及 URL 直链分享。
 */
(function () {
  "use strict";

  const evState = {
    tab: "timeline",     // timeline | graph | loop | briefs
    topic: "all",
    sector: "all",
    region: "all",
    range: "12m",        // 1m | 3m | 12m | all
    query: "",
    selectedEventId: ""
  };
  window.evState = evState;

  const LAYER_META = [
    { id: "A", label: "顶层会议与决定", short: "顶层会议", cls: "ev-layer-a" },
    { id: "B", label: "规划体系与法规", short: "规划法规", cls: "ev-layer-b" },
    { id: "C", label: "部委落地与资金", short: "部委资金", cls: "ev-layer-c" },
    { id: "D", label: "宏观数据与修订", short: "宏观数据", cls: "ev-layer-d" },
    { id: "E", label: "重点行业大会",   short: "行业大会", cls: "ev-layer-e" }
  ];
  const LAYER_MAP = Object.fromEntries(LAYER_META.map(x => [x.id, x]));

  const TYPE_LABELS = {
    meeting: "重大会议",
    conference: "行业大会",
    policy: "配套政策",
    law: "法律法规",
    funding: "资金下达",
    data_release: "数据发布",
    revision: "口径修订"
  };

  const LEVEL_LABELS = {
    central: "中央层面",
    ministry: "国家部委",
    provincial: "省级层面",
    international_platform: "国际大会平台",
    statistical: "统计发布"
  };

  const STATUS_LABELS = {
    digested: "已拆解",
    held: "已召开",
    planned: "日历预排"
  };

  const STAGE_LABELS = {
    proposal: "高层提出",
    policy: "文件与法规",
    funding: "资金项目",
    data: "数据验证"
  };

  const LOOP_STATE_META = {
    none: { label: "未见动作", cls: "ev-st-none" },
    acted: { label: "已有动作", cls: "ev-st-acted" },
    confirmed: { label: "数据印证", cls: "ev-st-confirmed" },
    diverged: { label: "数据背离", cls: "ev-st-diverged" }
  };

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function parseYMD(ymd) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(ymd || ""));
    if (!m) return null;
    return new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  }

  function fmtYMD(dt) {
    const y = dt.getUTCFullYear();
    const m = String(dt.getUTCMonth() + 1).padStart(2, "0");
    const d = String(dt.getUTCDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function addDays(ymd, delta) {
    const dt = parseYMD(ymd);
    if (!dt) return ymd;
    dt.setUTCDate(dt.getUTCDate() + delta);
    return fmtYMD(dt);
  }

  function addMonthsYM(ym, delta) {
    const [y, m] = ym.split("-").map(Number);
    const total = y * 12 + (m - 1) + delta;
    const ny = Math.floor(total / 12);
    const nm = (total % 12) + 1;
    return `${ny}-${String(nm).padStart(2, "0")}`;
  }

  function getRefDate(data) {
    const now = new Date();
    const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const upd = (data && data.updated_at) || "";
    return (upd && today < upd) ? upd : today;
  }

  function getData() {
    return window.THEGREATPLAN_EVENTS || {
      version: "1.0",
      updated_at: "",
      topics: [],
      calendar: [],
      events: [],
      loop_status: [],
      _lookups: { sectors: {}, canonical: {}, macro: {}, regions: {} }
    };
  }

  function getLookups(data) {
    return (data && data._lookups) || { sectors: {}, canonical: {}, macro: {}, regions: {} };
  }

  function buildProjectedCalendarEvents(data, refDate) {
    const realEvents = Array.isArray(data.events) ? data.events : [];
    const realKeys = new Set(realEvents.map(ev => `${String(ev.date_start || "").slice(0, 7)}|${ev.layer}|${ev.type}`));
    const baseYM = refDate.slice(0, 7);
    const virtuals = [];
    for (let offset = 0; offset <= 12; offset += 1) {
      const ym = addMonthsYM(baseYM, offset);
      const y = Number(ym.slice(0, 4));
      const m = Number(ym.slice(5, 7));
      (data.calendar || []).forEach(cal => {
        if (!Array.isArray(cal.expected_months) || !cal.expected_months.includes(m)) return;
        const candDate = `${ym}-15`;
        if (candDate <= refDate) return;
        if (realKeys.has(`${ym}|${cal.layer}|${cal.type}`)) return;
        virtuals.push({
          id: `virt-${cal.id}-${ym}`,
          isVirtual: true,
          layer: cal.layer,
          type: cal.type,
          title: String(cal.title_tpl || "").replace(/\{year\}/g, String(y)),
          date_start: candDate,
          date_end: candDate,
          display_date: `${y}年${m}月（预计）`,
          release_date: null,
          organizer: "历年惯例日历预排",
          level: cal.layer === "D" ? "statistical" : (cal.layer === "E" ? "international_platform" : "central"),
          region: cal.id === "cal-waic" || cal.id === "cal-ciie" ? "SH" : "CN",
          doc_no: null,
          source: null,
          status: "planned",
          topics: [],
          tags: [],
          note: cal.note || "历年惯例，以当年官方发布为准。",
          decisions: []
        });
      });
    }
    return virtuals;
  }

  function getAllTimelineEvents(data, refDate) {
    const realEvents = (data.events || []).map(ev => ({ ...ev, isVirtual: false }));
    const virtualEvents = buildProjectedCalendarEvents(data, refDate);
    return [...realEvents, ...virtualEvents].sort((a, b) => String(a.date_start).localeCompare(String(b.date_start)));
  }

  function eventMatchesFilters(ev) {
    if (evState.topic !== "all") {
      if (!(ev.topics || []).includes(evState.topic)) return false;
    }
    if (evState.sector !== "all") {
      const hitSec = (ev.decisions || []).some(d => ((d.links && d.links.sector_ids) || []).includes(evState.sector));
      if (!hitSec) return false;
    }
    if (evState.region !== "all") {
      if (ev.region !== evState.region) return false;
    }
    const q = String(evState.query || "").trim().toLowerCase();
    if (q) {
      const hay = [
        ev.title,
        ev.organizer,
        ev.note,
        ...(ev.decisions || []).map(d => `${d.text || ""} ${d.quote || ""}`)
      ].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  }

  function getRangeWindow(allEvents, refDate) {
    const baseYM = refDate.slice(0, 7);
    let minYM = addMonthsYM(baseYM, -12);
    let maxYM = addMonthsYM(baseYM, 3);
    if (evState.range === "1m") {
      minYM = addMonthsYM(baseYM, -1);
      maxYM = addMonthsYM(baseYM, 1);
    } else if (evState.range === "3m") {
      minYM = addMonthsYM(baseYM, -3);
      maxYM = addMonthsYM(baseYM, 2);
    } else if (evState.range === "all") {
      const yms = allEvents.map(e => String(e.date_start || "").slice(0, 7)).filter(Boolean).sort();
      minYM = yms[0] || addMonthsYM(baseYM, -12);
      maxYM = yms[yms.length - 1] || addMonthsYM(baseYM, 3);
    }
    const months = [];
    let cur = minYM;
    let guard = 0;
    while (cur <= maxYM && guard < 120) {
      months.push(cur);
      cur = addMonthsYM(cur, 1);
      guard += 1;
    }
    return { minYM, maxYM, months };
  }

  function isDenseDataChip(ev) {
    if (ev.layer !== "D" || ev.type !== "data_release") return false;
    const tags = ev.tags || [];
    if (tags.includes("lpr_change") || /LPR/i.test(ev.title || "")) return false;
    return true;
  }

  function isAlertEvent(ev) {
    if (ev.type === "revision") return true;
    const tags = ev.tags || [];
    return tags.includes("baseline_revision") || tags.includes("lpr_change") || /LPR/i.test(ev.title || "");
  }

  function copyToClipboard(text) {
    if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).catch(() => fallbackCopy(text));
    }
    return fallbackCopy(text);
  }

  function fallbackCopy(text) {
    return new Promise((resolve, reject) => {
      if (typeof document === "undefined") { resolve(); return; }
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        document.body.removeChild(ta);
        resolve();
      } catch (err) {
        document.body.removeChild(ta);
        reject(err);
      }
    });
  }

  function flashBtnOk(btnEl, msg) {
    if (!btnEl) return;
    const orig = btnEl.getAttribute("data-orig-label") || btnEl.textContent;
    btnEl.setAttribute("data-orig-label", orig);
    btnEl.textContent = msg;
    btnEl.classList.add("is-ok");
    setTimeout(() => {
      btnEl.textContent = orig;
      btnEl.classList.remove("is-ok");
    }, 1600);
  }

  function renderKPIRow(data, allEvents, refDate) {
    const past30 = addDays(refDate, -30);
    const next30 = addDays(refDate, 30);
    const added30 = allEvents.filter(e => !e.isVirtual && e.status !== "planned" && e.date_start >= past30 && e.date_start <= refDate).length;
    const planned30 = allEvents.filter(e => e.status === "planned" && e.date_start > refDate && e.date_start <= next30).length;
    const loops = data.loop_status || [];
    const confirmedCnt = loops.filter(l => l.state === "confirmed").length;
    const divergedCnt = loops.filter(l => l.state === "diverged").length;
    return `<div class="ev-kpi-grid" aria-label="政策动态核心指标">
      <div class="ev-kpi-card">
        <span class="ev-kpi-lbl">近 30 天新增</span>
        <strong class="ev-kpi-val">${added30}</strong>
        <span class="ev-kpi-sub">官方核实事件</span>
      </div>
      <div class="ev-kpi-card">
        <span class="ev-kpi-lbl">未来 30 天预排</span>
        <strong class="ev-kpi-val">${planned30}</strong>
        <span class="ev-kpi-sub">惯例日历待核实</span>
      </div>
      <div class="ev-kpi-card is-confirmed">
        <span class="ev-kpi-lbl">闭环数据印证</span>
        <strong class="ev-kpi-val">${confirmedCnt}</strong>
        <span class="ev-kpi-sub">跨期强证据确认</span>
      </div>
      <div class="ev-kpi-card is-diverged">
        <span class="ev-kpi-lbl">闭环数据背离</span>
        <strong class="ev-kpi-val">${divergedCnt}</strong>
        <span class="ev-kpi-sub">需关注执行偏差</span>
      </div>
    </div>`;
  }

  function renderOverviewStrip(data, allEvents, refDate) {
    const past30 = addDays(refDate, -30);
    const next30 = addDays(refDate, 30);
    const topicMap = Object.fromEntries((data.topics || []).map(t => [t.id, t.label]));

    const recent30 = allEvents
      .filter(e => !e.isVirtual && e.status !== "planned" && e.date_start >= past30 && e.date_start <= refDate)
      .sort((a, b) => b.date_start.localeCompare(a.date_start));
    const needFallback = recent30.length < 3;
    const recentList = (needFallback
      ? allEvents.filter(e => !e.isVirtual && e.status !== "planned").sort((a, b) => b.date_start.localeCompare(a.date_start)).slice(0, 5)
      : recent30.slice(0, 6));

    const upcoming30 = allEvents
      .filter(e => e.status === "planned" && e.date_start > refDate && e.date_start <= next30)
      .slice(0, 6);

    const recentLoops = [...(data.loop_status || [])]
      .sort((a, b) => String(b.judged_at || "").localeCompare(String(a.judged_at || "")))
      .slice(0, 6);

    const col1Html = recentList.length
      ? recentList.map(ev => {
          const lm = LAYER_MAP[ev.layer] || LAYER_META[0];
          const eidEsc = esc(ev.id);
          return `<button type="button" class="ev-mini-item" onclick="openEventDrawer('${eidEsc}')">
            <span class="ev-mini-top"><span class="ev-layer-badge ${lm.cls}">${esc(lm.short)}</span><span class="ev-mini-date">${esc(ev.release_date || ev.date_start)}</span></span>
            <span class="ev-mini-title">${esc(ev.title)}</span>
          </button>`;
        }).join("")
      : `<div class="ev-empty-mini">暂无已收录事件</div>`;

    const col2Html = upcoming30.length
      ? upcoming30.map(ev => {
          const lm = LAYER_MAP[ev.layer] || LAYER_META[0];
          const eidEsc = esc(ev.id);
          return `<button type="button" class="ev-mini-item is-planned" onclick="openEventDrawer('${eidEsc}')">
            <span class="ev-mini-top"><span class="ev-layer-badge ${lm.cls}">${esc(lm.short)}</span><span class="ev-mini-date">${esc(ev.display_date || ev.date_start)}</span></span>
            <span class="ev-mini-title">${esc(ev.title)}</span>
          </button>`;
        }).join("")
      : `<div class="ev-empty-mini">未来 30 天内暂无常规预排事件</div>`;

    const col3Html = recentLoops.length
      ? recentLoops.map(lp => {
          const st = LOOP_STATE_META[lp.state] || LOOP_STATE_META.none;
          const firstEid = ((lp.evidence && lp.evidence.event_ids) || [])[0] || "";
          const clickAttr = firstEid ? `onclick="openEventDrawer('${esc(firstEid)}')"` : "";
          return `<button type="button" class="ev-loop-row" ${clickAttr}>
            <div class="ev-loop-top">
              <span class="ev-loop-topic">${esc(topicMap[lp.topic_id] || lp.topic_id)} · ${esc(STAGE_LABELS[lp.stage] || lp.stage)}</span>
              <span class="ev-loop-pill ${st.cls}">${esc(st.label)}</span>
            </div>
            <div class="ev-loop-meta"><span>判定日：${esc(lp.judged_at)}</span><span>${esc(lp.note)}</span></div>
          </button>`;
        }).join("")
      : `<div class="ev-empty-mini">暂无闭环状态记录</div>`;

    return `<div class="ev-overview-grid" aria-label="本期速览三栏">
      <div class="ev-ov-col">
        <div class="ev-ov-head">
          <h3>近 30 天新增事件</h3>
          <span class="ev-ov-hint">${needFallback ? "近30天不足3条·附近期事件" : "按发布日倒序"}</span>
        </div>
        <div class="ev-ov-list">${col1Html}</div>
      </div>
      <div class="ev-ov-col">
        <div class="ev-ov-head">
          <h3>未来 30 天预排日历</h3>
          <span class="ev-ov-hint">历年惯例，以当年官方发布为准</span>
        </div>
        <div class="ev-ov-list">${col2Html}</div>
      </div>
      <div class="ev-ov-col">
        <div class="ev-ov-head">
          <h3>闭环状态变化</h3>
          <span class="ev-ov-hint">人工强证据判定</span>
        </div>
        <div class="ev-ov-list">${col3Html}</div>
      </div>
    </div>`;
  }

  function renderTimelineTab(data, allEvents, refDate) {
    const lookups = getLookups(data);
    const regionsSet = Array.from(new Set(allEvents.map(e => e.region).filter(Boolean)));
    const topicOpts = (data.topics || []).map(t => `<option value="${esc(t.id)}" ${evState.topic === t.id ? "selected" : ""}>${esc(t.label)}</option>`).join("");
    const secOpts = Object.entries(lookups.sectors || {}).map(([id, name]) => `<option value="${esc(id)}" ${evState.sector === id ? "selected" : ""}>${esc(name)}</option>`).join("");
    const regOpts = regionsSet.map(r => `<option value="${esc(r)}" ${evState.region === r ? "selected" : ""}>${esc((lookups.regions && lookups.regions[r]) || r)}</option>`).join("");

    const rangeBtns = [
      { id: "1m", label: "近 1 月" },
      { id: "3m", label: "近 1 季" },
      { id: "12m", label: "近 12 月 + 未来 3 月" },
      { id: "all", label: "全周期" }
    ].map(b => `<button type="button" class="ev-range-btn ${evState.range === b.id ? "active" : ""}" onclick="setEventsFilter('range','${b.id}')">${esc(b.label)}</button>`).join("");

    const filterBar = `<div class="ev-filter-bar">
      <div class="ev-range-group" role="group" aria-label="时间范围">${rangeBtns}</div>
      <div class="ev-filter-inputs">
        <select aria-label="按议题筛选" onchange="setEventsFilter('topic', this.value)"><option value="all">全部议题</option>${topicOpts}</select>
        <select aria-label="按主行业筛选" onchange="setEventsFilter('sector', this.value)"><option value="all">全部行业</option>${secOpts}</select>
        <select aria-label="按区域筛选" onchange="setEventsFilter('region', this.value)"><option value="all">全部区域</option>${regOpts}</select>
        <input type="search" value="${esc(evState.query)}" placeholder="搜索标题/机构/决定…" oninput="setEventsFilter('query', this.value)" aria-label="关键词搜索事件" />
        <button type="button" class="mini-btn" onclick="resetEventsFilters()">重置</button>
      </div>
    </div>`;

    const win = getRangeWindow(allEvents, refDate);
    const filtered = allEvents.filter(ev => {
      const ym = String(ev.date_start || "").slice(0, 7);
      if (ym < win.minYM || ym > win.maxYM) return false;
      return eventMatchesFilters(ev);
    });

    const shockEvents = filtered.filter(ev => (ev.tags || []).includes("external_shock"));
    const shockStrip = `<div class="ev-shock-strip" aria-label="外部冲击标记窄带">
      <span class="ev-shock-label">外部环境与冲击</span>
      <div class="ev-shock-items">${
        shockEvents.length
          ? shockEvents.map(ev => `<button type="button" class="ev-shock-chip" onclick="openEventDrawer('${esc(ev.id)}')">${esc(ev.date_start)} · ${esc(ev.title)}</button>`).join("")
          : `<span class="ev-shock-empty">当前时间窗暂无外部冲击标签事件</span>`
      }</div>
    </div>`;

    const monthsCount = Math.max(1, win.months.length);
    const minColW = monthsCount <= 4 ? 170 : 120;
    const gridCols = `154px repeat(${monthsCount}, minmax(${minColW}px, 1fr))`;
    const refYM = refDate.slice(0, 7);

    const monthHeaders = win.months.map(ym => {
      const isNow = ym === refYM;
      const [yy, mm] = ym.split("-");
      return `<div class="ev-month-cell ${isNow ? "is-ref" : ""}">
        <span>${yy}年${Number(mm)}月</span>
        ${isNow ? `<span class="ev-ref-badge">基准日 ${esc(refDate.slice(5))}</span>` : ""}
      </div>`;
    }).join("");

    const lanesHtml = LAYER_META.map(lm => {
      const laneEvents = filtered.filter(ev => ev.layer === lm.id);
      const cells = win.months.map(ym => {
        const cellEvents = laneEvents.filter(ev => String(ev.date_start || "").slice(0, 7) === ym);
        const isNow = ym === refYM;
        const cardsHtml = cellEvents.map(ev => {
          const isPlanned = ev.status === "planned" || ev.isVirtual;
          const isSelected = evState.selectedEventId === ev.id;
          if (isDenseDataChip(ev)) {
            const headMetric = (ev.metrics || [])[0];
            const tip = headMetric ? `${ev.title}｜${(lookups.macro[headMetric.macro_id] || {}).name || headMetric.macro_id}: ${headMetric.value}${headMetric.unit}` : ev.title;
            return `<button type="button" class="ev-chip-compact ${isSelected ? "is-selected" : ""}" title="${esc(tip)}" onclick="openEventDrawer('${esc(ev.id)}')">
              <span class="ev-chip-dot"></span>
              <span class="ev-chip-txt">${esc(ev.date_start.slice(5))} ${esc(ev.title.replace(/^国家统计局发布/, ""))}</span>
            </button>`;
          }
          const alertCls = isAlertEvent(ev) ? "ev-card-alert" : "";
          const stateCls = isPlanned ? "ev-card-planned" : "ev-card-solid";
          const typeLabel = TYPE_LABELS[ev.type] || ev.type;
          const dateShow = ev.isVirtual ? (ev.display_date || ev.date_start) : ev.date_start;
          return `<button type="button" class="ev-tl-card ${stateCls} ${alertCls} ${isSelected ? "is-selected" : ""}" onclick="openEventDrawer('${esc(ev.id)}')">
            <div class="ev-tl-card-top">
              <span class="ev-tl-type">${esc(typeLabel)}</span>
              <span class="ev-tl-date">${esc(dateShow)}</span>
            </div>
            <div class="ev-tl-card-title">${esc(ev.title)}</div>
          </button>`;
        }).join("");
        return `<div class="ev-lane-cell ${isNow ? "is-ref" : ""}">${cardsHtml}</div>`;
      }).join("");
      return `<div class="ev-lane-row" style="grid-template-columns:${gridCols}">
        <div class="ev-lane-head ${lm.cls}">
          <span class="ev-lane-code">${esc(lm.id)} 层</span>
          <strong>${esc(lm.label)}</strong>
          <span class="ev-lane-cnt">${laneEvents.length} 条</span>
        </div>
        ${cells}
      </div>`;
    }).join("");

    return `${filterBar}
    ${shockStrip}
    <div class="ev-timeline-wrap" aria-label="A至E五泳道时间轴">
      <div class="ev-timeline-board">
        <div class="ev-axis-row" style="grid-template-columns:${gridCols}">
          <div class="ev-axis-corner">层级泳道 / 月度刻度</div>
          ${monthHeaders}
        </div>
        ${lanesHtml}
      </div>
    </div>
    <div class="ev-legend-bar">
      <span><i class="ev-lg-box is-solid"></i> 已召开 / 已拆解</span>
      <span><i class="ev-lg-box is-planned"></i> 日历预排（惯例待核实）</span>
      <span><i class="ev-lg-box is-alert"></i> 口径修订 / 利率变动警示</span>
      <span><i class="ev-lg-box is-compact"></i> 常规月度/季度数据刻度</span>
    </div>`;
  }

  function renderPlaceholderTab(data, tabId) {
    if (tabId === "graph") {
      return `<div class="ev-placeholder-card">
        <h3>决策穿透关联图谱（将在 P2b 上线）</h3>
        <p>下一阶段将复用泳道式布局引擎，按「会议决定 → 规划条文 → 部委文件/法规 → 资金项目 → 指标与宏观数据」5 列展开 2 跳穿透链路。</p>
        <button type="button" class="mini-btn primary" onclick="setEventsTab('timeline')">返回五泳道时间轴</button>
      </div>`;
    }
    if (tabId === "loop") {
      const topicRows = (data.topics || []).map(tp => {
        const stages = ["proposal", "policy", "funding", "data"].map(stg => {
          const hit = (data.loop_status || []).find(l => l.topic_id === tp.id && l.stage === stg);
          const sm = LOOP_STATE_META[hit ? hit.state : "none"] || LOOP_STATE_META.none;
          return `<td><span class="ev-loop-pill ${sm.cls}">${esc(sm.label)}</span></td>`;
        }).join("");
        return `<tr><td><strong>${esc(tp.label)}</strong></td>${stages}</tr>`;
      }).join("");
      return `<div class="ev-placeholder-card">
        <h3>议题闭环追踪看板（完整交互矩阵将在 P2b 上线）</h3>
        <p>当前已完成 ${data.topics.length} 项跨行业议题与 ${(data.loop_status || []).length} 条强证据阶段判定预览，P2b 将补齐证据弹窗与行业筛选：</p>
        <div class="ev-mini-table-wrap"><table class="ev-mini-table">
          <thead><tr><th>跨行业议题</th><th>高层提出</th><th>文件与法规</th><th>资金项目</th><th>数据验证</th></tr></thead>
          <tbody>${topicRows}</tbody>
        </table></div>
        <div style="margin-top:12px;"><button type="button" class="mini-btn primary" onclick="setEventsTab('timeline')">返回五泳道时间轴</button></div>
      </div>`;
    }
    return `<div class="ev-placeholder-card">
      <h3>月度与季度简报存档（将在 P2b 上线）</h3>
      <p>下一阶段将提供固定 8 段结构的 Markdown 简报一键导出，以及季度复盘简报历期回看。</p>
      <button type="button" class="mini-btn primary" onclick="setEventsTab('timeline')">返回五泳道时间轴</button>
    </div>`;
  }

  function findEventById(allEvents, eventId) {
    return allEvents.find(e => e.id === eventId) || null;
  }

  function getDocTitle(docId) {
    const map = window.docById || {};
    const d = map[Number(docId)];
    return d ? (d.display_title || d.title || `文档 #${docId}`) : `规划文件 #${docId}`;
  }

  function renderDrawerHtml(data, allEvents) {
    if (!evState.selectedEventId) return "";
    const ev = findEventById(allEvents, evState.selectedEventId);
    if (!ev) return "";
    const lookups = getLookups(data);
    const lm = LAYER_MAP[ev.layer] || LAYER_META[0];
    const topicMap = Object.fromEntries((data.topics || []).map(t => [t.id, t.label]));

    const dateSession = ev.isVirtual
      ? `${ev.display_date || ev.date_start}（历年惯例，以当年官方发布为准）`
      : (ev.date_end && ev.date_end !== ev.date_start ? `${ev.date_start} 至 ${ev.date_end}` : ev.date_start);
    const dateRelease = ev.release_date ? ev.release_date : (ev.isVirtual ? "待官方正式发布" : "同召开/统计日或未单列");
    const regName = (lookups.regions && lookups.regions[ev.region]) || ev.region || "全国";

    const metricsHtml = (ev.metrics && ev.metrics.length)
      ? `<div class="ev-drawer-sec">
          <h4>头条统计数值（点击查看宏观趋势）</h4>
          <div class="ev-metrics-grid">${ev.metrics.map(mt => {
            const info = (lookups.macro && lookups.macro[mt.macro_id]) || { name: mt.macro_id, unit: mt.unit || "" };
            return `<button type="button" class="ev-metric-chip" onclick="jumpFromEventMacro('${esc(mt.macro_id)}','${esc(mt.region || ev.region || "CN")}')">
              <span class="ev-m-name">${esc(info.name)}</span>
              <strong class="ev-m-val">${esc(mt.value)} ${esc(mt.unit || info.unit || "")}</strong>
              <span class="ev-m-per">${esc(mt.period)} ↗</span>
            </button>`;
          }).join("")}</div>
        </div>`
      : "";

    const decisionsHtml = ev.isVirtual
      ? `<div class="ev-drawer-sec">
          <h4>日历预排说明</h4>
          <div class="ev-virtual-box">
            <p>本条目由年度例行日历模板自动投射，尚未正式召开或发布。</p>
            <p class="ev-note-line">${esc(ev.note || "历年惯例，以当年官方发布为准。")}</p>
          </div>
        </div>`
      : `<div class="ev-drawer-sec">
          <h4>核心决定与四库关联（${(ev.decisions || []).length} 条）</h4>
          ${(ev.decisions || []).length ? (ev.decisions || []).map((dec, idx) => {
            const links = dec.links || {};
            const planChips = (links.plan_refs || []).map(pr => {
              const label = `《${getDocTitle(pr.doc_id)}》${pr.article_seq ? `第${pr.article_seq}章` : ""}`;
              return `<button type="button" class="ev-link-chip is-plan" onclick="jumpFromEventPlan(${Number(pr.doc_id)}, ${Number(pr.article_seq || 1)})">${esc(label)} →</button>`;
            }).join("");
            const secChips = (links.sector_ids || []).map(sid => {
              const sname = (lookups.sectors && lookups.sectors[sid]) || sid;
              return `<button type="button" class="ev-link-chip is-sector" onclick="jumpFromEventSector('${esc(sid)}')">行业：${esc(sname)} ↗</button>`;
            }).join("");
            const canChips = (links.canonical_ids || []).map(cid => {
              const cname = (lookups.canonical && lookups.canonical[cid]) || cid;
              return `<button type="button" class="ev-link-chip is-ind" onclick="jumpFromEventCanonical('${esc(cid)}')">指标：${esc(cname)} ↗</button>`;
            }).join("");
            const macChips = (links.macro_ids || []).map(mid => {
              const mname = ((lookups.macro && lookups.macro[mid]) || {}).name || mid;
              return `<button type="button" class="ev-link-chip is-macro" onclick="jumpFromEventMacro('${esc(mid)}','${esc(ev.region || "CN")}')">宏观：${esc(mname)} ↗</button>`;
            }).join("");

            const quoteBlock = dec.quote
              ? `<blockquote class="ev-quote">“${esc(dec.quote)}”${dec.quote_source ? ` <a href="${esc(dec.quote_source)}" target="_blank" rel="noopener noreferrer">原文出处 ↗</a>` : ""}</blockquote>`
              : `<div class="ev-quote-missing">暂无逐字原文引语</div>`;

            return `<article class="ev-dec-card">
              <div class="ev-dec-idx">要点 ${idx + 1}</div>
              <p class="ev-dec-text">${esc(dec.text)}</p>
              ${quoteBlock}
              <div class="ev-link-chips">${planChips}${secChips}${canChips}${macChips}</div>
            </article>`;
          }).join("") : `<div class="ev-empty-mini">暂无结构化决定条目</div>`}
        </div>`;

    const upstream = (data.events || []).filter(other =>
      other.id !== ev.id && (other.decisions || []).some(d => (d.follow_ups || []).includes(ev.id))
    );
    const downstreamIds = Array.from(new Set((ev.decisions || []).flatMap(d => d.follow_ups || [])));
    const downstream = downstreamIds.map(id => findEventById(allEvents, id)).filter(Boolean);
    const chainHtml = `<div class="ev-drawer-sec">
      <h4>前序与后续承接链</h4>
      ${(upstream.length || downstream.length)
        ? `<div class="ev-chain-list">
            ${upstream.map(u => `<button type="button" class="ev-chain-chip" onclick="openEventDrawer('${esc(u.id)}')">前序：${esc(u.date_start)} ${esc(u.title)} →</button>`).join("")}
            ${downstream.map(dn => `<button type="button" class="ev-chain-chip" onclick="openEventDrawer('${esc(dn.id)}')">后续：${esc(dn.date_start)} ${esc(dn.title)} →</button>`).join("")}
          </div>`
        : `<div class="ev-empty-mini">当前暂无前序或后续承接事件记录</div>`}
    </div>`;

    return `<div class="ev-drawer-backdrop" onclick="closeEventDrawer()" aria-hidden="true"></div>
    <aside class="ev-drawer" role="dialog" aria-modal="true" aria-label="事件详情抽屉">
      <div class="ev-drawer-head">
        <div class="ev-drawer-badges">
          <span class="ev-layer-badge ${lm.cls}">${esc(lm.id)} 层 · ${esc(lm.short)}</span>
          <span class="ev-type-pill">${esc(TYPE_LABELS[ev.type] || ev.type)}</span>
          <span class="ev-status-pill">${esc(STATUS_LABELS[ev.status] || ev.status)}</span>
        </div>
        <button type="button" class="ev-drawer-close" onclick="closeEventDrawer()" aria-label="关闭详情抽屉">✕</button>
      </div>
      <h2 class="ev-drawer-title">${esc(ev.title)}</h2>
      <div class="ev-meta-grid">
        <div><span>召开 / 统计日期</span><strong>${esc(dateSession)}</strong></div>
        <div><span>官方发布日期</span><strong>${esc(dateRelease)}</strong></div>
        <div><span>主办 / 发布机构</span><strong>${esc(ev.organizer)}</strong></div>
        <div><span>层级与区域</span><strong>${esc(LEVEL_LABELS[ev.level] || ev.level)} · ${esc(regName)}</strong></div>
        <div><span>正式文号</span><strong>${ev.doc_no ? esc(ev.doc_no) : "无正式文号"}</strong></div>
        <div><span>官方来源</span>${ev.source && ev.source.url ? `<a href="${esc(ev.source.url)}" target="_blank" rel="noopener noreferrer">${esc(ev.source.name)} ↗</a>` : "<strong>日历模板预排</strong>"}</div>
      </div>
      ${(ev.topics && ev.topics.length) ? `<div class="ev-topic-tags">${ev.topics.map(tid => `<span class="ev-topic-tag">${esc(topicMap[tid] || tid)}</span>`).join("")}</div>` : ""}
      ${metricsHtml}
      ${decisionsHtml}
      ${chainHtml}
      <div class="ev-drawer-foot">
        <button type="button" class="mini-btn primary" onclick="copyEventCitation('${esc(ev.id)}', this)">复制标准引用</button>
        <button type="button" class="mini-btn" onclick="copyEventsShareLink(this)">复制本事件直链</button>
      </div>
    </aside>`;
  }

  window.renderEventsView = function () {
    const shell = document.getElementById("eventsShell");
    if (!shell) return;
    const data = getData();
    const refDate = getRefDate(data);
    const allEvents = getAllTimelineEvents(data, refDate);

    const tabsHtml = [
      { id: "timeline", label: "时间轴" },
      { id: "graph", label: "关联图谱" },
      { id: "loop", label: "闭环看板" },
      { id: "briefs", label: "简报存档" }
    ].map(t => `<button type="button" class="ind-tab-btn ${evState.tab === t.id ? "active" : ""}" data-etab="${t.id}" onclick="setEventsTab('${t.id}')">${esc(t.label)}</button>`).join("");

    let bodyHtml = "";
    if (evState.tab === "timeline") bodyHtml = renderTimelineTab(data, allEvents, refDate);
    else bodyHtml = renderPlaceholderTab(data, evState.tab);

    shell.innerHTML = `<div class="ev-shell-inner">
      <div class="ev-top-head">
        <div>
          <h2 class="ev-page-title">政策动态与宏观事件追踪台</h2>
          <p class="ev-page-sub">基准更新日：${esc(data.updated_at || refDate)} · 仅收录官方可锚定信源，连接规划、行业、指标与宏观四库</p>
        </div>
        <div class="ev-top-actions">
          <button type="button" class="mini-btn" onclick="copyEventsShareLink(this)">复制当前直链</button>
        </div>
      </div>
      ${renderKPIRow(data, allEvents, refDate)}
      ${renderOverviewStrip(data, allEvents, refDate)}
      <div class="ind-tabs ev-tabs-row">
        <div class="ind-tab-group">${tabsHtml}</div>
      </div>
      <div class="ev-tab-body">${bodyHtml}</div>
      ${renderDrawerHtml(data, allEvents)}
    </div>`;
  };

  window.setEventsTab = function (tab) {
    if (!["timeline", "graph", "loop", "briefs"].includes(tab)) return;
    evState.tab = tab;
    if (typeof window.syncStateToURL === "function") window.syncStateToURL();
    window.renderEventsView();
  };

  window.setEventsFilter = function (key, val) {
    if (!(key in evState)) return;
    evState[key] = val;
    if (typeof window.syncStateToURL === "function") window.syncStateToURL();
    window.renderEventsView();
  };

  window.resetEventsFilters = function () {
    evState.topic = "all";
    evState.sector = "all";
    evState.region = "all";
    evState.range = "12m";
    evState.query = "";
    if (typeof window.syncStateToURL === "function") window.syncStateToURL();
    window.renderEventsView();
  };

  window.openEventDrawer = function (eventId) {
    evState.selectedEventId = String(eventId || "");
    if (typeof window.syncStateToURL === "function") window.syncStateToURL();
    window.renderEventsView();
  };

  window.closeEventDrawer = function () {
    if (!evState.selectedEventId) return;
    evState.selectedEventId = "";
    if (typeof window.syncStateToURL === "function") window.syncStateToURL();
    window.renderEventsView();
  };

  window.copyEventCitation = function (eventId, btnEl) {
    const data = getData();
    const refDate = getRefDate(data);
    const ev = findEventById(getAllTimelineEvents(data, refDate), eventId);
    if (!ev) return "";
    const parts = [
      `${ev.organizer}：《${ev.title}》`,
      ev.doc_no ? `（${ev.doc_no}）` : "",
      ev.release_date ? `，发布日期：${ev.release_date}` : (ev.date_start ? `，日期：${ev.date_start}` : ""),
      ev.source && ev.source.url ? `，来源：${ev.source.name}（${ev.source.url}）` : "（日历预排，以当年官方发布为准）"
    ];
    const cite = parts.join("");
    copyToClipboard(cite).then(() => flashBtnOk(btnEl, "已复制引用")).catch(() => {});
    return cite;
  };

  window.buildEventsShareURL = function () {
    const p = typeof window.getEventsSearchParams === "function" ? window.getEventsSearchParams(new URLSearchParams()) : new URLSearchParams({ mode: "events" });
    if (typeof location !== "undefined" && (location.protocol === "http:" || location.protocol === "https:")) {
      return `${location.origin}${location.pathname}?${p.toString()}`;
    }
    return `?${p.toString()}`;
  };

  window.copyEventsShareLink = function (btnEl) {
    const url = window.buildEventsShareURL();
    copyToClipboard(url).then(() => flashBtnOk(btnEl, "已复制直链")).catch(() => {});
    return url;
  };

  window.jumpFromEventPlan = function (docId, seq) {
    if (typeof window.jumpFromSector === "function") window.jumpFromSector(Number(docId), Number(seq || 1));
  };
  window.jumpFromEventSector = function (sectorId) {
    if (typeof window.openSectorsPage === "function") window.openSectorsPage("sector", { sectorId });
  };
  window.jumpFromEventCanonical = function (canonicalId) {
    if (typeof window.openIndicatorsPage === "function") window.openIndicatorsPage("matrix", { canonicalId });
  };
  window.jumpFromEventMacro = function (macroId, region) {
    if (typeof window.openMacroPage === "function") window.openMacroPage("trend", { region: region || "CN", indicatorId: macroId, period: "15th" });
  };

  if (typeof document !== "undefined") {
    document.addEventListener("keydown", ev => {
      if (ev.key === "Escape" && evState.selectedEventId) {
        window.closeEventDrawer();
      }
    });
  }
})();
