#!/usr/bin/env python3
"""校验「五年规划通」(thegreatplan) 构建产物完整性、无悬空衔接、无隐私路径泄露。"""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
DATA_DIR = ROOT / "data"
SCHEMA_DIR = ROOT / "schema"

REQUIRED_PLAN_DOC_KEYS = {
    "src_id", "id", "level", "department", "dept_detail", "title", "name",
    "publish", "effective", "issuer", "doc_no", "events", "cycle", "cycle_label",
    "region", "preamble", "articles", "sections", "file", "versions", "source",
}
REQUIRED_IND_REC_KEYS = {
    "id", "doc_id", "canonical_id", "raw_name", "base_2025", "target_2030",
    "annual_or_cum", "nature", "num_val", "op", "qual_tag", "article_seq", "verified",
}
REQUIRED_MACRO_IND_KEYS = {
    "id", "name", "category", "unit", "chart_type", "canonical_id",
    "target_line_14th", "target_label_14th", "target_line_15th", "target_label_15th",
    "plan_note", "note", "values",
}


def validate_source_schemas(errors: list[str]) -> dict[str, int]:
    """零依赖校验 schema/*.v1.schema.json 与 data/{plans,indicators,macro}.json 契约一致性。"""
    for sname in ("plans.v1.schema.json", "indicators.v1.schema.json", "macro.v1.schema.json", "sectors.v2.schema.json", "events.v1.schema.json"):
        sp = SCHEMA_DIR / sname
        if not sp.exists():
            errors.append(f"Missing schema file: schema/{sname}")
        else:
            try:
                json.loads(sp.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"Invalid schema JSON schema/{sname}: {exc}")

    stats = {"plans_docs": 0, "indicators_records": 0, "macro_indicators": 0}

    # 1) data/plans.json
    plans_path = DATA_DIR / "plans.json"
    plan_doc_ids: set[int] = set()
    if not plans_path.exists():
        errors.append("Missing source corpus: data/plans.json")
    else:
        plans = json.loads(plans_path.read_text(encoding="utf-8"))
        for tk in ("cycles", "levels", "departments", "docs"):
            if not isinstance(plans.get(tk), list) or not plans[tk]:
                errors.append(f"data/plans.json missing non-empty list: {tk}")
        valid_cycles = {x["id"] for x in plans.get("cycles", []) if isinstance(x, dict) and "id" in x}
        valid_levels = {x["id"] for x in plans.get("levels", []) if isinstance(x, dict) and "id" in x}
        valid_depts = {x["id"] for x in plans.get("departments", []) if isinstance(x, dict) and "id" in x}
        docs = plans.get("docs", [])
        stats["plans_docs"] = len(docs)
        for idx, doc in enumerate(docs):
            did = doc.get("id")
            missing = REQUIRED_PLAN_DOC_KEYS - set(doc.keys())
            if missing:
                errors.append(f"data/plans.json docs[{idx}] (id={did}) missing keys: {sorted(missing)}")
            if not isinstance(did, int) or did < 1:
                errors.append(f"data/plans.json docs[{idx}] invalid id: {did}")
            elif did in plan_doc_ids:
                errors.append(f"data/plans.json duplicate doc id: {did}")
            else:
                plan_doc_ids.add(did)
            if doc.get("level") not in valid_levels:
                errors.append(f"data/plans.json doc {did} invalid level: {doc.get('level')}")
            if doc.get("department") not in valid_depts:
                errors.append(f"data/plans.json doc {did} invalid department: {doc.get('department')}")
            if doc.get("cycle") not in valid_cycles:
                errors.append(f"data/plans.json doc {did} invalid cycle: {doc.get('cycle')}")
            src = doc.get("source")
            if not isinstance(src, dict) or not {"name", "url", "collected", "note"}.issubset(src.keys()):
                errors.append(f"data/plans.json doc {did} invalid source object")

    # 2) data/indicators.json
    ind_path = DATA_DIR / "indicators.json"
    if not ind_path.exists():
        errors.append("Missing source file: data/indicators.json")
    else:
        ind = json.loads(ind_path.read_text(encoding="utf-8"))
        for tk in ("version", "cycle", "cycle_label", "period", "updated_at",
                   "coverage_notes", "canonical_metrics", "indicator_records",
                   "decomposition_links", "cycle_comparisons"):
            if tk not in ind:
                errors.append(f"data/indicators.json missing top key: {tk}")
        cm_ids: set[str] = set()
        for m in ind.get("canonical_metrics", []):
            mid = m.get("id")
            if not mid or not {"id", "name", "category", "unit"}.issubset(m.keys()):
                errors.append(f"data/indicators.json invalid canonical_metric: {mid}")
            elif mid in cm_ids:
                errors.append(f"data/indicators.json duplicate canonical_metric id: {mid}")
            else:
                cm_ids.add(mid)
        rec_ids: set[str] = set()
        recs = ind.get("indicator_records", [])
        stats["indicators_records"] = len(recs)
        for r in recs:
            rid = r.get("id")
            missing = REQUIRED_IND_REC_KEYS - set(r.keys())
            if missing:
                errors.append(f"data/indicators.json record {rid} missing keys: {sorted(missing)}")
            if rid in rec_ids:
                errors.append(f"data/indicators.json duplicate record id: {rid}")
            else:
                rec_ids.add(rid)
            if plan_doc_ids and r.get("doc_id") not in plan_doc_ids:
                errors.append(f"data/indicators.json record {rid} dangling doc_id: {r.get('doc_id')}")
            if r.get("canonical_id") not in cm_ids:
                errors.append(f"data/indicators.json record {rid} dangling canonical_id: {r.get('canonical_id')}")
        for dl in ind.get("decomposition_links", []):
            if dl.get("parent_record_id") not in rec_ids or dl.get("child_record_id") not in rec_ids:
                errors.append(f"data/indicators.json decomposition {dl.get('id')} has dangling record ref")
        valid_ach = {"exceeded", "met", "close", "pending", "added_15th"}
        for cc in ind.get("cycle_comparisons", []):
            ast = cc.get("achievement_status")
            if ast and ast not in valid_ach:
                errors.append(f"data/indicators.json cycle_comparison {cc.get('id')} invalid achievement_status: {ast}")
        pc_ids: set[str] = set()
        for pc in ind.get("provincial_closures", []):
            for dk in ("doc_id_14", "doc_id_15"):
                if plan_doc_ids and pc.get(dk) not in plan_doc_ids:
                    errors.append(f"data/indicators.json provincial_closure {pc.get('region')} dangling {dk}: {pc.get(dk)}")
            for it in pc.get("items", []):
                iid = it.get("id")
                if not iid or iid in pc_ids:
                    errors.append(f"data/indicators.json duplicate or missing provincial_closure item id: {iid}")
                else:
                    pc_ids.add(iid)
                if it.get("achievement_status") not in valid_ach:
                    errors.append(f"data/indicators.json provincial_closure item {iid} invalid achievement_status: {it.get('achievement_status')}")

    # 3) data/macro.json
    macro_path = DATA_DIR / "macro.json"
    if not macro_path.exists():
        errors.append("Missing source file: data/macro.json")
    else:
        macro = json.loads(macro_path.read_text(encoding="utf-8"))
        for tk in ("version", "title", "updated_at", "years", "regions", "sources",
                   "categories", "indicators", "planned_span", "plan_periods"):
            if tk not in macro:
                errors.append(f"data/macro.json missing top key: {tk}")
        years = macro.get("years", [])
        year_keys = {str(y) for y in years}
        region_ids = {r["id"] for r in macro.get("regions", []) if isinstance(r, dict) and "id" in r}
        seen_mind: set[str] = set()
        minds = macro.get("indicators", [])
        stats["macro_indicators"] = len(minds)
        for mi in minds:
            mid = mi.get("id")
            missing = REQUIRED_MACRO_IND_KEYS - set(mi.keys())
            if missing:
                errors.append(f"data/macro.json indicator {mid} missing keys: {sorted(missing)}")
            if mid in seen_mind:
                errors.append(f"data/macro.json duplicate indicator id: {mid}")
            else:
                seen_mind.add(mid)
            vals = mi.get("values")
            if not isinstance(vals, dict) or not vals:
                errors.append(f"data/macro.json indicator {mid} has empty values")
            else:
                for reg, series in vals.items():
                    if reg not in region_ids:
                        errors.append(f"data/macro.json indicator {mid} unknown region key: {reg}")
                    if not isinstance(series, dict) or not series:
                        errors.append(f"data/macro.json indicator {mid}[{reg}] must be non-empty year-value dict")
                    else:
                        bad_years = [yk for yk in series if yk not in year_keys]
                        if bad_years:
                            errors.append(f"data/macro.json indicator {mid}[{reg}] unknown year keys: {bad_years[:3]}")
                        bad_vals = [yk for yk, v in series.items() if v is not None and not isinstance(v, (int, float))]
                        if bad_vals:
                            errors.append(f"data/macro.json indicator {mid}[{reg}] non-numeric values at: {bad_vals[:3]}")

    return stats


