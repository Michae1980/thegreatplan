#!/usr/bin/env python3
"""「五年规划通」P3/P4 轻量采集辅助 CLI（零外部依赖）。

提供周/月/季/年度采集待办清单生成、官网直连渠道轻量探测去重（probe）、
固定8段季度简报草稿生成（brief）、符合 Schema 的事件草稿脚手架（scaffold），
以及事件库五层与闭环矩阵自检审计（audit）。
"""
from __future__ import annotations

import argparse
import json
import re
import ssl
import urllib.request
from collections import Counter
from datetime import date, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
EVENTS_PATH = ROOT / "data" / "events.json"
MACRO_PATH = ROOT / "data" / "macro.json"
BRIEFS_DIR = ROOT / "data" / "briefs"

STAGES = ("proposal", "policy", "funding", "data")
STAGE_LABELS = {
    "proposal": "高层提出",
    "policy": "文件与法规",
    "funding": "资金项目",
    "data": "数据验证",
}
STATE_LABELS = {
    "none": "未见动作",
    "acted": "已有动作",
    "confirmed": "数据印证",
    "diverged": "数据背离",
}
LAYERS = ("A", "B", "C", "D", "E")
EVENT_TYPES = ("meeting", "conference", "policy", "law", "funding", "data_release", "revision")

