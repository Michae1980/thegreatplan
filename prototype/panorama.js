/* 「五年规划通」独立发布图景展示台引擎
 * 支持两种超大空间视图：
 *   1) 2d - 无限长卷（千里江山图/清明上河图背景 + 单画幅紧凑排布 + 底部日期标尺 + 卷轴徐徐展开动画）
 *   2) 3d - 规划星图（横向：椭圆银河系深空星图，中央扩容双环 + 7大地理区域按2025 GDP由内向外排布；纵向：9大产业类别无景深平滑展开）
 */
(function () {
  "use strict";

  const YMD_RE = /^\d{4}-\d{2}-\d{2}$/;
  const LEVEL_ORDER = [
    "central_advice",
    "national_outline",
    "national_special",
    "provincial_advice",
    "provincial_outline",
    "provincial_special"
  ];
  // 高辨识度矿石/朱印色系：在青绿山水与古绢底色上均清晰锐利
  const LEVEL_COLORS = {
    central_advice:     { fill: "#dc2626", soft: "#fef2f2", stroke: "#f87171", text: "#991b1b", label: "中央建议" },
    national_outline:   { fill: "#d97706", soft: "#fffbeb", stroke: "#f59e0b", text: "#92400e", label: "国家纲要" },
    national_special:   { fill: "#2563eb", soft: "#eff6ff", stroke: "#60a5fa", text: "#1e40af", label: "国家专项" },
    provincial_advice:  { fill: "#7c3aed", soft: "#f5f3ff", stroke: "#a78bfa", text: "#5b21b6", label: "省级建议" },
    provincial_outline: { fill: "#059669", soft: "#ecfdf5", stroke: "#34d399", text: "#065f46", label: "省级纲要" },
    provincial_special: { fill: "#0891b2", soft: "#ecfeff", stroke: "#22d3ee", text: "#155e75", label: "省级专项" }
  };

  const DOMAIN_ORDER = [
    "comprehensive",
    "economy",
    "tech_edu",
    "digital",
    "livelihood",
    "ecology",
    "region_urban",
    "opening",
    "security"
  ];
  const DOMAIN_META = {
    comprehensive: { label: "综合总纲", color: "#cbd5e1", glow: "rgba(203, 213, 225, 0.55)" },
    economy:       { label: "经济产业", color: "#fbbf24", glow: "rgba(251, 191, 36, 0.55)" },
    tech_edu:      { label: "科技教育", color: "#60a5fa", glow: "rgba(96, 165, 250, 0.55)" },
    digital:       { label: "数字智能", color: "#22d3ee", glow: "rgba(34, 211, 238, 0.55)" },
    livelihood:    { label: "民生人口", color: "#c084fc", glow: "rgba(192, 132, 252, 0.55)" },
    ecology:       { label: "生态环境", color: "#4ade80", glow: "rgba(74, 222, 128, 0.55)" },
    region_urban:  { label: "区域城乡", color: "#fb923c", glow: "rgba(251, 146, 60, 0.55)" },
    opening:       { label: "开放合作", color: "#34d399", glow: "rgba(52, 211, 153, 0.55)" },
    security:      { label: "安全治理", color: "#fb7185", glow: "rgba(251, 113, 133, 0.55)" }
  };

  // 2025年全国31省区市官方GDP排名（单位：万亿元）
  const PROVINCE_GDP_2025 = [
    { name: "广东", gdp: 14.58, macro: "south" },
    { name: "江苏", gdp: 14.24, macro: "east" },
    { name: "山东", gdp: 10.32, macro: "east" },
    { name: "浙江", gdp: 9.45,  macro: "east" },
    { name: "四川", gdp: 6.77,  macro: "southwest" },
    { name: "河南", gdp: 6.66,  macro: "central" },
    { name: "湖北", gdp: 6.27,  macro: "central" },
    { name: "福建", gdp: 6.02,  macro: "east" },
    { name: "上海", gdp: 5.67,  macro: "east" },
    { name: "湖南", gdp: 5.53,  macro: "central" },
    { name: "安徽", gdp: 5.30,  macro: "east" },
    { name: "北京", gdp: 5.21,  macro: "north" },
    { name: "河北", gdp: 4.93,  macro: "north" },
    { name: "陕西", gdp: 3.66,  macro: "northwest" },
    { name: "江西", gdp: 3.60,  macro: "east" },
    { name: "重庆", gdp: 3.38,  macro: "southwest" },
    { name: "辽宁", gdp: 3.32,  macro: "northeast" },
    { name: "云南", gdp: 3.28,  macro: "southwest" },
    { name: "广西", gdp: 2.97,  macro: "south" },
    { name: "内蒙古", gdp: 2.67, macro: "north" },
    { name: "山西", gdp: 2.55,  macro: "north" },
    { name: "贵州", gdp: 2.36,  macro: "southwest" },
    { name: "新疆", gdp: 2.15,  macro: "northwest" },
    { name: "天津", gdp: 1.85,  macro: "north" },
    { name: "黑龙江", gdp: 1.69, macro: "northeast" },
    { name: "吉林", gdp: 1.50,  macro: "northeast" },
    { name: "甘肃", gdp: 1.37,  macro: "northwest" },
    { name: "海南", gdp: 0.81,  macro: "south" },
    { name: "宁夏", gdp: 0.57,  macro: "northwest" },
    { name: "青海", gdp: 0.41,  macro: "northwest" },
    { name: "西藏", gdp: 0.30,  macro: "southwest" }
  ];

  const PROVINCE_INFO_MAP = Object.fromEntries(
    PROVINCE_GDP_2025.map((p, idx) => [p.name, { ...p, rank: idx + 1 }])
  );

  // 银河系椭圆扁率（长轴 rx : 短轴 rz = 1 : 0.65，贴合真实椭圆星系盘面）
  const GALAXY_ELLIPSE_RATIO = 0.65;

  // 7大地理区域星环：严格按2025区域GDP总量由内向外排布，均衡信息密度
  // 中央核心大幅扩容（rx=0/68 + 国家专项双椭圆环 rx=175/275），7大区域从 rx=385 向外延展至 rx=835
  const MACRO_REGIONS = [
    { id: "east",      name: "华东", gdp: 54.60, rx: 385, tint: "rgba(56, 189, 248, 1)",  labelAngle: -0.36, phaseOffset: 0.12 },
    { id: "central",   name: "华中", gdp: 18.46, rx: 460, tint: "rgba(129, 140, 248, 1)", labelAngle: 0.42,  phaseOffset: 1.15 },
    { id: "south",     name: "华南", gdp: 18.36, rx: 535, tint: "rgba(52, 211, 153, 1)",  labelAngle: -0.82, phaseOffset: 2.18 },
    { id: "north",     name: "华北", gdp: 17.21, rx: 610, tint: "rgba(251, 191, 36, 1)",  labelAngle: 2.68,  phaseOffset: 3.30 },
    { id: "southwest", name: "西南", gdp: 16.09, rx: 685, tint: "rgba(192, 132, 252, 1)", labelAngle: 1.98,  phaseOffset: 4.25 },
    { id: "northwest", name: "西北", gdp: 8.16,  rx: 760, tint: "rgba(251, 146, 60, 1)",  labelAngle: -2.42, phaseOffset: 5.15 },
    { id: "northeast", name: "东北", gdp: 6.51,  rx: 835, tint: "rgba(148, 163, 184, 1)", labelAngle: -1.32, phaseOffset: 0.68 }
  ].map((r, idx) => ({
    ...r,
    rank: idx + 1,
    rz: Math.round(r.rx * GALAXY_ELLIPSE_RATIO)
  }));
  const MACRO_REGION_MAP = Object.fromEntries(MACRO_REGIONS.map(r => [r.id, r]));

  const PRESETS_3D = {
    top:     { yaw: -0.18, pitch: 1.44, dist: 1680, panX: 0, panY: 0 },
    oblique: { yaw: -0.26, pitch: 0.66, dist: 1580, panX: 0, panY: 22 },
    side:    { yaw: -0.26, pitch: 0.0,  dist: 1260, panX: 30, panY: 0 }
  };

  const SCROLL_BACKDROPS = {
    qianli: {
      label: "千里江山图",
      src: "./assets/panorama/scroll_qianli.jpg",
      veil: "rgba(252, 249, 240, 0.34)",
      img: null,
      loaded: false,
      failed: false
    },
    qingming: {
      label: "清明上河图",
      src: "./assets/panorama/scroll_qingming.jpg",
      veil: "rgba(252, 248, 238, 0.28)",
      img: null,
      loaded: false,
      failed: false
    }
  };

  const panoState = {
    mode: "2d",          // "2d" | "3d"
    scrollBg: "qianli",  // "qianli" | "qingming"
    cycle: "15th",       // "15th" | "14th" | "all"
    levelFilter: "all",  // 2d: framework filter; 3d: domain filter
    domain: "all",
    showUndated: true,
    query: "",
    selectedId: null,
    hoveredId: null,
    playProgress: 1.0,   // 0..1 (2d playback)
    playing: false,
    playSpeed: 1,
    rafId: 0,
    lastFrameTs: 0,
    cam2d: { x: 0, y: 0, zoom: 0.92, initialized: false },
    cam3d: { yaw: -0.26, pitch: 0.66, dist: 1580, panX: 0, panY: 22, initialized: false },
    camAnim: null
  };
  window.panoState = panoState;

  let model = {
    nodes: [],
    nodeById: {},
    edges: [],
    lanes: [],
    months: [],
    regionOrbits: [],
    provClusters: [],
    domainTiers: [],
    minTs: 0,
    maxTs: 1,
    datedCount: 0,
    undatedCount: 0,
    leftMargin: 68,
    timelineW: 2800,
    undatedGap: 90,
    undatedW: 440,
    topRuler: 56,
    bandTop: 74,
    bandBottom: 438,
    worldW: 3480,
    worldH: 520
  };

  let hitBoxes = [];
  let stars3d = null;
  let galaxyDust = null;
  let nebulaPuffs = null;
  let pointerState = { down: false, dragging: false, button: 0, shift: false, startX: 0, startY: 0, lastX: 0, lastY: 0 };
  let minimapDrag = false;
  let bound = false;

  function clamp(v, lo, hi) {
    return v < lo ? lo : (v > hi ? hi : v);
  }

  function smoothstep(edge0, edge1, x) {
    const t = clamp((x - edge0) / (edge1 - edge0), 0, 1);
    return t * t * (3 - 2 * t);
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function normalizeProvinceName(region) {
    const s = String(region || "").trim();
    if (!s || s === "全国" || s === "中央" || s === "国家") return "全国";
    for (let i = 0; i < PROVINCE_GDP_2025.length; i++) {
      const p = PROVINCE_GDP_2025[i].name;
      if (s === p || s.startsWith(p)) return p;
    }
    return s.replace(/(?:省|市|壮族自治区|回族自治区|维吾尔自治区|自治区)$/, "");
  }

  function ensureScrollImage(key) {
    const cfg = SCROLL_BACKDROPS[key] || SCROLL_BACKDROPS.qianli;
    if (!cfg.img) {
      const img = new Image();
      img.onload = () => {
        cfg.loaded = true;
        if (typeof state !== "undefined" && state.pageMode === "panorama" && panoState.mode === "2d") {
          renderPanorama();
        }
      };
      img.onerror = () => { cfg.failed = true; };
      img.src = cfg.src;
      cfg.img = img;
    }
    return cfg;
  }

  function parseYMD(s) {
    if (!s || !YMD_RE.test(String(s).trim())) return null;
    const parts = String(s).trim().split("-").map(Number);
    return Date.UTC(parts[0], parts[1] - 1, parts[2]);
  }

  function formatTs(ts) {
    const d = new Date(ts);
    const y = d.getUTCFullYear();
    const m = String(d.getUTCMonth() + 1).padStart(2, "0");
    const day = String(d.getUTCDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function resolveDocDate(d) {
    const p = parseYMD(d.pub_date);
    if (p !== null) return { ts: p, str: d.pub_date, tag: "发布日", undated: false };
    const s = parseYMD(d.sign_date);
    if (s !== null) return { ts: s, str: d.sign_date, tag: "落款日", undated: false };
    const ps = parseYMD(d.pass_date);
    if (ps !== null) return { ts: ps, str: d.pass_date, tag: "通过日", undated: false };
    const e = parseYMD(d.effective_date);
    if (e !== null) return { ts: e, str: d.effective_date, tag: "生效日", undated: false };
    return { ts: null, str: "待核实日期", tag: "待核实", undated: true };
  }

  function getLevelMeta(fw) {
    return LEVEL_COLORS[fw] || LEVEL_COLORS.national_special;
  }

  function getDomainMeta(domId) {
    return DOMAIN_META[domId] || DOMAIN_META.comprehensive;
  }

  function getNodeColor(n) {
    if (panoState.mode === "3d") {
      return getDomainMeta(n.doc.domain).color;
    }
    return getLevelMeta(n.doc.framework).fill;
  }

  function makeCompactLabel(doc) {
    let s = (doc.display_title || doc.title || "").trim();
    s = s.replace(/“十五五”|「十五五」|十五五/g, "")
         .replace(/“十四五”|「十四五」|十四五/g, "")
         .replace(/国民经济和社会发展第[一二三四五六七八九十]+个五年/g, "")
         .replace(/规划纲要$/g, "纲要")
         .replace(/发展规划$/g, "")
         .replace(/专项规划$/g, "")
         .replace(/规划建议$/g, "建议")
         .replace(/规划$/g, "")
         .replace(/计划$/g, "")
         .replace(/\s+/g, "");
    if (!s) s = (doc.display_title || doc.title || "").slice(0, 8);
    return truncText(s, 9);
  }

  function buildMonthTicks(minTs, maxTs) {
    const out = [];
    const start = new Date(minTs);
    let y = start.getUTCFullYear();
    let m = start.getUTCMonth();
    const end = new Date(maxTs);
    const endY = end.getUTCFullYear();
    const endM = end.getUTCMonth();
    const totalMonths = (endY - y) * 12 + (endM - m);
    const step = totalMonths > 36 ? 6 : (totalMonths > 18 ? 3 : 1);
    while (y < endY || (y === endY && m <= endM)) {
      const ts = Date.UTC(y, m, 1);
      out.push({ ts, label: `${y}-${String(m + 1).padStart(2, "0")}`, yearStart: m === 0 });
      m += step;
      while (m >= 12) { m -= 12; y += 1; }
    }
    return out;
  }

  function buildModel() {
    const allDocs = (typeof DATA !== "undefined" && DATA && DATA.documents) ? DATA.documents : [];
    const allLinks = (typeof DATA !== "undefined" && DATA && DATA.doc_links) ? DATA.doc_links : [];
    const supMap = (typeof supByDocId !== "undefined" && supByDocId) ? supByDocId : {};
    const q = (panoState.query || "").trim().toLowerCase();

    const filtered = allDocs.filter(d => {
      if (panoState.cycle !== "all" && (d.cycle || d.topic_id) !== panoState.cycle) return false;
      if (panoState.domain !== "all" && d.domain !== panoState.domain) return false;
      const dt = resolveDocDate(d);
      if (panoState.mode === "2d" && dt.undated && !panoState.showUndated) return false;
      return true;
    });

    const lanes = panoState.mode === "3d"
      ? DOMAIN_ORDER.map((did, idx) => ({
          id: did,
          label: getDomainMeta(did).label,
          color: getDomainMeta(did).color,
          idx
        }))
      : LEVEL_ORDER.map((lid, idx) => ({
          id: lid,
          label: getLevelMeta(lid).label,
          color: getLevelMeta(lid).fill,
          idx
        }));

    const rawNodes = filtered.map(d => {
      const dt = resolveDocDate(d);
      const provName = normalizeProvinceName(d.region);
      const pInfo = PROVINCE_INFO_MAP[provName] || null;
      const macroObj = pInfo ? MACRO_REGION_MAP[pInfo.macro] : null;
      const domIdx = Math.max(0, DOMAIN_ORDER.indexOf(d.domain));
      const matchesQ = !q || `${d.title} ${d.display_title || ""} ${d.doc_no || ""} ${d.issuer || ""} ${d.region || ""}`.toLowerCase().includes(q);
      const sups = supMap[d.id] || [];
      const compactLabel = makeCompactLabel(d);
      const pillW = Math.max(70, Math.min(132, compactLabel.length * 11.2 + 24));
      return {
        id: d.id,
        doc: d,
        shortTitle: (d.display_title || d.title || "").replace(/“十五五”|十五五/g, "十五五"),
        compactLabel,
        pillW,
        ts: dt.ts,
        dateStr: dt.str,
        dateTag: dt.tag,
        undated: dt.undated,
        provName,
        gdpRank: pInfo ? pInfo.rank : 0,
        gdpVal: pInfo ? pInfo.gdp : null,
        macroId: macroObj ? macroObj.id : "national",
        macroName: macroObj ? macroObj.name : "全国中枢",
        macroRank: macroObj ? macroObj.rank : 0,
        macroGdp: macroObj ? macroObj.gdp : null,
        domIdx,
        matchesQ,
        hasSup: sups.length > 0,
        supCount: sups.length,
        t: 0,
        x2d: 0, y2d: 0,
        // 3D Star Map dual coordinates: Elliptical Galaxy (gx, gy, gz) <-> Side Industry (sideX, sy)
        gx: 0, gy: 0, gz: 0,
        sideX: 0, sy: 0,
        r3d: 8
      };
    });

    // ==================== 2D 无限长卷坐标 ====================
    const datedNodes = rawNodes.filter(n => !n.undated);
    const undatedNodes = rawNodes.filter(n => n.undated);
    let minTs = datedNodes.length ? Math.min(...datedNodes.map(n => n.ts)) : Date.UTC(2025, 9, 1);
    let maxTs = datedNodes.length ? Math.max(...datedNodes.map(n => n.ts)) : Date.UTC(2026, 11, 1);
    if (maxTs <= minTs) maxTs = minTs + 86400000 * 30;

    const span = maxTs - minTs;
    const padLeft = Math.max(86400000 * 10, span * 0.04);
    const padRight = Math.max(86400000 * 12, span * 0.05);
    const axisMin = minTs - padLeft;
    const axisMax = maxTs + padRight;
    const months = buildMonthTicks(axisMin, axisMax);

    const leftMargin = 78;
    const timelineW = Math.max(2300, Math.min(4400, months.length * 220));
    const undatedGap = undatedNodes.length ? 84 : 0;
    const undatedCols = undatedNodes.length ? Math.max(2, Math.min(4, Math.ceil(undatedNodes.length / 10))) : 0;
    const undatedW = undatedNodes.length ? (undatedCols * 136 + 34) : 0;
    const worldW = leftMargin + timelineW + undatedGap + undatedW + 86;
    const topRuler = 24;
    const bandTop = 40;
    const bandBottom = 412;
    const worldH = 502;

    const trackCount = 12;
    const trackStep = (bandBottom - bandTop - 24) / (trackCount - 1);
    const trackYs = Array.from({ length: trackCount }, (_, i) => bandTop + 12 + i * trackStep);
    const trackRight = Array(trackCount).fill(-Infinity);
    const prefTrackByFw = {
      central_advice: 1,
      national_outline: 2,
      national_special: 4,
      provincial_advice: 6,
      provincial_outline: 8,
      provincial_special: 10
    };

    const sortedDated = datedNodes.slice().sort((a, b) => a.ts - b.ts || a.doc.authority_rank - b.doc.authority_rank || a.id - b.id);
    sortedDated.forEach(n => {
      n.t = (n.ts - axisMin) / (axisMax - axisMin);
      const rawX = leftMargin + n.t * timelineW;
      const halfW = n.pillW / 2;
      const pref = prefTrackByFw[n.doc.framework] !== undefined ? prefTrackByFw[n.doc.framework] : 5;
      const order = [pref];
      for (let d = 1; d < trackCount; d++) {
        if (pref - d >= 0) order.push(pref - d);
        if (pref + d < trackCount) order.push(pref + d);
      }
      let chosen = order[0];
      let foundFree = false;
      for (let i = 0; i < order.length; i++) {
        const r = order[i];
        if (rawX - halfW >= trackRight[r] + 8) {
          chosen = r;
          foundFree = true;
          break;
        }
      }
      let placedX = rawX;
      if (!foundFree) {
        let bestR = 0, bestRight = Infinity;
        for (let r = 0; r < trackCount; r++) {
          if (trackRight[r] < bestRight) { bestRight = trackRight[r]; bestR = r; }
        }
        chosen = bestR;
        placedX = Math.max(rawX, bestRight + halfW + 8);
      }
      n.x2d = placedX;
      n.y2d = trackYs[chosen];
      trackRight[chosen] = placedX + halfW;
    });

    const sortedUndated = undatedNodes.slice().sort((a, b) => a.doc.authority_rank - b.doc.authority_rank || a.id - b.id);
    const dockStartX = leftMargin + timelineW + undatedGap + 78;
    const maxPerCol = Math.max(1, Math.ceil(sortedUndated.length / Math.max(1, undatedCols)));
    const uStepY = Math.min(31, (bandBottom - bandTop - 24) / Math.max(1, maxPerCol - 1));
    sortedUndated.forEach((n, idx) => {
      n.t = 1.04;
      const col = Math.floor(idx / maxPerCol);
      const row = idx % maxPerCol;
      n.x2d = dockStartX + col * 136;
      n.y2d = bandTop + 18 + row * uStepY;
    });

    // ==================== 3D 椭圆银河星图坐标 ====================
    // A) 横向椭圆星系布局：扩容中央双环 + 7大地理区域按2025 GDP由内向外排布
    const centralAdvice = [];
    const nationalOutlines = [];
    const nationalSpecials = [];
    const byMacro = {};

    rawNodes.forEach(n => {
      const fw = n.doc.framework;
      if (n.macroId === "national") {
        if (fw === "central_advice") centralAdvice.push(n);
        else if (fw === "national_outline") nationalOutlines.push(n);
        else nationalSpecials.push(n);
      } else {
        (byMacro[n.macroId] = byMacro[n.macroId] || []).push(n);
      }
    });

    // 1. 银心核球：中央建议在原点，国家纲要在近核椭圆轨 (rx=68, rz=44)
    centralAdvice.forEach((n, i) => {
      const rx = centralAdvice.length > 1 ? 22 : 0;
      const rz = rx * GALAXY_ELLIPSE_RATIO;
      const ang = (i / Math.max(1, centralAdvice.length)) * Math.PI * 2;
      n.gx = Math.cos(ang) * rx;
      n.gz = Math.sin(ang) * rz;
    });
    nationalOutlines.forEach((n, i) => {
      const rx = 68, rz = Math.round(rx * GALAXY_ELLIPSE_RATIO);
      const ang = -Math.PI * 0.18 + (i / Math.max(1, nationalOutlines.length)) * Math.PI * 2;
      n.gx = Math.cos(ang) * rx;
      n.gz = Math.sin(ang) * rz;
    });

    // 2. 国家专项双扩容椭圆环 (rx=175 & rx=275)，彻底舒展39件中央专项文件
    nationalSpecials.sort((a, b) => a.domIdx - b.domIdx || a.id - b.id);
    const innerNatCount = Math.min(16, Math.round(nationalSpecials.length * 0.41));
    nationalSpecials.forEach((n, i) => {
      const isInner = i < innerNatCount;
      const ringN = isInner ? innerNatCount : Math.max(1, nationalSpecials.length - innerNatCount);
      const idxInRing = isInner ? i : (i - innerNatCount);
      const rx = isInner ? 175 : 275;
      const rz = Math.round(rx * GALAXY_ELLIPSE_RATIO);
      // 略带椭圆弧长微调，使星点视觉间距更均匀
      const ang = (idxInRing / ringN) * Math.PI * 2 + (isInner ? 0.14 : 0.34);
      n.gx = Math.cos(ang) * rx;
      n.gz = Math.sin(ang) * rz;
    });

    // 3. 7大区域椭圆星环（按2025区域GDP由内向外：华东 -> 华中 -> 华南 -> 华北 -> 西南 -> 西北 -> 东北）
    // 同一区域内，按省份GDP顺序均匀铺开在整条椭圆轨道上，同一省份多规划形成相邻星团亮弧
    const regionOrbits = [];
    const provClusters = [];
    MACRO_REGIONS.forEach(reg => {
      const list = byMacro[reg.id] || [];
      regionOrbits.push({ ...reg, count: list.length });
      if (!list.length) return;

      // 按省分组，并按省2025 GDP从高到低排序
      const provMap = new Map();
      list.forEach(n => {
        if (!provMap.has(n.provName)) provMap.set(n.provName, []);
        provMap.get(n.provName).push(n);
      });
      const provEntries = [...provMap.entries()].sort((a, b) => {
        const ra = (PROVINCE_INFO_MAP[a[0]] && PROVINCE_INFO_MAP[a[0]].rank) || 99;
        const rb = (PROVINCE_INFO_MAP[b[0]] && PROVINCE_INFO_MAP[b[0]].rank) || 99;
        return ra - rb;
      });

      // 为每个省按其规划件数分配椭圆弧段权重（保证单件省之间也有优雅间隙，多件省舒展不挤）
      const totalWeight = provEntries.reduce((acc, [, arr]) => acc + arr.length + 0.85, 0);
      let cursorAng = reg.phaseOffset;
      provEntries.forEach(([pName, arr]) => {
        arr.sort((a, b) => a.doc.authority_rank - b.doc.authority_rank || a.domIdx - b.domIdx || a.id - b.id);
        const segSpan = ((arr.length + 0.85) / totalWeight) * Math.PI * 2;
        const innerSpan = arr.length > 1
          ? Math.min(segSpan * 0.72, (arr.length - 1) * Math.min(0.22, 62 / reg.rx))
          : 0;
        const centerAng = cursorAng + segSpan * 0.5;
        const startAng = centerAng - innerSpan * 0.5;

        arr.forEach((n, idx) => {
          const ang = arr.length > 1 ? (startAng + (idx / (arr.length - 1)) * innerSpan) : centerAng;
          n.gx = Math.cos(ang) * reg.rx;
          n.gz = Math.sin(ang) * reg.rz;
        });

        provClusters.push({
          macroId: reg.id,
          provName: pName,
          rx: reg.rx,
          rz: reg.rz,
          startAng,
          endAng: startAng + innerSpan,
          midAng: centerAng,
          count: arr.length,
          tint: reg.tint
        });

        cursorAng += segSpan;
      });
    });

    // B) 纵向 9 大产业类别分层（消除横向椭圆轨道景深，侧视完全平铺在相机正交平面）
    const byDomain = Array.from({ length: DOMAIN_ORDER.length }, () => []);
    rawNodes.forEach(n => byDomain[n.domIdx].push(n));

    const tierStepY = 70; // 9层 => +280 .. -280
    const domainTiers = DOMAIN_ORDER.map((did, idx) => {
      const list = byDomain[idx];
      // 按全国(0) -> 区域GDP序 -> 省GDP排名从左到右排列
      list.sort((a, b) => a.macroRank - b.macroRank || a.gdpRank - b.gdpRank || a.doc.authority_rank - b.doc.authority_rank || a.id - b.id);
      const baseY = (4 - idx) * tierStepY;
      const twoRows = list.length > 16;
      const perRow = twoRows ? Math.ceil(list.length / 2) : list.length;
      const maxSpanX = 880;
      const stepX = perRow > 1 ? Math.min(54, maxSpanX / (perRow - 1)) : 0;

      list.forEach((n, i) => {
        const row = twoRows ? (i % 2) : 0;
        const col = twoRows ? Math.floor(i / 2) : i;
        const rowCount = twoRows ? Math.ceil((list.length - row) / 2) : list.length;
        const rowSpan = (rowCount - 1) * stepX;
        n.sideX = -rowSpan / 2 + col * stepX;
        n.sy = baseY + (twoRows ? (row === 0 ? 13 : -13) : 0);
        // 银河盘面轻微厚度（斜视呈现真实星系立体银盘，侧视丝滑展开至9层产业高度）
        n.gy = (4 - idx) * 9;
        // 权威层级决定星体星等大小
        const fw = n.doc.framework;
        if (fw === "central_advice") n.r3d = 15.0;
        else if (fw === "national_outline") n.r3d = 12.8;
        else if (fw === "provincial_outline") n.r3d = 8.4;
        else if (fw === "national_special") n.r3d = 7.8;
        else if (fw === "provincial_advice") n.r3d = 7.5;
        else n.r3d = 6.8;
      });

      return {
        id: did,
        label: getDomainMeta(did).label,
        color: getDomainMeta(did).color,
        y: baseY,
        count: list.length
      };
    });

    const nodeById = Object.fromEntries(rawNodes.map(n => [n.id, n]));
    const edges = allLinks.filter(e => nodeById[e.from_doc_id] && nodeById[e.to_doc_id]);

    model = {
      nodes: rawNodes,
      nodeById,
      edges,
      lanes,
      months,
      regionOrbits,
      provClusters,
      domainTiers,
      minTs: axisMin,
      maxTs: axisMax,
      datedCount: datedNodes.length,
      undatedCount: undatedNodes.length,
      leftMargin,
      timelineW,
      undatedGap,
      undatedW,
      topRuler,
      bandTop,
      bandBottom,
      worldW,
      worldH
    };

    if (panoState.selectedId && !nodeById[panoState.selectedId]) {
      panoState.selectedId = null;
      renderDetailCard();
    }
    updatePlaybackReadout();
  }

  function isNodeVisibleAtPlay(n) {
    if (panoState.mode === "3d") return true;
    if (panoState.playProgress >= 0.999) return true;
    if (n.undated) return false;
    return n.t <= panoState.playProgress;
  }

  function isNodeDimmedByLegend(n) {
    if (panoState.levelFilter === "all") return false;
    if (panoState.mode === "3d") {
      return n.doc.domain !== panoState.levelFilter;
    }
    return n.doc.framework !== panoState.levelFilter;
  }

  function getSelectedNeighborhood(targetId) {
    const selId = targetId || panoState.selectedId;
    if (!selId || !model.nodeById[selId]) return null;
    const up = new Set(), down = new Set(), edgeSet = new Set();
    model.edges.forEach(e => {
      if (e.to_doc_id === selId) { up.add(e.from_doc_id); edgeSet.add(e.id); }
      else if (e.from_doc_id === selId) { down.add(e.to_doc_id); edgeSet.add(e.id); }
    });
    return { selId, up, down, edgeSet };
  }

  function roundRectPath(ctx, x, y, w, h, r) {
    const rr = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.closePath();
  }

  function truncText(s, maxLen) {
    const str = String(s || "");
    return str.length > maxLen ? str.slice(0, maxLen - 1) + "…" : str;
  }

  // ==================== 视图 1: 无限长卷 ====================
  function drawScrollBackdrop(ctx, frameX, frameY, frameW, frameH) {
    const cfg = ensureScrollImage(panoState.scrollBg);
    ctx.save();
    roundRectPath(ctx, frameX, frameY, frameW, frameH, 8);
    ctx.clip();

    if (cfg.loaded && cfg.img && cfg.img.naturalWidth > 0) {
      const aspect = cfg.img.naturalWidth / cfg.img.naturalHeight;
      const tileW = Math.max(frameH * aspect, 800);
      let x = frameX;
      let flip = false;
      while (x < frameX + frameW + 2) {
        if (!flip) {
          ctx.drawImage(cfg.img, x, frameY, tileW, frameH);
        } else {
          ctx.save();
          ctx.translate(x + tileW, frameY);
          ctx.scale(-1, 1);
          ctx.drawImage(cfg.img, 0, 0, tileW, frameH);
          ctx.restore();
        }
        x += tileW - 1;
        flip = !flip;
      }
      ctx.fillStyle = cfg.veil;
      ctx.fillRect(frameX, frameY, frameW, frameH);
    } else {
      const g = ctx.createLinearGradient(frameX, frameY, frameX, frameY + frameH);
      g.addColorStop(0, "#ede5d2");
      g.addColorStop(0.5, "#e2eadf");
      g.addColorStop(1, "#e8dec6");
      ctx.fillStyle = g;
      ctx.fillRect(frameX, frameY, frameW, frameH);
    }
    ctx.restore();

    ctx.strokeStyle = "rgba(180, 138, 78, 0.7)";
    ctx.lineWidth = 2;
    roundRectPath(ctx, frameX, frameY, frameW, frameH, 8);
    ctx.stroke();
    ctx.strokeStyle = "rgba(214, 188, 142, 0.65)";
    ctx.lineWidth = 1;
    roundRectPath(ctx, frameX + 4, frameY + 4, frameW - 8, frameH - 8, 5);
    ctx.stroke();
  }

  function clampCam2D(W, H) {
    const cam = panoState.cam2d;
    const maxX = 22;
    const minX = Math.min(maxX, W - model.worldW * cam.zoom - 36);
    const maxY = 14;
    const minY = Math.min(maxY, H - model.worldH * cam.zoom - 56);
    cam.x = Math.max(minX, Math.min(maxX, cam.x));
    cam.y = Math.max(minY, Math.min(maxY, cam.y));
  }

  function drawScrollRoller(ctx, x, topY, height, remainingRatio, isLeftCap, dateLabel) {
    const capH = 14;
    const rodW = isLeftCap ? 11 : 14;
    const rollThick = isLeftCap ? 0 : Math.round(4 + Math.max(0, Math.min(1, remainingRatio)) * 16);

    ctx.save();
    ctx.fillStyle = "rgba(56, 36, 16, 0.24)";
    roundRectPath(ctx, x + (isLeftCap ? -2 : 4), topY + 3, rodW + rollThick + 8, height + 2, 5);
    ctx.fill();

    if (!isLeftCap && rollThick > 3) {
      const paperG = ctx.createLinearGradient(x, topY, x + rollThick, topY);
      paperG.addColorStop(0, "#d7c7a3");
      paperG.addColorStop(0.45, "#f3ead4");
      paperG.addColorStop(0.85, "#cdb88f");
      paperG.addColorStop(1, "#a68b5b");
      ctx.fillStyle = paperG;
      roundRectPath(ctx, x - 2, topY + 2, rollThick + 4, height - 4, 4);
      ctx.fill();
      ctx.strokeStyle = "rgba(139, 105, 52, 0.55)";
      ctx.lineWidth = 1;
      for (let lx = x + 3; lx < x + rollThick; lx += 3.5) {
        ctx.beginPath();
        ctx.moveTo(lx, topY + 5);
        ctx.lineTo(lx, topY + height - 5);
        ctx.stroke();
      }
    }

    const rodX = isLeftCap ? (x - rodW + 2) : (x + rollThick - 2);
    const woodG = ctx.createLinearGradient(rodX, topY, rodX + rodW, topY);
    woodG.addColorStop(0, "#3b2010");
    woodG.addColorStop(0.28, "#7c4a24");
    woodG.addColorStop(0.55, "#b57c46");
    woodG.addColorStop(0.82, "#5c3418");
    woodG.addColorStop(1, "#2c160a");
    ctx.fillStyle = woodG;
    roundRectPath(ctx, rodX, topY - 4, rodW, height + 8, 4);
    ctx.fill();

    const capW = rodW + 4;
    const capX = rodX - 2;
    const jadeG = ctx.createLinearGradient(capX, topY, capX + capW, topY);
    jadeG.addColorStop(0, "#b8a67c");
    jadeG.addColorStop(0.4, "#f4ebd3");
    jadeG.addColorStop(0.7, "#d9ca9f");
    jadeG.addColorStop(1, "#98845c");
    ctx.fillStyle = jadeG;
    roundRectPath(ctx, capX, topY - capH - 2, capW, capH, 4);
    ctx.fill();
    roundRectPath(ctx, capX, topY + height + 2, capW, capH, 4);
    ctx.fill();
    ctx.strokeStyle = "rgba(120, 92, 48, 0.65)";
    ctx.lineWidth = 1;
    roundRectPath(ctx, capX, topY - capH - 2, capW, capH, 4);
    ctx.stroke();
    roundRectPath(ctx, capX, topY + height + 2, capW, capH, 4);
    ctx.stroke();

    if (dateLabel) {
      ctx.font = "700 11.5px -apple-system,PingFang SC,sans-serif";
      const tw = ctx.measureText(dateLabel).width + 16;
      const bx = Math.max(24, rodX + rodW / 2 - tw / 2);
      const by = topY + height + capH + 10;
      roundRectPath(ctx, bx, by, tw, 22, 6);
      ctx.fillStyle = "#b91c1c";
      ctx.fill();
      ctx.strokeStyle = "#fef2f2";
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.fillStyle = "#ffffff";
      ctx.fillText(dateLabel, bx + 8, by + 15);
    }
    ctx.restore();
  }

  function draw2D(ctx, W, H) {
    const cam = panoState.cam2d;
    if (!cam.initialized) {
      const fitY = (H - 68) / model.worldH;
      const fitZ = Math.max(0.62, Math.min(1.16, fitY));
      cam.zoom = fitZ;
      cam.x = 22;
      cam.y = 14;
      cam.initialized = true;
    }
    clampCam2D(W, H);

    const stageBg = ctx.createLinearGradient(0, 0, 0, H);
    stageBg.addColorStop(0, "#ede6d6");
    stageBg.addColorStop(1, "#e5dcc8");
    ctx.fillStyle = stageBg;
    ctx.fillRect(0, 0, W, H);

    ctx.save();
    ctx.translate(cam.x, cam.y);
    ctx.scale(cam.zoom, cam.zoom);

    const { leftMargin, timelineW, undatedGap, undatedW, bandTop, bandBottom, months } = model;
    const scrollX = leftMargin - 46;
    const scrollY = 20;
    const scrollW = timelineW + (undatedW ? undatedGap + undatedW : 0) + 90;
    const scrollH = (bandBottom - scrollY) + 18;
    const scrollBottom = scrollY + scrollH;

    const isUnrolling = panoState.playProgress < 0.999;
    const unrollX = isUnrolling
      ? Math.max(scrollX + 26, Math.min(scrollX + scrollW, leftMargin + panoState.playProgress * timelineW + 26))
      : (scrollX + scrollW);

    drawScrollRoller(ctx, scrollX, scrollY, scrollH, 0, true, null);

    ctx.save();
    if (isUnrolling) {
      ctx.beginPath();
      ctx.rect(scrollX - 4, scrollY - 22, (unrollX - scrollX) + 6, scrollH + 110);
      ctx.clip();
    }

    drawScrollBackdrop(ctx, scrollX, scrollY, scrollW, scrollH);

    if (undatedW > 0) {
      const dx = leftMargin + timelineW + undatedGap - 10;
      roundRectPath(ctx, dx, bandTop - 8, undatedW + 14, (bandBottom - bandTop) + 14, 8);
      ctx.fillStyle = "rgba(255, 251, 235, 0.56)";
      ctx.fill();
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = "rgba(180, 83, 9, 0.65)";
      ctx.lineWidth = 1.3 / cam.zoom;
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "#92400e";
      ctx.font = `700 ${Math.max(11, Math.min(13, 12 / cam.zoom))}px -apple-system,PingFang SC,sans-serif`;
      ctx.fillText(`⏳ 待核实日期（${model.undatedCount}件）`, dx + 10, scrollBottom + 24);
    }

    const rulerY = scrollBottom + 10;
    ctx.strokeStyle = "rgba(160, 120, 62, 0.55)";
    ctx.lineWidth = 1.2 / cam.zoom;
    ctx.beginPath();
    ctx.moveTo(scrollX + 6, rulerY);
    ctx.lineTo(scrollX + scrollW - 6, rulerY);
    ctx.stroke();

    const monthCounts = {};
    model.nodes.forEach(n => {
      if (!n.undated && isNodeVisibleAtPlay(n) && !isNodeDimmedByLegend(n)) {
        const k = n.dateStr.slice(0, 7);
        monthCounts[k] = (monthCounts[k] || 0) + 1;
      }
    });
    const maxMC = Math.max(1, ...Object.values(monthCounts));

    months.forEach(m => {
      const mx = leftMargin + ((m.ts - model.minTs) / (model.maxTs - model.minTs)) * timelineW;
      ctx.strokeStyle = m.yearStart ? "rgba(180, 83, 9, 0.32)" : "rgba(71, 85, 105, 0.18)";
      ctx.lineWidth = (m.yearStart ? 1.4 : 0.8) / cam.zoom;
      ctx.beginPath();
      ctx.moveTo(mx, scrollY + 6);
      ctx.lineTo(mx, rulerY + 5);
      ctx.stroke();

      const lbl = m.label;
      const fs = Math.max(10.5, Math.min(13, 11.2 / cam.zoom));
      ctx.font = `${m.yearStart ? "700" : "600"} ${fs}px -apple-system,PingFang SC,sans-serif`;
      const tw = ctx.measureText(lbl).width + 10;
      const boxY = rulerY + 7;
      roundRectPath(ctx, mx - 2, boxY, tw, fs + 7, 4);
      ctx.fillStyle = m.yearStart ? "rgba(180, 83, 9, 0.9)" : "rgba(255, 252, 245, 0.92)";
      ctx.fill();
      ctx.strokeStyle = m.yearStart ? "#92400e" : "rgba(180, 145, 96, 0.55)";
      ctx.lineWidth = 0.9 / cam.zoom;
      ctx.stroke();
      ctx.fillStyle = m.yearStart ? "#fffbeb" : "#334155";
      ctx.fillText(lbl, mx + 3, boxY + fs + 1.5);

      const cnt = monthCounts[m.label] || 0;
      if (cnt > 0) {
        const barW = Math.max(16, (cnt / maxMC) * 44);
        const barY = boxY + fs + 11;
        roundRectPath(ctx, mx, barY, barW, 5, 2.5);
        ctx.fillStyle = "rgba(180, 83, 9, 0.45)";
        ctx.fill();
        ctx.fillStyle = "#78350f";
        ctx.font = "600 9.5px -apple-system,PingFang SC,sans-serif";
        ctx.fillText(`${cnt}件`, mx + barW + 4, barY + 6);
      }
    });

    const nb = getSelectedNeighborhood();
    const activeFocusId = panoState.selectedId || panoState.hoveredId;
    if (activeFocusId) {
      model.edges.forEach(e => {
        if (e.from_doc_id !== activeFocusId && e.to_doc_id !== activeFocusId) return;
        const fn = model.nodeById[e.from_doc_id];
        const tn = model.nodeById[e.to_doc_id];
        if (!fn || !tn || !isNodeVisibleAtPlay(fn) || !isNodeVisibleAtPlay(tn)) return;
        ctx.beginPath();
        const midX = (fn.x2d + tn.x2d) / 2;
        const arcLift = Math.min(90, Math.abs(tn.x2d - fn.x2d) * 0.14 + 24) * (fn.y2d <= tn.y2d ? -1 : 1);
        ctx.moveTo(fn.x2d, fn.y2d);
        ctx.quadraticCurveTo(midX, (fn.y2d + tn.y2d) / 2 + arcLift, tn.x2d, tn.y2d);
        ctx.strokeStyle = e.tier === "L1" ? "#059669" : (e.tier === "L2" ? "#2563eb" : "#d97706");
        ctx.lineWidth = 2.2 / Math.min(1.2, cam.zoom);
        ctx.globalAlpha = 0.88;
        ctx.stroke();
        ctx.globalAlpha = 1;
      });
    }

    hitBoxes = [];
    const zoom = cam.zoom;
    const drawOrder = model.nodes.filter(isNodeVisibleAtPlay).sort((a, b) => {
      const pa = (a.id === panoState.selectedId ? 3 : (a.id === panoState.hoveredId ? 2 : (a.doc.authority_rank <= 2 ? 1 : 0)));
      const pb = (b.id === panoState.selectedId ? 3 : (b.id === panoState.hoveredId ? 2 : (b.doc.authority_rank <= 2 ? 1 : 0)));
      return pa - pb;
    });

    drawOrder.forEach(n => {
      const meta = getLevelMeta(n.doc.framework);
      const col = meta.fill;
      const isSel = n.id === panoState.selectedId;
      const isHov = n.id === panoState.hoveredId;
      const isMilestone = n.doc.authority_rank <= 2;
      const isNeighbor = nb && (nb.up.has(n.id) || nb.down.has(n.id));
      const dimmed = (!n.matchesQ) || isNodeDimmedByLegend(n) || (nb && !isSel && !isNeighbor);
      let revealAlpha = 1;
      if (isUnrolling && !n.undated) {
        revealAlpha = Math.max(0.25, Math.min(1, (panoState.playProgress - n.t) / 0.032));
      }
      ctx.globalAlpha = (dimmed ? 0.18 : 1) * revealAlpha;

      if (zoom < 0.48) {
        const r = isMilestone ? 10.5 : (isSel || isHov ? 9.5 : 6.8);
        ctx.beginPath();
        ctx.arc(n.x2d, n.y2d, r + (isSel || isHov ? 4 : 2), 0, Math.PI * 2);
        ctx.fillStyle = "rgba(255, 255, 255, 0.72)";
        ctx.fill();
        ctx.beginPath();
        ctx.arc(n.x2d, n.y2d, r, 0, Math.PI * 2);
        ctx.fillStyle = col;
        ctx.fill();
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1.8;
        ctx.stroke();

        if (isSel || isHov || isNeighbor || isMilestone) {
          const fs = Math.round(11.5 / zoom);
          ctx.font = `700 ${fs}px -apple-system,PingFang SC,sans-serif`;
          const tw = ctx.measureText(n.compactLabel).width + 10;
          roundRectPath(ctx, n.x2d + r + 4, n.y2d - fs * 0.65, tw, fs * 1.35, 5);
          ctx.fillStyle = "rgba(255, 253, 248, 0.92)";
          ctx.fill();
          ctx.strokeStyle = col;
          ctx.lineWidth = 1.2 / zoom;
          ctx.stroke();
          ctx.fillStyle = "#0f172a";
          ctx.fillText(n.compactLabel, n.x2d + r + 9, n.y2d + fs * 0.34);
        }
        const sx = n.x2d * zoom + cam.x, sy = n.y2d * zoom + cam.y;
        const sr = Math.max(10, r * zoom + 5);
        hitBoxes.push({ id: n.id, x: sx - sr, y: sy - sr, w: sr * 2, h: sr * 2 });
      } else {
        const w = n.pillW;
        const h = isMilestone ? 25 : 22;
        const x = n.x2d - w / 2;
        const y = n.y2d - h / 2;

        ctx.save();
        ctx.shadowColor = isSel || isHov ? "rgba(15, 23, 42, 0.28)" : "rgba(15, 23, 42, 0.14)";
        ctx.shadowBlur = isSel || isHov ? 10 : 4;
        ctx.shadowOffsetY = 1.5;
        roundRectPath(ctx, x, y, w, h, h / 2);
        ctx.fillStyle = isSel ? col : (isMilestone ? meta.soft : "rgba(255, 253, 249, 0.93)");
        ctx.fill();
        ctx.restore();

        roundRectPath(ctx, x, y, w, h, h / 2);
        ctx.strokeStyle = isSel ? "#ffffff" : (isHov || isMilestone ? col : meta.stroke);
        ctx.lineWidth = isSel || isHov ? 2.1 : (isMilestone ? 1.8 : 1.25);
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(x + 11, y + h / 2, isMilestone ? 4.6 : 4, 0, Math.PI * 2);
        ctx.fillStyle = isSel ? "#ffffff" : col;
        ctx.fill();

        ctx.fillStyle = isSel ? "#ffffff" : (isMilestone ? meta.text : "#0f172a");
        ctx.font = `${isMilestone || isSel || isHov ? "700" : "600"} 11.2px -apple-system,PingFang SC,sans-serif`;
        ctx.fillText(n.compactLabel, x + 19, y + h / 2 + 4);

        hitBoxes.push({ id: n.id, x: x * zoom + cam.x, y: y * zoom + cam.y, w: w * zoom, h: h * zoom });
      }
      ctx.globalAlpha = 1;
    });

    ctx.restore();

    const curDateBadge = isUnrolling
      ? formatTs(model.minTs + panoState.playProgress * (model.maxTs - model.minTs))
      : null;
    drawScrollRoller(ctx, unrollX, scrollY, scrollH, isUnrolling ? (1 - panoState.playProgress) : 0, false, curDateBadge);

    ctx.restore();
    drawMinimap(W, H);
  }

  function drawMinimap(viewW, viewH) {
    const mm = document.getElementById("panoMinimap");
    if (!mm) return;
    mm.style.display = panoState.mode === "2d" ? "block" : "none";
    if (panoState.mode !== "2d") return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const mw = 216, mh = 64;
    if (mm.width !== mw * dpr || mm.height !== mh * dpr) {
      mm.width = mw * dpr; mm.height = mh * dpr;
      mm.style.width = `${mw}px`; mm.style.height = `${mh}px`;
    }
    const mctx = mm.getContext("2d");
    mctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    mctx.clearRect(0, 0, mw, mh);
    mctx.fillStyle = "rgba(15, 23, 42, 0.84)";
    roundRectPath(mctx, 0, 0, mw, mh, 8);
    mctx.fill();

    const sx = (mw - 12) / model.worldW;
    const sy = (mh - 12) / model.worldH;
    model.nodes.forEach(n => {
      if (!isNodeVisibleAtPlay(n) || isNodeDimmedByLegend(n)) return;
      mctx.fillStyle = n.id === panoState.selectedId ? "#facc15" : getNodeColor(n);
      mctx.fillRect(6 + n.x2d * sx - 1.5, 6 + n.y2d * sy - 1.5, 3, 3);
    });

    const cam = panoState.cam2d;
    const vx = (-cam.x / cam.zoom) * sx + 6;
    const vy = (-cam.y / cam.zoom) * sy + 6;
    const vw = (viewW / cam.zoom) * sx;
    const vh = (viewH / cam.zoom) * sy;
    mctx.strokeStyle = "#fbbf24";
    mctx.fillStyle = "rgba(251, 191, 36, 0.16)";
    mctx.lineWidth = 1.5;
    mctx.fillRect(vx, vy, vw, vh);
    mctx.strokeRect(vx, vy, vw, vh);
  }

  // ==================== 视图 2: 深空椭圆银河星图（中央扩容 + 7大区域 × 9大产业平滑形变） ====================
  function ensureStars3D() {
    if (stars3d && galaxyDust && nebulaPuffs) return;
    stars3d = [];
    galaxyDust = [];
    nebulaPuffs = [];
    let seed = 7919;
    const rnd = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };

    // 1) 深空恒星背景（不同色温：蓝白、暖金、淡紫、银白）
    const starTints = [
      [226, 232, 240],
      [191, 219, 254],
      [254, 243, 199],
      [233, 213, 255],
      [186, 230, 253]
    ];
    for (let i = 0; i < 320; i++) {
      const tint = starTints[i % starTints.length];
      stars3d.push({
        x: (rnd() - 0.5) * 4200,
        y: (rnd() - 0.5) * 2600,
        z: (rnd() - 0.5) * 4200,
        r: 0.45 + Math.pow(rnd(), 2.2) * 1.9,
        a: 0.22 + rnd() * 0.65,
        rgb: tint,
        sparkle: i % 19 === 0
      });
    }

    // 2) 四条椭圆对数旋臂星尘（完全匹配 GALAXY_ELLIPSE_RATIO = 0.65）
    for (let i = 0; i < 520; i++) {
      const arm = i % 4;
      const frac = Math.pow(rnd(), 0.78);
      const rad = 55 + frac * 845;
      const spread = (rnd() - 0.5) * (0.48 + frac * 0.42);
      const twist = frac * 3.35 + (arm * Math.PI) / 2 + spread;
      const ySpread = (1 - frac * 0.55) * 34;
      galaxyDust.push({
        x: Math.cos(twist) * rad,
        y: (rnd() - 0.5) * ySpread,
        z: Math.sin(twist) * rad * GALAXY_ELLIPSE_RATIO,
        r: 0.55 + Math.pow(rnd(), 1.8) * 1.85,
        a: (0.36 - frac * 0.22) * (0.55 + rnd() * 0.65),
        zone: frac < 0.28 ? 0 : (frac < 0.62 ? 1 : 2) // 0=金核 1=青蓝旋臂 2=紫蓝外缘
      });
    }

    // 3) 银河旋臂柔光星云团（赋予真实深空星云的层次感与氛围）
    for (let i = 0; i < 36; i++) {
      const arm = i % 4;
      const frac = 0.14 + (Math.floor(i / 4) / 9) * 0.78;
      const rad = frac * 820;
      const twist = frac * 3.35 + (arm * Math.PI) / 2;
      nebulaPuffs.push({
        x: Math.cos(twist) * rad,
        y: (rnd() - 0.5) * 18,
        z: Math.sin(twist) * rad * GALAXY_ELLIPSE_RATIO,
        radius: 120 + rnd() * 140,
        tint: frac < 0.34
          ? "rgba(251, 191, 36, 0.065)"
          : (arm % 2 === 0 ? "rgba(56, 189, 248, 0.055)" : "rgba(139, 92, 246, 0.055)")
      });
    }
  }

  function project3D(x, y, z, cam, W, H) {
    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
    const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const x1 = x * cy - z * sy;
    const z1 = x * sy + z * cy;
    const y2 = y * cp - z1 * sp;
    const z2 = y * sp + z1 * cp + cam.dist;
    if (z2 < 80) return null;
    const fov = Math.min(W, H) * 0.96;
    const scale = fov / z2;
    return {
      x: W * 0.5 + cam.panX + x1 * scale,
      y: H * 0.5 + cam.panY - y2 * scale,
      scale,
      depth: z2
    };
  }

  function drawStarFlare(ctx, x, y, len, color, alpha) {
    ctx.save();
    ctx.globalAlpha = alpha;
    const gH = ctx.createLinearGradient(x - len, y, x + len, y);
    gH.addColorStop(0, "rgba(255,255,255,0)");
    gH.addColorStop(0.5, color);
    gH.addColorStop(1, "rgba(255,255,255,0)");
    ctx.strokeStyle = gH;
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    ctx.moveTo(x - len, y);
    ctx.lineTo(x + len, y);
    ctx.stroke();

    const gV = ctx.createLinearGradient(x, y - len * 0.85, x, y + len * 0.85);
    gV.addColorStop(0, "rgba(255,255,255,0)");
    gV.addColorStop(0.5, color);
    gV.addColorStop(1, "rgba(255,255,255,0)");
    ctx.strokeStyle = gV;
    ctx.beginPath();
    ctx.moveTo(x, y - len * 0.85);
    ctx.lineTo(x, y + len * 0.85);
    ctx.stroke();
    ctx.restore();
  }

  function strokeEllipticalOrbit(ctx, rx, rz, cam, W, H, segs) {
    ctx.beginPath();
    let started = false;
    for (let s = 0; s <= segs; s++) {
      const ang = (s / segs) * Math.PI * 2;
      const p = project3D(Math.cos(ang) * rx, 0, Math.sin(ang) * rz, cam, W, H);
      if (!p) { started = false; continue; }
      if (!started) { ctx.moveTo(p.x, p.y); started = true; }
      else ctx.lineTo(p.x, p.y);
    }
    ctx.stroke();
  }

  function updatePresetButtonsUI() {
    const grp = document.getElementById("pano3dPresets");
    if (!grp) return;
    const p = Math.abs(panoState.cam3d.pitch);
    const active = p >= 1.12 ? "top" : (p <= 0.24 ? "side" : "oblique");
    grp.querySelectorAll(".pano-preset-btn").forEach(b => {
      b.classList.toggle("active", b.dataset.preset === active);
    });
  }

  function draw3D(ctx, W, H) {
    ensureStars3D();
    const cam = panoState.cam3d;
    if (!cam.initialized) {
      cam.yaw = PRESETS_3D.oblique.yaw;
      cam.pitch = PRESETS_3D.oblique.pitch;
      cam.dist = PRESETS_3D.oblique.dist;
      cam.panX = PRESETS_3D.oblique.panX;
      cam.panY = PRESETS_3D.oblique.panY;
      cam.initialized = true;
    }

    // 视角平滑形变系数：俯视(sideT=0) -> 斜视 -> 侧视(sideT=1)
    const sideT = 1 - smoothstep(0.14, 0.96, Math.abs(cam.pitch));
    const galaxyAlpha = 1 - smoothstep(0.12, 0.72, sideT);
    const industryAlpha = smoothstep(0.28, 0.88, sideT);
    const cy = Math.cos(cam.yaw);
    const sy = Math.sin(cam.yaw);

    // 1) 深邃宇宙背景 + 远景双色星云辉光（离屏缓存，尺寸未变时单次 blit）
    if (!draw3D._bgCanvas || draw3D._bgW !== W || draw3D._bgH !== H) {
      const oc = document.createElement("canvas");
      oc.width = W; oc.height = H;
      const octx = oc.getContext("2d");
      const bg = octx.createRadialGradient(W * 0.5, H * 0.48, 20, W * 0.5, H * 0.5, Math.max(W, H) * 0.85);
      bg.addColorStop(0, "#0b132b");
      bg.addColorStop(0.42, "#050918");
      bg.addColorStop(0.78, "#020510");
      bg.addColorStop(1, "#010208");
      octx.fillStyle = bg;
      octx.fillRect(0, 0, W, H);

      const neb1 = octx.createRadialGradient(W * 0.24, H * 0.30, 10, W * 0.24, H * 0.30, W * 0.44);
      neb1.addColorStop(0, "rgba(30, 64, 175, 0.14)");
      neb1.addColorStop(0.55, "rgba(14, 116, 144, 0.05)");
      neb1.addColorStop(1, "rgba(0, 0, 0, 0)");
      octx.fillStyle = neb1;
      octx.fillRect(0, 0, W, H);

      const neb2 = octx.createRadialGradient(W * 0.78, H * 0.68, 10, W * 0.78, H * 0.68, W * 0.46);
      neb2.addColorStop(0, "rgba(109, 40, 217, 0.13)");
      neb2.addColorStop(0.5, "rgba(180, 83, 9, 0.045)");
      neb2.addColorStop(1, "rgba(0, 0, 0, 0)");
      octx.fillStyle = neb2;
      octx.fillRect(0, 0, W, H);
      draw3D._bgCanvas = oc; draw3D._bgW = W; draw3D._bgH = H;
    }
    ctx.drawImage(draw3D._bgCanvas, 0, 0, W, H);

    // 2) 深空背景星海
    stars3d.forEach(st => {
      const p = project3D(st.x, st.y, st.z, cam, W, H);
      if (!p || p.x < -4 || p.x > W + 4 || p.y < -4 || p.y > H + 4) return;
      ctx.fillStyle = `rgba(${st.rgb[0]}, ${st.rgb[1]}, ${st.rgb[2]}, ${st.a})`;
      ctx.beginPath();
      ctx.arc(p.x, p.y, st.r, 0, Math.PI * 2);
      ctx.fill();
      if (st.sparkle && st.r > 1.2) {
        drawStarFlare(ctx, p.x, p.y, st.r * 4.5, `rgba(${st.rgb[0]}, ${st.rgb[1]}, ${st.rgb[2]}, 0.75)`, st.a * 0.65);
      }
    });

    const focusId = panoState.selectedId || panoState.hoveredId;
    const focusNode = focusId ? model.nodeById[focusId] : null;
    const focusMacroId = focusNode ? focusNode.macroId : null;

    // 3) 椭圆银河系星云盘面、旋臂与7大区域椭圆轨道（随 galaxyAlpha 丝滑淡入淡出）
    if (galaxyAlpha > 0.01) {
      ctx.save();

      // 3a. 银河旋臂柔光星云团（additive 叠加感）
      ctx.globalCompositeOperation = "lighter";
      nebulaPuffs.forEach(pf => {
        const p = project3D(pf.x, pf.y, pf.z, cam, W, H);
        if (!p || p.x < -200 || p.x > W + 200 || p.y < -200 || p.y > H + 200) return;
        const rad = Math.max(24, pf.radius * p.scale);
        const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, rad);
        g.addColorStop(0, pf.tint);
        g.addColorStop(1, "rgba(0,0,0,0)");
        ctx.globalAlpha = galaxyAlpha;
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(p.x, p.y, rad, 0, Math.PI * 2);
        ctx.fill();
      });

      // 3b. 银心核球宏大光晕（覆盖扩容后的中央核心区域）
      const sunP = project3D(0, 0, 0, cam, W, H);
      if (sunP) {
        const bulgeR = Math.max(60, 290 * sunP.scale);
        const bulgeG = ctx.createRadialGradient(sunP.x, sunP.y, 4, sunP.x, sunP.y, bulgeR);
        bulgeG.addColorStop(0, `rgba(255, 250, 220, ${0.46 * galaxyAlpha})`);
        bulgeG.addColorStop(0.18, `rgba(251, 191, 36, ${0.24 * galaxyAlpha})`);
        bulgeG.addColorStop(0.46, `rgba(217, 119, 6, ${0.10 * galaxyAlpha})`);
        bulgeG.addColorStop(0.76, `rgba(56, 189, 248, ${0.045 * galaxyAlpha})`);
        bulgeG.addColorStop(1, "rgba(0, 0, 0, 0)");
        ctx.globalAlpha = 1;
        ctx.fillStyle = bulgeG;
        ctx.beginPath();
        ctx.arc(sunP.x, sunP.y, bulgeR, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalCompositeOperation = "source-over";
      ctx.globalAlpha = 1;

      // 3c. 四条椭圆旋臂星尘粒子
      galaxyDust.forEach(d => {
        const p = project3D(d.x, d.y, d.z, cam, W, H);
        if (!p || p.x < -8 || p.x > W + 8 || p.y < -8 || p.y > H + 8) return;
        const color = d.zone === 0
          ? `rgba(254, 240, 170, ${d.a * galaxyAlpha})`
          : (d.zone === 1
            ? `rgba(147, 197, 253, ${d.a * galaxyAlpha})`
            : `rgba(196, 181, 253, ${d.a * galaxyAlpha})`);
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(p.x, p.y, Math.max(0.6, d.r * p.scale * 1.15), 0, Math.PI * 2);
        ctx.fill();
      });

      // 3d. 中央扩容椭圆星环（银心伴星环 rx=68 + 国家专项双扩容环 rx=175, 275）
      const natFocus = focusMacroId === "national";
      [
        { rx: 68,  w: 1.2, alpha: natFocus ? 0.62 : 0.34, col: "253, 224, 71" },
        { rx: 175, w: 1.0, alpha: natFocus ? 0.50 : 0.22, col: "251, 191, 36" },
        { rx: 275, w: 1.1, alpha: natFocus ? 0.54 : 0.24, col: "96, 165, 250" }
      ].forEach(ring => {
        ctx.strokeStyle = `rgba(${ring.col}, ${ring.alpha * galaxyAlpha})`;
        ctx.lineWidth = ring.w;
        strokeEllipticalOrbit(ctx, ring.rx, Math.round(ring.rx * GALAXY_ELLIPSE_RATIO), cam, W, H, 72);
      });

      // 中央专项区标注
      const natLblP = project3D(275 + 10, 0, -Math.round(275 * GALAXY_ELLIPSE_RATIO) * 0.25, cam, W, H);
      if (natLblP && galaxyAlpha > 0.28) {
        ctx.fillStyle = `rgba(253, 224, 71, ${0.78 * galaxyAlpha})`;
        ctx.font = "600 10.5px -apple-system,PingFang SC,sans-serif";
        ctx.fillText("✦ 全国中枢 · 国家专项双环", natLblP.x + 6, natLblP.y);
      }

      // 3e. 7大地理区域椭圆轨道（华东→华中→华南→华北→西南→西北→东北）
      model.regionOrbits.forEach(reg => {
        const isFocusReg = focusMacroId && focusMacroId === reg.id;
        ctx.strokeStyle = isFocusReg
          ? reg.tint.replace(", 1)", `, ${0.78 * galaxyAlpha})`)
          : reg.tint.replace(", 1)", `, ${(reg.rank <= 3 ? 0.26 : 0.17) * galaxyAlpha})`);
        ctx.lineWidth = isFocusReg ? 2.1 : (reg.rank <= 3 ? 1.15 : 0.9);
        strokeEllipticalOrbit(ctx, reg.rx, reg.rz, cam, W, H, 84);

        // 区域名称 + 2025 GDP 标牌（均匀错落排布在各椭圆轨道外缘）
        const lx = Math.cos(reg.labelAngle) * (reg.rx + 12);
        const lz = Math.sin(reg.labelAngle) * (reg.rz + 10);
        const lp = project3D(lx, 0, lz, cam, W, H);
        if (lp && lp.x > 12 && lp.x < W - 90 && lp.y > 18 && lp.y < H - 36) {
          const txt = `${reg.name} · ${reg.gdp.toFixed(1)}万亿`;
          ctx.font = `${isFocusReg ? "700" : "600"} ${isFocusReg ? 12 : 10.8}px -apple-system,PingFang SC,sans-serif`;
          const tw = ctx.measureText(txt).width + 12;
          const bx = lp.x - tw * 0.5, by = lp.y - 10;
          roundRectPath(ctx, bx, by, tw, 19, 9.5);
          ctx.fillStyle = isFocusReg
            ? `rgba(15, 23, 42, ${0.88 * galaxyAlpha})`
            : `rgba(8, 15, 34, ${0.68 * galaxyAlpha})`;
          ctx.fill();
          ctx.strokeStyle = reg.tint.replace(", 1)", `, ${(isFocusReg ? 0.85 : 0.36) * galaxyAlpha})`);
          ctx.lineWidth = isFocusReg ? 1.3 : 0.8;
          ctx.stroke();
          ctx.fillStyle = isFocusReg
            ? `rgba(255, 255, 255, ${0.98 * galaxyAlpha})`
            : reg.tint.replace(", 1)", `, ${0.90 * galaxyAlpha})`);
          ctx.fillText(txt, bx + 6, by + 13.5);
        }
      });

      // 3f. 同一省份多规划的星弧微光连线
      model.provClusters.forEach(cl => {
        if (cl.count <= 1) return;
        const isFoc = focusNode && focusNode.provName === cl.provName;
        ctx.beginPath();
        const segs = Math.max(8, cl.count * 4);
        let aStart = false;
        for (let s = 0; s <= segs; s++) {
          const ang = lerp(cl.startAng - 0.025, cl.endAng + 0.025, s / segs);
          const p = project3D(Math.cos(ang) * cl.rx, 0, Math.sin(ang) * cl.rz, cam, W, H);
          if (!p) { aStart = false; continue; }
          if (!aStart) { ctx.moveTo(p.x, p.y); aStart = true; }
          else ctx.lineTo(p.x, p.y);
        }
        ctx.strokeStyle = isFoc
          ? `rgba(253, 224, 71, ${0.95 * galaxyAlpha})`
          : cl.tint.replace(", 1)", `, ${0.42 * galaxyAlpha})`);
        ctx.lineWidth = isFoc ? 3.0 : 1.9;
        ctx.stroke();
      });

      ctx.restore();
    }

    // 4) 侧视 9 大产业类别分层带（随 industryAlpha 丝滑淡入，完全平铺在相机正交平面）
    if (industryAlpha > 0.01) {
      ctx.save();
      const bandHalfW = 490;
      const pTopL = project3D(-bandHalfW * cy, 325, bandHalfW * sy, cam, W, H);
      const pTopR = project3D(bandHalfW * cy, 325, -bandHalfW * sy, cam, W, H);
      if (pTopL && pTopR) {
        ctx.fillStyle = `rgba(148, 163, 184, ${0.78 * industryAlpha})`;
        ctx.font = "600 11px -apple-system,PingFang SC,sans-serif";
        ctx.fillText("◀ 全国中枢 · 华东 · 华中 · 华南 · 华北 · 西南 · 西北 · 东北（已消除椭圆轨道景深）▶", (pTopL.x + pTopR.x) / 2 - 225, Math.max(24, pTopL.y - 6));
      }

      model.domainTiers.forEach(tier => {
        const pL = project3D(-bandHalfW * cy, tier.y, bandHalfW * sy, cam, W, H);
        const pR = project3D(bandHalfW * cy, tier.y, -bandHalfW * sy, cam, W, H);
        if (!pL || !pR) return;
        const bandH = Math.max(28, 62 * pL.scale);
        const isLegendAct = panoState.levelFilter === tier.id;

        roundRectPath(ctx, pL.x - 16, pL.y - bandH / 2, (pR.x - pL.x) + 32, bandH, 8);
        ctx.fillStyle = isLegendAct
          ? `rgba(30, 41, 59, ${0.65 * industryAlpha})`
          : `rgba(15, 23, 42, ${0.36 * industryAlpha})`;
        ctx.fill();
        ctx.strokeStyle = isLegendAct
          ? tier.color
          : `rgba(148, 163, 184, ${0.15 * industryAlpha})`;
        ctx.globalAlpha = isLegendAct ? industryAlpha : 1;
        ctx.lineWidth = isLegendAct ? 1.4 : 0.8;
        ctx.stroke();
        ctx.globalAlpha = 1;

        const tagX = Math.max(14, pL.x - 108);
        ctx.beginPath();
        ctx.arc(tagX + 6, pL.y, 4.2, 0, Math.PI * 2);
        ctx.fillStyle = tier.color;
        ctx.globalAlpha = industryAlpha;
        ctx.fill();
        ctx.fillStyle = "#f1f5f9";
        ctx.font = "700 11.5px -apple-system,PingFang SC,sans-serif";
        ctx.fillText(tier.label, tagX + 15, pL.y + 4);
        ctx.fillStyle = "#94a3b8";
        ctx.font = "500 10.5px -apple-system,PingFang SC,sans-serif";
        ctx.fillText(`${tier.count}`, tagX + 66, pL.y + 4);
        ctx.globalAlpha = 1;
      });
      ctx.restore();
    }

    // 5) 动态插值计算每个规划星体的实时 3D 坐标并投影
    const nb = getSelectedNeighborhood();
    const projected = [];
    const projMap = {};

    model.nodes.forEach(n => {
      const sideWorldX = n.sideX * cy;
      const sideWorldZ = -n.sideX * sy;
      const wx = lerp(n.gx, sideWorldX, sideT);
      const wy = lerp(n.gy, n.sy, sideT);
      const wz = lerp(n.gz, sideWorldZ, sideT);
      const p = project3D(wx, wy, wz, cam, W, H);
      if (!p) return;
      projected.push({ n, p, wx, wy, wz });
      projMap[n.id] = p;
    });

    // 6) 政策传导星光连线（聚焦/悬停高亮全部关联，平时仅以极柔和丝光呈现核心L1脉络）
    model.edges.forEach(e => {
      const p1 = projMap[e.from_doc_id], p2 = projMap[e.to_doc_id];
      if (!p1 || !p2) return;
      const isRel = focusId && (e.from_doc_id === focusId || e.to_doc_id === focusId);
      if (!isRel && e.tier !== "L1") return;
      ctx.beginPath();
      const mx = (p1.x + p2.x) / 2;
      const my = (p1.y + p2.y) / 2 - (isRel ? 28 : 8);
      ctx.moveTo(p1.x, p1.y);
      ctx.quadraticCurveTo(mx, my, p2.x, p2.y);
      if (isRel) {
        ctx.strokeStyle = e.tier === "L1" ? "#34d399" : (e.tier === "L2" ? "#60a5fa" : "#fbbf24");
        ctx.lineWidth = 2.0;
        ctx.globalAlpha = 0.92;
      } else {
        ctx.strokeStyle = "rgba(148, 163, 184, 0.11)";
        ctx.lineWidth = 0.7;
        ctx.globalAlpha = 0.45 * (1 - sideT * 0.7);
      }
      ctx.stroke();
      ctx.globalAlpha = 1;
    });

    // 7) 按景深从远到近绘制恒星节点（星光辉晕 + 白炽星核 + 十字星芒）
    projected.sort((a, b) => b.p.depth - a.p.depth);
    hitBoxes = [];
    const labelRects = [];

    projected.forEach(({ n, p }) => {
      const dm = getDomainMeta(n.doc.domain);
      const col = dm.color;
      const isSel = n.id === panoState.selectedId;
      const isHov = n.id === panoState.hoveredId;
      const isSunCore = n.doc.framework === "central_advice" || n.doc.framework === "national_outline";
      const isProvOutline = n.doc.framework === "provincial_outline";
      const isNeighbor = nb && (nb.up.has(n.id) || nb.down.has(n.id));
      const dimmed = (!n.matchesQ) || isNodeDimmedByLegend(n) || (nb && !isSel && !isNeighbor);
      const r = Math.max(3.6, n.r3d * p.scale * 1.15);

      ctx.globalAlpha = dimmed ? 0.14 : 1;

      // 柔和恒星光晕
      const haloR = r * (isSel ? 3.8 : (isSunCore ? 3.6 : (isHov ? 3.2 : 2.5)));
      const grad = ctx.createRadialGradient(p.x, p.y, r * 0.12, p.x, p.y, haloR);
      grad.addColorStop(0, isSel ? "#ffffff" : (isSunCore ? "#fef9c3" : "#ffffff"));
      grad.addColorStop(0.28, isSel ? "#fde047" : (isSunCore ? "#fbbf24" : col));
      grad.addColorStop(0.62, isSunCore ? "rgba(245, 158, 11, 0.25)" : dm.glow.replace(/0\.\d+\)/, "0.18)"));
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(p.x, p.y, haloR, 0, Math.PI * 2);
      ctx.fill();

      // 十字星芒（银心核心、省级纲要亮星、悬停与选中节点）
      if (!dimmed && (isSunCore || isSel || isHov || (isProvOutline && p.scale > 0.62))) {
        const flareLen = r * (isSunCore ? 3.6 : (isSel || isHov ? 3.2 : 2.0));
        drawStarFlare(ctx, p.x, p.y, flareLen, isSunCore || isSel ? "#fef08a" : "#e2e8f0", isSunCore || isSel ? 0.92 : 0.45);
      }

      // 省级纲要与选中态精致星环
      if (isProvOutline || isSel) {
        ctx.beginPath();
        ctx.arc(p.x, p.y, r + (isSel ? 3.0 : 2.0), 0, Math.PI * 2);
        ctx.strokeStyle = isSel ? "#fef08a" : "rgba(248, 250, 252, 0.35)";
        ctx.lineWidth = isSel ? 1.4 : 0.9;
        ctx.stroke();
      }

      // 恒星核心（通透白炽中心 + 产业色外缘）
      const coreG = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, r);
      coreG.addColorStop(0, "#ffffff");
      coreG.addColorStop(0.55, isSunCore ? "#fef08a" : "#f8fafc");
      coreG.addColorStop(1, isSunCore ? "#f59e0b" : col);
      ctx.beginPath();
      ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
      ctx.fillStyle = coreG;
      ctx.fill();

      const hr = Math.max(10, r + 5);
      hitBoxes.push({ id: n.id, x: p.x - hr, y: p.y - hr, w: hr * 2, h: hr * 2 });

      const mustLabel = isSel || isHov || isNeighbor || isSunCore;
      const showMinorLabel = !dimmed && (
        (sideT > 0.65 && p.scale > 0.56) ||
        (sideT <= 0.65 && isProvOutline && p.scale > 0.50)
      );
      if (mustLabel || showMinorLabel) {
        const lbl = truncText(n.compactLabel, 8);
        const lw = lbl.length * 10.2 + 12;
        const candidates = isSunCore
          ? (n.framework === "central_advice"
              ? [{ x: p.x - lw / 2, y: p.y - r - 28 }, { x: p.x + r + 10, y: p.y - r - 24 }]
              : [{ x: p.x - lw / 2, y: p.y + r + 14 }, { x: p.x - r - lw - 10, y: p.y + r + 10 }])
          : [
              { x: p.x + r + 5, y: p.y - 8 },
              { x: p.x + r + 5, y: p.y + r + 4 },
              { x: p.x - r - lw - 4, y: p.y - 8 },
              { x: p.x - lw / 2, y: p.y - r - 20 }
            ];
        const hitsAny = (cx, cy) => labelRects.some(rc => !(cx + lw < rc.x || cx > rc.x + rc.w || cy + 16 < rc.y || cy > rc.y + rc.h));
        let chosen = candidates.find(c => !hitsAny(c.x, c.y));
        if (!chosen && mustLabel) chosen = candidates[1];
        if (chosen) {
          const lx = chosen.x, ly = chosen.y;
          labelRects.push({ x: lx, y: ly, w: lw, h: 16 });
          if (isSel || isHov || isSunCore) {
            roundRectPath(ctx, lx - 4, ly - 1, lw + 4, 18, 5);
            ctx.fillStyle = isSel ? "rgba(185, 28, 28, 0.92)" : (isHov ? "rgba(15, 23, 42, 0.90)" : "rgba(8, 15, 34, 0.80)");
            ctx.fill();
          }
          ctx.fillStyle = isSel ? "#ffffff" : (isSunCore ? "#fef08a" : "#e2e8f0");
          ctx.font = `${mustLabel ? "700" : "500"} 10.8px -apple-system,PingFang SC,sans-serif`;
          ctx.fillText(lbl, lx, ly + 12);
        }
      }
      ctx.globalAlpha = 1;
    });

    // 右上角轻量视角状态标尺
    if (!panoState.selectedId) {
      const modeText = sideT < 0.18
        ? "🪐 俯视银河 · 椭圆星系（中央双环 + 7大区域按GDP由内向外）"
        : (sideT > 0.82
          ? "📊 侧视产业 · 纵向 9 大产业类别分层（零轨道景深）"
          : `✨ 立体斜视 · 俯仰过渡 ${Math.round(sideT * 100)}%（上下拖拽平滑切换）`);
      ctx.font = "600 11.5px -apple-system,PingFang SC,sans-serif";
      const tw = ctx.measureText(modeText).width + 20;
      const bx = W - tw - 16, by = 14;
      roundRectPath(ctx, bx, by, tw, 26, 8);
      ctx.fillStyle = "rgba(8, 15, 34, 0.78)";
      ctx.fill();
      ctx.strokeStyle = "rgba(148, 163, 184, 0.28)";
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = "#e2e8f0";
      ctx.fillText(modeText, bx + 10, by + 17);
    }

    updatePresetButtonsUI();

    const mm = document.getElementById("panoMinimap");
    if (mm) mm.style.display = "none";
  }

  // ==================== 主渲染调度 ====================
  function renderPanorama() {
    const canvas = document.getElementById("panoCanvas");
    if (!canvas) return;
    const stage = canvas.parentElement;
    if (!stage) return;
    const W = stage.clientWidth;
    const H = stage.clientHeight;
    if (W < 40 || H < 40) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
      canvas.style.width = `${W}px`;
      canvas.style.height = `${H}px`;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    if (panoState.mode === "2d") draw2D(ctx, W, H);
    else draw3D(ctx, W, H);
  }

  function pickNodeAt(sx, sy) {
    for (let i = hitBoxes.length - 1; i >= 0; i--) {
      const b = hitBoxes[i];
      if (sx >= b.x && sx <= b.x + b.w && sy >= b.y && sy <= b.y + b.h) return b.id;
    }
    return null;
  }

  function formatRegionGdpBadge(n) {
    if (n.gdpRank > 0 && n.gdpVal !== null) {
      return `<span style="font-size:10.5px;padding:1px 6px;border-radius:99px;background:#fffbeb;color:#92400e;border:1px solid #fde68a;font-weight:600;">${escapeHTML(n.macroName)} · 2025 GDP #${n.gdpRank} (${n.gdpVal.toFixed(2)}万亿)</span>`;
    }
    return `<span style="font-size:10.5px;padding:1px 6px;border-radius:99px;background:#fef2f2;color:#991b1b;border:1px solid #fecaca;font-weight:600;">银心中枢 · 全国核心</span>`;
  }

  function renderTooltip(nodeId, clientX, clientY) {
    const tip = document.getElementById("panoTooltip");
    if (!tip) return;
    if (!nodeId || !model.nodeById[nodeId]) { tip.style.display = "none"; return; }
    const n = model.nodeById[nodeId];
    const d = n.doc;
    const lv = getLevelMeta(d.framework);
    const dm = getDomainMeta(d.domain);
    const nb = getSelectedNeighborhood(d.id);
    const upCnt = nb ? nb.up.size : 0;
    const dnCnt = nb ? nb.down.size : 0;
    const validDocNo = d.doc_no && d.doc_no !== "待核实" && d.doc_no !== "—";
    const extraDate = (d.pass_date && YMD_RE.test(d.pass_date) && d.pass_date !== n.dateStr)
      ? ` · <strong style="color:#0f172a;">通过日：</strong>${escapeHTML(d.pass_date)}`
      : ((d.sign_date && YMD_RE.test(d.sign_date) && d.sign_date !== n.dateStr) ? ` · <strong style="color:#0f172a;">落款日：</strong>${escapeHTML(d.sign_date)}` : "");
    const summary = d.summary ? truncText(d.summary, 92) : "";

    tip.innerHTML = `
      <div style="display:flex;flex-wrap:wrap;align-items:center;gap:5px;margin-bottom:6px;">
        <span style="display:inline-flex;align-items:center;gap:4px;font-size:10.5px;font-weight:700;padding:1px 7px;border-radius:99px;background:${lv.soft};color:${lv.text};border:1px solid ${lv.stroke};">
          <span style="width:6px;height:6px;border-radius:50%;background:${lv.fill};"></span>${escapeHTML(lv.label)}
        </span>
        <span style="display:inline-flex;align-items:center;gap:4px;font-size:10.5px;padding:1px 6px;border-radius:99px;background:#f1f5f9;color:#334155;font-weight:600;">
          <span style="width:6px;height:6px;border-radius:50%;background:${dm.color};"></span>${escapeHTML(dm.label)}
        </span>
        ${panoState.mode === "3d" ? formatRegionGdpBadge(n) : (d.region ? `<span style="font-size:10.5px;color:#64748b;">${escapeHTML(d.region)}</span>` : "")}
        ${n.hasSup ? `<span style="font-size:10.5px;padding:1px 6px;border-radius:99px;background:#fffbeb;color:#b45309;border:1px solid #fde68a;font-weight:600;">🖼 ${n.supCount}份图解/解读</span>` : ""}
      </div>
      <div style="font-weight:700;font-size:13px;color:#0f172a;line-height:1.42;margin-bottom:6px;">${escapeHTML(d.title)}</div>
      <div style="font-size:11.5px;color:#475569;display:flex;flex-direction:column;gap:3px;line-height:1.45;">
        <div><strong style="color:#0f172a;">${escapeHTML(n.dateTag)}：</strong>${escapeHTML(n.dateStr)}${extraDate}</div>
        ${validDocNo ? `<div><strong style="color:#0f172a;">文号：</strong>${escapeHTML(d.doc_no)}</div>` : ""}
        ${d.issuer && d.issuer !== "待核实" ? `<div><strong style="color:#0f172a;">发布机构：</strong>${escapeHTML(truncText(d.issuer, 34))}</div>` : ""}
        <div><strong style="color:#0f172a;">体量与衔接：</strong>${d.article_count} 章 · 上位依据 ${upCnt} 件 · 下位承接 ${dnCnt} 件</div>
      </div>
      ${summary ? `<div style="margin-top:6px;padding-top:6px;border-top:1px dashed #e2e8f0;font-size:11.5px;color:#64748b;line-height:1.5;">${escapeHTML(summary)}</div>` : ""}
      <div style="margin-top:6px;font-size:10.5px;color:#94a3b8;">点击固定详情卡片并高亮政策传导链</div>
    `;

    tip.style.display = "block";
    const stageRect = document.getElementById("panoCanvas").getBoundingClientRect();
    const tipW = tip.offsetWidth || 320;
    const tipH = tip.offsetHeight || 190;
    let tx = clientX - stageRect.left + 16;
    let ty = clientY - stageRect.top + 14;
    if (tx + tipW > stageRect.width - 10) tx = Math.max(10, clientX - stageRect.left - tipW - 14);
    if (ty + tipH > stageRect.height - 10) ty = Math.max(10, stageRect.height - tipH - 12);
    tip.style.left = `${tx}px`;
    tip.style.top = `${ty}px`;
  }

  function renderDetailCard() {
    const card = document.getElementById("panoDetailCard");
    if (!card) return;
    const n = panoState.selectedId ? model.nodeById[panoState.selectedId] : null;
    if (!n) { card.classList.remove("open"); return; }
    const d = n.doc;
    const nb = getSelectedNeighborhood();
    const upCnt = nb ? nb.up.size : 0;
    const dnCnt = nb ? nb.down.size : 0;
    const lvMeta = getLevelMeta(d.framework);
    const dmMeta = getDomainMeta(d.domain);
    const gdpLine = n.gdpRank > 0 && n.gdpVal !== null
      ? `<div><strong>星系轨道：</strong>${escapeHTML(n.macroName)}星环（区域总GDP ${n.macroGdp.toFixed(2)}万亿）· ${escapeHTML(n.provName)} 2025 GDP #${n.gdpRank}（${n.gdpVal.toFixed(2)}万亿）</div>`
      : `<div><strong>星系轨道：</strong>银心中枢 · 全国核心轨道</div>`;

    card.innerHTML = `
      <div class="pano-detail-head">
        <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">
          <span class="pill fw-badge-${escapeHTML(d.framework)}">${escapeHTML(lvMeta.label)}</span>
          <span style="display:inline-flex;align-items:center;gap:4px;font-size:10.5px;padding:1px 7px;border-radius:99px;background:#f1f5f9;color:#334155;font-weight:600;">
            <span style="width:6px;height:6px;border-radius:50%;background:${dmMeta.color};"></span>${escapeHTML(dmMeta.label)}
          </span>
        </div>
        <button type="button" class="mini-btn" onclick="panoClearSelection()">✕</button>
      </div>
      <h3 class="pano-detail-title">${escapeHTML(d.title)}</h3>
      <div class="pano-detail-meta">
        <div><strong>${escapeHTML(n.dateTag)}：</strong>${escapeHTML(n.dateStr)}</div>
        ${panoState.mode === "3d" ? gdpLine : ""}
        <div><strong>发布机构：</strong>${escapeHTML(d.issuer || "—")}</div>
        <div><strong>文号：</strong>${escapeHTML(d.doc_no || "—")} · <strong>地区：</strong>${escapeHTML(d.region || "全国")}</div>
        <div><strong>体量与传导：</strong>${d.article_count} 章 · 上位依据 ${upCnt} 件 · 下位承接 ${dnCnt} 件</div>
      </div>
      ${d.summary ? `<p class="pano-detail-sum">${escapeHTML(d.summary)}</p>` : ""}
      <div class="pano-detail-actions">
        <button type="button" class="mini-btn primary" onclick="panoOpenDoc(${d.id}, 'detail')">📄 阅读原文</button>
        ${n.hasSup ? `<button type="button" class="mini-btn" style="border-color:#fde68a;background:#fffbeb;color:#b45309;" onclick="panoOpenDoc(${d.id}, 'supplements')">🖼 图解与解读 (${n.supCount})</button>` : ""}
        <button type="button" class="mini-btn" onclick="panoOpenInGraph(${d.id})">🕸 聚焦图谱</button>
      </div>
    `;
    card.classList.add("open");
  }

  function updatePlaybackReadout() {
    const dateEl = document.getElementById("panoPlayDate");
    const cntEl = document.getElementById("panoPlayCount");
    const slider = document.getElementById("panoPlaySlider");
    const playBtn = document.getElementById("panoPlayBtn");
    const visibleCnt = model.nodes.filter(n => isNodeVisibleAtPlay(n) && !isNodeDimmedByLegend(n)).length;
    if (dateEl) {
      if (panoState.playProgress >= 0.999) {
        dateEl.textContent = `${formatTs(model.minTs)} — ${formatTs(model.maxTs)}`;
      } else {
        const curTs = model.minTs + panoState.playProgress * (model.maxTs - model.minTs);
        dateEl.textContent = `截至 ${formatTs(curTs)}`;
      }
    }
    if (cntEl) cntEl.textContent = `已展示 ${visibleCnt} / ${model.nodes.length} 件`;
    if (slider) slider.value = String(Math.round(panoState.playProgress * 1000));
    if (playBtn) playBtn.textContent = panoState.playing ? "⏸ 暂停" : "▶ 演进回放";
  }

  function updateHintAndLegend() {
    const is2d = panoState.mode === "2d";
    const scrollSel = document.getElementById("panoScrollSelect");
    if (scrollSel) {
      scrollSel.style.display = is2d ? "" : "none";
      scrollSel.value = panoState.scrollBg;
    }
    const presetsEl = document.getElementById("pano3dPresets");
    if (presetsEl) presetsEl.style.display = is2d ? "none" : "inline-flex";

    const undBtn = document.getElementById("panoUndatedBtn");
    if (undBtn) undBtn.style.display = is2d ? "" : "none";

    const playBar = document.getElementById("panoPlaybackBar");
    if (playBar) playBar.style.display = is2d ? "flex" : "none";

    const hint = document.getElementById("panoGestureHint");
    if (hint) {
      if (is2d) {
        const bgName = (SCROLL_BACKDROPS[panoState.scrollBg] || SCROLL_BACKDROPS.qianli).label;
        hint.textContent = `🖱 拖拽漫游《${bgName}》· 滚轮缩放 · 悬停看详卡 · 点击图例筛选层级 · 点击规划亮传导链`;
      } else {
        hint.textContent = "🖱 左右拖拽旋转椭圆银河 · 上下拖拽在「7大区域星环」与「9大产业分层」间丝滑切换 · Shift/右键平移 · 滚轮缩放";
      }
    }

    const leg = document.getElementById("panoLegend");
    if (leg) {
      const items = model.lanes.map(ln => {
        const cnt = model.nodes.filter(n =>
          is2d ? n.doc.framework === ln.id : n.doc.domain === ln.id
        ).length;
        const isAct = panoState.levelFilter === ln.id;
        const isDim = panoState.levelFilter !== "all" && !isAct;
        return `<button type="button" class="pano-leg-item ${isAct ? "active" : (isDim ? "dimmed" : "")}" onclick="togglePanoLevelFilter('${escapeHTML(ln.id)}')" title="点击仅高亮「${escapeHTML(ln.label)}」"><span class="dot" style="background:${ln.color};box-shadow:0 0 0 1.5px rgba(255,255,255,0.65);"></span>${escapeHTML(ln.label)} <span style="opacity:0.75;">${cnt}</span></button>`;
      });
      if (panoState.levelFilter !== "all") {
        items.push(`<button type="button" class="pano-leg-item" style="border-color:rgba(255,255,255,0.3);color:#fde68a;" onclick="togglePanoLevelFilter('all')">全部</button>`);
      }
      leg.innerHTML = items.join("");
    }

    document.querySelectorAll("#panoModeTabs .pano-mode-btn").forEach(b => {
      b.classList.toggle("active", b.dataset.pmode === panoState.mode);
    });
    if (!is2d) updatePresetButtonsUI();
  }

  function cancelCamAnim() {
    if (panoState.camAnim && panoState.camAnim.rafId) {
      cancelAnimationFrame(panoState.camAnim.rafId);
    }
    panoState.camAnim = null;
  }

  function tickPlayback(ts) {
    if (!panoState.playing) { panoState.rafId = 0; return; }
    if (!panoState.lastFrameTs) panoState.lastFrameTs = ts;
    const dt = Math.min(0.08, (ts - panoState.lastFrameTs) / 1000);
    panoState.lastFrameTs = ts;
    panoState.playProgress = Math.min(1, panoState.playProgress + dt * 0.085 * panoState.playSpeed);
    if (panoState.mode === "2d") {
      const canvas = document.getElementById("panoCanvas");
      const W = canvas && canvas.parentElement ? canvas.parentElement.clientWidth : 1200;
      const cam = panoState.cam2d;
      const unrollWorldX = model.leftMargin + panoState.playProgress * model.timelineW + 26;
      const screenRollerX = unrollWorldX * cam.zoom + cam.x;
      const targetScreenX = W * 0.72;
      if (screenRollerX > targetScreenX) {
        cam.x += (targetScreenX - screenRollerX) * Math.min(1, dt * 8);
      }
    }
    updatePlaybackReadout();
    renderPanorama();
    if (panoState.playProgress >= 1) {
      panoState.playing = false;
      updatePlaybackReadout();
      panoState.rafId = 0;
      return;
    }
    panoState.rafId = requestAnimationFrame(tickPlayback);
  }

  function bindPanoramaEvents() {
    if (bound) return;
    document.addEventListener("visibilitychange", () => {
      if (document.hidden && panoState.playing) {
        panoState.playing = false;
        if (panoState.rafId) { cancelAnimationFrame(panoState.rafId); panoState.rafId = 0; }
        updatePlaybackReadout();
      }
    });
    bound = true;
    const canvas = document.getElementById("panoCanvas");
    const mm = document.getElementById("panoMinimap");
    if (!canvas) return;

    canvas.addEventListener("contextmenu", e => e.preventDefault());

    canvas.addEventListener("mousedown", e => {
      cancelCamAnim();
      pointerState = {
        down: true, dragging: false, button: e.button, shift: e.shiftKey,
        startX: e.clientX, startY: e.clientY, lastX: e.clientX, lastY: e.clientY
      };
      canvas.style.cursor = "grabbing";
    });

    canvas.addEventListener("mouseleave", () => {
      if (panoState.hoveredId) {
        panoState.hoveredId = null;
        renderTooltip(null);
        renderPanorama();
      }
    });

    window.addEventListener("mousemove", e => {
      if (minimapDrag && panoState.mode === "2d") {
        panFromMinimapEvent(e);
        return;
      }
      if (!pointerState.down) {
        if (typeof state !== "undefined" && state.pageMode === "panorama" && e.target === canvas) {
          const rect = canvas.getBoundingClientRect();
          const hit = pickNodeAt(e.clientX - rect.left, e.clientY - rect.top);
          if (hit !== panoState.hoveredId) {
            panoState.hoveredId = hit;
            canvas.style.cursor = hit ? "pointer" : "grab";
            renderPanorama();
          }
          renderTooltip(hit, e.clientX, e.clientY);
        }
        return;
      }
      const dx = e.clientX - pointerState.lastX;
      const dy = e.clientY - pointerState.lastY;
      if (Math.hypot(e.clientX - pointerState.startX, e.clientY - pointerState.startY) > 4) {
        pointerState.dragging = true;
      }
      pointerState.lastX = e.clientX;
      pointerState.lastY = e.clientY;

      if (panoState.mode === "2d") {
        panoState.cam2d.x += dx;
        panoState.cam2d.y += dy;
      } else {
        if (pointerState.button === 2 || pointerState.shift) {
          panoState.cam3d.panX += dx;
          panoState.cam3d.panY += dy;
        } else {
          panoState.cam3d.yaw += dx * 0.0055;
          panoState.cam3d.pitch = clamp(panoState.cam3d.pitch + dy * 0.0055, 0, 1.50);
        }
      }
      renderTooltip(null);
      renderPanorama();
    });

    window.addEventListener("mouseup", e => {
      minimapDrag = false;
      if (!pointerState.down) return;
      const wasDrag = pointerState.dragging;
      pointerState.down = false;
      canvas.style.cursor = "grab";
      if (!wasDrag && e.target === canvas) {
        const rect = canvas.getBoundingClientRect();
        const hit = pickNodeAt(e.clientX - rect.left, e.clientY - rect.top);
        panoState.selectedId = hit === panoState.selectedId ? null : hit;
        renderDetailCard();
        renderPanorama();
      }
    });

    canvas.addEventListener("wheel", e => {
      e.preventDefault();
      cancelCamAnim();
      const factor = e.deltaY < 0 ? 1.12 : 0.89;
      const rect = canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      if (panoState.mode === "2d") {
        const cam = panoState.cam2d;
        const oldZ = cam.zoom;
        const newZ = Math.max(0.24, Math.min(2.4, oldZ * factor));
        cam.x = mx - (mx - cam.x) * (newZ / oldZ);
        cam.y = my - (my - cam.y) * (newZ / oldZ);
        cam.zoom = newZ;
      } else {
        const cam = panoState.cam3d;
        cam.dist = clamp(cam.dist / factor, 560, 2900);
      }
      renderPanorama();
    }, { passive: false });

    if (mm) {
      mm.addEventListener("mousedown", e => {
        minimapDrag = true;
        panFromMinimapEvent(e);
      });
    }

    window.addEventListener("resize", () => {
      if (typeof state !== "undefined" && state.pageMode === "panorama") renderPanorama();
    });
  }

  function panFromMinimapEvent(e) {
    const mm = document.getElementById("panoMinimap");
    const canvas = document.getElementById("panoCanvas");
    if (!mm || !canvas) return;
    const rect = mm.getBoundingClientRect();
    const rx = Math.max(0, Math.min(1, (e.clientX - rect.left - 6) / (rect.width - 12)));
    const ry = Math.max(0, Math.min(1, (e.clientY - rect.top - 6) / (rect.height - 12)));
    const cam = panoState.cam2d;
    const viewW = canvas.parentElement.clientWidth;
    const viewH = canvas.parentElement.clientHeight;
    cam.x = viewW * 0.5 - rx * model.worldW * cam.zoom;
    cam.y = viewH * 0.5 - ry * model.worldH * cam.zoom;
    renderPanorama();
  }

  function populatePanoramaFilters() {
    const domSel = document.getElementById("panoDomainSelect");
    if (domSel && domSel.options.length <= 1 && typeof DATA !== "undefined" && DATA.taxonomy) {
      domSel.innerHTML = `<option value="all">全部领域</option>` +
        DATA.taxonomy.domains.map(dm => `<option value="${escapeHTML(dm.id)}">${escapeHTML(dm.short || dm.label)}</option>`).join("");
    }
    if (domSel) domSel.value = panoState.domain;
    const cycSel = document.getElementById("panoCycleSelect");
    if (cycSel) cycSel.value = panoState.cycle;
    const scrollSel = document.getElementById("panoScrollSelect");
    if (scrollSel) scrollSel.value = panoState.scrollBg;
    const undBtn = document.getElementById("panoUndatedBtn");
    if (undBtn) {
      undBtn.classList.toggle("active", panoState.showUndated);
      undBtn.textContent = panoState.showUndated ? "含待核实日期" : "仅精确日期";
    }
  }

  // ==================== 对外公开 API ====================
  window.openPanoramaPage = function (mode) {
    if (mode === "2d" || mode === "3d") panoState.mode = mode;
    else if (mode) panoState.mode = "2d";
    state.pageMode = "panorama";
    if (typeof closeSearchSuggestions === "function") closeSearchSuggestions();
    if (typeof closeHomeSuggestions === "function") closeHomeSuggestions();
    applyPageMode();
    bindPanoramaEvents();
    populatePanoramaFilters();
    ensureScrollImage(panoState.scrollBg);
    buildModel();
    updateHintAndLegend();
    renderDetailCard();
    requestAnimationFrame(renderPanorama);
  };

  window.togglePanoramaPage = function () {
    if (state.pageMode === "panorama") enterWorkspace({ clearQuery: false });
    else window.openPanoramaPage();
  };

  window.setPanoMode = function (mode) {
    if (mode !== "2d" && mode !== "3d") return;
    cancelCamAnim();
    panoState.mode = mode;
    panoState.levelFilter = "all";
    if (mode === "3d") panoState.playing = false;
    buildModel();
    updateHintAndLegend();
    renderDetailCard();
    renderPanorama();
    if (typeof syncStateToURL === "function") syncStateToURL();
  };

  window.animatePano3DPreset = function (presetKey) {
    const target = PRESETS_3D[presetKey];
    if (!target || panoState.mode !== "3d") return;
    cancelCamAnim();
    const cam = panoState.cam3d;
    const from = { yaw: cam.yaw, pitch: cam.pitch, dist: cam.dist, panX: cam.panX, panY: cam.panY };
    const to = {
      yaw: presetKey === "side" ? cam.yaw : target.yaw,
      pitch: target.pitch,
      dist: target.dist,
      panX: target.panX,
      panY: target.panY
    };
    const startTs = performance.now();
    const dur = 650;
    const step = now => {
      const u = clamp((now - startTs) / dur, 0, 1);
      const e = u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
      cam.yaw = lerp(from.yaw, to.yaw, e);
      cam.pitch = lerp(from.pitch, to.pitch, e);
      cam.dist = lerp(from.dist, to.dist, e);
      cam.panX = lerp(from.panX, to.panX, e);
      cam.panY = lerp(from.panY, to.panY, e);
      renderPanorama();
      if (u < 1) {
        panoState.camAnim.rafId = requestAnimationFrame(step);
      } else {
        panoState.camAnim = null;
      }
    };
    panoState.camAnim = { rafId: requestAnimationFrame(step) };
  };

  window.setPanoScrollBg = function (val) {
    if (!SCROLL_BACKDROPS[val]) return;
    panoState.scrollBg = val;
    ensureScrollImage(val);
    updateHintAndLegend();
    renderPanorama();
  };

  window.togglePanoLevelFilter = function (lvId) {
    panoState.levelFilter = (lvId === "all" || panoState.levelFilter === lvId) ? "all" : lvId;
    updateHintAndLegend();
    updatePlaybackReadout();
    renderPanorama();
  };

  window.setPanoCycle = function (val) {
    panoState.cycle = val;
    panoState.cam2d.initialized = false;
    buildModel();
    updateHintAndLegend();
    renderDetailCard();
    renderPanorama();
  };

  window.setPanoDomain = function (val) {
    panoState.domain = val;
    buildModel();
    updateHintAndLegend();
    renderDetailCard();
    renderPanorama();
  };

  window.togglePanoUndated = function () {
    panoState.showUndated = !panoState.showUndated;
    populatePanoramaFilters();
    buildModel();
    renderPanorama();
  };

  window.setPanoQuery = function (val) {
    panoState.query = val || "";
    buildModel();
    renderPanorama();
  };

  window.resetPanoCamera = function () {
    cancelCamAnim();
    if (panoState.mode === "3d") {
      window.animatePano3DPreset("oblique");
    } else {
      panoState.cam2d.initialized = false;
      renderPanorama();
    }
  };

  window.togglePanoPlay = function () {
    if (panoState.mode !== "2d") return;
    if (panoState.playing) {
      panoState.playing = false;
      updatePlaybackReadout();
      return;
    }
    if (panoState.playProgress >= 0.995) {
      panoState.playProgress = 0.015;
      panoState.cam2d.x = 22;
      panoState.cam2d.y = 14;
    }
    panoState.playing = true;
    panoState.lastFrameTs = 0;
    updatePlaybackReadout();
    panoState.rafId = requestAnimationFrame(tickPlayback);
  };

  window.scrubPanoPlay = function (val) {
    panoState.playing = false;
    panoState.playProgress = Math.max(0.01, Math.min(1, Number(val) / 1000));
    updatePlaybackReadout();
    renderPanorama();
  };

  window.showAllPanoPlay = function () {
    panoState.playing = false;
    panoState.playProgress = 1.0;
    updatePlaybackReadout();
    renderPanorama();
  };

  window.cyclePanoSpeed = function () {
    panoState.playSpeed = panoState.playSpeed === 1 ? 2 : (panoState.playSpeed === 2 ? 0.5 : 1);
    const btn = document.getElementById("panoSpeedBtn");
    if (btn) btn.textContent = `${panoState.playSpeed}x`;
  };

  window.panoClearSelection = function () {
    panoState.selectedId = null;
    renderDetailCard();
    renderPanorama();
  };

  window.panoOpenDoc = function (docId, tab) {
    const td = docById[Number(docId)];
    const opts = { docId: Number(docId), clearQuery: false };
    if (td && state.topicFilter !== "all" && state.topicFilter !== td.topic_id) opts.topic = td.topic_id;
    enterWorkspace(opts);
    if (tab === "supplements") {
      state.activeTab = "supplements";
      renderDrawer();
    }
  };

  window.panoOpenInGraph = function (docId) {
    const td = docById[Number(docId)];
    const opts = { docId: Number(docId), viewMode: "graph", clearQuery: false };
    if (td && state.topicFilter !== "all" && state.topicFilter !== td.topic_id) opts.topic = td.topic_id;
    enterWorkspace(opts);
  };

  window.exportPanoPNG = function () {
    const canvas = document.getElementById("panoCanvas");
    if (!canvas) return;
    const url = canvas.toDataURL("image/png");
    const a = document.createElement("a");
    a.href = url;
    a.download = `thegreatplan_panorama_${panoState.mode}_${panoState.cycle}.png`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };
})();