def validate_events(
    errors: list[str],
    warnings: list[str],
    events_path: Path | None = None,
) -> dict[str, int]:
    """零依赖校验 data/events.json 契约、四库关联解析、引文子串与闭环证据强制门禁。"""
    stats = {"events": 0, "topics": 0, "calendar": 0, "loop_status": 0}
    ev_file = events_path or (DATA_DIR / "events.json")
    if not ev_file.exists():
        errors.append("Missing source file: data/events.json")
        return stats

    try:
        ev_data = json.loads(ev_file.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"Invalid JSON in {ev_file.name}: {exc}")
        return stats

    for tk in ("version", "updated_at", "topics", "calendar", "events", "loop_status"):
        if tk not in ev_data:
            errors.append(f"data/events.json missing top key: {tk}")

    date_re = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    topic_id_re = re.compile(r"^[a-z][a-z0-9_]*$")
    cal_id_re = re.compile(r"^cal-[a-z0-9-]+$")
    evt_id_re = re.compile(r"^evt-[a-z0-9-]+$")
    placeholder_re = re.compile(r"(待|XX|？|\?|TBD)", re.IGNORECASE)

    def check_date(val: object, label: str) -> bool:
        if not isinstance(val, str) or not date_re.match(val):
            errors.append(f"data/events.json invalid date format at {label}: {val!r}")
            return False
        try:
            datetime.date.fromisoformat(val)
            return True
        except ValueError:
            errors.append(f"data/events.json invalid calendar date at {label}: {val!r}")
            return False

    if "updated_at" in ev_data:
        check_date(ev_data.get("updated_at"), "updated_at")

    # 加载关联权威库
    plans = json.loads((DATA_DIR / "plans.json").read_text(encoding="utf-8"))
    plan_articles_by_doc: dict[int, dict[int, str]] = {}
    for d in plans.get("docs", []):
        did = d.get("id")
        if isinstance(did, int):
            plan_articles_by_doc[did] = {
                a["num"]: a.get("text", "")
                for a in (d.get("articles") or [])
                if isinstance(a, dict) and isinstance(a.get("num"), int)
            }

    ind = json.loads((DATA_DIR / "indicators.json").read_text(encoding="utf-8"))
    canonical_ids = {m["id"] for m in ind.get("canonical_metrics", []) if isinstance(m, dict) and "id" in m}

    macro = json.loads((DATA_DIR / "macro.json").read_text(encoding="utf-8"))
    macro_ids = {m["id"] for m in macro.get("indicators", []) if isinstance(m, dict) and "id" in m}
    macro_regions = {r["id"] for r in macro.get("regions", []) if isinstance(r, dict) and "id" in r}

    tax = json.loads((DATA_DIR / "sectors_taxonomy.json").read_text(encoding="utf-8"))
    sector_ids = {t["id"] for t in tax.get("taxonomy", []) if isinstance(t, dict) and "id" in t}

    global_ids: set[str] = set()
    valid_layers = {"A", "B", "C", "D", "E"}
    valid_types = {"meeting", "conference", "policy", "law", "funding", "data_release", "revision"}
    valid_levels = {"central", "ministry", "provincial", "international_platform", "statistical"}
    valid_statuses = {"planned", "held", "digested"}
    valid_recurrence = {"annual", "quarterly", "monthly"}
    valid_stages = {"proposal", "policy", "funding", "data"}
    valid_states = {"none", "acted", "confirmed", "diverged"}

    # 1) topics
    topics = ev_data.get("topics", [])
    stats["topics"] = len(topics)
    topic_ids: set[str] = set()
    for idx, tp in enumerate(topics):
        tid = tp.get("id")
        if not isinstance(tid, str) or not topic_id_re.match(tid):
            errors.append(f"data/events.json topics[{idx}] invalid id: {tid!r}")
        elif tid in global_ids:
            errors.append(f"data/events.json duplicate global id: {tid}")
        else:
            global_ids.add(tid)
            topic_ids.add(tid)
        if tp.get("status") not in {"draft", "confirmed"}:
            errors.append(f"data/events.json topic {tid} invalid status: {tp.get('status')}")
        if "reviewed_at" in tp:
            check_date(tp.get("reviewed_at"), f"topics[{tid}].reviewed_at")
        for sid in tp.get("sector_ids", []):
            if sid not in sector_ids:
                errors.append(f"data/events.json topic {tid} dangling sector_id: {sid}")
        for b_idx, bs in enumerate(tp.get("basis", [])):
            bdid = bs.get("doc_id")
            bseq = bs.get("article_seq")
            bexc = bs.get("excerpt", "")
            if bdid not in plan_articles_by_doc:
                errors.append(f"data/events.json topic {tid} basis[{b_idx}] dangling doc_id: {bdid}")
            elif bseq not in plan_articles_by_doc[bdid]:
                errors.append(f"data/events.json topic {tid} basis[{b_idx}] dangling article_seq {bseq} in doc {bdid}")
            elif not isinstance(bexc, str) or not bexc or bexc not in plan_articles_by_doc[bdid][bseq]:
                errors.append(f"data/events.json topic {tid} basis[{b_idx}] excerpt not a substring of doc {bdid} ch {bseq}")

    # 2) calendar
    calendar = ev_data.get("calendar", [])
    stats["calendar"] = len(calendar)
    for idx, cal in enumerate(calendar):
        cid = cal.get("id")
        if not isinstance(cid, str) or not cal_id_re.match(cid):
            errors.append(f"data/events.json calendar[{idx}] invalid id: {cid!r}")
        elif cid in global_ids:
            errors.append(f"data/events.json duplicate global id: {cid}")
        else:
            global_ids.add(cid)
        if cal.get("layer") not in valid_layers:
            errors.append(f"data/events.json calendar {cid} invalid layer: {cal.get('layer')}")
        if cal.get("type") not in valid_types:
            errors.append(f"data/events.json calendar {cid} invalid type: {cal.get('type')}")
        if cal.get("recurrence") not in valid_recurrence:
            errors.append(f"data/events.json calendar {cid} invalid recurrence: {cal.get('recurrence')}")
        months = cal.get("expected_months", [])
        if not isinstance(months, list) or not months or any(not isinstance(m, int) or m < 1 or m > 12 for m in months):
            errors.append(f"data/events.json calendar {cid} invalid expected_months: {months!r}")
        note = cal.get("note", "")
        if not isinstance(note, str) or "惯例" not in note:
            errors.append(f"data/events.json calendar {cid} note must mention '惯例'")

    # 3) events
    events = ev_data.get("events", [])
    stats["events"] = len(events)
    event_ids: set[str] = set()
    today_iso = datetime.date.today().isoformat()
    req_event_keys = {
        "id", "layer", "type", "title", "date_start", "organizer",
        "level", "region", "source", "status", "topics", "decisions",
    }
    for idx, ev in enumerate(events):
        eid = ev.get("id")
        missing = req_event_keys - set(ev.keys())
        if missing:
            errors.append(f"data/events.json event {eid or idx} missing keys: {sorted(missing)}")
        if not isinstance(eid, str) or not evt_id_re.match(eid):
            errors.append(f"data/events.json events[{idx}] invalid id: {eid!r}")
        elif eid in global_ids:
            errors.append(f"data/events.json duplicate global id: {eid}")
        else:
            global_ids.add(eid)
            event_ids.add(eid)

        if ev.get("layer") not in valid_layers:
            errors.append(f"data/events.json event {eid} invalid layer: {ev.get('layer')}")
        if ev.get("type") not in valid_types:
            errors.append(f"data/events.json event {eid} invalid type: {ev.get('type')}")
        if ev.get("level") not in valid_levels:
            errors.append(f"data/events.json event {eid} invalid level: {ev.get('level')}")
        estatus = ev.get("status")
        if estatus not in valid_statuses:
            errors.append(f"data/events.json event {eid} invalid status: {estatus}")

        ds = ev.get("date_start")
        ds_ok = check_date(ds, f"events[{eid}].date_start")
        de = ev.get("date_end")
        if de is not None:
            de_ok = check_date(de, f"events[{eid}].date_end")
            if ds_ok and de_ok and de < ds:
                errors.append(f"data/events.json event {eid} date_end ({de}) < date_start ({ds})")
        rd = ev.get("release_date")
        if rd is not None:
            check_date(rd, f"events[{eid}].release_date")
        if estatus == "planned" and ds_ok and ds < today_iso:
            warnings.append(f"data/events.json planned event {eid} has date_start {ds} earlier than {today_iso}")

        ev_tags = ev.get("tags") or []
        is_ext_shock = "external_shock" in ev_tags
        allowed_ev_regions = (macro_regions | {"GLOBAL"}) if is_ext_shock else macro_regions
        if ev.get("region") not in allowed_ev_regions:
            errors.append(f"data/events.json event {eid} unknown region: {ev.get('region')}")

        doc_no = ev.get("doc_no")
        if isinstance(doc_no, str) and placeholder_re.search(doc_no):
            errors.append(f"data/events.json event {eid} doc_no contains placeholder: {doc_no!r}")

        src = ev.get("source")
        if not isinstance(src, dict) or not {"name", "url", "date"}.issubset(src.keys()):
            errors.append(f"data/events.json event {eid} invalid source object")
        else:
            if not isinstance(src.get("name"), str) or not src["name"].strip():
                errors.append(f"data/events.json event {eid} source.name empty")
            surl = src.get("url", "")
            if not isinstance(surl, str) or not surl.startswith("http"):
                errors.append(f"data/events.json event {eid} source.url must start with http: {surl!r}")
            elif "vertexaisearch.cloud.google.com" in surl:
                errors.append(f"data/events.json event {eid} source.url must be direct official URL, not redirect proxy: {surl!r}")
            check_date(src.get("date"), f"events[{eid}].source.date")

        for tid in ev.get("topics", []):
            if tid not in topic_ids:
                errors.append(f"data/events.json event {eid} dangling topic: {tid}")

        for m_idx, mt in enumerate(ev.get("metrics", [])):
            if mt.get("macro_id") not in macro_ids:
                errors.append(f"data/events.json event {eid} metrics[{m_idx}] dangling macro_id: {mt.get('macro_id')}")
            if mt.get("region") not in macro_regions:
                errors.append(f"data/events.json event {eid} metrics[{m_idx}] unknown region: {mt.get('region')}")

        for d_idx, dec in enumerate(ev.get("decisions", [])):
            if estatus == "digested":
                q = dec.get("quote")
                if not isinstance(q, str) or not q.strip():
                    errors.append(f"data/events.json digested event {eid} decisions[{d_idx}] missing non-empty quote")
            links = dec.get("links", {})
            for pr in links.get("plan_refs", []):
                pdid = pr.get("doc_id")
                pseq = pr.get("article_seq")
                if pdid not in plan_articles_by_doc:
                    errors.append(f"data/events.json event {eid} decisions[{d_idx}] dangling plan doc_id: {pdid}")
                elif pseq is not None and pseq not in plan_articles_by_doc[pdid]:
                    errors.append(f"data/events.json event {eid} decisions[{d_idx}] dangling article_seq {pseq} in doc {pdid}")
            for sid in links.get("sector_ids", []):
                if sid not in sector_ids:
                    errors.append(f"data/events.json event {eid} decisions[{d_idx}] dangling sector_id: {sid}")
            for cid in links.get("canonical_ids", []):
                if cid not in canonical_ids:
                    errors.append(f"data/events.json event {eid} decisions[{d_idx}] dangling canonical_id: {cid}")
            for mid in links.get("macro_ids", []):
                if mid not in macro_ids:
                    errors.append(f"data/events.json event {eid} decisions[{d_idx}] dangling macro_id: {mid}")

    ext_shock_ids = {
        ev["id"] for ev in events
        if isinstance(ev, dict) and "external_shock" in (ev.get("tags") or [])
    }

    # 二次遍历校验事件间交叉引用（topics.cewc_refs & decisions.follow_ups）
    for tp in topics:
        for ref_id in tp.get("cewc_refs", []):
            if ref_id not in event_ids:
                errors.append(f"data/events.json topic {tp.get('id')} dangling cewc_ref: {ref_id}")
    for ev in events:
        eid = ev.get("id")
        for d_idx, dec in enumerate(ev.get("decisions", [])):
            for fid in dec.get("follow_ups", []):
                if fid not in event_ids:
                    errors.append(f"data/events.json event {eid} decisions[{d_idx}] dangling follow_up: {fid}")

    # 4) loop_status
    loops = ev_data.get("loop_status", [])
    stats["loop_status"] = len(loops)
    seen_loop_keys: set[tuple[str, str]] = set()
    for idx, lp in enumerate(loops):
        tid = lp.get("topic_id")
        stg = lp.get("stage")
        stt = lp.get("state")
        if tid not in topic_ids:
            errors.append(f"data/events.json loop_status[{idx}] dangling topic_id: {tid}")
        if stg not in valid_stages:
            errors.append(f"data/events.json loop_status[{idx}] invalid stage: {stg}")
        if stt not in valid_states:
            errors.append(f"data/events.json loop_status[{idx}] invalid state: {stt}")
        key = (str(tid), str(stg))
        if key in seen_loop_keys:
            errors.append(f"data/events.json duplicate loop_status (topic_id, stage): {key}")
        else:
            seen_loop_keys.add(key)
        check_date(lp.get("judged_at"), f"loop_status[{tid}:{stg}].judged_at")

        evd = lp.get("evidence", {})
        ev_ids = evd.get("event_ids", []) if isinstance(evd, dict) else []
        m_refs = evd.get("macro_refs", []) if isinstance(evd, dict) else []
        if stt != "none" and not ev_ids and not m_refs:
            errors.append(f"data/events.json loop_status[{tid}:{stg}] state={stt} requires non-empty evidence")
        for ref_eid in ev_ids:
            if ref_eid not in event_ids:
                errors.append(f"data/events.json loop_status[{tid}:{stg}] dangling evidence event_id: {ref_eid}")
            elif ref_eid in ext_shock_ids:
                errors.append(f"data/events.json loop_status[{tid}:{stg}] must not reference external_shock event: {ref_eid}")
        for m_idx, mr in enumerate(m_refs):
            if mr.get("macro_id") not in macro_ids:
                errors.append(f"data/events.json loop_status[{tid}:{stg}] macro_refs[{m_idx}] dangling macro_id: {mr.get('macro_id')}")
            if mr.get("region") not in macro_regions:
                errors.append(f"data/events.json loop_status[{tid}:{stg}] macro_refs[{m_idx}] unknown region: {mr.get('region')}")

    return stats


