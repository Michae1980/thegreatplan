/* 「五年规划通」十五五重点行业 v2.4 独立分析台引擎
 * 支撑：6×3 = 18 对称 L1 主行业省内预算归一化、全国政策 LQ、2025 经济财政承载分档、
 *       三层国家侧重（L-N1/L-N2/N3）、十五五量化目标与 2025 宏观底盘三维联动、
 *       800+ 专栏与重大工程下钻、全国+31省「建议→纲要」演进对照，以及 MD/CSV 导出与直链分享。
 */
(function () {
  "use strict";

  const secState = {
    tab: "sector",          // sector | province | crosscut | evolution | audit
    sectorId: "ai_compute_security",
    l2Filter: "all",
    sortView: "share",      // share | emphasis | fiscal
    priorityFilter: "all",  // all | P1 | P2 | P3 | P4
    capFilter: "all",       // all | T1 | T2 | T3 | T4
    lnFilter: "all",        // all | has_ln | L-N1 | L-N3 | L-N2
    query: "",
    expandedCells: new Set(),
    pendingExpandRegion: "",
    pendingExpandRegions: [],
    provA: "广东",
    provB: "山东",
    xcMode: "columns",      // columns | project | tech | badge
    xcSector: "all",
    xcRegion: "all",
    xcLevel: "all",
    xcKind: "all",
    xcEntrySource: "all",
    xcLimit: 60,
    xcQuery: "",
    evoRegion: "全国",
    evoKind: "all",         // all | upgraded_or_added | outline_added | upgraded | sustained | advice_only
    evoQuery: ""
  };
  window.secState = secState;

  const COL_KIND_META = {
    engineering: { label: "重大工程", cls: "kind-engineering" },
    industry: { label: "产业发展", cls: "kind-industry" },
    indicator: { label: "量化指标", cls: "kind-indicator" },
    reform: { label: "改革开放", cls: "" },
    livelihood: { label: "民生治理", cls: "" },
    other: { label: "专项部署", cls: "" }
  };
  const LEVEL_LABEL = {
    national_outline: "国家纲要",
    national_special: "国家专项",
    provincial_outline: "省级纲要",
    provincial_special: "省级专项",
    provincial_advice: "省级建议"
  };
  const ENTRY_SOURCE_LABEL = {
    column_item: "专栏项目",
    paragraph_project: "正文工程",
    carrier_slot: "重点载体"
  };

  const PRIORITY_META = {
    P1: { label: "P1 核心支柱", cls: "sec-p1" },
    P2: { label: "P2 重点培育", cls: "sec-p2" },
    P3: { label: "P3 协同配套", cls: "sec-p3" },
    P4: { label: "P4 泛化提及", cls: "sec-p4" }
  };
  const CAP_META = {
    T1: { label: "T1 头部财政集群", short: "T1强承载" },
    T2: { label: "T2 高体量经济大省", short: "T2高体量" },
    T3: { label: "T3 区域中坚/资源专精", short: "T3区域中坚" },
    T4: { label: "T4 特色专精承载", short: "T4特色承载" }
  };
  const LN_META = {
    "L-N1": { label: "L-N1 国家文件直点", cls: "sec-ln1" },
    "L-N3": { label: "L-N3 国家级牌照", cls: "sec-ln3" },
    "L-N2": { label: "L-N2 国家区域战略", cls: "sec-ln2" },
    "NONE": { label: "无显性国家侧重", cls: "sec-ln0" }
  };

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getSecData() {
    return window.THEGREATPLAN_SECTORS || null;
  }

  function fmtPct(v) {
    return (Number(v || 0) * 100).toFixed(1) + "%";
  }

  function fmtNum(v, suffix) {
    if (v === null || v === undefined || v === "") return "待核实";
    return Number(v).toLocaleString("zh-CN", { maximumFractionDigits: 2 }) + (suffix || "");
  }

  function getIndData() {
    return window.THEGREATPLAN_INDICATORS || null;
  }

  function getMacroData() {
    return window.THEGREATPLAN_MACRO || null;
  }

  function formatMVal(v, unit) {
    if (v === null || v === undefined || v === "") return "—";
    const n = Number(v);
    if (Number.isNaN(n)) return String(v);
    const numStr = Math.abs(n) >= 10000
      ? n.toLocaleString("zh-CN", { maximumFractionDigits: 1 })
      : (Number.isInteger(n) ? String(n) : n.toFixed(unit === "%" && Math.abs(n) < 10 ? 2 : 1).replace(/\.0$/, ""));
    return numStr + (unit || "");
  }

  function formatYoyDiff(v24, v25, unit) {
    if (v24 === null || v24 === undefined || v25 === null || v25 === undefined) return "";
    const diff = +(Number(v25) - Number(v24)).toFixed(2);
    const sign = diff > 0 ? "+" : "";
    const u = unit === "%" ? "pct" : (unit || "");
    return `较2024 ${sign}${diff}${u}`;
  }

  const CORE_IND_ORDER = [
    "gdp_growth", "rd_growth", "rd_intensity", "digital_core_gdp",
    "urbanization_rate", "energy_capacity", "renewable_power_capacity", "grain_capacity"
  ];

  function getSectorNatAnchors(sec) {
    const ind = getIndData();
    const mac = getMacroData();
    const indAnchors = [];
    if (ind && Array.isArray(ind.records)) {
      const seenC = new Set();
      (sec.indicator_ids || []).forEach(cid => {
        if (!cid || seenC.has(cid)) return;
        seenC.add(cid);
        const rec = ind.records.find(r => r.canonical_id === cid && r.doc_level === "national_outline")
          || ind.records.find(r => r.canonical_id === cid && r.doc_level === "national_special");
        if (rec) {
          indAnchors.push({
            canonicalId: cid,
            name: rec.metric_name || rec.raw_name,
            target: rec.display_target,
            levelLabel: rec.doc_level === "national_outline" ? "国家纲要" : "国家专项"
          });
        }
      });
    }
    const macAnchors = [];
    if (mac && Array.isArray(mac.indicators)) {
      const seenM = new Set();
      (sec.macro_ids || []).forEach(mid => {
        if (!mid || seenM.has(mid)) return;
        seenM.add(mid);
        const m = mac.indicators.find(x => x.id === mid);
        const v25 = m && m.values && m.values.CN && m.values.CN["2025"];
        if (m && v25 !== null && v25 !== undefined) {
          macAnchors.push({
            id: m.id,
            name: m.name,
            valText: formatMVal(v25, m.unit)
          });
        }
      });
    }
    return { indAnchors: indAnchors.slice(0, 6), macAnchors: macAnchors.slice(0, 6) };
  }

  function getProvIndItems(region, sec) {
    const ind = getIndData();
    if (!ind || !Array.isArray(ind.records)) return { items: [], docId: null };
    const provRecs = ind.records.filter(r => r.region === region && r.doc_level === "provincial_outline");
    const docId = provRecs[0] ? provRecs[0].doc_id : null;
    const picked = [];
    const seenRec = new Set();
    const secIds = new Set((sec && sec.indicator_ids) || []);
    if (secIds.size) {
      provRecs.forEach(r => {
        if (secIds.has(r.canonical_id) && !seenRec.has(r.id) && picked.length < 4) {
          seenRec.add(r.id);
          picked.push({ rec: r, isCoreFallback: false });
        }
      });
    }
    CORE_IND_ORDER.forEach(cid => {
      if (picked.length >= 4) return;
      const r = provRecs.find(x => x.canonical_id === cid && !seenRec.has(x.id));
      if (r) {
        seenRec.add(r.id);
        picked.push({ rec: r, isCoreFallback: secIds.size > 0 });
      }
    });
    return { items: picked, docId };
  }

  function getProvMacroSnapshot(region, sec) {
    const mac = getMacroData();
    if (!mac || !Array.isArray(mac.regions) || !Array.isArray(mac.indicators)) return null;
    const regObj = mac.regions.find(r => r.name === region && r.id !== "CN");
    if (!regObj) return null;
    const regId = regObj.id;
    const picked = [];
    const seen = new Set();
    const prioIds = []
      .concat((sec && sec.macro_ids) || [])
      .concat(["gdp_total", "gdp_growth", "rd_intensity", "fiscal_rev"]);
    prioIds.forEach(mid => {
      if (picked.length >= 4 || seen.has(mid)) return;
      const m = mac.indicators.find(x => x.id === mid);
      const vals = m && m.values && m.values[regId];
      if (m && vals && vals["2025"] !== null && vals["2025"] !== undefined) {
        seen.add(mid);
        picked.push({
          id: m.id,
          name: m.name,
          val25Text: formatMVal(vals["2025"], m.unit),
          diffText: formatYoyDiff(vals["2024"], vals["2025"], m.unit)
        });
      }
    });
    return { regId, regName: regObj.name, items: picked };
  }

  function getAppState() {
    if (typeof window.state !== "undefined" && window.state) return window.state;
    if (typeof state !== "undefined" && state) return state;
    return null;
  }

  function triggerSecUrlSync() {
    if (typeof window.syncStateToURL === "function") window.syncStateToURL();
  }
  window.triggerSecUrlSync = triggerSecUrlSync;

  window.openSectorsPage = function (tab, opts) {
    if (typeof window.applySectorsOpts === "function") {
      window.applySectorsOpts(tab, opts);
    } else {
      if (tab && ["sector", "province", "crosscut", "audit", "evolution"].includes(tab)) secState.tab = tab;
      if (opts && opts.sectorId) secState.sectorId = opts.sectorId;
      if (opts && opts.provA) secState.provA = opts.provA;
      if (opts && opts.provB) secState.provB = opts.provB;
      if (opts && opts.expandRegion) secState.pendingExpandRegion = opts.expandRegion;
    }
    const appState = getAppState();
    if (appState) appState.pageMode = "sectors";
    if (typeof window.closeSearchSuggestions === "function") window.closeSearchSuggestions();
    if (typeof window.closeHomeSuggestions === "function") window.closeHomeSuggestions();
    if (typeof window.applyPageMode === "function") window.applyPageMode();

    const shell = document.getElementById("sectorsShell");
    if (window.THEGREATPLAN_SECTORS) {
      triggerSecUrlSync();
      renderSectorsView();
      const missingAux = [];
      if (typeof window.ensureLazyModule === "function") {
        if (!window.THEGREATPLAN_INDICATORS) missingAux.push(window.ensureLazyModule("indicators").catch(() => {}));
        if (!window.THEGREATPLAN_MACRO) missingAux.push(window.ensureLazyModule("macro").catch(() => {}));
      }
      if (missingAux.length) {
        Promise.all(missingAux).then(() => {
          const cur = getAppState();
          if (cur && cur.pageMode !== "sectors") return;
          renderSectorsView();
        });
      }
      return;
    }

    if (shell) {
      shell.innerHTML = `<div class="sec-empty">正在载入「十五五重点行业」全量结构化数据库...</div>`;
    }
    window.__sectorsLoading = true;
    if (typeof window.ensureLazyModule === "function") {
      Promise.all([
        window.ensureLazyModule("sectors"),
        window.ensureLazyModule("sectors_ui"),
        window.ensureLazyModule("indicators").catch(() => {}),
        window.ensureLazyModule("macro").catch(() => {})
      ]).then(() => {
        window.__sectorsLoading = false;
        const cur = getAppState();
        if (cur && cur.pageMode !== "sectors") return;
        triggerSecUrlSync();
        renderSectorsView();
      }).catch(() => {
        window.__sectorsLoading = false;
        const cur = getAppState();
        if (cur && cur.pageMode === "sectors") renderSectorsView();
      });
    } else {
      window.__sectorsLoading = false;
      triggerSecUrlSync();
      renderSectorsView();
    }
  };

  window.toggleSectorsPage = function () {
    const appState = getAppState();
    if (appState && appState.pageMode === "sectors") {
      if (window.__sectorsLoading) return;
      if (typeof window.enterWorkspace === "function") window.enterWorkspace({ clearQuery: false });
    } else {
      window.openSectorsPage(secState.tab || "sector");
    }
  };

  window.setSecTab = function (tab) {
    secState.tab = tab;
    triggerSecUrlSync();
    renderSectorsView();
  };

  window.selectL1Sector = function (sid) {
    secState.sectorId = sid;
    secState.l2Filter = "all";
    secState.expandedCells.clear();
    triggerSecUrlSync();
    renderSectorsView();
  };

  window.setSecL2Filter = function (l2Name) {
    secState.l2Filter = secState.l2Filter === l2Name ? "all" : l2Name;
    triggerSecUrlSync();
    renderSectorsView();
  };

  window.setSecSortView = function (sv) {
    secState.sortView = sv;
    triggerSecUrlSync();
    renderSectorsView();
  };

  window.toggleSecCellExpand = function (cellId) {
    if (secState.expandedCells.has(cellId)) secState.expandedCells.delete(cellId);
    else secState.expandedCells.add(cellId);
    triggerSecUrlSync();
    renderSectorsView();
  };

  window.applyComparePreset = function (a, b) {
    secState.provA = a;
    secState.provB = b;
    triggerSecUrlSync();
    renderSectorsView();
  };

  window.onSecSearchInput = function (stateKey, el) {
    const pos = typeof el.selectionStart === "number" ? el.selectionStart : el.value.length;
    secState[stateKey] = el.value;
    if (stateKey === "xcQuery") secState.xcLimit = 60;
    triggerSecUrlSync();
    renderSectorsView();
    const nextEl = document.querySelector(`#sectorsShell input[data-sec-search="${stateKey}"]`);
    if (nextEl) {
      nextEl.focus();
      try { nextEl.setSelectionRange(pos, pos); } catch (_) {}
    }
  };

  window.setSecXcMode = function (m) {
    secState.xcMode = m;
    secState.xcLimit = 60;
    triggerSecUrlSync();
    renderSectorsView();
  };

  window.openSecCrossCut = function (mode, opts) {
    secState.tab = "crosscut";
    secState.xcMode = mode || "columns";
    secState.xcSector = (opts && opts.sectorId) || "all";
    secState.xcRegion = (opts && opts.region) || "all";
    secState.xcLevel = (opts && opts.level) || "all";
    secState.xcKind = (opts && opts.kind) || "all";
    secState.xcEntrySource = (opts && opts.entrySource) || "all";
    secState.xcQuery = (opts && opts.query) || "";
    secState.xcLimit = 60;
    triggerSecUrlSync();
    renderSectorsView();
  };

  window.openSecEvolution = function (region, opts) {
    secState.tab = "evolution";
    if (region) secState.evoRegion = region;
    if (opts && opts.kind) secState.evoKind = opts.kind;
    if (opts && typeof opts.query === "string") secState.evoQuery = opts.query;
    triggerSecUrlSync();
    renderSectorsView();
  };

  window.loadMoreSecXc = function () {
    secState.xcLimit += 60;
    renderSectorsView();
  };

  function buildMaps(sd) {
    const pillarById = Object.fromEntries((sd.pillars || []).map(p => [p.id, p]));
    const secById = Object.fromEntries((sd.taxonomy || []).map(s => [s.id, s]));
    const chainBySec = Object.fromEntries((sd.vertical_chains || []).map(c => [c.sector_id, c]));
    const capByReg = Object.fromEntries((sd.provincial_capacity || []).map(c => [c.region, c]));
    const natRecById = Object.fromEntries((sd.national_records || []).map(r => [r.id, r]));
    const clusterByReg = {};
    (sd.aliases_and_clusters || []).forEach(cl => { clusterByReg[cl.region] = cl; });

    const xidx = sd.cross_cutting_indexes || {};
    const colsBySec = {};
    const colsByReg = {};
    const colsByRegSec = {};
    const hasExplicitColsByReg = new Set();
    (xidx.policy_columns_index || []).forEach(col => {
      (colsBySec[col.sector_id] = colsBySec[col.sector_id] || []).push(col);
      (col.secondary_sector_ids || []).forEach(sid2 => {
        (colsBySec[sid2] = colsBySec[sid2] || []).push(col);
      });
      (colsByReg[col.region] = colsByReg[col.region] || []).push(col);
      const rk = `${col.region}__${col.sector_id}`;
      (colsByRegSec[rk] = colsByRegSec[rk] || []).push(col);
      if (col.source_level === "provincial_outline") hasExplicitColsByReg.add(col.region);
    });

    const projsBySec = {};
    const projsByReg = {};
    const projsByRegSec = {};
    (xidx.major_projects_index || []).forEach(pr => {
      (projsBySec[pr.sector_id] = projsBySec[pr.sector_id] || []).push(pr);
      (projsByReg[pr.region] = projsByReg[pr.region] || []).push(pr);
      const rk = `${pr.region}__${pr.sector_id}`;
      (projsByRegSec[rk] = projsByRegSec[rk] || []).push(pr);
    });

    return {
      pillarById, secById, chainBySec, capByReg, natRecById, clusterByReg,
      colsBySec, colsByReg, colsByRegSec, hasExplicitColsByReg,
      projsBySec, projsByReg, projsByRegSec
    };
  }

  function getFilteredSectorCells(sd, sec) {
    const q = (secState.query || "").trim().toLowerCase();
    let cells = (sd.province_sector_matrix || []).filter(c => c.sector_id === sec.id);
    if (secState.l2Filter !== "all") {
      cells = cells.filter(c => (c.l2_tags || []).includes(secState.l2Filter));
    }
    if (secState.priorityFilter !== "all") {
      cells = cells.filter(c => c.priority_tier === secState.priorityFilter);
    }
    if (secState.capFilter !== "all") {
      cells = cells.filter(c => c.capacity_tier === secState.capFilter);
    }
    if (secState.lnFilter !== "all") {
      if (secState.lnFilter === "has_ln") {
        cells = cells.filter(c => c.national_emphasis && c.national_emphasis.has_emphasis);
      } else {
        cells = cells.filter(c => {
          const ne = c.national_emphasis || {};
          if (secState.lnFilter === "L-N1") return (ne.l_n1_refs || []).length > 0;
          if (secState.lnFilter === "L-N3") return (ne.l_n3_designations || []).length > 0;
          if (secState.lnFilter === "L-N2") return (ne.l_n2_strategies || []).length > 0;
          return true;
        });
      }
    }
    if (q) {
      cells = cells.filter(c => {
        const hay = [
          c.region, c.article_title, c.quote,
          (c.l2_tags || []).join(" "),
          ((c.slots_5 && c.slots_5.carriers) || []).join(" "),
          ((c.slots_5 && c.slots_5.tech_and_policy) || []).join(" ")
        ].join(" ").toLowerCase();
        return hay.includes(q);
      });
    }
    const lnScore = c => {
      const ne = c.national_emphasis || {};
      return ((ne.l_n1_refs || []).length ? 300 : 0) + ((ne.l_n3_designations || []).length ? 200 : 0) + ((ne.l_n2_strategies || []).length ? 100 : 0);
    };
    return cells.slice().sort((a, b) => {
      if (secState.sortView === "emphasis") {
        return (lnScore(b) - lnScore(a)) || (b.policy_lq - a.policy_lq) || (b.budget_share - a.budget_share);
      }
      if (secState.sortView === "fiscal") {
        return (b.fiscal_weighted_score - a.fiscal_weighted_score) || (b.budget_share - a.budget_share);
      }
      return (b.budget_share - a.budget_share) || (b.policy_lq - a.policy_lq);
    });
  }

  function getFilteredColumns(sd) {
    const xidx = sd.cross_cutting_indexes || {};
    const allCols = xidx.policy_columns_index || [];
    const q = (secState.xcQuery || "").trim().toLowerCase();
    return allCols.filter(col => {
      if (secState.xcSector !== "all" && col.sector_id !== secState.xcSector && !(col.secondary_sector_ids || []).includes(secState.xcSector)) return false;
      if (secState.xcRegion !== "all" && col.region !== secState.xcRegion) return false;
      if (secState.xcLevel !== "all" && col.source_level !== secState.xcLevel) return false;
      if (secState.xcKind !== "all" && col.col_kind !== secState.xcKind) return false;
      if (q) {
        const hay = [col.title, col.region, col.doc_title, col.sector_name, col.quote, (col.sub_items || []).join(" "), (col.l2_tags || []).join(" ")].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function getFilteredProjects(sd) {
    const xidx = sd.cross_cutting_indexes || {};
    const allProjs = xidx.major_projects_index || [];
    const q = (secState.xcQuery || "").trim().toLowerCase();
    return allProjs.filter(it => {
      if (secState.xcSector !== "all" && it.sector_id !== secState.xcSector) return false;
      if (secState.xcRegion !== "all" && it.region !== secState.xcRegion) return false;
      if (secState.xcLevel !== "all" && it.source_level !== secState.xcLevel) return false;
      if (secState.xcEntrySource !== "all" && it.entry_source !== secState.xcEntrySource) return false;
      if (q) {
        const hay = [it.project_name, it.region, it.sector_name, it.doc_title, it.quote, (it.l2_tags || []).join(" ")].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderSectorPenetrationTab(sd, maps) {
    const sec = maps.secById[secState.sectorId] || sd.taxonomy[0];
    if (!sec) return "";
    secState.sectorId = sec.id;
    const chain = maps.chainBySec[sec.id] || {};
    const pmeta = maps.pillarById[sec.pillar_id] || {};

    // 1) 6 板块 × 18 L1 行业紧凑 3×2 网格选择器
    const selectorHtml = `<div class="sec-pillar-grid">${(sd.pillars || []).map(pil => {
      const secs = (sd.taxonomy || []).filter(s => s.pillar_id === pil.id);
      return `<div class="sec-pillar-box">
        <div class="sec-pillar-head"><span class="sec-pillar-code">${esc(pil.code)}</span> ${esc(pil.name)}</div>
        <div class="sec-pillar-btns">${secs.map(s => `
          <button type="button" class="sec-l1-btn ${s.id === sec.id ? "active" : ""}" onclick="selectL1Sector('${esc(s.id)}')" title="${esc(s.name)}">
            <span class="sec-l1-code">${esc(s.code)}</span><span>${esc(s.short_name || s.name)}</span>
          </button>`).join("")}
        </div>
      </div>`;
    }).join("")}</div>`;

    // 2) 中央建议 + 国家纲要 + 国家专项 顶层部署横幅
    const natRecs = []
      .concat((chain.central_advice_record_ids || []).map(id => maps.natRecById[id]).filter(Boolean))
      .concat((chain.national_outline_record_ids || []).map(id => maps.natRecById[id]).filter(Boolean));
    const nsBindings = chain.national_special_bindings || [];
    const l2Chips = (sec.l2_directions || []).map(l2 => `
      <button type="button" class="ind-reg-chip ${secState.l2Filter === l2.name ? "on" : ""}" onclick="setSecL2Filter('${esc(l2.name)}')">
        ${esc(l2.name)}
      </button>`).join("");
    const secCols = maps.colsBySec[sec.id] || [];
    const secProjs = maps.projsBySec[sec.id] || [];
    const natSecCols = secCols.filter(c => c.source_level === "national_outline" || c.source_level === "national_special");
    const natAnchors = getSectorNatAnchors(sec);
    const anchorHtml = (natAnchors.indAnchors.length || natAnchors.macAnchors.length || natSecCols.length || secProjs.length) ? `<div class="sec-anchor-strip">
      ${natAnchors.indAnchors.length ? `<div class="sec-anchor-row">
        <span class="sec-sub-lbl">十五五国家定量锚点：</span>
        ${natAnchors.indAnchors.map(a => `<button type="button" class="sec-anchor-chip" onclick="openIndicatorsPage('matrix', { canonicalId: '${esc(a.canonicalId)}' })" title="点击定位标准指标对比矩阵"><span>${esc(a.name)}</span><b>${esc(a.target)}</b><small>${esc(a.levelLabel)} ↗</small></button>`).join("")}
      </div>` : ""}
      ${natAnchors.macAnchors.length ? `<div class="sec-anchor-row">
        <span class="sec-sub-lbl">2025 全国宏观起点：</span>
        ${natAnchors.macAnchors.map(m => `<button type="button" class="sec-anchor-chip macro" onclick="openMacroPage('trend', { region: 'CN', indicatorId: '${esc(m.id)}', period: '15th' })" title="点击查看全国宏观趋势"><span>${esc(m.name)}</span><b>${esc(m.valText)}</b><small>趋势 ↗</small></button>`).join("")}
      </div>` : ""}
      ${(natSecCols.length || secCols.length || secProjs.length) ? `<div class="sec-anchor-row">
        <span class="sec-sub-lbl">国家纲要 / 专项专栏：</span>
        ${natSecCols.slice(0, 5).map(col => `<button type="button" class="sec-sp-chip" onclick="jumpFromSector(${col.doc_id}, ${col.article_seq})" title="${esc(col.doc_title)}">${esc(LEVEL_LABEL[col.source_level] || "")}·专栏${esc(col.col_no)} ${esc(col.title)} →</button>`).join("")}
        <button type="button" class="ind-src-link" onclick="openSecCrossCut('columns', { sectorId: '${esc(sec.id)}' })">查看本行业全部 ${secCols.length} 处专栏 →</button>
        <button type="button" class="ind-src-link" onclick="openSecCrossCut('project', { sectorId: '${esc(sec.id)}' })">查看本行业 ${secProjs.length} 项工程 →</button>
      </div>` : ""}
    </div>` : "";

    const ps = (chain.priority_summary && chain.priority_summary.counts) || {};
    const bannerHtml = `<div class="sec-nat-banner">
      <div class="sec-nat-top">
        <div>
          <div class="sec-nat-title-row">
            <span class="sec-code-pill">${esc(sec.code)}</span>
            <h3>${esc(sec.name)}</h3>
            <span class="sec-muted-chip">${esc(pmeta.code || "")} · ${esc(pmeta.name || "")}</span>
            <span class="sec-muted-chip">GB/T 4754: ${esc((sec.gbt4754_sections || []).join("/"))}</span>
            ${sec.regionally_bounded ? '<span class="sec-warn-chip">区域限定主行业 · LQ 已启用非零均值/中位数防偏</span>' : ""}
          </div>
          <div class="sec-nat-stats">
            <span>全国31省分布：</span>
            <span class="sec-p-badge sec-p1">P1 核心支柱 × ${ps.P1 || 0}</span>
            <span class="sec-p-badge sec-p2">P2 重点培育 × ${ps.P2 || 0}</span>
            <span class="sec-p-badge sec-p3">P3 协同配套 × ${ps.P3 || 0}</span>
            <span class="sec-p-badge sec-p4">P4 泛化/未展开 × ${ps.P4 || 0}</span>
            <span class="sec-muted-chip">L-N1直点 ${((chain.priority_summary || {}).ln1_regions || []).length} 省</span>
          </div>
        </div>
      </div>

      <div class="sec-nat-refs">
        ${natRecs.map(nr => `
          <div class="sec-nat-ref-card">
            <div class="sec-nat-ref-head">
              <strong>${nr.level === "central_advice" ? "中央“十五五”建议" : "国家“十五五”纲要"} · ${esc(nr.article_no)}</strong>
              <button type="button" class="ind-src-link" onclick="jumpFromSector(${nr.doc_id}, ${nr.article_seq})">直达原文第${nr.article_seq}条 →</button>
            </div>
            <p class="sec-nat-ref-quote">${esc(nr.quote)}</p>
          </div>`).join("")}
      </div>

      ${nsBindings.length ? `<div class="sec-nat-specials">
        <span class="sec-sub-lbl">国家专项绑定（${nsBindings.length}）：</span>
        ${nsBindings.map(sp => `<button type="button" class="sec-sp-chip ${sp.binding_type === "core_sector" ? "core" : ""}" onclick="jumpFromSector(${sp.doc_id}, 1)">${esc(sp.title)} (${sp.binding_type === "core_sector" ? "核心专项" : "协同支撑"}) →</button>`).join("")}
      </div>` : ""}

      <div class="sec-l2-bar">
        <span class="sec-sub-lbl">L2 细分方向下钻（仅作标签，不重复计分）：</span>
        <button type="button" class="ind-reg-chip ${secState.l2Filter === "all" ? "on" : ""}" onclick="setSecL2Filter('all')">全部方向</button>
        ${l2Chips}
      </div>
      ${anchorHtml}
    </div>`;

    // 3) 三视角排序 + 透明筛选栏
    const sortToolbar = `<div class="sec-toolbar">
      <div class="sec-sort-group" role="group" aria-label="三视角排序">
        <span class="sec-sub-lbl">切换排序视角：</span>
        <button type="button" class="ind-preset-btn ${secState.sortView === "share" ? "active" : ""}" onclick="setSecSortView('share')">① 省内重仓（预算占比 w%）</button>
        <button type="button" class="ind-preset-btn ${secState.sortView === "emphasis" ? "active" : ""}" onclick="setSecSortView('emphasis')">② 国家侧重 + 高聚焦（L-N + LQ）</button>
        <button type="button" class="ind-preset-btn ${secState.sortView === "fiscal" ? "active" : ""}" onclick="setSecSortView('fiscal')">③ 财政加权承载（T1–T4）</button>
      </div>
      <div class="ind-filters">
        <select aria-label="按省内优先级筛选" onchange="secState.priorityFilter=this.value; triggerSecUrlSync(); renderSectorsView()">
          <option value="all" ${secState.priorityFilter === "all" ? "selected" : ""}>省内优先级：全部</option>
          <option value="P1" ${secState.priorityFilter === "P1" ? "selected" : ""}>仅 P1 核心支柱</option>
          <option value="P2" ${secState.priorityFilter === "P2" ? "selected" : ""}>仅 P2 重点培育</option>
          <option value="P3" ${secState.priorityFilter === "P3" ? "selected" : ""}>仅 P3 协同配套</option>
          <option value="P4" ${secState.priorityFilter === "P4" ? "selected" : ""}>仅 P4 泛化/未部署</option>
        </select>
        <select aria-label="按2025经济财政承载档位筛选" onchange="secState.capFilter=this.value; triggerSecUrlSync(); renderSectorsView()">
          <option value="all" ${secState.capFilter === "all" ? "selected" : ""}>经济财政承载：全部</option>
          <option value="T1" ${secState.capFilter === "T1" ? "selected" : ""}>T1 头部财政集群</option>
          <option value="T2" ${secState.capFilter === "T2" ? "selected" : ""}>T2 高体量经济大省</option>
          <option value="T3" ${secState.capFilter === "T3" ? "selected" : ""}>T3 区域中坚/专精</option>
          <option value="T4" ${secState.capFilter === "T4" ? "selected" : ""}>T4 特色专精承载</option>
        </select>
        <select aria-label="按国家侧重层级筛选" onchange="secState.lnFilter=this.value; triggerSecUrlSync(); renderSectorsView()">
          <option value="all" ${secState.lnFilter === "all" ? "selected" : ""}>国家侧重：全部</option>
          <option value="has_ln" ${secState.lnFilter === "has_ln" ? "selected" : ""}>仅含国家侧重（L-N1/N2/N3）</option>
          <option value="L-N1" ${secState.lnFilter === "L-N1" ? "selected" : ""}>L-N1 十五五国家文件直点</option>
          <option value="L-N3" ${secState.lnFilter === "L-N3" ? "selected" : ""}>L-N3 国家级牌照与枢纽</option>
          <option value="L-N2" ${secState.lnFilter === "L-N2" ? "selected" : ""}>L-N2 国家区域战略承接</option>
        </select>
        <input type="search" data-sec-search="query" value="${esc(secState.query)}" placeholder="搜索省份/载体/技术词..." oninput="onSecSearchInput('query', this)" />
      </div>
    </div>`;

    // 4) 过滤与排序 31 省评估单元
    let cells = getFilteredSectorCells(sd, sec);

    // 5) 透明四分项卡片列表
    const pendingRegs = [];
    if (Array.isArray(secState.pendingExpandRegions) && secState.pendingExpandRegions.length) {
      pendingRegs.push(...secState.pendingExpandRegions);
      secState.pendingExpandRegions = [];
    }
    if (secState.pendingExpandRegion) {
      pendingRegs.push(secState.pendingExpandRegion);
      secState.pendingExpandRegion = "";
    }
    if (pendingRegs.length) {
      const regSet = new Set(pendingRegs);
      (sd.province_sector_matrix || []).forEach(c => {
        if (c.sector_id === sec.id && regSet.has(c.region)) secState.expandedCells.add(c.id);
      });
      triggerSecUrlSync();
    }
    const cardsHtml = cells.length ? `<div class="sec-card-grid">${cells.map(c => {
      const cap = maps.capByReg[c.region] || {};
      const pm = PRIORITY_META[c.priority_tier] || PRIORITY_META.P4;
      const ne = c.national_emphasis || {};
      const lnm = LN_META[ne.highest_layer || "NONE"] || LN_META.NONE;
      const evr = c.evidence_richness || {};
      const expanded = secState.expandedCells.has(c.id);
      const sl = c.slots_5 || {};
      const cl = maps.clusterByReg[c.region];
      const provInd = getProvIndItems(c.region, sec);
      const macroSnap = getProvMacroSnapshot(c.region, sec);
      const regSecKey = `${c.region}__${c.sector_id}`;
      const regSecCols = maps.colsByRegSec[regSecKey] || [];
      const regSecProjs = maps.projsByRegSec[regSecKey] || [];
      const hasExpCols = maps.hasExplicitColsByReg.has(c.region);
      const canExpand = c.article_seq > 0 || provInd.items.length > 0 || Boolean(macroSnap) || regSecCols.length > 0 || regSecProjs.length > 0;

      return `<article class="sec-prov-card ${c.priority_tier === "P1" ? "is-p1" : ""}">
        <div class="sec-card-head">
          <div class="sec-card-reg-wrap">
            <strong class="sec-card-reg">${esc(c.region)}</strong>
            <span class="sec-p-badge ${pm.cls}">${esc(pm.label)} · 第${c.priority_rank}位</span>
            <span class="sec-cap-badge">${esc((CAP_META[c.capacity_tier] || {}).short || c.capacity_tier)}</span>
          </div>
          <span class="sec-ln-badge ${lnm.cls}">${esc(lnm.label)}</span>
        </div>

        <div class="sec-metrics-4">
          <div class="sec-m-box">
            <div class="sec-m-lbl">① 省内预算占比 (Σw=100%)</div>
            <div class="sec-m-val">${fmtPct(c.budget_share)}</div>
          </div>
          <div class="sec-m-box">
            <div class="sec-m-lbl">② 全国政策区位商 LQ</div>
            <div class="sec-m-val">${c.policy_lq.toFixed(2)}× <small>${esc(c.lq_badge)}</small></div>
          </div>
          <div class="sec-m-box">
            <div class="sec-m-lbl">③ 2025 经济财政承载</div>
            <div class="sec-m-val">GDP ${fmtNum(cap.gdp_2025_yi, "亿")} <small>财支 ${fmtNum(cap.fiscal_exp_2025_yi, "亿")}</small></div>
          </div>
          <div class="sec-m-box">
            <div class="sec-m-lbl">④ 证据丰度（不计分）</div>
            <div class="sec-m-val">${esc(evr.badge || "纲要")}</div>
          </div>
        </div>

        ${(c.l2_tags || []).length ? `<div class="sec-l2-tags">${c.l2_tags.map(t => `<span class="sec-l2-pill">${esc(t)}</span>`).join("")}</div>` : ""}

        ${c.quote ? `<div class="sec-quote-box">
          <div class="sec-quote-meta">
            <span>命中章节：${esc(c.article_no)} ${esc(c.article_title)}</span>
            <span class="sec-verified-tag">✓ 原文子串已核验</span>
          </div>
          <p class="sec-quote-txt">${esc(c.quote)}</p>
        </div>` : `<div class="sec-quote-empty">本省“十五五”纲要未对此 L1 主行业作专门部署。</div>`}

        ${(ne.l_n1_refs || []).length || (ne.l_n3_designations || []).length || (ne.l_n2_strategies || []).length ? `<div class="sec-ln-strip">
          ${(ne.l_n1_refs || []).slice(0, 1).map(r => `<div class="sec-ln-line"><strong>[L-N1 直点·${esc(r.matched_place)}]</strong>《${esc(r.title)}》第${r.article_seq}条：${esc(r.quote)} <button type="button" class="ind-src-link" onclick="jumpFromSector(${r.doc_id}, ${r.article_seq})">原文→</button></div>`).join("")}
          ${(ne.l_n3_designations || []).length ? `<div class="sec-ln-line"><strong>[L-N3 牌照]</strong> ${esc(ne.l_n3_designations.map(x => x.name).join("；"))}</div>` : ""}
          ${(ne.l_n2_strategies || []).length ? `<div class="sec-ln-line"><strong>[L-N2 区域战略]</strong> ${esc(ne.l_n2_strategies.join("；"))}</div>` : ""}
        </div>` : ""}

        <div class="sec-card-foot">
          <div class="sec-card-foot-left">
            ${cl ? `<span class="sec-muted-chip" title="${esc(cl.note)}">集群：${esc(cl.cluster_label)}</span>` : ""}
          </div>
          <div class="sec-card-actions">
            ${canExpand ? `<button type="button" class="mini-btn" onclick="toggleSecCellExpand('${esc(c.id)}')">${expanded ? "收起详情" : "展开详情（5槽位+指标底盘）"}</button>` : ""}
            ${c.article_seq > 0 ? `<button type="button" class="mini-btn primary" onclick="jumpFromSector(${c.doc_id}, ${c.article_seq})">直达原文 →</button>` : ""}
          </div>
        </div>

        ${expanded ? `<div class="sec-slots-drawer">
          ${sl.positioning ? `<div><strong>发展定位：</strong>${esc(sl.positioning)}</div>` : ""}
          ${(sl.value_chain || []).length ? `<div><strong>主攻细分环节：</strong>${esc(sl.value_chain.join(" ｜ "))}</div>` : ""}
          ${(sl.tech_and_policy || []).length ? `<div><strong>技术与政策抓手：</strong>${esc(sl.tech_and_policy.join("；"))}</div>` : ""}
          ${(sl.carriers || []).length ? `<div><strong>重大载体与基地：</strong>${esc(sl.carriers.join("、"))}</div>` : ""}
          ${(sl.quantitative_anchors || []).length ? `<div><strong>量化指标锚点：</strong>${esc(sl.quantitative_anchors.join("；"))}</div>` : ""}
          ${(ne.l_n1_refs || []).length > 1 ? `<div><strong>更多 L-N1 国家直点依据：</strong>${ne.l_n1_refs.slice(1).map(r => `《${esc(r.title)}》第${r.article_seq}条“${esc(r.quote)}”`).join(" ｜ ")}</div>` : ""}
          <div class="sec-3d-box">
            <div class="sec-3d-col">
              <div class="sec-3d-head">
                <strong>本省十五五量化目标</strong>
                ${(provInd.docId || c.doc_id) ? `<button type="button" class="ind-src-link" onclick="openIndicatorsPage('ledger', { docId: ${provInd.docId || c.doc_id} })">本省指标台账 ↗</button>` : ""}
              </div>
              ${provInd.items.length ? `<div class="sec-3d-list">${provInd.items.map(({ rec: ir, isCoreFallback }) => `
                <div class="sec-3d-item">
                  <span>${esc(ir.metric_name || ir.raw_name)}${isCoreFallback ? ' <small class="sec-3d-note">省域核心目标</small>' : ""}</span>
                  <span class="sec-3d-val">${ir.base_2025 && ir.base_2025 !== "—" ? esc(ir.base_2025) + " → " : ""}<b>${esc(ir.display_target)}</b> <small class="cmp-pill cmp-${esc(ir.cmp_status)}">${esc(ir.cmp_label)}</small></span>
                </div>`).join("")}</div>` : `<div class="sec-3d-note">该省此行业暂未提取专项量化指标，可点击右上进入指标台账。</div>`}
            </div>
            <div class="sec-3d-col">
              <div class="sec-3d-head">
                <strong>2025 起点宏观底盘</strong>
                ${macroSnap && macroSnap.items.length ? `<button type="button" class="ind-src-link" onclick="openMacroPage('trend', { region: '${esc(macroSnap.regId)}', indicatorId: '${esc(macroSnap.items[0].id)}', period: '15th' })">查看宏观趋势 ↗</button>` : ""}
              </div>
              ${macroSnap && macroSnap.items.length ? `<div class="sec-3d-list">${macroSnap.items.map(mi => `
                <div class="sec-3d-item">
                  <span>${esc(mi.name)}</span>
                  <span class="sec-3d-val"><b>${esc(mi.val25Text)}</b>${mi.diffText ? ` <small class="sec-3d-note">${esc(mi.diffText)}</small>` : ""}</span>
                </div>`).join("")}</div>` : `<div class="sec-3d-list">
                <div class="sec-3d-item"><span>2025 地区生产总值</span><span class="sec-3d-val"><b>${fmtNum(cap.gdp_2025_yi, " 亿元")}</b></span></div>
                <div class="sec-3d-item"><span>2025 一般公共预算收入</span><span class="sec-3d-val"><b>${fmtNum(cap.fiscal_rev_2025_yi, " 亿元")}</b></span></div>
                <div class="sec-3d-item"><span>2025 一般公共预算支出</span><span class="sec-3d-val"><b>${fmtNum(cap.fiscal_exp_2025_yi, " 亿元")}</b></span></div>
                <div class="sec-3d-note">该省分项宏观年度序列待后续扩充</div>
              </div>`}
            </div>
          </div>
          <div class="sec-drawer-proj-box">
            <div class="sec-drawer-proj-head">
              <strong>本省该行业十五五专栏与重大工程</strong>
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <span class="sec-muted-chip">${hasExpCols ? `专栏 ${regSecCols.length} 处 · 工程 ${regSecProjs.length} 项` : `段落级重大工程 ${regSecProjs.length} 项（本省纲要未设独立专栏）`}</span>
                <button type="button" class="ind-src-link" onclick="openSecCrossCut('project', { region: '${esc(c.region)}', sectorId: '${esc(c.sector_id)}' })">全部工程 →</button>
              </div>
            </div>
            ${regSecCols.length ? `<div class="sec-drawer-col-list">${regSecCols.slice(0, 3).map(col => `
              <div class="sec-drawer-col-item">
                <span><b class="sec-col-no">专栏${esc(col.col_no)}</b> <strong>${esc(col.title)}</strong>${(col.sub_items || []).length ? ` <small class="sec-3d-note">（${esc(col.sub_items.slice(0, 3).join("、"))}）</small>` : ""}</span>
                <button type="button" class="ind-src-link" onclick="jumpFromSector(${col.doc_id}, ${col.article_seq})">第${col.article_seq}条 →</button>
              </div>`).join("")}</div>` : ""}
            ${regSecProjs.length ? `<div class="sec-drawer-proj-chips">${regSecProjs.slice(0, 8).map(pr => `
              <button type="button" class="sec-proj-chip" onclick="jumpFromSector(${pr.doc_id}, ${pr.article_seq})" title="${esc(pr.quote)}">${esc(pr.project_name)} <small>${esc(ENTRY_SOURCE_LABEL[pr.entry_source] || "")}→</small></button>`).join("")}</div>` : `<div class="sec-3d-note">本省此行业暂未抽出独立专栏或重大工程，可点右上查看本省全部工程清单。</div>`}
          </div>
        </div>` : ""}
      </article>`;
    }).join("")}</div>` : `<div class="sec-empty">当前筛选条件下暂无匹配省份，可放宽 L2 细分方向或国家侧重过滤条件。</div>`;

    return selectorHtml + bannerHtml + sortToolbar + cardsHtml;
  }

  function renderProvinceCompareTab(sd, maps) {
    const provs = (sd.provincial_capacity || []).map(c => c.region);
    const cellsA = (sd.province_sector_matrix || []).filter(c => c.region === secState.provA);
    const cellsB = secState.provB && secState.provB !== "none" ? (sd.province_sector_matrix || []).filter(c => c.region === secState.provB) : [];
    const bySecA = Object.fromEntries(cellsA.map(c => [c.sector_id, c]));
    const bySecB = Object.fromEntries(cellsB.map(c => [c.sector_id, c]));

    const presets = [
      ["广东", "山东"],
      ["上海", "北京"],
      ["江苏", "浙江"],
      ["内蒙古", "海南"],
      ["四川", "安徽"]
    ];

    const ctrl = `<div class="sec-toolbar">
      <div class="ind-filters">
        <label>主分析省份 A：
          <select aria-label="选择主分析省份" onchange="secState.provA=this.value; triggerSecUrlSync(); renderSectorsView()">
            ${provs.map(r => `<option value="${esc(r)}" ${r === secState.provA ? "selected" : ""}>${esc(r)}</option>`).join("")}
          </select>
        </label>
        <label>对照省份 B：
          <select aria-label="选择对照省份" onchange="secState.provB=this.value; triggerSecUrlSync(); renderSectorsView()">
            <option value="none" ${secState.provB === "none" ? "selected" : ""}>（单省视图）</option>
            ${provs.map(r => `<option value="${esc(r)}" ${r === secState.provB ? "selected" : ""}>${esc(r)}</option>`).join("")}
          </select>
        </label>
      </div>
      <div class="sec-sort-group">
        <span class="sec-sub-lbl">典型对标预设：</span>
        ${presets.map(([a, b]) => `<button type="button" class="ind-preset-btn ${secState.provA === a && secState.provB === b ? "active" : ""}" onclick="applyComparePreset('${esc(a)}','${esc(b)}')">${esc(a)} vs ${esc(b)}</button>`).join("")}
      </div>
    </div>`;

    function renderCapPanel(reg, cells) {
      if (!reg || reg === "none") return "";
      const cap = maps.capByReg[reg] || {};
      const cl = maps.clusterByReg[reg];
      const p1s = cells.filter(c => c.priority_tier === "P1").sort((x, y) => y.budget_share - x.budget_share);
      const provInd = getProvIndItems(reg, null);
      const macroSnap = getProvMacroSnapshot(reg, null);
      const regCols = maps.colsByReg[reg] || [];
      const regProjs = maps.projsByReg[reg] || [];
      const repColsProjs = []
        .concat(regCols.filter(x => x.col_kind === "engineering" || x.col_kind === "industry").slice(0, 2).map(x => ({
          label: `专栏${x.col_no}·${x.title}`, doc_id: x.doc_id, article_seq: x.article_seq, quote: x.quote
        })))
        .concat(regProjs.slice(0, 4).map(x => ({
          label: x.project_name, doc_id: x.doc_id, article_seq: x.article_seq, quote: x.quote
        })))
        .slice(0, 4);
      return `<div class="sec-cap-card">
        <div class="sec-cap-card-head">
          <strong>${esc(reg)} · 2025 承载底座与“十五五”主航道</strong>
          <span class="sec-cap-badge">${esc((CAP_META[cap.capacity_tier] || {}).label || cap.capacity_tier)} (承载指数 ${cap.capacity_index})</span>
        </div>
        <div class="sec-cap-nums">
          <span>2025 GDP：<b>${fmtNum(cap.gdp_2025_yi, " 亿元")}</b></span>
          <span>一般公共预算收入：<b>${fmtNum(cap.fiscal_rev_2025_yi, " 亿元")}</b></span>
          <span>一般公共预算支出：<b>${fmtNum(cap.fiscal_exp_2025_yi, " 亿元")}</b></span>
        </div>
        <div class="sec-cap-p1">P1 核心支柱（${p1s.length} 个）：${p1s.map(c => `<button type="button" class="sec-p-badge sec-p1" onclick="selectL1Sector('${esc(c.sector_id)}'); setSecTab('sector')">${esc(c.sector_code)} ${esc(c.sector_name)} ${fmtPct(c.budget_share)} (LQ ${c.policy_lq})</button>`).join(" ")}</div>
        ${cl ? `<div class="sec-cap-cluster">省域产业集群口径：<b>${esc(cl.cluster_label)}</b> — ${esc(cl.note)}</div>` : ""}
        <div class="sec-cap-proj-row">
          <div class="sec-cap-3d-tags">
            <span class="sec-muted-chip">${regCols.length ? `专栏 ${regCols.length} 处` : "无独立专栏"} · 重大工程 ${regProjs.length} 项</span>
            ${repColsProjs.map(rp => `<button type="button" class="sec-proj-chip" onclick="jumpFromSector(${rp.doc_id}, ${rp.article_seq})" title="${esc(rp.quote)}">${esc(rp.label)} →</button>`).join("")}
          </div>
          <button type="button" class="ind-src-link" onclick="openSecCrossCut('${regCols.length ? "columns" : "project"}', { region: '${esc(reg)}' })">筛选本省全部专栏/工程 →</button>
        </div>
        <div class="sec-cap-3d">
          <div class="sec-cap-3d-tags">
            ${provInd.items.map(({ rec: ir }) => `<span class="sec-muted-chip">${esc(ir.metric_name || ir.raw_name)}：<b>${esc(ir.display_target)}</b></span>`).join("")}
            <span class="sec-muted-chip">${macroSnap ? "✓ 已接入 2025 分项宏观底盘" : "基础承载口径（分项待扩充）"}</span>
          </div>
          <div class="sec-cap-3d-actions">
            <button type="button" class="mini-btn" onclick="openSecEvolution('${esc(reg)}')">建议→纲要演进 →</button>
            <button type="button" class="mini-btn" onclick="openIndicatorsPage('ledger', { region: '${esc(reg)}' })">本省指标台账 ↗</button>
            ${macroSnap ? `<button type="button" class="mini-btn primary" onclick="openMacroPage('trend', { region: '${esc(macroSnap.regId)}', period: '15th' })">本省宏观底盘 ↗</button>` : ""}
          </div>
        </div>
      </div>`;
    }

    const orderedSecs = (sd.taxonomy || []).slice().sort((x, y) => {
      const ca = bySecA[x.id], cb = bySecA[y.id];
      return ((cb ? cb.budget_share : 0) - (ca ? ca.budget_share : 0));
    });

    const maxShare = Math.max(0.14, ...cellsA.map(c => c.budget_share), ...cellsB.map(c => c.budget_share));

    const tableRows = orderedSecs.map(s => {
      const a = bySecA[s.id];
      const b = bySecB[s.id];
      const pma = a ? (PRIORITY_META[a.priority_tier] || PRIORITY_META.P4) : PRIORITY_META.P4;
      const barA = a ? Math.round((a.budget_share / maxShare) * 100) : 0;
      const barB = b ? Math.round((b.budget_share / maxShare) * 100) : 0;
      return `<tr>
        <td>
          <button type="button" class="sec-tbl-link" onclick="selectL1Sector('${esc(s.id)}'); setSecTab('sector')">
            <span class="sec-code-pill">${esc(s.code)}</span> ${esc(s.name)}
          </button>
        </td>
        <td>
          ${a ? `<div class="sec-bar-row">
            <span class="sec-p-badge ${pma.cls}">${esc(a.priority_tier)}</span>
            <div class="sec-bar-track"><div class="sec-bar-fill fill-${esc(a.priority_tier.toLowerCase())}" style="width:${barA}%"></div></div>
            <span class="sec-bar-num">${fmtPct(a.budget_share)}</span>
            <span class="sec-lq-mini">LQ ${a.policy_lq.toFixed(2)}</span>
            ${a.national_emphasis && a.national_emphasis.has_emphasis ? `<span class="sec-ln-mini ${esc((LN_META[a.national_emphasis.highest_layer] || {}).cls)}">${esc(a.national_emphasis.highest_layer)}</span>` : ""}
            ${a.article_seq > 0 ? `<button type="button" class="ind-src-link" onclick="jumpFromSector(${a.doc_id}, ${a.article_seq})">原文→</button>` : ""}
          </div>` : "—"}
        </td>
        ${cellsB.length ? `<td>
          ${b ? `<div class="sec-bar-row">
            <span class="sec-p-badge ${(PRIORITY_META[b.priority_tier] || {}).cls}">${esc(b.priority_tier)}</span>
            <div class="sec-bar-track"><div class="sec-bar-fill fill-${esc(b.priority_tier.toLowerCase())}" style="width:${barB}%"></div></div>
            <span class="sec-bar-num">${fmtPct(b.budget_share)}</span>
            <span class="sec-lq-mini">LQ ${b.policy_lq.toFixed(2)}</span>
            ${b.national_emphasis && b.national_emphasis.has_emphasis ? `<span class="sec-ln-mini ${esc((LN_META[b.national_emphasis.highest_layer] || {}).cls)}">${esc(b.national_emphasis.highest_layer)}</span>` : ""}
            ${b.article_seq > 0 ? `<button type="button" class="ind-src-link" onclick="jumpFromSector(${b.doc_id}, ${b.article_seq})">原文→</button>` : ""}
          </div>` : "—"}
        </td>` : ""}
      </tr>`;
    }).join("");

    return ctrl + `<div class="sec-compare-panels">${renderCapPanel(secState.provA, cellsA)}${cellsB.length ? renderCapPanel(secState.provB, cellsB) : ""}</div>
      <div class="ind-table-wrap"><table class="ind-table">
        <thead><tr>
          <th style="width:26%">L1 主行业（按 ${esc(secState.provA)} 预算占比降序，Σw = 100%）</th>
          <th>${esc(secState.provA)} 省内分配、LQ 与国家侧重</th>
          ${cellsB.length ? `<th>${esc(secState.provB)} 省内分配、LQ 与国家侧重</th>` : ""}
        </tr></thead>
        <tbody>${tableRows}</tbody>
      </table></div>`;
  }

  function renderCrossCutTab(sd) {
    const xidx = sd.cross_cutting_indexes || {};
    const allCols = xidx.policy_columns_index || [];
    const allProjs = xidx.major_projects_index || [];
    const q = secState.xcQuery.trim().toLowerCase();
    const provRegs = (sd.provincial_capacity || []).map(c => c.region);
    const regionOpts = ["全国"].concat(provRegs);
    const sectorOpts = sd.taxonomy || [];

    const bar = `<div class="sec-toolbar">
      <div class="ind-tab-group">
        <button type="button" class="ind-tab-btn ${secState.xcMode === "columns" ? "active" : ""}" onclick="setSecXcMode('columns')">官方专栏库（${allCols.length}）</button>
        <button type="button" class="ind-tab-btn ${secState.xcMode === "project" ? "active" : ""}" onclick="setSecXcMode('project')">重大工程清单（${allProjs.length}）</button>
        <button type="button" class="ind-tab-btn ${secState.xcMode === "tech" ? "active" : ""}" onclick="setSecXcMode('tech')">关键技术攻关（${(xidx.tech_tackling_index || []).length}）</button>
        <button type="button" class="ind-tab-btn ${secState.xcMode === "badge" ? "active" : ""}" onclick="setSecXcMode('badge')">国家级牌照反查（${(xidx.national_badges_index || []).length}）</button>
      </div>
      <div class="ind-filters">
        ${(secState.xcMode === "columns" || secState.xcMode === "project") ? `
          <select aria-label="按行业筛选" onchange="secState.xcSector=this.value;secState.xcLimit=60;if(typeof syncStateToURL==='function')syncStateToURL();renderSectorsView()">
            <option value="all" ${secState.xcSector === "all" ? "selected" : ""}>所属行业：全部</option>
            ${sectorOpts.map(s => `<option value="${esc(s.id)}" ${secState.xcSector === s.id ? "selected" : ""}>${esc(s.code)} ${esc(s.short_name || s.name)}</option>`).join("")}
            ${secState.xcMode === "columns" ? `
              <option value="comprehensive" ${secState.xcSector === "comprehensive" ? "selected" : ""}>综合规划指标与全局部署</option>
              <option value="non_industry" ${secState.xcSector === "non_industry" ? "selected" : ""}>非产业公共服务与治理专题</option>
            ` : ""}
          </select>
          <select aria-label="按区域筛选" onchange="secState.xcRegion=this.value;secState.xcLimit=60;if(typeof syncStateToURL==='function')syncStateToURL();renderSectorsView()">
            <option value="all" ${secState.xcRegion === "all" ? "selected" : ""}>区域：全部（全国+31省）</option>
            ${regionOpts.map(r => `<option value="${esc(r)}" ${secState.xcRegion === r ? "selected" : ""}>${esc(r)}</option>`).join("")}
          </select>
          <select aria-label="按文件层级筛选" onchange="secState.xcLevel=this.value;secState.xcLimit=60;if(typeof syncStateToURL==='function')syncStateToURL();renderSectorsView()">
            <option value="all" ${secState.xcLevel === "all" ? "selected" : ""}>文件层级：全部</option>
            <option value="national_outline" ${secState.xcLevel === "national_outline" ? "selected" : ""}>国家纲要</option>
            <option value="national_special" ${secState.xcLevel === "national_special" ? "selected" : ""}>国家专项</option>
            <option value="provincial_outline" ${secState.xcLevel === "provincial_outline" ? "selected" : ""}>省级纲要</option>
            <option value="provincial_special" ${secState.xcLevel === "provincial_special" ? "selected" : ""}>省级专项</option>
            ${secState.xcMode === "columns" ? `<option value="provincial_advice" ${secState.xcLevel === "provincial_advice" ? "selected" : ""}>省级建议</option>` : ""}
          </select>
        ` : ""}
        ${secState.xcMode === "columns" ? `
          <select aria-label="按专栏类型筛选" onchange="secState.xcKind=this.value;secState.xcLimit=60;triggerSecUrlSync();renderSectorsView()">
            <option value="all" ${secState.xcKind === "all" ? "selected" : ""}>专栏类型：全部</option>
            <option value="engineering" ${secState.xcKind === "engineering" ? "selected" : ""}>重大工程</option>
            <option value="industry" ${secState.xcKind === "industry" ? "selected" : ""}>产业发展</option>
            <option value="indicator" ${secState.xcKind === "indicator" ? "selected" : ""}>量化指标</option>
            <option value="reform" ${secState.xcKind === "reform" ? "selected" : ""}>改革开放</option>
            <option value="livelihood" ${secState.xcKind === "livelihood" ? "selected" : ""}>民生治理</option>
            <option value="other" ${secState.xcKind === "other" ? "selected" : ""}>专项部署</option>
          </select>
        ` : ""}
        ${secState.xcMode === "project" ? `
          <select aria-label="按提取来源筛选" onchange="secState.xcEntrySource=this.value;secState.xcLimit=60;triggerSecUrlSync();renderSectorsView()">
            <option value="all" ${secState.xcEntrySource === "all" ? "selected" : ""}>提取来源：全部</option>
            <option value="column_item" ${secState.xcEntrySource === "column_item" ? "selected" : ""}>专栏项目</option>
            <option value="paragraph_project" ${secState.xcEntrySource === "paragraph_project" ? "selected" : ""}>正文工程</option>
            <option value="carrier_slot" ${secState.xcEntrySource === "carrier_slot" ? "selected" : ""}>重点载体</option>
          </select>
        ` : ""}
        <input type="search" data-sec-search="xcQuery" value="${esc(secState.xcQuery)}" placeholder="反查专栏/工程名称/子项目/省份..." oninput="onSecSearchInput('xcQuery', this)" />
        <button type="button" class="sec-act-btn primary" onclick="exportCrossCutFilteredCSV()" title="导出当前筛选命中的全量 CSV 表格"><svg class="ico" aria-hidden="true"><use href="#i-download"/></svg> 导出当前筛选 CSV</button>
      </div>
    </div>`;

    if (secState.xcMode === "columns") {
      const items = getFilteredColumns(sd);
      const shown = items.slice(0, secState.xcLimit);
      const gridHtml = shown.length ? `<div class="sec-col-grid">${shown.map(col => {
        const km = COL_KIND_META[col.col_kind] || COL_KIND_META.other;
        const canJumpSec = col.sector_id !== "comprehensive" && col.sector_id !== "non_industry";
        return `<article class="sec-col-card">
          <div class="sec-col-head">
            <div class="sec-col-title-row">
              <span class="sec-col-no">专栏 ${esc(col.col_no)}</span>
              <strong>${esc(col.title)}</strong>
            </div>
            <span class="sec-col-kind ${km.cls}">${esc(km.label)}</span>
          </div>
          <div class="sec-col-subitems">
            <span class="sec-muted-chip">${esc(col.region)} · ${esc(LEVEL_LABEL[col.source_level] || col.source_level)}</span>
            ${canJumpSec ? `<button type="button" class="sec-code-pill" onclick="selectL1Sector('${esc(col.sector_id)}'); setSecTab('sector')">${esc(col.sector_name)} →</button>` : `<span class="sec-muted-chip">${esc(col.sector_name)}</span>`}
            ${(col.l2_tags || []).map(t => `<span class="sec-l2-pill">${esc(t)}</span>`).join("")}
          </div>
          ${(col.sub_items || []).length ? `<div class="sec-col-subitems">${col.sub_items.map(sub => `<span class="sec-col-subchip">${esc(sub)}</span>`).join("")}</div>` : ""}
          <div class="sec-quote-box">
            <div class="sec-quote-meta">
              <span>《${esc(col.doc_title)}》第${col.article_seq}条</span>
              <span class="sec-verified-tag">✓ 原文已核验</span>
            </div>
            <p class="sec-quote-txt">${esc(col.quote)}</p>
          </div>
          <div class="sec-col-foot">
            <span>编号：${esc(col.id)}</span>
            <button type="button" class="mini-btn primary" onclick="jumpFromSector(${col.doc_id}, ${col.article_seq})">直达原文第${col.article_seq}条 →</button>
          </div>
        </article>`;
      }).join("")}</div>` : `<div class="sec-empty">当前筛选条件下暂无匹配专栏，可放宽行业、区域或文件层级条件。</div>`;

      const moreHtml = items.length > shown.length ? `<div class="sec-more-row"><span>已展示 ${shown.length} / ${items.length} 处专栏</span><button type="button" class="ind-preset-btn" onclick="loadMoreSecXc()">加载更多（+60）</button></div>` : (items.length ? `<div class="sec-more-row">共匹配 ${items.length} 处官方专栏</div>` : "");
      return bar + gridHtml + moreHtml;
    }

    if (secState.xcMode === "tech") {
      const items = (xidx.tech_tackling_index || []).filter(it => !q || (it.tech_theme + it.sector_name + (it.provincial_refs || []).map(p => p.region).join(" ")).toLowerCase().includes(q));
      return bar + `<div class="sec-card-grid">${items.map(it => `<div class="sec-prov-card">
        <div class="sec-card-head">
          <strong>${esc(it.tech_theme)}</strong>
          <button type="button" class="sec-code-pill" onclick="selectL1Sector('${esc(it.sector_id)}'); setSecTab('sector')">${esc(it.sector_name)} →</button>
        </div>
        <div class="sec-muted-line">国家文件命中 ${it.national_count} 份 ｜ 省级纲要覆盖 ${it.provincial_count} 省</div>
        ${(it.national_refs || []).slice(0, 2).map(nr => `<div class="sec-ln-line"><strong>[国家]</strong>《${esc(nr.title)}》第${nr.article_seq}条：${esc(nr.quote)} <button type="button" class="ind-src-link" onclick="jumpFromSector(${nr.doc_id}, ${nr.article_seq})">原文→</button></div>`).join("")}
        <div class="sec-l2-tags">${(it.provincial_refs || []).map(pr => `<button type="button" class="sec-sp-chip" onclick="jumpFromSector(${pr.doc_id}, ${pr.article_seq})">${esc(pr.region)} 第${pr.article_seq}条 →</button>`).join("")}</div>
      </div>`).join("")}</div>`;
    }

    if (secState.xcMode === "project") {
      const items = getFilteredProjects(sd);
      const shown = items.slice(0, secState.xcLimit);
      const tblHtml = shown.length ? `<div class="ind-table-wrap"><table class="ind-table">
        <thead><tr><th style="width:20%">工程项目名称</th><th style="width:12%">区域与层级</th><th style="width:9%">提取来源</th><th style="width:20%">关联 L1 / L2</th><th>原文依据（100% 核验）</th><th style="width:9%">原文定位</th></tr></thead>
        <tbody>${shown.map(it => `<tr>
          <td><strong>${esc(it.project_name)}</strong></td>
          <td>${esc(it.region)}<br/><span class="sec-muted-chip">${esc(LEVEL_LABEL[it.source_level] || it.source_level)}</span></td>
          <td><span class="sec-muted-chip">${esc(ENTRY_SOURCE_LABEL[it.entry_source] || it.entry_source)}</span></td>
          <td><button type="button" class="sec-tbl-link" onclick="selectL1Sector('${esc(it.sector_id)}'); setSecTab('sector')">${esc(it.sector_name)}</button>${(it.l2_tags || []).length ? `<div class="sec-l2-tags" style="margin-top:3px;">${it.l2_tags.map(t => `<span class="sec-l2-pill">${esc(t)}</span>`).join("")}</div>` : ""}</td>
          <td><small>《${esc(it.doc_title)}》：${esc(it.quote)}</small></td>
          <td><button type="button" class="ind-src-link" onclick="jumpFromSector(${it.doc_id}, ${it.article_seq})">第${it.article_seq}条 →</button></td>
        </tr>`).join("")}</tbody>
      </table></div>` : `<div class="sec-empty">当前筛选条件下暂无匹配重大工程，可放宽行业、区域或来源过滤条件。</div>`;
      const moreHtml = items.length > shown.length ? `<div class="sec-more-row"><span>已展示 ${shown.length} / ${items.length} 项重大工程</span><button type="button" class="ind-preset-btn" onclick="loadMoreSecXc()">加载更多（+60）</button></div>` : (items.length ? `<div class="sec-more-row">共匹配 ${items.length} 项重大工程（覆盖 ${new Set(items.map(x => x.region)).size} 个区域）</div>` : "");
      return bar + tblHtml + moreHtml;
    }

    const badges = (xidx.national_badges_index || []).filter(b => !q || (b.badge_name + (b.regions || []).join(" ")).toLowerCase().includes(q));
    return bar + `<div class="sec-card-grid">${badges.map(b => `<div class="sec-prov-card">
      <div class="sec-card-head">
        <strong>${esc(b.badge_name)}</strong>
        <span class="sec-ln-badge sec-ln3">${esc(b.layer)}</span>
      </div>
      <p class="sec-quote-txt">${esc(b.source_note)}</p>
      <div class="sec-l2-tags">${(b.regions || []).map(r => `<button type="button" class="sec-sp-chip" onclick="secState.provA='${esc(r)}'; setSecTab('province')">${esc(r)} →</button>`).join("")}</div>
    </div>`).join("")}</div>`;
  }

  function renderAuditFallbackTab(sd) {
    const res = sd.unmapped_industry_residual || {};
    const topics = sd.non_industry_topics || [];
    const caps = sd.provincial_capacity || [];
    const spMap = Object.fromEntries((sd.special_plan_bindings || []).map(b => [b.doc_id, b]));

    const resHtml = `<div class="sec-nat-banner">
      <div class="sec-nat-title-row">
        <h3>① 未映射产业余量审计池（unmapped_industry_residual）</h3>
        <span class="sec-p-badge sec-p1">覆盖率 ${(Number(res.coverage_rate || 0) * 100).toFixed(2)}%</span>
        <span class="sec-warn-chip">严格不参与 Σw=100% 计分与 P1–P4 评级</span>
      </div>
      <p class="sec-muted-line">${esc(res.note)} 当前统计：全部有效产业句段 ${res.total_industry_clauses} 条，已归入 18 L1 闭环 ${res.covered_clauses} 条，未映射余量 ${res.unmapped_clauses} 条。</p>
      ${(res.top_unmapped_terms || []).length ? `<div class="ind-table-wrap" style="max-height:320px;margin-top:8px;"><table class="ind-table">
        <thead><tr><th>待审查长尾词条</th><th>频次</th><th>涉及省份</th><th>原文例句与跳转</th></tr></thead>
        <tbody>${(res.top_unmapped_terms || []).slice(0, 25).map(t => {
          const s = (t.samples || [])[0];
          return `<tr>
            <td><strong>${esc(t.term)}</strong></td>
            <td>${t.count}</td>
            <td>${esc((t.regions || []).join("、"))}</td>
            <td>${s ? `${esc(s.quote)} <button type="button" class="ind-src-link" onclick="jumpFromSector(${s.doc_id}, ${s.article_seq})">${esc(s.region)}第${s.article_seq}条→</button>` : "—"}</td>
          </tr>`;
        }).join("")}</tbody>
      </table></div>` : `<div class="sec-muted-line">未发现成规模的未映射行业词条。</div>`}
    </div>`;

    const topicHtml = `<div class="sec-nat-banner">
      <div class="sec-nat-title-row">
        <h3>② 非产业公共服务与治理专题池（non_industry_topics）</h3>
        <span class="sec-muted-chip">承接 GB/T 4754 P/Q/S 门类及 15 份非产业专项（不计入产业预算）</span>
      </div>
      <div class="sec-card-grid" style="margin-top:8px;">${topics.map(tp => `<div class="sec-prov-card">
        <div class="sec-card-head">
          <strong>${esc(tp.name)}</strong>
          <span class="sec-muted-chip">GB/T 4754: ${esc((tp.gbt4754_sections || []).join("/"))}</span>
        </div>
        <p class="sec-quote-txt">${esc(tp.summary)}</p>
        <div class="sec-l2-tags">${(tp.special_doc_ids || []).map(did => {
          const sp = spMap[did];
          return sp ? `<button type="button" class="sec-sp-chip" onclick="jumpFromSector(${did}, 1)">${esc(sp.title)} →</button>` : "";
        }).join("")}</div>
      </div>`).join("")}</div>
    </div>`;

    const capHtml = `<div class="sec-nat-banner">
      <div class="sec-nat-title-row">
        <h3>③ 31 省 2025 官方 GDP 与一般公共预算收支承载力口径台账</h3>
        <span class="sec-muted-chip">独立展示经济财政体量，严禁虚构填值（宁夏一般公共预算支出决算标“待核实”）</span>
      </div>
      <div class="ind-table-wrap" style="max-height:380px;margin-top:8px;"><table class="ind-table">
        <thead><tr><th>省份</th><th>区域</th><th>承载档位</th><th>承载指数</th><th>2025 GDP（亿元）</th><th>2025 财收（亿元）</th><th>2025 财支（亿元）</th><th>官方来源出处</th></tr></thead>
        <tbody>${caps.map(c => `<tr>
          <td><strong>${esc(c.region)}</strong></td>
          <td>${esc(c.macro_region)}</td>
          <td><span class="sec-cap-badge">${esc(c.capacity_tier)}</span></td>
          <td>${c.capacity_index}</td>
          <td>${fmtNum(c.gdp_2025_yi)}</td>
          <td>${fmtNum(c.fiscal_rev_2025_yi)}</td>
          <td>${c.fiscal_exp_status === "待核实" ? '<span class="sec-warn-chip">待核实</span>' : fmtNum(c.fiscal_exp_2025_yi)}</td>
          <td><small>${esc((c.sources || []).join("；"))}</small></td>
        </tr>`).join("")}</tbody>
      </table></div>
    </div>`;

    return resHtml + topicHtml + capHtml;
  }

  function csvCell(val) {
    if (val === null || val === undefined) return "";
    if (typeof val === "number" && Number.isNaN(val)) return "";
    const s = String(val).replace(/\r?\n+/g, " ").trim();
    if (/[,"\r\n]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
    return s;
  }

  function safeTxt(val, fallback) {
    if (val === null || val === undefined || (typeof val === "number" && Number.isNaN(val))) return fallback || "—";
    const s = String(val).replace(/\r?\n+/g, " ").trim();
    return s || (fallback || "—");
  }

  function getDocMeta(docId) {
    const map = window.docById || {};
    return map[Number(docId)] || null;
  }

  function formatDocCitationLine(docId, docTitleFallback) {
    const id = Number(docId);
    const d = getDocMeta(id);
    if (!d) return `- doc_id=${id}：《${safeTxt(docTitleFallback, "未知文件")}》`;
    const title = d.display_title || d.title || docTitleFallback || ("doc_" + id);
    const docNo = d.doc_no_display || d.doc_no || "";
    const dateStr = d.pub_date || d.sign_date || d.pass_date || "";
    const parts = [`《${title}》`];
    if (docNo) parts.push(`文号 ${docNo}`);
    if (d.issuer) parts.push(`发文机关：${d.issuer}`);
    if (dateStr) parts.push(`日期：${dateStr}`);
    if (d.plan_period) parts.push(`周期：${d.plan_period}`);
    return `- doc_id=${id}：${parts.join("｜")}`;
  }

  function downloadTextFile(filename, content, mime) {
    try {
      const text = content.charCodeAt(0) === 0xFEFF ? content : ("\uFEFF" + content);
      const blob = new Blob([text], { type: mime || "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => {
        try { URL.revokeObjectURL(url); } catch (_) {}
        if (a.parentNode) a.parentNode.removeChild(a);
      }, 150);
      return true;
    } catch (_) {
      return false;
    }
  }

  function copyToClipboard(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(text).catch(() => fallbackCopyText(text));
    }
    return fallbackCopyText(text);
  }

  function fallbackCopyText(text) {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      return Promise.resolve();
    } catch (e) {
      return Promise.reject(e);
    }
  }

  function flashBtnOk(btnEl, okText) {
    if (!btnEl) return;
    if (!btnEl.dataset.origHtml) btnEl.dataset.origHtml = btnEl.innerHTML;
    if (btnEl.dataset.okTimer) clearTimeout(Number(btnEl.dataset.okTimer));
    btnEl.classList.add("sec-btn-ok");
    btnEl.innerHTML = `<svg class="ico" aria-hidden="true"><use href="#i-clip"/></svg> ${esc(okText)}`;
    btnEl.dataset.okTimer = String(setTimeout(() => {
      btnEl.classList.remove("sec-btn-ok");
      if (btnEl.dataset.origHtml) btnEl.innerHTML = btnEl.dataset.origHtml;
    }, 1800));
  }

  window.buildSectorsShareURL = function () {
    triggerSecUrlSync();
    const u = new URL(window.location.href);
    const p = typeof window.getSectorsSearchParams === "function"
      ? window.getSectorsSearchParams()
      : new URLSearchParams({ mode: "sectors", stab: secState.tab || "sector", sec: secState.sectorId || "" });
    u.search = p.toString();
    return u.toString();
  };

  window.copySectorsShareLink = function (btnEl) {
    const url = window.buildSectorsShareURL();
    copyToClipboard(url).then(() => flashBtnOk(btnEl, "已复制直链")).catch(() => {});
    return url;
  };

  window.buildSectorsMatrixCSV = function () {
    const sd = getSecData();
    if (!sd) return "";
    const maps = buildMaps(sd);
    const header = [
      "province", "macro_region", "capacity_tier", "gdp_2025_yi", "fiscal_rev_2025_yi", "fiscal_exp_2025_yi",
      "pillar_code", "pillar_name", "sector_code", "sector_id", "sector_name",
      "priority_tier", "rank_in_province", "budget_share_pct", "policy_lq", "lq_badge",
      "fiscal_weighted_score", "ln_highest_layer", "ln1_count", "evidence_richness",
      "l2_tags", "local_columns_count", "local_projects_count", "doc_id", "article_seq", "article_title", "quote"
    ];
    const lines = [header.map(csvCell).join(",")];
    (sd.province_sector_matrix || []).forEach(c => {
      const cap = maps.capByReg[c.region] || {};
      const pmeta = maps.pillarById[c.pillar_id] || {};
      const ne = c.national_emphasis || {};
      const evr = c.evidence_richness || {};
      const regSecKey = `${c.region}__${c.sector_id}`;
      const colsCnt = (maps.colsByRegSec[regSecKey] || []).length;
      const projsCnt = (maps.projsByRegSec[regSecKey] || []).length;
      const fiscalExpVal = (cap.fiscal_exp_status === "待核实" || cap.fiscal_exp_2025_yi === null || cap.fiscal_exp_2025_yi === undefined)
        ? "待核实"
        : cap.fiscal_exp_2025_yi;
      const row = [
        c.region || "",
        cap.macro_region || "",
        c.capacity_tier || cap.capacity_tier || "",
        cap.gdp_2025_yi == null ? "" : cap.gdp_2025_yi,
        cap.fiscal_rev_2025_yi == null ? "" : cap.fiscal_rev_2025_yi,
        fiscalExpVal,
        pmeta.code || "",
        pmeta.name || "",
        c.sector_code || "",
        c.sector_id || "",
        c.sector_name || "",
        c.priority_tier || "",
        c.priority_rank == null ? "" : c.priority_rank,
        (Number(c.budget_share || 0) * 100).toFixed(2),
        Number(c.policy_lq || 0).toFixed(2),
        c.lq_badge || "",
        Number(c.fiscal_weighted_score || 0).toFixed(2),
        ne.highest_layer || "NONE",
        (ne.l_n1_refs || []).length,
        evr.badge || "",
        (c.l2_tags || []).join("；"),
        colsCnt,
        projsCnt,
        c.doc_id == null ? "" : c.doc_id,
        c.article_seq == null ? "" : c.article_seq,
        c.article_title || "",
        c.quote || ""
      ];
      lines.push(row.map(csvCell).join(","));
    });
    return "\uFEFF" + lines.join("\r\n");
  };

  window.exportSectorsMatrixCSV = function () {
    const csv = window.buildSectorsMatrixCSV();
    if (!csv) return false;
    return downloadTextFile("thegreatplan_15th_558_matrix.csv", csv, "text/csv;charset=utf-8");
  };

  window.buildCrossCutFilteredCSV = function () {
    const sd = getSecData();
    if (!sd) return "";
    const xidx = sd.cross_cutting_indexes || {};
    const mode = secState.xcMode || "columns";
    if (mode === "columns") {
      const items = getFilteredColumns(sd);
      const header = [
        "id", "col_no", "title", "col_kind", "region", "source_level",
        "sector_id", "sector_name", "l2_tags", "sub_items",
        "doc_id", "doc_title", "article_seq", "quote", "citation_issuer", "citation_doc_no"
      ];
      const lines = [header.map(csvCell).join(",")];
      items.forEach(col => {
        const d = getDocMeta(col.doc_id);
        const km = COL_KIND_META[col.col_kind] || COL_KIND_META.other;
        lines.push([
          col.id || "",
          col.col_no || "",
          col.title || "",
          km.label || col.col_kind || "",
          col.region || "",
          LEVEL_LABEL[col.source_level] || col.source_level || "",
          col.sector_id || "",
          col.sector_name || "",
          (col.l2_tags || []).join("；"),
          (col.sub_items || []).join("；"),
          col.doc_id == null ? "" : col.doc_id,
          col.doc_title || "",
          col.article_seq == null ? "" : col.article_seq,
          col.quote || "",
          d ? (d.issuer || "") : "",
          d ? (d.doc_no_display || d.doc_no || "") : ""
        ].map(csvCell).join(","));
      });
      return "\uFEFF" + lines.join("\r\n");
    }
    if (mode === "project") {
      const items = getFilteredProjects(sd);
      const header = [
        "id", "project_name", "entry_source", "region", "source_level",
        "sector_id", "sector_name", "l2_tags",
        "doc_id", "doc_title", "article_seq", "quote", "citation_issuer", "citation_doc_no", "verified"
      ];
      const lines = [header.map(csvCell).join(",")];
      items.forEach(it => {
        const d = getDocMeta(it.doc_id);
        lines.push([
          it.id || "",
          it.project_name || "",
          ENTRY_SOURCE_LABEL[it.entry_source] || it.entry_source || "",
          it.region || "",
          LEVEL_LABEL[it.source_level] || it.source_level || "",
          it.sector_id || "",
          it.sector_name || "",
          (it.l2_tags || []).join("；"),
          it.doc_id == null ? "" : it.doc_id,
          it.doc_title || "",
          it.article_seq == null ? "" : it.article_seq,
          it.quote || "",
          d ? (d.issuer || "") : "",
          d ? (d.doc_no_display || d.doc_no || "") : "",
          "已核验"
        ].map(csvCell).join(","));
      });
      return "\uFEFF" + lines.join("\r\n");
    }
    if (mode === "tech") {
      const q = (secState.xcQuery || "").trim().toLowerCase();
      const items = (xidx.tech_tackling_index || []).filter(it => !q || (it.tech_theme + it.sector_name + (it.provincial_refs || []).map(p => p.region).join(" ")).toLowerCase().includes(q));
      const lines = [["tech_theme", "sector_id", "sector_name", "national_count", "provincial_count", "regions"].map(csvCell).join(",")];
      items.forEach(it => {
        lines.push([
          it.tech_theme || "", it.sector_id || "", it.sector_name || "",
          it.national_count || 0, it.provincial_count || 0,
          (it.provincial_refs || []).map(p => p.region).join("、")
        ].map(csvCell).join(","));
      });
      return "\uFEFF" + lines.join("\r\n");
    }
    const q = (secState.xcQuery || "").trim().toLowerCase();
    const badges = (xidx.national_badges_index || []).filter(b => !q || (b.badge_name + (b.regions || []).join(" ")).toLowerCase().includes(q));
    const lines = [["badge_name", "layer", "source_note", "regions"].map(csvCell).join(",")];
    badges.forEach(b => {
      lines.push([b.badge_name || "", b.layer || "", b.source_note || "", (b.regions || []).join("、")].map(csvCell).join(","));
    });
    return "\uFEFF" + lines.join("\r\n");
  };

  window.exportCrossCutFilteredCSV = function () {
    const csv = window.buildCrossCutFilteredCSV();
    if (!csv) return false;
    const mode = secState.xcMode || "columns";
    return downloadTextFile(`thegreatplan_15th_crosscut_${mode}.csv`, csv, "text/csv;charset=utf-8");
  };

  window.buildSectorsMarkdownReport = function () {
    const sd = getSecData();
    if (!sd) return "";
    const maps = buildMaps(sd);
    const au = sd.audit_summary || {};
    const citedDocs = new Map();
    const cite = (docId, fallbackTitle) => {
      if (docId == null || docId === "") return;
      const n = Number(docId);
      if (!Number.isFinite(n) || n <= 0) return;
      if (!citedDocs.has(n)) citedDocs.set(n, fallbackTitle || "");
    };
    const shareUrl = window.buildSectorsShareURL();
    const out = [];
    const ts = new Date().toISOString().slice(0, 10);

    if (secState.tab === "sector") {
      const sec = maps.secById[secState.sectorId] || sd.taxonomy[0];
      const chain = maps.chainBySec[sec.id] || {};
      const pmeta = maps.pillarById[sec.pillar_id] || {};
      const ps = (chain.priority_summary && chain.priority_summary.counts) || {};
      const natRecs = []
        .concat((chain.central_advice_record_ids || []).map(id => maps.natRecById[id]).filter(Boolean))
        .concat((chain.national_outline_record_ids || []).map(id => maps.natRecById[id]).filter(Boolean));
      const nsBindings = chain.national_special_bindings || [];
      const secCols = maps.colsBySec[sec.id] || [];
      const natSecCols = secCols.filter(c => c.source_level === "national_outline" || c.source_level === "national_special");
      const natAnchors = getSectorNatAnchors(sec);
      const cells = getFilteredSectorCells(sd, sec);

      out.push(`# 「五年规划通」十五五重点行业研报：${sec.code} ${sec.name}`);
      out.push("");
      out.push(`> 生成日期：${ts} ｜ 数据口径：十五五重点行业 v2.3（Σw=100% 省内归一化 · 原文子串 100% 核验）`);
      out.push(`> 复现直链：${shareUrl}`);
      out.push("");
      out.push("## 一、行业定位与全国 31 省分布");
      out.push(`- 所属板块：${safeTxt(pmeta.code)} ${safeTxt(pmeta.name)} ｜ GB/T 4754 门类：${(sec.gbt4754_sections || []).join("/") || "—"}`);
      out.push(`- 31 省优先级分布：P1 核心支柱 ${ps.P1 || 0} 省 · P2 重点培育 ${ps.P2 || 0} 省 · P3 协同配套 ${ps.P3 || 0} 省 · P4 泛化/未展开 ${ps.P4 || 0} 省`);
      out.push(`- 国家文件直点（L-N1）：${((chain.priority_summary || {}).ln1_regions || []).length} 省`);
      out.push("");
      out.push("## 二、中央“十五五”建议与国家“十五五”纲要原文依据");
      natRecs.forEach(nr => {
        cite(nr.doc_id, nr.doc_title || nr.title);
        const lbl = nr.level === "central_advice" ? "中央“十五五”建议" : "国家“十五五”纲要";
        out.push(`- **${lbl} · ${safeTxt(nr.article_no)}**（doc_id=${nr.doc_id} 第${nr.article_seq}条）：${safeTxt(nr.quote)}`);
      });
      if (nsBindings.length) {
        out.push("");
        out.push("### 国家专项规划绑定");
        nsBindings.forEach(sp => {
          cite(sp.doc_id, sp.title);
          out.push(`- ${sp.title}（${sp.binding_type === "core_sector" ? "核心专项" : "协同支撑"}，doc_id=${sp.doc_id}）`);
        });
      }
      if (natSecCols.length) {
        out.push("");
        out.push("### 国家层面官方专栏");
        natSecCols.slice(0, 8).forEach(col => {
          cite(col.doc_id, col.doc_title);
          out.push(`- [${LEVEL_LABEL[col.source_level] || col.source_level}] 专栏 ${col.col_no}《${col.title}》（doc_id=${col.doc_id} 第${col.article_seq}条）：${safeTxt(col.quote)}`);
        });
      }
      if (natAnchors.indAnchors.length || natAnchors.macAnchors.length) {
        out.push("");
        out.push("## 三、十五五国家定量锚点与 2025 宏观起点");
        natAnchors.indAnchors.forEach(a => out.push(`- [十五五指标·${a.levelLabel}] ${a.name}：**${a.target}**`));
        natAnchors.macAnchors.forEach(m => out.push(`- [2025全国宏观] ${m.name}：**${m.valText}**`));
      }
      out.push("");
      out.push(`## 四、省域穿透评估清单（当前筛选命中 ${cells.length} / 31 省）`);
      const filterDesc = [
        `排序=${secState.sortView}`,
        secState.l2Filter !== "all" ? `L2=${secState.l2Filter}` : "",
        secState.priorityFilter !== "all" ? `优先级=${secState.priorityFilter}` : "",
        secState.capFilter !== "all" ? `承载=${secState.capFilter}` : "",
        secState.lnFilter !== "all" ? `国家侧重=${secState.lnFilter}` : "",
        secState.query.trim() ? `关键词="${secState.query.trim()}"` : ""
      ].filter(Boolean).join(" ｜ ");
      out.push(`筛选条件：${filterDesc || "默认全部"}`);
      out.push("");
      out.push("| 省份 | 优先级/排名 | 省内占比 | 全国 LQ | 2025 GDP / 财支（亿元） | 国家侧重 | 专栏/工程 | 章节与核心引文 |");
      out.push("| --- | --- | --- | --- | --- | --- | --- | --- |");
      cells.forEach(c => {
        cite(c.doc_id, c.article_title);
        const cap = maps.capByReg[c.region] || {};
        const ne = c.national_emphasis || {};
        const regSecKey = `${c.region}__${c.sector_id}`;
        const colCnt = (maps.colsByRegSec[regSecKey] || []).length;
        const projCnt = (maps.projsByRegSec[regSecKey] || []).length;
        const fiscalExpStr = cap.fiscal_exp_status === "待核实" || cap.fiscal_exp_2025_yi == null ? "待核实" : fmtNum(cap.fiscal_exp_2025_yi);
        const quoteCell = c.quote ? `${safeTxt(c.article_no, "")} ${safeTxt(c.article_title, "")}（doc_id=${c.doc_id} 第${c.article_seq}条）：${safeTxt(c.quote).slice(0, 120)}` : "本省纲要未作专门部署";
        out.push(`| ${c.region} | ${c.priority_tier} 第${c.priority_rank}位 | ${fmtPct(c.budget_share)} | ${Number(c.policy_lq || 0).toFixed(2)}× | ${fmtNum(cap.gdp_2025_yi)} / ${fiscalExpStr} | ${ne.highest_layer || "NONE"} | ${colCnt} / ${projCnt} | ${quoteCell.replace(/\|/g, "｜")} |`);
      });
    } else if (secState.tab === "province") {
      const regA = secState.provA || "广东";
      const regB = secState.provB && secState.provB !== "none" ? secState.provB : "";
      const cellsA = (sd.province_sector_matrix || []).filter(c => c.region === regA);
      const cellsB = regB ? (sd.province_sector_matrix || []).filter(c => c.region === regB) : [];
      const bySecA = Object.fromEntries(cellsA.map(c => [c.sector_id, c]));
      const bySecB = Object.fromEntries(cellsB.map(c => [c.sector_id, c]));
      const capA = maps.capByReg[regA] || {};
      const capB = regB ? (maps.capByReg[regB] || {}) : null;

      out.push(`# 「五年规划通」省域十五五产业画像与对比简报：${regA}${regB ? " vs " + regB : ""}`);
      out.push("");
      out.push(`> 生成日期：${ts} ｜ 复现直链：${shareUrl}`);
      out.push("");
      out.push("## 一、2025 经济财政承载与专栏工程规模");
      const fmtCapLine = (reg, cap, cols, projs) => {
        const expTxt = cap.fiscal_exp_status === "待核实" || cap.fiscal_exp_2025_yi == null ? "待核实" : fmtNum(cap.fiscal_exp_2025_yi, " 亿元");
        return `- **${reg}**（${safeTxt(cap.capacity_tier)}，承载指数 ${safeTxt(cap.capacity_index)}）：2025 GDP ${fmtNum(cap.gdp_2025_yi, " 亿元")} ｜ 财收 ${fmtNum(cap.fiscal_rev_2025_yi, " 亿元")} ｜ 财支 ${expTxt} ｜ 专栏 ${cols.length} 处 · 工程 ${projs.length} 项`;
      };
      out.push(fmtCapLine(regA, capA, maps.colsByReg[regA] || [], maps.projsByReg[regA] || []));
      if (regB && capB) out.push(fmtCapLine(regB, capB, maps.colsByReg[regB] || [], maps.projsByReg[regB] || []));

      out.push("");
      out.push("## 二、18 L1 主行业省内预算分配（Σw=100%）与 LQ 对比");
      if (regB) {
        out.push(`| L1 主行业 | ${regA} 优先级/占比/LQ/侧重 | ${regB} 优先级/占比/LQ/侧重 |`);
        out.push("| --- | --- | --- |");
      } else {
        out.push(`| L1 主行业 | ${regA} 优先级 | 省内占比 | 全国 LQ | 国家侧重 |`);
        out.push("| --- | --- | --- | --- | --- |");
      }
      const orderedSecs = (sd.taxonomy || []).slice().sort((x, y) => ((bySecA[y.id] ? bySecA[y.id].budget_share : 0) - (bySecA[x.id] ? bySecA[x.id].budget_share : 0)));
      orderedSecs.forEach(s => {
        const a = bySecA[s.id];
        const b = bySecB[s.id];
        if (a && a.doc_id) cite(a.doc_id, a.article_title);
        if (b && b.doc_id) cite(b.doc_id, b.article_title);
        if (regB) {
          const fmtCell = c => c ? `${c.priority_tier} ｜ ${fmtPct(c.budget_share)} ｜ LQ ${Number(c.policy_lq).toFixed(2)} ｜ ${(c.national_emphasis && c.national_emphasis.highest_layer) || "NONE"}` : "—";
          out.push(`| ${s.code} ${s.name} | ${fmtCell(a)} | ${fmtCell(b)} |`);
        } else {
          out.push(`| ${s.code} ${s.name} | ${a ? a.priority_tier : "—"} | ${a ? fmtPct(a.budget_share) : "—"} | ${a ? Number(a.policy_lq).toFixed(2) : "—"} | ${(a && a.national_emphasis && a.national_emphasis.highest_layer) || "NONE"} |`);
        }
      });

      [regA, regB].filter(Boolean).forEach(reg => {
        const rCols = maps.colsByReg[reg] || [];
        const rProjs = maps.projsByReg[reg] || [];
        if (rCols.length || rProjs.length) {
          out.push("");
          out.push(`## ${reg} 代表性官方专栏与重大工程摘录`);
          rCols.slice(0, 6).forEach(col => {
            cite(col.doc_id, col.doc_title);
            out.push(`- [专栏${col.col_no}] **${col.title}**（${col.sector_name}，doc_id=${col.doc_id} 第${col.article_seq}条）：${safeTxt(col.quote).slice(0, 140)}`);
          });
          rProjs.slice(0, 8).forEach(pr => {
            cite(pr.doc_id, pr.doc_title);
            out.push(`- [工程项目] **${pr.project_name}**（${pr.sector_name}，${ENTRY_SOURCE_LABEL[pr.entry_source] || pr.entry_source}，doc_id=${pr.doc_id} 第${pr.article_seq}条）：${safeTxt(pr.quote).slice(0, 120)}`);
          });
        }
      });
    } else if (secState.tab === "crosscut") {
      const mode = secState.xcMode || "columns";
      const xidx = sd.cross_cutting_indexes || {};
      const filterDesc = [
        `子视角=${mode}`,
        secState.xcSector !== "all" ? `行业=${secState.xcSector}` : "",
        secState.xcRegion !== "all" ? `区域=${secState.xcRegion}` : "",
        secState.xcLevel !== "all" ? `层级=${secState.xcLevel}` : "",
        mode === "columns" && secState.xcKind !== "all" ? `类型=${secState.xcKind}` : "",
        mode === "project" && secState.xcEntrySource !== "all" ? `来源=${secState.xcEntrySource}` : "",
        secState.xcQuery.trim() ? `检索="${secState.xcQuery.trim()}"` : ""
      ].filter(Boolean).join(" ｜ ");
      out.push(`# 「五年规划通」十五五横切反查研报简报（${mode}）`);
      out.push("");
      out.push(`> 生成日期：${ts} ｜ 筛选条件：${filterDesc} ｜ 复现直链：${shareUrl}`);
      out.push("");

      if (mode === "columns") {
        const items = getFilteredColumns(sd);
        out.push(`## 全量匹配官方专栏清单（共 ${items.length} 处，未截断）`);
        out.push("");
        items.forEach((col, idx) => {
          cite(col.doc_id, col.doc_title);
          const km = COL_KIND_META[col.col_kind] || COL_KIND_META.other;
          out.push(`${idx + 1}. **专栏 ${col.col_no} · ${col.title}**（${col.region} · ${LEVEL_LABEL[col.source_level] || col.source_level} · ${km.label} · ${col.sector_name}）`);
          if ((col.sub_items || []).length) out.push(`   - 子项目：${col.sub_items.join("、")}`);
          out.push(`   - 原文核验（doc_id=${col.doc_id}《${safeTxt(col.doc_title)}》第${col.article_seq}条）：${safeTxt(col.quote)}`);
        });
      } else if (mode === "project") {
        const items = getFilteredProjects(sd);
        out.push(`## 全量匹配重大工程项目清单（共 ${items.length} 项，覆盖 ${new Set(items.map(x => x.region)).size} 个区域，未截断）`);
        out.push("");
        out.push("| 序号 | 工程项目名称 | 区域与层级 | 提取来源 | 关联行业 | 原文依据与定位 |");
        out.push("| --- | --- | --- | --- | --- | --- |");
        items.forEach((it, idx) => {
          cite(it.doc_id, it.doc_title);
          const srcTxt = `《${safeTxt(it.doc_title)}》（doc_id=${it.doc_id} 第${it.article_seq}条）：${safeTxt(it.quote).slice(0, 120)}`;
          out.push(`| ${idx + 1} | ${it.project_name} | ${it.region} · ${LEVEL_LABEL[it.source_level] || it.source_level} | ${ENTRY_SOURCE_LABEL[it.entry_source] || it.entry_source} | ${it.sector_name} | ${srcTxt.replace(/\|/g, "｜")} |`);
        });
      } else if (mode === "tech") {
        const q = (secState.xcQuery || "").trim().toLowerCase();
        const items = (xidx.tech_tackling_index || []).filter(it => !q || (it.tech_theme + it.sector_name + (it.provincial_refs || []).map(p => p.region).join(" ")).toLowerCase().includes(q));
        out.push(`## 关键技术攻关横向分布（共 ${items.length} 项主题）`);
        items.forEach(it => {
          out.push(`- **${it.tech_theme}**（${it.sector_name}）：国家文件 ${it.national_count} 份 ｜ 省级纲要 ${it.provincial_count} 省`);
          (it.national_refs || []).forEach(nr => { cite(nr.doc_id, nr.title); out.push(`  - [国家 doc_id=${nr.doc_id} 第${nr.article_seq}条] ${safeTxt(nr.quote)}`); });
          (it.provincial_refs || []).forEach(pr => cite(pr.doc_id, pr.region + "规划"));
        });
      } else {
        const q = (secState.xcQuery || "").trim().toLowerCase();
        const badges = (xidx.national_badges_index || []).filter(b => !q || (b.badge_name + (b.regions || []).join(" ")).toLowerCase().includes(q));
        out.push(`## 国家级牌照与示范区反查（共 ${badges.length} 类）`);
        badges.forEach(b => {
          out.push(`- **${b.badge_name}**（${b.layer}）：覆盖 ${(b.regions || []).join("、")} ｜ ${safeTxt(b.source_note)}`);
        });
      }
    } else if (secState.tab === "evolution") {
      const ev = getEvoRegionData(sd, secState.evoRegion);
      if (ev) {
        cite(ev.advice_doc_id, ev.advice_doc_title);
        cite(ev.outline_doc_id, ev.outline_doc_title);
        const sm = ev.summary || {};
        out.push(`# 「五年规划通」${ev.region}十五五「建议 → 纲要」演进对照简报`);
        out.push("");
        out.push(`> 生成日期：${ts} ｜ 数据口径：建议→纲要演进对照 v2.4 ｜ 复现直链：${shareUrl}`);
        out.push("");
        if (ev.advice_completeness === "communique_summary" && ev.completeness_note) {
          out.push(`> **口径提示**：${ev.completeness_note}`);
          out.push("");
        }
        out.push("## 一、建议与纲要文本口径对比");
        out.push(`- 建议侧（doc_id=${ev.advice_doc_id}）：《${ev.advice_doc_title}》（${ev.advice_articles_count} 条 / ${ev.advice_chars} 字，日期 ${safeTxt(ev.advice_date)}）`);
        out.push(`- 纲要侧（doc_id=${ev.outline_doc_id}）：《${ev.outline_doc_title}》（${ev.outline_articles_count} 条 / ${ev.outline_chars} 字，日期 ${safeTxt(ev.outline_date)}，篇幅扩容 ${ev.expansion_ratio}×）`);
        out.push(`- 演进概览：纲要新增展开 ${sm.added_l1_count || 0} 行业 · 显著提级 ${sm.upgraded_l1_count || 0} 行业 · 新增 L2 标签 ${sm.added_l2_total || 0} 个 · 专栏 ${sm.outline_columns_total || 0} 处 / 工程 ${sm.outline_projects_total || 0} 项`);
        const inds = ev.indicator_refinements || [];
        if (inds.length) {
          out.push("");
          out.push(`## 二、定量目标约束增量（共 ${inds.length} 项 · 新增定量 ${sm.newly_quantified_indicators || 0} 项）`);
          out.push("| 指标名称 | 2025 基期 | 2030 目标 | 约束性质 | 演进判别 | 纲要条文定位 |");
          out.push("| --- | --- | --- | --- | --- | --- |");
          inds.forEach(ir => {
            cite(ir.doc_id, ev.outline_doc_title);
            const qlbl = ir.quant_status === "newly_quantified" ? "纲要新增定量" : "建议延续";
            out.push(`| ${safeTxt(ir.metric_name || ir.raw_name)} | ${safeTxt(ir.base_2025)} | ${fmtEvoTargetVal(ir)} | ${safeTxt(ir.nature)} | ${qlbl} | doc_id=${ir.doc_id} 第${ir.article_seq}条 |`);
          });
        }
        const diffs = getFilteredEvoDiffs(ev);
        out.push("");
        out.push(`## 三、18 L1 主行业演进双侧引文对比（当前匹配 ${diffs.length} 项）`);
        diffs.forEach((d, idx) => {
          const ar = d.advice_ref;
          const orf = d.outline_ref;
          const sign = d.delta_share_pp > 0 ? "+" : "";
          out.push(`${idx + 1}. **${d.sector_code} ${d.sector_name}**｜${d.evolution_label}｜占比 ${fmtPct(d.advice_share)} → ${fmtPct(d.outline_share)}（${sign}${Number(d.delta_share_pp).toFixed(1)}pp）`);
          if ((d.added_l2_tags || []).length) out.push(`   - 纲要新增 L2：${d.added_l2_tags.join("、")}`);
          out.push(`   - 建议侧依据：${ar ? `doc_id=${ar.doc_id} 第${ar.article_seq}条「${safeTxt(ar.quote)}」` : "建议稿未专门展开"}`);
          out.push(`   - 纲要侧依据：${orf ? `doc_id=${orf.doc_id} 第${orf.article_seq}条「${safeTxt(orf.quote)}」` : "纲要未作专门部署"}`);
        });
      }
    } else {
      const res = sd.unmapped_industry_residual || {};
      const topics = sd.non_industry_topics || [];
      const caps = sd.provincial_capacity || [];
      out.push(`# 「五年规划通」十五五兜底审计与 31 省承载口径台账`);
      out.push("");
      out.push(`> 生成日期：${ts} ｜ 产业词表闭环覆盖率：${(Number(au.unmapped_coverage_rate || 0) * 100).toFixed(2)}% ｜ 复现直链：${shareUrl}`);
      out.push("");
      out.push(`## 一、未映射产业余量审计池（top ${(res.top_unmapped_terms || []).slice(0, 25).length} 词条）`);
      out.push(`全部有效产业句段 ${res.total_industry_clauses || 0} 条，闭环覆盖 ${res.covered_clauses || 0} 条，未映射余量 ${res.unmapped_clauses || 0} 条。`);
      (res.top_unmapped_terms || []).slice(0, 25).forEach(t => {
        const s = (t.samples || [])[0];
        if (s && s.doc_id) cite(s.doc_id, s.region + "规划");
        out.push(`- **${t.term}**（频次 ${t.count}，涉及 ${(t.regions || []).join("、")}）${s ? `：doc_id=${s.doc_id} 第${s.article_seq}条「${safeTxt(s.quote).slice(0, 100)}」` : ""}`);
      });
      out.push("");
      out.push("## 二、非产业公共服务与治理专题池");
      topics.forEach(tp => out.push(`- **${tp.name}**（GB/T 4754: ${(tp.gbt4754_sections || []).join("/")}）：${safeTxt(tp.summary)}`));
      out.push("");
      out.push("## 三、31 省 2025 官方 GDP 与一般公共预算收支承载口径");
      out.push("| 省份 | 区域 | 承载档位 | 承载指数 | 2025 GDP（亿元） | 2025 财收（亿元） | 2025 财支（亿元） |");
      out.push("| --- | --- | --- | --- | --- | --- | --- |");
      caps.forEach(c => {
        const expStr = c.fiscal_exp_status === "待核实" || c.fiscal_exp_2025_yi == null ? "待核实" : fmtNum(c.fiscal_exp_2025_yi);
        out.push(`| ${c.region} | ${c.macro_region} | ${c.capacity_tier} | ${c.capacity_index} | ${fmtNum(c.gdp_2025_yi)} | ${fmtNum(c.fiscal_rev_2025_yi)} | ${expStr} |`);
      });
    }

    if (citedDocs.size > 0) {
      out.push("");
      out.push("## 权威文件引用索引");
      Array.from(citedDocs.entries())
        .sort((a, b) => a[0] - b[0])
        .forEach(([did, fallback]) => out.push(formatDocCitationLine(did, fallback)));
    }
    return out.join("\n");
  };

  window.exportSectorsMarkdown = function () {
    const md = window.buildSectorsMarkdownReport();
    if (!md) return false;
    let suffix = secState.tab || "sector";
    if (secState.tab === "sector") suffix = `sector_${secState.sectorId || "all"}`;
    else if (secState.tab === "province") suffix = `province_${secState.provA || "all"}`;
    else if (secState.tab === "crosscut") suffix = `crosscut_${secState.xcMode || "columns"}`;
    else if (secState.tab === "evolution") suffix = `evolution_${secState.evoRegion || "全国"}`;
    return downloadTextFile(`thegreatplan_15th_${suffix}.md`, md, "text/markdown;charset=utf-8");
  };

  window.copySectorsMarkdown = function (btnEl) {
    const md = window.buildSectorsMarkdownReport();
    if (!md) return Promise.resolve();
    return copyToClipboard(md).then(() => flashBtnOk(btnEl, "已复制简报")).catch(() => {});
  };

  const EVO_ORDER_WEIGHT = { outline_added: 5, upgraded: 4, sustained: 3, advice_only: 2, minor: 1 };

  function fmtEvoTargetVal(ir) {
    const t = ir && ir.target_2030 ? String(ir.target_2030).trim() : "";
    if (!t || t === "—") return "定性/基期";
    const u = ir && ir.unit ? String(ir.unit).trim() : "";
    const hasUnit = /[\u4e00-\u9fff%]/.test(t) || (u && t.includes(u));
    return hasUnit || !u ? t : (t + u);
  }

  function fmtEvoRefHead(ref) {
    if (!ref) return "";
    const no = String(ref.article_no || "").trim();
    const title = String(ref.article_title || "").trim();
    if (!title) return no;
    if (!no || no === title || no.includes(title)) return no || title;
    return `${no} ${title}`;
  }

  function getEvoRegionData(sd, region) {
    const list = sd.advice_outline_evolution || [];
    return list.find(x => x.region === (region || secState.evoRegion || "全国")) || list[0] || null;
  }

  function getFilteredEvoDiffs(ev) {
    if (!ev || !Array.isArray(ev.sector_diffs)) return [];
    const kind = secState.evoKind || "all";
    const q = (secState.evoQuery || "").trim().toLowerCase();
    let rows = ev.sector_diffs.slice();
    if (kind === "upgraded_or_added") {
      rows = rows.filter(d => d.evolution_tag === "outline_added" || d.evolution_tag === "upgraded");
    } else if (kind !== "all") {
      rows = rows.filter(d => d.evolution_tag === kind);
    }
    if (q) {
      rows = rows.filter(d => {
        const hay = [
          d.sector_code, d.sector_name, d.evolution_label,
          (d.added_l2_tags || []).join(" "),
          (d.advice_l2_tags || []).join(" "),
          (d.advice_ref && d.advice_ref.quote) || "",
          (d.outline_ref && d.outline_ref.quote) || ""
        ].join(" ").toLowerCase();
        return hay.includes(q);
      });
    }
    return rows.sort((a, b) =>
      ((EVO_ORDER_WEIGHT[b.evolution_tag] || 0) - (EVO_ORDER_WEIGHT[a.evolution_tag] || 0))
      || (b.delta_share_pp - a.delta_share_pp)
      || (b.outline_share - a.outline_share)
    );
  }

  window.buildEvolutionCSV = function (allRegions) {
    const sd = getSecData();
    if (!sd || !Array.isArray(sd.advice_outline_evolution)) return "";
    const header = [
      "region", "advice_completeness", "advice_doc_id", "outline_doc_id",
      "sector_code", "sector_id", "sector_name", "evolution_tag", "evolution_label",
      "advice_share_pct", "outline_share_pct", "delta_share_pp",
      "added_l2_tags", "outline_columns_count", "outline_projects_count",
      "advice_article_seq", "advice_quote", "outline_article_seq", "outline_quote"
    ];
    const targets = allRegions
      ? sd.advice_outline_evolution
      : [getEvoRegionData(sd, secState.evoRegion)].filter(Boolean);
    const lines = [header.map(csvCell).join(",")];
    targets.forEach(ev => {
      (ev.sector_diffs || []).forEach(d => {
        const ar = d.advice_ref || null;
        const orf = d.outline_ref || null;
        lines.push([
          ev.region || "",
          ev.advice_completeness || "full_text",
          ev.advice_doc_id == null ? "" : ev.advice_doc_id,
          ev.outline_doc_id == null ? "" : ev.outline_doc_id,
          d.sector_code || "",
          d.sector_id || "",
          d.sector_name || "",
          d.evolution_tag || "",
          d.evolution_label || "",
          (Number(d.advice_share || 0) * 100).toFixed(2),
          (Number(d.outline_share || 0) * 100).toFixed(2),
          Number(d.delta_share_pp || 0).toFixed(2),
          (d.added_l2_tags || []).join("；"),
          d.outline_columns_count == null ? 0 : d.outline_columns_count,
          d.outline_projects_count == null ? 0 : d.outline_projects_count,
          ar ? ar.article_seq : "",
          ar ? (ar.quote || "") : "",
          orf ? orf.article_seq : "",
          orf ? (orf.quote || "") : ""
        ].map(csvCell).join(","));
      });
    });
    return "\uFEFF" + lines.join("\r\n");
  };

  window.exportEvolutionCSV = function (allRegions) {
    const csv = window.buildEvolutionCSV(allRegions);
    if (!csv) return false;
    const fname = allRegions
      ? "thegreatplan_15th_advice_outline_evolution_32regions.csv"
      : `thegreatplan_15th_advice_outline_evolution_${secState.evoRegion || "全国"}.csv`;
    return downloadTextFile(fname, csv, "text/csv;charset=utf-8");
  };

  function renderEvolutionTab(sd) {
    const evoAll = sd.advice_outline_evolution || [];
    if (!evoAll.length) {
      return `<div class="sec-empty">当前数据集未包含建议→纲要演进对照索引，请重新构建 sectors.json。</div>`;
    }
    const ev = getEvoRegionData(sd, secState.evoRegion);
    secState.evoRegion = ev.region;
    const quickRegs = ["全国", "广东", "浙江", "四川", "北京", "上海", "新疆"];
    const diffs = getFilteredEvoDiffs(ev);
    const sm = ev.summary || {};
    const inds = ev.indicator_refinements || [];

    const bar = `<div class="sec-toolbar">
      <div class="ind-filters">
        <label>对照区域：
          <select aria-label="选择建议与纲要对照区域" onchange="secState.evoRegion=this.value; triggerSecUrlSync(); renderSectorsView()">
            ${evoAll.map(x => `<option value="${esc(x.region)}" ${x.region === ev.region ? "selected" : ""}>${esc(x.region)}${x.advice_completeness === "communique_summary" ? "（公报要点）" : ""}</option>`).join("")}
          </select>
        </label>
        <select aria-label="按演进类型筛选" onchange="secState.evoKind=this.value; triggerSecUrlSync(); renderSectorsView()">
          <option value="all" ${secState.evoKind === "all" ? "selected" : ""}>全部 18 L1 演进</option>
          <option value="upgraded_or_added" ${secState.evoKind === "upgraded_or_added" ? "selected" : ""}>提级与纲要新增</option>
          <option value="outline_added" ${secState.evoKind === "outline_added" ? "selected" : ""}>仅纲要新增展开</option>
          <option value="upgraded" ${secState.evoKind === "upgraded" ? "selected" : ""}>仅纲要显著提级</option>
          <option value="sustained" ${secState.evoKind === "sustained" ? "selected" : ""}>仅双向延续深化</option>
          <option value="advice_only" ${secState.evoKind === "advice_only" ? "selected" : ""}>仅建议侧重</option>
        </select>
        <input type="search" data-sec-search="evoQuery" value="${esc(secState.evoQuery)}" placeholder="搜索行业/新增L2/原文关键词..." oninput="onSecSearchInput('evoQuery', this)" />
      </div>
      <div class="sec-sort-group">
        ${quickRegs.map(r => `<button type="button" class="ind-preset-btn ${ev.region === r ? "active" : ""}" onclick="openSecEvolution('${esc(r)}')">${esc(r)}</button>`).join("")}
        <button type="button" class="sec-act-btn primary" onclick="exportEvolutionCSV(false)" title="导出当前区域 18 L1 演进明细 CSV"><svg class="ico" aria-hidden="true"><use href="#i-download"/></svg> 导出本区 CSV</button>
        <button type="button" class="sec-act-btn" onclick="exportEvolutionCSV(true)" title="导出全国+31省共 576 条演进全量 CSV"><svg class="ico" aria-hidden="true"><use href="#i-download"/></svg> 导出32区 CSV</button>
      </div>
    </div>`;

    const caveatHtml = ev.advice_completeness === "communique_summary"
      ? `<div class="sec-evo-caveat" role="note"><strong>口径提示：</strong>${esc(ev.completeness_note)}</div>`
      : "";

    const pairBanner = `<div class="sec-nat-banner">
      <div class="sec-nat-title-row">
        <span class="sec-code-pill">${esc(ev.region)}</span>
        <h3>${esc(ev.region)}「十五五建议 → 正式纲要」演进双文对照</h3>
        <span class="sec-muted-chip">篇幅扩容 ${ev.expansion_ratio}×（${Number(ev.advice_chars || 0).toLocaleString("zh-CN")} → ${Number(ev.outline_chars || 0).toLocaleString("zh-CN")} 字）</span>
      </div>
      <div class="sec-evo-docpair">
        <div class="sec-evo-docbox">
          <div class="sec-evo-dochead">
            <strong>建议侧：${esc(ev.advice_doc_title)}</strong>
            <button type="button" class="ind-src-link" onclick="jumpFromSector(${ev.advice_doc_id}, 1)">直达建议原文 →</button>
          </div>
          <div class="sec-muted-line">doc_id=${ev.advice_doc_id} ｜ ${ev.advice_articles_count} 条 ｜ ${Number(ev.advice_chars || 0).toLocaleString("zh-CN")} 字 ｜ 日期 ${esc(ev.advice_date || "—")}</div>
        </div>
        <div class="sec-evo-docbox">
          <div class="sec-evo-dochead">
            <strong>纲要侧：${esc(ev.outline_doc_title)}</strong>
            <button type="button" class="ind-src-link" onclick="jumpFromSector(${ev.outline_doc_id}, 1)">直达纲要原文 →</button>
          </div>
          <div class="sec-muted-line">doc_id=${ev.outline_doc_id} ｜ ${ev.outline_articles_count} 条 ｜ ${Number(ev.outline_chars || 0).toLocaleString("zh-CN")} 字 ｜ 日期 ${esc(ev.outline_date || "—")}</div>
        </div>
      </div>
      <div class="sec-nat-stats" style="margin-top:8px;">
        <span class="sec-evo-tag evo-outline_added">纲要新增展开 × ${sm.added_l1_count || 0}</span>
        <span class="sec-evo-tag evo-upgraded">纲要显著提级 × ${sm.upgraded_l1_count || 0}</span>
        <span class="sec-muted-chip">纲要新增 L2 标签 ${sm.added_l2_total || 0} 个</span>
        <span class="sec-muted-chip">落地专栏 ${sm.outline_columns_total || 0} 处 · 工程 ${sm.outline_projects_total || 0} 项</span>
        <span class="sec-muted-chip">入库指标 ${sm.indicators_total || 0} 项（新增定量 ${sm.newly_quantified_indicators || 0} 项）</span>
      </div>
    </div>`;

    const indsHtml = inds.length ? `<div class="sec-nat-banner">
      <div class="sec-nat-title-row">
        <h3>定量目标约束增量（纲要新增定量锁定 vs 建议延续指标）</h3>
        <span class="sec-muted-chip">共 ${inds.length} 项入库指标 · 新增定量锁定 ${sm.newly_quantified_indicators || 0} 项</span>
      </div>
      <div class="sec-evo-inds">${inds.map(ir => {
        const isNew = ir.quant_status === "newly_quantified";
        const valShow = fmtEvoTargetVal(ir);
        return `<button type="button" class="sec-evo-ind-chip ${isNew ? "is-new" : ""}" onclick="jumpFromSector(${ir.doc_id}, ${ir.article_seq})" title="点击直达纲要第${ir.article_seq}条原文">
          <span class="sec-evo-qbadge">${isNew ? "纲要新增定量" : "建议延续"}</span>
          <span>${esc(ir.metric_name || ir.raw_name)}</span>
          <b>${esc(ir.base_2025 && ir.base_2025 !== "—" ? ir.base_2025 + " → " : "")}${esc(valShow)}</b>
          <small>${esc(ir.nature)} · 第${ir.article_seq}条 ↗</small>
        </button>`;
      }).join("")}</div>
    </div>` : "";

    const cardsHtml = diffs.length ? `<div class="sec-evo-grid">${diffs.map(d => {
      const ar = d.advice_ref;
      const orf = d.outline_ref;
      const sign = d.delta_share_pp > 0 ? "+" : "";
      const hasAddedL2 = (d.added_l2_tags || []).length > 0;
      return `<article class="sec-evo-card evo-card-${esc(d.evolution_tag)}">
        <div class="sec-card-head">
          <div class="sec-card-reg-wrap">
            <button type="button" class="sec-tbl-link" onclick="selectL1Sector('${esc(d.sector_id)}'); setSecTab('sector')">
              <span class="sec-code-pill">${esc(d.sector_code)}</span> <strong>${esc(d.sector_name)}</strong>
            </button>
            ${d.outline_priority_tier && d.outline_priority_tier !== "N/A" ? `<span class="sec-p-badge sec-${esc(d.outline_priority_tier.toLowerCase())}">${esc(d.outline_priority_tier)}</span>` : ""}
          </div>
          <div class="sec-card-actions">
            <span class="sec-evo-tag evo-${esc(d.evolution_tag)}">${esc(d.evolution_label)}</span>
            <span class="sec-muted-chip">占比 ${fmtPct(d.advice_share)} → ${fmtPct(d.outline_share)}（${sign}${Number(d.delta_share_pp).toFixed(1)}pp）</span>
          </div>
        </div>

        <div class="sec-col-subitems">
          ${hasAddedL2 ? `<span class="sec-sub-lbl">纲要新增 L2：</span>${d.added_l2_tags.map(t => `<span class="sec-l2-pill">+ ${esc(t)}</span>`).join("")}` : ""}
          ${(d.shared_l2_tags || []).map(t => `<span class="sec-muted-chip">${esc(t)}</span>`).join("")}
          ${(d.outline_columns_count || d.outline_projects_count) ? `<button type="button" class="ind-src-link" onclick="openSecCrossCut('${d.outline_columns_count ? "columns" : "project"}', { region: '${esc(ev.region)}', sectorId: '${esc(d.sector_id)}' })">纲要专栏 ${d.outline_columns_count} · 工程 ${d.outline_projects_count} →</button>` : ""}
        </div>

        <div class="sec-evo-quotes">
          <div class="sec-quote-box">
            <div class="sec-quote-meta">
              <span><strong>建议侧</strong>${ar ? ` · ${esc(fmtEvoRefHead(ar))}` : ""}</span>
              ${ar ? `<button type="button" class="ind-src-link" onclick="jumpFromSector(${ar.doc_id}, ${ar.article_seq})">原文第${ar.article_seq}条 →</button>` : `<span class="sec-muted-chip">未专门展开</span>`}
            </div>
            <p class="sec-quote-txt">${ar ? esc(ar.quote) : "党委建议稿中未对该 L1 主行业作专门部署。"}</p>
          </div>
          <div class="sec-quote-box">
            <div class="sec-quote-meta">
              <span><strong>纲要侧</strong>${orf ? ` · ${esc(fmtEvoRefHead(orf))}` : ""}</span>
              ${orf ? `<button type="button" class="ind-src-link" onclick="jumpFromSector(${orf.doc_id}, ${orf.article_seq})">原文第${orf.article_seq}条 →</button>` : `<span class="sec-muted-chip">未专门展开</span>`}
            </div>
            <p class="sec-quote-txt">${orf ? esc(orf.quote) : "人大正式纲要中未对该 L1 主行业作专门部署。"}</p>
          </div>
        </div>
      </article>`;
    }).join("")}</div>` : `<div class="sec-empty">当前筛选条件下暂无匹配演进行业。</div>`;

    return bar + caveatHtml + pairBanner + indsHtml + cardsHtml;
  }

  window.renderSectorsView = function () {
    const shell = document.getElementById("sectorsShell");
    if (!shell) return;
    const sd = getSecData();
    if (!sd) {
      shell.innerHTML = `<div class="sec-empty">正在载入「十五五重点行业 v2.4」全量结构化数据库...</div>`;
      return;
    }
    const maps = buildMaps(sd);
    const au = sd.audit_summary || {};
    const qRate = (Number(au.quote_verified_rate || 1) * 100).toFixed(1) + "%";
    const covRate = (Number(au.unmapped_coverage_rate || 0) * 100).toFixed(1) + "%";

    const headHtml = `<div class="ind-head">
      <div>
        <h2><svg class="ico" aria-hidden="true"><use href="#i-box"/></svg> 十五五重点行业全景分析区（v2.4）</h2>
        <p class="ind-head-sub">6 大板块 × 18 对称 L1 · 国家三层侧重（L-N1/N2/N3）· 808 专栏与 895 工程 · 32 区「建议→纲要」演进对照 · 研报导出与直链分享</p>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button type="button" class="toggle-btn" onclick="openSecCrossCut('columns')"><svg class="ico" aria-hidden="true"><use href="#i-doc"/></svg> 专栏与工程</button>
        <button type="button" class="toggle-btn" onclick="openSecEvolution(secState.evoRegion || '全国')"><svg class="ico" aria-hidden="true"><use href="#i-branch"/></svg> 建议→纲要</button>
        <button type="button" class="toggle-btn" onclick="openIndicatorsPage('matrix')"><svg class="ico" aria-hidden="true"><use href="#i-bar"/></svg> 量化指标</button>
        <button type="button" class="toggle-btn" onclick="openMacroPage('trend', { region: 'CN', period: '15th' })"><svg class="ico" aria-hidden="true"><use href="#i-trend-down"/></svg> 宏观底盘</button>
        <button type="button" class="toggle-btn" onclick="enterWorkspace({clearQuery:false})"><svg class="ico" aria-hidden="true"><use href="#i-list"/></svg> 返回工作台</button>
      </div>
    </div>
    <div class="ind-kpis">
      <div class="ind-kpi"><div class="ind-kpi-val">${au.taxonomy_pillars || 6} 板块 × ${au.taxonomy_l1_sectors || 18} L1</div><div class="ind-kpi-lbl">对称主行业（${au.taxonomy_l2_directions || 68} 个 L2 细分标签）</div></div>
      <div class="ind-kpi"><div class="ind-kpi-val">${au.matrix_cells_total || 558} 评估单元</div><div class="ind-kpi-lbl">31 省 × 18 L1（各省 Σw = 100%，P1 收敛 4–5 个）</div></div>
      <div class="ind-kpi"><div class="ind-kpi-val">${au.policy_columns_total || 0} 专栏 · ${au.major_projects_total || 0} 工程</div><div class="ind-kpi-lbl">${au.evolution_regions_total || 32} 区建议→纲要对照 · 新增定量 ${au.evolution_newly_quantified_total || 0} 项</div></div>
      <div class="ind-kpi"><div class="ind-kpi-val">${qRate} · 覆盖 ${covRate}</div><div class="ind-kpi-lbl">原文子串核验率 & 产业词表闭环覆盖率</div></div>
    </div>
    <div class="ind-tabs">
      <div class="ind-tab-group" role="tablist" aria-label="行业分析视角切换">
        <button type="button" class="ind-tab-btn ${secState.tab === "sector" ? "active" : ""}" onclick="setSecTab('sector')">行业穿透视角</button>
        <button type="button" class="ind-tab-btn ${secState.tab === "province" ? "active" : ""}" onclick="setSecTab('province')">省域画像与双省对比</button>
        <button type="button" class="ind-tab-btn ${secState.tab === "crosscut" ? "active" : ""}" onclick="setSecTab('crosscut')">横切反查索引</button>
        <button type="button" class="ind-tab-btn ${secState.tab === "evolution" ? "active" : ""}" onclick="setSecTab('evolution')">建议→纲要演进（${au.evolution_regions_total || 32}区）</button>
        <button type="button" class="ind-tab-btn ${secState.tab === "audit" ? "active" : ""}" onclick="setSecTab('audit')">兜底审计与非产业专题</button>
      </div>
      <div class="sec-action-bar" role="group" aria-label="研报导出与直链分享">
        <button type="button" class="sec-act-btn primary" onclick="exportSectorsMarkdown()" title="导出当前分析视角的结构化 Markdown 研报（含权威文献引用索引）"><svg class="ico" aria-hidden="true"><use href="#i-download"/></svg> 导出简报 .md</button>
        <button type="button" class="sec-act-btn" onclick="copySectorsMarkdown(this)" title="复制当前视角的 Markdown 研报到剪贴板"><svg class="ico" aria-hidden="true"><use href="#i-clip"/></svg> 复制简报</button>
        <button type="button" class="sec-act-btn" onclick="exportSectorsMatrixCSV()" title="导出 31 省 × 18 L1 行业 558 评估单元全量 UTF-8 BOM CSV"><svg class="ico" aria-hidden="true"><use href="#i-download"/></svg> 导出558矩阵 CSV</button>
        <button type="button" class="sec-act-btn" onclick="copySectorsShareLink(this)" title="复制包含全部筛选、排序与展开状态的可复现直链"><svg class="ico" aria-hidden="true"><use href="#i-link"/></svg> 复制直链</button>
      </div>
    </div>`;

    let bodyHtml = "";
    if (secState.tab === "sector") bodyHtml = renderSectorPenetrationTab(sd, maps);
    else if (secState.tab === "province") bodyHtml = renderProvinceCompareTab(sd, maps);
    else if (secState.tab === "crosscut") bodyHtml = renderCrossCutTab(sd);
    else if (secState.tab === "evolution") bodyHtml = renderEvolutionTab(sd);
    else bodyHtml = renderAuditFallbackTab(sd);

    shell.innerHTML = headHtml + bodyHtml;
  };
})();
