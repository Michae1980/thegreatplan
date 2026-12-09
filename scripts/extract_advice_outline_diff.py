#!/usr/bin/env python3
"""十五五「党委建议 → 人大纲要」32 区域（全国 + 31 省）增量细化对照抽取模块（零第三方依赖）。"""
from __future__ import annotations

import re
from collections import defaultdict


def _pick_verified_quote(art: dict, preferred_sent: str, helpers: dict) -> str:
    """Return a non-empty verbatim substring verified against article text."""
    raw_art = art.get("text") or ""
    compact_ws = helpers["compact_ws"]
    trim_quote = helpers["trim_quote"]
    split_sents = helpers["split_sentences_with_spans"]

    raw_comp = compact_ws(raw_art)
    candidates: list[str] = []
    if preferred_sent:
        candidates.append(trim_quote(preferred_sent, 160))
        candidates.append(preferred_sent.strip())
    for _, _, s in split_sents(raw_art)[:5]:
        candidates.append(trim_quote(s, 160))
        candidates.append(s.strip())

    for cand in candidates:
        c = (cand or "").strip()
        if c and compact_ws(c) in raw_comp:
            return c
    snippet = raw_art.strip()[:120].strip()
    return snippet


def _score_doc_18_sectors(doc: dict, taxonomy_list: list[dict], compiled_pats: dict, helpers: dict, cluster_sids: set[str]) -> dict[str, dict]:
    """Evaluate a single advice or outline document across the 18 symmetric L1 sectors."""
    eval_art = helpers["evaluate_article_for_sector"]
    match_l2 = helpers["match_l2_tags"]
    compute_att = helpers["compute_raw_attention"]
    merge_slots = helpers["merge_slots_5"]
    arts = doc.get("articles") or []
    art_by_seq = {a["seq"]: a for a in arts if "seq" in a}

    per_sec: dict[str, dict] = {}
    for sec in taxonomy_list:
        sid = sec["id"]
        kw_pat, skw_pat = compiled_pats[sid]
        evs = []
        for a in arts:
            ev = eval_art(doc, a, sec, kw_pat, skw_pat)
            if ev:
                evs.append(ev)
        if not evs:
            per_sec[sid] = {
                "raw_attention": 0.0,
                "share": 0.0,
                "l2_tags": [],
                "ref": None,
            }
            continue

        pool = [e for e in evs if not e["is_tail_appendix"] and not e["is_retrospective"]]
        only_non_main = not pool
        if only_non_main:
            pool = evs
        pool.sort(key=lambda x: (-x["score"], x["seq"]))
        best = pool[0]
        merged = merge_slots(pool[:4])
        txt_bundle = "\n".join(e["best_sent"] + " " + " ".join(e["substantive_sents"]) for e in pool)
        l2_tags = match_l2(sec, txt_bundle)
        att, _ = compute_att(
            pool,
            merged,
            l2_tags,
            sid in cluster_sids,
            only_non_main,
            bool(sec.get("regionally_bounded", False)),
        )
        best_art = art_by_seq.get(best["seq"], arts[0] if arts else {})
        quote = _pick_verified_quote(best_art, best.get("best_sent") or "", helpers)
        ref = {
            "doc_id": doc["id"],
            "article_seq": best["seq"],
            "article_no": best.get("no") or f"第{best['seq']}条",
            "article_title": best.get("title") or best.get("group") or best.get("no") or f"第{best['seq']}条",
            "quote": quote,
            "quote_verified": True,
        }
        per_sec[sid] = {
            "raw_attention": float(att),
            "share": 0.0,
            "l2_tags": l2_tags,
            "ref": ref,
        }

    total_att = sum(v["raw_attention"] for v in per_sec.values()) or 1.0
    for sid, v in per_sec.items():
        v["share"] = round(v["raw_attention"] / total_att, 4)
    return per_sec


def _classify_evolution(advice_share: float, outline_share: float, delta_pp: float, added_l2_count: int) -> tuple[str, str]:
    """Assign deterministic evolution tier tag and Chinese label."""
    if advice_share < 0.005 and outline_share >= 0.02:
        return "outline_added", "纲要新增展开"
    if delta_pp >= 1.5 or added_l2_count >= 2:
        return "upgraded", "纲要显著提级"
    if advice_share >= 0.015 and outline_share < 0.005:
        return "advice_only", "建议侧重/纲要精简"
    if outline_share >= 0.015 and advice_share >= 0.005:
        return "sustained", "双向延续深化"
    return "minor", "轻量提及"


