#!/usr/bin/env python3
"""「五年规划通」P3 轻量采集辅助 CLI（零外部依赖）。

提供周/月/季/年度采集待办清单生成、符合 events.v1.schema.json 的事件草稿脚手架，
以及事件库与闭环覆盖率自检审计。
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVENTS_PATH = ROOT / "data" / "events.json"
BRIEFS_DIR = ROOT / "data" / "briefs"

STAGES = ("proposal", "policy", "funding", "data")
LAYERS = ("A", "B", "C", "D", "E")
EVENT_TYPES = ("meeting", "conference", "policy", "law", "funding", "data_release", "revision")

CADENCE_CHANNELS = {
    "weekly": {
        "title": "每周轻扫（建议每周一）",
        "layers": ["A", "C"],
        "sources": [
            ("国务院政策文件库", "https://www.gov.cn/zhengce/zhengcewenjianku/", "C 层部委/国务院新发文"),
            ("国新办新闻发布会", "http://www.scio.gov.cn/", "A/C 层权威政策解读与发布"),
            ("国务院常务会议通稿", "https://www.gov.cn/guowuyuan/gwy_cwh.htm", "A 层仅录可挂接五年规划的条目"),
            ("全国人大/司法部法规库", "https://flk.npc.gov.cn/", "B/C 层新出台法律与行政法规"),
        ],
    },
    "monthly": {
        "title": "每月数据更新（建议每月 18 日前后，统计局月度运行数据出齐后）",
        "layers": ["C", "D"],
        "sources": [
            ("国家统计局月度发布", "https://www.stats.gov.cn/sj/zxfb/", "CPI/PPI（惯例9–10日）、国民经济运行（惯例15–17日）、PMI（月末并入下期）"),
            ("央行金融统计与 LPR", "http://www.pbc.gov.cn/", "仅在 LPR 利率发生调整时单条建档"),
            ("财政部与海关总署月报", "http://gks.mof.gov.cn/", "财政收支、进出口月度数据与特别国债/专项债下达"),
        ],
    },
    "quarterly": {
        "title": "每季度深度复盘（1、4、7、10 月下旬）",
        "layers": ["A", "D"],
        "sources": [
            ("国家统计局季度 GDP 与省级统计局", "https://www.stats.gov.cn/sj/zxfb/", "全国及 14 重点省市季度运行数据"),
            ("政治局经济形势会议与央行货币政策例会", "https://www.news.cn/", "A 层季度宏观定调与最新部署"),
            ("闭环看板人工复判与简报归档", "data/briefs/", "逐项更新 loop_status 强证据并新增 YYYYQn.md 季度简报"),
        ],
    },
    "annual": {
        "title": "年度固定节点（1 月日历预排 / 约 6 月审计 / 12 月 CEWC 后复审议题）",
        "layers": ["A", "B", "D", "E"],
        "sources": [
            ("统计局与主办方年度预告日历", "https://www.stats.gov.cn/", "1 月校对当年 calendar[] 惯例日期"),
            ("审计署年度审计工作报告", "https://www.audit.gov.cn/", "约 6 月前后跟进预算与规划执行评估"),
            ("中央经济工作会议（CEWC）", "https://www.news.cn/", "12 月后复审 topics[] 9 项跨行业议题表"),
        ],
    },
}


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

    return {
        "events_updated_at": ev_data.get("updated_at"),
        "events_total": len(events),
        "by_layer": {l: by_layer.get(l, 0) for l in LAYERS},
        "by_status": dict(by_status),
        "overdue_planned_count": len(overdue),
        "overdue_planned_ids": overdue,
        "topics_total": len(topics),
        "calendar_templates": len(ev_data.get("calendar", [])),
        "loop_cells_total": total_cells,
        "loop_cells_judged": filled_cells,
        "loop_fill_rate": round(filled_cells / total_cells, 4) if total_cells else 0.0,
        "loop_by_state": dict(by_state),
        "briefs_archive_count": len(briefs),
        "briefs_archive_files": briefs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="五年规划通政策动态轻量采集辅助工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_chk = sub.add_parser("checklist", help="生成当期官方信源待采清单与日历预排")
    p_chk.add_argument("--cadence", choices=("auto", "weekly", "monthly", "quarterly", "annual"), default="auto")
    p_chk.add_argument("--date", default=date.today().isoformat(), help="基准日期 (YYYY-MM-DD)")
    p_chk.add_argument("--json", action="store_true", help="输出 JSON 格式")
    p_chk.add_argument("--out", default="", help="可选：写入指定文件路径")

    p_scf = sub.add_parser("scaffold", help="生成符合 Schema 的事件 JSON 草稿骨架")
    p_scf.add_argument("--id", required=True, help="事件 ID，如 evt-2027-sample")
    p_scf.add_argument("--layer", required=True, choices=LAYERS)
    p_scf.add_argument("--type", required=True, choices=EVENT_TYPES)
    p_scf.add_argument("--title", required=True)
    p_scf.add_argument("--date", default=date.today().isoformat(), help="YYYY-MM-DD")
    p_scf.add_argument("--region", default="CN")
    p_scf.add_argument("--organizer", default="待补充主办机关")

    sub.add_parser("audit", help="输出事件库分布、闭环填充率与存档状态自检")

    args = parser.parse_args()
    if args.cmd == "checklist":
        payload = build_checklist(args.cadence, args.date)
        out_txt = json.dumps(payload, ensure_ascii=False, indent=2) if args.json else format_checklist_md(payload)
        if args.out:
            Path(args.out).write_text(out_txt + "\n", encoding="utf-8")
        print(out_txt)
    elif args.cmd == "scaffold":
        print(json.dumps(build_scaffold(args), ensure_ascii=False, indent=2))
    elif args.cmd == "audit":
        print(json.dumps(build_audit(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
