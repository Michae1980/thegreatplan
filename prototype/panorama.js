/* 「五年规划通」独立发布图景展示台引擎
 * 支持三种超大空间视图：
 *   1) 2d   - 无限长卷画卷（千里江山图/清明上河图背景 + 单画幅紧凑排布 + 层级强色标 + 极简标签 + 悬停详卡）
 *   2) 2.5d - 立体政策沙盘（等距投影建筑群 + 拔地而起生长动画 + 传导抛物线）
 *   3) 3d   - 时空星图走廊（纯离线3D透视引擎 + 360°轨道旋转 + 时间环 + 光束连线）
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
  const DOMAIN_COLORS = {
    comprehensive: "#475569",
    economy: "#d97706",
    tech_edu: "#2563eb",
    digital: "#0284c7",
    livelihood: "#7c3aed",
    ecology: "#16a34a",
    region_urban: "#ea580c",
    opening: "#059669",
    security: "#e11d48"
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
    mode: "2d",          // "2d" | "2.5d" | "3d"
    scrollBg: "qianli",  // "qianli" | "qingming"
    cycle: "15th",       // "15th" | "14th" | "all"
    laneBy: "level",     // "level" | "domain" (2.5d & 3d)
    levelFilter: "all",  // interactive legend highlight/filter
    domain: "all",
    showUndated: true,
    query: "",
    selectedId: null,
    hoveredId: null,
    playProgress: 1.0,   // 0..1
    playing: false,
    playSpeed: 1,
    rafId: 0,
    lastFrameTs: 0,
    // Camera per mode
    cam2d: { x: 0, y: 0, zoom: 0.92, initialized: false },
    camIso: { x: 0, y: 0, zoom: 0.85, initialized: false },
    cam3d: { yaw: -0.58, pitch: 0.34, dist: 1220, panX: 0, panY: 0, initialized: false }
  };
  window.panoState = panoState;

  let model = {
    nodes: [],
    nodeById: {},
    edges: [],
    lanes: [],
    months: [],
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

  let hitBoxes = []; // screen-space hit targets sorted front-to-back
  let stars3d = null;
  let pointerState = { down: false, dragging: false, button: 0, shift: false, startX: 0, startY: 0, lastX: 0, lastY: 0 };
  let minimapDrag = false;
  let bound = false;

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

  function getNodeColor(n) {
    if (panoState.mode !== "2d" && panoState.laneBy === "domain") {
      return DOMAIN_COLORS[n.doc.domain] || "#2563eb";
    }
    return (LEVEL_COLORS[n.doc.framework] || LEVEL_COLORS.national_special).fill;
  }

  function getLevelMeta(fw) {
    return LEVEL_COLORS[fw] || LEVEL_COLORS.national_special;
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
      if (dt.undated && !panoState.showUndated) return false;
      return true;
    });

    const lanes = (panoState.mode !== "2d" && panoState.laneBy === "domain")
      ? (DATA.taxonomy.domains || []).map((dom, idx) => ({
          id: dom.id,
          label: dom.short || dom.label,
          color: DOMAIN_COLORS[dom.id] || "#2563eb",
          idx
        }))
      : LEVEL_ORDER.map((lid, idx) => ({
          id: lid,
          label: (LEVEL_COLORS[lid] && LEVEL_COLORS[lid].label) || lid,
          color: (LEVEL_COLORS[lid] && LEVEL_COLORS[lid].fill) || "#2563eb",
          idx
        }));
    const laneIdxById = Object.fromEntries(lanes.map((l, i) => [l.id, i]));

    const rawNodes = filtered.map(d => {
      const dt = resolveDocDate(d);
      const laneKey = (panoState.mode !== "2d" && panoState.laneBy === "domain") ? d.domain : d.framework;
      const laneIdx = laneIdxById[laneKey] !== undefined ? laneIdxById[laneKey] : 0;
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
        laneIdx,
        laneKey,
        matchesQ,
        hasSup: sups.length > 0,
        supCount: sups.length,
        t: 0,
        x2d: 0, y2d: 0,
        isoU: 0, isoV: 0, isoH: 30,
        x3d: 0, y3d: 0, z3d: 0, r3d: 8
      };
    });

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

    // 2D 紧凑单画幅长卷尺寸（彻底取消6条独立泳道，日期标尺统一置于长卷下方）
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

    // 1) 为所有有日期规划计算统一紧凑排布（不再硬分泳道，仅保留柔和层级纵序偏好 + 无重叠紧密填充）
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
      // 从偏好行向两侧交替搜索第一个不碰撞的轨道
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
        // 所有行在同日极度密集时，选右边界最靠左的行略微顺延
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

    // 2) 待核实精确日期区：紧凑多列排布在同一画幅高度内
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

    // 3) 2.5D & 3D 坐标（保留原有立体沙盘与星图逻辑）
    const byLane = Array.from({ length: lanes.length }, () => []);
    rawNodes.forEach(n => byLane[n.laneIdx].push(n));
    const maxArts = Math.max(12, ...rawNodes.map(n => n.doc.article_count || 0));
    const laneCount = Math.max(1, lanes.length);
    byLane.forEach((list, lIdx) => {
      list.forEach((n, idxInLane) => {
        const uNorm = n.undated ? (1.06 + (idxInLane % 4) * 0.045) : n.t;
        const laneSpread = ((idxInLane % 3) - 1) * 0.24;
        n.isoU = (uNorm - 0.5) * 26;
        n.isoV = (lIdx - (laneCount - 1) / 2) * 2.55 + laneSpread;
        const artFactor = Math.sqrt((n.doc.article_count || 2) / maxArts);
        const degFactor = Math.min(1, (n.doc.total_degree || 1) / 25);
        const authBonus = n.doc.framework === "central_advice" ? 36 : (n.doc.framework === "national_outline" ? 44 : 0);
        n.isoH = Math.round(20 + artFactor * 52 + degFactor * 26 + authBonus);

        n.z3d = (uNorm - 0.5) * 1240;
        const altNorm = panoState.laneBy === "level"
          ? (1 - lIdx / Math.max(1, laneCount - 1)) * 2 - 1
          : ((lIdx % 3) - 1) * 0.6;
        n.y3d = altNorm * 230 + ((idxInLane % 3) - 1) * 24;
        const domIdx = (DATA.taxonomy.domains || []).findIndex(dm => dm.id === n.doc.domain);
        const xSpread = panoState.laneBy === "level"
          ? ((domIdx >= 0 ? domIdx : (idxInLane % 9)) - 4) * 72 + ((idxInLane % 5) - 2) * 18
          : (lIdx - (laneCount - 1) / 2) * 95 + ((idxInLane % 4) - 1.5) * 22;
        n.x3d = xSpread;
        n.r3d = n.doc.framework === "central_advice" || n.doc.framework === "national_outline"
          ? 14
          : Math.max(6, Math.min(11.5, 6 + Math.sqrt(n.doc.total_degree || 1) * 1.1));
      });
    });

    const nodeById = Object.fromEntries(rawNodes.map(n => [n.id, n]));
    const edges = allLinks.filter(e => nodeById[e.from_doc_id] && nodeById[e.to_doc_id]);

    model = {
      nodes: rawNodes,
      nodeById,
      edges,
      lanes,
      months,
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
    if (panoState.playProgress >= 0.999) return true;
    if (n.undated) return false;
    return n.t <= panoState.playProgress;
  }

  function isNodeDimmedByLegend(n) {
    if (panoState.levelFilter === "all") return false;
    if (panoState.mode !== "2d" && panoState.laneBy === "domain") {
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

  // ==================== 方案 A: 2D 无限画卷长卷 ====================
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
      // 柔和宣纸轻纱层，保留青绿山水/市井笔触的同时提升彩色规划节点对比度
      ctx.fillStyle = cfg.veil;
      ctx.fillRect(frameX, frameY, frameW, frameH);
    } else {
      // 加载中或回退：青绿宣纸渐变
      const g = ctx.createLinearGradient(frameX, frameY, frameX, frameY + frameH);
      g.addColorStop(0, "#ede5d2");
      g.addColorStop(0.5, "#e2eadf");
      g.addColorStop(1, "#e8dec6");
      ctx.fillStyle = g;
      ctx.fillRect(frameX, frameY, frameW, frameH);
    }
    ctx.restore();

    // 古籍手卷上下装裱金边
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
    // 1) 投射到展台的立体阴影
    ctx.fillStyle = "rgba(56, 36, 16, 0.24)";
    roundRectPath(ctx, x + (isLeftCap ? -2 : 4), topY + 3, rodW + rollThick + 8, height + 2, 5);
    ctx.fill();

    // 2) 未展开的卷纸层叠厚度（仅右侧活动卷轴在回放展开时显现，随进度变薄）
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

    // 3) 紫檀/红木卷轴主杆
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

    // 4) 上下温润玉轴头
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

    // 5) 展开过程中的实时朱砂日期印章（紧跟在卷轴下方）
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
      // 默认固定在左上角，纵向一屏完整展示画卷 + 底部日期标尺
      const fitY = (H - 68) / model.worldH;
      const fitZ = Math.max(0.62, Math.min(1.16, fitY));
      cam.zoom = fitZ;
      cam.x = 22;
      cam.y = 14;
      cam.initialized = true;
    }
    clampCam2D(W, H);

    // 展厅温润古绢底色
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

    // 左侧固定卷首轴（始终锚定在画卷最左端）
    drawScrollRoller(ctx, scrollX, scrollY, scrollH, 0, true, null);

    // 剪裁区域：演进回放时仅展开至 unrollX，形成真实的卷轴徐徐展开效果
    ctx.save();
    if (isUnrolling) {
      ctx.beginPath();
      ctx.rect(scrollX - 4, scrollY - 22, (unrollX - scrollX) + 6, scrollH + 110);
      ctx.clip();
    }

    // 1) 渲染《千里江山图》或《清明上河图》画卷底图
    drawScrollBackdrop(ctx, scrollX, scrollY, scrollW, scrollH);

    // 2) 待核实精确日期区（仅当存在无日期规划时渲染）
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

    // 3) 画卷内部极淡月份经线 + 长卷下方统一日期标尺与月度件数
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
      // 画卷内极淡垂直经线
      ctx.strokeStyle = m.yearStart ? "rgba(180, 83, 9, 0.32)" : "rgba(71, 85, 105, 0.18)";
      ctx.lineWidth = (m.yearStart ? 1.4 : 0.8) / cam.zoom;
      ctx.beginPath();
      ctx.moveTo(mx, scrollY + 6);
      ctx.lineTo(mx, rulerY + 5);
      ctx.stroke();

      // 长卷下方日期印章标牌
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

      // 日期下方紧跟月度件数微条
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

    // 4) 政策传导弧线（聚焦或悬停时高亮，平时保持画面极致干净）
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

    // 5) 极简规划节点（强层级色标 + 精简短标题，卷轴扫过时柔和淡入）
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

    ctx.restore(); // 结束卷轴展开剪裁

    // 6) 右侧卷轴木轴（回放时随 playProgress 向右徐徐展开，全览时停驻卷尾）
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
    const dpr = window.devicePixelRatio || 1;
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

  // ==================== 方案 B: 2.5D 等距立体沙盘 ====================
  function isoProject(u, v, z, cam, W, H) {
    const tileW = 46 * cam.zoom;
    const tileH = 24 * cam.zoom;
    const sx = W * 0.5 + cam.x + (u - v * 1.15) * tileW;
    const sy = H * 0.56 + cam.y + (u * 0.42 + v * 1.15) * tileH - z * cam.zoom;
    return { x: sx, y: sy };
  }

  function shadeHex(hex, factor) {
    const h = hex.replace("#", "");
    const r = Math.min(255, Math.max(0, Math.round(parseInt(h.slice(0, 2), 16) * factor)));
    const g = Math.min(255, Math.max(0, Math.round(parseInt(h.slice(2, 4), 16) * factor)));
    const b = Math.min(255, Math.max(0, Math.round(parseInt(h.slice(4, 6), 16) * factor)));
    return `rgb(${r},${g},${b})`;
  }

  function draw25D(ctx, W, H) {
    const cam = panoState.camIso;
    if (!cam.initialized) {
      cam.zoom = Math.max(0.55, Math.min(0.95, W / 1450));
      cam.x = 0;
      cam.y = 20;
      cam.initialized = true;
    }

    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, "#0b1220");
    bg.addColorStop(1, "#17253d");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    const laneCount = model.lanes.length;
    const vMin = -(laneCount - 1) * 1.35 - 1.4;
    const vMax = (laneCount - 1) * 1.35 + 1.4;
    const uMin = -14.2, uMax = 16.5;

    const c1 = isoProject(uMin, vMin, 0, cam, W, H);
    const c2 = isoProject(uMax, vMin, 0, cam, W, H);
    const c3 = isoProject(uMax, vMax, 0, cam, W, H);
    const c4 = isoProject(uMin, vMax, 0, cam, W, H);
    ctx.beginPath();
    ctx.moveTo(c1.x, c1.y); ctx.lineTo(c2.x, c2.y); ctx.lineTo(c3.x, c3.y); ctx.lineTo(c4.x, c4.y);
    ctx.closePath();
    ctx.fillStyle = "rgba(30, 41, 59, 0.72)";
    ctx.fill();
    ctx.strokeStyle = "rgba(148, 163, 184, 0.35)";
    ctx.lineWidth = 1.5;
    ctx.stroke();

    model.lanes.forEach((ln, idx) => {
      const v = (idx - (laneCount - 1) / 2) * 2.55;
      const pA = isoProject(uMin, v, 0, cam, W, H);
      const pB = isoProject(uMax, v, 0, cam, W, H);
      ctx.strokeStyle = "rgba(148, 163, 184, 0.16)";
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(pA.x, pA.y); ctx.lineTo(pB.x, pB.y); ctx.stroke();

      ctx.fillStyle = ln.color;
      ctx.beginPath(); ctx.arc(pA.x - 14, pA.y, 4, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#e2e8f0";
      ctx.font = "600 11.5px -apple-system,PingFang SC,sans-serif";
      ctx.textAlign = "right";
      ctx.fillText(ln.label, pA.x - 22, pA.y + 4);
      ctx.textAlign = "left";
    });

    model.months.forEach((m, i) => {
      const t = (m.ts - model.minTs) / (model.maxTs - model.minTs);
      const u = (t - 0.5) * 26;
      const pA = isoProject(u, vMin, 0, cam, W, H);
      const pB = isoProject(u, vMax, 0, cam, W, H);
      ctx.strokeStyle = m.yearStart ? "rgba(96, 165, 250, 0.4)" : "rgba(148, 163, 184, 0.14)";
      ctx.lineWidth = m.yearStart ? 1.5 : 1;
      ctx.beginPath(); ctx.moveTo(pA.x, pA.y); ctx.lineTo(pB.x, pB.y); ctx.stroke();
      if (i % (model.months.length > 14 ? 2 : 1) === 0 || m.yearStart) {
        ctx.fillStyle = m.yearStart ? "#93c5fd" : "#94a3b8";
        ctx.font = `${m.yearStart ? "700" : "500"} 11px -apple-system,PingFang SC,sans-serif`;
        ctx.fillText(m.label, pB.x - 16, pB.y + 16);
      }
    });

    const nb = getSelectedNeighborhood();
    const sorted = model.nodes
      .filter(isNodeVisibleAtPlay)
      .slice()
      .sort((a, b) => (a.isoU * 0.42 + a.isoV * 1.15) - (b.isoU * 0.42 + b.isoV * 1.15));

    hitBoxes = [];
    const bw = 13 * cam.zoom;
    const bh = 7.5 * cam.zoom;
    const labelRects = [];

    sorted.forEach(n => {
      const isSel = n.id === panoState.selectedId;
      const isHov = n.id === panoState.hoveredId;
      const isNeighbor = nb && (nb.up.has(n.id) || nb.down.has(n.id));
      const dimmed = (!n.matchesQ) || isNodeDimmedByLegend(n) || (nb && !isSel && !isNeighbor);
      let grow = 1;
      if (panoState.playProgress < 0.999 && !n.undated) {
        grow = Math.max(0.08, Math.min(1, (panoState.playProgress - n.t) / 0.06));
      }
      const h = n.isoH * grow;
      const col = getNodeColor(n);
      const base = isoProject(n.isoU, n.isoV, 0, cam, W, H);
      const top = isoProject(n.isoU, n.isoV, h, cam, W, H);

      ctx.globalAlpha = dimmed ? 0.18 : 1;

      if (isSel || isHov || n.doc.authority_rank <= 2) {
        ctx.beginPath();
        ctx.ellipse(base.x, base.y, bw * 1.45, bh * 1.45, 0, 0, Math.PI * 2);
        ctx.fillStyle = isSel ? "rgba(250, 204, 21, 0.35)" : "rgba(96, 165, 250, 0.22)";
        ctx.fill();
      }

      ctx.beginPath();
      ctx.moveTo(top.x - bw, top.y);
      ctx.lineTo(top.x, top.y + bh);
      ctx.lineTo(base.x, base.y + bh);
      ctx.lineTo(base.x - bw, base.y);
      ctx.closePath();
      ctx.fillStyle = shadeHex(col, 0.68);
      ctx.fill();

      ctx.beginPath();
      ctx.moveTo(top.x + bw, top.y);
      ctx.lineTo(top.x, top.y + bh);
      ctx.lineTo(base.x, base.y + bh);
      ctx.lineTo(base.x + bw, base.y);
      ctx.closePath();
      ctx.fillStyle = shadeHex(col, 0.88);
      ctx.fill();

      ctx.beginPath();
      ctx.moveTo(top.x, top.y - bh);
      ctx.lineTo(top.x + bw, top.y);
      ctx.lineTo(top.x, top.y + bh);
      ctx.lineTo(top.x - bw, top.y);
      ctx.closePath();
      ctx.fillStyle = isSel ? "#fde047" : shadeHex(col, 1.18);
      ctx.fill();
      ctx.strokeStyle = isSel || isHov ? "#ffffff" : "rgba(255,255,255,0.35)";
      ctx.lineWidth = isSel || isHov ? 1.8 : 0.8;
      ctx.stroke();

      hitBoxes.push({ id: n.id, x: top.x - bw - 3, y: top.y - bh - 3, w: (bw + 3) * 2, h: (base.y - top.y) + bh * 2 + 6 });

      const mustLabel = isSel || isHov || isNeighbor || n.doc.authority_rank <= 2;
      if (mustLabel || (cam.zoom >= 0.82 && !dimmed)) {
        const lbl = truncText(n.shortTitle, 11);
        const lw = lbl.length * 11 + 14;
        const lx = top.x - lw / 2, ly = top.y - bh - 22;
        const collides = !mustLabel && labelRects.some(r => !(lx + lw < r.x || lx > r.x + r.w || ly + 18 < r.y || ly > r.y + r.h));
        if (!collides) {
          labelRects.push({ x: lx, y: ly, w: lw, h: 18 });
          roundRectPath(ctx, lx, ly, lw, 18, 5);
          ctx.fillStyle = isSel ? "rgba(37, 99, 235, 0.94)" : "rgba(15, 23, 42, 0.82)";
          ctx.fill();
          ctx.strokeStyle = isSel ? "#93c5fd" : "rgba(148,163,184,0.35)";
          ctx.lineWidth = 1;
          ctx.stroke();
          ctx.fillStyle = "#f8fafc";
          ctx.font = `${isSel ? "700" : "500"} 10.5px -apple-system,PingFang SC,sans-serif`;
          ctx.textAlign = "center";
          ctx.fillText(lbl, top.x, ly + 13);
          ctx.textAlign = "left";
        }
      }
      ctx.globalAlpha = 1;
    });

    const focusId = panoState.selectedId || panoState.hoveredId;
    if (focusId && model.nodeById[focusId]) {
      model.edges.forEach(e => {
        if (e.from_doc_id !== focusId && e.to_doc_id !== focusId) return;
        const fn = model.nodeById[e.from_doc_id], tn = model.nodeById[e.to_doc_id];
        if (!fn || !tn || !isNodeVisibleAtPlay(fn) || !isNodeVisibleAtPlay(tn)) return;
        const p1 = isoProject(fn.isoU, fn.isoV, fn.isoH + 4, cam, W, H);
        const p2 = isoProject(tn.isoU, tn.isoV, tn.isoH + 4, cam, W, H);
        const mx = (p1.x + p2.x) / 2;
        const my = Math.min(p1.y, p2.y) - Math.max(36, Math.hypot(p2.x - p1.x, p2.y - p1.y) * 0.22);
        ctx.beginPath();
        ctx.moveTo(p1.x, p1.y);
        ctx.quadraticCurveTo(mx, my, p2.x, p2.y);
        ctx.strokeStyle = e.tier === "L1" ? "#34d399" : (e.tier === "L2" ? "#60a5fa" : "#fbbf24");
        ctx.lineWidth = 2.2;
        ctx.stroke();
      });
    }

    const mm = document.getElementById("panoMinimap");
    if (mm) mm.style.display = "none";
  }

  // ==================== 方案 C: 3D 时空星图走廊 ====================
  function ensureStars3D() {
    if (stars3d) return;
    stars3d = [];
    let seed = 4219;
    const rnd = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
    for (let i = 0; i < 160; i++) {
      stars3d.push({
        x: (rnd() - 0.5) * 2600,
        y: (rnd() - 0.5) * 1600,
        z: (rnd() - 0.5) * 2600,
        r: 0.6 + rnd() * 1.4,
        a: 0.25 + rnd() * 0.55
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
    if (z2 < 60) return null;
    const fov = Math.min(W, H) * 0.92;
    const scale = fov / z2;
    return {
      x: W * 0.5 + cam.panX + x1 * scale,
      y: H * 0.5 + cam.panY - y2 * scale,
      scale,
      depth: z2
    };
  }

  function draw3D(ctx, W, H) {
    ensureStars3D();
    const cam = panoState.cam3d;
    if (!cam.initialized) {
      cam.yaw = -0.58; cam.pitch = 0.32; cam.dist = 1280; cam.panX = 0; cam.panY = 0;
      cam.initialized = true;
    }

    const bg = ctx.createRadialGradient(W * 0.5, H * 0.45, 40, W * 0.5, H * 0.5, Math.max(W, H) * 0.78);
    bg.addColorStop(0, "#0f172a");
    bg.addColorStop(0.55, "#070c1c");
    bg.addColorStop(1, "#030612");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    stars3d.forEach(st => {
      const p = project3D(st.x, st.y, st.z, cam, W, H);
      if (!p || p.x < 0 || p.x > W || p.y < 0 || p.y > H) return;
      ctx.fillStyle = `rgba(226, 232, 240, ${st.a})`;
      ctx.beginPath(); ctx.arc(p.x, p.y, st.r, 0, Math.PI * 2); ctx.fill();
    });

    const zStart = project3D(0, 0, -660, cam, W, H);
    const zEnd = project3D(0, 0, 700, cam, W, H);
    if (zStart && zEnd) {
      ctx.strokeStyle = "rgba(96, 165, 250, 0.35)";
      ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(zStart.x, zStart.y); ctx.lineTo(zEnd.x, zEnd.y); ctx.stroke();
    }

    model.months.forEach((m, idx) => {
      const t = (m.ts - model.minTs) / (model.maxTs - model.minTs);
      const mz = (t - 0.5) * 1240;
      const segs = 28;
      const radX = 360, radY = 260;
      ctx.beginPath();
      let started = false;
      for (let s = 0; s <= segs; s++) {
        const ang = (s / segs) * Math.PI * 2;
        const p = project3D(Math.cos(ang) * radX, Math.sin(ang) * radY, mz, cam, W, H);
        if (!p) { started = false; continue; }
        if (!started) { ctx.moveTo(p.x, p.y); started = true; }
        else ctx.lineTo(p.x, p.y);
      }
      ctx.strokeStyle = m.yearStart ? "rgba(96, 165, 250, 0.28)" : "rgba(148, 163, 184, 0.11)";
      ctx.lineWidth = m.yearStart ? 1.4 : 0.8;
      ctx.stroke();

      if (idx % (model.months.length > 14 ? 2 : 1) === 0 || m.yearStart) {
        const tp = project3D(-radX - 24, -radY * 0.72, mz, cam, W, H);
        if (tp) {
          ctx.fillStyle = m.yearStart ? "#93c5fd" : "rgba(148,163,184,0.75)";
          ctx.font = `${m.yearStart ? "700" : "500"} 11px -apple-system,PingFang SC,sans-serif`;
          ctx.fillText(m.label, tp.x, tp.y);
        }
      }
    });

    const nb = getSelectedNeighborhood();
    const projected = [];
    const projMap = {};
    model.nodes.forEach(n => {
      if (!isNodeVisibleAtPlay(n)) return;
      const p = project3D(n.x3d, n.y3d, n.z3d, cam, W, H);
      if (!p) return;
      projected.push({ n, p });
      projMap[n.id] = p;
    });

    const focusId = panoState.selectedId || panoState.hoveredId;
    model.edges.forEach(e => {
      const p1 = projMap[e.from_doc_id], p2 = projMap[e.to_doc_id];
      if (!p1 || !p2) return;
      const isRel = focusId && (e.from_doc_id === focusId || e.to_doc_id === focusId);
      if (!isRel && e.tier !== "L1") return;
      ctx.beginPath();
      const mx = (p1.x + p2.x) / 2;
      const my = (p1.y + p2.y) / 2 - (isRel ? 28 : 10);
      ctx.moveTo(p1.x, p1.y);
      ctx.quadraticCurveTo(mx, my, p2.x, p2.y);
      if (isRel) {
        ctx.strokeStyle = e.tier === "L1" ? "#34d399" : (e.tier === "L2" ? "#60a5fa" : "#fbbf24");
        ctx.lineWidth = 2.1;
        ctx.globalAlpha = 0.9;
      } else {
        ctx.strokeStyle = "rgba(148, 163, 184, 0.16)";
        ctx.lineWidth = 0.9;
        ctx.globalAlpha = 0.7;
      }
      ctx.stroke();
      ctx.globalAlpha = 1;
    });

    projected.sort((a, b) => b.p.depth - a.p.depth);
    hitBoxes = [];
    const labelRects = [];

    projected.forEach(({ n, p }) => {
      const col = getNodeColor(n);
      const isSel = n.id === panoState.selectedId;
      const isHov = n.id === panoState.hoveredId;
      const isNeighbor = nb && (nb.up.has(n.id) || nb.down.has(n.id));
      const dimmed = (!n.matchesQ) || isNodeDimmedByLegend(n) || (nb && !isSel && !isNeighbor);
      const r = Math.max(3.5, n.r3d * p.scale * 1.15);

      ctx.globalAlpha = dimmed ? 0.16 : 1;

      const baseP = project3D(n.x3d, -260, n.z3d, cam, W, H);
      if (baseP && !dimmed) {
        ctx.strokeStyle = "rgba(148, 163, 184, 0.12)";
        ctx.lineWidth = 0.8;
        ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(baseP.x, baseP.y); ctx.stroke();
      }

      const haloR = r * (isSel ? 3.2 : (isHov ? 2.6 : 2.1));
      const grad = ctx.createRadialGradient(p.x, p.y, r * 0.2, p.x, p.y, haloR);
      grad.addColorStop(0, isSel ? "#fef08a" : col);
      grad.addColorStop(0.45, col);
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = grad;
      ctx.beginPath(); ctx.arc(p.x, p.y, haloR, 0, Math.PI * 2); ctx.fill();

      ctx.beginPath();
      ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
      ctx.fillStyle = isSel ? "#fef08a" : "#ffffff";
      ctx.fill();
      ctx.strokeStyle = col;
      ctx.lineWidth = Math.max(1.5, r * 0.35);
      ctx.stroke();

      const hr = Math.max(10, r + 5);
      hitBoxes.push({ id: n.id, x: p.x - hr, y: p.y - hr, w: hr * 2, h: hr * 2 });

      const mustLabel = isSel || isHov || isNeighbor || n.doc.authority_rank <= 2;
      if (mustLabel || (!dimmed && p.scale > 0.62)) {
        const lbl = truncText(n.shortTitle, 11);
        const lw = lbl.length * 10.5 + 12;
        const lx = p.x + r + 6, ly = p.y - 9;
        const collides = !mustLabel && labelRects.some(rc => !(lx + lw < rc.x || lx > rc.x + rc.w || ly + 17 < rc.y || ly > rc.y + rc.h));
        if (!collides) {
          labelRects.push({ x: lx, y: ly, w: lw, h: 17 });
          if (isSel || isHov) {
            roundRectPath(ctx, lx - 4, ly - 1, lw + 4, 18, 5);
            ctx.fillStyle = isSel ? "rgba(37, 99, 235, 0.9)" : "rgba(15, 23, 42, 0.85)";
            ctx.fill();
          }
          ctx.fillStyle = isSel ? "#ffffff" : "#e2e8f0";
          ctx.font = `${mustLabel ? "700" : "500"} 11px -apple-system,PingFang SC,sans-serif`;
          ctx.fillText(lbl, lx, ly + 12);
        }
      }
      ctx.globalAlpha = 1;
    });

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

    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
      canvas.style.width = `${W}px`;
      canvas.style.height = `${H}px`;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    if (panoState.mode === "2d") draw2D(ctx, W, H);
    else if (panoState.mode === "2.5d") draw25D(ctx, W, H);
    else draw3D(ctx, W, H);
  }

  function pickNodeAt(sx, sy) {
    for (let i = hitBoxes.length - 1; i >= 0; i--) {
      const b = hitBoxes[i];
      if (sx >= b.x && sx <= b.x + b.w && sy >= b.y && sy <= b.y + b.h) return b.id;
    }
    return null;
  }

  function renderTooltip(nodeId, clientX, clientY) {
    const tip = document.getElementById("panoTooltip");
    if (!tip) return;
    if (!nodeId || !model.nodeById[nodeId]) { tip.style.display = "none"; return; }
    const n = model.nodeById[nodeId];
    const d = n.doc;
    const lv = getLevelMeta(d.framework);
    const domLbl = (typeof DOMAIN_SHORT !== "undefined" && DOMAIN_SHORT[d.domain]) || d.domain || "";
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
        ${domLbl ? `<span style="font-size:10.5px;padding:1px 6px;border-radius:99px;background:#f1f5f9;color:#334155;">${escapeHTML(domLbl)}</span>` : ""}
        ${d.region ? `<span style="font-size:10.5px;color:#64748b;">${escapeHTML(d.region)}</span>` : ""}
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
    card.innerHTML = `
      <div class="pano-detail-head">
        <span class="pill fw-badge-${escapeHTML(d.framework)}">${escapeHTML(lvMeta.label)}</span>
        <button type="button" class="mini-btn" onclick="panoClearSelection()">✕</button>
      </div>
      <h3 class="pano-detail-title">${escapeHTML(d.title)}</h3>
      <div class="pano-detail-meta">
        <div><strong>${escapeHTML(n.dateTag)}：</strong>${escapeHTML(n.dateStr)}</div>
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
    const laneBtn = document.getElementById("panoLaneToggleBtn");
    if (laneBtn) {
      laneBtn.style.display = is2d ? "none" : "";
      laneBtn.textContent = panoState.laneBy === "level" ? "纵轴：权威层级" : "纵轴：9大领域";
    }

    const hint = document.getElementById("panoGestureHint");
    if (hint) {
      if (is2d) {
        const bgName = (SCROLL_BACKDROPS[panoState.scrollBg] || SCROLL_BACKDROPS.qianli).label;
        hint.textContent = `🖱 拖拽漫游《${bgName}》· 滚轮缩放 · 悬停看详卡 · 点击图例筛选层级 · 点击规划亮传导链`;
      } else if (panoState.mode === "2.5d") {
        hint.textContent = "🖱 拖拽漫游 · 滚轮缩放 · 柱高=章条体量与衔接度 · 拖动下方进度条看拔地而起";
      } else {
        hint.textContent = "🖱 左键360°旋转 · Shift/右键平移 · 滚轮缩放 · Z轴=时间纵深 · Y轴=权威层级";
      }
    }

    const leg = document.getElementById("panoLegend");
    if (leg) {
      const items = model.lanes.map(ln => {
        const cnt = model.nodes.filter(n =>
          (is2d || panoState.laneBy === "level") ? n.doc.framework === ln.id : n.doc.domain === ln.id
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
  }

  function tickPlayback(ts) {
    if (!panoState.playing) { panoState.rafId = 0; return; }
    if (!panoState.lastFrameTs) panoState.lastFrameTs = ts;
    const dt = Math.min(0.08, (ts - panoState.lastFrameTs) / 1000);
    panoState.lastFrameTs = ts;
    panoState.playProgress = Math.min(1, panoState.playProgress + dt * 0.085 * panoState.playSpeed);
    // 方案A卷轴展开时，镜头柔和跟随右侧卷轴向右平移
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
    bound = true;
    const canvas = document.getElementById("panoCanvas");
    const mm = document.getElementById("panoMinimap");
    if (!canvas) return;

    canvas.addEventListener("contextmenu", e => e.preventDefault());

    canvas.addEventListener("mousedown", e => {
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
      } else if (panoState.mode === "2.5d") {
        panoState.camIso.x += dx;
        panoState.camIso.y += dy;
      } else {
        if (pointerState.button === 2 || pointerState.shift) {
          panoState.cam3d.panX += dx;
          panoState.cam3d.panY += dy;
        } else {
          panoState.cam3d.yaw += dx * 0.006;
          panoState.cam3d.pitch = Math.max(-1.25, Math.min(1.25, panoState.cam3d.pitch + dy * 0.006));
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
      } else if (panoState.mode === "2.5d") {
        const cam = panoState.camIso;
        cam.zoom = Math.max(0.35, Math.min(2.0, cam.zoom * factor));
      } else {
        const cam = panoState.cam3d;
        cam.dist = Math.max(460, Math.min(2400, cam.dist / factor));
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
    const laneBtn = document.getElementById("panoLaneToggleBtn");
    if (laneBtn) laneBtn.textContent = panoState.laneBy === "level" ? "纵轴：权威层级" : "纵轴：9大领域";
    const undBtn = document.getElementById("panoUndatedBtn");
    if (undBtn) {
      undBtn.classList.toggle("active", panoState.showUndated);
      undBtn.textContent = panoState.showUndated ? "含待核实日期" : "仅精确日期";
    }
  }

  // ==================== 对外公开 API ====================
  window.openPanoramaPage = function (mode) {
    if (mode && ["2d", "2.5d", "3d"].includes(mode)) panoState.mode = mode;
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
    if (!["2d", "2.5d", "3d"].includes(mode)) return;
    panoState.mode = mode;
    panoState.levelFilter = "all";
    buildModel();
    updateHintAndLegend();
    renderPanorama();
    if (typeof syncStateToURL === "function") syncStateToURL();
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
    renderPanorama();
  };

  window.setPanoDomain = function (val) {
    panoState.domain = val;
    buildModel();
    updateHintAndLegend();
    renderPanorama();
  };

  window.togglePanoLaneBy = function () {
    panoState.laneBy = panoState.laneBy === "level" ? "domain" : "level";
    panoState.levelFilter = "all";
    panoState.cam2d.initialized = false;
    populatePanoramaFilters();
    buildModel();
    updateHintAndLegend();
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
    panoState.cam2d.initialized = false;
    panoState.camIso.initialized = false;
    panoState.cam3d.initialized = false;
    renderPanorama();
  };

  window.togglePanoPlay = function () {
    if (panoState.playing) {
      panoState.playing = false;
      updatePlaybackReadout();
      return;
    }
    if (panoState.playProgress >= 0.995) {
      panoState.playProgress = 0.015;
      if (panoState.mode === "2d") {
        panoState.cam2d.x = 22;
        panoState.cam2d.y = 14;
      }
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