CADENCE_CHANNELS = {
    "weekly": {
        "title": "每周轻扫（建议每周一 · 含国家新专项规划与重大工程）",
        "layers": ["A", "B", "C"],
        "sources": [
            ("国务院政策文件库（含国发/部门文件）", "https://www.gov.cn/zhengce/zhengcewenjianku/", "重点捕获国家级「十五五」新专项规划（双库分流：全文入 plans.json + B 层事件）、重大工程/特别国债与核心行动方案（C 层）"),
            ("国家发改委规范性文件与投资司", "https://www.ndrc.gov.cn/xxgk/zcfb/ghxwj/", "B/C 层规划管理办法、价格/投资/两重两新配套细则"),
            ("国新办新闻发布会", "http://www.scio.gov.cn/", "A/C 层权威政策解读与发布（WAF拦截时改用搜索核验）"),
            ("国务院常务会议通稿", "https://www.gov.cn/yaowen/liebiao/", "A 层仅录可挂接五年规划与重大工程部署的条目"),
            ("全国人大/司法部法规库", "https://flk.npc.gov.cn/", "B/C 层新出台法律与行政法规（省级新专项留至季度定向查）"),
        ],
    },
    "monthly": {
        "title": "每月宏观异动与资金巡检（方案 A：建议每月 18 日前后 · 不录常规月报）",
        "layers": ["C", "D"],
        "sources": [
            ("央行金融统计与 LPR", "https://www.pbc.gov.cn/zhengcehuobisi/125207/125213/125440/3876551/index.html", "仅在 LPR 实际发生下调或上调时建档；维持不变不录事件"),
            ("国家统计局月度异动复核", "https://www.stats.gov.cn/sj/zxfb/", "不录常规月度 CPI/PPI/运行流水；仅当出现统计口径修订或红灯指标（固投/房地产投资）明显拐点时单条录入"),
            ("发改委与财政部重大资金批复", "https://www.ndrc.gov.cn/xxgk/zcfb/ghxwj/", "超长期特别国债、中央预算内投资与重大工程资金下达（C 层）"),
        ],
    },
    "quarterly": {
        "title": "每季度深度复盘与全口径宏观主更新（1、4、7、10 月下旬）",
        "layers": ["A", "B", "D", "E"],
        "sources": [
            ("国家统计局季度 GDP 与省级运行", "https://www.stats.gov.cn/sj/zxfb/", "季度宏观主更新（同步更新 macro.json 与 events.json；2 月衔接年度统计公报）"),
            ("政治局经济形势会议与央行货币政策例会", "https://www.news.cn/", "A 层季度宏观定调与最新部署"),
            ("省级新发布十五五专项规划定向抽查", "https://www.gov.cn/", "按季定向核查空白省区（如陕西）及重点省市新印发专项规划并录入 plans.json / B 层"),
            ("美联储 FOMC 议息声明（external_shock）", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", "外部冲击窄带监测（GLOBAL），不入国内闭环"),
            ("闭环看板人工复判与简报归档", "data/briefs/", "逐项更新 loop_status 强证据并新增 YYYYQn.md 季度简报"),
        ],
    },
    "annual": {
        "title": "年度固定节点（1 月日历预排 / 约 6 月审计 / 12 月 CEWC 后复审议题）",
        "layers": ["A", "B", "D", "E"],
        "sources": [
            ("统计局与主办方年度预告日历", "https://www.stats.gov.cn/", "1 月校对当年 calendar[] 惯例日期"),
            ("审计署年度审计工作报告", "https://www.audit.gov.cn/n5/n26/index.html", "约 6 月前后跟进预算与规划执行评估"),
            ("中央经济工作会议（CEWC）", "https://www.news.cn/", "12 月后复审 topics[] 9 项跨行业议题表"),
        ],
    },
}

PROBE_TARGETS = [
    {
        "id": "gov_policy_lib",
        "name": "国务院政策文件库（sousuo JSON）",
        "cadences": ("weekly", "quarterly"),
        "kind": "gov_json",
        "url": "https://sousuo.www.gov.cn/search-gov/data?t=zhengcelibrary&q=&timetype=timeqb&sortType=1&searchfield=title&p=1&n=10",
    },
    {
        "id": "stats_zxfb",
        "name": "国家统计局最新发布",
        "cadences": ("monthly", "quarterly"),
        "kind": "html_stats",
        "url": "https://www.stats.gov.cn/sj/zxfb/",
    },
    {
        "id": "ndrc_ghxwj",
        "name": "国家发改委规范性文件",
        "cadences": ("weekly", "monthly"),
        "kind": "html_ndrc",
        "url": "https://www.ndrc.gov.cn/xxgk/zcfb/ghxwj/",
    },
    {
        "id": "pbc_lpr",
        "name": "人民银行 LPR 公告专栏",
        "cadences": ("monthly", "quarterly"),
        "kind": "html_pbc_lpr",
        "url": "https://www.pbc.gov.cn/zhengcehuobisi/125207/125213/125440/3876551/index.html",
    },
    {
        "id": "audit_reports",
        "name": "审计署报告及解读专栏",
        "cadences": ("quarterly", "annual"),
        "kind": "html_audit",
        "url": "https://www.audit.gov.cn/n5/n26/index.html",
    },
    {
        "id": "fomc_press",
        "name": "美联储 FOMC 声明日历（external_shock）",
        "cadences": ("quarterly", "annual"),
        "kind": "html_fomc",
        "url": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
    },
]


def load_events() -> dict:
    if not EVENTS_PATH.exists():
        raise FileNotFoundError(f"Missing {EVENTS_PATH}")
    return json.loads(EVENTS_PATH.read_text(encoding="utf-8"))


def infer_cadences(ref: date) -> list[str]:
    hits: list[str] = []
    if ref.weekday() == 0:
        hits.append("weekly")
    if 17 <= ref.day <= 21:
        hits.append("monthly")
    if ref.month in (1, 4, 7, 10) and ref.day >= 20:
        hits.append("quarterly")
    if ref.month == 1 and ref.day <= 15:
        hits.append("annual")
    return hits


def project_upcoming_30d(ev_data: dict, ref: date) -> list[dict]:
    ref_iso = ref.isoformat()
    cutoff_iso = (ref + timedelta(days=30)).isoformat()
    real_events = ev_data.get("events", [])
    real_keys = {
        (str(e.get("date_start", ""))[:7], e.get("layer"), e.get("type"))
        for e in real_events
    }
    out: list[dict] = []
    for e in real_events:
        ds = e.get("date_start", "")
        if e.get("status") == "planned" and ref_iso < ds <= cutoff_iso:
            out.append({
                "id": e["id"],
                "date": ds,
                "layer": e["layer"],
                "title": e["title"],
                "note": e.get("note") or "已录入计划中事件",
                "source_type": "real_planned",
            })

    seen_ym: set[tuple[int, int]] = set()
    for off in range(1, 31):
        d = ref + timedelta(days=off)
        seen_ym.add((d.year, d.month))
    for yy, mm in sorted(seen_ym):
        ym = f"{yy:04d}-{mm:02d}"
        cand = f"{ym}-15"
        if not (ref_iso < cand <= cutoff_iso):
            continue
        for cal in ev_data.get("calendar", []):
            if mm not in (cal.get("expected_months") or []):
                continue
            if (ym, cal.get("layer"), cal.get("type")) in real_keys:
                continue
            out.append({
                "id": f"virt-{cal['id']}-{ym}",
                "date": f"{yy}年{mm}月（预计）",
                "layer": cal.get("layer"),
                "title": str(cal.get("title_tpl", "")).replace("{year}", str(yy)),
                "note": cal.get("note") or "历年惯例，以当年官方发布为准。",
                "source_type": "calendar_projected",
            })
    return out


def build_checklist(cadence: str, ref_str: str) -> dict:
    ref = date.fromisoformat(ref_str)
    ev_data = load_events()
    ref_iso = ref.isoformat()
    matched = infer_cadences(ref) if cadence == "auto" else [cadence]
    active_keys = matched if matched else list(CADENCE_CHANNELS.keys())

    overdue_planned = [
        {
            "id": e["id"],
            "date_start": e["date_start"],
            "layer": e["layer"],
            "title": e["title"],
        }
        for e in ev_data.get("events", [])
        if e.get("status") == "planned" and e.get("date_start", "") < ref_iso
    ]
    upcoming_30d = project_upcoming_30d(ev_data, ref)

    return {
        "ref_date": ref_iso,
        "requested_cadence": cadence,
        "matched_cadences": matched,
        "channels": [
            {"cadence": k, **CADENCE_CHANNELS[k]}
            for k in active_keys
            if k in CADENCE_CHANNELS
        ],
        "overdue_planned": overdue_planned,
        "upcoming_30d": upcoming_30d,
    }


def format_checklist_md(payload: dict) -> str:
    lines = [
        f"# 政策动态采集待办清单（基准日：{payload['ref_date']}）",
        "",
        f"- 请求节律：`{payload['requested_cadence']}` ｜ 自动命中：`{', '.join(payload['matched_cadences']) or '常规巡检窗口外（展示全量参考）'}`",
        "",
        "## 一、待核查官方信源",
    ]
    for ch in payload["channels"]:
        lines.append(f"### {ch['title']}（覆盖：{' / '.join(ch['layers'])} 层）")
        for name, url, desc in ch["sources"]:
            lines.append(f"- [ ] **{name}**：{desc}（{url}）")
        lines.append("")

    lines.append("## 二、过期未消化预排检查")
    if payload["overdue_planned"]:
        for ov in payload["overdue_planned"]:
            lines.append(f"- [!] `{ov['id']}`（{ov['layer']}层 · {ov['date_start']}）：{ov['title']}")
    else:
        lines.append("- 当前无过期未消化的 `planned` 事件。")

    lines.extend(["", "## 三、未来 30 天例行预排（历年惯例，以当年官方发布为准）"])
    if payload["upcoming_30d"]:
        for up in payload["upcoming_30d"]:
            lines.append(f"- [ ] `{up['id']}`｜{up['layer']}层｜{up['date']}：{up['title']} — {up['note']}")
    else:
        lines.append("- 未来 30 天暂无惯例预排条目。")
    return "\n".join(lines)


def _fetch_text(url: str, timeout: int = 10) -> tuple[int, str]:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "application/json,text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read()
        code = int(resp.getcode() or 200)
        for enc in ("utf-8", "gb18030", "gbk", "latin1"):
            try:
                return code, raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return code, raw.decode("utf-8", errors="ignore")


def _parse_anchor_items(base_url: str, html: str, href_pat: str, limit: int) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    rx = re.compile(href_pat)
    for href, raw_t in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, flags=re.S | re.I):
        if not rx.search(href):
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", unescape(raw_t))).strip()
        if len(title) < 6:
            continue
        full_url = urljoin(base_url, href)
        if full_url in seen:
            continue
        seen.add(full_url)
        dm = re.search(r"(20\d{2})[-/]?(\d{2})[-/]?(\d{2})", href)
        dt_str = f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}" if dm else ""
        items.append({"title": title, "url": full_url, "date": dt_str, "doc_no": None})
        if len(items) >= limit:
            break
    return items


