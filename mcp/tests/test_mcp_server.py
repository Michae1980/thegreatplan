"""TheGreatPlan（五年规划通）MCP Server 独立红队验收与全量回归测试。

覆盖范围：
1. 12 关系表 + 2 FTS5 虚表结构、外内容 trigram 索引与精确行数核验；
2. 独立进程冷导入防递归回归与 install.py _ensure_index 契约；
3. 7 Tools + 3 Resources + 3 Prompts 端到端调用与 16,000 字符硬熔断（含 doc_id=37 长章分页、doc_id=62 空号）；
4. 全部 10 条口径红线与 11 个 `_warnings[]` 告警码逐项实测 + 零虚构 `pass_date` 核验；
5. Deep Link 参数与前端 `prototype/template.html` / `sectors.js` 真实路由对齐校验；
6. `install.py`（print-json / codex / antigravity --dry-run）与 `SKILL.md` / `README.md` 参数一致性校验；
7. 真实 STDIO JSON-RPC 完整握手（initialize / tools/list / resources / prompts / tools/call，零 stdout 污染、零 ResourceWarning）；
8. 零本机绝对路径隐私扫描（mcp/ 全部源码与模板、SQLite .db 全部文本列、全部 Tool/Resource 响应）。
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import time
import unittest
from pathlib import Path
from typing import Any, Set
from urllib.parse import parse_qs, urlparse

MCP_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = MCP_DIR.parent
DB_PATH = MCP_DIR / "data" / "thegreatplan_mcp.db"
SKILL_PATH = MCP_DIR / "skills" / "thegreatplan-research" / "SKILL.md"
README_PATH = MCP_DIR / "README.md"
PLUGIN_JSON_PATH = MCP_DIR / "plugin" / "plugin.json"
MCP_TEMPLATE_PATH = MCP_DIR / "plugin" / "mcp_config.json.template"

if str(MCP_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_DIR))

import server as mcp_server  # noqa: E402
from tgp_mcp.engine import JSON_CHAR_BUDGET  # noqa: E402

# 动态构造隐私路径正则，避免测试源码自身误命中扫描
_PRIVACY_RE = re.compile(
    r"(" + "/" + r"Users/[^\s\"'<>]+|" + "/" + r"home/[^\s\"'<>]+|[A-Za-z]:\\" + r"Users\\[^\s\"'<>]+)"
)

EXPECTED_TOOLS = {
    "plan_search",
    "plan_get_articles",
    "sector_matrix_query",
    "sector_drilldown",
    "indicator_query",
    "macro_query",
    "event_trace",
}
EXPECTED_PROMPTS = {
    "tgp_sector_penetration_brief",
    "tgp_province_compare",
    "tgp_event_impact_assessment",
}
EXPECTED_REL_TABLES = {
    "meta",
    "regions",
    "documents",
    "articles",
    "doc_links",
    "province_sector_matrix",
    "sector_records",
    "sector_items",
    "advice_evolution",
    "indicator_records",
    "macro_series",
    "events",
}
EXPECTED_FTS_TABLES = {"articles_fts", "catalog_fts"}


def _warning_codes(payload: dict[str, Any]) -> Set[str]:
    ws = payload.get("_warnings")
    assert isinstance(ws, list), f"_warnings must be list, got {type(ws)}"
    for w in ws:
        for field in ("code", "severity", "message", "evidence_ref"):
            assert field in w, f"Warning missing field {field}: {w}"
    return {w["code"] for w in ws}


def _collect_keys(obj: Any, out: Set[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(str(k))
            _collect_keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_keys(v, out)


class TestTheGreatPlanMCP(unittest.TestCase):
    # ── 1. 12 关系表 + 2 FTS5 结构与精确行数 ──

    def test_01_sqlite_schema_and_exact_row_counts(self):
        self.assertTrue(DB_PATH.is_file(), f"Missing DB: {DB_PATH}")
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        try:
            tables = dict(
                conn.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%' "
                    "AND name NOT LIKE '%_data' AND name NOT LIKE '%_idx' "
                    "AND name NOT LIKE '%_docsize' AND name NOT LIKE '%_config' "
                    "AND name NOT LIKE '%_content'"
                ).fetchall()
            )
            fts_tables = {k for k, v in tables.items() if v and "USING fts5" in v}
            rel_tables = set(tables.keys()) - fts_tables
            self.assertEqual(rel_tables, EXPECTED_REL_TABLES)
            self.assertEqual(fts_tables, EXPECTED_FTS_TABLES)
            self.assertEqual(len(rel_tables), 12)
            self.assertEqual(len(fts_tables), 2)

            # articles_fts 为 External-Content trigram 且支持 >=4 字短语检索（detail=full）
            art_fts_sql = tables["articles_fts"]
            self.assertIn("content='articles'", art_fts_sql)
            self.assertIn("tokenize='trigram'", art_fts_sql)
            self.assertNotIn("detail=column", art_fts_sql)
            phrase_hits = conn.execute(
                'SELECT COUNT(*) FROM articles_fts WHERE articles_fts MATCH \'"现代化产业体系"\''
            ).fetchone()[0]
            self.assertGreater(phrase_hits, 50)

            # articles 唯一键 UNIQUE(doc_id, article_idx)，article_num 允许 NULL(380) 与重号(34 篇)
            art_sql = tables["articles"]
            self.assertIn("UNIQUE(doc_id, article_idx)", art_sql)
            self.assertNotIn("UNIQUE(doc_id, article_num)", art_sql)
            null_num_cnt = conn.execute("SELECT COUNT(*) FROM articles WHERE article_num IS NULL").fetchone()[0]
            self.assertEqual(null_num_cnt, 380)
            dup_doc_cnt = conn.execute(
                "SELECT COUNT(DISTINCT doc_id) FROM ("
                "  SELECT doc_id, article_num FROM articles WHERE article_num IS NOT NULL "
                "  GROUP BY doc_id, article_num HAVING COUNT(*) > 1"
                ")"
            ).fetchone()[0]
            self.assertEqual(dup_doc_cnt, 34)

            # 精确行数校验
            expected_counts = {
                "regions": 33,
                "documents": 257,
                "articles": 7619,
                "doc_links": 344,
                "province_sector_matrix": 558,
                "sector_records": 1219,
                "sector_items": 1818,
                "advice_evolution": 32,
                "indicator_records": 635,
                "macro_series": 4722,
                "events": 37,
            }
            for tbl, exp in expected_counts.items():
                actual = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                self.assertEqual(actual, exp, f"Table {tbl} count mismatch: {actual} != {exp}")

            # 缺 id=62
            self.assertIsNone(conn.execute("SELECT id FROM documents WHERE id = 62").fetchone())
        finally:
            conn.close()

    # ── 2. 冷进程导入防递归（捕捉 tgp_mcp/__init__.py 与 install.py 联动 Bug）──

    def test_02_fresh_process_import_no_recursion(self):
        code = (
            f"import sys; sys.path.insert(0, {str(MCP_DIR)!r}); "
            "from tgp_mcp import build_index, DEFAULT_DB_PATH, TheGreatPlanEngine; "
            "import importlib; mod = importlib.import_module('tgp_mcp.build_index'); "
            "assert callable(build_index) or callable(getattr(mod, 'build_index', None)); "
            "print('IMPORT_OK')"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, msg=f"Fresh import failed:\n{proc.stderr}")
        self.assertIn("IMPORT_OK", proc.stdout)

    # ── 3. plan_search & plan_get_articles（含 16KB 熔断、doc_id=37 长章分页、doc_id=62 空号）──

    def test_03_plan_search_and_get_articles_budget(self):
        # 别名扩展 + 地区归一化
        raw_s1 = mcp_server.plan_search(query="人工智能+", cycle="15th", region="广东", limit=5)
        self.assertLessEqual(len(raw_s1), JSON_CHAR_BUDGET)
        s1 = json.loads(raw_s1)
        self.assertGreater(s1["total_matched_docs"], 0)
        self.assertEqual(s1["filters"]["region_code"], "GD")
        self.assertIn("_warnings", s1)

        # <3 字短词回退
        s2 = json.loads(mcp_server.plan_search(query="氢能", cycle="15th", limit=5))
        self.assertGreater(s2["total_matched_docs"], 0)

        # doc_id=62 空号优雅返回 not_found
        d62 = json.loads(mcp_server.plan_get_articles("62"))
        self.assertFalse(d62["found"])
        self.assertEqual(d62["error"], "not_found")
        self.assertIn("62", d62["message"])

        # doc_id=37 长章（51,640 字）char_offset 分页 + 16KB 预算
        raw_c0 = mcp_server.plan_get_articles("37", article_seqs=["53"], max_chars=6000, char_offset=0)
        self.assertLessEqual(len(raw_c0), JSON_CHAR_BUDGET)
        c0 = json.loads(raw_c0)
        self.assertTrue(c0["found"])
        art0 = c0["articles"][0]
        self.assertGreater(art0["char_count"], 50000)
        self.assertTrue(art0["has_more_chars"])
        self.assertEqual(art0["next_char_offset"], 6000)

        raw_c1 = mcp_server.plan_get_articles("37", article_seqs=["53"], max_chars=6000, char_offset=6000)
        self.assertLessEqual(len(raw_c1), JSON_CHAR_BUDGET)
        c1 = json.loads(raw_c1)
        art1 = c1["articles"][0]
        self.assertEqual(art1["char_offset"], 6000)
        self.assertNotEqual(art0["text"][:100], art1["text"][:100])

        # 多章极限参数触发 16KB 硬熔断
        raw_big = mcp_server.plan_get_articles(
            "37", limit=8, include_outline=True, include_links=True, include_supplements=True
        )
        self.assertLessEqual(len(raw_big), JSON_CHAR_BUDGET)
        big = json.loads(raw_big)
        self.assertTrue(big.get("truncated"), "Expected 16KB hard cap truncation on doc 37 limit=8")
        self.assertIn("next_offset", big)

        # 严分 plans 三日期，零 pass_date
        doc_meta = c0["document"]
        for k in ("release_date", "sign_date", "publish"):
            self.assertIn(k, doc_meta)
        all_keys: Set[str] = set()
        _collect_keys(c0, all_keys)
        self.assertNotIn("pass_date", all_keys)

    # ── 4. sector_matrix_query & sector_drilldown & Deep Link 前端契约校验 ──

    def test_04_sector_tools_and_deeplink_contract(self):
        # 默认 include_quotes=False，支持双省对比与 min_lq
        raw_m = mcp_server.sector_matrix_query(
            sector="nev_robotics", regions=["广东", "ZJ"], min_lq=0.5, limit=10
        )
        self.assertLessEqual(len(raw_m), JSON_CHAR_BUDGET)
        m = json.loads(raw_m)
        self.assertEqual(len(m["rows"]), 2)
        self.assertNotIn("quote", m["rows"][0])

        # 极限 60 行 + quotes + non_industry 严守 16KB 熔断
        raw_m_big = mcp_server.sector_matrix_query(limit=60, include_quotes=True, include_non_industry=True)
        self.assertLessEqual(len(raw_m_big), JSON_CHAR_BUDGET)
        m_big = json.loads(raw_m_big)
        self.assertTrue(m_big.get("truncated"))
        self.assertTrue(m_big["unmapped_industry_residual"]["scoring_excluded"])

        # sector_drilldown aggregate=True SQL 聚合 + 详情 + vertical_chain + non_industry
        agg = json.loads(
            mcp_server.sector_drilldown(
                view="items", item_type="major_project", sector="ai_compute", aggregate=True, group_by="region"
            )
        )
        self.assertTrue(agg["aggregate"])
        self.assertGreater(agg["total_matching_items"], 0)
        self.assertGreater(len(agg["rows"]), 0)

        vc = json.loads(mcp_server.sector_drilldown(view="vertical_chain", sector="ai_compute"))
        self.assertEqual(vc["sector_id"], "ai_compute_security")
        self.assertGreater(len(vc["top_provinces_by_fiscal_weight"]), 0)

        ni = json.loads(mcp_server.sector_drilldown(view="non_industry"))
        self.assertTrue(ni["scoring_excluded"])
        self.assertEqual(len(ni["non_industry_topics"]), 6)

        # Deep Link 必须与前端 prototype/sectors.js 真实 stab 值对齐
        valid_stabs = {"sector", "province", "crosscut", "evolution", "audit"}
        for dl in (m["deep_link"], m_big["deep_link"], agg["deep_link"], vc["deep_link"]):
            self.assertTrue(dl.startswith("?"), f"Expected relative query deep_link, got: {dl}")
            qs = parse_qs(urlparse(dl).query)
            if "stab" in qs:
                self.assertIn(
                    qs["stab"][0],
                    valid_stabs,
                    f"Invalid frontend stab={qs['stab'][0]!r} in deep_link={dl!r} (valid: {sorted(valid_stabs)})",
                )

    # ── 5. indicator_query / macro_query / event_trace ──

    def test_05_indicator_macro_event_tools(self):
        # indicator_query 5 视图
        ind_rec = json.loads(mcp_server.indicator_query(view="records", canonical_id="gdp_growth", limit=10))
        self.assertGreater(ind_rec["total"], 0)
        ind_dec = json.loads(mcp_server.indicator_query(view="decomposition", limit=10))
        self.assertEqual(ind_dec["total"], 82)
        ind_cls = json.loads(mcp_server.indicator_query(view="closures", limit=10))
        self.assertEqual(ind_cls["national_cycle_comparisons_total"], 22)
        self.assertEqual(len(ind_cls["provincial_closures"]), 6)
        # 校验前端 indicators itab 参数真实性（matrix / decomp / evolution）
        cls_qs = parse_qs(urlparse(ind_cls["deep_link"]).query)
        self.assertIn(
            cls_qs.get("itab", ["matrix"])[0],
            {"matrix", "decomp", "evolution"},
            f"Invalid frontend itab in {ind_cls['deep_link']!r}",
        )
        ind_can = json.loads(mcp_server.indicator_query(view="canonical", limit=10))
        self.assertEqual(ind_can["total"], 197)

        # macro_query 目录 + 越界硬顶 + freq="both" 自动收窄 + null 保留
        mac_cat = json.loads(mcp_server.macro_query())
        self.assertEqual(len(mac_cat["available_regions"]), 15)
        self.assertEqual(len(mac_cat["indicators"]), 33)

        raw_mac = mcp_server.macro_query(
            indicators=["gdp_total", "gdp_growth", "fai_growth", "unemployment_rate", "pm25_avg", "cpi_yoy"],
            regions=["CN", "GD", "JS", "SH", "BJ"],
            freq="both",
        )
        self.assertLessEqual(len(raw_mac), JSON_CHAR_BUDGET)
        mac = json.loads(raw_mac)
        self.assertEqual(len(mac["regions_queried"]), 4)
        self.assertEqual(len(mac["series"]), 5)
        self.assertEqual(mac["start_period"], "2021")
        self.assertEqual(len(mac.get("cap_notes", [])), 2)

        mac_null = json.loads(
            mcp_server.macro_query(indicators=["unemployment_rate"], regions=["CN"], start_period="2010", end_period="2019")
        )
        cn_ann = mac_null["series"][0]["regions"]["CN"]["annual"]
        self.assertIsNone(cn_ann.get("2010"))

        # event_trace 全视图 + 三日期分离零 pass_date
        lb = json.loads(mcp_server.event_trace(view="loop_board"))
        self.assertEqual(len(lb["rows"]), 9)
        self.assertEqual(lb["blank_cells_count"], 6)
        self.assertEqual(lb["isolated_external_shock_count"], 1)
        self.assertEqual(lb["domestic_events_total"], 36)
        # loop_board deep_link 应直达 etab=loop
        lb_qs = parse_qs(urlparse(lb["deep_link"]).query)
        self.assertEqual(lb_qs.get("etab"), ["loop"], f"loop_board deep_link should set etab=loop, got {lb['deep_link']!r}")

        ev_d = json.loads(mcp_server.event_trace(view="detail", event_id="evt-2026-cewc"))
        self.assertTrue(ev_d["found"])
        for k in ("date_start", "date_end", "release_date"):
            self.assertIn(k, ev_d["event"])
        ev_keys: Set[str] = set()
        _collect_keys(ev_d, ev_keys)
        self.assertNotIn("pass_date", ev_keys)

        br = json.loads(mcp_server.event_trace(view="briefs"))
        self.assertGreaterEqual(br["total"], 1)

    # ── 6. 全部 10 条口径红线与 11 个 _warnings[] 告警码逐项实测 ──

    def test_06_all_10_redlines_and_11_warning_codes(self):
        triggered: Set[str] = set()

        # 1) W_5TH_ECON_CENSUS
        m_gdp = json.loads(mcp_server.macro_query(indicators=["gdp_total"], regions=["CN"], start_period="2022", end_period="2025"))
        self.assertIn("W_5TH_ECON_CENSUS", _warning_codes(m_gdp))
        ev_rev = json.loads(mcp_server.event_trace(view="detail", event_id="evt-2024-gdp-revision"))
        self.assertIn("W_5TH_ECON_CENSUS", _warning_codes(ev_rev))
        triggered.add("W_5TH_ECON_CENSUS")

        # 2) W_MACRO_CALIBER_BREAK
        m_brk = json.loads(mcp_server.macro_query(indicators=["fai_growth", "unemployment_rate"], regions=["CN"], start_period="2009", end_period="2022"))
        self.assertIn("W_MACRO_CALIBER_BREAK", _warning_codes(m_brk))
        triggered.add("W_MACRO_CALIBER_BREAK")

        # 3) W_NX_FISCAL_NULL
        nx_mat = json.loads(mcp_server.sector_matrix_query(regions=["NX"], limit=5))
        self.assertIn("W_NX_FISCAL_NULL", _warning_codes(nx_mat))
        for row in nx_mat["rows"]:
            self.assertIsNone(row["fiscal_exp_2025_yi"])
            self.assertEqual(row["fiscal_exp_status"], "待核实")
        triggered.add("W_NX_FISCAL_NULL")

        # 4) W_XJ_COMMUNIQUE_ONLY（演进默认排除新疆并单列）
        evo_all = json.loads(mcp_server.sector_drilldown(view="evolution"))
        self.assertIn("W_XJ_COMMUNIQUE_ONLY", _warning_codes(evo_all))
        self.assertTrue(evo_all["exclude_incomplete_advice"])
        comp_codes = {r["region_code"] for r in evo_all["evolution"]}
        excl_codes = {r["region_code"] for r in evo_all["excluded_incomplete_regions"]}
        self.assertNotIn("XJ", comp_codes)
        self.assertIn("XJ", excl_codes)
        d228 = json.loads(mcp_server.plan_get_articles("228", limit=2))
        self.assertIn("W_XJ_COMMUNIQUE_ONLY", _warning_codes(d228))
        triggered.add("W_XJ_COMMUNIQUE_ONLY")

        # 5) W_SN_NO_PROVINCIAL_SPECIAL
        sn_cov = json.loads(mcp_server.indicator_query(view="coverage", region="SN"))
        self.assertIn("W_SN_NO_PROVINCIAL_SPECIAL", _warning_codes(sn_cov))
        sn_dos = json.loads(mcp_server.resource_region_dossier("SN"))
        self.assertIn("W_SN_NO_PROVINCIAL_SPECIAL", _warning_codes(sn_dos))
        triggered.add("W_SN_NO_PROVINCIAL_SPECIAL")

        # 6) W_DOC13_STALE_PENDING_OCR + 7) W_ABRIDGED_SOURCE
        d13 = json.loads(mcp_server.plan_get_articles("13", limit=2))
        self.assertIn("W_DOC13_STALE_PENDING_OCR", _warning_codes(d13))
        self.assertEqual(d13["document"]["indicator_coverage_status"], "ocr_done_indicators_pending")
        cov13 = json.loads(mcp_server.indicator_query(view="coverage", doc_id=13))
        self.assertIn("W_DOC13_STALE_PENDING_OCR", _warning_codes(cov13))
        self.assertEqual(cov13["coverage"][0]["status"], "ocr_done_indicators_pending")
        self.assertEqual(cov13["coverage"][0]["original_status"], "pending_ocr")
        triggered.add("W_DOC13_STALE_PENDING_OCR")

        d4 = json.loads(mcp_server.plan_get_articles("4", limit=1))
        self.assertIn("W_ABRIDGED_SOURCE", _warning_codes(d4))
        triggered.add("W_ABRIDGED_SOURCE")

        # 8) W_EXTERNAL_SHOCK_ISOLATED
        lb = json.loads(mcp_server.event_trace(view="loop_board"))
        self.assertIn("W_EXTERNAL_SHOCK_ISOLATED", _warning_codes(lb))
        fomc = json.loads(mcp_server.event_trace(view="detail", event_id="evt-2026-fomc-dec"))
        self.assertIn("W_EXTERNAL_SHOCK_ISOLATED", _warning_codes(fomc))
        self.assertEqual(fomc["event"]["scope"], "external_shock_band")
        self.assertTrue(fomc["event"]["is_external_shock"])
        triggered.add("W_EXTERNAL_SHOCK_ISOLATED")

        # 9) W_CALENDAR_CONVENTION
        cal = json.loads(mcp_server.event_trace(view="calendar"))
        self.assertIn("W_CALENDAR_CONVENTION", _warning_codes(cal))
        self.assertEqual(cal["total"], 10)
        self.assertTrue(all(it.get("is_projected_calendar") is True for it in cal["items"]))
        triggered.add("W_CALENDAR_CONVENTION")

        # 10) W_ARTICLE_NUM_AMBIGUOUS（doc_id=1 seq=5/6 重号优先 kind='head' -> idx=17/21）
        plenum = json.loads(mcp_server.event_trace(view="detail", event_id="evt-2025-4th-plenum"))
        self.assertIn("W_ARTICLE_NUM_AMBIGUOUS", _warning_codes(plenum))
        refs = [
            pr
            for d in plenum["event"]["decisions"]
            for pr in d["links"]["plan_refs"]
            if pr["doc_id"] == 1 and pr["article_num_requested"] in (5, 6)
        ]
        self.assertEqual(len(refs), 2)
        by_req = {r["article_num_requested"]: r for r in refs}
        self.assertEqual(by_req[5]["resolved_kind"], "head")
        self.assertEqual(by_req[5]["resolved_article_idx"], 17)
        self.assertEqual(len(by_req[5]["ambiguous_candidates"]), 2)
        self.assertEqual(by_req[6]["resolved_kind"], "head")
        self.assertEqual(by_req[6]["resolved_article_idx"], 21)

        d1_num = json.loads(mcp_server.plan_get_articles("1", article_seqs=["5"], seq_mode="num"))
        self.assertIn("W_ARTICLE_NUM_AMBIGUOUS", _warning_codes(d1_num))
        self.assertEqual({a["kind"] for a in d1_num["articles"]}, {"article", "head"})
        triggered.add("W_ARTICLE_NUM_AMBIGUOUS")

        # 11) W_MARINE_LQ_DENOM
        mar = json.loads(mcp_server.sector_matrix_query(sector="marine_econ", limit=5))
        self.assertIn("W_MARINE_LQ_DENOM", _warning_codes(mar))
        self.assertTrue(mar["sector_profile"]["regionally_bounded"])
        triggered.add("W_MARINE_LQ_DENOM")

        self.assertEqual(len(triggered), 11)

    # ── 7. 3 Resources & 3 Prompts 端到端验证 ──

    def test_07_resources_and_prompts(self):
        raw_cat = mcp_server.resource_catalog()
        self.assertLessEqual(len(raw_cat), JSON_CHAR_BUDGET)
        cat = json.loads(raw_cat)
        self.assertEqual(len(cat["sectors_l1"]), 18)
        self.assertEqual(len(cat["macro_regions"]), 15)
        self.assertEqual(len(cat["event_topics"]), 9)
        self.assertEqual(len(cat["redlines"]), 11)

        raw_out2 = mcp_server.resource_doc_outline("2")
        self.assertLessEqual(len(raw_out2), JSON_CHAR_BUDGET)
        out2 = json.loads(raw_out2)
        self.assertTrue(out2["found"])
        self.assertEqual(out2["document"]["id"], 2)

        out62 = json.loads(mcp_server.resource_doc_outline("62"))
        self.assertFalse(out62["found"])

        for rc in ("GD", "广东", "NX", "XJ", "SN", "CN"):
            raw_dos = mcp_server.resource_region_dossier(rc)
            self.assertLessEqual(len(raw_dos), JSON_CHAR_BUDGET)
            dos = json.loads(raw_dos)
            self.assertTrue(dos["found"])

        p1 = mcp_server.tgp_sector_penetration_brief("ai_compute", "广东")
        p2 = mcp_server.tgp_province_compare("广东", "浙江", "nev_robotics")
        p3 = mcp_server.tgp_event_impact_assessment("扩大内需")
        self.assertIn("sector_matrix_query", p1)
        self.assertIn("tgp://region/", p2)
        self.assertIn("event_trace", p3)

    # ── 8. install.py 与 SKILL.md / README.md 契约一致性检验 ──

    def test_08_install_script_and_skill_alignment(self):
        # 1) print-json
        p_json = subprocess.run(
            [sys.executable, str(MCP_DIR / "install.py"), "--target", "print-json"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(p_json.returncode, 0, msg=p_json.stderr)
        cfg = json.loads(p_json.stdout)
        srv = cfg["mcpServers"]["thegreatplan"]
        self.assertTrue(srv["args"][0].endswith("mcp/server.py"))
        self.assertEqual(srv["env"]["TGP_DB_READONLY"], "true")

        # 2) codex
        p_codex = subprocess.run(
            [sys.executable, str(MCP_DIR / "install.py"), "--target", "codex"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(p_codex.returncode, 0, msg=p_codex.stderr)
        self.assertIn("[mcp_servers.thegreatplan]", p_codex.stdout)
        self.assertIn('TGP_DB_READONLY = "true"', p_codex.stdout)

        # 3) antigravity --dry-run
        p_agy = subprocess.run(
            [sys.executable, str(MCP_DIR / "install.py"), "--target", "antigravity", "--dry-run"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(p_agy.returncode, 0, msg=p_agy.stderr)
        agy = json.loads(p_agy.stdout)
        self.assertTrue(agy["dry_run"])
        self.assertEqual(agy["target"], "antigravity")
        joined_files = "\n".join(agy["files"])
        for f in ("plugin.json", "mcp_config.json", "skills/thegreatplan-research/SKILL.md"):
            self.assertIn(f, joined_files)

        # 4) SKILL.md frontmatter + 工具名/参数契约校验
        skill_txt = SKILL_PATH.read_text(encoding="utf-8")
        self.assertTrue(skill_txt.startswith("---\n"))
        fm_end = skill_txt.find("\n---\n", 4)
        self.assertGreater(fm_end, 4)
        fm = skill_txt[4:fm_end]
        self.assertIn("name: thegreatplan-research", fm)
        self.assertIn("description:", fm)
        for tool_name in EXPECTED_TOOLS:
            self.assertIn(tool_name, skill_txt)
        self.assertIn("parse_corpus.py", skill_txt)

        # 红队契约一致性：禁止 SKILL.md / README.md 出现与 server.py 不匹配的虚假参数或失效 view 名
        readme_txt = README_PATH.read_text(encoding="utf-8")
        for doc_name, txt in (("SKILL.md", skill_txt), ("README.md", readme_txt)):
            self.assertNotIn('scope="evolution"', txt, f"{doc_name} uses invalid param scope= instead of view=")
            self.assertNotIn("`decompose`", txt, f"{doc_name} uses invalid view `decompose` instead of `decomposition`")
            self.assertNotIn("`cycle_closure`", txt, f"{doc_name} uses invalid view `cycle_closure` instead of `closures`")
            self.assertNotIn("`trace_graph`", txt, f"{doc_name} uses non-existent view `trace_graph`")
            self.assertNotIn("`compare_provinces`", txt, f"{doc_name} documents non-existent mode `compare_provinces`")

    # ── 9. 真实 STDIO JSON-RPC 完整握手（零 stdout 污染、零 ResourceWarning）──

    def test_09_stdio_jsonrpc_full_handshake(self):
        server_script = str(MCP_DIR / "server.py")
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "tgp-redteam-test", "version": "0.1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "resources/list", "params": {}},
            {"jsonrpc": "2.0", "id": 4, "method": "resources/templates/list", "params": {}},
            {"jsonrpc": "2.0", "id": 5, "method": "prompts/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "event_trace",
                    "arguments": {"view": "loop_board"},
                },
            },
        ]
        proc = subprocess.Popen(
            [sys.executable, "-W", "default", server_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
        by_id: dict[int, Any] = {}
        raw_stdout_lines: list[str] = []
        stderr_text = ""
        try:
            proc.stdin.write(json.dumps(requests[0], ensure_ascii=False) + "\n")
            proc.stdin.flush()
            first_line = proc.stdout.readline()
            raw_stdout_lines.append(first_line)
            init_msg = json.loads(first_line)
            by_id[init_msg["id"]] = init_msg

            for req in requests[1:]:
                proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            proc.stdin.flush()

            deadline = time.time() + 15
            while len(by_id) < 6 and time.time() < deadline:
                line = proc.stdout.readline()
                if not line:
                    break
                if line.strip():
                    raw_stdout_lines.append(line)
                    msg = json.loads(line)
                    if "id" in msg:
                        by_id[msg["id"]] = msg
        finally:
            proc.stdin.close()
            stderr_text = proc.stderr.read()
            proc.stdout.close()
            proc.stderr.close()
            proc.wait(timeout=10)

        self.assertEqual(proc.returncode, 0, msg=f"stderr={stderr_text!r}")
        self.assertNotIn("ResourceWarning", stderr_text, msg=f"Unexpected ResourceWarning: {stderr_text}")
        self.assertEqual(stderr_text.strip(), "", msg=f"Unexpected stderr output: {stderr_text!r}")

        self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "TheGreatPlan")
        tool_names = {t["name"] for t in by_id[2]["result"]["tools"]}
        self.assertEqual(tool_names, EXPECTED_TOOLS)

        res_uris = {r["uri"] for r in by_id[3]["result"]["resources"]}
        tpl_uris = {r["uriTemplate"] for r in by_id[4]["result"]["resourceTemplates"]}
        self.assertEqual(res_uris, {"tgp://meta/catalog"})
        self.assertEqual(tpl_uris, {"tgp://doc/{doc_id}/outline", "tgp://region/{region_code}/dossier"})

        prompt_names = {p["name"] for p in by_id[5]["result"]["prompts"]}
        self.assertEqual(prompt_names, EXPECTED_PROMPTS)

        call_res = by_id[6]["result"]
        self.assertFalse(call_res.get("isError", False))
        lb_data = json.loads(call_res["content"][0]["text"])
        self.assertEqual(len(lb_data["rows"]), 9)
        self.assertEqual(lb_data["isolated_external_shock_count"], 1)

    # ── 10. 零本机绝对路径隐私扫描（源码 + .db + Tool/Resource 响应）──

    def test_10_zero_privacy_path_leaks(self):
        leaks: list[str] = []

        # 1) 扫描 mcp/ 全部文本源码、配置模板与文档
        for p in sorted(MCP_DIR.rglob("*")):
            if not p.is_file():
                continue
            if any(part in ("__pycache__", ".venv", "data") for part in p.parts):
                continue
            if p.suffix.lower() in (".pyc", ".db", ".sqlite", ".png", ".jpg"):
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            hits = _PRIVACY_RE.findall(txt)
            if hits:
                leaks.append(f"file:{p.relative_to(MCP_DIR)} -> {hits[:3]}")

        # 2) 扫描 SQLite .db 全部 12 张关系表文本列
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        try:
            for tbl in sorted(EXPECTED_REL_TABLES):
                cols = [r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()]
                for row in conn.execute(f"SELECT * FROM {tbl}"):
                    for col, val in zip(cols, row):
                        if isinstance(val, str) and _PRIVACY_RE.search(val):
                            leaks.append(f"db:{tbl}.{col} -> {_PRIVACY_RE.findall(val)[:2]}")
                            break
        finally:
            conn.close()

        # 3) 扫描全部 7 Tools + 3 Resources 实时响应
        responses = [
            ("plan_search", mcp_server.plan_search("新质生产力", limit=5)),
            ("plan_get_articles", mcp_server.plan_get_articles("2", limit=2, include_links=True, include_supplements=True)),
            ("sector_matrix_query", mcp_server.sector_matrix_query(sector="ai_compute", limit=10, include_quotes=True)),
            ("sector_drilldown", mcp_server.sector_drilldown(view="items", sector="ai_compute", limit=10)),
            ("indicator_query", mcp_server.indicator_query(view="coverage", limit=20)),
            ("macro_query", mcp_server.macro_query(indicators=["gdp_total"], regions=["CN", "GD"])),
            ("event_trace", mcp_server.event_trace(view="detail", event_id="evt-2025-4th-plenum")),
            ("resource_catalog", mcp_server.resource_catalog()),
            ("resource_doc_outline", mcp_server.resource_doc_outline("13")),
            ("resource_region_dossier", mcp_server.resource_region_dossier("GD")),
        ]
        for label, body in responses:
            hits = _PRIVACY_RE.findall(body)
            if hits:
                leaks.append(f"resp:{label} -> {hits[:3]}")

        self.assertEqual(leaks, [], f"Detected local absolute path privacy leaks: {leaks}")


if __name__ == "__main__":
    unittest.main()
