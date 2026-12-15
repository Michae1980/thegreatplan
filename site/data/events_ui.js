/* 「五年规划通」政策动态与宏观事件追踪台引擎（P2a+P2b）
 * 覆盖：首屏 KPI 与三栏速览、A–E 五泳道时间轴、5 列 2 跳决策穿透关联图谱、
 *       9 议题×4 阶段闭环追踪看板、固定 8 段简报生成导出与历期存档，以及详情抽屉与四库跳转。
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
    selectedEventId: "",
    graphCenterType: "topic", // topic | decision
    graphCenterId: "domestic_demand",
    loopSector: "all",
    loopCellKey: "",
    briefScope: "2026Q4",     // 2026Q4 | 30d | all
    briefArchiveId: ""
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

    const LOOP_WEIGHT = { diverged: 3, confirmed: 2, acted: 1, none: 0 };
    const recentLoops = [...(data.loop_status || [])]
      .sort((a, b) => {
        const dc = String(b.judged_at || "").localeCompare(String(a.judged_at || ""));
        if (dc !== 0) return dc;
        return (LOOP_WEIGHT[b.state] || 0) - (LOOP_WEIGHT[a.state] || 0);
      })
      .slice(0, 6);

    const col1Html = recentList.length
      ? recentList.map(ev => {
          const isExt = (ev.tags || []).includes("external_shock");
          const lm = LAYER_MAP[ev.layer] || LAYER_META[0];
          const badgeCls = isExt ? "ev-layer-shock" : lm.cls;
          const badgeTxt = isExt ? "外部冲击" : lm.short;
          const eidEsc = esc(ev.id);
          return `<button type="button" class="ev-mini-item" onclick="openEventDrawer('${eidEsc}')">
            <span class="ev-mini-top"><span class="ev-layer-badge ${badgeCls}">${esc(badgeTxt)}</span><span class="ev-mini-date">${esc(ev.release_date || ev.date_start)}</span></span>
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
      const laneEvents = filtered.filter(ev => ev.layer === lm.id && !(ev.tags || []).includes("external_shock"));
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

  function buildGraphModel(data) {
    const lookups = getLookups(data);
    const events = data.events || [];
    const topics = data.topics || [];
    const cols = [[], [], [], [], []];
    const nodeSeen = new Set();
    const edges = [];
    const edgeSeen = new Set();

    function addNode(colIdx, id, tag, title, sub, clickAttr, isCenter) {
      if (nodeSeen.has(id)) return id;
      nodeSeen.add(id);
      cols[colIdx].push({ id, colIdx, tag, title, sub, clickAttr, isCenter: Boolean(isCenter) });
      return id;
    }
    function addEdge(fromId, toId, kind) {
      if (!fromId || !toId || fromId === toId) return;
      const k = `${fromId}->${toId}|${kind}`;
      if (edgeSeen.has(k)) return;
      edgeSeen.add(k);
      edges.push({ fromId, toId, kind });
    }

    function addLinksFromDecision(decNodeId, links, ev) {
      const planNodes = [];
      (links.plan_refs || []).forEach(pr => {
        const pid = `g-plan-${pr.doc_id}-${pr.article_seq || 0}`;
        const label = `《${getDocTitle(pr.doc_id)}》${pr.article_seq ? `第${pr.article_seq}章` : ""}`;
        addNode(1, pid, "规划条文", label, "点击直达工作台原文", `jumpFromEventPlan(${Number(pr.doc_id)}, ${Number(pr.article_seq || 1)})`, false);
        addEdge(decNodeId, pid, "basis");
        planNodes.push(pid);
      });
      const targetRef = planNodes[0] || decNodeId;
      (links.canonical_ids || []).forEach(cid => {
        const gid = `g-can-${cid}`;
        const cname = (lookups.canonical && lookups.canonical[cid]) || cid;
        addNode(4, gid, "量化指标", cname, "点击跳转量化指标矩阵", `jumpFromEventCanonical('${esc(cid)}')`, false);
        addEdge(targetRef, gid, "verify");
      });
      (links.macro_ids || []).forEach(mid => {
        const gid = `g-mac-${mid}`;
        const minfo = (lookups.macro && lookups.macro[mid]) || { name: mid, unit: "" };
        addNode(4, gid, "宏观统计", minfo.name, minfo.unit ? `单位：${minfo.unit}` : "宏观实绩序列", `jumpFromEventMacro('${esc(mid)}','${esc((ev && ev.region) || "CN")}')`, false);
        addEdge(targetRef, gid, "verify");
      });
      return planNodes;
    }

    function isExternalShock(ev) {
      return Boolean(ev && (ev.tags || []).includes("external_shock"));
    }

    const eventMainNode = {};
    const pendingFollows = [];
    const deferredVerify = [];

    function registerEventNode(evId, nodeId, preferFirst) {
      if (!eventMainNode[evId] || preferFirst) eventMainNode[evId] = nodeId;
    }

    function addEventByLayer(ev, fallbackFromId) {
      if (!ev || isExternalShock(ev)) return "";
      if (ev.layer === "B") {
        const bid = `g-plan-ev-${ev.id}`;
        addNode(1, bid, TYPE_LABELS[ev.type] || "规划", ev.title, ev.date_start, `openEventDrawer('${esc(ev.id)}')`, false);
        registerEventNode(ev.id, bid, true);
        (ev.decisions || []).forEach(dec => {
          addLinksFromDecision(bid, dec.links || {}, ev);
          (dec.follow_ups || []).forEach(fid => pendingFollows.push([bid, fid]));
        });
        if (fallbackFromId) addEdge(fallbackFromId, bid, "basis");
        return bid;
      }
      if (ev.layer === "C" && ev.type === "funding") {
        const fid = `g-fund-${ev.id}`;
        addNode(3, fid, "资金下达", ev.title, ev.release_date || ev.date_start, `openEventDrawer('${esc(ev.id)}')`, false);
        registerEventNode(ev.id, fid, true);
        (ev.decisions || []).forEach(dec => {
          addLinksFromDecision(fid, dec.links || {}, ev);
          (dec.follow_ups || []).forEach(fup => pendingFollows.push([fid, fup]));
        });
        if (fallbackFromId) addEdge(fallbackFromId, fid, "follow");
        return fid;
      }
      if (ev.layer === "C") {
        const cid = `g-pol-${ev.id}`;
        addNode(2, cid, TYPE_LABELS[ev.type] || "政策", ev.title, ev.release_date || ev.date_start, `openEventDrawer('${esc(ev.id)}')`, false);
        registerEventNode(ev.id, cid, true);
        (ev.decisions || []).forEach(dec => {
          addLinksFromDecision(cid, dec.links || {}, ev);
          (dec.follow_ups || []).forEach(fup => pendingFollows.push([cid, fup]));
        });
        if (fallbackFromId) addEdge(fallbackFromId, cid, "follow");
        return cid;
      }
      if (ev.layer === "D") {
        const did = `g-data-${ev.id}`;
        addNode(4, did, TYPE_LABELS[ev.type] || "数据", ev.title, ev.date_start, `openEventDrawer('${esc(ev.id)}')`, false);
        registerEventNode(ev.id, did, true);
        (ev.decisions || []).forEach(dec => {
          addLinksFromDecision(did, dec.links || {}, ev);
          (dec.follow_ups || []).forEach(fup => pendingFollows.push([did, fup]));
        });
        if (fallbackFromId) deferredVerify.push([fallbackFromId, did]);
        return did;
      }
      return "";
    }

    const isDecisionCenter = evState.graphCenterType === "decision";
    if (isDecisionCenter) {
      const parts = String(evState.graphCenterId || "").split("#");
      const evId = parts[0];
      const decIdx = Number(parts[1] || 0);
      const centerEv = events.find(e => e.id === evId && !isExternalShock(e)) || events.find(e => !isExternalShock(e)) || events[0];
      const centerDec = centerEv && (centerEv.decisions || [])[decIdx] ? (centerEv.decisions || [])[decIdx] : (centerEv && (centerEv.decisions || [])[0]);
      if (centerEv && centerDec) {
        const cNodeId = `g-dec-${centerEv.id}-${decIdx}`;
        addNode(0, cNodeId, TYPE_LABELS[centerEv.type] || "决定", centerDec.text, `${centerEv.date_start} · ${centerEv.title}`, `openEventDrawer('${esc(centerEv.id)}')`, true);
        registerEventNode(centerEv.id, cNodeId, true);
        const planNodes = addLinksFromDecision(cNodeId, centerDec.links || {}, centerEv);
        const pivotFrom = planNodes[0] || cNodeId;
        const followIds = new Set(centerDec.follow_ups || []);
        events.forEach(other => {
          if (other.id === centerEv.id || isExternalShock(other)) return;
          const isFollow = followIds.has(other.id);
          const sameTopic = (other.topics || []).some(t => (centerEv.topics || []).includes(t));
          if (!isFollow && !sameTopic) return;
          if (other.layer === "A" || other.layer === "E") return;
          addEventByLayer(other, pivotFrom);
        });
      }
    } else {
      const centerTopic = topics.find(t => t.id === evState.graphCenterId) || topics[0];
      if (centerTopic) {
        const topicPlanNodes = [];
        (centerTopic.basis || []).forEach(bs => {
          const pid = `g-plan-${bs.doc_id}-${bs.article_seq || 0}`;
          const label = `《${getDocTitle(bs.doc_id)}》第${bs.article_seq}章`;
          addNode(1, pid, "纲要依据", label, bs.excerpt, `jumpFromEventPlan(${Number(bs.doc_id)}, ${Number(bs.article_seq || 1)})`, false);
          topicPlanNodes.push(pid);
        });
        const TOPIC_KW = {
          domestic_demand: ["内需", "消费", "投资", "以旧换新", "设备更新", "两新", "两重", "城市更新"],
          employment_first: ["就业", "失业", "稳岗"],
          ai_plus: ["人工智能", "智能体", "算力", "数智"],
          tech_self_reliance: ["科技", "创新", "攻关", "未来产业", "保险"],
          unified_market: ["统一大市场", "内卷", "拖欠", "规划法", "市场准入"],
          green_transition: ["碳", "绿色", "生态", "新能源", "能源"],
          property_debt_risk: ["房地产", "楼市", "化债", "债务", "金融风险", "城市更新"],
          livelihood: ["民生", "养老", "育儿", "一老一小", "收入", "医保", "教育"],
          opening_up: ["开放", "外资", "外贸", "进出口", "进博会", "离岸", "自贸"]
        };
        function decMatchesTopic(dec, ev) {
          if ((ev.topics || []).length <= 2) return true;
          const kws = TOPIC_KW[centerTopic.id] || [centerTopic.label];
          const hay = `${dec.text || ""} ${dec.quote || ""}`;
          if (kws.some(kw => hay.includes(kw))) return true;
          const basisChapters = new Set((centerTopic.basis || []).map(b => `${b.doc_id}:${b.article_seq}`));
          if ((dec.links && dec.links.plan_refs || []).some(pr => basisChapters.has(`${pr.doc_id}:${pr.article_seq}`))) return true;
          return false;
        }
        const matchedEvents = events.filter(e => !isExternalShock(e) && (e.topics || []).includes(centerTopic.id));
        const aeNodes = [];
        // 优先放置 B 层规划与法规节点至 Col 1（避免被多议题会议附带章节挤出 MAX_PER_COL）
        matchedEvents.forEach(ev => {
          if (ev.layer === "B") addEventByLayer(ev, "");
        });
        // Pass 1a: A/E 顶层与平台大会节点（Col 0，仅收录命中该议题的要点）
        matchedEvents.forEach(ev => {
          if (ev.layer !== "A" && ev.layer !== "E") return;
          const decs = ev.decisions || [];
          const picked = decs.filter(d => decMatchesTopic(d, ev));
          const list = picked.length ? picked : decs.slice(0, 1);
          list.forEach((dec, i) => {
            const idx = decs.indexOf(dec);
            const did = `g-dec-${ev.id}-${idx}`;
            addNode(0, did, `${ev.layer}层·${TYPE_LABELS[ev.type] || ""}`, dec.text, `${ev.date_start} · ${ev.title}`, `openEventDrawer('${esc(ev.id)}')`, i === 0 && ev.id === "evt-2026-cewc");
            registerEventNode(ev.id, did, idx === 0);
            aeNodes.push(did);
            const pNodes = addLinksFromDecision(did, dec.links || {}, ev);
            if (!pNodes.length && topicPlanNodes[0]) addEdge(did, topicPlanNodes[0], "basis");
            (dec.follow_ups || []).forEach(fid => pendingFollows.push([did, fid]));
          });
        });
        // Pass 1b: C / D 列节点，并补全 B 层上游连线
        const defaultPivot = topicPlanNodes[0] || aeNodes[0] || "";
        matchedEvents.forEach(ev => {
          if (ev.layer === "A" || ev.layer === "E") return;
          if (ev.layer === "B") {
            const bid = eventMainNode[ev.id];
            if (bid && aeNodes[0]) addEdge(aeNodes[0], bid, "basis");
            return;
          }
          addEventByLayer(ev, defaultPivot);
        });
      }
    }

    // Pass 2: 解析 follow_ups 显式承接链（如 C 层政策 -> C 层资金项目，或 A -> B/C）
    pendingFollows.forEach(([fromNodeId, targetEvId]) => {
      const toNodeId = eventMainNode[targetEvId];
      if (toNodeId && fromNodeId !== toNodeId) {
        addEdge(fromNodeId, toNodeId, "follow");
      }
    });
    deferredVerify.forEach(([fromNodeId, toNodeId]) => {
      if (fromNodeId && toNodeId) addEdge(fromNodeId, toNodeId, "verify");
    });

    const MAX_PER_COL = 8;
    const totalCounts = cols.map(c => c.length);
    const visCols = cols.map(c => c.slice(0, MAX_PER_COL));
    const visIds = new Set(visCols.flat().map(n => n.id));
    const visEdges = edges.filter(e => visIds.has(e.fromId) && visIds.has(e.toId));

    const COL_W = 212;
    const COL_GAP = 42;
    const PAD_X = 16;
    const HEAD_H = 44;
    const NODE_H = 78;
    const ROW_GAP = 12;
    const maxRows = Math.max(1, ...visCols.map(c => c.length));
    const stageW = PAD_X * 2 + COL_W * 5 + COL_GAP * 4;
    const stageH = HEAD_H + maxRows * (NODE_H + ROW_GAP) + 16;

    const posMap = {};
    visCols.forEach((col, cIdx) => {
      const x = PAD_X + cIdx * (COL_W + COL_GAP);
      col.forEach((node, rIdx) => {
        const y = HEAD_H + rIdx * (NODE_H + ROW_GAP);
        node.x = x;
        node.y = y;
        node.w = COL_W;
        node.h = NODE_H;
        posMap[node.id] = node;
      });
    });

    return { visCols, totalCounts, visEdges, posMap, stageW, stageH, COL_W, COL_GAP, PAD_X };
  }

  function renderGraphTab(data) {
    const topics = data.topics || [];
    const events = data.events || [];
    const decisionOpts = [];
    events.forEach(ev => {
      (ev.decisions || []).forEach((dec, idx) => {
        const val = `${ev.id}#${idx}`;
        const label = `${ev.title} · 要点${idx + 1}：${String(dec.text || "").slice(0, 22)}…`;
        decisionOpts.push({ val, label });
      });
    });
    if (evState.graphCenterType === "topic" && !topics.some(t => t.id === evState.graphCenterId) && topics[0]) {
      evState.graphCenterId = topics[0].id;
    }
    if (evState.graphCenterType === "decision" && !decisionOpts.some(d => d.val === evState.graphCenterId) && decisionOpts[0]) {
      evState.graphCenterId = decisionOpts[0].val;
    }

    const selectOptsHtml = evState.graphCenterType === "topic"
      ? topics.map(t => `<option value="${esc(t.id)}" ${evState.graphCenterId === t.id ? "selected" : ""}>${esc(t.label)}</option>`).join("")
      : decisionOpts.map(d => `<option value="${esc(d.val)}" ${evState.graphCenterId === d.val ? "selected" : ""}>${esc(d.label)}</option>`).join("");

    const model = buildGraphModel(data);
    const colTitles = ["会议决定", "规划条文", "部委文件 / 法规", "资金项目", "指标与宏观数据"];

    const colHeadsHtml = colTitles.map((title, idx) => {
      const x = model.PAD_X + idx * (model.COL_W + model.COL_GAP);
      const visN = model.visCols[idx].length;
      const totN = model.totalCounts[idx];
      const cntTxt = totN > visN ? `展示 ${visN} / ${totN}` : `${totN} 项`;
      return `<div class="ev-graph-col-head" style="left:${x}px;width:${model.COL_W}px;">
        <span class="ev-graph-col-title">${esc(title)}</span>
        <span class="ev-graph-col-cnt">${esc(cntTxt)}</span>
      </div>`;
    }).join("");

    const svgPaths = model.visEdges.map(ed => {
      const a = model.posMap[ed.fromId];
      const b = model.posMap[ed.toId];
      if (!a || !b) return "";
      const x1 = a.x + a.w;
      const y1 = a.y + a.h / 2;
      const x2 = b.x;
      const y2 = b.y + b.h / 2;
      const dx = Math.max(26, Math.abs(x2 - x1) * 0.45);
      const cls = ed.kind === "follow" ? "is-follow" : (ed.kind === "verify" ? "is-verify" : "is-basis");
      return `<path class="${cls}" d="M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}" />`;
    }).join("");

    const nodesHtml = model.visCols.map((col, cIdx) => {
      if (!col.length) {
        const x = model.PAD_X + cIdx * (model.COL_W + model.COL_GAP);
        return `<div class="ev-graph-empty" style="left:${x}px;top:54px;width:${model.COL_W}px;">暂无直接关联项</div>`;
      }
      return col.map(n => `<button type="button" class="ev-graph-node is-col-${cIdx} ${n.isCenter ? "is-center" : ""}" style="left:${n.x}px;top:${n.y}px;width:${n.w}px;height:${n.h}px;" onclick="${n.clickAttr}">
        <span class="ev-graph-node-tag">${esc(n.tag)}</span>
        <span class="ev-graph-node-title">${esc(n.title)}</span>
        <span class="ev-graph-node-sub">${esc(n.sub)}</span>
      </button>`).join("");
    }).join("");

    return `<div class="ev-graph-bar">
      <div class="ev-graph-mode" role="group" aria-label="图谱聚焦模式">
        <button type="button" class="ev-range-btn ${evState.graphCenterType === "topic" ? "active" : ""}" onclick="setEventsGraphCenter('topic','${esc((topics[0] && topics[0].id) || "domestic_demand")}')">按议题聚焦</button>
        <button type="button" class="ev-range-btn ${evState.graphCenterType === "decision" ? "active" : ""}" onclick="setEventsGraphCenter('decision','${esc((decisionOpts[0] && decisionOpts[0].val) || "")}')">按单条决定聚焦</button>
      </div>
      <select class="ev-graph-select" aria-label="选择图谱中心" onchange="setEventsGraphCenter('${esc(evState.graphCenterType)}', this.value)">${selectOptsHtml}</select>
      <div class="ev-graph-legend">
        <span><i class="ev-lg-line is-basis"></i> 规划依据</span>
        <span><i class="ev-lg-line is-follow"></i> 政策/资金承接</span>
        <span><i class="ev-lg-line is-verify"></i> 指标与宏观验证</span>
      </div>
    </div>
    <div class="ev-graph-wrap" aria-label="5列2跳决策穿透关联图谱">
      <div class="ev-graph-stage" style="width:${model.stageW}px;height:${model.stageH}px;">
        <svg class="ev-graph-svg" width="${model.stageW}" height="${model.stageH}" viewBox="0 0 ${model.stageW} ${model.stageH}" aria-hidden="true">${svgPaths}</svg>
        ${colHeadsHtml}
        ${nodesHtml}
      </div>
    </div>`;
  }

  function renderLoopTab(data, allEvents) {
    const lookups = getLookups(data);
    const secOpts = Object.entries(lookups.sectors || {}).map(([id, name]) => `<option value="${esc(id)}" ${evState.loopSector === id ? "selected" : ""}>${esc(name)}</option>`).join("");
    const topics = (data.topics || []).filter(tp => evState.loopSector === "all" || (tp.sector_ids || []).includes(evState.loopSector));
    const loops = data.loop_status || [];
    const loopMap = Object.fromEntries(loops.map(l => [`${l.topic_id}:${l.stage}`, l]));
    const stages = ["proposal", "policy", "funding", "data"];

    if (!evState.loopCellKey || !topics.some(t => evState.loopCellKey.startsWith(`${t.id}:`))) {
      const firstHit = topics.map(t => stages.map(s => loopMap[`${t.id}:${s}`]).find(Boolean)).find(Boolean);
      evState.loopCellKey = firstHit ? `${firstHit.topic_id}:${firstHit.stage}` : (topics[0] ? `${topics[0].id}:proposal` : "");
    }

    const matrixRowsHtml = topics.map(tp => {
      const secBadges = (tp.sector_ids || []).slice(0, 2).map(sid => esc((lookups.sectors && lookups.sectors[sid]) || sid)).join(" · ");
      const tds = stages.map(stg => {
        const key = `${tp.id}:${stg}`;
        const hit = loopMap[key];
        const sm = LOOP_STATE_META[hit ? hit.state : "none"] || LOOP_STATE_META.none;
        const isSelected = evState.loopCellKey === key;
        return `<td>
          <button type="button" class="ev-loop-cell-btn ${isSelected ? "is-selected" : ""}" onclick="selectLoopCell('${esc(tp.id)}','${esc(stg)}')">
            <span class="ev-loop-pill ${sm.cls}">${esc(sm.label)}</span>
            <span class="ev-loop-cell-date">${hit ? esc(hit.judged_at) : "待判定"}</span>
          </button>
        </td>`;
      }).join("");
      return `<tr><td><strong>${esc(tp.label)}</strong><div class="ev-loop-note">${secBadges}</div></td>${tds}</tr>`;
    }).join("");

    const mobileCardsHtml = topics.map(tp => {
      const gridBtns = stages.map(stg => {
        const key = `${tp.id}:${stg}`;
        const hit = loopMap[key];
        const sm = LOOP_STATE_META[hit ? hit.state : "none"] || LOOP_STATE_META.none;
        const isSelected = evState.loopCellKey === key;
        return `<button type="button" class="ev-loop-mcell ${isSelected ? "is-selected" : ""}" onclick="selectLoopCell('${esc(tp.id)}','${esc(stg)}')">
          <span>${esc(STAGE_LABELS[stg] || stg)}</span>
          <span class="ev-loop-pill ${sm.cls}">${esc(sm.label)}</span>
        </button>`;
      }).join("");
      return `<div class="ev-loop-mcard">
        <div class="ev-loop-mcard-head"><strong>${esc(tp.label)}</strong></div>
        <div class="ev-loop-mcard-grid">${gridBtns}</div>
      </div>`;
    }).join("");

    let evidenceHtml = `<div class="ev-loop-evidence"><div class="ev-empty-mini">请点击上方任意闭环单元格查看判定证据</div></div>`;
    if (evState.loopCellKey) {
      const [selTid, selStg] = evState.loopCellKey.split(":");
      const selTp = (data.topics || []).find(t => t.id === selTid);
      const hit = loopMap[evState.loopCellKey];
      const sm = LOOP_STATE_META[hit ? hit.state : "none"] || LOOP_STATE_META.none;
      const evIds = (hit && hit.evidence && hit.evidence.event_ids) || [];
      const macRefs = (hit && hit.evidence && hit.evidence.macro_refs) || [];
      const evBtns = evIds.map(eid => {
        const ev = findEventById(allEvents, eid);
        const label = ev ? `${ev.date_start} · ${ev.title}` : eid;
        return `<button type="button" class="ev-chain-chip" onclick="openEventDrawer('${esc(eid)}')">${esc(label)} →</button>`;
      }).join("");
      const macBtns = macRefs.map(mr => {
        const info = (lookups.macro && lookups.macro[mr.macro_id]) || { name: mr.macro_id, unit: "" };
        return `<button type="button" class="ev-link-chip is-macro" onclick="jumpFromEventMacro('${esc(mr.macro_id)}','${esc(mr.region || "CN")}')">${esc(info.name)} (${esc(mr.period)}): ${esc(mr.value)}${esc(info.unit)} ↗</button>`;
      }).join("");

      evidenceHtml = `<div class="ev-loop-evidence">
        <div class="ev-loop-ev-head">
          <div>
            <strong>${esc((selTp && selTp.label) || selTid)} · ${esc(STAGE_LABELS[selStg] || selStg)}</strong>
            <span class="ev-loop-note">判定日期：${hit ? esc(hit.judged_at) : "暂无记录"}</span>
          </div>
          <span class="ev-loop-pill ${sm.cls}">${esc(sm.label)}</span>
        </div>
        <div class="ev-loop-ev-body">
          <p>${hit ? esc(hit.note) : "该阶段当前暂无已核实动作或数据印证记录。"}</p>
          ${(evBtns || macBtns) ? `<div class="ev-loop-ev-list">${evBtns}${macBtns}</div>` : ""}
        </div>
      </div>`;
    }

    return `<div class="ev-loop-bar">
      <div class="ev-loop-filter">
        <select aria-label="按主行业筛选议题" onchange="setLoopSectorFilter(this.value)"><option value="all">全部行业映射</option>${secOpts}</select>
        <span class="ev-loop-note">仅显示附带事件或宏观数值强证据的人工判定</span>
      </div>
      <div class="ev-loop-legend">
        <span class="ev-loop-pill ev-st-none">未见动作</span>
        <span class="ev-loop-pill ev-st-acted">已有动作</span>
        <span class="ev-loop-pill ev-st-confirmed">数据印证</span>
        <span class="ev-loop-pill ev-st-diverged">数据背离</span>
      </div>
    </div>
    <div class="ev-loop-matrix-wrap">
      <table class="ev-loop-matrix">
        <thead><tr><th>跨行业议题</th><th>高层提出</th><th>文件与法规</th><th>资金项目</th><th>数据验证</th></tr></thead>
        <tbody>${matrixRowsHtml || `<tr><td colspan="5" class="ev-empty-mini">暂无匹配该行业的议题</td></tr>`}</tbody>
      </table>
    </div>
    <div class="ev-loop-mobile-cards">${mobileCardsHtml}</div>
    ${evidenceHtml}`;
  }

  window.buildEventsBriefMarkdown = function (scope) {
    const data = getData();
    const refDate = getRefDate(data);
    const allEvents = getAllTimelineEvents(data, refDate);
    const lookups = getLookups(data);
    const sc = scope || evState.briefScope || "2026Q4";
    const realEvents = allEvents.filter(e => !e.isVirtual && e.status !== "planned");
    let scoped = realEvents;
    let scopeTitle = "2026Q4 本季";
    if (sc === "30d") {
      const past30 = addDays(refDate, -30);
      scoped = realEvents.filter(e => e.date_start >= past30 && e.date_start <= refDate);
      scopeTitle = "近 30 天";
    } else if (sc === "all") {
      scopeTitle = "全部已收录";
    } else {
      scoped = realEvents.filter(e => e.date_start >= "2026-10-01" || e.id === "evt-2026-waic" || e.layer === "C" || e.type === "revision");
    }

    const meetings = scoped.filter(e => e.layer === "A" || e.layer === "E");
    const policies = scoped.filter(e => e.layer === "B" || (e.layer === "C" && e.type !== "funding"));
    const fundings = scoped.filter(e => e.type === "funding");
    const datas = scoped.filter(e => e.layer === "D");
    const next60 = addDays(refDate, 60);
    const upcoming = allEvents.filter(e => e.status === "planned" && e.date_start > refDate && e.date_start <= next60);
    const topicMap = Object.fromEntries((data.topics || []).map(t => [t.id, t.label]));

    const lines = [
      `# 五年规划通政策动态简报（${scopeTitle}）`,
      ``,
      `## 一、本期结论`,
      `截至 ${data.updated_at || refDate}，范围内收录官方核实事件 ${scoped.length} 条，覆盖 ${(data.topics || []).length} 项跨行业议题及 ${(data.loop_status || []).length} 条强证据闭环判定。`,
      ``,
      `## 二、会议决定`,
      ...(meetings.length ? meetings.map(e => `- **${e.title}**（${e.date_start}${e.date_end && e.date_end !== e.date_start ? " 至 " + e.date_end : ""}，${e.organizer}）：${((e.decisions || [])[0] || {}).text || "详见正文"}`) : ["- 本期范围内暂无新增 A/E 层会议。"]),
      ``,
      `## 三、文件与法规`,
      ...(policies.length ? policies.map(e => `- **${e.title}**（发布：${e.release_date || e.date_start}，${e.organizer}）`) : ["- 本期范围内暂无单独录入的 B/C 层政策法规文件，待后续周扫补齐。"]),
      ``,
      `## 四、资金项目`,
      ...(fundings.length ? fundings.map(e => `- **${e.title}**（发布：${e.release_date || e.date_start}）：${((e.decisions || [])[0] || {}).text || ""}`) : ["- 本期范围内暂无新增资金项目下达记录。"]),
      ``,
      `## 五、数据与口径修订`,
      ...(datas.length ? datas.map(e => {
        const mTxt = (e.metrics || []).slice(0, 3).map(m => `${(lookups.macro[m.macro_id] || {}).name || m.macro_id} ${m.value}${m.unit}`).join("、");
        return `- **${e.title}**（${e.release_date || e.date_start}）：${mTxt || ((e.decisions || [])[0] || {}).text || ""}`;
      }) : ["- 本期范围内暂无 D 层宏观数据或修订发布。"]),
      ``,
      `## 六、闭环状态变化`,
      ...((data.loop_status || []).map(l => `- **${topicMap[l.topic_id] || l.topic_id} · ${STAGE_LABELS[l.stage] || l.stage}**：${(LOOP_STATE_META[l.state] || LOOP_STATE_META.none).label}（判定日：${l.judged_at}）— ${l.note}`)),
      ``,
      `## 七、下期日历`,
      ...(upcoming.length ? upcoming.map(u => `- **${u.display_date || u.date_start}**：${u.title}（历年惯例，以当年官方发布为准）`) : ["- 未来 60 天暂无惯例预排节点（历年惯例，以当年官方发布为准）。"]),
      ``,
      `## 八、来源`,
      ...(scoped.filter(e => e.source && e.source.url).map((e, i) => `${i + 1}. ${e.source.name}（${e.source.date}）：${e.source.url}`))
    ];
    return lines.join("\n");
  };

  function renderSafeMarkdown(mdText) {
    return String(mdText || "").split("\n").map(raw => {
      const line = raw.trimEnd();
      if (line.startsWith("# ")) return `<h4>${esc(line.slice(2))}</h4>`;
      if (line.startsWith("## ")) return `<h5>${esc(line.slice(3))}</h5>`;
      if (!line.trim()) return "";
      let html = esc(line)
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>');
      if (line.startsWith("- ")) return `<div class="ev-brief-empty" style="text-align:left;padding:2px 0;">• ${html.slice(2)}</div>`;
      return `<p>${html}</p>`;
    }).join("");
  }

  function downloadMdFile(filename, content) {
    if (typeof document === "undefined" || typeof Blob === "undefined") return;
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function renderBriefsTab(data) {
    const archive = data.briefs_archive || [];
    if (!evState.briefArchiveId && archive[0]) evState.briefArchiveId = archive[0].id;
    const curArch = archive.find(a => a.id === evState.briefArchiveId) || archive[0] || null;
    const mdText = window.buildEventsBriefMarkdown(evState.briefScope);

    const archBtns = archive.map(a => `<button type="button" class="ev-brief-arch-btn ${curArch && curArch.id === a.id ? "active" : ""}" onclick="selectBriefArchive('${esc(a.id)}')">${esc(a.period)} · ${esc(a.title.replace(/^五年规划通政策动态/, ""))}</button>`).join("");

    return `<div class="ev-briefs-grid">
      <div class="ev-brief-pane">
        <div class="ev-brief-head">
          <h3>即时生成与导出（固定 8 段）</h3>
          <div class="ev-brief-actions">
            <select aria-label="简报范围" onchange="setEventsFilter('briefScope', this.value)">
              <option value="2026Q4" ${evState.briefScope === "2026Q4" ? "selected" : ""}>2026Q4 本季</option>
              <option value="30d" ${evState.briefScope === "30d" ? "selected" : ""}>近 30 天</option>
              <option value="all" ${evState.briefScope === "all" ? "selected" : ""}>全部已收录</option>
            </select>
            <button type="button" class="mini-btn primary" onclick="copyEventsBrief(this)">复制 Markdown</button>
            <button type="button" class="mini-btn" onclick="downloadEventsBrief()">下载 .md</button>
          </div>
        </div>
        <pre class="ev-brief-preview">${esc(mdText)}</pre>
      </div>
      <div class="ev-brief-pane">
        <div class="ev-brief-head">
          <h3>历期季度存档（${archive.length} 期）</h3>
          ${curArch ? `<div class="ev-brief-actions">
            <button type="button" class="mini-btn primary" onclick="copyArchiveBrief(this)">复制存档</button>
            <button type="button" class="mini-btn" onclick="downloadArchiveBrief()">下载存档 .md</button>
          </div>` : ""}
        </div>
        ${archive.length ? `<div class="ev-brief-arch-tabs">${archBtns}</div><div class="ev-brief-rendered">${renderSafeMarkdown(curArch.content)}</div>` : `<div class="ev-brief-empty">暂无历期存档文件</div>`}
      </div>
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
    const isExt = (ev.tags || []).includes("external_shock");
    const badgeCls = isExt ? "ev-layer-shock" : lm.cls;
    const badgeTxt = isExt ? "外部冲击 · GLOBAL" : `${lm.id} 层 · ${lm.short}`;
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
          <span class="ev-layer-badge ${badgeCls}">${esc(badgeTxt)}</span>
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
    else if (evState.tab === "graph") bodyHtml = renderGraphTab(data);
    else if (evState.tab === "loop") bodyHtml = renderLoopTab(data, allEvents);
    else bodyHtml = renderBriefsTab(data);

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

  window.setEventsGraphCenter = function (centerType, centerId) {
    evState.graphCenterType = centerType === "decision" ? "decision" : "topic";
    if (centerId) evState.graphCenterId = centerId;
    if (typeof window.syncStateToURL === "function") window.syncStateToURL();
    window.renderEventsView();
  };

  window.selectLoopCell = function (topicId, stage) {
    evState.loopCellKey = `${topicId}:${stage}`;
    window.renderEventsView();
  };

  window.setLoopSectorFilter = function (sectorId) {
    evState.loopSector = sectorId || "all";
    if (typeof window.syncStateToURL === "function") window.syncStateToURL();
    window.renderEventsView();
  };

  window.copyEventsBrief = function (btnEl) {
    const md = window.buildEventsBriefMarkdown(evState.briefScope);
    copyToClipboard(md).then(() => flashBtnOk(btnEl, "已复制简报")).catch(() => {});
    return md;
  };

  window.downloadEventsBrief = function () {
    const md = window.buildEventsBriefMarkdown(evState.briefScope);
    downloadMdFile(`policy-brief-${evState.briefScope || "2026Q4"}.md`, md);
    return md;
  };

  window.selectBriefArchive = function (id) {
    evState.briefArchiveId = String(id || "");
    if (typeof window.syncStateToURL === "function") window.syncStateToURL();
    window.renderEventsView();
  };

  window.copyArchiveBrief = function (btnEl) {
    const archive = getData().briefs_archive || [];
    const cur = archive.find(a => a.id === evState.briefArchiveId) || archive[0];
    if (!cur) return "";
    copyToClipboard(cur.content).then(() => flashBtnOk(btnEl, "已复制存档")).catch(() => {});
    return cur.content;
  };

  window.downloadArchiveBrief = function () {
    const archive = getData().briefs_archive || [];
    const cur = archive.find(a => a.id === evState.briefArchiveId) || archive[0];
    if (!cur) return "";
    downloadMdFile(cur.filename || `${cur.id}.md`, cur.content);
    return cur.content;
  };

  if (typeof document !== "undefined") {
    document.addEventListener("keydown", ev => {
      if (ev.key === "Escape" && evState.selectedEventId) {
        window.closeEventDrawer();
      }
    });
  }
})();