PRIORITY_RULES = (
    ("high_plan", "★新专项规划·双库分流", ("十五五", "专项规划", "规划纲要", "发展规划")),
    ("high_project", "★重大工程/专项资金", ("重大工程", "特别国债", "中央预算内", "城市更新", "行动方案", "行动计划", "两重", "两新")),
    ("high_alert", "★利率/口径异动", ("LPR", "贷款市场报价利率", "数据修订", "口径修订", "经济普查")),
)


def classify_priority(title: str) -> tuple[str | None, str | None]:
    for tag, label, kws in PRIORITY_RULES:
        if any(kw in title for kw in kws):
            return tag, label
    return None, None


def run_probe(cadence: str, ref_str: str, limit: int, timeout: int) -> dict:
    ref = date.fromisoformat(ref_str)
    ev_data = load_events()
    known_urls: set[str] = set()
    for ev in ev_data.get("events", []):
        su = ((ev.get("source") or {}).get("url") or "").strip()
        if su:
            known_urls.add(su)
        for dec in ev.get("decisions", []):
            qs = (dec.get("quote_source") or "").strip()
            if qs.startswith("http"):
                known_urls.add(qs)

    if cadence == "all":
        targets = list(PROBE_TARGETS)
    else:
        matched = infer_cadences(ref) if cadence == "auto" else [cadence]
        active = set(matched or ["weekly", "monthly"])
        targets = [t for t in PROBE_TARGETS if active & set(t["cadences"])]

    results = []
    for tgt in targets:
        rec = {
            "id": tgt["id"],
            "name": tgt["name"],
            "url": tgt["url"],
            "ok": False,
            "http_code": None,
            "error": None,
            "items": [],
        }
        try:
            code, body = _fetch_text(tgt["url"], timeout=timeout)
            rec["http_code"] = code
            parsed: list[dict] = []
            if tgt["kind"] == "gov_json":
                payload = json.loads(body)
                cat = (payload.get("searchVO") or {}).get("catMap") or {}
                seen_u: set[str] = set()
                for group in ("gongwen", "bumenfile", "otherfile"):
                    for row in (cat.get(group) or {}).get("listVO") or []:
                        u = (row.get("url") or "").strip()
                        if not u or u in seen_u:
                            continue
                        seen_u.add(u)
                        title = re.sub(r"<[^>]+>", "", row.get("title") or "").strip()
                        pdate = str(row.get("pubtimeStr") or "").replace(".", "-")
                        parsed.append({
                            "title": title,
                            "url": u,
                            "date": pdate,
                            "doc_no": (row.get("pcode") or "").strip() or None,
                        })
                        if len(parsed) >= limit:
                            break
                    if len(parsed) >= limit:
                        break
            elif tgt["kind"] == "html_stats":
                parsed = _parse_anchor_items(tgt["url"], body, r"t20\d{6}_\d+\.html", limit)
            elif tgt["kind"] == "html_ndrc":
                parsed = _parse_anchor_items(tgt["url"], body, r"t20\d{6}_\d+\.html", limit)
            elif tgt["kind"] == "html_pbc_lpr":
                parsed = _parse_anchor_items(tgt["url"], body, r"/3876551/[^/]+/index\.html", limit)
            elif tgt["kind"] == "html_audit":
                parsed = _parse_anchor_items(tgt["url"], body, r"/n5/n26/c\d+/content\.html", limit)
            elif tgt["kind"] == "html_fomc":
                fomc_all = _parse_anchor_items(tgt["url"], body, r"/newsevents/pressreleases/monetary20\d{6}a\.htm", 40)
                fomc_all.sort(key=lambda x: x.get("date") or "", reverse=True)
                parsed = fomc_all[:limit]
            for item in parsed:
                item["already_tracked"] = item["url"] in known_urls
                ptag, plabel = classify_priority(item["title"])
                item["priority_tag"] = ptag
                item["priority_label"] = plabel
            rec["items"] = parsed
            rec["ok"] = True
        except Exception as exc:
            rec["error"] = f"{type(exc).__name__}: {exc}"
        results.append(rec)

    new_cnt = sum(1 for r in results for it in r["items"] if not it["already_tracked"])
    high_cnt = sum(
        1 for r in results for it in r["items"]
        if not it["already_tracked"] and it.get("priority_tag")
    )
    return {
        "ref_date": ref_str,
        "cadence": cadence,
        "channels_probed": len(results),
        "channels_ok": sum(1 for r in results if r["ok"]),
        "new_candidates_total": new_cnt,
        "high_priority_candidates": high_cnt,
        "results": results,
    }