def extract_advice_outline_evolution(
    docs_15: list[dict],
    taxonomy_list: list[dict],
    matrix_cells: list[dict],
    policy_columns_index: list[dict],
    major_projects_index: list[dict],
    indicator_data: dict,
    compiled_pats: dict,
    cluster_sectors_by_reg: dict[str, set[str]],
    regions_31: list[str],
    helpers: dict,
) -> list[dict]:
    """Build 32-region (national + 31 provinces) 15th-FYP advice-to-outline evolution pairs."""
    to_hw = helpers["to_halfwidth"]
    adv_by_reg: dict[str, dict] = {}
    out_by_reg: dict[str, dict] = {}
    for d in docs_15:
        lv = d.get("level")
        reg = d.get("region") or "全国"
        if lv in ("central_advice", "provincial_advice"):
            adv_by_reg[reg] = d
        elif lv in ("national_outline", "provincial_outline"):
            out_by_reg[reg] = d

    cell_by_reg_sec = {(c["region"], c["sector_id"]): c for c in matrix_cells}
    col_cnt_by_reg_sec: dict[tuple[str, str], int] = defaultdict(int)
    for col in policy_columns_index:
        col_cnt_by_reg_sec[(col["region"], col["sector_id"])] += 1
    proj_cnt_by_reg_sec: dict[tuple[str, str], int] = defaultdict(int)
    for pr in major_projects_index:
        proj_cnt_by_reg_sec[(pr["region"], pr["sector_id"])] += 1

    cm_by_id = {m["id"]: m for m in indicator_data.get("canonical_metrics", []) if m.get("id")}
    inds_by_doc: dict[int, list[dict]] = defaultdict(list)
    for r in indicator_data.get("indicator_records", []):
        inds_by_doc[r["doc_id"]].append(r)

    ordered_regions = ["全国"] + list(regions_31)
    evolution_list: list[dict] = []

    for reg in ordered_regions:
        adv_doc = adv_by_reg[reg]
        out_doc = out_by_reg[reg]
        adv_arts = adv_doc.get("articles") or []
        out_arts = out_doc.get("articles") or []
        adv_chars = sum(len(a.get("text") or "") for a in adv_arts)
        out_chars = sum(len(a.get("text") or "") for a in out_arts)
        is_communique = adv_chars < 5000
        completeness = "communique_summary" if is_communique else "full_text"
        comp_note = (
            f"{reg}官方未单发十五五建议全文，本库收录全会公报要点（{len(adv_arts)} 条 / {adv_chars} 字），"
            "建议侧字数与行业覆盖度不可与全文建议稿直接横向比较。"
            if is_communique
            else ""
        )

        adv_scored = _score_doc_18_sectors(
            adv_doc, taxonomy_list, compiled_pats, helpers, cluster_sectors_by_reg.get(reg, set())
        )
        nat_out_scored = (
            _score_doc_18_sectors(out_doc, taxonomy_list, compiled_pats, helpers, set())
            if reg == "全国"
            else None
        )

        sector_diffs: list[dict] = []
        upgraded_cnt = 0
        added_cnt = 0
        added_l2_total = 0
        reg_cols_total = 0
        reg_projs_total = 0

        for sec in taxonomy_list:
            sid = sec["id"]
            a_item = adv_scored[sid]
            a_share = float(a_item["share"])
            a_l2 = list(a_item["l2_tags"])

            if reg == "全国":
                o_item = nat_out_scored[sid]
                o_share = float(o_item["share"])
                o_l2 = list(o_item["l2_tags"])
                o_ref = o_item["ref"]
                o_tier = "N/A"
            else:
                mc = cell_by_reg_sec[(reg, sid)]
                o_share = float(mc.get("budget_share", 0.0))
                o_l2 = list(mc.get("l2_tags") or [])
                o_tier = mc.get("priority_tier", "P4")
                if mc.get("article_seq", 0) > 0 and mc.get("quote"):
                    o_ref = {
                        "doc_id": mc["doc_id"],
                        "article_seq": mc["article_seq"],
                        "article_no": mc.get("article_no") or f"第{mc['article_seq']}条",
                        "article_title": mc.get("article_title") or mc.get("article_no") or f"第{mc['article_seq']}条",
                        "quote": mc["quote"],
                        "quote_verified": True,
                    }
                else:
                    o_ref = None

            delta_pp = round((o_share - a_share) * 100.0, 2)
            a_l2_set = set(a_l2)
            added_l2 = [x for x in o_l2 if x not in a_l2_set]
            shared_l2 = [x for x in o_l2 if x in a_l2_set]
            evo_tag, evo_label = _classify_evolution(a_share, o_share, delta_pp, len(added_l2))

            if evo_tag == "upgraded":
                upgraded_cnt += 1
            elif evo_tag == "outline_added":
                added_cnt += 1
            added_l2_total += len(added_l2)

            c_cnt = col_cnt_by_reg_sec[(reg, sid)]
            p_cnt = proj_cnt_by_reg_sec[(reg, sid)]
            reg_cols_total += c_cnt
            reg_projs_total += p_cnt

            sector_diffs.append({
                "sector_id": sid,
                "sector_code": sec["code"],
                "sector_name": sec["name"],
                "evolution_tag": evo_tag,
                "evolution_label": evo_label,
                "advice_share": round(a_share, 4),
                "outline_share": round(o_share, 4),
                "delta_share_pp": delta_pp,
                "outline_priority_tier": o_tier,
                "advice_l2_tags": a_l2,
                "outline_l2_tags": o_l2,
                "added_l2_tags": added_l2,
                "shared_l2_tags": shared_l2,
                "outline_columns_count": c_cnt,
                "outline_projects_count": p_cnt,
                "advice_ref": a_item["ref"],
                "outline_ref": o_ref,
            })

        adv_full_hw = to_hw("\n".join((a.get("text") or "") for a in adv_arts))
        ind_refinements: list[dict] = []
        newly_quant_cnt = 0
        for r in inds_by_doc.get(out_doc["id"], []):
            t2030 = str(r.get("target_2030") or "—")
            t2030_hw = to_hw(t2030)
            nums = re.findall(r"[0-9]+(?:\.[0-9]+)?", t2030_hw)
            is_new_quant = bool(nums and not any(n in adv_full_hw for n in nums))
            q_status = "newly_quantified" if is_new_quant else "carried_from_advice"
            if is_new_quant:
                newly_quant_cnt += 1
            cm = cm_by_id.get(r.get("canonical_id") or "", {})
            ind_refinements.append({
                "indicator_id": r["id"],
                "canonical_id": r.get("canonical_id") or "",
                "metric_name": cm.get("name") or r.get("raw_name") or "",
                "raw_name": r.get("raw_name") or "",
                "unit": cm.get("unit") or "",
                "base_2025": str(r.get("base_2025") or "—"),
                "target_2030": t2030,
                "nature": str(r.get("nature") or cm.get("default_nature") or "预期性"),
                "quant_status": q_status,
                "doc_id": r["doc_id"],
                "article_seq": r.get("article_seq") or 1,
            })

        evolution_list.append({
            "region": reg,
            "is_national": reg == "全国",
            "advice_doc_id": adv_doc["id"],
            "advice_doc_title": adv_doc.get("title") or adv_doc.get("name") or "",
            "advice_date": adv_doc.get("release_date") or adv_doc.get("sign_date") or "",
            "advice_articles_count": len(adv_arts),
            "advice_chars": adv_chars,
            "advice_completeness": completeness,
            "completeness_note": comp_note,
            "outline_doc_id": out_doc["id"],
            "outline_doc_title": out_doc.get("title") or out_doc.get("name") or "",
            "outline_date": out_doc.get("release_date") or out_doc.get("sign_date") or "",
            "outline_articles_count": len(out_arts),
            "outline_chars": out_chars,
            "expansion_ratio": round(out_chars / max(1, adv_chars), 2),
            "summary": {
                "upgraded_l1_count": upgraded_cnt,
                "added_l1_count": added_cnt,
                "added_l2_total": added_l2_total,
                "outline_columns_total": reg_cols_total,
                "outline_projects_total": reg_projs_total,
                "indicators_total": len(ind_refinements),
                "newly_quantified_indicators": newly_quant_cnt,
            },
            "sector_diffs": sector_diffs,
            "indicator_refinements": ind_refinements,
        })

    return evolution_list