def main() -> None:
    errors: list[str] = []
    warnings: list[str] = []

    schema_stats = validate_source_schemas(errors)
    events_stats = validate_events(errors, warnings)

    index_html = SITE / "index.html"
    index_js_path = SITE / "data" / "index.js"
    required_pwa = [
        "index.html",
        ".nojekyll",
        "manifest.webmanifest",
        "sw.js",
        "icon.svg",
        "icon-192.png",
        "icon-512.png",
        "data/index.js",
    ]
    for rel_f in required_pwa:
        if not (SITE / rel_f).exists():
            errors.append(f"Missing site/{rel_f}")
    if errors:
        print(json.dumps({"errors": errors}, ensure_ascii=False, indent=2))
        raise SystemExit(1)

    # 校验 manifest.webmanifest JSON 合法性
    try:
        manifest = json.loads((SITE / "manifest.webmanifest").read_text(encoding="utf-8"))
        for mk in ("name", "short_name", "start_url", "display", "icons"):
            if mk not in manifest:
                errors.append(f"manifest.webmanifest missing field: {mk}")
    except Exception as exc:
        errors.append(f"Failed to parse manifest.webmanifest: {exc}")

    raw_js = index_js_path.read_text(encoding="utf-8")
    m = re.search(r"window\.THEGREATPLAN_INDEX\s*=\s*(\{.*\})\s*;?\s*$", raw_js, re.S)
    if not m:
        raise SystemExit("Failed to parse window.THEGREATPLAN_INDEX from site/data/index.js")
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

    # 2) 分片完整性、单分片体积门禁（<= 2048 KB）与全文条数核对
    missing_docs = 0
    doc_shard_paths: list[Path] = []
    for d in docs:
        dp = SITE / "data" / "docs" / f"doc_{d['id']}.js"
        if not dp.exists():
            missing_docs += 1
        else:
            doc_shard_paths.append(dp)
    if missing_docs:
        errors.append(f"Missing {missing_docs} per-doc JS files")

    idx_shards = data.get("meta", {}).get("idx_shards", [])
    idx_doc_ids = data.get("meta", {}).get("idx_doc_ids", [])
    missing_shards = 0
    max_idx_kb = 0.0
    total_idx_terms = 0
    idx_shard_paths: list[Path] = []
    if (SITE / "data" / "ft").exists():
        errors.append("Legacy site/data/ft directory still exists; should be replaced by site/data/idx")
    if len(idx_doc_ids) != len(docs):
        errors.append(f"meta.idx_doc_ids length ({len(idx_doc_ids)}) != documents ({len(docs)})")
    if len(idx_shards) != 16:
        errors.append(f"Expected 16 inverted index shards, got {len(idx_shards)}")
    for sh in idx_shards:
        fp = SITE / "data" / sh["file"]
        if not fp.exists():
            missing_shards += 1
            continue
        idx_shard_paths.append(fp)
        kb = round(fp.stat().st_size / 1024, 1)
        if kb > max_idx_kb:
            max_idx_kb = kb
        if kb > 1024:
            warnings.append(f"Inverted index shard exceeds 1024 KB ({kb} KB): {sh['file']}")
        idx_txt = fp.read_text(encoding="utf-8")
        m_idx = re.search(r'window\.__thegreatplanIdxShardLoaded\("[^"]+",(\{.*\})\);\s*$', idx_txt, re.S)
        if not m_idx:
            errors.append(f"Failed to parse inverted index shard: {sh['file']}")
        else:
            bucket = json.loads(m_idx.group(1))
            total_idx_terms += len(bucket)
    if missing_shards:
        errors.append(f"Missing {missing_shards} inverted index shards")
    if total_idx_terms < 50000:
        errors.append(f"Inverted index term count unexpectedly low: {total_idx_terms}")

    # 3) 隐私泄露（全站产物与全部分片绝对路径扫描）
    local_path_re = re.compile(r"(/Users/[^\s\"'<>]+|/home/[^\s\"'<>]+|[A-Za-z]:\\Users\\[^\s\"'<>]+)")
    privacy_leaks = 0
    scan_targets = [
        index_html,
        SITE / "manifest.webmanifest",
        SITE / "sw.js",
        index_js_path,
        *idx_shard_paths,
        *doc_shard_paths,
    ]
    for p in scan_targets:
        txt = p.read_text(encoding="utf-8")
        hits = local_path_re.findall(txt)
        if hits:
            privacy_leaks += len(hits)
            errors.append(f"Privacy leak in {p.relative_to(ROOT)}: {hits[:2]}")

    # 4) 首页动态 doc_query 全部可解析 + P2c 事件合并倒序校验
    news = data.get("home_news", [])
    unresolved_news = []
    ev_data_chk = json.loads((DATA_DIR / "events.json").read_text(encoding="utf-8")) if (DATA_DIR / "events.json").exists() else {}
    ev_by_id_chk = {ev["id"]: ev for ev in ev_data_chk.get("events", []) if isinstance(ev, dict) and "id" in ev}
    virt_id_re = re.compile(r"^virt-cal-[a-z0-9-]+-\d{4}-\d{2}$")
    news_ev_cnt = 0
    prev_news_date: str | None = None
    for item in news:
        dq = item.get("doc_query")
        if dq:
            if not any(dq in (d["title"] or "") or dq == d.get("display_title") for d in docs):
                unresolved_news.append(dq)
        eid = item.get("event_id")
        if eid:
            news_ev_cnt += 1
            if eid in ev_by_id_chk:
                if ev_by_id_chk[eid].get("layer") == "D":
                    errors.append(f"home_news should not include D-layer event: {eid}")
                if "external_shock" in (ev_by_id_chk[eid].get("tags") or []):
                    errors.append(f"home_news should not include external_shock event: {eid}")
            elif not virt_id_re.match(eid):
                errors.append(f"Unresolved home_news event_id: {eid}")
        nd = item.get("date", "")
        if re.match(r"^\d{4}-\d{2}-\d{2}$", nd):
            if prev_news_date is not None and nd > prev_news_date:
                errors.append(f"home_news dates not in descending order: {prev_news_date} before {nd}")
            prev_news_date = nd
    if ev_by_id_chk and news_ev_cnt < 1:
        errors.append("home_news missing merged event_id items from events.json")
    if unresolved_news:
        errors.append(f"Unresolved home_news doc_query: {unresolved_news}")

    # 5) 术语、样式与前端关键逻辑一致性（不得残留法律域术语与失效过滤器）
    html_txt = index_html.read_text(encoding="utf-8")
    legacy_terms = [
        "cnlaw", "CNLAW", "fiveplan", "FIVEPLAN", "中国法规通", "司法解释", "民法典", "效力层级",
        "本法暂无条文正文", "立法与司法动态", "相关案由", "lv-constitution", "dom-civil",
        'd.framework === "law"',
    ]
    for term in legacy_terms:
        if term in html_txt:
            errors.append(f"Legacy term '{term}' remains in index.html")
    if "serviceWorker.register" not in html_txt:
        errors.append("Service Worker is not registered in index.html")
    if "function resolveNewsTargetDoc" in html_txt:
        if "display_title" not in html_txt.split("function resolveNewsTargetDoc")[1][:320]:
            errors.append("resolveNewsTargetDoc does not match display_title")

    # 6) 期次档案完整性（一五到十五五共 15 期）
    topics = data.get("taxonomy", {}).get("topics", [])
    if len(topics) != 15:
        errors.append(f"Cycle archive count = {len(topics)}, expected 15")
    labels = {t["label"] for t in topics}
    for want in ["一五", "九五", "十五", "十一五", "十四五", "十五五"]:
        if want not in labels:
            errors.append(f"Cycle label missing: {want}")

    # 7) 卡片必填字段与正文质量校验（空章、私有区乱码、PDF 硬换行退化）
    empty_articles = 0
    pua_hits = 0
    wrapped_docs = []
    pua_re = re.compile(r"[\ue000-\uf8ff\U00100000-\U0010ffff]")
    for d in docs:
        for k in ("framework", "domain", "covered_domains", "title", "display_title", "series_badge",
                  "revision_badge", "pub_date", "sign_date", "issuer", "status", "region", "topic_label",
                  "summary", "source_name", "source_url"):
            if k not in d:
                errors.append(f"doc {d.get('id')} missing field: {k}")
                break
        if not (d.get("summary") or "").strip():
            errors.append(f"doc {d.get('id')} has empty summary")
        if d["status"] == "in_force":
            if d["article_count"] == 0:
                errors.append(f"doc {d['id']} marked in_force but has 0 articles")
            doc_js = (SITE / "data" / "docs" / f"doc_{d['id']}.js").read_text(encoding="utf-8")
            m2 = re.search(r"window\.__thegreatplanDocLoaded\(\d+,(\{.*\})\);", doc_js, re.S)
            if m2:
                dj = json.loads(m2.group(1))
                arts = dj.get("articles") or []
                total_len, total_nl = 0, 0
                for a in arts:
                    txt = (a.get("text") or "").strip()
                    if not txt:
                        empty_articles += 1
                    if pua_re.search(txt):
                        pua_hits += 1
                    total_len += len(txt)
                    total_nl += txt.count("\n")
                if total_nl > 20 and (total_len / total_nl) < 40:
                    wrapped_docs.append(d["display_title"])
    if empty_articles:
        errors.append(f"Found {empty_articles} empty articles in in_force docs")
    if pua_hits:
        errors.append(f"Found {pua_hits} articles containing PUA garbage characters")
    if wrapped_docs:
        errors.append(f"PDF hard-wrap detected (avg line < 40 chars): {wrapped_docs}")

    # 8) 独立量化指标库完整性校验
    ind_js_path = SITE / "data" / "indicators.js"
    ind_records_cnt = 0
    ind_decomp_cnt = 0
    prov_closure_provs = 0
    prov_closure_items = 0
    if not ind_js_path.exists():
        errors.append("Missing site/data/indicators.js")
    else:
        ind_raw_js = ind_js_path.read_text(encoding="utf-8")
        mi = re.search(r"window\.THEGREATPLAN_INDICATORS\s*=\s*(\{.*\})\s*;?\s*$", ind_raw_js, re.S)
        if not mi:
            errors.append("Failed to parse window.THEGREATPLAN_INDICATORS")
        else:
            ind_data = json.loads(mi.group(1))
            cids = {m["id"] for m in ind_data.get("canonical_metrics", [])}
            recs = ind_data.get("records", [])
            rids = {r["id"] for r in recs}
            ind_records_cnt = len(recs)
            for r in recs:
                if r["doc_id"] not in doc_ids:
                    errors.append(f"Indicator {r['id']} references missing doc_id {r['doc_id']}")
                if r["canonical_id"] not in cids:
                    errors.append(f"Indicator {r['id']} references missing canonical_id {r['canonical_id']}")
            decomps = ind_data.get("decomposition_links", [])
            ind_decomp_cnt = len(decomps)
            for dl in decomps:
                if dl["parent_record_id"] not in rids or dl["child_record_id"] not in rids:
                    errors.append(f"Decomposition {dl['id']} has dangling record reference")
            prov_closures = ind_data.get("provincial_closures", [])
            prov_closure_provs = len(prov_closures)
            prov_closure_items = sum(len(p.get("items", [])) for p in prov_closures)
            for pc in prov_closures:
                if pc.get("doc_id_14") not in doc_ids or pc.get("doc_id_15") not in doc_ids:
                    errors.append(f"Provincial closure {pc.get('region')} references missing doc_id")
            if "./data/indicators.js" not in html_txt:
                errors.append("site/index.html does not load ./data/indicators.js")

    # 9) 独立宏观统计库完整性校验
    macro_js_path = SITE / "data" / "macro.js"
    macro_ind_cnt = 0
    if not macro_js_path.exists():
        errors.append("Missing site/data/macro.js")
    else:
        macro_raw_js = macro_js_path.read_text(encoding="utf-8")
        mm = re.search(r"window\.THEGREATPLAN_MACRO\s*=\s*(\{.*\})\s*;?\s*$", macro_raw_js, re.S)
        if not mm:
            errors.append("Failed to parse window.THEGREATPLAN_MACRO")
        else:
            macro_data = json.loads(mm.group(1))
            macro_ind_cnt = len(macro_data.get("indicators", []))
            if macro_ind_cnt == 0:
                errors.append("macro.js has 0 indicators")
            if "./data/macro.js" not in html_txt:
                errors.append("site/index.html does not load ./data/macro.js")

    # 10) 补充说明与资料库完整性校验
    sup_js_path = SITE / "data" / "supplements.js"
    sup_items_cnt = 0
    sup_docs_cnt = 0
    sup_imgs_cnt = 0
    if not sup_js_path.exists():
        errors.append("Missing site/data/supplements.js")
    else:
        sup_raw_js = sup_js_path.read_text(encoding="utf-8")
        ms = re.search(r"window\.THEGREATPLAN_SUPPLEMENTS\s*=\s*(\{.*\})\s*;?\s*$", sup_raw_js, re.S)
        if not ms:
            errors.append("Failed to parse window.THEGREATPLAN_SUPPLEMENTS")
        else:
            sup_data = json.loads(ms.group(1))
            valid_sup_types = {t["id"] for t in sup_data.get("types", []) if isinstance(t, dict) and "id" in t}
            seen_sids: set[str] = set()
            sup_items = sup_data.get("items", [])
            sup_items_cnt = len(sup_items)
            sup_docs_cnt = len({x.get("doc_id") for x in sup_items if x.get("doc_id") in doc_ids})
            for si in sup_items:
                sid = si.get("id")
                if not sid or sid in seen_sids:
                    errors.append(f"Duplicate or missing supplement id: {sid}")
                else:
                    seen_sids.add(sid)
                if si.get("doc_id") not in doc_ids:
                    errors.append(f"Supplement {sid} references missing doc_id {si.get('doc_id')}")
                if valid_sup_types and si.get("type") not in valid_sup_types:
                    errors.append(f"Supplement {sid} has invalid type: {si.get('type')}")
                imgs = si.get("images") or []
                content_txt = (si.get("content") or "").strip()
                if not imgs and not content_txt:
                    errors.append(f"Supplement {sid} has neither embedded images nor fulltext content")
                for rel_img in imgs:
                    img_path = SITE / rel_img.lstrip("./")
                    if not img_path.exists():
                        errors.append(f"Supplement {sid} missing local image asset: {rel_img}")
                    else:
                        sup_imgs_cnt += 1
            if "./data/supplements.js" not in html_txt:
                errors.append("site/index.html does not load ./data/supplements.js")

    # 11) 发布图景展示台脚本与独立样式表校验
    if not (SITE / "data" / "panorama.js").exists():
        errors.append("Missing site/data/panorama.js")
    elif "./data/panorama.js" not in html_txt:
        errors.append("site/index.html does not load ./data/panorama.js")

    # 11b) 十五五重点行业 v2.2 数据与前端引擎校验
    sec_js_path = SITE / "data" / "sectors.js"
    sec_ui_path = SITE / "data" / "sectors_ui.js"
    sec_l1_cnt = 0
    sec_mat_cnt = 0
    sec_col_cnt = 0
    sec_proj_cnt = 0
    sec_evo_cnt = 0
    if not sec_js_path.exists():
        errors.append("Missing site/data/sectors.js")
    else:
        sec_raw_js = sec_js_path.read_text(encoding="utf-8")
        if local_path_re.search(sec_raw_js):
            errors.append("Privacy leak in site/data/sectors.js")
        msec = re.search(r"window\.THEGREATPLAN_SECTORS\s*=\s*(\{.*\})\s*;?\s*$", sec_raw_js, re.S)
        if not msec:
            errors.append("Failed to parse window.THEGREATPLAN_SECTORS")
        else:
            sec_data = json.loads(msec.group(1))
            sec_l1_cnt = len(sec_data.get("taxonomy", []))
            sec_mat_cnt = len(sec_data.get("province_sector_matrix", []))
            if sec_l1_cnt != 18:
                errors.append(f"sectors.js expected 18 L1 sectors, got {sec_l1_cnt}")
            if sec_mat_cnt != 558:
                errors.append(f"sectors.js expected 558 matrix cells, got {sec_mat_cnt}")
            for mc in sec_data.get("province_sector_matrix", []):
                if mc.get("doc_id") not in doc_ids:
                    errors.append(f"sectors.js matrix cell {mc.get('id')} references missing doc_id {mc.get('doc_id')}")
            xidx = sec_data.get("cross_cutting_indexes", {})
            cols_js = xidx.get("policy_columns_index", [])
            projs_js = xidx.get("major_projects_index", [])
            sec_col_cnt = len(cols_js)
            sec_proj_cnt = len(projs_js)
            if sec_col_cnt < 750:
                errors.append(f"sectors.js expected >=750 policy_columns_index entries, got {sec_col_cnt}")
            if sec_proj_cnt < 500:
                errors.append(f"sectors.js expected >=500 major_projects_index entries, got {sec_proj_cnt}")
            for col in cols_js:
                if col.get("doc_id") not in doc_ids:
                    errors.append(f"sectors.js column {col.get('id')} references missing doc_id {col.get('doc_id')}")
            for pr in projs_js:
                if pr.get("doc_id") not in doc_ids:
                    errors.append(f"sectors.js project {pr.get('id')} references missing doc_id {pr.get('doc_id')}")
            evo_js = sec_data.get("advice_outline_evolution", [])
            sec_evo_cnt = len(evo_js)
            if sec_evo_cnt != 32:
                errors.append(f"sectors.js expected 32 advice_outline_evolution regions, got {sec_evo_cnt}")
            for ev in evo_js:
                if ev.get("advice_doc_id") not in doc_ids:
                    errors.append(f"sectors.js evolution {ev.get('region')} missing advice_doc_id {ev.get('advice_doc_id')}")
                if ev.get("outline_doc_id") not in doc_ids:
                    errors.append(f"sectors.js evolution {ev.get('region')} missing outline_doc_id {ev.get('outline_doc_id')}")
        if "./data/sectors.js" not in html_txt:
            errors.append("site/index.html does not load ./data/sectors.js")
    if not sec_ui_path.exists():
        errors.append("Missing site/data/sectors_ui.js")
    else:
        sec_ui_txt = sec_ui_path.read_text(encoding="utf-8")
        if local_path_re.search(sec_ui_txt):
            errors.append("Privacy leak in site/data/sectors_ui.js")
        if "./data/sectors_ui.js" not in html_txt:
            errors.append("site/index.html does not load ./data/sectors_ui.js")
        for fn_sym in ("buildSectorsMarkdownReport", "buildSectorsMatrixCSV", "buildCrossCutFilteredCSV", "copySectorsShareLink", "buildSectorsShareURL", "buildEvolutionCSV", "openSecEvolution"):
            if fn_sym not in sec_ui_txt:
                errors.append(f"site/data/sectors_ui.js missing M4/M3A symbol: {fn_sym}")
        for tpl_sym in ("window.docById", "getSectorsSearchParams"):
            if tpl_sym not in html_txt:
                errors.append(f"site/index.html missing M4 symbol: {tpl_sym}")

    app_css_path = SITE / "assets" / "app.css"
    app_css_kb = 0.0
    if not app_css_path.exists():
        errors.append("Missing site/assets/app.css")
    else:
        app_css_kb = round(app_css_path.stat().st_size / 1024, 1)
        if "./assets/app.css" not in html_txt:
            errors.append("site/index.html does not load ./assets/app.css")

    # 11c) 政策动态 P2a/P2b 产物与符号校验（events.js & events_ui.js & briefs）
    briefs_dir = DATA_DIR / "briefs"
    briefs_files = sorted(briefs_dir.glob("*.md")) if briefs_dir.exists() else []
    ev_briefs_cnt = len(briefs_files)
    if ev_briefs_cnt < 1:
        errors.append("Missing quarterly brief archive in data/briefs/*.md")
    for md_path in briefs_files:
        btxt = md_path.read_text(encoding="utf-8")
        if local_path_re.search(btxt):
            errors.append(f"Privacy leak in {md_path.relative_to(ROOT)}")
        for sec_hdr in ("本期结论", "会议决定", "文件与法规", "资金项目", "数据与口径修订", "闭环状态变化", "下期日历", "来源"):
            if sec_hdr not in btxt:
                errors.append(f"{md_path.relative_to(ROOT)} missing brief section: {sec_hdr}")
    ev_js_path = SITE / "data" / "events.js"
    ev_ui_path = SITE / "data" / "events_ui.js"
    if not ev_js_path.exists():
        errors.append("Missing site/data/events.js")
    else:
        ev_js_txt = ev_js_path.read_text(encoding="utf-8")
        if local_path_re.search(ev_js_txt):
            errors.append("Privacy leak in site/data/events.js")
        if "./data/events.js" not in html_txt:
            errors.append("site/index.html does not load ./data/events.js")
    if not ev_ui_path.exists():
        errors.append("Missing site/data/events_ui.js")
    else:
        ev_ui_txt = ev_ui_path.read_text(encoding="utf-8")
        if local_path_re.search(ev_ui_txt):
            errors.append("Privacy leak in site/data/events_ui.js")
        if "./data/events_ui.js" not in html_txt:
            errors.append("site/index.html does not load ./data/events_ui.js")
        for fn_sym in (
            "renderEventsView", "openEventDrawer", "copyEventCitation", "buildEventsShareURL",
            "buildEventsBriefMarkdown", "selectLoopCell", "setEventsGraphCenter", "downloadEventsBrief",
        ):
            if fn_sym not in ev_ui_txt:
                errors.append(f"site/data/events_ui.js missing P2a/P2b symbol: {fn_sym}")
        for tpl_sym in (
            "eventsNavBtn", "eventsView", "toggleEventsPage", "getEventsSearchParams",
            "getRelatedEventsForDoc", "toggleMacroEventMarks", "getMacroLinkedEvents",
            "doc-events-strip", "macro-rev-banner",
        ):
            if tpl_sym not in html_txt:
                errors.append(f"site/index.html missing P2a/P2b/P2c symbol: {tpl_sym}")

    # 12) B2 性能预算门禁（单文件、索引与 data 目录体积）
    index_html_kb = round(index_html.stat().st_size / 1024, 1)
    index_js_kb = round(index_js_path.stat().st_size / 1024, 1)
    idx_total_kb = round(sum(p.stat().st_size for p in idx_shard_paths) / 1024, 1)
    max_doc_kb = round(max((p.stat().st_size for p in doc_shard_paths), default=0) / 1024, 1)
    data_dir_mb = round(sum(p.stat().st_size for p in (SITE / "data").rglob("*") if p.is_file()) / (1024 * 1024), 2)
    if index_html_kb > 400:
        warnings.append(f"site/index.html exceeds 400 KB budget ({index_html_kb} KB)")
    if index_js_kb > 600:
        warnings.append(f"site/data/index.js exceeds 600 KB budget ({index_js_kb} KB)")
    if idx_total_kb > 10240:
        warnings.append(f"site/data/idx/ exceeds 10 MB budget ({idx_total_kb} KB)")
    if max_doc_kb > 600:
        warnings.append(f"Single doc shard exceeds 600 KB budget ({max_doc_kb} KB)")
    if data_dir_mb > 45.0:
        warnings.append(f"site/data/ exceeds 45 MB budget ({data_dir_mb} MB)")

    # 13) C1-C3 界面与移动端体验门禁（SVG Sprite、31省热度图、SEO/安全区元标签、触摸手势）
    for marker, desc in (
        ('id="uiIconSprite"', "C1 SVG icon sprite"),
        ("CHINA_TILE_COORDS", "C2 31-province coverage tile map"),
        ('name="description"', "C3 meta description"),
        ("viewport-fit=cover", "C3 viewport-fit=cover safe-area"),
        ("touchstart", "C3 mobile touch swipe gestures"),
    ):
        if marker not in html_txt:
            errors.append(f"Missing {desc} ({marker}) in site/index.html")

    # 14) UI 去 AI 味与克制设计门禁（离线视觉资产、收敛字号、去粗左边框、打印隐藏背景与零装饰表情）
    ui_errs: list[str] = []
    for asset_name in ("bg-light.webp", "bg-dark.webp", "brand-mark.png"):
        if not (SITE / "assets" / asset_name).exists():
            ui_errs.append(f"Missing offline visual asset: site/assets/{asset_name}")
    app_css_path = SITE / "assets" / "app.css"
    css_txt = app_css_path.read_text(encoding="utf-8") if app_css_path.exists() else ""
    if "--fs-base:" not in css_txt:
        ui_errs.append("app.css missing --fs-* typography tokens")
    if "body::before" not in css_txt:
        ui_errs.append("app.css missing body::before full-viewport backdrop")
    if "@media print" not in css_txt:
        ui_errs.append("app.css missing @media print backdrop hiding rule")
    if "nth-child(even)" not in css_txt:
        ui_errs.append("app.css missing soft table zebra striping nth-child(even)")
    if "overflow-x: auto" not in css_txt and "overflow-x:auto" not in css_txt:
        ui_errs.append("app.css missing overflow-x: auto for wide tables")
    css_no_root = re.sub(r":root\s*\{[^}]*\}", "", css_txt, count=1, flags=re.S)
    raw_fs = re.findall(r"font-size\s*:\s*\d+(?:\.\d+)?px", css_no_root)
    if raw_fs:
        ui_errs.append(f"app.css contains raw px font-size outside :root: {raw_fs[:6]}")
    thick_bl = re.findall(r"border-left(?:-width)?\s*:\s*[3-9](?:\.\d+)?px", css_txt)
    if thick_bl:
        ui_errs.append(f"app.css contains thick border-left >= 3px: {thick_bl[:6]}")
    html_no_js = re.sub(r"<script.*?</script>", "", html_txt, flags=re.S)
    if "brand-mark.png" not in html_no_js:
        ui_errs.append("index.html missing brand-mark.png emblem/favicon")
    bad_emojis = [em for em in ("⚡", "📥", "🔥", "✨", "🚀", "🎯", "💡", "📊") if em in html_no_js]
    if bad_emojis:
        ui_errs.append(f"index.html contains decorative emojis: {bad_emojis}")
    if "animate-pulse" in html_txt:
        ui_errs.append("index.html contains animate-pulse")
    for ue in ui_errs:
        errors.append(f"[UI] {ue}")

    report = {
        "site_dir": "site/",
        "schema_plans_docs": schema_stats["plans_docs"],
        "schema_indicator_records": schema_stats["indicators_records"],
        "schema_macro_indicators": schema_stats["macro_indicators"],
        "events_records": events_stats["events"],
        "events_topics": events_stats["topics"],
        "events_calendar": events_stats["calendar"],
        "events_loop_status": events_stats["loop_status"],
        "events_briefs": ev_briefs_cnt,
        "documents": len(docs),
        "connected": data["meta"]["connected_doc_count"],
        "articles": data["meta"]["article_count"],
        "doc_links": len(links),
        "idx_shards": len(idx_shards),
        "idx_terms": total_idx_terms,
        "idx_total_kb": idx_total_kb,
        "idx_max_shard_kb": max_idx_kb,
        "index_html_kb": index_html_kb,
        "app_css_kb": app_css_kb,
        "index_js_kb": index_js_kb,
        "max_doc_kb": max_doc_kb,
        "data_dir_mb": data_dir_mb,
        "cycles": len(topics),
        "indicator_records": ind_records_cnt,
        "indicator_decompositions": ind_decomp_cnt,
        "provincial_closure_provs": prov_closure_provs,
        "provincial_closure_items": prov_closure_items,
        "macro_indicators": macro_ind_cnt,
        "sectors_l1": sec_l1_cnt,
        "sectors_matrix_cells": sec_mat_cnt,
        "sectors_columns": sec_col_cnt,
        "sectors_projects": sec_proj_cnt,
        "sectors_evolution_regions": sec_evo_cnt,
        "supplement_items": sup_items_cnt,
        "supplement_docs": sup_docs_cnt,
        "supplement_images": sup_imgs_cnt,
        "missing_docs": missing_docs,
        "missing_shards": missing_shards,
        "dangling_links": dangling_links,
        "empty_articles": empty_articles,
        "pua_hits": pua_hits,
        "privacy_leaks": privacy_leaks,
        "ui_anti_slop": "PASS" if not ui_errs else "FAIL",
        "errors": len(errors),
        "warnings": len(warnings),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if errors:
        print("ERROR DETAILS:", errors)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