def format_probe_md(payload: dict) -> str:
    lines = [
        f"# 政策动态官方直连轻量探测报告（基准日：{payload['ref_date']}）",
        "",
        f"- 请求节律：`{payload['cadence']}` ｜ 通道可用：`{payload['channels_ok']} / {payload['channels_probed']}` ｜ 未入库候选项：`{payload['new_candidates_total']}` 条（高优命中：**`{payload.get('high_priority_candidates', 0)}` 条**；仅报告清单，绝不自动写入主库）",
        "",
    ]
    high_hits = [
        (r["name"], it)
        for r in payload["results"]
        for it in r["items"]
        if not it["already_tracked"] and it.get("priority_tag")
    ]
    if high_hits:
        lines.append("## ★ 高优重点命中（新专项规划 / 重大工程资金 / 利率口径异动）")
        for src_name, it in high_hits:
            dt_txt = it.get("date") or "待核日期"
            doc_txt = f"｜{it['doc_no']}" if it.get("doc_no") else ""
            lines.append(f"- **[{it['priority_label']}]** `{dt_txt}`{doc_txt}（{src_name}）｜{it['title']} — {it['url']}")
        lines.append("")

    for r in payload["results"]:
        status = f"HTTP {r['http_code']} 可用" if r["ok"] else f"降级跳过（{r['error']}）"
        lines.append(f"## {r['name']}（{status}）")
        if not r["ok"]:
            lines.append(f"- 通道 URL：{r['url']}（当前不可达或被拦截，请改用人工核验或搜索核实）")
            lines.append("")
            continue
        if not r["items"]:
            lines.append("- 未解析到最新条目。")
            lines.append("")
            continue
        for it in r["items"]:
            mark = "已入库" if it["already_tracked"] else "**新候选**"
            prio = f" `{it['priority_label']}`" if it.get("priority_label") else ""
            doc_txt = f"｜{it['doc_no']}" if it.get("doc_no") else ""
            dt_txt = it.get("date") or "待核日期"
            lines.append(f"- [{mark}]{prio} `{dt_txt}`{doc_txt}｜{it['title']} — {it['url']}")
        lines.append("")
    return "\n".join(lines)


