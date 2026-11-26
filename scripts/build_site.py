#!/usr/bin/env python3
"""构建「五年规划通」(fiveplan-site) 静态离线站点与规划衔接知识网络。

读取 data/plans.json（由 scripts/parse_corpus.py 生成），
产出 site/index.html、site/data/index.js、docs/ 分片、ft/ 全文检索分片与 PWA 资产。
"""
from __future__ import annotations

import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
DATA_OUT = SITE / "data"
TEMPLATE = ROOT / "prototype" / "template.html"
CORPUS = ROOT / "data" / "plans.json"

CN_NUM = "一二三四五六七八九十"

CITE_RE = re.compile(r"《([^》\n]{4,64})》")


def norm_title(s: str) -> str:
    s = (s or "").replace("《", "").replace("》", "").replace("〈", "").replace("〉", "")
    return re.sub(r"[\s\u3000]+", "", s)


def strip_paren(s: str) -> str:
    return re.sub(r"[（(].*?[）)]", "", s or "").strip()


def make_display_title(t: str) -> str:
    t = (t or "").strip()
    # 压缩重复空格（PDF 提取常带全角空格）
    t = re.sub(r"[ \t\u3000]+", " ", t)
    return t


PAGE_NOISE_PAT = re.compile(
    r"门户网站|www\.|时间：|来源[:：]|分享|【打印】|打印\s*$|字号|字体|日期：\s*\d|目\s*录|当前位置|责任编辑|扫一扫|相关阅读"
)


def clean_text_noise(s: str) -> str:
    """去除 PDF 私有区字体字符（如山东目录点线）与控制字符"""
    return re.sub(r"[\U00100000-\U0010FFFD\x00-\x08\x0b\x0c\x0e-\x1f]", "", s or "")


def make_summary(preamble: list, arts: list[dict]) -> str:
    cand = ""
    for p in (preamble or []):
        txt = re.sub(r"\s+", " ", clean_text_noise(p)).strip()
        if len(txt) >= 30 and not PAGE_NOISE_PAT.search(txt):
            cand = txt
            break
    if not cand and arts:
        cand = re.sub(r"\s+", " ", (arts[0].get("text") or "")).strip()
    if len(cand) > 130:
        cut = cand[:130]
        for sep in ("。", "；", "，"):
            i = cut.rfind(sep)
            if i >= 60:
                return cut[: i + 1]
        return cut + "…"
    return cand


def build_pwa_assets() -> None:
    icon_svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#b45309"/>
      <stop offset="100%" stop-color="#d97706"/>
    </linearGradient>
  </defs>
  <rect width="64" height="64" rx="14" fill="url(#g)"/>
  <text x="32" y="43" text-anchor="middle" fill="#ffffff" font-size="30" font-weight="700"
        font-family="-apple-system,BlinkMacSystemFont,PingFang SC,Microsoft YaHei,sans-serif">规</text>
</svg>
"""
    manifest = {
        "name": "五年规划通 · 中国历次五年计划（规划）文件知识库",
        "short_name": "五年规划通",
        "start_url": "./index.html",
        "display": "standalone",
        "background_color": "#f8f6f1",
        "theme_color": "#b45309",
        "icons": [{"src": "./icon.svg", "sizes": "any", "type": "image/svg+xml"}],
    }
    sw_js = """const CACHE = "fiveplan-v1";
