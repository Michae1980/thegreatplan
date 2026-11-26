#!/usr/bin/env python3
"""校验「五年规划通」(fiveplan-site) 构建产物完整性、无悬空衔接、无隐私路径泄露。"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


def main() -> None:
    errors: list[str] = []
    warnings: list[str] = []

    index_html = SITE / "index.html"
    index_js_path = SITE / "data" / "index.js"
    if not index_html.exists():
        errors.append("Missing site/index.html")
    if not index_js_path.exists():
        errors.append("Missing site/data/index.js")
    if errors:
        print(json.dumps({"errors": errors}, ensure_ascii=False, indent=2))
        raise SystemExit(1)

    raw_js = index_js_path.read_text(encoding="utf-8")
    m = re.search(r"window\.FIVEPLAN_INDEX\s*=\s*(\{.*\})\s*;?\s*$", raw_js, re.S)
    if not m:
        raise SystemExit("Failed to parse window.FIVEPLAN_INDEX from site/data/index.js")
    data = json.loads(m.group(1))

    docs = data.get("documents", [])
    links = data.get("doc_links", [])
    doc_ids = {d["id"] for d in docs}

    # 1) 悬空衔接
    dangling_links = 0
    for e in links:
        if e["from_doc_id"] not in doc_ids or e["to_doc_id"] not in doc_ids:
            dangling_links += 1
    if dangling_links:
        errors.append(f"Found {dangling_links} dangling doc_links")

    # 2) 分片完整性
    missing_docs = 0
    for d in docs:
        if not (SITE / "data" / "docs" / f"doc_{d['id']}.js").exists():
            missing_docs += 1
    if missing_docs:
        errors.append(f"Missing {missing_docs} per-doc JS files")

    ft_shards = data.get("meta", {}).get("ft_shards", [])
    missing_shards = 0
    for sh in ft_shards:
        if not (SITE / "data" / sh["file"]).exists():
            missing_shards += 1
    if missing_shards:
        errors.append(f"Missing {missing_shards} fulltext shards")

    # 3) 隐私泄露（绝对路径）
    privacy_leaks = 0
    for p in (index_html, index_js_path):
        txt = p.read_text(encoding="utf-8")
        if "/Users/" in txt or "/home/" in txt:
            privacy_leaks += 1
            errors.append(f"Privacy leak in {p.relative_to(ROOT)}")

    # 4) 首页动态 doc_query 全部可解析
    news = data.get("home_news", [])
    unresolved_news = []
    for item in news:
        dq = item.get("doc_query")
        if dq:
            if not any(dq in (d["title"] or "") or dq == d.get("display_title") for d in docs):
                unresolved_news.append(dq)
    if unresolved_news:
        errors.append(f"Unresolved home_news doc_query: {unresolved_news}")

    # 5) 术语与品牌一致性（模板不得残留法律域术语）
    html_txt = index_html.read_text(encoding="utf-8")
    legacy_terms = ["cnlaw", "CNLAW", "中国法规通", "司法解释", "民法典", "效力层级"]
    for term in legacy_terms:
        if term in html_txt:
            errors.append(f"Legacy term '{term}' remains in index.html")

    # 6) 期次档案完整性（一五到十五五共 15 期）
    topics = data.get("taxonomy", {}).get("topics", [])
    if len(topics) != 15:
        errors.append(f"Cycle archive count = {len(topics)}, expected 15")
    labels = {t["label"] for t in topics}
    for want in ["一五", "九五", "十五", "十一五", "十四五", "十五五"]:
        if want not in labels:
            errors.append(f"Cycle label missing: {want}")

    # 7) 卡片必填字段
    for d in docs:
        for k in ("framework", "domain", "title", "display_title", "series_badge", "revision_badge",
                  "pub_date", "issuer", "status", "region", "topic_label", "summary", "source_name", "source_url"):
            if k not in d:
                errors.append(f"doc {d.get('id')} missing field: {k}")
                break

    # 8) 全文收录的文档必须有章条
    for d in docs:
        if d["status"] == "in_force" and d["article_count"] == 0:
            errors.append(f"doc {d['id']} marked in_force but has 0 articles")

    report = {
        "site_dir": "site/",
        "documents": len(docs),
        "connected": data["meta"]["connected_doc_count"],
        "articles": data["meta"]["article_count"],
        "doc_links": len(links),
        "ft_shards": len(ft_shards),
        "cycles": len(topics),
        "missing_docs": missing_docs,
        "missing_shards": missing_shards,
        "dangling_links": dangling_links,
        "privacy_leaks": privacy_leaks,
        "errors": len(errors),
        "warnings": len(warnings),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if errors:
        print("ERROR DETAILS:", errors)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