def build_brief_md(quarter: str, ref_str: str) -> str:
    ev_data = load_events()
    events = ev_data.get("events", [])
    topics = ev_data.get("topics", [])
    loops = ev_data.get("loop_status", [])
    topic_map = {t["id"]: t["label"] for t in topics}

    macro_names: dict[str, tuple[str, str]] = {}
    if MACRO_PATH.exists():
        m_json = json.loads(MACRO_PATH.read_text(encoding="utf-8"))
        for ind in m_json.get("indicators", []):
            macro_names[ind["id"]] = (ind.get("name") or ind["id"], ind.get("unit") or "")

    by_layer = Counter(e.get("layer") for e in events if "external_shock" not in (e.get("tags") or []))
    ext_events = [e for e in events if "external_shock" in (e.get("tags") or [])]
    by_state = Counter(l.get("state") for l in loops)

    lines = [
        f"# 五年规划通政策动态季度简报（{quarter} · 草稿）",
        "",
        "## 一、本期结论",
        "",
        f"截至 {ref_str}，政策动态库累计收录 **{len(events)} 条**官方核实事件"
        f"（A 层 `{by_layer.get('A', 0)}`、B 层 `{by_layer.get('B', 0)}`、C 层 `{by_layer.get('C', 0)}`、D 层 `{by_layer.get('D', 0)}`、E 层国内大会 `{by_layer.get('E', 0)}` 与外部冲击 `{len(ext_events)}` 条），"
        f"围绕 {len(topics)} 项跨行业议题形成 **{len(loops)}/{len(topics) * len(STAGES)} 格**强证据闭环判定"
        f"（绿灯印证 `{by_state.get('confirmed', 0)}`、红灯背离 `{by_state.get('diverged', 0)}`、蓝灯动作 `{by_state.get('acted', 0)}`）。",
        "",
        "## 二、会议决定",
        "",
    ]

    ae_events = sorted(
        [e for e in events if e.get("layer") in ("A", "E")],
        key=lambda x: x.get("release_date") or x.get("date_start") or "",
        reverse=True,
    )
    for idx, ev in enumerate(ae_events, 1):
        ext_tag = " `[external_shock]`" if "external_shock" in (ev.get("tags") or []) else ""
        summary = (ev.get("decisions") or [{}])[0].get("text") or ev.get("note") or ""
        lines.append(f"{idx}. **{ev['title']}**{ext_tag}（{ev.get('date_start')}，{ev.get('organizer')}）：{summary}")

    lines.extend(["", "## 三、文件与法规", ""])
    bc_policy = sorted(
        [e for e in events if e.get("layer") == "B" or (e.get("layer") == "C" and e.get("type") != "funding")],
        key=lambda x: x.get("release_date") or x.get("date_start") or "",
        reverse=True,
    )
    for idx, ev in enumerate(bc_policy, 1):
        doc_no = f"（{ev['doc_no']}）" if ev.get("doc_no") else ""
        summary = (ev.get("decisions") or [{}])[0].get("text") or ev.get("note") or ""
        lines.append(f"{idx}. **[{ev['layer']}层] {ev['title']}**{doc_no}（{ev.get('release_date') or ev.get('date_start')}）：{summary}")

    lines.extend(["", "## 四、资金项目", ""])
    fund_events = sorted(
        [e for e in events if e.get("layer") == "C" and e.get("type") == "funding"],
        key=lambda x: x.get("release_date") or x.get("date_start") or "",
        reverse=True,
    )
    for idx, ev in enumerate(fund_events, 1):
        doc_no = f"（{ev['doc_no']}）" if ev.get("doc_no") else ""
        summary = (ev.get("decisions") or [{}])[0].get("text") or ev.get("note") or ""
        lines.append(f"{idx}. **{ev['title']}**{doc_no}（{ev.get('release_date') or ev.get('date_start')}）：{summary}")

    lines.extend(["", "## 五、数据与口径修订", ""])
    d_events = sorted(
        [e for e in events if e.get("layer") == "D"],
        key=lambda x: x.get("release_date") or x.get("date_start") or "",
        reverse=True,
    )
    for idx, ev in enumerate(d_events, 1):
        tag_note = " `[口径修订]`" if ev.get("type") == "revision" else (" `[LPR变动]`" if "lpr_change" in (ev.get("tags") or []) else "")
        metrics_txt = "；".join(
            f"{macro_names.get(m['macro_id'], (m['macro_id'], ''))[0]} {m['value']}{m['unit']}({m['period']})"
            for m in (ev.get("metrics") or [])[:4]
        )
        summary = metrics_txt or (ev.get("decisions") or [{}])[0].get("text") or ""
        lines.append(f"{idx}. **{ev['title']}**{tag_note}（{ev.get('date_start')}）：{summary}")

    lines.extend(["", "## 六、闭环状态变化", ""])
    loops_by_topic: dict[str, dict[str, dict]] = {}
    for lp in loops:
        loops_by_topic.setdefault(lp["topic_id"], {})[lp["stage"]] = lp
    for tp in topics:
        tid = tp["id"]
        parts = []
        for stg in STAGES:
            lp = loops_by_topic.get(tid, {}).get(stg)
            if lp:
                parts.append(f"`{STAGE_LABELS[stg]}`：{STATE_LABELS.get(lp['state'], lp['state'])}")
        lines.append(f"- **{topic_map.get(tid, tid)}**：{' ｜ '.join(parts) or '暂无判定'}")

    lines.extend(["", "## 七、下期日历", ""])
    upcoming = project_upcoming_30d(ev_data, date.fromisoformat(ref_str))
    if upcoming:
        for idx, up in enumerate(upcoming, 1):
            lines.append(f"{idx}. **{up['title']}**（{up['layer']}层 · {up['date']}）：{up['note']}")
    else:
        lines.append("- 下月暂无惯例日历预排。")

    lines.extend(["", "## 八、来源", ""])
    for idx, ev in enumerate(events, 1):
        src = ev.get("source") or {}
        lines.append(f"{idx}. {src.get('name') or ev['title']}（{src.get('date') or ev.get('date_start')}）：{src.get('url')}")

    return "\n".join(lines)