self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(["./", "./index.html", "./data/index.js", "./icon.svg"])));
  self.skipWaiting();
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET") return;
  e.respondWith(
    caches.match(e.request).then(hit => hit || fetch(e.request).then(res => {
      if (res && res.status === 200 && res.type === "basic") {
        const clone = res.clone();
        caches.open(CACHE).then(c => c.put(e.request, clone));
      }
      return res;
    }).catch(() => hit))
  );
});
"""
    (SITE / "icon.svg").write_text(icon_svg, encoding="utf-8")
    (SITE / "manifest.webmanifest").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (SITE / "sw.js").write_text(sw_js, encoding="utf-8")


def main() -> None:
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    cycles: list[dict] = corpus["cycles"]
    levels: list[dict] = corpus["levels"]
    departments: list[dict] = corpus["departments"]
    raw_docs: list[dict] = corpus["docs"]

    LEVEL_RANK = {x["id"]: x["rank"] for x in levels}
    CYCLE_LABEL = {c["id"]: c["label"] for c in cycles}
    DOC_STATUS = {"full": "in_force", "archive": "upcoming"}

    for d in raw_docs:
        arts = d.get("articles") or []
        d["status_full"] = "full" if arts else "archive"
        d["preamble"] = [clean_text_noise(x) for x in (d.get("preamble") or [])]
        for i, a in enumerate(arts, 1):
            a["seq"] = i
            a["links"] = []
            a["text"] = clean_text_noise(re.sub(r"[ \t\u3000]+\n", "\n", a.get("text") or "")).strip()

    # ---------- 1) 按期次构建别名表（用于序言依据与正文提及解析） ----------
    alias_by_cycle: dict[str, dict[str, int]] = defaultdict(dict)
    for d in raw_docs:
        cyc = d.get("cycle", "15th")
        did = d["id"]
        amap = alias_by_cycle[cyc]
        for v in {norm_title(d.get("title") or ""), norm_title(d.get("name") or ""),
                  strip_paren(norm_title(d.get("title") or ""))}:
            if len(v) >= 6 and v not in amap:
                amap[v] = did

    def resolve_ref(raw: str, cyc: str) -> int | None:
        amap = alias_by_cycle.get(cyc, {})
        for c in (norm_title(raw), strip_paren(norm_title(raw))):
            if len(c) >= 6 and c in amap:
                return amap[c]
        return None

    # ---------- 2) 衔接网络（按期次隔离 + 序言原文核验 + 正文提及入图） ----------
    edges: dict[tuple[int, int], dict] = {}
    raw_link_count = 0
    tier_rank = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}

    def upsert_edge(fid: int, tid: int, rel: str, tier: str, score: int, note: str, pair: dict | None = None) -> None:
        nonlocal raw_link_count
        if fid == tid or not fid or not tid:
            return
        key = (fid, tid)
        rec = edges.get(key)
        if not rec:
            rec = {"from_doc_id": fid, "to_doc_id": tid, "rel_kind": rel, "tier": tier,
                   "score": score, "count": 0, "pairs": [], "_seen": set()}
            edges[key] = rec
        rec["count"] += 1
        raw_link_count += 1
        if tier_rank[tier] < tier_rank[rec["tier"]]:
            rec["tier"], rec["rel_kind"], rec["score"] = tier, rel, max(rec["score"], score)
        else:
            rec["score"] = max(rec["score"], score)
        if pair:
            pkey = (pair.get("from_seq", 0), pair.get("to_seq", 0), pair.get("to_art_no", ""))
            if pkey not in rec["_seen"] and len(rec["pairs"]) < 6:
                rec["_seen"].add(pkey)
                rec["pairs"].append(pair)

    def art_pair(src: dict, note: str) -> dict:
        arts = src.get("articles") or []
        first = arts[0] if arts else {}
        return {"from_art_no": first.get("no", "序言"), "from_seq": first.get("seq", 1),
                "to_art_no": "全文", "to_seq": 1, "note": note}

    BASIS_RE = re.compile(r"(?:根据|依据)[^。\n]{0,120}")

    # 2a. 文本核验驱动：扫描序言/首章中的“根据/依据《...》”建立 L1 编制依据
    for d in raw_docs:
        cyc = d.get("cycle", "15th")
        did = d["id"]
        head_txt = "\n".join(d.get("preamble") or []) + "\n" + ((d.get("articles") or [{}])[0].get("text", "")[:800])
        for bm in BASIS_RE.finditer(head_txt):
            clause = bm.group(0)
            for cm in CITE_RE.finditer(clause):
                raw_ref = cm.group(1)
                tid = resolve_ref(raw_ref, cyc)
                if tid and tid != did:
                    upsert_edge(
                        tid, did, "basis", "L1", 96,
                        f"序言原文明示根据《{raw_ref}》编制／制定",
                        art_pair(d, f"序言原文：{clause[:90]}"),
                    )

    # 2b. 正文提及抽取（L5）：不再过滤“中共”开头，同时写入章条抽屉与 doc_links
    for d in raw_docs:
        cyc = d.get("cycle", "15th")
        did = d["id"]
        for a in d.get("articles") or []:
            text = a.get("text") or ""
            if "《" not in text:
                continue
            seen_in_art: set[int] = set()
            for m in CITE_RE.finditer(text):
                raw_ref = m.group(1)
                if len(raw_ref) < 6:
                    continue
                tid = resolve_ref(raw_ref, cyc)
                if not tid or tid == did or tid in seen_in_art:
                    continue
                seen_in_art.add(tid)
                if len(a["links"]) < 8:
                    a["links"].append({
                        "doc_id": tid, "tier": "L5",
                        "target_art_no": "全文", "target_seq": 1,
                        "note": f"正文提及《{raw_ref}》",
                    })
                upsert_edge(
                    did, tid, "mentions", "L5", 52,
                    f"正文提及《{raw_ref}》",
                    {"from_art_no": a.get("no", f"第{a['seq']}章"), "from_seq": a["seq"],
                     "to_art_no": "全文", "to_seq": 1, "note": f"正文提及《{raw_ref}》"},
                )

    # 2c. 按期次分组构建体系性上下衔接（避免跨期串线，且如实标注体系关系 vs 序言明示）
    docs_by_cycle: dict[str, list[dict]] = defaultdict(list)
    for d in raw_docs:
        docs_by_cycle[d.get("cycle", "15th")].append(d)

    for cyc, cdocs in docs_by_cycle.items():
        by_level: dict[str, list[dict]] = defaultdict(list)
        by_region_outline: dict[str, dict] = {}
        for d in cdocs:
            by_level[d["level"]].append(d)
            if d["level"] == "provincial_outline":
                by_region_outline[d["region"]] = d

        central_advice = next((d for d in cdocs if d["level"] == "central_advice"), None)
        national_outline = next((d for d in cdocs if d["level"] == "national_outline"), None)

        # 省级建议 → 同省纲要（若序言未明示，补录体系依据并如实注明）
        for adv in by_level.get("provincial_advice", []):
            ol = by_region_outline.get(adv["region"])
            if ol and (adv["id"], ol["id"]) not in edges:
                upsert_edge(adv["id"], ol["id"], "basis", "L1", 92,
                            f"体系依据：{ol['name']}承接{adv['name']}编制",
                            art_pair(ol, f"体系依据：同省规划纲要承接《{adv['title']}》编制"))

        # 省级纲要 → 省级专项（仅补录未通过序言明示命中的档案待补件）
        for sp in by_level.get("provincial_special", []):
            ol = by_region_outline.get(sp.get("region"))
            if ol and (ol["id"], sp["id"]) not in edges:
                note = ("待核实：扫描版全文未提取，依据发布机关与文号判定承接关系"
                        if sp["status_full"] == "archive"
                        else f"体系依据：同省专项规划承接《{ol['name']}》")
                upsert_edge(ol["id"], sp["id"], "basis", "L1", 90, note,
                            {"from_art_no": "档案" if sp["status_full"] == "archive" else "序言",
                             "from_seq": 0 if sp["status_full"] == "archive" else 1,
                             "to_art_no": "全文", "to_seq": 1, "note": note})

        # 承接贯彻（L2）：中央建议 → 省级建议
        for adv in by_level.get("provincial_advice", []):
            if central_advice and (central_advice["id"], adv["id"]) not in edges:
                upsert_edge(central_advice["id"], adv["id"], "carries", "L2", 88,
                            "省委建议贯彻党中央规划建议与全会精神",
                            art_pair(adv, "开篇明示：全面贯彻党中央决策部署与全会精神，就制定本省规划提出建议"))

        # 规划衔接（L3）：国家纲要 → 省级纲要（制度性上下衔接）
        for ol in by_level.get("provincial_outline", []):
            if national_outline and (national_outline["id"], ol["id"]) not in edges:
                upsert_edge(national_outline["id"], ol["id"], "aligns", "L3", 70,
                            f"{ol['region']}纲要纳入国家规划体系上下衔接",
                            {"from_art_no": "全文", "from_seq": 1, "to_art_no": "全文", "to_seq": 1,
                             "note": "制度性衔接：省级纲要落实国家纲要总体部署（非条文级引用）"})

    # ---------- 4) 组装卡片与分片 ----------
    data_out = DATA_OUT
    (data_out / "docs").mkdir(parents=True, exist_ok=True)
    (data_out / "ft").mkdir(parents=True, exist_ok=True)
    for old_ft in (data_out / "ft").glob("ft_*.js"):
        old_ft.unlink()

    ft_buckets: dict[str, list] = defaultdict(list)
    index_docs: list[dict] = []
    degree: Counter = Counter()
    for (fid, tid), rec in edges.items():
        degree[fid] += rec["count"]
        degree[tid] += rec["count"]

    total_articles = 0
    for d in raw_docs:
        did = d["id"]
        lv_id = d["level"]
        arts = d.get("articles") or []
        total_articles += len(arts)
        status_full = d.get("status_full", "full" if arts else "archive")

        doc_articles_out = []
        dept_counts: Counter = Counter()
        for a in arts:
            art_no = (a.get("no") or f"第{a['seq']}章").replace("\u3000", " ")
            grp = (a.get("group") or "").replace("\u3000", " ")
            txt = a.get("text") or ""
            art_dept = a.get("dept") or d["department"]
            dept_counts[art_dept] += 1
            doc_articles_out.append({
                "id": did * 100000 + a["seq"],
                "seq": a["seq"],
                "no": art_no,
                "heading": grp,
                "dept": art_dept,
                "text": txt,
                "links": a.get("links") or [],
            })
            if txt:
                ft_buckets[art_dept].append([did, art_no, grp, txt])

        payload = {"id": did, "preamble": d.get("preamble") or [], "articles": doc_articles_out}
        (data_out / "docs" / f"doc_{did}.js").write_text(
            "window.__fiveplanDocLoaded&&window.__fiveplanDocLoaded(%d,%s);" % (
                did, json.dumps(payload, ensure_ascii=False, separators=(",", ":"))),
            encoding="utf-8",
        )

        region = d.get("region", "全国")
        status = DOC_STATUS[status_full]
        cycle_label = CYCLE_LABEL.get(d.get("cycle", "15th"), "十五五")
        revision_badge = f"{cycle_label} · {region}"

        version_note, version_level = "", ""
        if status_full == "archive":
            version_level = "upcoming"
            version_note = "官方仅提供扫描版文本，全文待核实补充（档案信息完整）"

        total_dept_chars = sum((d.get("dept_detail") or {}).values()) or 1
        covered_domains = [d["department"]]
        for dep_id, chars in sorted((d.get("dept_detail") or {}).items(), key=lambda x: -x[1]):
            if dep_id not in covered_domains and (dept_counts[dep_id] >= 2 or chars / total_dept_chars >= 0.08):
                covered_domains.append(dep_id)

        summary_txt = make_summary(d.get("preamble"), arts)
        if not summary_txt:
            summary_txt = d["source"].get("note", "") or f"{d.get('issuer', '')}印发，档案待补充。"

        index_docs.append({
            "id": did,
            "framework": lv_id,
            "domain": d["department"],
            "covered_domains": covered_domains,
            "doc_type": lv_id,
            "title": d["title"],
            "display_title": make_display_title(d.get("name") or d["title"]),
            "series_badge": next(x["short"] for x in levels if x["id"] == lv_id),
            "revision_badge": revision_badge,
            "doc_no": d.get("doc_no") or "待核实",
            "issuer": d.get("issuer") or "待核实",
            "pub_date": d.get("publish") or "待核实",
            "effective_date": d.get("effective") or "待核实",
            "status": status,
            "region": region,
            "cycle": d.get("cycle", "15th"),
            "cycle_label": cycle_label,
            "topic_id": d.get("cycle", "15th"),
            "topic_label": cycle_label,
            "summary": summary_txt,
            "version_note": version_note,
            "version_level": version_level,
            "versions": [],
            "article_count": len(arts),
            "total_degree": degree[did],
            "authority_rank": LEVEL_RANK.get(lv_id, 9),
            "source_name": d["source"]["name"],
            "source_url": d["source"]["url"],
            "source_note": d["source"].get("note", ""),
        })

    doc_links = []
    for i, ((fid, tid), rec) in enumerate(sorted(edges.items()), 1):
        doc_links.append({
            "id": i,
            "from_doc_id": fid, "to_doc_id": tid,
            "rel_kind": rec["rel_kind"], "tier": rec["tier"],
            "score": rec["score"], "count": rec["count"],
            "pairs": rec["pairs"],
        })

    # ---------- 5) 全文检索分片（按领域分桶，每片 ≤ ~1.15 MB） ----------
    ft_shards_meta = []
    max_bytes = 1_150_000
    for dept_id, rows in sorted(ft_buckets.items()):
        chunk, chunk_bytes, part = [], 0, 0

        def flush(chunk, part, dept_id):
            sid = f"{dept_id}_{part}"
            fname = f"ft/ft_{sid}.js"
            content = 'window.__fiveplanFtShardLoaded&&window.__fiveplanFtShardLoaded("%s",%s);' % (
                sid, json.dumps(chunk, ensure_ascii=False, separators=(",", ":")))
            (data_out / fname).write_text(content, encoding="utf-8")
            ft_shards_meta.append({"id": sid, "domain": dept_id, "file": fname,
                                   "rows": len(chunk),
                                   "kb": round(len(content.encode("utf-8")) / 1024, 1)})

        for row in rows:
            sz = len(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            if chunk and chunk_bytes + sz > max_bytes:
                flush(chunk, part, dept_id)
                part += 1
                chunk, chunk_bytes = [], 0
            chunk.append(row)
            chunk_bytes += sz
        if chunk:
            flush(chunk, part, dept_id)

    # ---------- 6) 首页动态（规划时间线） ----------
    home_news = []
    for d in sorted(raw_docs, key=lambda x: x["id"]):
        for ev in d.get("events") or []:
            home_news.append({
                "category": "enacted" if ev["date"] >= "2026" else "upcoming",
                "tag": "规划进程",
                "date": ev["date"],
                "source": d.get("issuer") or d["source"]["name"],
                "title": f"《{d['name']}》：{ev['event']}",
                "summary": d.get("source", {}).get("note", "") or make_summary(d.get("preamble"), d.get("articles") or []),
                "doc_query": d["name"],
            })
    home_news.append({
        "category": "policy", "tag": "官方来源", "date": "持续更新",
        "source": "中国政府网",
        "title": "中国政府网“十五五”规划专题",
        "summary": "权威官方发布平台：中央建议、国家纲要、国务院专项规划与各地规划文件的标准文本与解读。",
        "url": "https://www.gov.cn/",
    })
    # 事件排序（日期升序展示进程感）
    def news_sort_key(n):
        try:
            return (0, n["date"]) if re.match(r"^\d{4}-\d{2}-\d{2}$", n["date"]) else (1, "")
        except Exception:
            return (2, "")
    home_news.sort(key=news_sort_key)

    # ---------- 7) 汇总输出 index.js ----------
    connected_count = sum(1 for d in index_docs if d["total_degree"] > 0)
    index_payload = {
        "meta": {
            "built_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "document_count": len(index_docs),
            "article_count": total_articles,
            "raw_link_count": raw_link_count,
            "doc_link_count": len(doc_links),
            "connected_doc_count": connected_count,
            "ft_shards": ft_shards_meta,
        },
        "taxonomy": {
            "frameworks": [{"id": x["id"], "label": x["label"], "short": x["short"]} for x in levels],
            "domains": [{"id": x["id"], "label": x["label"], "short": x["short"]} for x in departments],
            "topics": [{"id": c["id"], "label": c["label"], "full": c["full"],
                        "period": c["period"], "status": c["status"], "note": c["note"]} for c in cycles],
            "statuses": [
                {"id": "in_force", "label": "全文收录"},
                {"id": "upcoming", "label": "档案待补"},
            ],
        },
        "home_news": home_news,
        "hot_queries": ["十五五 现代化产业体系", "人工智能+ 行动", "粤港澳大湾区 纲要", "新质生产力 科技", "共同富裕 民生", "碳达峰 绿色"],
        "documents": index_docs,
        "doc_links": doc_links,
    }
    index_js = "window.FIVEPLAN_INDEX=" + json.dumps(index_payload, ensure_ascii=False, separators=(",", ":")) + ";"
    (data_out / "index.js").write_text(index_js, encoding="utf-8")

    if TEMPLATE.exists():
        shutil.copy2(TEMPLATE, SITE / "index.html")
    build_pwa_assets()

    stats = {
        "site_dir": "site/",
        "documents": len(index_docs),
        "connected": connected_count,
        "articles": total_articles,
        "doc_links": len(doc_links),
        "tiers": dict(Counter(e["tier"] for e in doc_links)),
        "rel_kinds": dict(Counter(e["rel_kind"] for e in doc_links)),
        "ft_shards": len(ft_shards_meta),
        "ft_max_shard_kb": max((s["kb"] for s in ft_shards_meta), default=0),
        "index_js_kb": round(len(index_js.encode("utf-8")) / 1024, 1),
    }
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
