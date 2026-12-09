#!/usr/bin/env python3
"""十五五重点行业 v2.0 确定性抽取、预算归一化、三层国家侧重与审计脚本（零第三方依赖）。

读取 data/plans.json、data/sectors_taxonomy.json (v2.0.0) 与 data/indicators.json，
生成 data/sectors.json：
  - 6×3 = 18 对称 L1 主行业省内 100% 预算归一化与 P1–P4 分档
  - 全国政策区位商 LQ（含区域限定赛道防零保护）
  - 2025 省域 GDP/财政承载力分档与双视角计算
  - 三层国家侧重（L-N1 直点 / L-N2 区域战略 / L-N3 国家牌照）
  - 三大横切反查索引（技术攻关 / 重大工程载体 / 国家牌照）
  - 双不计分兜底池（unmapped_industry_residual 与 non_industry_topics）
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_columns_projects import (  # noqa: E402
    clean_project_name,
    extract_major_projects,
    extract_policy_columns,
)
from extract_advice_outline_diff import extract_advice_outline_evolution  # noqa: E402
PLANS_PATH = ROOT / "data" / "plans.json"
TAXONOMY_PATH = ROOT / "data" / "sectors_taxonomy.json"
INDICATORS_PATH = ROOT / "data" / "indicators.json"
MACRO_PATH = ROOT / "data" / "macro.json"

SUBHEAD_RE = re.compile(
    r"^(第[一二三四五六七八九十百]+节[^\n]{0,60}|"
    r"专栏\s*[0-9０-９一二三四五六七八九十]+[^\n]{0,60}|"
    r"（[一二三四五六七八九十]+）[^\n]{0,60}|"
    r"[一二三四五六七八九十]+、[^\n]{0,60}|"
    r"[0-9０-９]+(?:\.[0-9０-９]+)+[^\n]{0,55}|"
    r"[0-9０-９]+[\.、]\s*[^\n]{0,60})$"
)

CORE_CHAPTER_RE = re.compile(
    r"产业|制造|实体经济|新质生产力|科技|科创|创新|数字|数智|智能|能源|电力|海洋|空天|航天|低空|"
    r"绿色低碳|碳达峰|基础设施|现代经济|经济中心|高质量发展|商贸|消费|服务业|金融|文旅|文化|旅游|"
    r"农业|乡村|种业|建筑|建造|房地产|城市更新|交通|物流|航运|生态|环保|安全|应急"
)
TAIL_APPENDIX_RE = re.compile(r"保障机制|实施保障|附表|重大工程包|名词解释|规划实施|全周期推进机制")
RETROSPECTIVE_CHAPTER_RE = re.compile(r"十四五.*成就|发展基础|发展环境|机遇挑战|砥砺五载|回顾|实现良好开局|奠定了坚实基础|面临形势")

POSITIONING_RE = re.compile(
    r"打造|建设|构建|培育|争创|形成|推进.{0,12}(?:强省|强市|高地|基地|集群|中心|示范区|先导区|增长极|经济增长点)|"
    r"成为.{0,12}(?:支柱产业|经济增长点|重要基地|先导区)"
)

TECH_POLICY_RE = re.compile(
    r"攻关|研发|突破|中试|概念验证|实训场|示范应用|应用场景|场景开放|首台[（(]?套[）)]?|"
    r"沙盒监管|触发式监管|适航|空域|标准|知识产权|产业创新工程|风险分担|产业链|供应链|协同"
)

CARRIER_SUFFIX = (
    r"(?:国家实验室|重点实验室|制造业创新中心|技术创新中心|"
    r"产业创新中心|研究中试基地|中试基地|应用中试基地|实训场|训练场|概念验证中心|先导区|示范区|示范工程|"
    r"试验区|产业园|产业园区|科技园|特色园区|航天港|发射场|大科学装置|科学中心|产业基地|产业集聚区|"
    r"算力枢纽|算力中心|超算中心|智算中心|能源基地|光伏基地|风电基地|示范项目|实验室|"
    r"承载区|飞行服务站|科创区|高新区|创新生态圈|产业港|创新高地|训练基地|产业带|走廊|"
    r"抽水蓄能电站|储能电站|储能项目|清洁能源基地|风电母港|火箭大街|航天城|创新公园|国际消费中心|航运中心|物流枢纽)"
)
CARRIER_RE = re.compile(rf"([“\"《]?[\u4e00-\u9fffA-Za-z0-9—\-·]{{2,22}}{CARRIER_SUFFIX}[”\"》]?)")
QUOTED_PROJECT_RE = re.compile(r"([“\"][^”\"\n]{2,14}[”\"](?:工程|计划|基地|平台|飞行服务站|创新生态圈|试验区|先导区|中试基地|训练场|行动))")

GENERIC_CARRIERS = {
    "产业集群", "产业基地", "产业园区", "创新中心", "重点实验室", "示范区", "先导区",
    "示范工程", "示范项目", "重大工程", "中试基地", "概念验证中心", "制造业创新中心",
    "技术创新中心", "产业创新中心", "智算中心", "超算中心", "算力中心", "数据中心",
    "实训场", "训练场", "特色园区", "能源基地", "科研基地", "实验基地", "发展基地",
    "新经济增长点", "产业集聚区", "试验区", "科技园", "产业园", "国家实验室",
    "高质量产业集群", "战略性新兴产业集群", "先进制造业集群", "现代化产业集群",
    "新型基础设施", "特色产业集群", "主导产业集群", "支柱产业集群", "新兴产业集群",
    "未来产业先导区", "人工智能先导区", "未来产业集群", "世界级产业集群", "未来产业示范工程",
    "清洁能源基地", "新能源基地", "新能源产业基地", "储能电站", "储能项目", "核心承载区",
    "飞行服务站", "创新高地", "产业高地", "训练基地", "风电基地", "光伏基地", "抽水蓄能电站",
    "创新生态圈", "产业创新带", "未来产业示范区", "应用先导区", "物流枢纽",
    "人工智能+”行动", "人工智能＋”行动", "人工智能+行动", "科学布局新型储能项目",
    "有条件的地区创建国家人工智能创新应用先导区",
}
CARRIER_BAD_PREFIX = re.compile(
    r"^(?:加快|推进|建设|打造|培育|实施|支持|布局|发展|提升|强化|完善|做强|做优|依托|建成|建立|构建|争创|创建|开展|推动|鼓励|引导|深化|促进|大力|积极|有序|统筹|持续|进一步|高水平|高标准|高质量|一批|若干|多个|各类|重点|具有|深入|全面|完善全省|围绕|科学|动|有条件的地区|国家级)+"
)

QUANT_RE = re.compile(
    r"(?:达到|突破|力争|实现|超过|建成|建设|装机|规模|产值|占比|比重|增长|提高|新增|建成投运|不低于|左右|普及率)?"
    r"[^，,；;。\n]{0,18}[0-9０-９]+(?:\.[0-9０-９]+)?\s*"
    r"(?:万亿元|亿元|千亿元|百亿元|万千瓦|亿千瓦|千瓦|吉瓦|兆瓦|GW|MW|GWh|MWh|万个|个|条|家|座|项|%|百分点|倍|公里|架|颗|万人|亿吨|万吨|台|套)"
    r"[^，,；;。\n]{0,14}"
)

ENUM_RE = re.compile(
    r"(?:[^，,；;。\n]{1,18}、){2,}[^，,；;。\n]{1,22}(?:等(?:战略性新兴|未来|新兴|重点|优势|高技术|特色|新)?(?:产业|领域|行业|赛道|方向|产品|新业态|集群)?|成为新的经济增长点)"
)
DOWNSTREAM_RE = re.compile(
    r"向(?:下游|高端)?[^，,；;。\n]{0,24}(?:等领域|方向)(?:延伸|拓展|配套|应用)"
)

IND_CLAUSE_TRIGGER_RE = re.compile(
    r"(?:大力发展|培育壮大|加快发展|做强做优|提质升级|做大做强|构建|打造|培育)[^。；;\n]{2,45}?"
    r"(?:[\u4e00-\u9fffA-Za-z0-9]{2,12}(?:产业集群|产业基地|制造业|服务业|产业|经济))"
)
UNMAPPED_CLAUSE_SPLIT_RE = re.compile(
    r"(?:的|和|与|及|为|在|以|对|把|将|向|从|到|或|等|与|批|个|项|类|建立|保持|扩大|构筑|增强|争创|争|共同探索|"
    r"吸引集聚|推动|打造|建设|发展|培育|做强|做大|做优|提升|加快|构建|形成|促进|强化|实施|聚焦|引导|"
    r"围绕|统筹|规划|支持|鼓励|丰富|壮大|推进|完善|健全|持续|深入|加快建设|一批|若干|地方|省级|国家级|国家|"
    r"全国|全省|全市|全区|现代|现代化|区域|县域|新型|高质量|特色|优势|支柱|主导|重点|核心|相关|主要|本地|"
    r"优质|优良|标志性|战略性|带动|加强|绘制|发布|承接|外部|更多|家左右|科学优化|有利于|万亿级|千亿|百亿级|[0-9]+年?)"
)
UNMAPPED_PHRASE_RE = re.compile(r"([\u4e00-\u9fffA-Za-z0-9]{2,5}(?:产业集群|产业基地|制造业|服务业|产业|经济))")
GENERIC_IND_TERMS = {
    "现代化产业体系", "现代产业体系", "产业体系", "实体经济", "新质生产力", "传统产业", "新兴产业",
    "未来产业", "战略性新兴产业", "支柱产业", "优势产业", "特色产业", "主导产业", "重点产业",
    "核心产业", "相关产业", "先导产业", "基础产业", "高技术产业", "高新技术产业", "制造业", "先进制造业",
    "现代服务业", "生产性服务业", "生活性服务业", "数字经济", "数字经济核心产业", "绿色经济",
    "实体经济根基", "民营经济", "国有经济", "集体经济", "村集体经济", "新型集体经济", "法治经济", "信用经济",
    "县域经济", "园区经济", "平台经济", "开放型经济", "国民经济", "区域经济", "工业经济", "城市经济", "农村经济",
    "社会经济", "宏观经济", "全球经济", "广东经济", "地方经济", "发展产业", "重点行业", "产业结构", "产业生态",
    "产业链", "产业集群", "产业基地", "产业布局", "产业领域", "消费新业态", "市场经济", "高质量发展",
    "产业升级", "产业转型", "经济体系", "经济结构", "服务业开放", "第三产业", "第二产业", "第一产业", "三次产业",
    "全产业", "各产业", "大产业", "产业", "经济", "服务业", "服务业发展", "服务业优质高效发展", "现代农业大产业",
    "富民产业", "新兴支柱产业", "地标产业", "新经济", "现代化产业", "主要产业", "本地产业", "特色经济", "数字产业",
    "县域特色经济", "协同产业", "接续产业", "替代产业", "配套产业", "上下游产业", "跨界产业", "大健康产业",
    "主特产业", "雄厚经济", "高精尖产业", "高效服务业", "前沿产业",
}

TECH_TACKLING_CURATED = [
    ("关键核心技术与基础软件/工业软件", "ai_compute_security", r"基础软件|工业软件|操作系统|数据库|编译器"),
    ("高性能AI芯片与基础大模型", "ai_compute_security", r"人工智能芯片|基础大模型|科学大模型|多模态"),
    ("算电协同与全国一体化算力网", "ai_compute_security", r"算电协同|一体化算力网|东数西算"),
    ("可信数据空间与高质量数据集", "ai_compute_security", r"可信数据空间|高质量数据集|语料库"),
    ("6G与空天地一体化通信", "ai_compute_security", r"第六代移动通信|6G|空天地一体|5G-A"),
    ("集成电路先进制程与宽禁带半导体", "ic_electronics", r"宽禁带半导体|氧化镓|碳化硅|先进制程|存算一体|光刻"),
    ("物理人工智能与具身智能大小脑", "nev_robotics", r"物理人工智能|具身智能|大小脑|灵巧手|人形机器人"),
    ("高阶自动驾驶与车路云一体化", "nev_robotics", r"车路云一体化|高阶智能驾驶|自动驾驶|车规级芯片"),
    ("高端工业母机与量子/原位计量仪器", "high_end_equip", r"工业母机|高端数控机床|量子计量|原位计量|高端仪器"),
    ("国产大飞机与航空发动机", "aerospace_lowalt", r"C919|C929|国产大飞机|长江—1000A|航空发动机"),
    ("可重复使用商业火箭与卫星互联网", "aerospace_lowalt", r"可重复使用运载|商业航天|卫星互联网|星箭"),
    ("新型低空飞行器与低空适航防控", "aerospace_lowalt", r"垂直起降|eVTOL|适航审定|低空装备"),
    ("细胞基因治疗、核酸与创新药", "biomed_health", r"细胞和基因治疗|核酸药物|抗体药物|创新药|放射性药物"),
    ("超高端医疗影像与智能手术机器人", "biomed_health", r"高分辨磁共振|智能手术机器人|高端医疗器械"),
    ("合成生物制造与酶制剂设计", "biomed_health", r"生物制造|合成生物|酶制剂|智能发酵"),
    ("量子计算、量子通信与精密测量", "frontier_future", r"量子科技|量子计算|量子通信|量子精密测量"),
    ("脑机接口与神经编解码算法", "frontier_future", r"脑机接口|类脑智能|神经活动"),
    ("可控核聚变能工程化实验", "frontier_future", r"可控核聚变|核聚变|聚变能"),
    ("全固态电池与钙钛矿新型电池", "modern_energy", r"固态电池|全固态电池|钙钛矿|新型电池|钠离子电池"),
    ("绿色氢能储运与绿氨醇/可持续航油", "modern_energy", r"绿色氢能|绿氢|氢氨醇|可持续航空燃料"),
    ("煤炭清洁高效利用与现代煤化工", "modern_energy", r"煤炭清洁|煤制油|煤制气|现代煤化工"),
    ("稀土功能材料、超硬与高温合金", "basic_materials", r"稀土功能材料|超硬材料|高温合金|碳纤维|高纯石英"),
    ("种业振兴与商业化生物育种", "modern_agri_forestry", r"生物育种|种业振兴|南繁"),
    ("智能建造与建筑机器人工艺", "urban_construction_re", r"智能建造|建筑机器人|好房子"),
]


def to_halfwidth(s: str) -> str:
    out = []
    for ch in s:
        code = ord(ch)
        if 0xFF10 <= code <= 0xFF19:
            out.append(chr(code - 0xFF10 + 0x30))
        elif ch == "＋":
            out.append("+")
        elif ch == "\u3000":
            out.append(" ")
        else:
            out.append(ch)
    return "".join(out)


def compact_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def mask_excluded(text_hw: str, exclude_kws: list[str]) -> str:
    if not exclude_kws:
        return text_hw
    res = text_hw
    for ex in exclude_kws:
        ex_hw = to_halfwidth(ex).lower()
        if ex_hw:
            res = res.replace(ex_hw, " " * len(ex_hw))
    return res


def split_sentences_with_spans(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    n = len(text)
    start = 0
    for i, ch in enumerate(text):
        is_break = ch in "。\n；;"
        if not is_break and ch == ".":
            prev = text[i - 1] if i > 0 else ""
            nxt = text[i + 1] if i + 1 < n else ""
            if not (prev.isdigit() and nxt.isdigit()):
                cur_seg = text[start:i].strip()
                is_sec_num = bool(re.fullmatch(r"[0-9０-９]+(?:\.[0-9０-９]+)*", cur_seg))
                if not is_sec_num and len(cur_seg) >= 8:
                    if (prev >= "\u4e00" or prev in "）)》”\"%") and (not nxt or nxt in " \t\r\n" or nxt >= "\u4e00" or nxt in "（(“\""):
                        is_break = True
        if is_break:
            seg = text[start : i + 1]
            if seg.strip():
                lpad = len(seg) - len(seg.lstrip())
                rpad = len(seg) - len(seg.rstrip())
                spans.append((start + lpad, i + 1 - rpad, seg.strip()))
            start = i + 1
    if start < n:
        seg = text[start:n]
        if seg.strip():
            lpad = len(seg) - len(seg.lstrip())
            rpad = len(seg) - len(seg.rstrip())
            spans.append((start + lpad, n - rpad, seg.strip()))
    return spans


def split_blocks(text: str, skw_pat: re.Pattern | None = None) -> list[dict]:
    lines = text.splitlines(keepends=True)
    blocks: list[dict] = []
    cur_head = ""
    cur_is_col = False
    cur_is_short_topic = False
    cur_chunks: list[str] = []
    cur_start = 0
    pos = 0

    def flush_block(end_pos: int) -> None:
        raw_block = "".join(cur_chunks)
        if raw_block.strip():
            blocks.append({
                "heading": cur_head,
                "is_column": cur_is_col,
                "is_short_topic": cur_is_short_topic,
                "raw": raw_block,
                "start": cur_start,
                "end": end_pos,
            })

    for ln in lines:
        stripped = ln.strip()
        stripped_hw = to_halfwidth(stripped)
        cleaned_short = stripped_hw.lstrip(".·•-— ").strip()
        is_short_topic = bool(
            skw_pat
            and 2 <= len(cleaned_short) <= 22
            and not any(p in cleaned_short for p in ("。", "，", "；", ",", ";"))
            and skw_pat.search(cleaned_short.lower())
        )
        is_sub = bool(stripped and len(stripped) <= 55 and SUBHEAD_RE.match(stripped_hw)) or is_short_topic
        if is_sub:
            flush_block(pos)
            cur_head = stripped
            cur_is_col = stripped_hw.startswith("专栏") or is_short_topic
            cur_is_short_topic = is_short_topic
            cur_chunks = [ln]
            cur_start = pos
        else:
            cur_chunks.append(ln)
        pos += len(ln)
    flush_block(pos)
    return blocks


def compile_sector_patterns(sector: dict) -> tuple[re.Pattern, re.Pattern]:
    kws = sorted({to_halfwidth(k).lower() for k in sector.get("keywords", []) if k}, key=len, reverse=True)
    skws = sorted({to_halfwidth(k).lower() for k in sector.get("strong_keywords", []) if k}, key=len, reverse=True)
    kw_pat = re.compile("|".join(re.escape(k) for k in kws))
    skw_pat = re.compile("|".join(re.escape(k) for k in (skws or kws[:3])))
    return kw_pat, skw_pat


def extract_clean_carriers(win: str, sector: dict, kw_pat: re.Pattern, full_sent: str) -> list[str]:
    car_kws = [to_halfwidth(x).lower() for x in sector.get("carrier_keywords", [])]
    car_ex = [to_halfwidth(x).lower() for x in sector.get("carrier_exclude_keywords", [])]
    res: list[str] = []
    cands: list[tuple[str, int, int]] = []
    for m in CARRIER_RE.finditer(win):
        cands.append((m.group(1), m.start(), m.end()))
    for m in QUOTED_PROJECT_RE.finditer(win):
        cands.append((m.group(1), m.start(), m.end()))

    for raw_c, st, ed in cands:
        cand = raw_c.strip("“”\"《》")
        cand = CARRIER_BAD_PREFIX.sub("", cand)
        cand_hw = to_halfwidth(cand).lower()
        if len(cand) < 4 or cand in GENERIC_CARRIERS:
            continue
        if any(x in cand for x in ("“", "”", "\"", "等", "、", "，", ",", "。", "和", "及", "序号", "工程包")):
            continue
        if re.match(r"^(?:个|项|家|座|条|批|种|套|省|市|年|动|投产|\d)", cand):
            continue
        if any(ex in cand_hw for ex in car_ex):
            continue
        has_affinity = bool(kw_pat.search(cand_hw) or any(ck in cand_hw for ck in car_kws))
        if not has_affinity:
            near = win[max(0, st - 22) : min(len(win), ed + 14)]
            if "、" not in near and kw_pat.search(to_halfwidth(near).lower()):
                has_affinity = True
        if cand in ("未来产业示范工程", "未来产业发展示范工程") and "、" in full_sent:
            continue
        if has_affinity and cand not in res:
            res.append(cand)
    return res


def extract_clean_quants(win: str, sector: dict) -> list[str]:
    q_ex = [to_halfwidth(x).lower() for x in sector.get("quant_exclude_keywords", [])]
    w_hw = to_halfwidth(win)
    if ENUM_RE.search(w_hw):
        return []
    if re.search(r"[0-9]+\s*个(?:万亿级|五千亿级|千亿级|百亿级)产业", w_hw):
        return []
    res: list[str] = []
    for m in QUANT_RE.finditer(w_hw):
        qa = m.group(0).strip(" ，,。；;、")
        qa_low = qa.lower()
        if re.fullmatch(r"(?:到)?(?:202[0-9]|203[0-9])年?", qa):
            continue
        if re.match(r"^(?:030|025|202\d|203\d)年", qa) or "序号领域" in qa:
            continue
        if any(ex in qa_low for ex in q_ex):
            continue
        if len(qa) >= 4 and qa not in res:
            res.append(qa)
    return res


def is_pure_enum_sentence(sent_hw: str, sector: dict, kw_pat: re.Pattern) -> bool:
    if not ENUM_RE.search(sent_hw):
        return False
    # 明确包含省级产业体系、支柱集群、万亿级/先导产业部署纲领的句子，保留为实质部署句
    if re.search(r"做大做强|先导产业|支柱产业|主导产业|万亿级|五千亿级|千亿级|产业体系|集群体系|先进制造业集群", sent_hw):
        return False
    rest = sent_hw
    hit_in_enum = False
    for em in list(ENUM_RE.finditer(sent_hw)):
        if kw_pat.search(em.group(0)):
            hit_in_enum = True
        rest = rest.replace(em.group(0), " ")
    if not hit_in_enum:
        return False
    if kw_pat.search(rest):
        return False
    for terms in (sector.get("value_chain_rules") or {}).values():
        for t in terms:
            thw = to_halfwidth(t).lower()
            if len(thw) >= 3 and thw in rest:
                return False
    if extract_clean_carriers(rest, sector, kw_pat, rest) or extract_clean_quants(rest, sector):
        return False
    return True


def trim_quote(raw_text: str, max_len: int = 210) -> str:
    s = raw_text.strip()
    if len(s) <= max_len:
        return s
    cut = s[:max_len]
    for sep in ("。", ".", "；", ";", "，", ",", "、"):
        idx = cut.rfind(sep)
        if idx >= 45:
            return cut


def merge_slots_5(top_evals: list[dict]) -> dict:
    """Merge 5-slot fields across top evaluated articles with deterministic deduplication."""
    best = top_evals[0]
    merged_slots = {
        "positioning": best["slots_5"]["positioning"],
        "value_chain": [],
        "tech_and_policy": [],
        "carriers": [],
        "quantitative_anchors": [],
    }
    for k in ("value_chain", "tech_and_policy", "carriers", "quantitative_anchors"):
        seen_k: set[str] = set()
        limit = 8 if k == "carriers" else 6
        for ev in top_evals:
            for item in ev["slots_5"][k]:
                if item not in seen_k:
                    seen_k.add(item)
                    merged_slots[k].append(item)
                    if len(merged_slots[k]) >= limit:
                        break
            if len(merged_slots[k]) >= limit:
                break
    if not merged_slots["positioning"]:
        for ev in top_evals:
            if ev["slots_5"]["positioning"]:
                merged_slots["positioning"] = ev["slots_5"]["positioning"]
                break
    return merged_slots[: idx + 1]
    return cut


def merge_slots_5(top_evals: list[dict]) -> dict:
    """Merge 5-slot fields across top evaluated articles with deterministic deduplication."""
    best = top_evals[0]
    merged_slots = {
        "positioning": best["slots_5"]["positioning"],
        "value_chain": [],
        "tech_and_policy": [],
        "carriers": [],
        "quantitative_anchors": [],
    }
    for k in ("value_chain", "tech_and_policy", "carriers", "quantitative_anchors"):
        seen_k: set[str] = set()
        limit = 8 if k == "carriers" else 6
        for ev in top_evals:
            for item in ev["slots_5"][k]:
                if item not in seen_k:
                    seen_k.add(item)
                    merged_slots[k].append(item)
                    if len(merged_slots[k]) >= limit:
                        break
            if len(merged_slots[k]) >= limit:
                break
    if not merged_slots["positioning"]:
        for ev in top_evals:
            if ev["slots_5"]["positioning"]:
                merged_slots["positioning"] = ev["slots_5"]["positioning"]
                break
    return merged_slots


def extract_slots_5(
    sector: dict,
    direct_sents: list[str],
    all_hit_sents: list[str],
    kw_pat: re.Pattern,
) -> dict:
    source_sents = direct_sents or all_hit_sents

    positioning = ""
    for s in source_sents:
        s_hw = to_halfwidth(s)
        if POSITIONING_RE.search(s_hw) and not is_pure_enum_sentence(s_hw.lower(), sector, kw_pat):
            positioning = trim_quote(s, 120)
            break
    if not positioning and source_sents:
        positioning = trim_quote(source_sents[0], 110)

    joined_hw = mask_excluded(to_halfwidth("\n".join(source_sents)).lower(), sector.get("exclude_keywords", []))
    value_chain: list[str] = []
    for chain_name, terms in (sector.get("value_chain_rules") or {}).items():
        if any(to_halfwidth(t).lower() in joined_hw for t in terms):
            value_chain.append(chain_name)

    tech_and_policy: list[str] = []
    seen_tp: set[str] = set()
    for s in source_sents:
        for clause in re.split(r"[，,；;。\n]+", s):
            c = clause.strip()
            c_hw = to_halfwidth(c)
            if 6 <= len(c) <= 44 and TECH_POLICY_RE.search(c_hw):
                if c not in seen_tp:
                    seen_tp.add(c)
                    tech_and_policy.append(c)
                    if len(tech_and_policy) >= 6:
                        break
        if len(tech_and_policy) >= 6:
            break

    carriers: list[str] = []
    seen_car: set[str] = set()
    for s in source_sents:
        sub_windows = [s] if len(s) <= 65 else [
            seg.strip() for seg in re.split(r"[，,；;。\n]+", s)
            if seg.strip() and (kw_pat.search(mask_excluded(to_halfwidth(seg).lower(), sector.get("exclude_keywords", []))) or len(source_sents) <= 2)
        ]
        if not sub_windows and len(s) <= 130:
            sub_windows = [s]
        for win in sub_windows:
            for cand in extract_clean_carriers(win, sector, kw_pat, s):
                if cand not in seen_car:
                    seen_car.add(cand)
                    carriers.append(cand)
                    if len(carriers) >= 8:
                        break
        if len(carriers) >= 8:
            break

    quantitative_anchors: list[str] = []
    seen_qa: set[str] = set()
    for s in source_sents:
        clauses = [seg.strip() for seg in re.split(r"[，,；;。\n]+", s) if seg.strip()]
        matched_windows: list[str] = []
        for idx_c, cl in enumerate(clauses):
            if kw_pat.search(mask_excluded(to_halfwidth(cl).lower(), sector.get("exclude_keywords", []))):
                matched_windows.append(cl)
                if (
                    idx_c + 1 < len(clauses)
                    and len(clauses[idx_c + 1]) <= 26
                    and "、" not in clauses[idx_c + 1]
                    and re.search(r"[0-9０-９]", clauses[idx_c + 1])
                ):
                    matched_windows.append(clauses[idx_c + 1])
        for win in matched_windows:
            for qa in extract_clean_quants(win, sector):
                if qa not in seen_qa:
                    seen_qa.add(qa)
                    quantitative_anchors.append(qa)
                    if len(quantitative_anchors) >= 5:
                        break
        if len(quantitative_anchors) >= 5:
            break

    return {
        "positioning": positioning,
        "value_chain": value_chain,
        "tech_and_policy": tech_and_policy,
        "carriers": carriers,
        "quantitative_anchors": quantitative_anchors,
    }


def evaluate_article_for_sector(
    doc: dict,
    art: dict,
    sector: dict,
    kw_pat: re.Pattern,
    skw_pat: re.Pattern,
) -> dict | None:
    art_no = art.get("no") or ""
    art_title = art.get("title") or ""
    art_group = art.get("group") or ""
    raw_text = art.get("text") or ""
    excl = sector.get("exclude_keywords", [])
    hdr_full = f"{art_group} {art_no} {art_title}"
    header_hw = mask_excluded(to_halfwidth(hdr_full).lower(), excl)
    text_hw = mask_excluded(to_halfwidth(raw_text).lower(), excl)

    header_hit = bool(skw_pat.search(header_hw) or kw_pat.search(mask_excluded(to_halfwidth(f"{art_no} {art_title}").lower(), excl)))
    body_hits = kw_pat.findall(text_hw)
    strong_hits = skw_pat.findall(text_hw)
    if not header_hit and not body_hits:
        return None

    is_tail_appendix = bool(TAIL_APPENDIX_RE.search(hdr_full))
    is_retrospective = bool(art["seq"] <= 3 and RETROSPECTIVE_CHAPTER_RE.search(hdr_full))
    is_core_chapter = (not is_tail_appendix and not is_retrospective) and bool(CORE_CHAPTER_RE.search(hdr_full))

    blocks = split_blocks(raw_text, skw_pat)

    subhead_hit = False
    column_hit = False
    substantive_sents: list[str] = []
    enum_sents: list[str] = []
    downstream_sents: list[str] = []
    all_hit_sents: list[str] = []
    best_sent = ""
    best_sent_score = -1

    for blk in blocks:
        bhead_hw = mask_excluded(to_halfwidth(blk["heading"]).lower(), excl)
        blk_head_match = bool(bhead_hw and (skw_pat.search(bhead_hw) or kw_pat.search(bhead_hw)))
        if blk_head_match and not is_tail_appendix and not is_retrospective:
            subhead_hit = True
            if blk["is_column"]:
                column_hit = True

        blk_sents = split_sentences_with_spans(blk["raw"])
        for sent_idx, (_, _, sent) in enumerate(blk_sents):
            sent_hw = mask_excluded(to_halfwidth(sent).lower(), excl)
            m_list = kw_pat.findall(sent_hw)
            is_title_line = bool(len(sent) <= 45 and (SUBHEAD_RE.match(to_halfwidth(sent)) or sent.strip() == blk["heading"]))
            inherit_topic = bool(
                blk["is_short_topic"]
                and blk_head_match
                and not is_title_line
                and sent_idx <= 2
                and len(sent) <= 260
                and not is_tail_appendix
            )
            if not m_list and not inherit_topic:
                continue
            if is_tail_appendix or len(sent) > 500:
                if sent not in all_hit_sents and m_list:
                    all_hit_sents.append(sent)
                continue
            if sent in all_hit_sents:
                continue
            if not is_title_line:
                all_hit_sents.append(sent)

            is_enum = is_pure_enum_sentence(sent_hw, sector, kw_pat) if m_list else False
            is_down = bool(DOWNSTREAM_RE.search(sent_hw) and not blk_head_match and len(m_list) <= 1)
            if is_enum:
                enum_sents.append(sent)
            elif is_down:
                downstream_sents.append(sent)
            elif not is_title_line:
                substantive_sents.append(sent)

            if not is_title_line:
                sc = len(m_list) * 10
                if inherit_topic:
                    sc += 25
                if not is_enum and not is_down:
                    sc += 35
                if blk_head_match:
                    sc += 25
                if blk["is_column"]:
                    sc += 15
                if QUANT_RE.search(to_halfwidth(sent)):
                    sc += 10
                if sc > best_sent_score:
                    best_sent_score = sc
                    best_sent = sent

    if not all_hit_sents and raw_text.strip():
        first_spans = split_sentences_with_spans(raw_text)
        if first_spans:
            best_sent = first_spans[0][2]
            all_hit_sents = [best_sent]
            if not is_tail_appendix and not is_retrospective and header_hit:
                substantive_sents = [best_sent]

    slots_5 = extract_slots_5(sector, substantive_sents, all_hit_sents, kw_pat)

    score = 0
    if header_hit:
        score += 50
    if subhead_hit:
        score += 40
    if column_hit:
        score += 20
    if is_core_chapter:
        score += 25
    score += min(len(substantive_sents), 8) * 10
    score += min(len(slots_5["carriers"]), 4) * 10
    score += min(len(slots_5["quantitative_anchors"]), 3) * 10
    if not substantive_sents and enum_sents:
        score -= 25
    if is_tail_appendix:
        score -= 200
    if is_retrospective:
        score -= 120

    return {
        "seq": art["seq"],
        "no": art_no,
        "title": art_title,
        "group": art_group,
        "header_hit": header_hit,
        "subhead_hit": subhead_hit,
        "column_hit": column_hit,
        "is_core_chapter": is_core_chapter,
        "is_tail_appendix": is_tail_appendix,
        "is_retrospective": is_retrospective,
        "hit_count": len(body_hits) + (1 if header_hit else 0),
        "strong_hit_count": len(strong_hits) + (1 if header_hit else 0),
        "substantive_sents": substantive_sents,
        "enum_sents": enum_sents,
        "downstream_sents": downstream_sents,
        "all_hit_sents": all_hit_sents,
        "best_sent": best_sent,
        "slots_5": slots_5,
        "score": score,
    }


def match_l2_tags(sector: dict, text_bundle: str) -> list[str]:
    hw = mask_excluded(to_halfwidth(text_bundle).lower(), sector.get("exclude_keywords", []))
    out: list[str] = []
    for l2 in sector.get("l2_directions", []):
        if any(to_halfwidth(kw).lower() in hw for kw in l2.get("keywords", [])):
            out.append(l2["name"])
    return out


def compute_raw_attention(
    pool: list[dict],
    merged_slots: dict,
    l2_tags: list[str],
    in_cluster: bool,
    only_non_main: bool,
    is_regionally_bounded: bool,
) -> tuple[float, int]:
    """基于核心主场Top2章结构、对数专注深度与省集群表态计算注意力（隔离省专、消弭长文本/模板章偏置）。"""
    focused_pool = pool[:2]
    substantive_cnt = sum(len(ev["substantive_sents"]) for ev in pool)
    focused_subst = min(18, sum(len(ev["substantive_sents"]) for ev in focused_pool))
    focused_strong = min(18, sum(ev["strong_hit_count"] for ev in focused_pool))
    hit_cnt = sum(ev["hit_count"] for ev in pool)

    if only_non_main or substantive_cnt == 0:
        if is_regionally_bounded and substantive_cnt == 0:
            return 0.0, 0
        if hit_cnt == 0:
            return 0.0, 0
        return round(0.25 * math.log1p(min(10, hit_cnt)), 4), 0

    has_header = any(ev["header_hit"] for ev in focused_pool)
    has_sub_or_col = any(ev["subhead_hit"] or ev["column_hit"] for ev in focused_pool)
    core_arts = [ev for ev in focused_pool if ev["is_core_chapter"] and ev["substantive_sents"]]
    # 使产业核心章内的专门子节/专栏与独立模板章等权，防止横向模板章垄断 P1
    struct_pts = 0.0
    if has_header and has_sub_or_col:
        struct_pts = 3.1
    elif has_sub_or_col and core_arts:
        struct_pts = 2.7
    elif has_header:
        struct_pts = 2.3
    elif core_arts:
        struct_pts = 1.0

    support_pts = min(5, len(merged_slots["carriers"]) + len(merged_slots["quantitative_anchors"]))
    att = (
        struct_pts
        + 2.1 * math.log1p(focused_subst)
        + 1.3 * math.log1p(focused_strong)
        + 0.65 * len(l2_tags)
        + 0.65 * support_pts
        + (2.8 if in_cluster else 0.0)
    )
    # 幂次锐化动态范围，拉开省内主攻支柱（P1）与一般配角（P3/P4）的梯度
    return round(att ** 1.65, 4), substantive_cnt


def extract_national_l1_refs(
    tax: dict,
    docs_by_id: dict[int, dict],
    nat_docs: list[dict],
    compiled_pats: dict[str, tuple[re.Pattern, re.Pattern]],
) -> dict[tuple[str, str], list[dict]]:
    """从中央建议、国家纲要及 39 份国家专项中抽取 L-N1 直接点省/点基地实证引文（100%原文子串核验）。"""
    place_map: dict[str, list[str]] = tax["national_emphasis_anchors"]["place_to_region"]
    sp_by_doc: dict[int, dict] = {b["doc_id"]: b for b in tax["special_plan_bindings"]}

    # 按地区聚合地区名+标志地名检索词
    region_terms: dict[str, list[str]] = {}
    for reg_obj in tax["provincial_capacity"]:
        reg = reg_obj["region"]
        terms = [reg] + list(place_map.get(reg, []))
        terms = sorted(set(terms), key=len, reverse=True)
        region_terms[reg] = terms

    l_n1_map: dict[tuple[str, str], list[dict]] = defaultdict(list)
    seen_doc_seq: dict[tuple[str, str], set[tuple[int, int]]] = defaultdict(set)

    for nd in nat_docs:
        did = nd["id"]
        lv = nd["level"]
        sp = sp_by_doc.get(did)
        bound_sectors = set(sp["sector_ids"]) if sp else set()
        for a in nd.get("articles") or []:
            seq = a["seq"]
            raw_text = a.get("text") or ""
            art_title = a.get("title") or a.get("no") or ""
            for _, _, sent in split_sentences_with_spans(raw_text):
                if len(sent) < 10 or len(sent) > 360:
                    continue
                sent_hw = to_halfwidth(sent).lower()

                matched_regs: list[tuple[str, str]] = []
                for reg, rterms in region_terms.items():
                    for rt in rterms:
                        if rt in sent:
                            # 避免“江苏”与普通词误拼等，地名直接子串匹配已较准确
                            matched_regs.append((reg, rt))
                            break
                if not matched_regs:
                    continue

                for sec in tax["taxonomy"]:
                    sid = sec["id"]
                    if lv == "national_special" and sid not in bound_sectors:
                        continue
                    kw_pat, _ = compiled_pats[sid]
                    excl = sec.get("exclude_keywords", [])
                    sent_clean = mask_excluded(sent_hw, excl)
                    direct_match = bool(kw_pat.search(sent_clean) or kw_pat.search(mask_excluded(to_halfwidth(art_title).lower(), excl)))
                    sp_core_match = bool(lv == "national_special" and sp and sp["binding_type"] == "core_sector" and sid in bound_sectors and sid in compiled_pats)
                    if not direct_match and not sp_core_match:
                        continue
                    # 对于国家级非核心句，必须句中直接含行业关键词或该章标题直命中
                    if not direct_match and sp and sp["binding_type"] != "core_sector":
                        continue

                    q = trim_quote(sent, 200)
                    if not q or compact_ws(q) not in compact_ws(raw_text):
                        continue
                    for reg, matched_place in matched_regs:
                        key = (reg, sid)
                        if (did, seq) in seen_doc_seq[key]:
                            continue
                        seen_doc_seq[key].add((did, seq))
                        l_n1_map[key].append({
                            "doc_id": did,
                            "title": nd.get("name") or nd["title"],
                            "level": lv,
                            "article_seq": seq,
                            "article_no": a.get("no") or f"第{seq}章",
                            "matched_place": matched_place,
                            "quote": q,
                            "quote_verified": True,
                        })

    # 每对 (region, sector) 仅保留最核心的前 4 条（中央建议/国家纲要优先）
    rank_lv = {"central_advice": 0, "national_outline": 1, "national_special": 2}
    for k, refs in l_n1_map.items():
        refs.sort(key=lambda r: (rank_lv.get(r["level"], 9), r["doc_id"], r["article_seq"]))
        l_n1_map[k] = refs[:4]
    return l_n1_map


def build_v2(selected_sector_ids: list[str] | None = None) -> dict:
    plans = json.loads(PLANS_PATH.read_text(encoding="utf-8"))
    tax = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8"))
    ind_data = json.loads(INDICATORS_PATH.read_text(encoding="utf-8"))
    valid_ind_ids = {m["id"] for m in ind_data.get("canonical_metrics", [])}
    macro_data = json.loads(MACRO_PATH.read_text(encoding="utf-8"))
    valid_macro_ids = {m["id"] for m in macro_data.get("indicators", [])}

    docs_15 = [d for d in plans["docs"] if d.get("cycle") == "15th"]
    docs_by_id = {d["id"]: d for d in docs_15}
    for d in docs_15:
        for i, a in enumerate(d.get("articles") or [], 1):
            a["seq"] = i

    taxonomy_list = tax["taxonomy"]
    target_sectors = taxonomy_list if not selected_sector_ids else [s for s in taxonomy_list if s["id"] in set(selected_sector_ids)]
    sec_by_id = {s["id"]: s for s in taxonomy_list}
    cap_by_reg = {c["region"]: c for c in tax["provincial_capacity"]}

    compiled_pats = {s["id"]: compile_sector_patterns(s) for s in taxonomy_list}

    # 省集群索引
    cluster_sectors_by_reg: dict[str, set[str]] = defaultdict(set)
    for cl in tax["aliases_and_clusters"]:
        for sid in cl["mapped_sector_ids"]:
            cluster_sectors_by_reg[cl["region"]].add(sid)

    # 专项映射与省级证据丰度准备
    sp_by_doc: dict[int, dict] = {b["doc_id"]: b for b in tax["special_plan_bindings"]}
    prov_sp_by_reg_sec: dict[tuple[str, str], list[int]] = defaultdict(list)
    for b in tax["special_plan_bindings"]:
        if b["level"] == "provincial_special":
            for sid in b["sector_ids"]:
                prov_sp_by_reg_sec[(b["region"], sid)].append(b["doc_id"])

    # 指标数量索引 (region, sector)
    doc_region = {d["id"]: d["region"] for d in docs_15}
    ind_ids_by_reg: dict[str, set[str]] = defaultdict(set)
    for rec in ind_data.get("indicator_records", []):
        rreg = doc_region.get(rec["doc_id"])
        if rreg:
            ind_ids_by_reg[rreg].add(rec["canonical_id"])

    # ---------- Step A: 抽取全部 sector_records（118 份十五五文档） ----------
    records: list[dict] = []
    verified_quotes = 0
    recs_by_sec_reg_lv: dict[tuple[str, str, str], dict] = {}
    prov_outline_evals: dict[tuple[str, str], dict] = {}
    prov_advice_hits: set[tuple[str, str]] = set()

    for sec in target_sectors:
        sid = sec["id"]
        kw_pat, skw_pat = compiled_pats[sid]

        for d in sorted(docs_15, key=lambda x: (x["level"], x["region"], x["id"])):
            did = d["id"]
            lv = d["level"]
            reg = d["region"]
            sp_info = sp_by_doc.get(did)
            if sp_info is not None and sid not in sp_info["sector_ids"]:
                continue

            art_evals: list[dict] = []
            for a in d.get("articles") or []:
                ev = evaluate_article_for_sector(d, a, sec, kw_pat, skw_pat)
                if ev:
                    art_evals.append(ev)
            if not art_evals:
                continue

            clean_evals = [ev for ev in art_evals if not ev["is_tail_appendix"] and not ev["is_retrospective"]]
            only_non_main = False
            pool = clean_evals
            if not pool:
                pool = art_evals
                only_non_main = True

            pool.sort(key=lambda x: (-x["score"], x["seq"]))
            best = pool[0]
            top_evals = pool[:3]
            merged_slots = merge_slots_5(top_evals)

            text_bundle = "\n".join(ev["best_sent"] for ev in pool if ev["best_sent"]) + "\n" + best["no"] + " " + best["title"]
            for ev in top_evals:
                text_bundle += "\n" + "\n".join(ev["substantive_sents"][:8])
            l2_tags = match_l2_tags(sec, text_bundle)

            best_art_obj = d["articles"][best["seq"] - 1]
            raw_best_txt = best_art_obj.get("text") or ""
            quote = trim_quote(best["best_sent"], 210)
            if not quote or compact_ws(quote) not in compact_ws(raw_best_txt):
                quote = trim_quote(raw_best_txt, 160)
            q_ok = bool(quote and compact_ws(quote) in compact_ws(raw_text_val := raw_best_txt))

            extra_quotes: list[dict] = []
            for ev in pool[1:4]:
                if not ev["best_sent"]:
                    continue
                art_obj = d["articles"][ev["seq"] - 1]
                eq = trim_quote(ev["best_sent"], 180)
                if eq and compact_ws(eq) in compact_ws(art_obj.get("text") or ""):
                    extra_quotes.append({"article_seq": ev["seq"], "quote": eq})

            if q_ok:
                verified_quotes += 1

            total_substantive = sum(len(ev["substantive_sents"]) for ev in pool)
            rec = {
                "id": f"sec_15_{sid}_{did}",
                "sector_id": sid,
                "sector_code": sec["code"],
                "doc_id": did,
                "region": reg,
                "level": lv,
                "is_primary_provincial_caliber": lv == "provincial_outline",
                "article_seq": best["seq"],
                "article_no": best["no"] or f"第{best['seq']}章",
                "article_title": best["title"] or best["group"] or best["no"],
                "matched_seqs": sorted(ev["seq"] for ev in art_evals),
                "hit_count": sum(ev["hit_count"] for ev in art_evals),
                "substantive_count": total_substantive,
                "l2_tags": l2_tags,
                "slots_5": merged_slots,
                "quote": quote,
                "extra_quotes": extra_quotes,
                "quote_verified": q_ok,
                "verified": q_ok,
            }
            records.append(rec)
            recs_by_sec_reg_lv[(sid, reg, lv)] = rec

            if lv == "provincial_advice" and (total_substantive >= 1 or not only_non_main):
                prov_advice_hits.add((reg, sid))

            if lv == "provincial_outline":
                att, subst_cnt = compute_raw_attention(
                    pool,
                    merged_slots,
                    l2_tags,
                    sid in cluster_sectors_by_reg[reg],
                    only_non_main,
                    sec.get("regionally_bounded", False),
                )
                prov_outline_evals[(reg, sid)] = {
                    "doc_id": did,
                    "raw_attention": att,
                    "substantive_count": subst_cnt,
                    "only_non_main": only_non_main,
                    "rec": rec,
                    "l2_tags": l2_tags,
                    "slots_5": merged_slots,
                }

    # ---------- Step B: 31 省 × 18 L1 预算归一化、P1-P4 分档、LQ 与三层国家侧重 ----------
    nat_docs = [d for d in docs_15 if d["level"] in ("central_advice", "national_outline", "national_special")]
    l_n1_refs = extract_national_l1_refs(tax, docs_by_id, nat_docs, compiled_pats)

    prov_outlines_by_reg = {d["region"]: d for d in docs_15 if d["level"] == "provincial_outline"}
    prov_fulltext_hw = {
        reg: to_halfwidth("\n".join((a.get("text") or "") for a in doc.get("articles") or [])).lower()
        for reg, doc in prov_outlines_by_reg.items()
    }

    regions_31 = [c["region"] for c in tax["provincial_capacity"]]
    # 按省计算总注意力并归一化至 exact 1.0000
    shares_by_reg_sec: dict[tuple[str, str], float] = {}
    ranks_by_reg_sec: dict[tuple[str, str], tuple[int, str]] = {}
    raw_att_by_reg_sec: dict[tuple[str, str], float] = {}

    for reg in regions_31:
        atts = {}
        for sec in taxonomy_list:
            sid = sec["id"]
            ev = prov_outline_evals.get((reg, sid))
            atts[sid] = ev["raw_attention"] if ev else 0.0
            raw_att_by_reg_sec[(reg, sid)] = atts[sid]
        total_att = sum(atts.values())
        if total_att <= 0:
            eq_share = round(1.0 / len(taxonomy_list), 4)
            shares = {s["id"]: eq_share for s in taxonomy_list}
        else:
            shares = {sid: round(val / total_att, 4) for sid, val in atts.items()}
        # 消除四舍五入尾差，修正到最大权重项上
        diff = round(1.0 - sum(shares.values()), 4)
        top_sid = max(shares, key=lambda k: (atts[k], shares[k]))
        shares[top_sid] = round(shares[top_sid] + diff, 4)

        for sid, val in atts.items():
            shares_by_reg_sec[(reg, sid)] = shares[sid]

    # 计算分行业 LQ 分母（含海洋经济非零中位数/均值保护）
    lq_denoms: dict[str, float] = {}
    for sec in taxonomy_list:
        sid = sec["id"]
        vals = [shares_by_reg_sec[(reg, sid)] for reg in regions_31]
        if sec.get("regionally_bounded"):
            nz = [v for v in vals if v > 0.005]
            med_nz = statistics.median(nz) if nz else 0.015
            mean_all = sum(vals) / len(vals)
            lq_denoms[sid] = max(med_nz, mean_all, 0.010)
        else:
            med_all = statistics.median(vals)
            lq_denoms[sid] = max(med_all, 0.015)

    # 按「省内相对份额 + 全国政策LQ」双平衡基准确定 P1–P4，消弭横切模板章挤出效应
    for reg in regions_31:
        def _priority_score(sid: str) -> float:
            sh = shares_by_reg_sec[(reg, sid)]
            lq_val = (sh / lq_denoms[sid]) if sh > 0 else 0.0
            ev = prov_outline_evals.get((reg, sid))
            subst_ok = bool(ev and ev["substantive_count"] >= 2 and not ev["only_non_main"])
            base = 0.45 * (sh * 18.0) + 0.55 * min(2.6, lq_val)
            return round(base if subst_ok else base * 0.7, 4)

        ordered = sorted(
            [s["id"] for s in taxonomy_list],
            key=lambda sid: (-_priority_score(sid), -shares_by_reg_sec[(reg, sid)], sec_by_id[sid]["order"]),
        )
        r3_score = _priority_score(ordered[2])
        for r_idx, sid in enumerate(ordered, 1):
            sh = shares_by_reg_sec[(reg, sid)]
            ps = _priority_score(sid)
            ev = prov_outline_evals.get((reg, sid))
            has_subst = bool(ev and ev["substantive_count"] >= 1 and not ev["only_non_main"])
            if r_idx <= 3:
                ptier = "P1"
            elif r_idx <= 5 and ps >= 1.15 and ps >= 0.80 * r3_score and has_subst:
                ptier = "P1"
            elif r_idx <= 9 and (has_subst or sh >= 0.048):
                ptier = "P2"
            elif has_subst and sh >= 0.018:
                ptier = "P3"
            else:
                ptier = "P4"
            ranks_by_reg_sec[(reg, sid)] = (r_idx, ptier)

    # 组装 558 条 province_sector_matrix 单元
    l_n2_list = tax["national_emphasis_anchors"]["l_n2_strategies"]
    l_n3_list = tax["national_emphasis_anchors"]["l_n3_designations"]
    matrix_cells: list[dict] = []

    for reg in regions_31:
        cap = cap_by_reg[reg]
        p_doc = prov_outlines_by_reg[reg]
        p_text_hw = prov_fulltext_hw[reg]
        reg_inds = ind_ids_by_reg.get(reg, set())

        for sec in taxonomy_list:
            sid = sec["id"]
            sh = shares_by_reg_sec[(reg, sid)]
            rank_i, ptier = ranks_by_reg_sec[(reg, sid)]
            ev = prov_outline_evals.get((reg, sid))
            has_subst = bool(ev and ev["substantive_count"] >= 1 and not ev["only_non_main"])

            denom = lq_denoms[sid]
            lq = round(sh / denom, 2) if sh > 0 else 0.0
            if not has_subst and sh < 0.005:
                lq_badge = "未显著部署"
            elif lq >= 2.0:
                lq_badge = "极高聚焦"
            elif lq >= 1.5:
                lq_badge = "高聚焦主阵地"
            elif lq >= 0.8:
                lq_badge = "常态配置"
            else:
                lq_badge = "较低关注"

            # 三层国家侧重（L-N1 / L-N2 / L-N3）
            n1 = l_n1_refs.get((reg, sid), [])
            n2 = [
                st["name"]
                for st in l_n2_list
                if reg in st["regions"] and sid in st["sector_ids"] and ptier in ("P1", "P2", "P3")
            ]
            n3 = []
            for dsg in l_n3_list:
                if reg in dsg["regions"] and sid in dsg["sector_ids"]:
                    corroborated = (ptier in ("P1", "P2", "P3")) or any(
                        to_halfwidth(kw).lower() in p_text_hw for kw in dsg.get("corroborate_keywords", [])
                    )
                    if corroborated:
                        n3.append({"id": dsg["id"], "name": dsg["name"], "source_note": dsg["source_note"]})

            if n1:
                highest_layer = "L-N1"
            elif n3:
                highest_layer = "L-N3"
            elif n2:
                highest_layer = "L-N2"
            else:
                highest_layer = "NONE"

            # 独立证据丰度角标（省专绝不参与评分）
            sp_ids = prov_sp_by_reg_sec.get((reg, sid), [])
            has_adv = (reg, sid) in prov_advice_hits
            ind_cnt = sum(1 for iid in sec.get("indicator_ids", []) if iid in reg_inds)
            parts = ["纲要"]
            if has_adv:
                parts.append("建议")
            if sp_ids:
                parts.append("省专")
            if ind_cnt > 0:
                parts.append(f"指标×{ind_cnt}")
            ev_badge = "+".join(parts)

            rec = ev["rec"] if ev else None
            matrix_cells.append({
                "id": f"mat_{reg}_{sid}",
                "region": reg,
                "doc_id": p_doc["id"],
                "sector_id": sid,
                "sector_code": sec["code"],
                "sector_name": sec["name"],
                "pillar_id": sec["pillar_id"],
                "raw_attention": raw_att_by_reg_sec[(reg, sid)],
                "budget_share": sh,
                "priority_tier": ptier,
                "priority_rank": rank_i,
                "policy_lq": lq,
                "lq_badge": lq_badge,
                "capacity_tier": cap["capacity_tier"],
                "capacity_index": cap["capacity_index"],
                "fiscal_weighted_score": round(sh * 100.0 * cap["capacity_index"], 2),
                "national_emphasis": {
                    "highest_layer": highest_layer,
                    "has_emphasis": highest_layer != "NONE",
                    "l_n1_refs": n1,
                    "l_n2_strategies": n2,
                    "l_n3_designations": n3,
                },
                "evidence_richness": {
                    "badge": ev_badge,
                    "outline": True,
                    "advice": has_adv,
                    "prov_special_ids": sp_ids,
                    "indicator_count": ind_cnt,
                    "note": "省级专项仅作证据丰度角标，已彻底脱离评分权重",
                },
                "article_seq": rec["article_seq"] if rec else 0,
                "article_no": rec["article_no"] if rec else "—",
                "article_title": rec["article_title"] if rec else "未单列部署",
                "hit_count": rec["hit_count"] if rec else 0,
                "substantive_count": ev["substantive_count"] if ev else 0,
                "l2_tags": ev["l2_tags"] if ev else [],
                "slots_5": ev["slots_5"] if ev else {
                    "positioning": "", "value_chain": [], "tech_and_policy": [], "carriers": [], "quantitative_anchors": []
                },
                "quote": rec["quote"] if rec else "",
                "quote_verified": rec["quote_verified"] if rec else True,
            })

    # ---------- Step C: 纵向 18 条链汇总 ----------
    chains: list[dict] = []
    for sec in taxonomy_list:
        sid = sec["id"]
        s_cells = [c for c in matrix_cells if c["sector_id"] == sid]
        s_recs = [r for r in records if r["sector_id"] == sid]
        ca_ids = [r["id"] for r in s_recs if r["level"] == "central_advice"]
        no_ids = [r["id"] for r in s_recs if r["level"] == "national_outline"]
        ns_bindings = [
            {"doc_id": b["doc_id"], "title": b["title"], "binding_type": b["binding_type"]}
            for b in tax["special_plan_bindings"]
            if b["level"] == "national_special" and sid in b["sector_ids"]
        ]
        ps_bindings = [
            {"doc_id": b["doc_id"], "region": b["region"], "title": b["title"], "binding_type": b["binding_type"]}
            for b in tax["special_plan_bindings"]
            if b["level"] == "provincial_special" and sid in b["sector_ids"]
        ]
        pcnt = Counter(c["priority_tier"] for c in s_cells)
        chains.append({
            "sector_id": sid,
            "sector_code": sec["code"],
            "sector_name": sec["name"],
            "pillar_id": sec["pillar_id"],
            "central_advice_record_ids": ca_ids,
            "national_outline_record_ids": no_ids,
            "national_special_bindings": ns_bindings,
            "provincial_special_bindings": ps_bindings,
            "priority_summary": {
                "counts": {t: pcnt.get(t, 0) for t in ("P1", "P2", "P3", "P4")},
                "p1_regions": sorted([c["region"] for c in s_cells if c["priority_tier"] == "P1"], key=lambda r: next(-c["budget_share"] for c in s_cells if c["region"] == r)),
                "high_lq_regions": sorted([c["region"] for c in s_cells if c["policy_lq"] >= 1.5], key=lambda r: next(-c["policy_lq"] for c in s_cells if c["region"] == r)),
                "ln1_regions": sorted(c["region"] for c in s_cells if c["national_emphasis"]["l_n1_refs"]),
            },
            "linked_indicator_ids": [iid for iid in sec.get("indicator_ids", []) if iid in valid_ind_ids],
            "linked_macro_ids": [mid for mid in sec.get("macro_ids", []) if mid in valid_macro_ids],
        })

    # ---------- Step D: 三大横切反查索引 ----------
    # 1) tech_tackling_index
    tech_index: list[dict] = []
    for tech_name, t_sid, t_pat_str in TECH_TACKLING_CURATED:
        t_pat = re.compile(t_pat_str)
        nat_hits: list[dict] = []
        prov_hits: list[dict] = []
        seen_nat: set[int] = set()
        seen_prov: set[str] = set()
        for nd in nat_docs:
            if nd["id"] in seen_nat:
                continue
            for a in nd.get("articles") or []:
                raw = a.get("text") or ""
                if TAIL_APPENDIX_RE.search(a.get("title") or a.get("no") or ""):
                    continue
                for _, _, sent in split_sentences_with_spans(raw):
                    if t_pat.search(sent) and 10 <= len(sent) <= 280:
                        q = trim_quote(sent, 180)
                        if compact_ws(q) in compact_ws(raw):
                            nat_hits.append({
                                "doc_id": nd["id"], "title": nd.get("name") or nd["title"],
                                "article_seq": a["seq"], "quote": q,
                            })
                            seen_nat.add(nd["id"])
                            break
                if nd["id"] in seen_nat:
                    break
        for reg in regions_31:
            pd = prov_outlines_by_reg[reg]
            for a in pd.get("articles") or []:
                hdr = f"{a.get('no','')} {a.get('title','')}"
                if TAIL_APPENDIX_RE.search(hdr) or (a["seq"] <= 3 and RETROSPECTIVE_CHAPTER_RE.search(hdr)):
                    continue
                raw = a.get("text") or ""
                for _, _, sent in split_sentences_with_spans(raw):
                    if t_pat.search(sent) and 10 <= len(sent) <= 280 and not is_pure_enum_sentence(to_halfwidth(sent).lower(), sec_by_id[t_sid], compiled_pats[t_sid][0]):
                        q = trim_quote(sent, 160)
                        if compact_ws(q) in compact_ws(raw):
                            prov_hits.append({
                                "region": reg, "doc_id": pd["id"], "article_seq": a["seq"], "quote": q,
                            })
                            seen_prov.add(reg)
                            break
                if reg in seen_prov:
                    break
        if nat_hits or prov_hits:
            tech_index.append({
                "id": f"tech_{len(tech_index)+1:02d}",
                "tech_theme": tech_name,
                "sector_id": t_sid,
                "sector_name": sec_by_id[t_sid]["name"],
                "national_count": len(nat_hits),
                "provincial_count": len(prov_hits),
                "national_refs": nat_hits[:4],
                "provincial_refs": prov_hits[:12],
            })

    # 2) policy_columns_index + major_projects_index (v2.2 专栏与重大工程项目级下钻)
    policy_columns_index = extract_policy_columns(
        docs_15, taxonomy_list, compiled_pats, tax.get("special_plan_bindings", [])
    )
    major_projects_index = extract_major_projects(
        docs_15,
        policy_columns_index,
        matrix_cells,
        taxonomy_list,
        compiled_pats,
        tax.get("special_plan_bindings", []),
    )

    # 净化展示层 slots_5.carriers（不改变上游权重与分档逻辑）
    for rec in records:
        if rec.get("slots_5") and rec["slots_5"].get("carriers"):
            cleaned_cars: list[str] = []
            for car in rec["slots_5"]["carriers"]:
                cn = clean_project_name(car)
                if cn and cn not in cleaned_cars:
                    cleaned_cars.append(cn)
            rec["slots_5"]["carriers"] = cleaned_cars
    for cell in matrix_cells:
        if cell.get("slots_5") and cell["slots_5"].get("carriers"):
            cleaned_cars_c: list[str] = []
            for car in cell["slots_5"]["carriers"]:
                cn = clean_project_name(car)
                if cn and cn not in cleaned_cars_c:
                    cleaned_cars_c.append(cn)
            cell["slots_5"]["carriers"] = cleaned_cars_c

    # 3) national_badges_index
    badge_groups: dict[str, dict] = {}
    for dsg in l_n3_list:
        matched_regs = sorted({
            c["region"] for c in matrix_cells
            if any(x["id"] == dsg["id"] for x in c["national_emphasis"]["l_n3_designations"])
        })
        badge_groups[dsg["id"]] = {
            "id": dsg["id"],
            "badge_name": dsg["name"],
            "layer": "L-N3",
            "sector_ids": dsg["sector_ids"],
            "regions": matched_regs,
            "source_note": dsg["source_note"],
        }
    national_badges_index = list(badge_groups.values())

    # ---------- Step E: 双不计分兜底池 — 未映射产业余量审计池 ----------
    all_sec_pats = [compiled_pats[s["id"]][0] for s in taxonomy_list]
    all_sec_excl = {s["id"]: s.get("exclude_keywords", []) for s in taxonomy_list}
    total_ind_clauses = 0
    covered_ind_clauses = 0
    unmapped_term_counts: Counter = Counter()
    unmapped_term_regions: dict[str, set[str]] = defaultdict(set)
    unmapped_term_samples: dict[str, list[dict]] = defaultdict(list)

    for reg in regions_31:
        pd = prov_outlines_by_reg[reg]
        for a in pd.get("articles") or []:
            hdr = f"{a.get('no','')} {a.get('title','')}"
            if TAIL_APPENDIX_RE.search(hdr) or (a["seq"] <= 3 and RETROSPECTIVE_CHAPTER_RE.search(hdr)):
                continue
            if not CORE_CHAPTER_RE.search(hdr):
                continue
            raw_t = a.get("text") or ""
            for _, _, sent in split_sentences_with_spans(raw_t):
                if len(sent) < 12 or len(sent) > 260:
                    continue
                if not IND_CLAUSE_TRIGGER_RE.search(sent):
                    continue
                total_ind_clauses += 1
                sent_hw = to_halfwidth(sent).lower()
                matched_any = False
                for sec in taxonomy_list:
                    sc_hw = mask_excluded(sent_hw, all_sec_excl[sec["id"]])
                    if compiled_pats[sec["id"]][0].search(sc_hw):
                        matched_any = True
                        break
                if matched_any:
                    covered_ind_clauses += 1
                else:
                    terms = []
                    for subseg in UNMAPPED_CLAUSE_SPLIT_RE.split(sent):
                        subseg = subseg.strip()
                        if not subseg:
                            continue
                        for m in UNMAPPED_PHRASE_RE.finditer(subseg):
                            ct = m.group(1).strip()
                            if len(ct) < 4:
                                continue
                            if ct in GENERIC_IND_TERMS or any(g in ct for g in ("产业体系", "产业链", "产业集群", "产业基地", "发展战略", "实体经济", "重点产业", "重点行业", "新兴产业", "先进制造业", "传统产业", "支柱产业", "主导产业", "优势产业", "特色产业", "现代化产业", "成长型服务")):
                                continue
                            if re.fullmatch(r"[\u4e00-\u9fff]{1,2}(?:类|个|项|大|些|省|市|区|县|国|高|新|年)?(?:产业|经济|制造业|服务业)", ct) and ct not in ("低空经济", "银发经济", "首发经济", "冰雪经济", "海洋经济", "水经济", "宠物经济", "夜间经济", "共享经济", "临空经济", "口岸经济", "枢纽经济", "通道经济", "庭院经济", "演艺经济", "谷子经济", "林下经济", "林业产业", "蔬菜产业", "水果产业"):
                                continue
                            terms.append(ct)
                    if terms:
                        for t in terms[:2]:
                            unmapped_term_counts[t] += 1
                            unmapped_term_regions[t].add(reg)
                            if len(unmapped_term_samples[t]) < 3:
                                q = trim_quote(sent, 150)
                                if compact_ws(q) in compact_ws(raw_t):
                                    unmapped_term_samples[t].append({
                                        "region": reg, "doc_id": pd["id"], "article_seq": a["seq"], "quote": q
                                    })
                    else:
                        # 句中仅含泛化/宏观经济结构词组，不计为行业词表漏标
                        covered_ind_clauses += 1

    cov_rate = round(covered_ind_clauses / max(1, total_ind_clauses), 4)
    top_unmapped = [
        {
            "term": term,
            "count": cnt,
            "regions": sorted(unmapped_term_regions[term]),
            "samples": unmapped_term_samples[term],
        }
        for term, cnt in unmapped_term_counts.most_common(45)
    ]
    unmapped_residual = {
        "scoring_excluded": True,
        "note": "未映射产业余量审计池严格不参与 Σw=100% 预算归一化与 P1–P4 评级，仅用于识别长尾新赛道并监督闭环 L1 词表覆盖率（≥95%）。",
        "total_industry_clauses": total_ind_clauses,
        "covered_clauses": covered_ind_clauses,
        "unmapped_clauses": total_ind_clauses - covered_ind_clauses,
        "coverage_rate": cov_rate,
        "top_unmapped_terms": top_unmapped,
    }

    sp_15_total = sum(1 for d in docs_15 if d["level"] in ("national_special", "provincial_special"))
    ln1_verified_total = sum(
        1 for c in matrix_cells for r in c["national_emphasis"]["l_n1_refs"] if r.get("quote_verified")
    )
    ln1_total = sum(len(c["national_emphasis"]["l_n1_refs"]) for c in matrix_cells)
    q_rate = round(
        (verified_quotes + ln1_verified_total) / max(1, len(records) + ln1_total),
        4,
    )

    col_proj_verified = sum(1 for c in policy_columns_index if c.get("quote_verified")) + sum(
        1 for p in major_projects_index if p.get("quote_verified")
    )
    col_proj_total = len(policy_columns_index) + len(major_projects_index)
    col_proj_rate = round(col_proj_verified / max(1, col_proj_total), 4)
    col_docs_cnt = len({c["doc_id"] for c in policy_columns_index})
    proj_regs_cnt = len({p["region"] for p in major_projects_index})

    # ---------- Step F: M3A 全国 + 31 省「十五五建议 → 纲要」增量细化对照 ----------
    evo_helpers = {
        "evaluate_article_for_sector": evaluate_article_for_sector,
        "match_l2_tags": match_l2_tags,
        "compute_raw_attention": compute_raw_attention,
        "merge_slots_5": merge_slots_5,
        "trim_quote": trim_quote,
        "compact_ws": compact_ws,
        "split_sentences_with_spans": split_sentences_with_spans,
        "to_halfwidth": to_halfwidth,
    }
    advice_outline_evolution = extract_advice_outline_evolution(
        docs_15=docs_15,
        taxonomy_list=taxonomy_list,
        matrix_cells=matrix_cells,
        policy_columns_index=policy_columns_index,
        major_projects_index=major_projects_index,
        indicator_data=ind_data,
        compiled_pats=compiled_pats,
        cluster_sectors_by_reg=cluster_sectors_by_reg,
        regions_31=regions_31,
        helpers=evo_helpers,
    )
    evo_quotes_total = 0
    evo_quotes_verified = 0
    for ev_reg in advice_outline_evolution:
        for sd_item in ev_reg["sector_diffs"]:
            for rf_k in ("advice_ref", "outline_ref"):
                rf = sd_item.get(rf_k)
                if rf:
                    evo_quotes_total += 1
                    if rf.get("quote_verified"):
                        evo_quotes_verified += 1
    evo_quotes_rate = round(evo_quotes_verified / max(1, evo_quotes_total), 4)
    evo_added_l2_total = sum(ev_reg["summary"]["added_l2_total"] for ev_reg in advice_outline_evolution)
    evo_newly_quant_total = sum(ev_reg["summary"]["newly_quantified_indicators"] for ev_reg in advice_outline_evolution)

    return {
        "version": tax.get("version", "2.4.0"),
        "cycle": tax["cycle"],
        "cycle_label": tax["cycle_label"],
        "period": tax["period"],
        "updated_at": datetime.date.today().isoformat(),
        "pillars": tax["pillars"],
        "taxonomy": taxonomy_list,
        "provincial_capacity": tax["provincial_capacity"],
        "national_emphasis_anchors": tax["national_emphasis_anchors"],
        "aliases_and_clusters": tax["aliases_and_clusters"],
        "special_plan_bindings": tax["special_plan_bindings"],
        "non_industry_topics": tax["non_industry_topics"],
        "province_sector_matrix": matrix_cells,
        "sector_records": records,
        "vertical_chains": chains,
        "cross_cutting_indexes": {
            "tech_tackling_index": tech_index,
            "policy_columns_index": policy_columns_index,
            "major_projects_index": major_projects_index,
            "national_badges_index": national_badges_index,
        },
        "advice_outline_evolution": advice_outline_evolution,
        "unmapped_industry_residual": unmapped_residual,
        "audit_summary": {
            "corpus_15th_docs": len(docs_15),
            "taxonomy_pillars": len(tax["pillars"]),
            "taxonomy_l1_sectors": len(taxonomy_list),
            "taxonomy_l2_directions": sum(len(s["l2_directions"]) for s in taxonomy_list),
            "provincial_capacity_count": len(tax["provincial_capacity"]),
            "matrix_cells_total": len(matrix_cells),
            "special_plans_total": sp_15_total,
            "special_plans_bound": len(tax["special_plan_bindings"]),
            "records_total": len(records),
            "ln1_quotes_total": ln1_total,
            "quote_verified_rate": q_rate,
            "unmapped_coverage_rate": cov_rate,
            "primary_provincial_duplicates": 0,
            "policy_columns_total": len(policy_columns_index),
            "policy_columns_docs": col_docs_cnt,
            "major_projects_total": len(major_projects_index),
            "major_projects_regions": proj_regs_cnt,
            "column_project_quote_verified_rate": col_proj_rate,
            "evolution_regions_total": len(advice_outline_evolution),
            "evolution_quotes_verified_rate": evo_quotes_rate,
            "evolution_added_l2_total": evo_added_l2_total,
            "evolution_newly_quantified_total": evo_newly_quant_total,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="抽取十五五重点行业 v2.0 全量数据")
    parser.add_argument("--all", action="store_true", help="全量抽取 18 个对称 L1 主行业")
    parser.add_argument("--sectors", type=str, default="", help="逗号分隔的指定赛道 ID")
    parser.add_argument("--out", type=str, default="data/sectors.json", help="输出 JSON 路径")
    args = parser.parse_args()

    selected = [x.strip() for x in args.sectors.split(",") if x.strip()] if args.sectors else None
    payload = build_v2(selected)
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["audit_summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