def build_audit() -> dict:
    ev_data = load_events()
    events = ev_data.get("events", [])
    topics = ev_data.get("topics", [])
    loops = ev_data.get("loop_status", [])
    today_iso = max(date.today().isoformat(), ev_data.get("updated_at") or "2026-01-01")

    by_layer = Counter(e.get("layer") for e in events)
    by_status = Counter(e.get("status") for e in events)
    overdue = [e["id"] for e in events if e.get("status") == "planned" and e.get("date_start", "") < today_iso]
    total_cells = len(topics) * len(STAGES)
    filled_cells = sum(1 for l in loops if l.get("state") != "none")
    by_state = Counter(l.get("state") for l in loops)
    briefs = sorted(p.name for p in BRIEFS_DIR.glob("*.md")) if BRIEFS_DIR.exists() else []

    ext_cnt = sum(1 for e in events if "external_shock" in (e.get("tags") or []))
    lpr_cnt = sum(1 for e in events if "lpr_change" in (e.get("tags") or []))
    rev_cnt = sum(1 for e in events if e.get("type") == "revision")
    follow_cnt = sum(len(d.get("follow_ups") or []) for e in events for d in (e.get("decisions") or []))

    matrix: dict[str, dict[str, str]] = {}
    loop_lookup = {(l["topic_id"], l["stage"]): l["state"] for l in loops}
    for tp in topics:
        tid = tp["id"]
        matrix[tid] = {stg: loop_lookup.get((tid, stg), "none") for stg in STAGES}

    coverage_gaps: list[str] = []
    for lyr in LAYERS:
        if by_layer.get(lyr, 0) < 1:
            coverage_gaps.append(f"layer_{lyr}_empty")
    if ext_cnt < 1:
        coverage_gaps.append("missing_external_shock")
    if lpr_cnt < 1 and rev_cnt < 1:
        coverage_gaps.append("missing_lpr_or_revision_alert")
    if by_state.get("confirmed", 0) < 1:
        coverage_gaps.append("missing_confirmed_loop")
    if by_state.get("diverged", 0) < 1:
        coverage_gaps.append("missing_diverged_loop")

    return {
        "events_updated_at": ev_data.get("updated_at"),
        "events_total": len(events),
        "by_layer": {l: by_layer.get(l, 0) for l in LAYERS},
        "by_status": dict(by_status),
        "external_shock_count": ext_cnt,
        "lpr_change_count": lpr_cnt,
        "revision_count": rev_cnt,
        "follow_up_edges": follow_cnt,
        "overdue_planned_count": len(overdue),
        "overdue_planned_ids": overdue,
        "topics_total": len(topics),
        "calendar_templates": len(ev_data.get("calendar", [])),
        "loop_cells_total": total_cells,
        "loop_cells_judged": filled_cells,
        "loop_fill_rate": round(filled_cells / total_cells, 4) if total_cells else 0.0,
        "loop_by_state": dict(by_state),
        "topic_stage_matrix": matrix,
        "coverage_gaps": coverage_gaps,
        "briefs_archive_count": len(briefs),
        "briefs_archive_files": briefs,
    }


