"""零第三方依赖索引构建器：将 thegreatplan 六大数据资产编译为本地 SQLite FTS5 数据库。

严格遵守红队定稿结构：
- 12 张关系表 + 2 张 FTS5 虚表（articles_fts External-Content trigram + catalog_fts）
- articles 唯一业务键为 UNIQUE(doc_id, article_idx)（1-based 位序），article_num 可空且严禁 UNIQUE
- 校验 site/data/index.js 与 data/plans.json 同步性；失步时告警并回退至内置同源构图
- 将 doc_id=13 的陈旧 pending_ocr 在编译期覆写为 ocr_done_indicators_pending
- 原子写入 .db.tmp 后 os.replace；严禁写入任何本机用户绝对路径
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .synonyms import REGION_DEFINITIONS, normalize_region

MCP_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = MCP_DIR.parent
DEFAULT_DATA_DIR = REPO_ROOT / "data"
DEFAULT_SITE_DIR = REPO_ROOT / "site"
DEFAULT_DB_PATH = MCP_DIR / "data" / "thegreatplan_mcp.db"

_ABRIDGED_KEYWORDS = ("删减", "公报版", "公报要点", "通稿", "摘编", "OCR", "ocr", "扫描")
_PRIVACY_RE = re.compile(
    r"(" + "/" + r"Users/[^\s\"'<>]+|" + "/" + r"home/[^\s\"'<>]+|[A-Za-z]:\\" + r"Users\\[^\s\"'<>]+)"
)

# 宏观指标已知口径断点与空缺结构化元数据（供引擎注入 W_MACRO_CALIBER_BREAK / W_5TH_ECON_CENSUS）
MACRO_CALIBER_BREAKS: Dict[str, List[Dict[str, Any]]] = {
    "gdp_total": [
        {
            "type": "fifth_econ_census",
            "break_period": "2024Q4",
            "note": "2024Q4起按第五次全国经济普查修订基数核算；2000—2019年已按五经普口径回溯，2023年GDP修订为1,294,272亿元(+2.7%)，前后不可简单同比拼接。",
            "event_id": "evt-2024-gdp-revision",
        }
    ],
    "gdp_growth": [
        {
            "type": "fifth_econ_census",
            "break_period": "2024",
            "note": "2000—2019年按五经普修订口径回溯；2024年起衔接五经普核算口径。",
            "event_id": "evt-2024-gdp-revision",
        }
    ],
    "gdp_per_capita": [
        {
            "type": "fifth_econ_census",
            "break_period": "2024",
            "note": "现价计算，2024年起按第五次全国经济普查口径核算，与2023年及以前原口径不可直接拼接。",
            "event_id": "evt-2024-gdp-revision",
        }
    ],
    "tertiary_share": [
        {
            "type": "fifth_econ_census",
            "break_period": "2024",
            "note": "2024年起按第五次全国经济普查口径核算，服务业核算范围调整，与此前不可直比。",
            "event_id": "evt-2024-gdp-revision",
        }
    ],
    "fai_growth": [
        {
            "type": "caliber_break",
            "break_period": "2011",
            "note": "2000—2010年为全社会固定资产投资增速，2011年起统计局启用固定资产投资（不含农户）口径。",
        }
    ],
    "unemployment_rate": [
        {
            "type": "caliber_break",
            "break_period": "2021",
            "note": "2000—2017年空缺（2018年起公开）；2020年为公报年末值5.2%，2021年起为全年平均值。",
        }
    ],
    "tsf_inc": [
        {
            "type": "series_start",
            "break_period": "2002",
            "note": "中国人民银行自2002年起统计社会融资规模，2000—2001年空缺，严禁估算。",
        }
    ],
    "internet_penetration": [
        {
            "type": "series_start",
            "break_period": "2002",
            "note": "CNNIC自2002年起发布全国互联网普及率，2000—2001年空缺，严禁估算。",
        }
    ],
    "urban_new_jobs": [
        {
            "type": "series_start",
            "break_period": "2003",
            "note": "城镇新增就业统计制度自2003年起建立，2000—2002年空缺，严禁估算。",
        }
    ],
    "disp_income": [
        {
            "type": "series_start",
            "break_period": "2013",
            "note": "城乡一体化住户调查全体居民人均可支配收入口径自2013年起建立，2000—2012年空缺，严禁估算。",
        }
    ],
    "pm25_avg": [
        {
            "type": "caliber_break",
            "break_period": "2021",
            "note": "2000—2014年空缺（2015年起统一公布）；2020年为337城均值，2021年起为339城均值。",
        }
    ],
    "good_water_share": [
        {
            "type": "series_start",
            "break_period": "2015",
            "note": "生态环境部自2015年起统一公布国家地表水考核断面优良比例，2000—2014年空缺，严禁估算。",
        }
    ],
    "high_value_patent": [
        {
            "type": "series_start",
            "break_period": "2020",
            "note": "十四五规划新设指标（2020年起算），2000—2019年空缺，严禁估算。",
        }
    ],
    "clean_energy_share": [
        {
            "type": "caliber_diff",
            "break_period": "all",
            "note": "公报口径含天然气、水电、核电、风电、太阳能发电等清洁能源，宽于规划“非化石能源”口径，不可混同。",
        }
    ],
    "software_rev": [
        {
            "type": "missing_years",
            "break_period": "2004-2008",
            "note": "2004、2005、2007、2008年暂缺原始公报确切数留空，严禁估算。",
        }
    ],
    "aging_60_share": [
        {
            "type": "missing_years",
            "break_period": "2001-2004",
            "note": "2000年为五普、2005年为1%抽样，2001—2004年公报未单列留空，严禁估算。",
        }
    ],
    "nev_output": [
        {
            "type": "missing_years",
            "break_period": "2000-2014",
            "note": "2011及2015年起有规上/中汽协口径数据，2000—2010及2012—2014年留空，严禁估算。",
        }
    ],
}


def load_js_assignment(path: Path) -> Any:
    """解析 window.VAR = {...}; 或纯 JSON 静态文件。"""
    raw = path.read_text(encoding="utf-8").strip()
    if raw.startswith(("{", "[")):
        return json.loads(raw)
    eq_idx = raw.find("=")
    if eq_idx == -1:
        raise ValueError(f"无法解析 JS 赋值文件: {path.name}")
    payload = raw[eq_idx + 1 :].strip().rstrip(";").strip()
    return json.loads(payload)


def _detect_abridged(source_note: str, coverage_status: str) -> Tuple[int, str]:
    """判定文档是否为删减/公报/OCR/缺指标表来源并返回原因标识。"""
    note = str(source_note or "")
    reasons: List[str] = []
    if "删减" in note:
        reasons.append("official_abridged")
    if "公报要点" in note or "通稿" in note:
        reasons.append("communique_summary")
    elif "公报版" in note:
        reasons.append("gazette_abridged")
    if "OCR" in note or "ocr" in note or "扫描" in note:
        reasons.append("ocr_scanned")
    if coverage_status == "omitted":
        reasons.append("indicators_omitted")
    if not reasons and any(k in note for k in _ABRIDGED_KEYWORDS):
        reasons.append("source_note_caveat")
    return (1 if reasons else 0, ",".join(reasons))


def _fallback_build_graph(plans_docs: List[Dict[str, Any]]) -> Tuple[Dict[int, List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """当 site/data/index.js 缺失或与 data/plans.json 失步时的同源构图回退。"""
    # 1. 同区域、同层级跨期同位链 counterparts
    cycle_order = {f"{n}th": n for n in range(1, 16)}
    cycle_order.update({"1st": 1, "2nd": 2, "3rd": 3})
    buckets: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for d in plans_docs:
        lvl = str(d.get("level") or "")
        reg = str(d.get("region") or "")
        if lvl in ("central_advice", "national_outline", "provincial_advice", "provincial_outline"):
            buckets.setdefault((reg, lvl), []).append(d)

    counterparts_by_doc: Dict[int, List[Dict[str, Any]]] = {}
    for _, group in buckets.items():
        if len(group) < 2:
            continue
        group_sorted = sorted(group, key=lambda x: cycle_order.get(str(x.get("cycle") or ""), 0), reverse=True)
        for cur in group_sorted:
            cid = int(cur["id"])
            counterparts_by_doc[cid] = [
                {
                    "id": int(other["id"]),
                    "cycle": other.get("cycle", ""),
                    "cycle_label": other.get("cycle_label", ""),
                    "display_title": other.get("name") or other.get("title", ""),
                }
                for other in group_sorted
                if int(other["id"]) != cid
            ]

    # 2. 基础四级依据边（中建→国纲、国纲→国专/省纲、省建→省纲、省纲→省专）
    by_cycle_level_reg: Dict[Tuple[str, str, str], int] = {}
    for d in plans_docs:
        by_cycle_level_reg[(str(d.get("cycle") or ""), str(d.get("level") or ""), str(d.get("region") or ""))] = int(d["id"])

    links: List[Dict[str, Any]] = []
    lid = 1
    for d in plans_docs:
        did = int(d["id"])
        cyc = str(d.get("cycle") or "")
        lvl = str(d.get("level") or "")
        reg = str(d.get("region") or "")
        if lvl == "national_outline":
            ca = by_cycle_level_reg.get((cyc, "central_advice", "全国"))
            if ca:
                links.append({"id": lid, "from_doc_id": ca, "to_doc_id": did, "rel_kind": "basis", "tier": "L1", "score": 95, "count": 0, "pairs": []})
                lid += 1
        elif lvl == "national_special":
            no = by_cycle_level_reg.get((cyc, "national_outline", "全国"))
            if no:
                links.append({"id": lid, "from_doc_id": no, "to_doc_id": did, "rel_kind": "carries", "tier": "L2", "score": 85, "count": 0, "pairs": []})
                lid += 1
        elif lvl == "provincial_outline":
            pa = by_cycle_level_reg.get((cyc, "provincial_advice", reg))
            if pa:
                links.append({"id": lid, "from_doc_id": pa, "to_doc_id": did, "rel_kind": "basis", "tier": "L1", "score": 92, "count": 0, "pairs": []})
                lid += 1
            no = by_cycle_level_reg.get((cyc, "national_outline", "全国"))
            if no:
                links.append({"id": lid, "from_doc_id": no, "to_doc_id": did, "rel_kind": "aligns", "tier": "L3", "score": 80, "count": 0, "pairs": []})
                lid += 1
        elif lvl == "provincial_special":
            po = by_cycle_level_reg.get((cyc, "provincial_outline", reg))
            if po:
                links.append({"id": lid, "from_doc_id": po, "to_doc_id": did, "rel_kind": "carries", "tier": "L2", "score": 84, "count": 0, "pairs": []})
                lid += 1

    return counterparts_by_doc, links


def _create_schema(conn: sqlite3.Connection) -> None:
    """创建严格定稿的 12 张关系表 + 2 张 FTS5 虚表。"""
    conn.executescript(
        """
        -- 1. meta（收拢 7 个微型配置/字典块 + 编译元信息）
        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        -- 2. regions（32 国内行政区 + GLOBAL，规范化双轨 region 编码）
        CREATE TABLE regions (
            region_code TEXT PRIMARY KEY,
            region_name TEXT UNIQUE NOT NULL,
            level TEXT NOT NULL,
            macro_region TEXT,
            has_macro_series INTEGER NOT NULL DEFAULT 0,
            macro_status TEXT,
            gdp_2025_yi REAL,
            fiscal_rev_2025_yi REAL,
            fiscal_exp_2025_yi REAL,
            fiscal_exp_status TEXT,
            capacity_tier TEXT,
            capacity_index REAL,
            sources_json TEXT,
            note TEXT
        );

        -- 3. documents（257 篇规划文档，严分 release_date/sign_date/publish，内嵌 counterparts 与 supplements）
        CREATE TABLE documents (
            id INTEGER PRIMARY KEY,
            src_id TEXT,
            cycle TEXT NOT NULL,
            cycle_label TEXT,
            level TEXT NOT NULL,
            region_code TEXT NOT NULL,
            region_name TEXT NOT NULL,
            department TEXT,
            dept_detail TEXT,
            title TEXT NOT NULL,
            display_title TEXT,
            name TEXT,
            doc_no TEXT,
            issuer TEXT,
            publish TEXT,
            release_date TEXT,
            sign_date TEXT,
            effective TEXT,
            date_sources_json TEXT,
            article_count INTEGER NOT NULL DEFAULT 0,
            char_count INTEGER NOT NULL DEFAULT 0,
            preamble_text TEXT,
            summary TEXT,
            source_name TEXT,
            source_url TEXT,
            source_note TEXT,
            is_abridged INTEGER NOT NULL DEFAULT 0,
            abridged_reason TEXT,
            indicator_coverage_status TEXT,
            counterparts_json TEXT NOT NULL DEFAULT '[]',
            supplements_json TEXT NOT NULL DEFAULT '[]',
            out_degree INTEGER NOT NULL DEFAULT 0,
            in_degree INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX idx_documents_cycle_level ON documents(cycle, level);
        CREATE INDEX idx_documents_region ON documents(region_code);
        CREATE INDEX idx_documents_doc_no ON documents(doc_no);

        -- 4. articles（唯一业务键 UNIQUE(doc_id, article_idx)；article_num 可空严禁 UNIQUE）
        CREATE TABLE articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_id INTEGER NOT NULL,
            article_idx INTEGER NOT NULL,
            article_num INTEGER,
            kind TEXT,
            no TEXT,
            sub TEXT,
            title TEXT,
            grp TEXT,
            path_json TEXT,
            dept TEXT,
            text TEXT NOT NULL,
            char_count INTEGER NOT NULL DEFAULT 0,
            UNIQUE(doc_id, article_idx)
        );
        CREATE INDEX idx_articles_doc_num_kind ON articles(doc_id, article_num, kind);
        CREATE INDEX idx_articles_doc_id ON articles(doc_id);

        -- 5. doc_links（四级衔接图谱 344 边）
        CREATE TABLE doc_links (
            id INTEGER PRIMARY KEY,
            from_doc_id INTEGER NOT NULL,
            to_doc_id INTEGER NOT NULL,
            rel_kind TEXT NOT NULL,
            tier TEXT NOT NULL,
            score REAL,
            pair_count INTEGER NOT NULL DEFAULT 0,
            pairs_json TEXT NOT NULL DEFAULT '[]'
        );
        CREATE INDEX idx_doc_links_from ON doc_links(from_doc_id);
        CREATE INDEX idx_doc_links_to ON doc_links(to_doc_id);
        CREATE INDEX idx_doc_links_rel ON doc_links(rel_kind);

        -- 6. province_sector_matrix（31×18 = 558 主口径矩阵）
        CREATE TABLE province_sector_matrix (
            id TEXT PRIMARY KEY,
            region_code TEXT NOT NULL,
            region_name TEXT NOT NULL,
            doc_id INTEGER NOT NULL,
            sector_id TEXT NOT NULL,
            sector_code TEXT,
            sector_name TEXT,
            pillar_id TEXT,
            raw_attention REAL,
            budget_share REAL,
            priority_tier TEXT,
            priority_rank INTEGER,
            policy_lq REAL,
            lq_badge TEXT,
            capacity_tier TEXT,
            capacity_index REAL,
            fiscal_weighted_score REAL,
            national_emphasis_json TEXT,
            ln_highest_layer TEXT,
            evidence_richness_json TEXT,
            article_idx INTEGER,
            article_no TEXT,
            article_title TEXT,
            hit_count INTEGER,
            substantive_count INTEGER,
            l2_tags_json TEXT,
            slots_5_json TEXT,
            quote TEXT,
            quote_verified INTEGER
        );
        CREATE INDEX idx_psm_region ON province_sector_matrix(region_code);
        CREATE INDEX idx_psm_sector ON province_sector_matrix(sector_id);
        CREATE INDEX idx_psm_tier ON province_sector_matrix(priority_tier);

        -- 7. sector_records（1,219 条多层级行业穿透记录）
        CREATE TABLE sector_records (
            id TEXT PRIMARY KEY,
            sector_id TEXT NOT NULL,
            sector_code TEXT,
            doc_id INTEGER NOT NULL,
            region_code TEXT NOT NULL,
            region_name TEXT NOT NULL,
            level TEXT NOT NULL,
            is_primary_provincial_caliber INTEGER NOT NULL DEFAULT 0,
            article_idx INTEGER,
            article_no TEXT,
            article_title TEXT,
            matched_seqs_json TEXT,
            hit_count INTEGER,
            substantive_count INTEGER,
            l2_tags_json TEXT,
            slots_5_json TEXT,
            quote TEXT,
            extra_quotes_json TEXT,
            quote_verified INTEGER,
            verified INTEGER
        );
        CREATE INDEX idx_sr_sector ON sector_records(sector_id);
        CREATE INDEX idx_sr_region ON sector_records(region_code);
        CREATE INDEX idx_sr_doc ON sector_records(doc_id);
        CREATE INDEX idx_sr_level ON sector_records(level);

        -- 8. sector_items（合并专栏 895 + 重大工程 899 + 技术攻关 24 = 1,818 条）
        CREATE TABLE sector_items (
            id TEXT PRIMARY KEY,
            item_type TEXT NOT NULL,
            title TEXT NOT NULL,
            region_code TEXT NOT NULL,
            region_name TEXT NOT NULL,
            sector_id TEXT,
            sector_name TEXT,
            secondary_sector_ids_json TEXT,
            doc_id INTEGER,
            doc_title TEXT,
            source_level TEXT,
            article_idx INTEGER,
            sub_kind TEXT,
            col_no TEXT,
            l2_tags_json TEXT,
            quote TEXT,
            payload_json TEXT NOT NULL
        );
        CREATE INDEX idx_si_type ON sector_items(item_type);
        CREATE INDEX idx_si_region ON sector_items(region_code);
        CREATE INDEX idx_si_sector ON sector_items(sector_id);
        CREATE INDEX idx_si_doc ON sector_items(doc_id);

        -- 9. advice_evolution（32 区建议→纲要演进追踪）
        CREATE TABLE advice_evolution (
            region_code TEXT PRIMARY KEY,
            region_name TEXT NOT NULL,
            is_national INTEGER NOT NULL DEFAULT 0,
            advice_doc_id INTEGER,
            advice_doc_title TEXT,
            advice_date TEXT,
            advice_articles_count INTEGER,
            advice_chars INTEGER,
            advice_completeness TEXT,
            completeness_note TEXT,
            outline_doc_id INTEGER,
            outline_doc_title TEXT,
            outline_date TEXT,
            outline_articles_count INTEGER,
            outline_chars INTEGER,
            expansion_ratio REAL,
            upgraded_l1_count INTEGER,
            added_l1_count INTEGER,
            added_l2_total INTEGER,
            outline_columns_total INTEGER,
            outline_projects_total INTEGER,
            indicators_total INTEGER,
            newly_quantified_indicators INTEGER,
            summary_json TEXT,
            sector_diffs_json TEXT,
            indicator_refinements_json TEXT
        );

        -- 10. indicator_records（635 条量化指标记录）
        CREATE TABLE indicator_records (
            id TEXT PRIMARY KEY,
            doc_id INTEGER NOT NULL,
            region_code TEXT NOT NULL,
            region_name TEXT NOT NULL,
            level TEXT,
            canonical_id TEXT NOT NULL,
            canonical_name TEXT,
            category TEXT,
            unit TEXT,
            is_national_metric INTEGER NOT NULL DEFAULT 0,
            raw_name TEXT NOT NULL,
            base_2025 TEXT,
            target_2030 TEXT,
            annual_or_cum TEXT,
            nature TEXT,
            num_val REAL,
            op TEXT,
            qual_tag TEXT,
            article_idx INTEGER,
            verified INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX idx_ind_canonical ON indicator_records(canonical_id);
        CREATE INDEX idx_ind_region ON indicator_records(region_code);
        CREATE INDEX idx_ind_doc ON indicator_records(doc_id);

        -- 11. macro_series（15 区 × 33 指标年度/季度窄表，NULL 严保留不估算）
        CREATE TABLE macro_series (
            macro_id TEXT NOT NULL,
            region_code TEXT NOT NULL,
            freq TEXT NOT NULL,
            period TEXT NOT NULL,
            value REAL,
            PRIMARY KEY (macro_id, region_code, freq, period)
        );
        CREATE INDEX idx_macro_reg_freq ON macro_series(region_code, freq);

        -- 12. events（37 条 A-E 分层事件，含 is_external_shock 硬隔离标记）
        CREATE TABLE events (
            id TEXT PRIMARY KEY,
            layer TEXT NOT NULL,
            type TEXT,
            title TEXT NOT NULL,
            date_start TEXT,
            date_end TEXT,
            release_date TEXT,
            organizer TEXT,
            level TEXT,
            region_code TEXT NOT NULL,
            doc_no TEXT,
            status TEXT,
            is_external_shock INTEGER NOT NULL DEFAULT 0,
            is_baseline INTEGER NOT NULL DEFAULT 0,
            topics_json TEXT,
            tags_json TEXT,
            source_json TEXT,
            decisions_json TEXT,
            metrics_json TEXT,
            note TEXT
        );
        CREATE INDEX idx_events_layer ON events(layer);
        CREATE INDEX idx_events_shock ON events(is_external_shock);
        CREATE INDEX idx_events_date ON events(date_start);

        -- 13. articles_fts（External-Content FTS5 trigram + 默认 detail=full）
        CREATE VIRTUAL TABLE articles_fts USING fts5(
            no,
            title,
            text,
            content='articles',
            content_rowid='id',
            tokenize='trigram'
        );

        -- 14. catalog_fts（轻量实体 FTS5 trigram，索引文档/专栏/工程/攻关/事件/指标/解读）
        CREATE VIRTUAL TABLE catalog_fts USING fts5(
            entity_type UNINDEXED,
            entity_id UNINDEXED,
            region_code UNINDEXED,
            sector_id UNINDEXED,
            title,
            body,
            tokenize='trigram'
        );
        """
    )


def build_index(
    data_dir: Path | None = None,
    site_dir: Path | None = None,
    out_path: Path | None = None,
) -> Dict[str, Any]:
    """构建 TheGreatPlan SQLite FTS5 数据库并原子替换目标文件。"""
    t0 = time.monotonic()
    src_data = Path(data_dir or DEFAULT_DATA_DIR).resolve()
    src_site = Path(site_dir or DEFAULT_SITE_DIR).resolve()
    target_db = Path(out_path or DEFAULT_DB_PATH).resolve()
    target_db.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = target_db.with_suffix(".db.tmp")
    if tmp_db.exists():
        tmp_db.unlink()

    # 读取六大数据源文件
    plans_path = src_data / "plans.json"
    sectors_path = src_data / "sectors.json"
    indicators_path = src_data / "indicators.json"
    macro_path = src_data / "macro.json"
    events_path = src_data / "events.json"
    supplements_path = src_data / "supplements.json"

    for req_p in (plans_path, sectors_path, indicators_path, macro_path, events_path, supplements_path):
        if not req_p.is_file():
            raise FileNotFoundError(f"缺少主数据文件: {req_p.name}")

    plans_data = json.loads(plans_path.read_text(encoding="utf-8"))
    sectors_data = json.loads(sectors_path.read_text(encoding="utf-8"))
    indicators_data = json.loads(indicators_path.read_text(encoding="utf-8"))
    macro_data = json.loads(macro_path.read_text(encoding="utf-8"))
    events_data = json.loads(events_path.read_text(encoding="utf-8"))
    supplements_data = json.loads(supplements_path.read_text(encoding="utf-8"))

    plans_docs: List[Dict[str, Any]] = plans_data.get("docs", [])
    plans_doc_ids = {int(d["id"]) for d in plans_docs}

    # 读取并校验 site/data/index.js 同步性
    index_js_path = src_site / "data" / "index.js"
    index_js_sync: Dict[str, Any] = {
        "source": "fallback",
        "doc_count_match": False,
        "mtime_fresh": False,
        "warning": "",
    }
    idx_doc_map: Dict[int, Dict[str, Any]] = {}
    counterparts_by_doc: Dict[int, List[Dict[str, Any]]] = {}
    raw_doc_links: List[Dict[str, Any]] = []
    home_news: List[Dict[str, Any]] = []

    if index_js_path.is_file():
        idx_obj = load_js_assignment(index_js_path)
        idx_docs = idx_obj.get("documents") or []
        doc_count_match = len(idx_docs) == len(plans_docs) and {int(x["id"]) for x in idx_docs} == plans_doc_ids
        mtime_fresh = index_js_path.stat().st_mtime >= plans_path.stat().st_mtime
        if doc_count_match:
            for x in idx_docs:
                xid = int(x["id"])
                idx_doc_map[xid] = x
                counterparts_by_doc[xid] = x.get("counterparts") or []
            raw_doc_links = idx_obj.get("doc_links") or []
            home_news = idx_obj.get("home_news") or []
            index_js_sync = {
                "source": "site/data/index.js",
                "doc_count_match": True,
                "mtime_fresh": bool(mtime_fresh),
                "warning": "" if mtime_fresh else "site/data/index.js mtime 早于 data/plans.json，建议重跑 build_site.py",
            }
            if not mtime_fresh:
                print("[WARN] site/data/index.js mtime is older than data/plans.json", file=sys.stderr)
        else:
            print(
                f"[WARN] site/data/index.js doc_count mismatch ({len(idx_docs)} vs {len(plans_docs)}); falling back to built-in graph builder",
                file=sys.stderr,
            )
            counterparts_by_doc, raw_doc_links = _fallback_build_graph(plans_docs)
            index_js_sync = {
                "source": "fallback",
                "doc_count_match": False,
                "mtime_fresh": bool(mtime_fresh),
                "warning": f"site/data/index.js 文档数({len(idx_docs)})与 plans.json({len(plans_docs)})不一致，已回退至内置同源构图",
            }
    else:
        print("[WARN] site/data/index.js not found; using built-in graph builder", file=sys.stderr)
        counterparts_by_doc, raw_doc_links = _fallback_build_graph(plans_docs)
        index_js_sync["warning"] = "site/data/index.js 缺失，已回退至内置同源构图"

    # 预处理 coverage_notes：将 doc_id=13 陈旧 pending_ocr 编译期覆写为 ocr_done_indicators_pending
    coverage_notes_processed: List[Dict[str, Any]] = []
    coverage_by_doc: Dict[int, Dict[str, Any]] = {}
    for cn in indicators_data.get("coverage_notes", []):
        item = dict(cn)
        did = int(item["doc_id"])
        if did == 13 and item.get("status") == "pending_ocr":
            item["original_status"] = "pending_ocr"
            item["status"] = "ocr_done_indicators_pending"
            item["note"] = (
                "编译期校订：plans.json 已完成 17 页官方扫描版 PDF（粤府〔2026〕85号）OCR 全文入库（12 章可检索），"
                "但 indicators.json 量化指标尚未抽取（0 条），仍待后续抽取补齐。"
            )
        coverage_notes_processed.append(item)
        coverage_by_doc[did] = item

    # 预处理 supplements 按 doc_id 分组
    supplements_by_doc: Dict[int, List[Dict[str, Any]]] = {}
    for s_item in supplements_data.get("items", []):
        did = s_item.get("doc_id")
        if did is not None:
            supplements_by_doc.setdefault(int(did), []).append(
                {
                    "id": s_item.get("id", ""),
                    "type": s_item.get("type", ""),
                    "title": s_item.get("title", ""),
                    "source": s_item.get("source", ""),
                    "date": s_item.get("date", ""),
                    "url": s_item.get("url", ""),
                    "summary": s_item.get("summary", ""),
                    "highlights": s_item.get("highlights") or [],
                }
            )

    # 读取 briefs
    briefs_archive: List[Dict[str, Any]] = []
    briefs_dir = src_data / "briefs"
    if briefs_dir.is_dir():
        for bp in sorted(briefs_dir.glob("*.md")):
            txt = bp.read_text(encoding="utf-8")
            first_line = txt.splitlines()[0].lstrip("# ").strip() if txt.splitlines() else bp.stem
            briefs_archive.append(
                {
                    "id": bp.stem,
                    "filename": bp.name,
                    "title": first_line,
                    "char_count": len(txt),
                    "content": txt,
                }
            )

    # 统计 doc_links 出入度
    out_deg: Dict[int, int] = {}
    in_deg: Dict[int, int] = {}
    for edge in raw_doc_links:
        f_id = int(edge["from_doc_id"])
        t_id = int(edge["to_doc_id"])
        out_deg[f_id] = out_deg.get(f_id, 0) + 1
        in_deg[t_id] = in_deg.get(t_id, 0) + 1

    conn = sqlite3.connect(str(tmp_db))
    try:
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA synchronous = OFF")
        _create_schema(conn)

        # ── 1. regions（32 国内区 + GLOBAL = 33 行）──
        cap_by_code: Dict[str, Dict[str, Any]] = {}
        for pc in sectors_data.get("provincial_capacity", []):
            rc = normalize_region(pc.get("region"))
            if rc:
                cap_by_code[rc] = pc
        macro_reg_by_code: Dict[str, Dict[str, Any]] = {}
        for mr in macro_data.get("regions", []):
            rc = normalize_region(mr.get("id"))
            if rc:
                macro_reg_by_code[rc] = mr

        region_rows = []
        for code, zh, lvl, _ in REGION_DEFINITIONS:
            pc = cap_by_code.get(code, {})
            mr = macro_reg_by_code.get(code)
            region_rows.append(
                (
                    code,
                    zh,
                    lvl,
                    pc.get("macro_region") or ("全国" if code == "CN" else ("全球" if code == "GLOBAL" else "")),
                    1 if mr else 0,
                    mr.get("status", "") if mr else "",
                    pc.get("gdp_2025_yi"),
                    pc.get("fiscal_rev_2025_yi"),
                    pc.get("fiscal_exp_2025_yi"),  # 宁夏保持 None（NULL）
                    pc.get("fiscal_exp_status"),   # 宁夏保持 '待核实'
                    pc.get("capacity_tier"),
                    pc.get("capacity_index"),
                    json.dumps(pc.get("sources") or [], ensure_ascii=False),
                    pc.get("note", ""),
                )
            )
        conn.executemany(
            """
            INSERT INTO regions(
                region_code, region_name, level, macro_region, has_macro_series, macro_status,
                gdp_2025_yi, fiscal_rev_2025_yi, fiscal_exp_2025_yi, fiscal_exp_status,
                capacity_tier, capacity_index, sources_json, note
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            region_rows,
        )

        # ── 2. documents & 3. articles ──
        doc_rows = []
        article_rows = []
        catalog_fts_rows: List[Tuple[str, str, str, str, str, str]] = []
        doc_meta_map: Dict[int, Dict[str, Any]] = {}

        for d in plans_docs:
            did = int(d["id"])
            reg_zh = str(d.get("region") or "全国")
            reg_code = normalize_region(reg_zh) or "CN"
            arts = d.get("articles") or []
            preamble = d.get("preamble") or []
            preamble_text = "\n".join(str(x) for x in preamble) if isinstance(preamble, list) else str(preamble)
            char_total = len(preamble_text) + sum(len(str(a.get("text") or "")) for a in arts)
            src = d.get("source") or {}
            src_note = str(src.get("note") or "")
            cov = coverage_by_doc.get(did)
            cov_status = str(cov["status"]) if cov else ""
            is_abridged, abridged_reason = _detect_abridged(src_note, cov_status)

            idx_doc = idx_doc_map.get(did, {})
            disp_title = str(idx_doc.get("display_title") or d.get("name") or d.get("title") or "")
            summary = str(idx_doc.get("summary") or (preamble_text[:200] if preamble_text else (str(arts[0].get("text") or "")[:200] if arts else "")))
            sups = supplements_by_doc.get(did, [])
            cps = counterparts_by_doc.get(did, [])

            doc_meta_map[did] = {
                "region_code": reg_code,
                "region_name": reg_zh,
                "level": str(d.get("level") or ""),
                "title": str(d.get("title") or ""),
            }

            doc_rows.append(
                (
                    did,
                    str(d.get("src_id") or ""),
                    str(d.get("cycle") or ""),
                    str(d.get("cycle_label") or ""),
                    str(d.get("level") or ""),
                    reg_code,
                    reg_zh,
                    str(d.get("department") or ""),
                    str(d.get("dept_detail") or ""),
                    str(d.get("title") or ""),
                    disp_title,
                    str(d.get("name") or ""),
                    str(d.get("doc_no") or ""),
                    str(d.get("issuer") or ""),
                    str(d.get("publish") or ""),
                    str(d.get("release_date") or ""),
                    str(d.get("sign_date") or ""),
                    str(d.get("effective") or ""),
                    json.dumps(d.get("date_sources") or {}, ensure_ascii=False),
                    len(arts),
                    char_total,
                    preamble_text,
                    summary,
                    str(src.get("name") or ""),
                    str(src.get("url") or ""),
                    src_note,
                    is_abridged,
                    abridged_reason,
                    cov_status,
                    json.dumps(cps, ensure_ascii=False),
                    json.dumps(sups, ensure_ascii=False),
                    out_deg.get(did, 0),
                    in_deg.get(did, 0),
                )
            )

            # 索引文档本身到 catalog_fts
            catalog_fts_rows.append(
                (
                    "document",
                    str(did),
                    reg_code,
                    "",
                    f"{d.get('title') or ''} {disp_title} {d.get('doc_no') or ''}".strip(),
                    f"{reg_zh} {d.get('cycle_label') or ''} {d.get('issuer') or ''} {summary}".strip(),
                )
            )

            # 索引 supplements 到 catalog_fts
            for sup in sups:
                catalog_fts_rows.append(
                    (
                        "supplement",
                        str(sup["id"]),
                        reg_code,
                        "",
                        str(sup["title"]),
                        f"{sup['summary']} {' '.join(str(h) for h in sup.get('highlights') or [])}".strip(),
                    )
                )

            # 插入 articles（严格 1-based article_idx，article_num 可空非唯一）
            for a_idx, a in enumerate(arts, start=1):
                raw_num = a.get("num")
                art_num: Optional[int] = None
                if raw_num is not None and str(raw_num).strip().isdigit():
                    art_num = int(str(raw_num).strip())
                a_text = str(a.get("text") or "")
                article_rows.append(
                    (
                        did,
                        a_idx,
                        art_num,
                        str(a.get("kind")) if a.get("kind") is not None else None,
                        str(a.get("no") or ""),
                        str(a.get("sub") or ""),
                        str(a.get("title") or ""),
                        str(a.get("group") or ""),
                        json.dumps(a.get("path") or [], ensure_ascii=False),
                        str(a.get("dept") or ""),
                        a_text,
                        len(a_text),
                    )
                )

        conn.executemany(
            """
            INSERT INTO documents(
                id, src_id, cycle, cycle_label, level, region_code, region_name,
                department, dept_detail, title, display_title, name, doc_no, issuer,
                publish, release_date, sign_date, effective, date_sources_json,
                article_count, char_count, preamble_text, summary,
                source_name, source_url, source_note, is_abridged, abridged_reason,
                indicator_coverage_status, counterparts_json, supplements_json,
                out_degree, in_degree
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            doc_rows,
        )

        conn.executemany(
            """
            INSERT INTO articles(
                doc_id, article_idx, article_num, kind, no, sub, title, grp, path_json, dept, text, char_count
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            article_rows,
        )

        # ── 4. doc_links ──
        link_rows = []
        for idx, edge in enumerate(raw_doc_links, start=1):
            pairs = edge.get("pairs") or []
            link_rows.append(
                (
                    int(edge.get("id", idx)),
                    int(edge["from_doc_id"]),
                    int(edge["to_doc_id"]),
                    str(edge.get("rel_kind") or ""),
                    str(edge.get("tier") or ""),
                    float(edge["score"]) if edge.get("score") is not None else None,
                    int(edge.get("count", len(pairs))),
                    json.dumps(pairs, ensure_ascii=False),
                )
            )
        conn.executemany(
            """
            INSERT INTO doc_links(id, from_doc_id, to_doc_id, rel_kind, tier, score, pair_count, pairs_json)
            VALUES (?,?,?,?,?,?,?,?)
            """,
            link_rows,
        )

        # ── 5. province_sector_matrix（558 行）──
        psm_rows = []
        for m in sectors_data.get("province_sector_matrix", []):
            reg_zh = str(m.get("region") or "")
            reg_code = normalize_region(reg_zh) or reg_zh
            ne = m.get("national_emphasis") or {}
            er = m.get("evidence_richness") or {}
            psm_rows.append(
                (
                    str(m["id"]),
                    reg_code,
                    reg_zh,
                    int(m["doc_id"]),
                    str(m["sector_id"]),
                    str(m.get("sector_code") or ""),
                    str(m.get("sector_name") or ""),
                    str(m.get("pillar_id") or ""),
                    float(m["raw_attention"]) if m.get("raw_attention") is not None else None,
                    float(m["budget_share"]) if m.get("budget_share") is not None else None,
                    str(m.get("priority_tier") or ""),
                    int(m["priority_rank"]) if m.get("priority_rank") is not None else None,
                    float(m["policy_lq"]) if m.get("policy_lq") is not None else None,
                    str(m.get("lq_badge") or ""),
                    str(m.get("capacity_tier") or ""),
                    float(m["capacity_index"]) if m.get("capacity_index") is not None else None,
                    float(m["fiscal_weighted_score"]) if m.get("fiscal_weighted_score") is not None else None,
                    json.dumps(ne, ensure_ascii=False),
                    str(ne.get("highest_layer") or "NONE"),
                    json.dumps(er, ensure_ascii=False),
                    int(m["article_seq"]) if m.get("article_seq") is not None else None,
                    str(m.get("article_no") or ""),
                    str(m.get("article_title") or ""),
                    int(m.get("hit_count") or 0),
                    int(m.get("substantive_count") or 0),
                    json.dumps(m.get("l2_tags") or [], ensure_ascii=False),
                    json.dumps(m.get("slots_5") or {}, ensure_ascii=False),
                    str(m.get("quote") or ""),
                    1 if m.get("quote_verified") else 0,
                )
            )
        conn.executemany(
            """
            INSERT INTO province_sector_matrix(
                id, region_code, region_name, doc_id, sector_id, sector_code, sector_name, pillar_id,
                raw_attention, budget_share, priority_tier, priority_rank, policy_lq, lq_badge,
                capacity_tier, capacity_index, fiscal_weighted_score, national_emphasis_json, ln_highest_layer,
                evidence_richness_json, article_idx, article_no, article_title, hit_count, substantive_count,
                l2_tags_json, slots_5_json, quote, quote_verified
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            psm_rows,
        )

        # ── 6. sector_records（1,219 行）──
        sr_rows = []
        for r in sectors_data.get("sector_records", []):
            reg_zh = str(r.get("region") or "")
            reg_code = normalize_region(reg_zh) or reg_zh
            sr_rows.append(
                (
                    str(r["id"]),
                    str(r["sector_id"]),
                    str(r.get("sector_code") or ""),
                    int(r["doc_id"]),
                    reg_code,
                    reg_zh,
                    str(r.get("level") or ""),
                    1 if r.get("is_primary_provincial_caliber") else 0,
                    int(r["article_seq"]) if r.get("article_seq") is not None else None,
                    str(r.get("article_no") or ""),
                    str(r.get("article_title") or ""),
                    json.dumps(r.get("matched_seqs") or [], ensure_ascii=False),
                    int(r.get("hit_count") or 0),
                    int(r.get("substantive_count") or 0),
                    json.dumps(r.get("l2_tags") or [], ensure_ascii=False),
                    json.dumps(r.get("slots_5") or {}, ensure_ascii=False),
                    str(r.get("quote") or ""),
                    json.dumps(r.get("extra_quotes") or [], ensure_ascii=False),
                    1 if r.get("quote_verified") else 0,
                    1 if r.get("verified") else 0,
                )
            )
        conn.executemany(
            """
            INSERT INTO sector_records(
                id, sector_id, sector_code, doc_id, region_code, region_name, level,
                is_primary_provincial_caliber, article_idx, article_no, article_title,
                matched_seqs_json, hit_count, substantive_count, l2_tags_json, slots_5_json,
                quote, extra_quotes_json, quote_verified, verified
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            sr_rows,
        )

        # ── 7. sector_items（专栏 895 + 工程 899 + 攻关 24 = 1,818 行）──
        cci = sectors_data.get("cross_cutting_indexes") or {}
        si_rows = []
        for col in cci.get("policy_columns_index", []):
            reg_zh = str(col.get("region") or "全国")
            reg_code = normalize_region(reg_zh) or "CN"
            sub_items = col.get("sub_items") or []
            si_rows.append(
                (
                    str(col["id"]),
                    "policy_column",
                    str(col.get("title") or ""),
                    reg_code,
                    reg_zh,
                    str(col.get("sector_id") or ""),
                    str(col.get("sector_name") or ""),
                    json.dumps(col.get("secondary_sector_ids") or [], ensure_ascii=False),
                    int(col["doc_id"]) if col.get("doc_id") is not None else None,
                    str(col.get("doc_title") or ""),
                    str(col.get("source_level") or ""),
                    int(col["article_seq"]) if col.get("article_seq") is not None else None,
                    str(col.get("col_kind") or ""),
                    str(col.get("col_no") or ""),
                    json.dumps(col.get("l2_tags") or [], ensure_ascii=False),
                    str(col.get("quote") or ""),
                    json.dumps(col, ensure_ascii=False),
                )
            )
            catalog_fts_rows.append(
                (
                    "policy_column",
                    str(col["id"]),
                    reg_code,
                    str(col.get("sector_id") or ""),
                    str(col.get("title") or ""),
                    f"{reg_zh} {col.get('sector_name') or ''} {' '.join(str(x) for x in col.get('l2_tags') or [])} {' '.join(str(x) for x in sub_items)} {col.get('quote') or ''}".strip(),
                )
            )

        for proj in cci.get("major_projects_index", []):
            reg_zh = str(proj.get("region") or "全国")
            reg_code = normalize_region(reg_zh) or "CN"
            si_rows.append(
                (
                    str(proj["id"]),
                    "major_project",
                    str(proj.get("project_name") or ""),
                    reg_code,
                    reg_zh,
                    str(proj.get("sector_id") or ""),
                    str(proj.get("sector_name") or ""),
                    "[]",
                    int(proj["doc_id"]) if proj.get("doc_id") is not None else None,
                    str(proj.get("doc_title") or ""),
                    str(proj.get("source_level") or ""),
                    int(proj["article_seq"]) if proj.get("article_seq") is not None else None,
                    str(proj.get("entry_source") or ""),
                    "",
                    json.dumps(proj.get("l2_tags") or [], ensure_ascii=False),
                    str(proj.get("quote") or ""),
                    json.dumps(proj, ensure_ascii=False),
                )
            )
            catalog_fts_rows.append(
                (
                    "major_project",
                    str(proj["id"]),
                    reg_code,
                    str(proj.get("sector_id") or ""),
                    str(proj.get("project_name") or ""),
                    f"{reg_zh} {proj.get('sector_name') or ''} {' '.join(str(x) for x in proj.get('l2_tags') or [])} {proj.get('quote') or ''}".strip(),
                )
            )

        for tech in cci.get("tech_tackling_index", []):
            nat_refs = tech.get("national_refs") or []
            prov_refs = tech.get("provincial_refs") or []
            first_quote = ""
            if nat_refs and isinstance(nat_refs[0], dict):
                first_quote = str(nat_refs[0].get("quote") or "")
            elif prov_refs and isinstance(prov_refs[0], dict):
                first_quote = str(prov_refs[0].get("quote") or "")
            si_rows.append(
                (
                    str(tech["id"]),
                    "tech_tackling",
                    str(tech.get("tech_theme") or ""),
                    "CN",
                    "全国",
                    str(tech.get("sector_id") or ""),
                    str(tech.get("sector_name") or ""),
                    "[]",
                    None,
                    "",
                    "cross_level",
                    None,
                    f"nat:{tech.get('national_count', 0)}/prov:{tech.get('provincial_count', 0)}",
                    "",
                    "[]",
                    first_quote,
                    json.dumps(tech, ensure_ascii=False),
                )
            )
            ref_snippets = " ".join(str(r.get("quote") or "") for r in (nat_refs[:5] + prov_refs[:5]) if isinstance(r, dict))
            catalog_fts_rows.append(
                (
                    "tech_tackling",
                    str(tech["id"]),
                    "CN",
                    str(tech.get("sector_id") or ""),
                    str(tech.get("tech_theme") or ""),
                    f"{tech.get('sector_name') or ''} {ref_snippets}".strip(),
                )
            )

        conn.executemany(
            """
            INSERT INTO sector_items(
                id, item_type, title, region_code, region_name, sector_id, sector_name,
                secondary_sector_ids_json, doc_id, doc_title, source_level, article_idx,
                sub_kind, col_no, l2_tags_json, quote, payload_json
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            si_rows,
        )

        # ── 8. advice_evolution（32 区）──
        ae_rows = []
        for ae in sectors_data.get("advice_outline_evolution", []):
            reg_zh = str(ae.get("region") or "")
            reg_code = normalize_region(reg_zh) or ("CN" if ae.get("is_national") else reg_zh)
            summ = ae.get("summary") or {}
            ae_rows.append(
                (
                    reg_code,
                    reg_zh,
                    1 if ae.get("is_national") else 0,
                    int(ae["advice_doc_id"]) if ae.get("advice_doc_id") is not None else None,
                    str(ae.get("advice_doc_title") or ""),
                    str(ae.get("advice_date") or ""),
                    int(ae.get("advice_articles_count") or 0),
                    int(ae.get("advice_chars") or 0),
                    str(ae.get("advice_completeness") or "full_text"),
                    str(ae.get("completeness_note") or ""),
                    int(ae["outline_doc_id"]) if ae.get("outline_doc_id") is not None else None,
                    str(ae.get("outline_doc_title") or ""),
                    str(ae.get("outline_date") or ""),
                    int(ae.get("outline_articles_count") or 0),
                    int(ae.get("outline_chars") or 0),
                    float(ae["expansion_ratio"]) if ae.get("expansion_ratio") is not None else None,
                    int(summ.get("upgraded_l1_count") or 0),
                    int(summ.get("added_l1_count") or 0),
                    int(summ.get("added_l2_total") or 0),
                    int(summ.get("outline_columns_total") or 0),
                    int(summ.get("outline_projects_total") or 0),
                    int(summ.get("indicators_total") or 0),
                    int(summ.get("newly_quantified_indicators") or 0),
                    json.dumps(summ, ensure_ascii=False),
                    json.dumps(ae.get("sector_diffs") or [], ensure_ascii=False),
                    json.dumps(ae.get("indicator_refinements") or [], ensure_ascii=False),
                )
            )
        conn.executemany(
            """
            INSERT INTO advice_evolution(
                region_code, region_name, is_national, advice_doc_id, advice_doc_title, advice_date,
                advice_articles_count, advice_chars, advice_completeness, completeness_note,
                outline_doc_id, outline_doc_title, outline_date, outline_articles_count, outline_chars,
                expansion_ratio, upgraded_l1_count, added_l1_count, added_l2_total,
                outline_columns_total, outline_projects_total, indicators_total, newly_quantified_indicators,
                summary_json, sector_diffs_json, indicator_refinements_json
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            ae_rows,
        )

        # ── 9. indicator_records（635 行）──
        canon_by_id = {str(c["id"]): c for c in indicators_data.get("canonical_metrics", [])}
        ind_rows = []
        for ir in indicators_data.get("indicator_records", []):
            did = int(ir["doc_id"])
            dm = doc_meta_map.get(did, {})
            reg_code = dm.get("region_code", "CN")
            reg_zh = dm.get("region_name", "全国")
            lvl = dm.get("level", "")
            cid = str(ir["canonical_id"])
            cm = canon_by_id.get(cid, {})
            ind_rows.append(
                (
                    str(ir["id"]),
                    did,
                    reg_code,
                    reg_zh,
                    lvl,
                    cid,
                    str(cm.get("name") or ""),
                    str(cm.get("category") or ""),
                    str(cm.get("unit") or ""),
                    1 if cm.get("is_national") else 0,
                    str(ir.get("raw_name") or ""),
                    str(ir.get("base_2025") or ""),
                    str(ir.get("target_2030") or ""),
                    str(ir.get("annual_or_cum") or ""),
                    str(ir.get("nature") or ""),
                    float(ir["num_val"]) if ir.get("num_val") is not None else None,
                    str(ir.get("op") or ""),
                    str(ir.get("qual_tag") or ""),
                    int(ir["article_seq"]) if ir.get("article_seq") is not None else None,
                    1 if ir.get("verified", True) else 0,
                )
            )
            catalog_fts_rows.append(
                (
                    "indicator",
                    str(ir["id"]),
                    reg_code,
                    "",
                    f"{ir.get('raw_name') or ''} {cm.get('name') or ''}".strip(),
                    f"{reg_zh} {cid} {ir.get('target_2030') or ''} {ir.get('nature') or ''}".strip(),
                )
            )
        conn.executemany(
            """
            INSERT INTO indicator_records(
                id, doc_id, region_code, region_name, level, canonical_id, canonical_name,
                category, unit, is_national_metric, raw_name, base_2025, target_2030,
                annual_or_cum, nature, num_val, op, qual_tag, article_idx, verified
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            ind_rows,
        )

        # ── 10. macro_series ──
        macro_years = [int(y) for y in macro_data.get("years", [])]
        macro_rows = []
        macro_ind_meta = []
        for mind in macro_data.get("indicators", []):
            mid = str(mind["id"])
            # 年度序列
            vals_by_reg = mind.get("values") or {}
            for reg_raw, series in vals_by_reg.items():
                reg_code = normalize_region(reg_raw) or str(reg_raw).upper()
                if isinstance(series, list):
                    for y, v in zip(macro_years, series):
                        macro_rows.append((mid, reg_code, "annual", str(y), float(v) if v is not None else None))
                elif isinstance(series, dict):
                    for y_k, v in series.items():
                        macro_rows.append((mid, reg_code, "annual", str(y_k), float(v) if v is not None else None))
            # 季度序列
            q_by_reg = mind.get("quarterly") or {}
            for reg_raw, q_map in q_by_reg.items():
                reg_code = normalize_region(reg_raw) or str(reg_raw).upper()
                if isinstance(q_map, dict):
                    for q_k, v in q_map.items():
                        macro_rows.append((mid, reg_code, "quarterly", str(q_k), float(v) if v is not None else None))

            macro_ind_meta.append(
                {
                    "id": mid,
                    "name": mind.get("name", ""),
                    "category": mind.get("category", ""),
                    "unit": mind.get("unit", ""),
                    "chart_type": mind.get("chart_type", ""),
                    "canonical_id": mind.get("canonical_id"),
                    "target_line_14th": mind.get("target_line_14th"),
                    "target_label_14th": mind.get("target_label_14th", ""),
                    "target_line_15th": mind.get("target_line_15th"),
                    "target_label_15th": mind.get("target_label_15th", ""),
                    "plan_note": mind.get("plan_note", ""),
                    "note": mind.get("note", ""),
                    "quarterly_caliber": mind.get("quarterly_caliber", ""),
                    "has_quarterly": bool(q_by_reg),
                    "latest_progress": mind.get("latest_progress") or {},
                    "caliber_breaks": MACRO_CALIBER_BREAKS.get(mid, []),
                }
            )

        conn.executemany(
            "INSERT INTO macro_series(macro_id, region_code, freq, period, value) VALUES (?,?,?,?,?)",
            macro_rows,
        )

        # ── 11. events（37 行，含 is_external_shock 硬隔离列）──
        event_rows = []
        for ev in events_data.get("events", []):
            ev_id = str(ev["id"])
            tags = ev.get("tags") or []
            is_shock = 1 if ("external_shock" in tags or str(ev.get("region") or "").upper() == "GLOBAL") else 0
            is_base = 1 if "baseline" in tags else 0
            reg_code = normalize_region(ev.get("region")) or str(ev.get("region") or "CN").upper()
            decisions = ev.get("decisions") or []
            metrics = ev.get("metrics") or []
            event_rows.append(
                (
                    ev_id,
                    str(ev.get("layer") or ""),
                    str(ev.get("type") or ""),
                    str(ev.get("title") or ""),
                    str(ev.get("date_start") or ""),
                    str(ev.get("date_end") or ""),
                    str(ev.get("release_date") or ""),
                    str(ev.get("organizer") or ""),
                    str(ev.get("level") or ""),
                    reg_code,
                    str(ev.get("doc_no") or ""),
                    str(ev.get("status") or ""),
                    is_shock,
                    is_base,
                    json.dumps(ev.get("topics") or [], ensure_ascii=False),
                    json.dumps(tags, ensure_ascii=False),
                    json.dumps(ev.get("source") or {}, ensure_ascii=False),
                    json.dumps(decisions, ensure_ascii=False),
                    json.dumps(metrics, ensure_ascii=False),
                    str(ev.get("note") or ""),
                )
            )
            dec_blob = " ".join(f"{x.get('text', '')} {x.get('quote', '')}" for x in decisions if isinstance(x, dict))
            catalog_fts_rows.append(
                (
                    "event",
                    ev_id,
                    reg_code,
                    "",
                    str(ev.get("title") or ""),
                    f"{ev.get('organizer') or ''} {ev.get('doc_no') or ''} {ev.get('note') or ''} {dec_blob}".strip(),
                )
            )
        conn.executemany(
            """
            INSERT INTO events(
                id, layer, type, title, date_start, date_end, release_date,
                organizer, level, region_code, doc_no, status, is_external_shock, is_baseline,
                topics_json, tags_json, source_json, decisions_json, metrics_json, note
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            event_rows,
        )

        # ── 12. meta（7 个收拢配置/字典块 + build_info）──
        non_ind_topics = [dict(t, scoring_excluded=True) for t in sectors_data.get("non_industry_topics", [])]
        unmapped_res = dict(sectors_data.get("unmapped_industry_residual") or {})
        unmapped_res["scoring_excluded"] = True

        calendar_items = [dict(c, is_projected_calendar=True) for c in events_data.get("calendar", [])]

        build_info = {
            "built_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "schema_version": "1.0.0",
            "table_count_relational": 12,
            "table_count_fts5": 2,
            "versions": {
                "sectors": sectors_data.get("version", ""),
                "indicators": indicators_data.get("version", ""),
                "macro": macro_data.get("version", ""),
                "events": events_data.get("version", ""),
                "supplements": supplements_data.get("version", ""),
            },
            "updated_at": {
                "sectors": sectors_data.get("updated_at", ""),
                "indicators": indicators_data.get("updated_at", ""),
                "macro": macro_data.get("updated_at", ""),
                "events": events_data.get("updated_at", ""),
                "supplements": supplements_data.get("updated_at", ""),
            },
            "index_js_sync": index_js_sync,
            "counts": {
                "regions": len(region_rows),
                "documents": len(doc_rows),
                "articles": len(article_rows),
                "doc_links": len(link_rows),
                "province_sector_matrix": len(psm_rows),
                "sector_records": len(sr_rows),
                "sector_items": len(si_rows),
                "advice_evolution": len(ae_rows),
                "indicator_records": len(ind_rows),
                "macro_series": len(macro_rows),
                "events": len(event_rows),
                "supplements": len(supplements_data.get("items", [])),
                "briefs": len(briefs_archive),
            },
        }

        meta_entries = [
            ("build_info", json.dumps(build_info, ensure_ascii=False)),
            (
                "plans_taxonomy",
                json.dumps(
                    {
                        "cycles": plans_data.get("cycles", []),
                        "levels": plans_data.get("levels", []),
                        "departments": plans_data.get("departments", []),
                    },
                    ensure_ascii=False,
                ),
            ),
            (
                "sector_taxonomy",
                json.dumps(
                    {
                        "pillars": sectors_data.get("pillars", []),
                        "taxonomy": sectors_data.get("taxonomy", []),
                        "national_emphasis_anchors": sectors_data.get("national_emphasis_anchors", {}),
                        "aliases_and_clusters": sectors_data.get("aliases_and_clusters", []),
                        "special_plan_bindings": sectors_data.get("special_plan_bindings", []),
                        "non_industry_topics": non_ind_topics,
                        "unmapped_industry_residual": unmapped_res,
                        "vertical_chains": sectors_data.get("vertical_chains", []),
                        "national_badges_index": cci.get("national_badges_index", []),
                        "audit_summary": sectors_data.get("audit_summary", {}),
                    },
                    ensure_ascii=False,
                ),
            ),
            (
                "indicator_meta",
                json.dumps(
                    {
                        "canonical_metrics": indicators_data.get("canonical_metrics", []),
                        "decomposition_links": indicators_data.get("decomposition_links", []),
                        "cycle_comparisons": indicators_data.get("cycle_comparisons", []),
                        "provincial_closures": indicators_data.get("provincial_closures", []),
                        "coverage_notes": coverage_notes_processed,
                    },
                    ensure_ascii=False,
                ),
            ),
            (
                "macro_meta",
                json.dumps(
                    {
                        "years": macro_years,
                        "regions": macro_data.get("regions", []),
                        "categories": macro_data.get("categories", []),
                        "sources": macro_data.get("sources", {}),
                        "plan_periods": macro_data.get("plan_periods", []),
                        "indicators": macro_ind_meta,
                    },
                    ensure_ascii=False,
                ),
            ),
            (
                "event_meta",
                json.dumps(
                    {
                        "topics": events_data.get("topics", []),
                        "calendar": calendar_items,
                        "loop_status": events_data.get("loop_status", []),
                    },
                    ensure_ascii=False,
                ),
            ),
            ("briefs_archive", json.dumps(briefs_archive, ensure_ascii=False)),
            ("home_news", json.dumps(home_news, ensure_ascii=False)),
        ]

        # 编译期隐私路径红线检查（确保 meta 零本机绝对路径）
        for mk, mv in meta_entries:
            if _PRIVACY_RE.search(mv):
                raise ValueError(f"编译期隐私红线拦截：meta[{mk}] 检测到本机绝对路径")

        conn.executemany("INSERT INTO meta(key, value) VALUES (?, ?)", meta_entries)

        # ── 13. 重建 External-Content FTS5 (articles_fts) ──
        conn.execute("INSERT INTO articles_fts(articles_fts) VALUES('rebuild')")

        # ── 14. 填充 catalog_fts ──
        conn.executemany(
            "INSERT INTO catalog_fts(entity_type, entity_id, region_code, sector_id, title, body) VALUES (?,?,?,?,?,?)",
            catalog_fts_rows,
        )

        conn.commit()
    except Exception:
        conn.close()
        if tmp_db.exists():
            tmp_db.unlink()
        raise
    else:
        conn.close()

    os.replace(tmp_db, target_db)
    elapsed_s = round(time.monotonic() - t0, 2)
    size_bytes = target_db.stat().st_size
    size_mb = round(size_bytes / (1024 * 1024), 2)

    return {
        "status": "ok",
        "db_filename": target_db.name,
        "size_bytes": size_bytes,
        "size_mb": size_mb,
        "elapsed_seconds": elapsed_s,
        "tables": {"relational": 12, "fts5": 2, "total": 14},
        "counts": build_info["counts"],
        "catalog_fts_rows": len(catalog_fts_rows),
        "index_js_sync": index_js_sync,
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build SQLite FTS5 index for TheGreatPlan MCP server.")
    parser.add_argument("--data-dir", type=Path, default=None, help="Source data/ directory")
    parser.add_argument("--site-dir", type=Path, default=None, help="Static site/ directory (for index.js graph)")
    parser.add_argument("--out", type=Path, default=DEFAULT_DB_PATH, help="Output SQLite DB path")
    args = parser.parse_args(argv)

    summary = build_index(data_dir=args.data_dir, site_dir=args.site_dir, out_path=args.out)
    out_stream = sys.stderr if os.environ.get("TGP_QUIET_BUILD") else sys.stdout
    print(json.dumps(summary, ensure_ascii=False, indent=2), file=out_stream)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
