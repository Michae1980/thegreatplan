#!/usr/bin/env python3
"""十五五重点行业 v2.0 严格校验门禁脚本（零第三方依赖）。"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLANS_PATH = ROOT / "data" / "plans.json"
SCHEMA_V2_PATH = ROOT / "schema" / "sectors.v2.schema.json"
INDICATORS_PATH = ROOT / "data" / "indicators.json"
MACRO_PATH = ROOT / "data" / "macro.json"


def compact_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def validate_file(in_path: Path) -> None:
    errors: list[str] = []
    if not SCHEMA_V2_PATH.exists():
        errors.append("Missing schema/sectors.v2.schema.json")
    else:
        try:
            json.loads(SCHEMA_V2_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid schema JSON: {exc}")

    if not in_path.exists():
        raise SystemExit(f"Missing input JSON: {in_path}")

    data = json.loads(in_path.read_text(encoding="utf-8"))
    plans = json.loads(PLANS_PATH.read_text(encoding="utf-8"))
    ind = json.loads(INDICATORS_PATH.read_text(encoding="utf-8"))
    macro = json.loads(MACRO_PATH.read_text(encoding="utf-8"))

    doc_by_id = {d["id"]: d for d in plans["docs"]}
    valid_ind_ids = {m["id"] for m in ind.get("canonical_metrics", [])}
    valid_macro_ids = {m["id"] for m in macro.get("indicators", [])}

    # 1) 顶层必填键与版本号
    req_top = {
        "version", "cycle", "cycle_label", "period", "updated_at", "pillars", "taxonomy",
        "provincial_capacity", "national_emphasis_anchors", "aliases_and_clusters",
        "special_plan_bindings", "non_industry_topics", "province_sector_matrix",
        "sector_records", "vertical_chains", "cross_cutting_indexes",
        "advice_outline_evolution", "unmapped_industry_residual", "audit_summary",
    }
    missing = req_top - set(data.keys())
    if missing:
        errors.append(f"Missing top-level keys: {sorted(missing)}")
    if data.get("version") not in ("2.0.0", "2.1.0", "2.2.0", "2.3.0", "2.4.0"):
        errors.append(f"Expected version 2.0.0..2.4.0, got {data.get('version')}")

    pillars = data.get("pillars", [])
    taxonomy = data.get("taxonomy", [])
    if len(pillars) != 6:
        errors.append(f"Expected 6 pillars, got {len(pillars)}")
    if len(taxonomy) != 18:
        errors.append(f"Expected 18 L1 sectors, got {len(taxonomy)}")

    pillar_counts = Counter(s["pillar_id"] for s in taxonomy)
    for p in pillars:
        if pillar_counts[p["id"]] != 3:
            errors.append(f"Pillar {p['id']} has {pillar_counts[p['id']]} sectors (expected 3)")

    sector_ids = {s["id"] for s in taxonomy}
    linked_ind_refs = 0
    linked_macro_refs = 0
    for s in taxonomy:
        ind_ids = s.get("indicator_ids", [])
        bad_inds = [iid for iid in ind_ids if iid not in valid_ind_ids]
        if bad_inds:
            errors.append(f"Sector {s['id']} has unknown indicator_ids: {bad_inds}")
        linked_ind_refs += len(ind_ids)
        mac_ids = s.get("macro_ids", [])
        if not mac_ids:
            errors.append(f"Sector {s['id']} missing macro_ids mapping")
        bad_macs = [mid for mid in mac_ids if mid not in valid_macro_ids]
        if bad_macs:
            errors.append(f"Sector {s['id']} has unknown macro_ids: {bad_macs}")
        linked_macro_refs += len(mac_ids)

    # 2) 31 省承载力与宁夏“待核实”约束
    caps = data.get("provincial_capacity", [])
    if len(caps) != 31:
        errors.append(f"Expected 31 provincial_capacity rows, got {len(caps)}")
    nx = next((c for c in caps if c["region"] == "宁夏"), None)
    if not nx or nx.get("fiscal_exp_2025_yi") is not None or nx.get("fiscal_exp_status") != "待核实":
        errors.append("Ningxia fiscal expenditure must remain null + '待核实' unless verified")

    # 3) 54/54 专项全绑定
    expected_sp = {d["id"] for d in plans["docs"] if d.get("cycle") == "15th" and d.get("level") in ("national_special", "provincial_special")}
    bound_sp = {b["doc_id"] for b in data.get("special_plan_bindings", [])}
    if expected_sp != bound_sp:
        errors.append(f"Special binding gap: missing={sorted(expected_sp - bound_sp)}, extra={sorted(bound_sp - expected_sp)}")

    # 4) 558 矩阵单元、Σw = 1.0000、P1 ∈ [3, 5] 与 L-N1 原文 100% 校验
    matrix = data.get("province_sector_matrix", [])
    if len(matrix) != 558:
        errors.append(f"Expected 558 matrix cells (31x18), got {len(matrix)}")

    by_reg: dict[str, list[dict]] = defaultdict(list)
    seen_mat: set[tuple[str, str]] = set()
    ln1_total = 0
    ln1_verified = 0

    for c in matrix:
        rk = (c["region"], c["sector_id"])
        if rk in seen_mat:
            errors.append(f"Duplicate matrix cell: {rk}")
        seen_mat.add(rk)
        by_reg[c["region"]].append(c)

        doc = doc_by_id.get(c["doc_id"])
        if not doc:
            errors.append(f"Matrix {c['id']} dangling doc_id={c['doc_id']}")
        elif c["quote"]:
            seq = c["article_seq"]
            if seq < 1 or seq > len(doc["articles"]):
                errors.append(f"Matrix {c['id']} out-of-range article_seq={seq}")
            else:
                raw_txt = doc["articles"][seq - 1].get("text") or ""
                if compact_ws(c["quote"]) not in compact_ws(raw_txt):
                    errors.append(f"Matrix {c['id']} quote substring mismatch")

        for ref in c.get("national_emphasis", {}).get("l_n1_refs", []):
            ln1_total += 1
            ndoc = doc_by_id.get(ref["doc_id"])
            if not ndoc or ref["article_seq"] < 1 or ref["article_seq"] > len(ndoc["articles"]):
                errors.append(f"L-N1 invalid ref in {c['id']}: {ref}")
            else:
                nraw = ndoc["articles"][ref["article_seq"] - 1].get("text") or ""
                if compact_ws(ref["quote"]) in compact_ws(nraw):
                    ln1_verified += 1
                else:
                    errors.append(f"L-N1 quote mismatch in {c['id']} doc={ref['doc_id']} seq={ref['article_seq']}")

    p1_counts_all: list[int] = []
    for reg, cells in by_reg.items():
        if len(cells) != 18:
            errors.append(f"Region {reg} has {len(cells)} cells (expected 18)")
        sw = sum(c["budget_share"] for c in cells)
        if abs(sw - 1.0) > 0.0005:
            errors.append(f"Region {reg} budget_share sum={sw:.4f} != 1.0")
        p1c = sum(1 for c in cells if c["priority_tier"] == "P1")
        p1_counts_all.append(p1c)
        if not (3 <= p1c <= 5):
            errors.append(f"Region {reg} P1 count={p1c} outside [3, 5]")

    # 5) 全量 sector_records 原文溯源、省级零重复、附表零污染
    recs = data.get("sector_records", [])
    rec_verified = 0
    seen_primary: set[tuple[str, str]] = set()
    dup_primary = 0
    appendix_leaks = 0
    for r in recs:
        doc = doc_by_id.get(r["doc_id"])
        if not doc:
            errors.append(f"Record {r['id']} dangling doc_id={r['doc_id']}")
            continue
        seq = r["article_seq"]
        raw = doc["articles"][seq - 1].get("text") or ""
        if compact_ws(r["quote"]) in compact_ws(raw):
            rec_verified += 1
        else:
            errors.append(f"Record {r['id']} quote substring mismatch")
        if r.get("is_primary_provincial_caliber"):
            pk = (r["sector_id"], r["region"])
            if pk in seen_primary:
                dup_primary += 1
            seen_primary.add(pk)
            art = doc["articles"][seq - 1]
            hdr = f"{art.get('no','')} {art.get('title','')}"
            if re.search(r"附表|保障机制|实施保障|规划实施", hdr) and r["substantive_count"] > 0:
                appendix_leaks += 1
    if dup_primary:
        errors.append(f"primary_provincial_duplicates={dup_primary}")
    if appendix_leaks:
        errors.append(f"appendix_primary_leaks={appendix_leaks}")

    # 5b) 专栏库门禁校验（v2.2）
    xidx = data.get("cross_cutting_indexes", {})
    cols_idx = xidx.get("policy_columns_index", [])
    col_verified = 0
    col_docs_set: set[int] = set()
    seen_doc_col: set[tuple[int, str]] = set()
    valid_col_sids = sector_ids | {"comprehensive", "non_industry"}
    if len(cols_idx) < 750:
        errors.append(f"policy_columns_index count={len(cols_idx)} < 750")
    for col in cols_idx:
        did = col.get("doc_id")
        cno = col.get("col_no")
        if (did, cno) in seen_doc_col:
            errors.append(f"Duplicate policy_column (doc_id={did}, col_no={cno})")
        seen_doc_col.add((did, cno))
        if col.get("sector_id") not in valid_col_sids:
            errors.append(f"Column {col.get('id')} invalid sector_id={col.get('sector_id')}")
        doc = doc_by_id.get(did)
        seq = col.get("article_seq", 0)
        if not doc or seq < 1 or seq > len(doc.get("articles") or []):
            errors.append(f"Column {col.get('id')} invalid ref doc={did} seq={seq}")
            continue
        col_docs_set.add(did)
        raw_art = doc["articles"][seq - 1].get("text") or ""
        if col.get("quote") and compact_ws(col["quote"]) in compact_ws(raw_art):
            col_verified += 1
        else:
            errors.append(f"Column {col.get('id')} quote substring mismatch")
    if len(col_docs_set) < 44:
        errors.append(f"policy_columns_index covers only {len(col_docs_set)} docs (< 44)")

    # 5c) 重大工程库门禁校验（v2.2）
    projs_idx = xidx.get("major_projects_index", [])
    proj_verified = 0
    proj_regs_set: set[str] = set()
    proj_nat_sp_cnt = 0
    bad_prep_re = re.compile(r"^(?:以|把|将|对|为|向|从|在|和|与|及|的|了|着|并|或|等)(?!(?:竹代塑|旧换新|工代赈|水定城|城带乡|绿制绿))")
    if len(projs_idx) < 500:
        errors.append(f"major_projects_index count={len(projs_idx)} < 500")
    for pr in projs_idx:
        pname = pr.get("project_name", "")
        if pname.count("“") != pname.count("”") or pname.count('"') % 2 != 0:
            errors.append(f"Project {pr.get('id')} unmatched quotes: {pname}")
        if bad_prep_re.match(pname):
            errors.append(f"Project {pr.get('id')} dangling leading preposition: {pname}")
        if pr.get("sector_id") not in sector_ids:
            errors.append(f"Project {pr.get('id')} invalid sector_id={pr.get('sector_id')}")
        did = pr.get("doc_id")
        seq = pr.get("article_seq", 0)
        doc = doc_by_id.get(did)
        if not doc or seq < 1 or seq > len(doc.get("articles") or []):
            errors.append(f"Project {pr.get('id')} invalid ref doc={did} seq={seq}")
            continue
        proj_regs_set.add(pr.get("region", ""))
        if pr.get("source_level") == "national_special":
            proj_nat_sp_cnt += 1
        raw_art = doc["articles"][seq - 1].get("text") or ""
        if pr.get("quote") and compact_ws(pr["quote"]) in compact_ws(raw_art):
            proj_verified += 1
        else:
            errors.append(f"Project {pr.get('id')} quote substring mismatch")
    if len(proj_regs_set) < 32:
        errors.append(f"major_projects_index covers {len(proj_regs_set)} regions (expected 32: 全国 + 31省)")
    if proj_nat_sp_cnt == 0:
        errors.append("major_projects_index has 0 national_special entries")

    # 5d) 建议→纲要演进对照门禁校验（v2.4 M3A）
    evo_list = data.get("advice_outline_evolution", [])
    evo_regs_set: set[str] = set()
    evo_quotes_total = 0
    evo_quotes_verified = 0
    evo_added_l2_total = 0
    evo_newly_quant_total = 0
    if len(evo_list) != 32:
        errors.append(f"advice_outline_evolution count={len(evo_list)} (expected 32: 全国 + 31省)")
    xj_entry = None
    for ev in evo_list:
        ereg = ev.get("region", "")
        if ereg in evo_regs_set:
            errors.append(f"Duplicate advice_outline_evolution region={ereg}")
        evo_regs_set.add(ereg)
        if ereg == "新疆":
            xj_entry = ev
        adv_did = ev.get("advice_doc_id")
        out_did = ev.get("outline_doc_id")
        if adv_did not in doc_by_id:
            errors.append(f"Evolution {ereg} missing advice_doc_id={adv_did}")
        if out_did not in doc_by_id:
            errors.append(f"Evolution {ereg} missing outline_doc_id={out_did}")
        sdiffs = ev.get("sector_diffs", [])
        if len(sdiffs) != 18:
            errors.append(f"Evolution {ereg} sector_diffs count={len(sdiffs)} (expected 18)")
        for sd_item in sdiffs:
            if sd_item.get("sector_id") not in sector_ids:
                errors.append(f"Evolution {ereg} invalid sector_id={sd_item.get('sector_id')}")
            evo_added_l2_total += len(sd_item.get("added_l2_tags") or [])
            for rf_key in ("advice_ref", "outline_ref"):
                rf = sd_item.get(rf_key)
                if not rf:
                    continue
                evo_quotes_total += 1
                rdid = rf.get("doc_id")
                rseq = rf.get("article_seq", 0)
                rdoc = doc_by_id.get(rdid)
                if not rdoc or rseq < 1 or rseq > len(rdoc.get("articles") or []):
                    errors.append(f"Evolution {ereg}/{sd_item.get('sector_id')} {rf_key} invalid ref doc={rdid} seq={rseq}")
                    continue
                raw_art = rdoc["articles"][rseq - 1].get("text") or ""
                if rf.get("quote") and compact_ws(rf["quote"]) in compact_ws(raw_art):
                    evo_quotes_verified += 1
                else:
                    errors.append(f"Evolution {ereg}/{sd_item.get('sector_id')} {rf_key} quote substring mismatch")
        for ir in ev.get("indicator_refinements", []):
            if ir.get("quant_status") == "newly_quantified":
                evo_newly_quant_total += 1
    if not xj_entry or xj_entry.get("advice_completeness") != "communique_summary":
        errors.append("Evolution 新疆 must be marked advice_completeness=communique_summary")

    # 6) 兜底审计池覆盖率门禁与不计分属性
    res_pool = data.get("unmapped_industry_residual", {})
    if not res_pool.get("scoring_excluded"):
        errors.append("unmapped_industry_residual.scoring_excluded must be True")
    cov_rate = float(res_pool.get("coverage_rate", 0.0))
    if cov_rate < 0.95:
        errors.append(f"unmapped_industry_residual.coverage_rate={cov_rate:.4f} < 0.95")

    # 7) 隐私泄露扫描
    priv_re = re.compile(r"(/Users/[A-Za-z0-9_.\-]+|/home/[A-Za-z0-9_.\-]+|[A-Za-z]:\\Users\\[A-Za-z0-9_.\-]+)")
    raw_txt = in_path.read_text(encoding="utf-8")
    priv_hits = priv_re.findall(raw_txt)
    if priv_hits:
        errors.append(f"Privacy leak in {in_path.name}: {priv_hits[:3]}")

    # 8) 关键省校准快报（实证观测输出）
    summary = {
        "file": str(in_path.relative_to(ROOT)),
        "pillars": len(pillars),
        "l1_sectors": len(taxonomy),
        "matrix_cells": len(matrix),
        "records_total": len(recs),
        "record_quote_verified": f"{rec_verified}/{len(recs)}",
        "ln1_quotes_verified": f"{ln1_verified}/{ln1_total}",
        "p1_range_across_31_provs": [min(p1_counts_all), max(p1_counts_all)],
        "unmapped_coverage_rate": cov_rate,
        "unmapped_clauses": res_pool.get("unmapped_clauses"),
        "total_industry_clauses": res_pool.get("total_industry_clauses"),
        "linked_indicator_refs": linked_ind_refs,
        "linked_macro_refs": linked_macro_refs,
        "policy_columns_total": len(cols_idx),
        "policy_columns_docs": len(col_docs_set),
        "policy_columns_quote_verified": f"{col_verified}/{len(cols_idx)}",
        "major_projects_total": len(projs_idx),
        "major_projects_regions": len(proj_regs_set),
        "major_projects_national_specials": proj_nat_sp_cnt,
        "major_projects_quote_verified": f"{proj_verified}/{len(projs_idx)}",
        "evolution_regions": len(evo_list),
        "evolution_quotes_verified": f"{evo_quotes_verified}/{evo_quotes_total}",
        "evolution_added_l2_total": evo_added_l2_total,
        "evolution_newly_quantified_total": evo_newly_quant_total,
        "privacy_leaks": len(priv_hits),
        "errors": len(errors),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    # 打印代表省 P1 分布，直观审计是否消除 9 倍偏斜
    print("\n--- Benchmark Provinces P1 Sectors ---")
    for bench in ["广东", "江苏", "山东", "浙江", "上海", "北京", "四川", "内蒙古", "海南", "宁夏"]:
        p1_list = sorted(
            [c for c in by_reg[bench] if c["priority_tier"] == "P1"],
            key=lambda x: -x["budget_share"],
        )
        desc = ", ".join(
            f"{c['sector_code']}{c['sector_name'][:5]}({c['budget_share']*100:.1f}%|LQ={c['policy_lq']}|{c['national_emphasis']['highest_layer']})"
            for c in p1_list
        )
        print(f"  {bench} [{p1_list[0]['capacity_tier']}]: {desc}")

    if errors:
        print("ERRORS:", errors)
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="校验十五五重点行业 v2.0 数据契约")
    parser.add_argument("--in", dest="in_path", type=str, default="data/sectors.json")
    args = parser.parse_args()
    p = Path(args.in_path)
    if not p.is_absolute():
        p = ROOT / p
    validate_file(p)


if __name__ == "__main__":
    main()
