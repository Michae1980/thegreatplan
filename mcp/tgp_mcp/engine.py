"""TheGreatPlan 五年规划通本地只读查询引擎（纯标准库，SQLite FTS5，口径红线强注入）。

核心保障：
1. 默认 mode=ro 只读打开 SQLite，零写盘、零公网访问、零本机绝对路径泄露。
2. 所有返回体统一含顶层 `_warnings[]`（{code, severity, message, evidence_ref}）。
3. 全局 16,000 字符 JSON 硬熔断（超限自动截断尾部并标 truncated=True, next_offset）。
4. Deep Link 统一输出 URL 编码相对 query 串，仅在设置 TGP_SITE_BASE_URL 时拼接前缀。
5. 全面落实红队定稿的 10 条口径与隐私红线。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, urlencode

from .build_index import DEFAULT_DB_PATH
from .synonyms import (
    CODE_TO_ZH,
    normalize_cycle,
    normalize_level,
    normalize_query_tokens,
    normalize_region,
    normalize_sector,
    parse_article_seq,
    region_code_to_zh,
)

JSON_CHAR_BUDGET = 16000
_FIFTH_CENSUS_MACRO_IDS = {"gdp_total", "gdp_growth", "gdp_per_capita", "tertiary_share"}
_LOOP_STAGES = ("proposal", "policy", "funding", "data")


def _fts_quote(term: str) -> str:
    escaped = str(term).replace('"', '""')
    return f'"{escaped}"'


def _make_snippet(text: str, terms: List[str], max_len: int = 200) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(clean) <= max_len:
        return clean
    pos = -1
    low = clean.lower()
    for t in terms:
        if not t:
            continue
        p = low.find(t.lower())
        if p != -1:
            pos = p
            break
    if pos == -1:
        return clean[:max_len] + "…"
    start = max(0, pos - 50)
    end = min(len(clean), start + max_len)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{clean[start:end]}{suffix}"


def _json_len(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def _parse_str_list(val: Optional[str | List[str]]) -> List[str]:
    if not val:
        return []
    if isinstance(val, str):
        parts = [p.strip() for p in re.split(r"[,，;\s]+", val) if p.strip()]
        return parts
    return [str(x).strip() for x in val if str(x).strip()]


class WarningCollector:
    """去重收集引擎级结构化 `_warnings[]`。"""

    def __init__(self) -> None:
        self._items: List[Dict[str, str]] = []
        self._seen: set[Tuple[str, str]] = set()

    def add(self, code: str, severity: str, message: str, evidence_ref: str = "") -> None:
        key = (code, evidence_ref)
        if key in self._seen:
            return
        self._seen.add(key)
        self._items.append(
            {
                "code": code,
                "severity": severity,
                "message": message,
                "evidence_ref": evidence_ref,
            }
        )

    def to_list(self) -> List[Dict[str, str]]:
        return list(self._items)


class TheGreatPlanEngine:
    """面向 MCP Server 的只读 TheGreatPlan 查询引擎。"""

    def __init__(
        self,
        db_path: Path | None = None,
        readonly: bool = True,
        site_base_url: str | None = None,
    ) -> None:
        self.db_path = Path(db_path or DEFAULT_DB_PATH).resolve()
        self.readonly = readonly
        self.site_base_url = (
            site_base_url if site_base_url is not None else os.environ.get("TGP_SITE_BASE_URL", "")
        ).strip().rstrip("/")
        if not self.db_path.is_file():
            raise FileNotFoundError(f"TheGreatPlan MCP 索引库不存在: {self.db_path.name}")
        self._meta_cache: Dict[str, Any] = {}
        self._load_meta_cache()

    def _connect(self) -> sqlite3.Connection:
        if self.readonly:
            uri = f"file:{quote(str(self.db_path))}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        else:
            conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _open_conn(self):
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    def _load_meta_cache(self) -> None:
        with self._open_conn() as conn:
            for row in conn.execute("SELECT key, value FROM meta").fetchall():
                try:
                    self._meta_cache[str(row["key"])] = json.loads(row["value"])
                except json.JSONDecodeError:
                    self._meta_cache[str(row["key"])] = row["value"]

    def _meta(self, key: str, default: Any = None) -> Any:
        return self._meta_cache.get(key, default)

    def _deep_link(self, params: Dict[str, Any]) -> str:
        clean = [(k, str(v)) for k, v in params.items() if v is not None and str(v) != ""]
        qs = f"?{urlencode(clean)}" if clean else ""
        if self.site_base_url:
            return f"{self.site_base_url}/{qs}" if not self.site_base_url.endswith(".html") else f"{self.site_base_url}{qs}"
        return qs

    # ── 全局 16,000 字符 JSON 硬熔断 ──

    def _finalize(
        self,
        payload: Dict[str, Any],
        warnings: WarningCollector,
        *,
        list_key: Optional[str] = None,
        base_offset: int = 0,
        budget: int = JSON_CHAR_BUDGET,
    ) -> Dict[str, Any]:
        payload["_warnings"] = warnings.to_list()
        if _json_len(payload) <= budget:
            return payload

        payload["truncated"] = True
        # 1. 优先从主列表尾部截断并给出精确 next_offset
        candidate_keys = [list_key] if list_key else [
            "results", "articles", "rows", "items", "records",
            "events", "evolution", "series", "comparisons",
            "closures", "coverage", "decompositions", "briefs", "outline",
        ]
        for key in candidate_keys:
            if key and isinstance(payload.get(key), list) and len(payload[key]) > 1:
                items = payload[key]
                while len(items) > 1 and _json_len(payload) > budget:
                    items.pop()
                payload["next_offset"] = base_offset + len(items)
                if "returned" in payload:
                    payload["returned"] = len(items)
                if _json_len(payload) <= budget:
                    return payload

        # 2. 次级兜底：精简附带大字段（outline/quote/text/content/sector_diffs）
        if isinstance(payload.get("outline"), list) and len(payload["outline"]) > 10:
            payload["outline_truncated"] = True
            while len(payload["outline"]) > 10 and _json_len(payload) > budget:
                payload["outline"].pop()
            if _json_len(payload) <= budget:
                return payload

        for key in candidate_keys:
            if key and isinstance(payload.get(key), list):
                for entry in payload[key]:
                    if not isinstance(entry, dict):
                        continue
                    for txt_field in ("content", "text", "quote", "summary", "preamble"):
                        if isinstance(entry.get(txt_field), str) and len(entry[txt_field]) > 400:
                            entry[txt_field] = entry[txt_field][:400] + "…[已按16KB上限截断]"
                            if _json_len(payload) <= budget:
                                return payload

        # 3. 终极兜底：如果仍超预算，收缩单条长文本或保留最小元素直至满足 <= budget
        for key in candidate_keys:
            if key and isinstance(payload.get(key), list):
                items = payload[key]
                while items and _json_len(payload) > budget:
                    if len(items) > 1:
                        items.pop()
                        payload["next_offset"] = base_offset + len(items)
                    else:
                        first = items[0]
                        if isinstance(first, dict):
                            shrunk = False
                            for k, v in list(first.items()):
                                if isinstance(v, str) and len(v) > 160:
                                    first[k] = v[: max(80, len(v) // 2)] + "…"
                                    shrunk = True
                                    break
                                if isinstance(v, list) and len(v) > 3:
                                    first[k] = v[: max(1, len(v) // 2)]
                                    shrunk = True
                                    break
                            if not shrunk:
                                items.pop()
                        else:
                            items.pop()
                if _json_len(payload) <= budget:
                    return payload

        return payload

    # ── 口径红线注入助手 ──

    def _warn_doc_caveats(self, doc_row: sqlite3.Row | Dict[str, Any], warnings: WarningCollector) -> None:
        did = int(doc_row["id"])
        if did == 13:
            warnings.add(
                "W_DOC13_STALE_PENDING_OCR",
                "warning",
                "doc_id=13（数字广东十五五规划）在原始 indicators.coverage_notes 中仍陈旧标为 pending_ocr，"
                "编译期已校订为 ocr_done_indicators_pending：17 页 PDF（12 章）全文已完成 OCR 可检索，但量化指标尚未抽取（0 条）。",
                "doc:13",
            )
        if did == 228:
            warnings.add(
                "W_XJ_COMMUNIQUE_ONLY",
                "warning",
                "doc_id=228（新疆十五五建议）系全会公报要点（15 段/2,990 字），非完整建议全文，字数与覆盖度不可与全本省份直接横向比较。",
                "doc:228",
            )
        if int(doc_row["is_abridged"] or 0) == 1:
            reason = str(doc_row["abridged_reason"] or "")
            note = str(doc_row["source_note"] or "")
            warnings.add(
                "W_ABRIDGED_SOURCE",
                "info",
                f"doc_id={did}（{doc_row['display_title'] or doc_row['title']}）来源存在删减/公报/OCR/缺指标表边界（{reason}）：{note[:120]}",
                f"doc:{did}",
            )

    def _warn_region_caveats(
        self,
        region_code: str,
        warnings: WarningCollector,
        *,
        check_nx: bool = True,
        check_xj_evolution: bool = False,
        check_sn_special: bool = False,
    ) -> None:
        if check_nx and region_code == "NX":
            warnings.add(
                "W_NX_FISCAL_NULL",
                "warning",
                "宁夏 2025 年一般公共预算支出全区口径决算尚未公开，fiscal_exp_2025_yi 强保持 null（状态：待核实），严禁估算或以本级数替代。",
                "region:NX",
            )
        if check_xj_evolution and region_code == "XJ":
            warnings.add(
                "W_XJ_COMMUNIQUE_ONLY",
                "warning",
                "新疆《建议》（doc_id=228）仅为 15 段全会公报要点（advice_completeness=communique_summary），"
                "其纲要扩写倍数（17.52×）与新增行业数不可与全本建议省份直接等权排名。",
                "region:XJ/doc:228",
            )
        if check_sn_special and region_code == "SN":
            warnings.add(
                "W_SN_NO_PROVINCIAL_SPECIAL",
                "warning",
                "十五五省级专项规划公开全本覆盖 30/31 省区（44 篇），陕西官方仅公开纲要与通稿，无公开省级专项全本，严禁以二手摘要冒充全文。",
                "region:SN",
            )

    def _warn_marine_econ(self, warnings: WarningCollector) -> None:
        warnings.add(
            "W_MARINE_LQ_DENOM",
            "info",
            "海洋经济与涉海产业（marine_econ, regionally_bounded=true）属地域受限行业，其政策区位商 policy_lq 分母采用非零涉海省份中位数保护，而非 31 省全样本均值。",
            "sector:marine_econ",
        )

    def _doc_summary_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        did = int(row["id"])
        return {
            "id": did,
            "cycle": row["cycle"],
            "cycle_label": row["cycle_label"],
            "level": row["level"],
            "region_code": row["region_code"],
            "region_name": row["region_name"],
            "department": row["department"],
            "title": row["title"],
            "display_title": row["display_title"],
            "doc_no": row["doc_no"],
            "issuer": row["issuer"],
            # 严格分列 plans 三日期，绝无虚构 pass_date
            "release_date": row["release_date"],
            "sign_date": row["sign_date"],
            "publish": row["publish"],
            "article_count": int(row["article_count"] or 0),
            "char_count": int(row["char_count"] or 0),
            "is_abridged": bool(row["is_abridged"]),
            "abridged_reason": row["abridged_reason"] or "",
            "indicator_coverage_status": row["indicator_coverage_status"] or "",
            "deep_link": self._deep_link({"doc": did}),
        }

    def _resolve_doc_row(self, conn: sqlite3.Connection, doc_ref: int | str) -> Optional[sqlite3.Row]:
        s = str(doc_ref or "").strip()
        if not s:
            return None
        if s.isdigit():
            return conn.execute("SELECT * FROM documents WHERE id = ?", (int(s),)).fetchone()
        # 精确文号或标题匹配
        row = conn.execute(
            "SELECT * FROM documents WHERE doc_no = ? OR title = ? OR display_title = ? LIMIT 1",
            (s, s, s),
        ).fetchone()
        if row:
            return row
        like_s = f"%{s}%"
        return conn.execute(
            "SELECT * FROM documents WHERE title LIKE ? OR display_title LIKE ? OR doc_no LIKE ? ORDER BY id ASC LIMIT 1",
            (like_s, like_s, like_s),
        ).fetchone()

    def _resolve_event_plan_ref(
        self, conn: sqlite3.Connection, doc_id: int, article_seq: int, warnings: WarningCollector
    ) -> Dict[str, Any]:
        """按红队定稿规则解析 events.plan_refs（按 article_num 匹配；遇重号优先 kind='head' 并列候选 + 注入 W_ARTICLE_NUM_AMBIGUOUS）。"""
        doc_row = conn.execute("SELECT id, title, display_title FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if not doc_row:
            return {
                "doc_id": doc_id,
                "article_num_requested": article_seq,
                "found": False,
                "deep_link": self._deep_link({"doc": doc_id}),
            }
        matches = conn.execute(
            "SELECT article_idx, article_num, kind, no, title FROM articles WHERE doc_id = ? AND article_num = ? ORDER BY article_idx ASC",
            (doc_id, article_seq),
        ).fetchall()
        if not matches:
            # 兜底按 article_idx（覆盖 num=None 历史文档）
            fallback = conn.execute(
                "SELECT article_idx, article_num, kind, no, title FROM articles WHERE doc_id = ? AND article_idx = ?",
                (doc_id, article_seq),
            ).fetchone()
            if fallback:
                matches = [fallback]

        if not matches:
            return {
                "doc_id": doc_id,
                "doc_title": doc_row["display_title"] or doc_row["title"],
                "article_num_requested": article_seq,
                "found": False,
                "deep_link": self._deep_link({"doc": doc_id}),
            }

        chosen = matches[0]
        ambiguous_candidates = []
        if len(matches) > 1:
            heads = [m for m in matches if m["kind"] == "head"]
            chosen = heads[0] if heads else matches[0]
            ambiguous_candidates = [
                {
                    "article_idx": int(m["article_idx"]),
                    "article_num": m["article_num"],
                    "kind": m["kind"],
                    "no": m["no"],
                    "title": m["title"],
                    "deep_link": self._deep_link({"doc": doc_id, "seq": int(m["article_idx"])}),
                }
                for m in matches
            ]
            warnings.add(
                "W_ARTICLE_NUM_AMBIGUOUS",
                "warning",
                f"doc_id={doc_id} 中 article_num={article_seq} 命中 {len(matches)} 条重号（如 kind='head' 大标题与 kind='article' 条款共用编号），"
                f"已优先解析为 kind='{chosen['kind']}' (article_idx={chosen['article_idx']}) 并附全部候选供核验。",
                f"doc:{doc_id}#num:{article_seq}",
            )

        res: Dict[str, Any] = {
            "doc_id": doc_id,
            "doc_title": doc_row["display_title"] or doc_row["title"],
            "article_num_requested": article_seq,
            "resolved_article_idx": int(chosen["article_idx"]),
            "resolved_kind": chosen["kind"],
            "resolved_no": chosen["no"],
            "resolved_title": chosen["title"],
            "deep_link": self._deep_link({"doc": doc_id, "seq": int(chosen["article_idx"])}),
        }
        if ambiguous_candidates:
            res["ambiguous_candidates"] = ambiguous_candidates
        return res

    # ═══════════════════════════════════════════════════════════════════════
    # Tool 1: plan_search
    # ═══════════════════════════════════════════════════════════════════════

    def plan_search(
        self,
        query: str = "",
        cycle: str = "",
        level: str = "",
        region: str = "",
        department: str = "",
        scope: str = "all",
        limit: int = 10,
        offset: int = 0,
    ) -> Dict[str, Any]:
        warnings = WarningCollector()
        limit = max(1, min(int(limit or 10), 25))
        offset = max(0, int(offset or 0))

        norm_cycle = normalize_cycle(cycle) if cycle else ""
        norm_level = normalize_level(level) if level else ""
        norm_region = normalize_region(region) if region else ""

        if norm_region:
            self._warn_region_caveats(
                norm_region,
                warnings,
                check_nx=True,
                check_xj_evolution=(norm_level in ("", "provincial_advice")),
                check_sn_special=(norm_level == "provincial_special"),
            )

        where_parts: List[str] = []
        base_params: List[Any] = []
        if norm_cycle:
            where_parts.append("d.cycle = ?")
            base_params.append(norm_cycle)
        if norm_level:
            where_parts.append("d.level = ?")
            base_params.append(norm_level)
        if norm_region:
            where_parts.append("d.region_code = ?")
            base_params.append(norm_region)
        if department:
            where_parts.append("(d.department = ? OR d.dept_detail LIKE ?)")
            base_params.extend([department.strip(), f"%{department.strip()}%"])
        filter_sql = (" AND " + " AND ".join(where_parts)) if where_parts else ""

        q_clean = str(query or "").strip()
        with self._open_conn() as conn:
            if not q_clean:
                # 纯筛选浏览模式
                total = int(
                    conn.execute(f"SELECT COUNT(*) FROM documents d WHERE 1=1{filter_sql}", base_params).fetchone()[0]
                )
                rows = conn.execute(
                    f"""
                    SELECT d.* FROM documents d
                    WHERE 1=1{filter_sql}
                    ORDER BY CASE d.cycle WHEN '15th' THEN 1 WHEN '14th' THEN 2 WHEN '13th' THEN 3 ELSE 9 END,
                             d.id ASC
                    LIMIT ? OFFSET ?
                    """,
                    base_params + [limit, offset],
                ).fetchall()
                results = []
                for r in rows:
                    self._warn_doc_caveats(r, warnings)
                    item = self._doc_summary_dict(r)
                    item["summary"] = (r["summary"] or "")[:200]
                    results.append(item)
                return self._finalize(
                    {
                        "query": "",
                        "filters": {
                            "cycle": norm_cycle or None,
                            "level": norm_level or None,
                            "region_code": norm_region or None,
                            "department": department or None,
                        },
                        "total_matched_docs": total,
                        "returned": len(results),
                        "offset": offset,
                        "results": results,
                        "deep_link": self._deep_link({"mode": "workspace", "topic": norm_cycle or "15th"}),
                    },
                    warnings,
                    list_key="results",
                    base_offset=offset,
                )

            # 带关键词的全文 + 目录检索
            groups = normalize_query_tokens(q_clean)
            flat_terms = [t for g in groups for t in g]
            doc_scores: Dict[int, float] = {}
            doc_hits: Dict[int, List[Tuple[int, Optional[int], Optional[str], str, str, str]]] = {}

            for grp_idx, variants in enumerate(groups):
                grp_scores: Dict[int, float] = {}
                grp_hits: Dict[int, List[Tuple[int, Optional[int], Optional[str], str, str, str]]] = {}

                # 1. 文档元数据匹配
                meta_or = []
                meta_params: List[Any] = []
                for v in variants:
                    lv = f"%{v}%"
                    meta_or.append("(d.title LIKE ? OR d.display_title LIKE ? OR d.doc_no LIKE ? OR d.summary LIKE ?)")
                    meta_params.extend([lv, lv, lv, lv])
                if meta_or:
                    for row in conn.execute(
                        f"SELECT d.id, d.title, d.display_title, d.doc_no FROM documents d WHERE ({' OR '.join(meta_or)}){filter_sql}",
                        meta_params + base_params,
                    ).fetchall():
                        did = int(row["id"])
                        tl = f"{row['title']} {row['display_title']}".lower()
                        dn = str(row["doc_no"] or "").lower()
                        sc = 35.0
                        for idx_v, v in enumerate(variants):
                            vl = v.lower()
                            decay = 1.0 if idx_v == 0 else 0.85
                            if vl == dn or vl == tl:
                                sc = max(sc, 120.0 * decay)
                            elif vl in dn:
                                sc = max(sc, 90.0 * decay)
                            elif vl in tl:
                                sc = max(sc, 70.0 * decay)
                        grp_scores[did] = max(grp_scores.get(did, 0.0), sc)

                # 2. 正文检索（scope != 'catalog'）：长度 >= 3 走 External-Content FTS5 trigram，<3 走 LIKE
                if scope != "catalog":
                    fts_terms = [v for v in variants if len(v) >= 3]
                    short_terms = [v for v in variants if 0 < len(v) < 3]
                    if fts_terms:
                        match_expr = " OR ".join(_fts_quote(v) for v in fts_terms)
                        sql_fts = (
                            f"SELECT a.doc_id, a.article_idx, a.article_num, a.kind, a.no, a.title, a.text "
                            f"FROM articles_fts f "
                            f"JOIN articles a ON a.id = f.rowid "
                            f"JOIN documents d ON d.id = a.doc_id "
                            f"WHERE articles_fts MATCH ?{filter_sql} "
                            f"LIMIT 400"
                        )
                        try:
                            f_rows = conn.execute(sql_fts, [match_expr] + base_params).fetchall()
                        except sqlite3.OperationalError:
                            f_rows = []
                        for row in f_rows:
                            did = int(row["doc_id"])
                            grp_scores[did] = grp_scores.get(did, 0.0) + 6.0
                            grp_hits.setdefault(did, []).append(
                                (int(row["article_idx"]), row["article_num"], row["kind"], str(row["no"] or ""), str(row["title"] or ""), str(row["text"] or ""))
                            )
                    if short_terms:
                        like_or = []
                        like_params: List[Any] = []
                        for v in short_terms:
                            lv = f"%{v}%"
                            like_or.append("(a.title LIKE ? OR a.text LIKE ?)")
                            like_params.extend([lv, lv])
                        sql_like = (
                            f"SELECT a.doc_id, a.article_idx, a.article_num, a.kind, a.no, a.title, a.text "
                            f"FROM articles a JOIN documents d ON d.id = a.doc_id "
                            f"WHERE ({' OR '.join(like_or)}){filter_sql} LIMIT 400"
                        )
                        for row in conn.execute(sql_like, like_params + base_params).fetchall():
                            did = int(row["doc_id"])
                            grp_scores[did] = grp_scores.get(did, 0.0) + 5.0
                            grp_hits.setdefault(did, []).append(
                                (int(row["article_idx"]), row["article_num"], row["kind"], str(row["no"] or ""), str(row["title"] or ""), str(row["text"] or ""))
                            )

                if grp_idx == 0:
                    doc_scores = grp_scores
                    doc_hits = grp_hits
                else:
                    # AND 语义：仅保留同时命中前面词组和当前词组的文档
                    common_ids = set(doc_scores.keys()) & set(grp_scores.keys())
                    doc_scores = {did: doc_scores[did] + grp_scores[did] for did in common_ids}
                    doc_hits = {did: (doc_hits.get(did, []) + grp_hits.get(did, [])) for did in common_ids}

            # 按得分 + 十五五优先排序
            ranked_ids = sorted(doc_scores.keys(), key=lambda did: (-doc_scores[did], did))
            total_matched = len(ranked_ids)
            page_ids = ranked_ids[offset : offset + limit]

            results: List[Dict[str, Any]] = []
            if page_ids:
                placeholders = ",".join(["?"] * len(page_ids))
                d_map = {
                    int(r["id"]): r
                    for r in conn.execute(f"SELECT * FROM documents WHERE id IN ({placeholders})", page_ids).fetchall()
                }
                for did in page_ids:
                    r = d_map.get(did)
                    if not r:
                        continue
                    self._warn_doc_caveats(r, warnings)
                    item = self._doc_summary_dict(r)
                    item["score"] = round(doc_scores[did], 1)
                    # 去重取前 3 条命中章条摘要
                    seen_aidx = set()
                    art_previews = []
                    for a_idx, a_num, a_kind, a_no, a_title, a_text in doc_hits.get(did, []):
                        if a_idx in seen_aidx:
                            continue
                        seen_aidx.add(a_idx)
                        art_previews.append(
                            {
                                "article_idx": a_idx,
                                "article_num": a_num,
                                "kind": a_kind,
                                "no": a_no,
                                "title": a_title,
                                "snippet": _make_snippet(a_text, flat_terms, max_len=180),
                                "deep_link": self._deep_link({"doc": did, "seq": a_idx}),
                            }
                        )
                        if len(art_previews) >= 3:
                            break
                    item["matched_articles"] = art_previews
                    results.append(item)

            # 轻量目录联动（仅当 scope == 'catalog' 或需要补充非规划实体命中数时）
            catalog_summary: Dict[str, int] = {}
            if scope in ("all", "catalog"):
                fts_q = [v for v in groups[0] if len(v) >= 3]
                if fts_q:
                    try:
                        c_rows = conn.execute(
                            "SELECT entity_type, COUNT(*) AS cnt FROM catalog_fts WHERE catalog_fts MATCH ? GROUP BY entity_type",
                            (" OR ".join(_fts_quote(v) for v in fts_q),),
                        ).fetchall()
                        catalog_summary = {str(r["entity_type"]): int(r["cnt"]) for r in c_rows}
                    except sqlite3.OperationalError:
                        catalog_summary = {}

            return self._finalize(
                {
                    "query": q_clean,
                    "expanded_groups": groups,
                    "filters": {
                        "cycle": norm_cycle or None,
                        "level": norm_level or None,
                        "region_code": norm_region or None,
                        "department": department or None,
                    },
                    "total_matched_docs": total_matched,
                    "returned": len(results),
                    "offset": offset,
                    "results": results,
                    "catalog_hits_by_type": catalog_summary,
                    "deep_link": self._deep_link({"mode": "workspace", "q": q_clean, "topic": norm_cycle or "15th"}),
                },
                warnings,
                list_key="results",
                base_offset=offset,
            )

    # ═══════════════════════════════════════════════════════════════════════
    # Tool 2: plan_get_articles
    # ═══════════════════════════════════════════════════════════════════════

    def plan_get_articles(
        self,
        doc_ref: int | str,
        article_seqs: Optional[List[int | str]] = None,
        seq_mode: str = "idx",
        offset: int = 0,
        limit: int = 4,
        char_offset: int = 0,
        max_chars: int = 1800,
        include_outline: bool = True,
        include_links: bool = False,
        include_supplements: bool = False,
    ) -> Dict[str, Any]:
        warnings = WarningCollector()
        seq_mode = "num" if str(seq_mode or "idx").strip().lower() == "num" else "idx"
        limit = max(1, min(int(limit or 4), 8))  # 硬顶 8
        offset = max(0, int(offset or 0))
        char_offset = max(0, int(char_offset or 0))

        parsed_seqs: List[int] = []
        if article_seqs:
            for raw_s in article_seqs:
                val = parse_article_seq(raw_s)
                if val is not None:
                    parsed_seqs.append(val)

        # 单条精读开放至 6,000 字，其余默认上限 1,800 字
        single_mode = len(parsed_seqs) == 1 or limit == 1
        char_cap = 6000 if single_mode else 1800
        eff_max_chars = max(200, min(int(max_chars or 1800), char_cap))

        with self._open_conn() as conn:
            doc_row = self._resolve_doc_row(conn, doc_ref)
            if not doc_row:
                req_id = int(doc_ref) if str(doc_ref).strip().isdigit() else None
                msg = (
                    f"未找到文档 doc_ref={doc_ref}。"
                    + ("（注：plans.json id 1..258 实测缺 id=62，共 257 篇，属正常空号。）" if req_id == 62 else "")
                )
                return self._finalize(
                    {
                        "found": False,
                        "error": "not_found",
                        "doc_ref": str(doc_ref),
                        "message": msg,
                    },
                    warnings,
                )

            did = int(doc_row["id"])
            self._warn_doc_caveats(doc_row, warnings)
            self._warn_region_caveats(doc_row["region_code"], warnings, check_nx=True)

            # 读取目标章条
            if parsed_seqs:
                art_rows: List[sqlite3.Row] = []
                if seq_mode == "idx":
                    placeholders = ",".join(["?"] * len(parsed_seqs))
                    art_rows = conn.execute(
                        f"SELECT * FROM articles WHERE doc_id = ? AND article_idx IN ({placeholders}) ORDER BY article_idx ASC LIMIT 8",
                        [did] + parsed_seqs,
                    ).fetchall()
                else:
                    # seq_mode == "num"：命中多条时全部返回并显标 kind + 注入 W_ARTICLE_NUM_AMBIGUOUS
                    seen_ids = set()
                    for num_val in parsed_seqs:
                        matched = conn.execute(
                            "SELECT * FROM articles WHERE doc_id = ? AND article_num = ? ORDER BY article_idx ASC",
                            (did, num_val),
                        ).fetchall()
                        if len(matched) > 1:
                            warnings.add(
                                "W_ARTICLE_NUM_AMBIGUOUS",
                                "warning",
                                f"doc_id={did} 按 article_num={num_val} 命中 {len(matched)} 条（含不同 kind），已全部返回并显标 kind 与 article_idx。",
                                f"doc:{did}#num:{num_val}",
                            )
                        for m in matched:
                            if int(m["article_idx"]) not in seen_ids:
                                seen_ids.add(int(m["article_idx"]))
                                art_rows.append(m)
                    art_rows = art_rows[:8]
            else:
                art_rows = conn.execute(
                    "SELECT * FROM articles WHERE doc_id = ? ORDER BY article_idx ASC LIMIT ? OFFSET ?",
                    (did, limit, offset),
                ).fetchall()

            articles_out: List[Dict[str, Any]] = []
            for a in art_rows:
                full_text = str(a["text"] or "")
                total_len = len(full_text)
                if single_mode and len(art_rows) == 1:
                    chunk = full_text[char_offset : char_offset + eff_max_chars]
                    has_more = (char_offset + len(chunk)) < total_len
                    art_item: Dict[str, Any] = {
                        "article_idx": int(a["article_idx"]),
                        "article_num": a["article_num"],
                        "kind": a["kind"],
                        "no": a["no"],
                        "title": a["title"],
                        "group": a["grp"],
                        "path": json.loads(a["path_json"] or "[]"),
                        "char_count": total_len,
                        "char_offset": char_offset,
                        "text": chunk,
                        "has_more_chars": has_more,
                        "next_char_offset": (char_offset + len(chunk)) if has_more else None,
                        "deep_link": self._deep_link({"doc": did, "seq": int(a["article_idx"])}),
                    }
                else:
                    chunk = full_text[:eff_max_chars]
                    has_more = len(chunk) < total_len
                    art_item = {
                        "article_idx": int(a["article_idx"]),
                        "article_num": a["article_num"],
                        "kind": a["kind"],
                        "no": a["no"],
                        "title": a["title"],
                        "group": a["grp"],
                        "char_count": total_len,
                        "text": chunk + ("…" if has_more else ""),
                        "truncated_article": has_more,
                        "deep_link": self._deep_link({"doc": did, "seq": int(a["article_idx"])}),
                    }
                articles_out.append(art_item)

            doc_meta = self._doc_summary_dict(doc_row)
            doc_meta["source_name"] = doc_row["source_name"]
            doc_meta["source_url"] = doc_row["source_url"]
            doc_meta["source_note"] = doc_row["source_note"]
            doc_meta["date_sources"] = json.loads(doc_row["date_sources_json"] or "{}")

            payload: Dict[str, Any] = {
                "found": True,
                "seq_mode": seq_mode,
                "document": doc_meta,
                "returned": len(articles_out),
                "offset": offset,
                "articles": articles_out,
            }

            if include_outline:
                out_rows = conn.execute(
                    "SELECT article_idx, article_num, kind, no, title, char_count FROM articles WHERE doc_id = ? ORDER BY article_idx ASC LIMIT 40",
                    (did,),
                ).fetchall()
                payload["outline"] = [
                    {
                        "article_idx": int(o["article_idx"]),
                        "article_num": o["article_num"],
                        "kind": o["kind"],
                        "no": o["no"],
                        "title": o["title"],
                        "char_count": int(o["char_count"] or 0),
                    }
                    for o in out_rows
                ]
                if int(doc_row["article_count"] or 0) > 40:
                    payload["outline_note"] = f"共 {doc_row['article_count']} 章条，仅展示前 40 条目录，完整目录请读 Resource tgp://doc/{did}/outline"

            if include_links:
                out_links = conn.execute(
                    """
                    SELECT l.rel_kind, l.tier, l.score, l.pair_count, d.id, d.display_title, d.cycle, d.level, d.region_code
                    FROM doc_links l JOIN documents d ON d.id = l.to_doc_id
                    WHERE l.from_doc_id = ? ORDER BY l.score DESC LIMIT 15
                    """,
                    (did,),
                ).fetchall()
                in_links = conn.execute(
                    """
                    SELECT l.rel_kind, l.tier, l.score, l.pair_count, d.id, d.display_title, d.cycle, d.level, d.region_code
                    FROM doc_links l JOIN documents d ON d.id = l.from_doc_id
                    WHERE l.to_doc_id = ? ORDER BY l.score DESC LIMIT 15
                    """,
                    (did,),
                ).fetchall()
                payload["links"] = {
                    "counterparts": json.loads(doc_row["counterparts_json"] or "[]"),
                    "outgoing": [dict(x) for x in out_links],
                    "incoming": [dict(x) for x in in_links],
                }

            if include_supplements:
                payload["supplements"] = json.loads(doc_row["supplements_json"] or "[]")

            return self._finalize(payload, warnings, list_key="articles", base_offset=offset)

    # ═══════════════════════════════════════════════════════════════════════
    # Tool 3: sector_matrix_query
    # ═══════════════════════════════════════════════════════════════════════

    def sector_matrix_query(
        self,
        sector: str = "",
        regions: Optional[str | List[str]] = None,
        priority_tiers: Optional[str | List[str]] = None,
        capacity_tiers: Optional[str | List[str]] = None,
        min_lq: Optional[float] = None,
        sort_by: str = "fiscal_weighted_score",
        include_quotes: bool = False,
        include_non_industry: bool = False,
        limit: int = 31,
        offset: int = 0,
    ) -> Dict[str, Any]:
        warnings = WarningCollector()
        limit = max(1, min(int(limit or 31), 60))
        offset = max(0, int(offset or 0))

        norm_sec = normalize_sector(sector) if sector else ""
        if sector and not norm_sec:
            return self._finalize(
                {
                    "found": False,
                    "error": "unknown_sector",
                    "input_sector": sector,
                    "valid_sectors": [
                        {"id": t["id"], "code": t["code"], "name": t["name"]}
                        for t in (self._meta("sector_taxonomy", {}) or {}).get("taxonomy", [])
                    ],
                },
                warnings,
            )

        reg_list_raw = _parse_str_list(regions)
        reg_codes: List[str] = []
        for r in reg_list_raw:
            rc = normalize_region(r)
            if rc and rc != "CN":
                reg_codes.append(rc)

        p_tiers = [x.upper() for x in _parse_str_list(priority_tiers)]
        c_tiers = [x.upper() for x in _parse_str_list(capacity_tiers)]

        where_parts: List[str] = []
        params: List[Any] = []
        if norm_sec:
            where_parts.append("m.sector_id = ?")
            params.append(norm_sec)
        if reg_codes:
            where_parts.append(f"m.region_code IN ({','.join(['?'] * len(reg_codes))})")
            params.extend(reg_codes)
        if p_tiers:
            where_parts.append(f"m.priority_tier IN ({','.join(['?'] * len(p_tiers))})")
            params.extend(p_tiers)
        if c_tiers:
            where_parts.append(f"m.capacity_tier IN ({','.join(['?'] * len(c_tiers))})")
            params.extend(c_tiers)
        if min_lq is not None:
            where_parts.append("m.policy_lq >= ?")
            params.append(float(min_lq))

        where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
        order_map = {
            "fiscal_weighted_score": "m.fiscal_weighted_score DESC, m.policy_lq DESC",
            "policy_lq": "m.policy_lq DESC, m.fiscal_weighted_score DESC",
            "budget_share": "m.budget_share DESC, m.policy_lq DESC",
            "priority_rank": "m.priority_rank ASC, m.fiscal_weighted_score DESC",
            "raw_attention": "m.raw_attention DESC",
        }
        order_sql = order_map.get(sort_by, order_map["fiscal_weighted_score"])

        with self._open_conn() as conn:
            total = int(
                conn.execute(f"SELECT COUNT(*) FROM province_sector_matrix m {where_sql}", params).fetchone()[0]
            )
            q_rows = conn.execute(
                f"""
                SELECT m.*, r.gdp_2025_yi, r.fiscal_rev_2025_yi, r.fiscal_exp_2025_yi,
                       r.fiscal_exp_status, r.macro_region
                FROM province_sector_matrix m
                LEFT JOIN regions r ON r.region_code = m.region_code
                {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                params + [limit, offset],
            ).fetchall()

            rows_out: List[Dict[str, Any]] = []
            seen_marine = False
            for r in q_rows:
                rc = str(r["region_code"])
                self._warn_region_caveats(rc, warnings, check_nx=True)
                if r["sector_id"] == "marine_econ":
                    seen_marine = True
                er = json.loads(r["evidence_richness_json"] or "{}")
                ne = json.loads(r["national_emphasis_json"] or "{}")
                item: Dict[str, Any] = {
                    "region_code": rc,
                    "region_name": r["region_name"],
                    "macro_region": r["macro_region"],
                    "sector_id": r["sector_id"],
                    "sector_code": r["sector_code"],
                    "sector_name": r["sector_name"],
                    "priority_tier": r["priority_tier"],
                    "priority_rank": r["priority_rank"],
                    "budget_share": r["budget_share"],
                    "policy_lq": r["policy_lq"],
                    "lq_badge": r["lq_badge"],
                    "capacity_tier": r["capacity_tier"],
                    "capacity_index": r["capacity_index"],
                    "fiscal_weighted_score": r["fiscal_weighted_score"],
                    "gdp_2025_yi": r["gdp_2025_yi"],
                    "fiscal_rev_2025_yi": r["fiscal_rev_2025_yi"],
                    "fiscal_exp_2025_yi": r["fiscal_exp_2025_yi"],  # 宁夏严保 None
                    "fiscal_exp_status": r["fiscal_exp_status"],
                    "ln_highest_layer": r["ln_highest_layer"],
                    "has_national_emphasis": bool(ne.get("has_emphasis")),
                    "evidence_richness_badge": er.get("badge", ""),
                    "prov_special_count": len(er.get("prov_special_ids") or []),
                    "l2_tags": json.loads(r["l2_tags_json"] or "[]"),
                    "doc_id": int(r["doc_id"]),
                    "article_idx": r["article_idx"],
                    "deep_link": self._deep_link({"doc": int(r["doc_id"]), "seq": r["article_idx"]}),
                }
                if r["sector_id"] == "marine_econ":
                    item["regionally_bounded"] = True
                if include_quotes:
                    item["quote"] = str(r["quote"] or "")[:300]
                    item["article_no"] = r["article_no"]
                    item["article_title"] = r["article_title"]
                rows_out.append(item)

            if seen_marine or norm_sec == "marine_econ":
                self._warn_marine_econ(warnings)

            sec_tax = self._meta("sector_taxonomy", {}) or {}
            payload: Dict[str, Any] = {
                "scoring_caliber": "主口径严格仅计 31 省《十五五规划纲要》558 单元（Σbudget_share=1.0）；省级专项仅作 evidence_richness 角标，不入评分权重。",
                "filters": {
                    "sector_id": norm_sec or None,
                    "regions": reg_codes or None,
                    "priority_tiers": p_tiers or None,
                    "capacity_tiers": c_tiers or None,
                    "min_lq": min_lq,
                    "sort_by": sort_by,
                },
                "total": total,
                "returned": len(rows_out),
                "offset": offset,
                "rows": rows_out,
                "deep_link": self._deep_link({"mode": "sectors", "stab": "sector", "sec": norm_sec}),
            }

            if norm_sec:
                tax_item = next((t for t in sec_tax.get("taxonomy", []) if t["id"] == norm_sec), None)
                if tax_item:
                    payload["sector_profile"] = {
                        "id": tax_item["id"],
                        "code": tax_item["code"],
                        "name": tax_item["name"],
                        "pillar_id": tax_item["pillar_id"],
                        "regionally_bounded": bool(tax_item.get("regionally_bounded")),
                        "gbt4754_sections": tax_item.get("gbt4754_sections") or [],
                        "indicator_ids": tax_item.get("indicator_ids") or [],
                        "macro_ids": tax_item.get("macro_ids") or [],
                        "l2_directions_count": len(tax_item.get("l2_directions") or []),
                    }

            if include_non_industry:
                payload["non_industry_topics"] = sec_tax.get("non_industry_topics", [])
                res_pool = sec_tax.get("unmapped_industry_residual") or {}
                payload["unmapped_industry_residual"] = {
                    "scoring_excluded": True,
                    "coverage_rate": res_pool.get("coverage_rate"),
                    "total_industry_clauses": res_pool.get("total_industry_clauses"),
                    "covered_clauses": res_pool.get("covered_clauses"),
                    "unmapped_clauses": res_pool.get("unmapped_clauses"),
                    "note": res_pool.get("note", ""),
                }

            return self._finalize(payload, warnings, list_key="rows", base_offset=offset)

    # ═══════════════════════════════════════════════════════════════════════
    # Tool 4: sector_drilldown
    # ═══════════════════════════════════════════════════════════════════════

    def sector_drilldown(
        self,
        view: str = "items",
        item_type: str = "all",
        sector: str = "",
        region: str = "",
        query: str = "",
        level: str = "",
        aggregate: bool = False,
        group_by: str = "region",
        exclude_incomplete_advice: bool = True,
        limit: int = 20,
        offset: int = 0,
    ) -> Dict[str, Any]:
        warnings = WarningCollector()
        view = str(view or "items").strip().lower()
        limit = max(1, min(int(limit or 20), 40))
        offset = max(0, int(offset or 0))

        norm_sec = normalize_sector(sector) if sector else ""
        norm_reg = normalize_region(region) if region else ""
        norm_lvl = normalize_level(level) if level else ""

        if norm_sec == "marine_econ":
            self._warn_marine_econ(warnings)
        if norm_reg:
            self._warn_region_caveats(
                norm_reg,
                warnings,
                check_nx=True,
                check_xj_evolution=(view == "evolution"),
                check_sn_special=(norm_lvl == "provincial_special" or view == "vertical_chain"),
            )

        with self._open_conn() as conn:
            # ── View A: items（895 专栏 + 899 重大工程 + 24 技术攻关）──
            if view == "items":
                where_parts: List[str] = []
                params: List[Any] = []
                if item_type and item_type != "all":
                    where_parts.append("item_type = ?")
                    params.append(item_type)
                if norm_sec:
                    where_parts.append("(sector_id = ? OR secondary_sector_ids_json LIKE ?)")
                    params.extend([norm_sec, f'%"{norm_sec}"%'])
                if norm_reg:
                    where_parts.append("region_code = ?")
                    params.append(norm_reg)
                if norm_lvl:
                    where_parts.append("source_level = ?")
                    params.append(norm_lvl)
                if query:
                    q_clean = query.strip()
                    if len(q_clean) >= 3:
                        try:
                            ids = [
                                str(r[0])
                                for r in conn.execute(
                                    "SELECT entity_id FROM catalog_fts WHERE entity_type IN ('policy_column','major_project','tech_tackling') AND catalog_fts MATCH ? LIMIT 600",
                                    (_fts_quote(q_clean),),
                                ).fetchall()
                            ]
                        except sqlite3.OperationalError:
                            ids = []
                        if ids:
                            where_parts.append(f"id IN ({','.join(['?'] * len(ids))})")
                            params.extend(ids)
                        else:
                            where_parts.append("(title LIKE ? OR quote LIKE ? OR l2_tags_json LIKE ?)")
                            lv = f"%{q_clean}%"
                            params.extend([lv, lv, lv])
                    else:
                        where_parts.append("(title LIKE ? OR quote LIKE ? OR l2_tags_json LIKE ?)")
                        lv = f"%{q_clean}%"
                        params.extend([lv, lv, lv])

                where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

                if aggregate:
                    gb_map = {
                        "region": ("region_code, region_name", "region_code"),
                        "sector": ("sector_id, sector_name", "sector_id"),
                        "item_type": ("item_type", "item_type"),
                        "source_level": ("source_level", "source_level"),
                    }
                    gb_cols, gb_name = gb_map.get(group_by, gb_map["region"])
                    agg_rows = conn.execute(
                        f"""
                        SELECT {gb_cols},
                               COUNT(*) AS total_count,
                               SUM(CASE WHEN item_type='policy_column' THEN 1 ELSE 0 END) AS policy_columns,
                               SUM(CASE WHEN item_type='major_project' THEN 1 ELSE 0 END) AS major_projects,
                               SUM(CASE WHEN item_type='tech_tackling' THEN 1 ELSE 0 END) AS tech_tackling
                        FROM sector_items
                        {where_sql}
                        GROUP BY {gb_cols}
                        ORDER BY total_count DESC
                        LIMIT ? OFFSET ?
                        """,
                        params + [limit, offset],
                    ).fetchall()
                    total_items = int(conn.execute(f"SELECT COUNT(*) FROM sector_items {where_sql}", params).fetchone()[0])
                    return self._finalize(
                        {
                            "view": "items",
                            "aggregate": True,
                            "group_by": gb_name,
                            "total_matching_items": total_items,
                            "returned_groups": len(agg_rows),
                            "offset": offset,
                            "rows": [dict(r) for r in agg_rows],
                            "deep_link": self._deep_link({"mode": "sectors", "stab": "crosscut", "sxmode": "projects" if item_type == "major_project" else "columns", "sxsec": norm_sec}),
                        },
                        warnings,
                        list_key="rows",
                        base_offset=offset,
                    )

                total = int(conn.execute(f"SELECT COUNT(*) FROM sector_items {where_sql}", params).fetchone()[0])
                i_rows = conn.execute(
                    f"SELECT * FROM sector_items {where_sql} ORDER BY id ASC LIMIT ? OFFSET ?",
                    params + [limit, offset],
                ).fetchall()
                items_out = []
                for r in i_rows:
                    if r["sector_id"] == "marine_econ":
                        self._warn_marine_econ(warnings)
                    obj: Dict[str, Any] = {
                        "id": r["id"],
                        "item_type": r["item_type"],
                        "title": r["title"],
                        "region_code": r["region_code"],
                        "region_name": r["region_name"],
                        "sector_id": r["sector_id"],
                        "sector_name": r["sector_name"],
                        "doc_id": r["doc_id"],
                        "doc_title": r["doc_title"],
                        "source_level": r["source_level"],
                        "article_idx": r["article_idx"],
                        "sub_kind": r["sub_kind"],
                        "l2_tags": json.loads(r["l2_tags_json"] or "[]"),
                        "quote": str(r["quote"] or "")[:240],
                    }
                    if r["doc_id"] is not None:
                        obj["deep_link"] = self._deep_link({"doc": int(r["doc_id"]), "seq": r["article_idx"]})
                    if r["item_type"] == "tech_tackling":
                        full_p = json.loads(r["payload_json"] or "{}")
                        obj["national_count"] = full_p.get("national_count", 0)
                        obj["provincial_count"] = full_p.get("provincial_count", 0)
                    items_out.append(obj)

                return self._finalize(
                    {
                        "view": "items",
                        "aggregate": False,
                        "filters": {"item_type": item_type, "sector_id": norm_sec or None, "region_code": norm_reg or None, "query": query or None},
                        "total": total,
                        "returned": len(items_out),
                        "offset": offset,
                        "items": items_out,
                        "deep_link": self._deep_link({"mode": "sectors", "stab": "crosscut", "sxmode": "projects" if item_type == "major_project" else "columns", "sxsec": norm_sec}),
                    },
                    warnings,
                    list_key="items",
                    base_offset=offset,
                )

            # ── View B: records（1,219 多层级行业记录）──
            if view == "records":
                where_parts = []
                params = []
                if norm_sec:
                    where_parts.append("sector_id = ?")
                    params.append(norm_sec)
                if norm_reg:
                    where_parts.append("region_code = ?")
                    params.append(norm_reg)
                if norm_lvl:
                    where_parts.append("level = ?")
                    params.append(norm_lvl)
                if query:
                    lv = f"%{query.strip()}%"
                    where_parts.append("(quote LIKE ? OR article_title LIKE ? OR l2_tags_json LIKE ?)")
                    params.extend([lv, lv, lv])
                where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

                if aggregate:
                    gb = "level" if group_by not in ("region", "sector", "level") else group_by
                    gb_col = {"region": "region_code, region_name", "sector": "sector_id", "level": "level"}[gb]
                    agg = conn.execute(
                        f"SELECT {gb_col}, COUNT(*) AS record_count, SUM(substantive_count) AS substantive_sum FROM sector_records {where_sql} GROUP BY {gb_col} ORDER BY record_count DESC",
                        params,
                    ).fetchall()
                    return self._finalize(
                        {
                            "view": "records",
                            "aggregate": True,
                            "group_by": gb,
                            "rows": [dict(r) for r in agg],
                        },
                        warnings,
                        list_key="rows",
                    )

                total = int(conn.execute(f"SELECT COUNT(*) FROM sector_records {where_sql}", params).fetchone()[0])
                r_rows = conn.execute(
                    f"SELECT * FROM sector_records {where_sql} ORDER BY is_primary_provincial_caliber DESC, substantive_count DESC LIMIT ? OFFSET ?",
                    params + [limit, offset],
                ).fetchall()
                recs = [
                    {
                        "id": r["id"],
                        "sector_id": r["sector_id"],
                        "doc_id": int(r["doc_id"]),
                        "region_code": r["region_code"],
                        "region_name": r["region_name"],
                        "level": r["level"],
                        "is_primary_provincial_caliber": bool(r["is_primary_provincial_caliber"]),
                        "article_idx": r["article_idx"],
                        "article_no": r["article_no"],
                        "article_title": r["article_title"],
                        "hit_count": r["hit_count"],
                        "substantive_count": r["substantive_count"],
                        "l2_tags": json.loads(r["l2_tags_json"] or "[]"),
                        "quote": str(r["quote"] or "")[:260],
                        "deep_link": self._deep_link({"doc": int(r["doc_id"]), "seq": r["article_idx"]}),
                    }
                    for r in r_rows
                ]
                return self._finalize(
                    {"view": "records", "total": total, "returned": len(recs), "offset": offset, "records": recs},
                    warnings,
                    list_key="records",
                    base_offset=offset,
                )

            # ── View C: evolution（32 区建议→纲要演进，严格执行新疆公报口径红线）──
            if view == "evolution":
                if norm_reg:
                    row = conn.execute("SELECT * FROM advice_evolution WHERE region_code = ?", (norm_reg,)).fetchone()
                    if not row:
                        return self._finalize({"view": "evolution", "found": False, "region_code": norm_reg}, warnings)
                    if not str(row["advice_completeness"] or "full_text").startswith("full"):
                        self._warn_region_caveats(norm_reg, warnings, check_xj_evolution=True)
                    diffs = json.loads(row["sector_diffs_json"] or "[]")
                    if norm_sec:
                        diffs = [d for d in diffs if d.get("sector_id") == norm_sec]
                    return self._finalize(
                        {
                            "view": "evolution",
                            "found": True,
                            "region_code": row["region_code"],
                            "region_name": row["region_name"],
                            "advice_doc_id": row["advice_doc_id"],
                            "outline_doc_id": row["outline_doc_id"],
                            "advice_date": row["advice_date"],
                            "outline_date": row["outline_date"],
                            "advice_chars": row["advice_chars"],
                            "outline_chars": row["outline_chars"],
                            "expansion_ratio": row["expansion_ratio"],
                            "advice_completeness": row["advice_completeness"],
                            "completeness_note": row["completeness_note"],
                            "summary": json.loads(row["summary_json"] or "{}"),
                            "sector_diffs": diffs,
                            "indicator_refinements": json.loads(row["indicator_refinements_json"] or "[]"),
                            "deep_link": self._deep_link({"mode": "sectors", "stab": "evolution"}),
                        },
                        warnings,
                        list_key="sector_diffs",
                    )

                # 全国/跨省演进聚合排行：默认 exclude_incomplete_advice=True 单列新疆
                all_rows = conn.execute(
                    "SELECT * FROM advice_evolution ORDER BY expansion_ratio DESC"
                ).fetchall()
                comparable: List[Dict[str, Any]] = []
                excluded: List[Dict[str, Any]] = []
                for r in all_rows:
                    entry = {
                        "region_code": r["region_code"],
                        "region_name": r["region_name"],
                        "is_national": bool(r["is_national"]),
                        "advice_doc_id": r["advice_doc_id"],
                        "outline_doc_id": r["outline_doc_id"],
                        "advice_completeness": r["advice_completeness"],
                        "expansion_ratio": r["expansion_ratio"],
                        "upgraded_l1_count": r["upgraded_l1_count"],
                        "added_l1_count": r["added_l1_count"],
                        "added_l2_total": r["added_l2_total"],
                        "newly_quantified_indicators": r["newly_quantified_indicators"],
                    }
                    if not str(r["advice_completeness"] or "full_text").startswith("full"):
                        self._warn_region_caveats(str(r["region_code"]), warnings, check_nx=False, check_xj_evolution=True)
                        entry["completeness_note"] = r["completeness_note"]
                        if exclude_incomplete_advice:
                            excluded.append(entry)
                            continue
                    comparable.append(entry)

                return self._finalize(
                    {
                        "view": "evolution",
                        "exclude_incomplete_advice": bool(exclude_incomplete_advice),
                        "comparable_count": len(comparable),
                        "evolution": comparable[offset : offset + limit],
                        "excluded_incomplete_regions": excluded,
                        "deep_link": self._deep_link({"mode": "sectors", "stab": "evolution"}),
                    },
                    warnings,
                    list_key="evolution",
                    base_offset=offset,
                )

            # ── View D: vertical_chain（五列穿透）──
            if view == "vertical_chain":
                sec_tax = self._meta("sector_taxonomy", {}) or {}
                chains = sec_tax.get("vertical_chains", [])
                if norm_sec:
                    chains = [c for c in chains if c["sector_id"] == norm_sec]
                if not chains:
                    return self._finalize({"view": "vertical_chain", "found": False, "sector": sector}, warnings)
                target_chain = chains[0] if norm_sec else None
                if target_chain:
                    sec_id = target_chain["sector_id"]
                    if sec_id == "marine_econ":
                        self._warn_marine_econ(warnings)
                    # 拉取中央建议 / 国家纲要 / 国家专项 / 省级代表记录
                    nat_recs = conn.execute(
                        "SELECT id, doc_id, region_code, level, article_idx, article_no, article_title, l2_tags_json, quote FROM sector_records WHERE sector_id = ? AND level IN ('central_advice','national_outline','national_special') ORDER BY level ASC LIMIT 12",
                        (sec_id,),
                    ).fetchall()
                    top_prov = conn.execute(
                        "SELECT region_code, region_name, priority_tier, budget_share, policy_lq, capacity_tier, fiscal_weighted_score, ln_highest_layer, doc_id, article_idx FROM province_sector_matrix WHERE sector_id = ? ORDER BY fiscal_weighted_score DESC LIMIT 10",
                        (sec_id,),
                    ).fetchall()
                    badges = [b for b in sec_tax.get("national_badges_index", []) if sec_id in (b.get("sector_ids") or [])]
                    bindings = [b for b in sec_tax.get("special_plan_bindings", []) if sec_id in (b.get("sector_ids") or [])]
                    if norm_reg:
                        bindings = [b for b in bindings if normalize_region(b.get("region")) in (norm_reg, "CN")]
                    # 31 省专项密度提醒陕西缺口
                    warnings.add(
                        "W_SN_NO_PROVINCIAL_SPECIAL",
                        "info",
                        "省级专项绑定覆盖 30/31 省区（44 篇），陕西无公开省级专项全本，且省级专项仅作 evidence_richness 角标不计入权重。",
                        "region:SN",
                    )
                    return self._finalize(
                        {
                            "view": "vertical_chain",
                            "sector_id": sec_id,
                            "sector_name": target_chain.get("sector_name"),
                            "priority_summary": target_chain.get("priority_summary"),
                            "linked_indicator_ids": target_chain.get("linked_indicator_ids") or [],
                            "linked_macro_ids": target_chain.get("linked_macro_ids") or [],
                            "national_badges": badges,
                            "national_records": [
                                {
                                    "id": r["id"],
                                    "doc_id": int(r["doc_id"]),
                                    "level": r["level"],
                                    "article_idx": r["article_idx"],
                                    "article_no": r["article_no"],
                                    "article_title": r["article_title"],
                                    "quote": str(r["quote"] or "")[:240],
                                    "deep_link": self._deep_link({"doc": int(r["doc_id"]), "seq": r["article_idx"]}),
                                }
                                for r in nat_recs
                            ],
                            "top_provinces_by_fiscal_weight": [dict(x) for x in top_prov],
                            "special_plan_bindings_count": len(bindings),
                            "special_plan_bindings_sample": bindings[:10],
                            "deep_link": self._deep_link({"mode": "sectors", "stab": "sector", "sec": sec_id}),
                        },
                        warnings,
                        list_key="national_records",
                    )
                return self._finalize(
                    {
                        "view": "vertical_chain",
                        "chains_summary": [
                            {
                                "sector_id": c["sector_id"],
                                "sector_code": c["sector_code"],
                                "sector_name": c["sector_name"],
                                "priority_summary": c.get("priority_summary"),
                                "linked_indicator_ids": c.get("linked_indicator_ids") or [],
                                "linked_macro_ids": c.get("linked_macro_ids") or [],
                            }
                            for c in chains
                        ],
                    },
                    warnings,
                    list_key="chains_summary",
                )

            # ── View E: non_industry（非产业专题与未映射余量池）──
            if view == "non_industry":
                sec_tax = self._meta("sector_taxonomy", {}) or {}
                return self._finalize(
                    {
                        "view": "non_industry",
                        "scoring_excluded": True,
                        "non_industry_topics": sec_tax.get("non_industry_topics", []),
                        "unmapped_industry_residual": sec_tax.get("unmapped_industry_residual", {}),
                    },
                    warnings,
                )

            return self._finalize(
                {
                    "error": "invalid_view",
                    "valid_views": ["items", "records", "evolution", "vertical_chain", "non_industry"],
                },
                warnings,
            )

    # ═══════════════════════════════════════════════════════════════════════
    # Tool 5: indicator_query
    # ═══════════════════════════════════════════════════════════════════════

    def indicator_query(
        self,
        view: str = "records",
        canonical_id: str = "",
        region: str = "",
        doc_id: Optional[int] = None,
        level: str = "",
        category: str = "",
        query: str = "",
        limit: int = 25,
        offset: int = 0,
    ) -> Dict[str, Any]:
        warnings = WarningCollector()
        view = str(view or "records").strip().lower()
        limit = max(1, min(int(limit or 25), 50))
        offset = max(0, int(offset or 0))

        norm_reg = normalize_region(region) if region else ""
        norm_lvl = normalize_level(level) if level else ""
        ind_meta = self._meta("indicator_meta", {}) or {}

        if doc_id == 13 or norm_reg == "GD":
            if doc_id == 13 or view == "coverage":
                warnings.add(
                    "W_DOC13_STALE_PENDING_OCR",
                    "warning",
                    "doc_id=13（数字广东十五五规划）已由编译期从陈旧 pending_ocr 校订为 ocr_done_indicators_pending："
                    "12 章 OCR 全文已可检索，但量化指标尚未抽取（0 条）。",
                    "doc:13",
                )

        with self._open_conn() as conn:
            if view == "records":
                where_parts: List[str] = []
                params: List[Any] = []
                if canonical_id:
                    where_parts.append("canonical_id = ?")
                    params.append(canonical_id.strip())
                if norm_reg:
                    where_parts.append("region_code = ?")
                    params.append(norm_reg)
                if doc_id is not None:
                    where_parts.append("doc_id = ?")
                    params.append(int(doc_id))
                if norm_lvl:
                    where_parts.append("level = ?")
                    params.append(norm_lvl)
                if category:
                    where_parts.append("category = ?")
                    params.append(category.strip())
                if query:
                    lv = f"%{query.strip()}%"
                    where_parts.append("(raw_name LIKE ? OR canonical_name LIKE ? OR canonical_id LIKE ?)")
                    params.extend([lv, lv, lv])

                where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
                total = int(conn.execute(f"SELECT COUNT(*) FROM indicator_records {where_sql}", params).fetchone()[0])
                rows = conn.execute(
                    f"SELECT * FROM indicator_records {where_sql} ORDER BY is_national_metric DESC, id ASC LIMIT ? OFFSET ?",
                    params + [limit, offset],
                ).fetchall()

                recs = []
                seen_docs = set()
                for r in rows:
                    did = int(r["doc_id"])
                    seen_docs.add(did)
                    recs.append(
                        {
                            "id": r["id"],
                            "doc_id": did,
                            "region_code": r["region_code"],
                            "region_name": r["region_name"],
                            "level": r["level"],
                            "canonical_id": r["canonical_id"],
                            "canonical_name": r["canonical_name"],
                            "category": r["category"],
                            "unit": r["unit"],
                            "raw_name": r["raw_name"],
                            "base_2025": r["base_2025"],
                            "target_2030": r["target_2030"],
                            "annual_or_cum": r["annual_or_cum"],
                            "nature": r["nature"],
                            "num_val": r["num_val"],
                            "op": r["op"],
                            "qual_tag": r["qual_tag"],
                            "article_idx": r["article_idx"],
                            "verified": bool(r["verified"]),
                            "deep_link": self._deep_link({"doc": did, "seq": r["article_idx"]}),
                        }
                    )

                if seen_docs:
                    placeholders = ",".join(["?"] * len(seen_docs))
                    for d_row in conn.execute(f"SELECT * FROM documents WHERE id IN ({placeholders})", list(seen_docs)).fetchall():
                        self._warn_doc_caveats(d_row, warnings)

                return self._finalize(
                    {
                        "view": "records",
                        "total": total,
                        "returned": len(recs),
                        "offset": offset,
                        "records": recs,
                        "deep_link": self._deep_link({"mode": "indicators"}),
                    },
                    warnings,
                    list_key="records",
                    base_offset=offset,
                )

            if view == "decomposition":
                decomps = ind_meta.get("decomposition_links", [])
                # 加载相关 indicator_records 以便按 canonical_id / region / doc_id 过滤并展开双端
                rec_map = {
                    str(r["id"]): dict(r)
                    for r in conn.execute("SELECT id, doc_id, region_code, region_name, canonical_id, raw_name, target_2030, nature, article_idx FROM indicator_records").fetchall()
                }
                matched = []
                for dl in decomps:
                    p_rec = rec_map.get(str(dl.get("parent_record_id")), {})
                    c_rec = rec_map.get(str(dl.get("child_record_id")), {})
                    if canonical_id and p_rec.get("canonical_id") != canonical_id and c_rec.get("canonical_id") != canonical_id:
                        continue
                    if norm_reg and p_rec.get("region_code") != norm_reg and c_rec.get("region_code") != norm_reg:
                        continue
                    if doc_id is not None and p_rec.get("doc_id") != doc_id and c_rec.get("doc_id") != doc_id:
                        continue
                    if query:
                        blob = f"{dl.get('note', '')} {p_rec.get('raw_name', '')} {c_rec.get('raw_name', '')}"
                        if query.strip() not in blob:
                            continue
                    matched.append(
                        {
                            "id": dl.get("id"),
                            "decomp_type": dl.get("decomp_type"),
                            "note": dl.get("note", ""),
                            "parent": p_rec,
                            "child": c_rec,
                        }
                    )
                return self._finalize(
                    {
                        "view": "decomposition",
                        "total": len(matched),
                        "returned": len(matched[offset : offset + limit]),
                        "offset": offset,
                        "decompositions": matched[offset : offset + limit],
                        "deep_link": self._deep_link({"mode": "indicators", "itab": "decomp"}),
                    },
                    warnings,
                    list_key="decompositions",
                    base_offset=offset,
                )

            if view == "closures":
                nat_comp = ind_meta.get("cycle_comparisons", [])
                prov_cls = ind_meta.get("provincial_closures", [])
                if canonical_id:
                    nat_comp = [c for c in nat_comp if c.get("canonical_id") == canonical_id]
                if query:
                    q_s = query.strip()
                    nat_comp = [c for c in nat_comp if q_s in f"{c.get('name_14', '')} {c.get('name_15', '')} {c.get('note', '')}"]

                prov_out = []
                for pc in prov_cls:
                    p_rc = normalize_region(pc.get("region_code") or pc.get("region"))
                    if norm_reg and p_rc != norm_reg:
                        continue
                    items = pc.get("items") or []
                    if canonical_id:
                        items = [it for it in items if it.get("canonical_id") == canonical_id]
                    if query:
                        q_s = query.strip()
                        items = [it for it in items if q_s in json.dumps(it, ensure_ascii=False)]
                    if items or (norm_reg and p_rc == norm_reg):
                        prov_out.append(
                            {
                                "region_code": p_rc,
                                "region": pc.get("region"),
                                "doc_id_14": pc.get("doc_id_14"),
                                "doc_id_15": pc.get("doc_id_15"),
                                "coverage_type": pc.get("coverage_type"),
                                "items_count": len(items),
                                "items": items[offset : offset + limit] if norm_reg else items[:6],
                            }
                        )

                payload: Dict[str, Any] = {
                    "view": "closures",
                    "national_cycle_comparisons_total": len(nat_comp),
                    "comparisons": nat_comp[offset : offset + limit] if not norm_reg or norm_reg == "CN" else [],
                    "provincial_closures": prov_out,
                    "deep_link": self._deep_link({"mode": "indicators", "itab": "evolution"}),
                }
                return self._finalize(payload, warnings, list_key="comparisons" if not norm_reg else "provincial_closures", base_offset=offset)

            if view == "coverage":
                cov_notes = ind_meta.get("coverage_notes", [])
                doc_map = {
                    int(r["id"]): dict(r)
                    for r in conn.execute("SELECT id, region_code, region_name, level, display_title, is_abridged, source_note FROM documents").fetchall()
                }
                filtered = []
                for cn in cov_notes:
                    did = int(cn["doc_id"])
                    dm = doc_map.get(did, {})
                    if norm_reg and dm.get("region_code") != norm_reg:
                        continue
                    if doc_id is not None and did != doc_id:
                        continue
                    if norm_lvl and dm.get("level") != norm_lvl:
                        continue
                    if query and query.strip() not in f"{cn.get('status', '')} {cn.get('note', '')} {dm.get('display_title', '')}":
                        continue
                    if did == 13:
                        warnings.add(
                            "W_DOC13_STALE_PENDING_OCR",
                            "warning",
                            "doc_id=13（数字广东）已由编译期覆写为 ocr_done_indicators_pending（全文已 OCR 可检索，量化指标 0 条待抽）。",
                            "doc:13",
                        )
                    if cn.get("status") == "omitted":
                        warnings.add(
                            "W_ABRIDGED_SOURCE",
                            "info",
                            f"doc_id={did}（{dm.get('display_title', '')}）指标覆盖状态为 omitted（公开稿删减/省略指标表）。",
                            f"doc:{did}",
                        )
                    filtered.append(
                        {
                            "doc_id": did,
                            "region_code": dm.get("region_code"),
                            "region_name": dm.get("region_name"),
                            "level": dm.get("level"),
                            "display_title": dm.get("display_title"),
                            "status": cn.get("status"),
                            "original_status": cn.get("original_status"),
                            "note": cn.get("note", ""),
                            "deep_link": self._deep_link({"doc": did}),
                        }
                    )
                if not norm_reg or norm_reg == "SN":
                    self._warn_region_caveats("SN", warnings, check_nx=False, check_sn_special=True)
                status_counts: Dict[str, int] = {}
                for x in filtered:
                    st = str(x["status"])
                    status_counts[st] = status_counts.get(st, 0) + 1
                return self._finalize(
                    {
                        "view": "coverage",
                        "total": len(filtered),
                        "status_summary": status_counts,
                        "returned": len(filtered[offset : offset + limit]),
                        "offset": offset,
                        "coverage": filtered[offset : offset + limit],
                    },
                    warnings,
                    list_key="coverage",
                    base_offset=offset,
                )

            if view == "canonical":
                metrics = ind_meta.get("canonical_metrics", [])
                if category:
                    metrics = [m for m in metrics if m.get("category") == category.strip()]
                if query:
                    q_s = query.strip().lower()
                    metrics = [m for m in metrics if q_s in f"{m.get('id', '')} {m.get('name', '')}".lower()]
                return self._finalize(
                    {
                        "view": "canonical",
                        "total": len(metrics),
                        "returned": len(metrics[offset : offset + limit]),
                        "offset": offset,
                        "items": metrics[offset : offset + limit],
                    },
                    warnings,
                    list_key="items",
                    base_offset=offset,
                )

            return self._finalize(
                {"error": "invalid_view", "valid_views": ["records", "decomposition", "closures", "coverage", "canonical"]},
                warnings,
            )

    # ═══════════════════════════════════════════════════════════════════════
    # Tool 6: macro_query
    # ═══════════════════════════════════════════════════════════════════════

    def macro_query(
        self,
        indicators: Optional[str | List[str]] = None,
        regions: Optional[str | List[str]] = None,
        freq: str = "annual",
        start_period: str = "",
        end_period: str = "",
        include_latest_progress: bool = True,
    ) -> Dict[str, Any]:
        warnings = WarningCollector()
        macro_meta = self._meta("macro_meta", {}) or {}
        ind_list_meta = macro_meta.get("indicators", [])
        ind_by_id = {str(m["id"]): m for m in ind_list_meta}
        avail_regions = {str(r["id"]): r for r in macro_meta.get("regions", [])}

        req_inds = _parse_str_list(indicators)
        req_regs_raw = _parse_str_list(regions)

        # 未传指标时返回轻量目录（15 区 + 33 指标）
        if not req_inds:
            return self._finalize(
                {
                    "mode": "catalog",
                    "years_span": f"{macro_meta.get('years', [2000])[0]}–{macro_meta.get('years', [2025])[-1]}",
                    "available_regions": macro_meta.get("regions", []),
                    "categories": macro_meta.get("categories", []),
                    "indicators": [
                        {
                            "id": m["id"],
                            "name": m["name"],
                            "category": m["category"],
                            "unit": m["unit"],
                            "canonical_id": m.get("canonical_id"),
                            "has_quarterly": bool(m.get("has_quarterly")),
                            "has_caliber_breaks": bool(m.get("caliber_breaks")),
                        }
                        for m in ind_list_meta
                    ],
                    "deep_link": self._deep_link({"mode": "macro"}),
                },
                warnings,
                list_key="indicators",
            )

        # 解析指标（支持 id、canonical_id 或中文名模糊匹配）
        resolved_inds: List[str] = []
        unknown_inds: List[str] = []
        for raw_i in req_inds:
            if raw_i in ind_by_id:
                resolved_inds.append(raw_i)
                continue
            hit = next(
                (m["id"] for m in ind_list_meta if m.get("canonical_id") == raw_i or raw_i in m.get("name", "")),
                None,
            )
            if hit:
                resolved_inds.append(hit)
            else:
                unknown_inds.append(raw_i)
        # 去重并硬顶 <= 5 指标
        resolved_inds = list(dict.fromkeys(resolved_inds))
        capped_notes: List[str] = []
        if len(resolved_inds) > 5:
            capped_notes.append(f"指标数超硬顶（最多 5 项），已截断为前 5 项：{resolved_inds[:5]}")
            resolved_inds = resolved_inds[:5]

        # 解析区域（默认 CN；硬顶 <= 4 区）
        resolved_regs: List[str] = []
        unavailable_regs: List[str] = []
        for raw_r in (req_regs_raw or ["CN"]):
            rc = normalize_region(raw_r) or raw_r.upper()
            if rc in avail_regions:
                resolved_regs.append(rc)
            else:
                unavailable_regs.append(raw_r)
        resolved_regs = list(dict.fromkeys(resolved_regs))
        if len(resolved_regs) > 4:
            capped_notes.append(f"区域数超硬顶（最多 4 区），已截断为前 4 区：{resolved_regs[:4]}")
            resolved_regs = resolved_regs[:4]

        freq_norm = str(freq or "annual").strip().lower()
        if freq_norm not in ("annual", "quarterly", "both"):
            freq_norm = "annual"

        # freq="both" 未指定 start_period 时自动收窄至近 5 年（防爆窗）
        eff_start = str(start_period or "").strip()
        eff_end = str(end_period or "").strip()
        narrowed_note = ""
        if freq_norm == "both" and not eff_start:
            eff_start = "2021"
            narrowed_note = "freq='both' 未指定 start_period，已按防爆窗规则自动收窄至 2021 起近 5 年；如需长周期请改用 freq='annual' 或显式指定起止期。"

        series_out: List[Dict[str, Any]] = []
        fifth_census_affected: List[str] = []
        with self._open_conn() as conn:
            for mid in resolved_inds:
                m_meta = ind_by_id[mid]
                c_breaks = m_meta.get("caliber_breaks") or []
                has_null_any = False
                years_seen: List[int] = []
                reg_series: Dict[str, Any] = {}

                for rc in resolved_regs:
                    freqs_to_fetch = ["annual", "quarterly"] if freq_norm == "both" else [freq_norm]
                    reg_bundle: Dict[str, Any] = {}
                    for fq in freqs_to_fetch:
                        sql = "SELECT period, value FROM macro_series WHERE macro_id = ? AND region_code = ? AND freq = ?"
                        q_params: List[Any] = [mid, rc, fq]
                        if eff_start:
                            sql += " AND period >= ?"
                            q_params.append(eff_start)
                        if eff_end:
                            sql += " AND period <= ?"
                            q_params.append(eff_end + ("Q4" if fq == "quarterly" and len(eff_end) == 4 else ""))
                        sql += " ORDER BY period ASC"
                        rows = conn.execute(sql, q_params).fetchall()
                        pts = {}
                        for row in rows:
                            per = str(row["period"])
                            val = row["value"]  # 严保留 None（NULL）不估算
                            if val is None:
                                has_null_any = True
                            if fq == "annual" and per.isdigit():
                                years_seen.append(int(per))
                            pts[per] = val
                        if pts or fq == "annual":
                            reg_bundle[fq] = pts
                    if include_latest_progress:
                        lp = (m_meta.get("latest_progress") or {}).get(rc)
                        if lp:
                            reg_bundle["latest_progress"] = lp
                    reg_series[rc] = reg_bundle

                # 仅对受五经普影响的 GDP/结构指标（含显式标注 fifth_econ_census 断点）记账，循环后去重触发一次
                has_fifth_break = any(b.get("type") == "fifth_econ_census" for b in c_breaks)
                if mid in _FIFTH_CENSUS_MACRO_IDS or has_fifth_break:
                    fifth_census_affected.append(mid)

                # 注入口径断点/空缺禁估算红线
                if c_breaks or has_null_any:
                    break_desc = "; ".join(b.get("note", "") for b in c_breaks) if c_breaks else "存在历史空缺年份（已按 null 原样返回）"
                    warnings.add(
                        "W_MACRO_CALIBER_BREAK",
                        "warning",
                        f"指标 {mid}（{m_meta.get('name')}）存在口径断点或空缺：{break_desc}。严禁对 null 年份插值估算。",
                        f"macro:{mid}",
                    )

                series_out.append(
                    {
                        "macro_id": mid,
                        "name": m_meta.get("name"),
                        "category": m_meta.get("category"),
                        "unit": m_meta.get("unit"),
                        "canonical_id": m_meta.get("canonical_id"),
                        "target_line_14th": m_meta.get("target_line_14th"),
                        "target_label_14th": m_meta.get("target_label_14th"),
                        "target_line_15th": m_meta.get("target_line_15th"),
                        "target_label_15th": m_meta.get("target_label_15th"),
                        "plan_note": m_meta.get("plan_note"),
                        "caliber_breaks": c_breaks,
                        "regions": reg_series,
                    }
                )

        if fifth_census_affected:
            affected_str = "/".join(fifth_census_affected)
            warnings.add(
                "W_5TH_ECON_CENSUS",
                "warning",
                f"指标 {affected_str} 自 2024 年起按第五次全国经济普查（五经普）修订基数核算（2023 年全国 GDP 修订为 1,294,272 亿元/+2.7%，详见 evt-2024-gdp-revision），2023 年前后不可直接简单同比拼接。",
                f"macro:{affected_str}/evt-2024-gdp-revision",
            )

        # macro 页面仅支持单省 mreg Deep Link
        dl_params: Dict[str, Any] = {"mode": "macro", "mfreq": freq_norm if freq_norm != "both" else "annual"}
        if resolved_regs and resolved_regs[0] != "CN":
            dl_params["mreg"] = resolved_regs[0]
        if resolved_inds:
            dl_params["mind"] = resolved_inds[0]

        payload: Dict[str, Any] = {
            "mode": "series",
            "freq": freq_norm,
            "start_period": eff_start or None,
            "end_period": eff_end or None,
            "regions_queried": resolved_regs,
            "series": series_out,
            "deep_link": self._deep_link(dl_params),
        }
        if unknown_inds:
            payload["unknown_indicators"] = unknown_inds
        if unavailable_regs:
            payload["unavailable_regions"] = unavailable_regs
            payload["available_macro_regions"] = list(avail_regions.keys())
        if capped_notes:
            payload["cap_notes"] = capped_notes
        if narrowed_note:
            payload["narrowed_note"] = narrowed_note

        return self._finalize(payload, warnings, list_key="series")

    # ═══════════════════════════════════════════════════════════════════════
    # Tool 7: event_trace
    # ═══════════════════════════════════════════════════════════════════════

    def event_trace(
        self,
        view: str = "timeline",
        topic: str = "",
        layer: str = "",
        region: str = "",
        event_id: str = "",
        query: str = "",
        include_external_shock: bool = True,
        limit: int = 20,
        offset: int = 0,
    ) -> Dict[str, Any]:
        warnings = WarningCollector()
        view = str(view or "timeline").strip().lower()
        limit = max(1, min(int(limit or 20), 40))
        offset = max(0, int(offset or 0))
        ev_meta = self._meta("event_meta", {}) or {}

        with self._open_conn() as conn:
            # ── View A: loop_board（9 议题 × 4 阶段 = 36 格闭环矩阵，SQL 硬隔离 external_shock）──
            if view == "loop_board":
                topics = ev_meta.get("topics", [])
                if topic:
                    t_low = topic.strip().lower()
                    topics = [t for t in topics if t["id"].lower() == t_low or t_low in t.get("label", "").lower()]
                loop_rows = ev_meta.get("loop_status", [])
                loop_idx = {(str(x["topic_id"]), str(x["stage"])): x for x in loop_rows}

                # 硬隔离 SQL：WHERE is_external_shock = 0
                dom_events = conn.execute(
                    "SELECT id, layer, topics_json FROM events WHERE is_external_shock = 0"
                ).fetchall()
                shock_count = int(
                    conn.execute("SELECT COUNT(*) FROM events WHERE is_external_shock = 1").fetchone()[0]
                )
                if shock_count > 0:
                    warnings.add(
                        "W_EXTERNAL_SHOCK_ISOLATED",
                        "info",
                        f"已通过 SQL 硬条件 (WHERE is_external_shock=0) 隔离 {shock_count} 条外部冲击事件（如 evt-2026-fomc-dec），严禁计入国内 9 议题闭环统计。",
                        "events:is_external_shock=1",
                    )

                dom_count_by_topic: Dict[str, int] = {}
                for de in dom_events:
                    for tid in json.loads(de["topics_json"] or "[]"):
                        dom_count_by_topic[tid] = dom_count_by_topic.get(tid, 0) + 1

                board = []
                blank_cells = 0
                for t in topics:
                    tid = str(t["id"])
                    stages: Dict[str, Any] = {}
                    for st in _LOOP_STAGES:
                        cell = loop_idx.get((tid, st))
                        if cell:
                            stages[st] = {
                                "state": cell.get("state"),
                                "judged_at": cell.get("judged_at"),
                                "evidence": cell.get("evidence"),
                                "note": cell.get("note", ""),
                            }
                        else:
                            blank_cells += 1
                            stages[st] = {
                                "state": None,  # 留白格严返 null，绝不编造
                                "judged_at": None,
                                "evidence": None,
                                "note": "",
                            }
                    board.append(
                        {
                            "topic_id": tid,
                            "label": t.get("label"),
                            "sector_ids": t.get("sector_ids") or [],
                            "domestic_events_count": dom_count_by_topic.get(tid, 0),
                            "stages": stages,
                        }
                    )

                return self._finalize(
                    {
                        "view": "loop_board",
                        "domestic_events_total": len(dom_events),
                        "isolated_external_shock_count": shock_count,
                        "blank_cells_count": blank_cells,
                        "rows": board,
                        "deep_link": self._deep_link({"mode": "events", "etab": "loop"}),
                    },
                    warnings,
                    list_key="rows",
                )

            # ── View B: calendar（10 条历年惯例日历模板）──
            if view == "calendar":
                cal_items = ev_meta.get("calendar", [])
                if layer:
                    cal_items = [c for c in cal_items if str(c.get("layer", "")).upper() == layer.strip().upper()]
                warnings.add(
                    "W_CALENDAR_CONVENTION",
                    "warning",
                    "日历条目均为历年惯例预排（is_projected_calendar=true），具体召开时间与议题以当年官方发布为准，严禁当作既成事实引用。",
                    "events:calendar",
                )
                return self._finalize(
                    {
                        "view": "calendar",
                        "total": len(cal_items),
                        "items": [dict(c, is_projected_calendar=True) for c in cal_items],
                        "deep_link": self._deep_link({"mode": "events"}),
                    },
                    warnings,
                    list_key="items",
                )

            # ── View C: briefs（季度简报归档）──
            if view == "briefs":
                briefs = self._meta("briefs_archive", []) or []
                return self._finalize(
                    {
                        "view": "briefs",
                        "total": len(briefs),
                        "briefs": [
                            {
                                "id": b["id"],
                                "filename": b["filename"],
                                "title": b["title"],
                                "char_count": b["char_count"],
                                "content": b["content"][:4000],
                            }
                            for b in briefs
                        ],
                        "deep_link": self._deep_link({"mode": "events", "etab": "briefs"}),
                    },
                    warnings,
                    list_key="briefs",
                )

            # ── View D: detail（单事件深度回溯，含 plan_refs 重号消歧与 metrics）──
            if view == "detail" or event_id:
                row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id.strip(),)).fetchone()
                if not row:
                    return self._finalize(
                        {"view": "detail", "found": False, "error": "not_found", "event_id": event_id},
                        warnings,
                    )
                ev_obj = self._format_event_row(conn, row, warnings, resolve_refs=True, full_decisions=True)
                return self._finalize({"view": "detail", "found": True, "event": ev_obj}, warnings)

            # ── View E: timeline（A-E 事件时间线，按需含 external_shock_band 隔离标注）──
            where_parts: List[str] = []
            params: List[Any] = []
            if not include_external_shock:
                where_parts.append("is_external_shock = 0")
            if layer:
                where_parts.append("layer = ?")
                params.append(layer.strip().upper())
            if region:
                rc = normalize_region(region) or region.strip().upper()
                where_parts.append("region_code = ?")
                params.append(rc)
            if topic:
                where_parts.append("topics_json LIKE ?")
                params.append(f'%"{topic.strip()}"%')
            if query:
                lv = f"%{query.strip()}%"
                where_parts.append("(title LIKE ? OR note LIKE ? OR decisions_json LIKE ? OR doc_no LIKE ?)")
                params.extend([lv, lv, lv, lv])

            where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
            total = int(conn.execute(f"SELECT COUNT(*) FROM events {where_sql}", params).fetchone()[0])
            e_rows = conn.execute(
                f"SELECT * FROM events {where_sql} ORDER BY date_start DESC, id ASC LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()

            events_out = [
                self._format_event_row(conn, r, warnings, resolve_refs=True, full_decisions=False)
                for r in e_rows
            ]

            return self._finalize(
                {
                    "view": "timeline",
                    "total": total,
                    "returned": len(events_out),
                    "offset": offset,
                    "events": events_out,
                    "deep_link": self._deep_link({"mode": "events", "ev": events_out[0]["id"] if len(events_out) == 1 else ""}),
                },
                warnings,
                list_key="events",
                base_offset=offset,
            )

    def _format_event_row(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        warnings: WarningCollector,
        *,
        resolve_refs: bool = True,
        full_decisions: bool = False,
    ) -> Dict[str, Any]:
        ev_id = str(row["id"])
        is_shock = bool(row["is_external_shock"])
        if is_shock:
            warnings.add(
                "W_EXTERNAL_SHOCK_ISOLATED",
                "warning",
                f"事件 {ev_id}（{row['title']}）属于外部冲击监测带（scope='external_shock_band'），仅作外部背景变量，严禁计入国内政策闭环或首页国内播报。",
                f"event:{ev_id}",
            )
        if ev_id == "evt-2024-gdp-revision":
            warnings.add(
                "W_5TH_ECON_CENSUS",
                "warning",
                "evt-2024-gdp-revision 为第五次全国经济普查 GDP 修订基线事件（2023 年 GDP 修订为 1,294,272 亿元/+2.7%），2024 前后 GDP 序列不可简单同比拼接。",
                "event:evt-2024-gdp-revision",
            )

        decisions_raw = json.loads(row["decisions_json"] or "[]")
        decisions_out = []
        for dec in decisions_raw if full_decisions else decisions_raw[:2]:
            d_item: Dict[str, Any] = {
                "text": str(dec.get("text") or ""),
                "quote": str(dec.get("quote") or "")[:300 if full_decisions else 180],
                "quote_source": dec.get("quote_source", ""),
            }
            links = dec.get("links") or {}
            resolved_plan_refs = []
            if resolve_refs:
                for pr in links.get("plan_refs") or []:
                    resolved_plan_refs.append(
                        self._resolve_event_plan_ref(conn, int(pr["doc_id"]), int(pr["article_seq"]), warnings)
                    )
            d_item["links"] = {
                "plan_refs": resolved_plan_refs,
                "sector_ids": links.get("sector_ids") or [],
                "canonical_ids": links.get("canonical_ids") or [],
                "macro_ids": links.get("macro_ids") or [],
            }
            decisions_out.append(d_item)

        ev_obj: Dict[str, Any] = {
            "id": ev_id,
            "layer": row["layer"],
            "type": row["type"],
            "title": row["title"],
            # 严格分列 events 三日期，绝无虚构 pass_date
            "date_start": row["date_start"],
            "date_end": row["date_end"],
            "release_date": row["release_date"],
            "organizer": row["organizer"],
            "level": row["level"],
            "region_code": row["region_code"],
            "doc_no": row["doc_no"],
            "status": row["status"],
            "is_external_shock": is_shock,
            "scope": "external_shock_band" if is_shock else "domestic_policy",
            "is_baseline": bool(row["is_baseline"]),
            "topics": json.loads(row["topics_json"] or "[]"),
            "tags": json.loads(row["tags_json"] or "[]"),
            "decisions_total": len(decisions_raw),
            "decisions": decisions_out,
            "deep_link": self._deep_link({"mode": "events", "ev": ev_id}),
        }
        metrics = json.loads(row["metrics_json"] or "[]")
        if metrics:
            ev_obj["metrics"] = metrics if full_decisions else metrics[:6]
        if full_decisions:
            ev_obj["source"] = json.loads(row["source_json"] or "{}")
            ev_obj["note"] = row["note"]
        return ev_obj

    # ═══════════════════════════════════════════════════════════════════════
    # Resource 1: tgp://meta/catalog
    # ═══════════════════════════════════════════════════════════════════════

    def get_catalog(self) -> Dict[str, Any]:
        warnings = WarningCollector()
        build_info = self._meta("build_info", {}) or {}
        plans_tax = self._meta("plans_taxonomy", {}) or {}
        sec_tax = self._meta("sector_taxonomy", {}) or {}
        macro_meta = self._meta("macro_meta", {}) or {}
        ev_meta = self._meta("event_meta", {}) or {}

        return self._finalize(
            {
                "name": "TheGreatPlan 五年规划通本地只读知识库",
                "build_info": build_info,
                "plans_cycles": [c["id"] for c in plans_tax.get("cycles", [])],
                "plans_levels": [l["id"] for l in plans_tax.get("levels", [])],
                "sectors_l1": [
                    {
                        "id": t["id"],
                        "code": t["code"],
                        "name": t["name"],
                        "pillar_id": t["pillar_id"],
                        "regionally_bounded": bool(t.get("regionally_bounded")),
                    }
                    for t in sec_tax.get("taxonomy", [])
                ],
                "macro_regions": [r["id"] for r in macro_meta.get("regions", [])],
                "macro_indicators_count": len(macro_meta.get("indicators", [])),
                "event_topics": [{"id": t["id"], "label": t["label"]} for t in ev_meta.get("topics", [])],
                "redlines": [
                    "W_5TH_ECON_CENSUS",
                    "W_MACRO_CALIBER_BREAK",
                    "W_NX_FISCAL_NULL",
                    "W_XJ_COMMUNIQUE_ONLY",
                    "W_SN_NO_PROVINCIAL_SPECIAL",
                    "W_DOC13_STALE_PENDING_OCR",
                    "W_ABRIDGED_SOURCE",
                    "W_EXTERNAL_SHOCK_ISOLATED",
                    "W_CALENDAR_CONVENTION",
                    "W_ARTICLE_NUM_AMBIGUOUS",
                    "W_MARINE_LQ_DENOM",
                ],
            },
            warnings,
        )

    # ═══════════════════════════════════════════════════════════════════════
    # Resource 2: tgp://doc/{doc_id}/outline
    # ═══════════════════════════════════════════════════════════════════════

    def get_doc_outline(self, doc_id: int | str) -> Dict[str, Any]:
        warnings = WarningCollector()
        with self._open_conn() as conn:
            row = self._resolve_doc_row(conn, doc_id)
            if not row:
                return self._finalize(
                    {
                        "found": False,
                        "error": "not_found",
                        "doc_id": str(doc_id),
                        "message": f"未找到文档 {doc_id}" + ("（plans.json 缺 id=62）" if str(doc_id).strip() == "62" else ""),
                    },
                    warnings,
                )
            did = int(row["id"])
            self._warn_doc_caveats(row, warnings)
            self._warn_region_caveats(row["region_code"], warnings, check_nx=True)

            arts = conn.execute(
                "SELECT article_idx, article_num, kind, no, title, grp, char_count FROM articles WHERE doc_id = ? ORDER BY article_idx ASC",
                (did,),
            ).fetchall()

            doc_info = self._doc_summary_dict(row)
            doc_info["source_name"] = row["source_name"]
            doc_info["source_url"] = row["source_url"]
            doc_info["source_note"] = row["source_note"]
            doc_info["counterparts"] = json.loads(row["counterparts_json"] or "[]")
            doc_info["supplements_count"] = len(json.loads(row["supplements_json"] or "[]"))
            doc_info["out_degree"] = int(row["out_degree"] or 0)
            doc_info["in_degree"] = int(row["in_degree"] or 0)

            return self._finalize(
                {
                    "found": True,
                    "document": doc_info,
                    "outline": [
                        {
                            "article_idx": int(a["article_idx"]),
                            "article_num": a["article_num"],
                            "kind": a["kind"],
                            "no": a["no"],
                            "title": a["title"],
                            "char_count": int(a["char_count"] or 0),
                        }
                        for a in arts
                    ],
                },
                warnings,
                list_key="outline",
            )

    # ═══════════════════════════════════════════════════════════════════════
    # Resource 3: tgp://region/{region_code}/dossier
    # ═══════════════════════════════════════════════════════════════════════

    def get_region_dossier(self, region_code: str) -> Dict[str, Any]:
        warnings = WarningCollector()
        rc = normalize_region(region_code)
        if not rc:
            return self._finalize(
                {
                    "found": False,
                    "error": "unknown_region",
                    "input": region_code,
                    "valid_region_codes": list(CODE_TO_ZH.keys()),
                },
                warnings,
            )

        self._warn_region_caveats(rc, warnings, check_nx=True, check_xj_evolution=True, check_sn_special=True)

        with self._open_conn() as conn:
            reg_row = conn.execute("SELECT * FROM regions WHERE region_code = ?", (rc,)).fetchone()
            docs_15 = conn.execute(
                "SELECT id, level, title, display_title, doc_no, release_date, sign_date, publish, article_count, is_abridged, abridged_reason, indicator_coverage_status, source_note FROM documents WHERE region_code = ? AND cycle = '15th' ORDER BY level ASC, id ASC",
                (rc,),
            ).fetchall()
            for d in docs_15:
                self._warn_doc_caveats(d, warnings)

            top_sectors = conn.execute(
                """
                SELECT sector_id, sector_code, sector_name, priority_tier, priority_rank,
                       budget_share, policy_lq, lq_badge, fiscal_weighted_score, ln_highest_layer
                FROM province_sector_matrix
                WHERE region_code = ?
                ORDER BY priority_rank ASC, fiscal_weighted_score DESC
                LIMIT 8
                """,
                (rc,),
            ).fetchall()
            if any(s["sector_id"] == "marine_econ" for s in top_sectors):
                self._warn_marine_econ(warnings)

            ev_row = conn.execute("SELECT * FROM advice_evolution WHERE region_code = ?", (rc,)).fetchone()
            item_counts = conn.execute(
                "SELECT item_type, COUNT(*) AS cnt FROM sector_items WHERE region_code = ? GROUP BY item_type",
                (rc,),
            ).fetchall()
            ind_cnt = int(
                conn.execute("SELECT COUNT(*) FROM indicator_records WHERE region_code = ?", (rc,)).fetchone()[0]
            )

            dossier: Dict[str, Any] = {
                "found": True,
                "region": {
                    "region_code": rc,
                    "region_name": reg_row["region_name"] if reg_row else region_code_to_zh(rc),
                    "level": reg_row["level"] if reg_row else "",
                    "macro_region": reg_row["macro_region"] if reg_row else "",
                    "has_macro_series": bool(reg_row["has_macro_series"]) if reg_row else False,
                    "gdp_2025_yi": reg_row["gdp_2025_yi"] if reg_row else None,
                    "fiscal_rev_2025_yi": reg_row["fiscal_rev_2025_yi"] if reg_row else None,
                    "fiscal_exp_2025_yi": reg_row["fiscal_exp_2025_yi"] if reg_row else None,  # 宁夏严保 None
                    "fiscal_exp_status": reg_row["fiscal_exp_status"] if reg_row else None,
                    "capacity_tier": reg_row["capacity_tier"] if reg_row else None,
                    "capacity_index": reg_row["capacity_index"] if reg_row else None,
                },
                "docs_15th": [
                    {
                        "id": int(d["id"]),
                        "level": d["level"],
                        "display_title": d["display_title"],
                        "doc_no": d["doc_no"],
                        "release_date": d["release_date"],
                        "sign_date": d["sign_date"],
                        "publish": d["publish"],
                        "article_count": int(d["article_count"] or 0),
                        "indicator_coverage_status": d["indicator_coverage_status"] or "",
                        "deep_link": self._deep_link({"doc": int(d["id"])}),
                    }
                    for d in docs_15
                ],
                "top_sectors": [dict(s) for s in top_sectors],
                "sector_items_counts": {str(r["item_type"]): int(r["cnt"]) for r in item_counts},
                "indicator_records_count": ind_cnt,
                "advice_evolution": (
                    {
                        "advice_doc_id": ev_row["advice_doc_id"],
                        "outline_doc_id": ev_row["outline_doc_id"],
                        "advice_completeness": ev_row["advice_completeness"],
                        "expansion_ratio": ev_row["expansion_ratio"],
                        "upgraded_l1_count": ev_row["upgraded_l1_count"],
                        "added_l1_count": ev_row["added_l1_count"],
                        "added_l2_total": ev_row["added_l2_total"],
                        "newly_quantified_indicators": ev_row["newly_quantified_indicators"],
                    }
                    if ev_row
                    else None
                ),
                "deep_link": self._deep_link({"mode": "macro", "mreg": rc}) if (reg_row and reg_row["has_macro_series"]) else self._deep_link({"mode": "sectors"}),
            }

            return self._finalize(dossier, warnings, list_key="docs_15th")