def build_scaffold(args: argparse.Namespace) -> dict:
    if not re.match(r"^evt-[a-z0-9-]+$", args.id):
        raise ValueError(f"Invalid event id (must match ^evt-[a-z0-9-]+$): {args.id}")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", args.date):
        raise ValueError(f"Invalid date format (YYYY-MM-DD): {args.date}")
    date.fromisoformat(args.date)
    level_default = {
        "A": "central",
        "B": "central",
        "C": "ministry",
        "D": "statistical",
        "E": "international_platform",
    }[args.layer]
    return {
        "id": args.id,
        "layer": args.layer,
        "type": args.type,
        "title": args.title,
        "date_start": args.date,
        "date_end": args.date,
        "release_date": args.date,
        "organizer": args.organizer,
        "level": level_default,
        "region": args.region,
        "doc_no": None,
        "source": {
            "name": "待补充官方来源名称",
            "url": "https://www.gov.cn/",
            "date": args.date,
        },
        "status": "held",
        "topics": [],
        "decisions": [
            {
                "text": "待补充核实后的单条核心部署或结论",
                "quote": None,
                "quote_source": None,
                "links": {
                    "plan_refs": [],
                    "sector_ids": [],
                    "canonical_ids": [],
                    "macro_ids": [],
                },
                "follow_ups": [],
            }
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="五年规划通政策动态轻量采集辅助工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_chk = sub.add_parser("checklist", help="生成当期官方信源待采清单与日历预排")
    p_chk.add_argument("--cadence", choices=("auto", "weekly", "monthly", "quarterly", "annual"), default="auto")
    p_chk.add_argument("--date", default=date.today().isoformat(), help="基准日期 (YYYY-MM-DD)")
    p_chk.add_argument("--json", action="store_true", help="输出 JSON 格式")
    p_chk.add_argument("--out", default="", help="可选：写入指定文件路径")

    p_prb = sub.add_parser("probe", help="轻量探测可直连官方信源并去重列出未入库候选")
    p_prb.add_argument("--cadence", choices=("auto", "weekly", "monthly", "quarterly", "annual", "all"), default="auto")
    p_prb.add_argument("--date", default=date.today().isoformat(), help="基准日期 (YYYY-MM-DD)")
    p_prb.add_argument("--limit", type=int, default=8, help="每源最多解析条数")
    p_prb.add_argument("--timeout", type=int, default=10, help="单源请求超时秒数")
    p_prb.add_argument("--json", action="store_true", help="输出 JSON 格式")

    p_brf = sub.add_parser("brief", help="按固定 8 段结构确定性生成季度简报 Markdown 草稿")
    p_brf.add_argument("--quarter", required=True, help="期次编号，如 2026Q4")
    p_brf.add_argument("--date", default=date.today().isoformat(), help="截止日期 (YYYY-MM-DD)")
    p_brf.add_argument("--out", default="", help="可选：写入指定文件路径")

    p_scf = sub.add_parser("scaffold", help="生成符合 Schema 的事件 JSON 草稿骨架")
    p_scf.add_argument("--id", required=True, help="事件 ID，如 evt-2027-sample")
    p_scf.add_argument("--layer", required=True, choices=LAYERS)
    p_scf.add_argument("--type", required=True, choices=EVENT_TYPES)
    p_scf.add_argument("--title", required=True)
    p_scf.add_argument("--date", default=date.today().isoformat(), help="YYYY-MM-DD")
    p_scf.add_argument("--region", default="CN")
    p_scf.add_argument("--organizer", default="待补充主办机关")

    p_aud = sub.add_parser("audit", help="输出事件库分布、闭环矩阵与缺口自检")
    p_aud.add_argument("--strict", action="store_true", help="存在覆盖缺口或过期预排时返回非零退出码")

    args = parser.parse_args()
    if args.cmd == "checklist":
        payload = build_checklist(args.cadence, args.date)
        out_txt = json.dumps(payload, ensure_ascii=False, indent=2) if args.json else format_checklist_md(payload)
        if args.out:
            Path(args.out).write_text(out_txt + "\n", encoding="utf-8")
        print(out_txt)
    elif args.cmd == "probe":
        payload = run_probe(args.cadence, args.date, args.limit, args.timeout)
        out_txt = json.dumps(payload, ensure_ascii=False, indent=2) if args.json else format_probe_md(payload)
        print(out_txt)
    elif args.cmd == "brief":
        out_txt = build_brief_md(args.quarter, args.date)
        if args.out:
            Path(args.out).write_text(out_txt + "\n", encoding="utf-8")
        print(out_txt)
    elif args.cmd == "scaffold":
        print(json.dumps(build_scaffold(args), ensure_ascii=False, indent=2))
    elif args.cmd == "audit":
        aud = build_audit()
        print(json.dumps(aud, ensure_ascii=False, indent=2))
        if args.strict and (aud["overdue_planned_count"] > 0 or aud["coverage_gaps"]):
            raise SystemExit(2)


if __name__ == "__main__":
    main()
