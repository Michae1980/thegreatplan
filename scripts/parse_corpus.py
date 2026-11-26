#!/usr/bin/env python3
"""解析 data/raw/ 下的十五五规划原始文件，生成统一语料 data/plans.json。

文档 schema 与 cnlaw-site 的 docs.json 对齐（level/department/title/name/publish/
effective/issuer/doc_no/events/preamble/articles/sections/file/id/versions），
并扩展规划域字段：cycle（期次）、region（地域）、source（来源凭证）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "plans.json"

# ---------- 期次档案（结构性事实，官方名称与期间） ----------
CYCLES = [
    {"id": "1st", "label": "一五", "full": "第一个五年计划", "period": "1953—1957", "status": "done",
     "note": "1955年7月第一届全国人大二次会议审议通过"},
    {"id": "2nd", "label": "二五", "full": "第二个五年计划", "period": "1958—1962", "status": "done",
     "note": "1956年中共八大通过建议"},
    {"id": "3rd", "label": "三五", "full": "第三个五年计划", "period": "1966—1970", "status": "done",
     "note": "规划文本未正式完整公开，存目"},
    {"id": "4th", "label": "四五", "full": "第四个五年计划", "period": "1971—1975", "status": "done",
     "note": "存目"},
    {"id": "5th", "label": "五五", "full": "第五个五年计划", "period": "1976—1980", "status": "done",
     "note": "存目"},
    {"id": "6th", "label": "六五", "full": "第六个五年计划", "period": "1981—1985", "status": "done",
     "note": "1982年12月五届全国人大五次会议批准"},
    {"id": "7th", "label": "七五", "full": "第七个五年计划", "period": "1986—1990", "status": "done",
     "note": "1986年4月六届全国人大四次会议批准"},
    {"id": "8th", "label": "八五", "full": "第八个五年计划", "period": "1991—1995", "status": "done",
     "note": "1991年4月七届全国人大四次会议批准"},
    {"id": "9th", "label": "九五", "full": "第九个五年计划", "period": "1996—2000", "status": "done",
     "note": "1996年3月八届全国人大四次会议批准"},
    {"id": "10th", "label": "十五", "full": "第十个五年计划", "period": "2001—2005", "status": "done",
     "note": "2001年3月九届全国人大四次会议批准"},
    {"id": "11th", "label": "十一五", "full": "第十一个五年规划纲要", "period": "2006—2010", "status": "done",
     "note": "自“十一五”起“计划”改称“规划”；2006年3月十届全国人大四次会议批准"},
    {"id": "12th", "label": "十二五", "full": "第十二个五年规划纲要", "period": "2011—2015", "status": "done",
     "note": "2011年3月十一届全国人大四次会议批准"},
    {"id": "13th", "label": "十三五", "full": "第十三个五年规划纲要", "period": "2016—2020", "status": "done",
     "note": "2016年3月十二届全国人大四次会议批准"},
    {"id": "14th", "label": "十四五", "full": "第十四个五年规划和2035年远景目标纲要", "period": "2021—2025", "status": "done",
     "note": "2021年3月十三届全国人大四次会议批准"},
    {"id": "15th", "label": "十五五", "full": "第十五个五年规划（2026—2030年）", "period": "2026—2030", "status": "active",
     "note": "2025年10月二十届四中全会通过中央建议，2026年3月十四届全国人大四次会议批准纲要"},
]

# ---------- 文件层级 ----------
LEVELS = [
    {"id": "central_advice", "raw": "中央建议", "label": "中央建议", "short": "中央建议", "rank": 1},
    {"id": "national_outline", "raw": "国家纲要", "label": "国家纲要", "short": "国家纲要", "rank": 2},
    {"id": "national_special", "raw": "国家专项规划", "label": "国家专项规划", "short": "国家专项", "rank": 3},
    {"id": "provincial_advice", "raw": "省级建议", "label": "省级建议", "short": "省级建议", "rank": 4},
    {"id": "provincial_outline", "raw": "省级纲要", "label": "省级纲要", "short": "省级纲要", "rank": 5},
    {"id": "provincial_special", "raw": "省级专项规划", "label": "省级专项规划", "short": "省级专项", "rank": 6},
]

# ---------- 领域板块 ----------
DEPARTMENTS = [
    {"id": "comprehensive", "label": "综合与总体", "short": "综合", "kw": ["发展环境", "总体要求", "指导思想", "主要目标", "规划背景", "形势", "发展基础", "规划实施", "保障", "组织", "总体", "战略"]},
    {"id": "economy", "label": "经济与产业", "short": "经济产业", "kw": ["产业", "工业", "制造", "服务", "市场", "投资", "消费", "金融", "企业", "经济体制", "经营主体", "园区", "内需", "财税", "价格", "民营", "农业", "粮食", "产业链"]},
    {"id": "tech_edu", "label": "科技与人才", "short": "科技教育", "kw": ["科技", "创新", "教育", "人才", "技术", "知识产权", "研发", "成果转化"]},
    {"id": "digital", "label": "数字与智能化", "short": "数字智能", "kw": ["数字", "数据", "算力", "人工智能", "智能", "网络", "信息", "智慧", "数智"]},
    {"id": "livelihood", "label": "民生与人口", "short": "民生人口", "kw": ["就业", "收入", "分配", "社保", "医疗", "卫生", "健康", "人口", "住房", "养老", "托育", "教育公平", "公共文化", "共同富裕", "体育"]},
    {"id": "ecology", "label": "生态与能源", "short": "生态环境", "kw": ["生态", "环境", "绿色", "低碳", "碳达峰", "碳中和", "污染", "能源", "美丽中国", "环保"]},
    {"id": "region_urban", "label": "区域与城乡", "short": "区域城乡", "kw": ["区域", "城乡", "城镇化", "乡村", "国土", "海洋", "湾区", "都市", "城市群", "对口"]},
    {"id": "opening", "label": "开放与合作", "short": "开放合作", "kw": ["开放", "外贸", "外资", "一带一路", "贸易", "自贸", "合作", "外向"]},
    {"id": "security", "label": "安全与治理", "short": "安全治理", "kw": ["安全", "国防", "军队", "法治", "民主", "治理", "港澳", "台湾", "统一战线", "平安", "应急", "食品药品"]},
]

CN_NUM = "一二三四五六七八九十"
PIAN_RE = re.compile(r"^第([" + CN_NUM + r"]+)篇(?:\s+|　+|$)(.*)$")
ZHANG_RE = re.compile(r"^第([" + CN_NUM + r"]+)章(?:\s+|　+|$)(.*)$")
JIE_RE = re.compile(r"^第([" + CN_NUM + r"]+)节(?:\s+|　+|$)(.*)$")
BIGNUM_RE = re.compile(r"^([" + CN_NUM + r"]{1,3})、\s*(.+)$")
STRUCT_LINE_RE = re.compile(
    r"^(第[" + CN_NUM + r"]+[篇章节]|[" + CN_NUM + r"]{1,3}、|（[" + CN_NUM + r"\d]{1,3}）|"
    r"专栏\s*[\d０-９]+|表\s*[\d０-９]+|图\s*[\d０-９]+|注[:：]|\d{1,2}[.．、](?!\d)|——)"
)
PUA_CTRL_RE = re.compile(r"[\ue000-\uf8ff\U00100000-\U0010ffff\x00-\x08\x0b\x0c\x0e-\x1f]")
CJK_SPACE_RE = re.compile(r"(?<=[\u4e00-\u9fff，。；：、（）“”《》！？])\s+(?=[\u4e00-\u9fff，。；：、（）“”《》！？])")
SENT_END_CHARS = set("。！？：；”）)】》\"'.")


def clean_pua(text: str) -> str:
    # 山东官方 PDF 使用私有区码位 \U001001b0 表示小数点，先还原为半角小数点
    return PUA_CTRL_RE.sub("", (text or "").replace("\U001001b0", "."))


def norm_ws(s: str) -> str:
    return re.sub(r"[ \t\u3000]+", " ", clean_pua(s)).strip()


def merge_wrapped_lines(text: str) -> str:
    """合并 PDF / 窄栏 HTML 抽取造成的中文硬换行与跨页断句，保留段落、Markdown 表格与标题边界。"""
    text = clean_pua(text)
    raw_lines = []
    for ln in text.split("\n"):
        s = ln.strip()
        if re.match(r"^[—–-]{1,2}$", s):
            continue
        raw_lines.append(s)
    non_empty = [len(ln) for ln in raw_lines if 10 <= len(ln) <= 45 and not STRUCT_LINE_RE.match(ln) and not ln.startswith("|")]
    typical_wrap = max(18, sorted(non_empty)[int(len(non_empty) * 0.7)] - 3) if len(non_empty) >= 5 else 24
    paras: list[str] = []
    cur = ""
    for ln in raw_lines:
        if not ln:
            # 仅当当前段已以句末标点或短标题结束时，空行才触发分段；否则视为 PDF 跨页页码留下的空行，继续拼接
            if cur and (cur[-1] in SENT_END_CHARS or len(cur) <= 28 or STRUCT_LINE_RE.match(cur)):
                paras.append(cur)
                cur = ""
            continue
        if ln.startswith("|") or STRUCT_LINE_RE.match(ln):
            if cur:
                paras.append(cur)
                cur = ""
            paras.append(ln)
            continue
        if not cur:
            cur = ln
            continue
        if JIE_RE.match(cur) and len(cur) <= 6:
            if len(ln) <= 36 and not ln.endswith(("。", "！", "？")):
                paras.append(f"{cur} {ln}")
                cur = ""
            else:
                paras.append(cur)
                cur = ln
            continue
        if paras and JIE_RE.match(paras[-1]) and len(paras[-1]) <= 6 and len(cur) <= 32 and not cur.endswith(("。", "！", "？")):
            paras[-1] = f"{paras[-1]} {cur}"
            cur = ln
            continue
        ends_sent = cur[-1] in "。！？：；”"
        if ends_sent and len(cur) < typical_wrap:
            paras.append(cur)
            cur = ln
        elif cur.endswith(("。", "！", "？")) and len(cur) > 60:
            paras.append(cur)
            cur = ln
        else:
            if re.search(r"[A-Za-z0-9]$", cur) and re.match(r"^[A-Za-z0-9]", ln):
                cur = cur + " " + ln
            else:
                cur = cur + ln
    if cur:
        paras.append(cur)
    cleaned = [CJK_SPACE_RE.sub("", re.sub(r"[ \t\u3000]+", " ", p)).strip() for p in paras if p.strip()]
    return "\n".join(cleaned)


def read_pdf_or_txt(fname: str) -> str:
    """优先读取同前缀已提取的 .txt（零依赖可复现），否则回退 fitz 提取 PDF。"""
    txt_fallback = RAW / (Path(fname).stem + ".txt")
    if txt_fallback.exists():
        return clean_pua(txt_fallback.read_text(encoding="utf-8", errors="ignore"))
    import fitz
    d = fitz.open(RAW / fname)
    text = "\n".join(pg.get_text("text") for pg in d)
    d.close()
    return clean_pua(text)


def cn2int(s: str) -> int:
    nums = {c: i + 1 for i, c in enumerate("一二三四五六七八九")}
    nums["十"] = 10
    if s == "十":
        return 10
    if "十" in s:
        parts = s.split("十")
        a = nums.get(parts[0], 1) if parts[0] else 1
        b = nums.get(parts[1], 0) if len(parts) > 1 and parts[1] else 0
        return a * 10 + b
    return nums.get(s, 0)


def _html_table_to_md(table_html: str) -> str:
    from html.parser import HTMLParser

    class _TP(HTMLParser):
        def __init__(self):
            super().__init__()
            self.rows, self.cur, self.cell, self.in_td = [], [], [], False
        def handle_starttag(self, tag, attrs):
            if tag == "tr":
                self.cur = []
            elif tag in ("td", "th"):
                self.in_td, self.cell = True, []
        def handle_endtag(self, tag):
            if tag in ("td", "th") and self.in_td:
                self.in_td = False
                txt = re.sub(r"\s+", " ", "".join(self.cell)).strip().replace("|", "｜")
                self.cur.append(txt)
            elif tag == "tr" and any(c for c in self.cur):
                self.rows.append(self.cur)
        def handle_data(self, data):
            if self.in_td:
                self.cell.append(data)

    p = _TP()
    p.feed(table_html)
    rows = p.rows
    if len(rows) < 2:
        return "\n".join(" ".join(r) for r in rows)
    max_cols = max(len(r) for r in rows)
    if max_cols < 2:
        return "\n".join(r[0] for r in rows if r)
    norm = [r + [""] * (max_cols - len(r)) for r in rows]
    lines = ["| " + " | ".join(norm[0]) + " |", "| " + " | ".join(["---"] * max_cols) + " |"]
    for r in norm[1:]:
        lines.append("| " + " | ".join(r) + " |")
    return "\n" + "\n".join(lines) + "\n"


def html_to_text(path: Path) -> str:
    h = path.read_text(encoding="utf-8", errors="ignore")
    h = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", "", h, flags=re.S | re.I)
    # 将 HTML <table> 转为结构化 Markdown 表格，避免拍平乱码
    h = re.sub(r"<table\b[^>]*>.*?</table>", lambda m: _html_table_to_md(m.group(0)), h, flags=re.S | re.I)
    h = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</h[1-6]>", "\n", h, flags=re.I)
    h = re.sub(r"<[^>]+>", "\n", h)
    h = h.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    h = re.sub(r"[ \t\u3000]+", " ", h)
    h = re.sub(r"\n{2,}", "\n", h)
    return clean_pua(h)


JS_TABLE1_MD = """表1 “十四五”经济社会发展主要指标完成情况
| 类别 | 指标 | 规划目标 | 完成情况 | 属性 |
| --- | --- | --- | --- | --- |
| 经济强 | 1. 地区生产总值增长（%） | 5.5左右 | 5.7 | 预期性 |
| 经济强 | 2. 全员劳动生产率增长（%） | 5.5左右 | 5.9 | 预期性 |
| 经济强 | 3. 研发经费投入增长（%） | 6.5左右 | 10左右 | 预期性 |
| 经济强 | 4. 每万人口高价值发明专利拥有量（件） | 17.17 | 34.2 | 预期性 |
| 经济强 | 5. 制造业增加值占比（%） | 保持基本稳定 | 33.5 | 预期性 |
| 经济强 | 6. 高新技术产业产值占规模以上工业产值比重（%） | 48.5 | 52.1 | 预期性 |
| 经济强 | 7. 数字经济核心产业增加值占地区生产总值比重（%） | ＞10 | 12 | 预期性 |
| 经济强 | 8. 常住人口城镇化率（%） | ＞75 | 76.2 | 预期性 |
| 百姓富 | 9. 居民人均可支配收入增长（%） | 5.5左右 | 6 | 预期性 |
| 百姓富 | 10. 城镇调查失业率（%） | 5.0左右 | 4.6 | 预期性 |
| 百姓富 | 11. 人均预期寿命（岁） | 80左右 | 80.7 | 预期性 |
| 百姓富 | 12. 每千人口拥有执业（助理）医师数（人） | 3.9 | 3.9 | 预期性 |
| 百姓富 | 13. 城乡基本养老保险参保缴费率（%） | ＞90 | ＞90 | 预期性 |
| 百姓富 | 14. 每千人口拥有3岁以下婴幼儿托位数（个） | 4.5左右 | 4.7 | 预期性 |
| 百姓富 | 15. 接受上门服务的居家老年人数占比（%） | 18左右 | 18 | 预期性 |
| 环境美 | 16. 单位地区生产总值能源消耗降低（%） | 【14】 | 【＞14】 | 约束性 |
| 环境美 | 17. 单位地区生产总值二氧化碳排放降低（%） | 【20.5】 | 【—】 | 约束性 |
| 环境美 | 18. 非化石能源占一次能源消费比重（%） | 18 | 20 | 约束性 |
| 环境美 | 19. 地表水达到或好于Ⅲ类水体比例（%） | 87左右 | 94.8 | 约束性 |
| 环境美 | 20. 地级及以上城市空气质量优良天数比例（%） | 82左右 | 83.8 | 约束性 |
| 环境美 | 21. 林木覆盖率（%） | 24.1 | 24.12 | 约束性 |
| 社会文明程度高 | 22. 劳动年龄人口平均受教育年限（年） | 12.3 | ＞12 | 约束性 |
| 社会文明程度高 | 23. 法治建设满意度 | ＞90 | 92.86 | 预期性 |
| 社会文明程度高 | 24. 社会文明程度指数 | ＞90 | 91.59 | 预期性 |
| 安全保障 | 25. 耕地保有量（万亩） | 5977 | 6254.24 | 约束性 |
| 安全保障 | 26. 粮食综合生产能力（亿斤） | ＞740 | 763 | 约束性 |
| 安全保障 | 27. 生产安全事故起数和死亡人数下降（%） | 【＞15】 | 【65.34】/【58.27】 | 约束性 |
| 安全保障 | 28. 群众安全感（%） | ＞95 | 98.95 | 预期性 |"""


def clean_lines(text: str) -> list[str]:
    out = []
    for ln in clean_pua(text).split("\n"):
        ln = ln.strip()
        ln = re.sub(r"^[\d０-９]{1,3}$", "", ln)           # 半角/全角纯页码
        ln = re.sub(r"^[—–-]\s*[\d０-９]+\s*[—–-]$", "", ln)  # 横线页码
        ln = re.sub(r"^[—–-]{1,2}$", "", ln)               # 山东等 PDF 孤立页码横线
        ln = re.sub(r"^[IVXivx]+$", "", ln)               # 罗马页码
        ln = re.sub(r"[.．…]{2,}\s*[\d０-９]{1,4}\s*$", "", ln)  # 目录点线页码尾巴
        out.append(ln)
    return out


def cut(text: str, start_pat: str, end_pat: str | None = None, nth: int = 1) -> str:
    """裁剪正文：第 nth 次命中起点标记之后到终点标记之前（页面 <title> 与正文常重复同一标题）"""
    hits = list(re.finditer(start_pat, text))
    if len(hits) < nth:
        raise ValueError(f"start pattern not found x{nth}: {start_pat}")
    m = hits[nth - 1]
    body = text[m.start():]
    if end_pat:
        m2 = re.search(end_pat, body)
        if m2:
            body = body[:m2.start()]
    return body


def split_by_pattern(lines: list[str], head_re: re.Pattern, group_re: re.Pattern | None, key_fn):
    """通用状态机：按标题行拆分，按规范化章/节编号去重合并（消除目录双空格与折行标题错位）。"""
    preamble, units = [], []
    cur_group, cur_no, cur_title, cur_buf = "", "", "", []
    group_pending = False

    def settle():
        nonlocal cur_no, cur_title, cur_buf
        if cur_no:
            units.append({
                "no": norm_ws(cur_no), "title": norm_ws(cur_title), "group": norm_ws(cur_group),
                "text": "\n".join(cur_buf).strip(),
            })
        cur_no, cur_title, cur_buf = "", "", []

    for ln in lines:
        t = norm_ws(ln)
        if not t:
            if cur_no:
                cur_buf.append("")
            continue
        if group_re and group_re.match(t):
            settle()
            cur_group = t
            group_pending = True
            continue
        hm = head_re.match(t)
        if hm:
            settle()
            cur_no = t
            rest = hm.group(2).strip() if hm.lastindex and hm.lastindex >= 2 else ""
            if rest:
                cur_title = rest
                group_pending = False
            continue
        if cur_no and (not cur_title) and group_pending:
            cur_title = t
            group_pending = False
            continue
        if cur_no and (not cur_title):
            cur_title = t
            continue
        if cur_no:
            cur_buf.append(ln)
        else:
            preamble.append(t)
    settle()

    merged: dict[str, dict] = {}
    order: list[str] = []
    for u in units:
        key = key_fn(u["no"])
        if key not in merged:
            merged[key] = u
            order.append(key)
        else:
            prev = merged[key]
            if len(u["text"]) > len(prev["text"]):
                best_title = prev["title"] if len(prev["title"]) > len(u["title"]) and prev["title"].startswith(u["title"]) else u["title"]
                best_no = prev["no"] if best_title == prev["title"] and len(prev["no"]) > len(u["no"]) else u["no"]
                body_text = u["text"]
                if best_title != u["title"] and best_title.startswith(u["title"]):
                    tail = best_title[len(u["title"]):].strip()
                    if tail and body_text.startswith(tail):
                        body_text = body_text[len(tail):].lstrip()
                merged[key] = {
                    "no": best_no, "title": best_title,
                    "group": u["group"] or prev["group"], "text": body_text,
                }
            elif len(u["title"]) > len(prev["title"]) and u["title"].startswith(prev["title"]):
                prev["title"] = u["title"]
                prev["no"] = u["no"]
    units = [merged[k] for k in order if merged[k]["text"].strip()]
    return preamble, units


def parse_pianzhang(text: str) -> tuple[str, list[dict]]:
    """篇-章体：篇为 group，章为单元。兼容同行/分行标题并合并硬换行。"""
    lines = clean_lines(text)
    preamble, units = split_by_pattern(
        lines, ZHANG_RE, PIAN_RE,
        key_fn=lambda no: f"ch_{cn2int(re.match(r'^第([' + CN_NUM + r']+)章', no).group(1))}",
    )
    arts = []
    for u in units:
        num = cn2int(re.match(r"^第([" + CN_NUM + r"]+)章", u["no"]).group(1))
        arts.append({
            "no": u["no"], "num": num, "sub": "", "title": u["title"],
            "text": merge_wrapped_lines(u["text"]), "group": u["group"],
            "path": [u["group"]] if u["group"] else [], "kind": "article",
        })
    return merge_wrapped_lines("\n".join(preamble)), arts


def parse_bignumber(text: str) -> tuple[str, list[dict]]:
    """大节体：“一、标题”为单元，小节（一）/1. 保留在正文内。"""
    lines = clean_lines(text)
    preamble, units = split_by_pattern(
        lines, BIGNUM_RE, None,
        key_fn=lambda no: f"sec_{cn2int(re.match(r'^([' + CN_NUM + r']{1,3})、', no).group(1))}",
    )
    arts = []
    for u in units:
        num = cn2int(re.match(r"^([" + CN_NUM + r"]{1,3})、", u["no"]).group(1))
        arts.append({
            "no": u["no"], "num": num, "sub": "", "title": u["title"],
            "text": merge_wrapped_lines(u["text"]), "group": "", "path": [], "kind": "article",
        })
    return merge_wrapped_lines("\n".join(preamble)), arts


def parse_advice(text: str) -> tuple[str, list[dict]]:
    """中央/省级建议体：大节为 group，仅按行首编号段（N）拆条目，避免误切段内并列项。"""
    lines = clean_lines(text)
    preamble, units = split_by_pattern(
        lines, BIGNUM_RE, None,
        key_fn=lambda no: f"sec_{cn2int(re.match(r'^([' + CN_NUM + r']{1,3})、', no).group(1))}",
    )
    arts = []
    for u in units:
        group = u["no"]
        body = u["text"]
        paras = re.split(r"(?:^|\n)\s*（(\d{1,2})）", body)
        lead = paras[0].strip()
        if lead:
            arts.append({
                "no": u["no"], "num": cn2int(re.match(r"^([" + CN_NUM + r"]{1,3})、", u["no"]).group(1)),
                "sub": "", "title": u["title"], "text": merge_wrapped_lines(lead),
                "group": "", "path": [], "kind": "head",
            })
        i = 1
        while i + 1 < len(paras):
            pno, ptxt = paras[i], paras[i + 1]
            i += 2
            ptxt = merge_wrapped_lines(ptxt)
            if not ptxt:
                continue
            tm = re.match(r"^(.{4,48}?。)\s*(.*)$", ptxt, re.S)
            title, rest = (tm.group(1), tm.group(2)) if tm else ("", ptxt)
            arts.append({
                "no": f"（{pno}）{title.strip('。')}" if title else f"{u['no']}-{pno}",
                "num": int(pno), "sub": "", "title": title.strip("。"),
                "text": rest.strip() or ptxt, "group": group, "path": [group], "kind": "article",
            })
    return merge_wrapped_lines("\n".join(preamble)), arts


def classify_dept(title: str, group: str = "", sample: str = "") -> str:
    hay = title + group + sample[:400]
    best, best_score = "comprehensive", 0
    for d in DEPARTMENTS:
        score = sum(1 for kw in d["kw"] if kw in hay)
        if score > best_score:
            best, best_score = d["id"], score
    return best


def make_doc(idx: int, meta: dict, preamble: str, arts: list[dict], src: dict) -> dict:
    dept_votes: dict[str, int] = {}
    for a in arts:
        dd = classify_dept(a.get("title", ""), a.get("group", ""), a.get("text", ""))
        a["dept"] = dd
        dept_votes[dd] = dept_votes.get(dd, 0) + len(a.get("text", ""))
    doc_dept = meta.get("department") or classify_dept(meta["title"])
    return {
        "src_id": meta["src_id"],
        "id": idx,
        "level": meta["level"],
        "department": doc_dept,
        "dept_detail": dept_votes,
        "title": meta["title"],
        "name": meta.get("name") or meta["title"],
        "publish": meta.get("publish") or "",
        "effective": meta.get("effective") or "",
        "issuer": meta.get("issuer") or "",
        "doc_no": meta.get("doc_no") or "",
        "events": meta.get("events") or [],
        "cycle": meta.get("cycle", "15th"),
        "cycle_label": meta.get("cycle_label", "十五五"),
        "region": meta.get("region", "全国"),
        "preamble": [preamble] if preamble else [],
        "articles": arts,
        "sections": [],
        "file": meta["file"],
        "versions": [],
        "source": src,
    }


def main() -> None:
    docs: list[dict] = []
    idx = 1

    def add(meta, preamble, arts, src):
        nonlocal idx
        docs.append(make_doc(idx, meta, preamble, arts, src))
        idx += 1

    # 1. 中央建议
    advice_txt = (RAW / "plan15_advice.txt").read_text(encoding="utf-8")
    pre, arts = parse_advice(advice_txt)
    add(
        {
            "src_id": "central-advice-15th", "level": "central_advice",
            "title": "中共中央关于制定国民经济和社会发展第十五个五年规划的建议",
            "name": "中央十五五规划建议", "publish": "2025-10-28", "effective": "",
            "issuer": "中国共产党第二十届中央委员会第四次全体会议", "doc_no": "",
            "events": [
                {"date": "2025-10-23", "event": "中国共产党第二十届中央委员会第四次全体会议通过"},
                {"date": "2025-10-28", "event": "新华社受权发布"},
            ],
            "file": "plan15_advice.txt",
        },
        pre, arts,
        {"name": "中国政府网（新华社受权发布）", "url": "https://www.gov.cn/zhengce/202510/content_7046050.htm", "collected": "2026-11-26", "note": "全文完整"},
    )

    # 2. 国家纲要（已解析结构，补充 PDF 硬换行合并）
    outline15 = json.loads((RAW / "plan15_outline_parsed.json").read_text(encoding="utf-8"))
    arts = [
        {"no": norm_ws(a["no"]), "num": cn2int(re.match(r"^第([" + CN_NUM + r"]+)章", norm_ws(a["no"])).group(1)),
         "sub": "", "title": norm_ws(a["title"]), "text": merge_wrapped_lines(a["text"]),
         "group": norm_ws(a["group"]), "path": [norm_ws(a["group"])] if a["group"] else [], "kind": "article"}
        for a in outline15["articles"]
    ]
    add(
        {
            "src_id": "national-outline-15th", "level": "national_outline",
            "title": "中华人民共和国国民经济和社会发展第十五个五年规划纲要",
            "name": "十五五规划纲要", "publish": "2026-03-13", "effective": "2026",
            "issuer": "国务院编制／全国人民代表大会批准", "doc_no": "",
            "events": [
                {"date": "2026-03", "event": "十四届全国人大四次会议批准"},
                {"date": "2026-03-13", "event": "新华社受权发布全文"},
            ],
            "file": "plan15_outline.pdf",
        },
        merge_wrapped_lines(outline15["preamble"]), arts,
        {"name": "国家发展改革委（官方PDF）／中国政府网", "url": "https://www.ndrc.gov.cn/fggz/fzzlgh/gjfzgh/202603/U020260317369114704096.pdf", "collected": "2026-11-26", "note": "140页官方PDF全文提取；gov.cn 发布页 content_7062633.htm"},
    )

    # 3-9. 省级纲要
    provincial = [
        ("江苏", "provincial-outline-jss", "plan15_js.pdf", "PDF全文",
         "江苏省国民经济和社会发展第十五个五年规划纲要", "", "江苏省人民政府",
         {"name": "江苏省人民政府网（官方PDF）", "url": "https://www.jiangsu.gov.cn/module/download/downfile.jsp?classid=0&filename=61422f09e64048548bc0826a7146d301.pdf", "collected": "2026-11-26", "note": "172页官方PDF全文提取；2026年3月印发"},
         {"publish": "2026-03-31", "effective": "2026"}),
        ("浙江", "provincial-outline-zjs", "plan15_zj.html", "HTML全文",
         "浙江省国民经济和社会发展第十五个五年规划纲要", "", "浙江省人民政府办公厅",
         {"name": "浙江省人民政府网", "url": "https://www.zj.gov.cn/col/col1229019367/sswfb/gmjjhshfzgh/art/2026/art_7eb9d87b680d45a8a362d7f6015bb725.html", "collected": "2026-11-26", "note": "官方全文页；官方标注本文有删减；2026年1月17日省十四届人大四次会议通过"},
         {"publish": "2026-02-10", "effective": "2026"}),
        ("山东", "provincial-outline-sds", "plan15_sd.pdf", "PDF全文",
         "山东省国民经济和社会发展第十五个五年规划纲要", "鲁政发〔2026〕2号", "山东省人民政府",
         {"name": "山东省人民政府网（官方PDF）", "url": "http://sthj.shandong.gov.cn/dtxx/hbyw/202604/P020260410564307737918.pdf", "collected": "2026-11-26", "note": "162页官方PDF全文提取；2026年4月8日印发（省十四届人大四次会议批准）"},
         {"publish": "2026-04-08", "effective": "2026"}),
        ("河南", "provincial-outline-has", "plan15_ha.html", "HTML全文",
         "河南省国民经济和社会发展第十五个五年规划纲要", "", "河南省人民政府办公厅",
         {"name": "河南省人民政府网", "url": "https://www.henan.gov.cn/2026/05-25/3357699.html", "collected": "2026-11-26", "note": "官方全文页"},
         {"publish": "2026-05-25", "effective": "2026"}),
        ("广东", "provincial-outline-gds", "plan15_gd_news.html", "HTML全文（媒体转载）",
         "广东省国民经济和社会发展第十五个五年规划纲要", "粤府〔2026〕24号", "广东省人民政府",
         {"name": "南方网（转载官方发布）", "url": "https://news.southcn.com/node_54a44f01a2/2bf8334eac.shtml", "collected": "2026-11-26", "note": "2026年1月29日省十四届人大五次会议批准，2026年3月26日印发；政府官网仅提供扫描版PDF（93MB，无文本层），全文采用南方网转载文本"},
         {"publish": "2026-03-26", "effective": "2026"}),
        ("四川", "provincial-outline-scs", "plan15_sc.html", "HTML全文",
         "四川省国民经济和社会发展第十五个五年规划纲要", "", "四川省人民政府",
         {"name": "四川省人民政府网", "url": "https://www.sc.gov.cn/10462/c110462/2026/4/13/194255c7ca3a4e729936691ada7b5b0e.shtml", "collected": "2026-11-26", "note": "2026年2月7日省十四届人大五次会议批准"},
         {"publish": "2026-04-13", "effective": "2026"}),
        ("上海", "provincial-outline-shs", "plan15_sh.html", "HTML全文",
         "上海市国民经济和社会发展第十五个五年规划纲要", "", "上海市人民政府",
         {"name": "上海市人民政府网（上海门户）", "url": "https://www.shanghai.gov.cn/nw12344/20260210/86c10a3ea525407e84d4d7354c8fcb4e.html", "collected": "2026-11-26", "note": "2026年2月7日市十六届人大四次会议批准"},
         {"publish": "2026-02-10", "effective": "2026"}),
    ]
    for region, src_id, fname, ftype, title, doc_no, issuer, src, dates in provincial:
        if fname.endswith(".pdf"):
            text = read_pdf_or_txt(fname)
        else:
            text = html_to_text(RAW / fname)
        # 正文裁剪
        if region == "浙江":
            text = cut(text, r"（2026年1月17日浙江省第十四届人民代表大会第四次会议通过）", r"打印|主办:?\s*浙江省人民政府办公厅")
        elif region == "河南":
            text = cut(text, r"河南省国民经济和社会发展第十五个五年规划纲要", r"责任编辑|扫一扫在手机打开", nth=2)
        elif region == "广东":
            text = cut(text, r"广东省人民政府关于印发", r"ICP备案|南方网版权|广东南方网络信息科技有限公司")
        elif region == "四川":
            text = cut(text, r"四川省国民经济和社会发展第十五个五年规划纲要", r"相关链接|四川省人民政府网站\s*$|主办单位", nth=2)
        elif region == "上海":
            text = cut(text, r"上海市国民经济和社会发展第十五个五年规划纲要", r"一图读懂|上海市人民政府", nth=2)
        pre, arts = parse_pianzhang(text) if region not in ("浙江", "上海") else parse_bignumber(text)
        # 江苏第一章表1（十四五指标完成情况）用核验后的规范 Markdown 表格替换压平文本
        if region == "江苏" and arts:
            t0 = arts[0]["text"]
            p_idx = t0.find("表1")
            if p_idx >= 0:
                arts[0]["text"] = t0[:p_idx].rstrip() + "\n\n" + JS_TABLE1_MD
        events = []
        if region == "浙江":
            events = [{"date": "2026-01-17", "event": "浙江省第十四届人民代表大会第四次会议通过"}]
        if region == "山东":
            events = [{"date": "2026-04-08", "event": "山东省人民政府印发（鲁政发〔2026〕2号）"}]
        if region == "广东":
            events = [{"date": "2026-01-29", "event": "广东省第十四届人民代表大会第五次会议批准"}]
        if region == "四川":
            events = [{"date": "2026-02-07", "event": "四川省第十四届人民代表大会第五次会议批准"}]
        if region == "上海":
            events = [{"date": "2026-02-07", "event": "上海市第十六届人民代表大会第四次会议批准"}]
        add(
            {
                "src_id": src_id, "level": "provincial_outline", "title": title,
                "name": f"{region}十五五规划纲要", "doc_no": doc_no, "issuer": issuer,
                "publish": dates["publish"], "effective": dates["effective"],
                "events": events, "region": region, "file": fname,
            },
            pre, arts, src,
        )

    # 10. 广东省委建议
    gd_adv = html_to_text(RAW / "plan15_gd_advice.html")
    gd_adv = cut(gd_adv, r"中共广东省委关于制定广东省国民经济和社会发展第十五个五年规划的建议", r"相关文章|广东省人民政府门户网站\s*$|版权所有", nth=2)
    pre, arts = parse_advice(gd_adv)
    add(
        {
            "src_id": "provincial-advice-gds", "level": "provincial_advice",
            "title": "中共广东省委关于制定广东省国民经济和社会发展第十五个五年规划的建议",
            "name": "广东省委十五五规划建议", "publish": "2025-12-08", "effective": "",
            "issuer": "中国共产党广东省第十三届委员会第七次全体会议", "doc_no": "",
            "events": [{"date": "2025-11-27", "event": "中国共产党广东省第十三届委员会第七次全体会议通过"}],
            "region": "广东", "file": "plan15_gd_advice.html",
        },
        pre, arts,
        {"name": "广东省人民政府门户网站", "url": "https://www.gd.gov.cn/zzzq/gdyw/content/post_4809757.html", "collected": "2026-11-26", "note": "官方全文页"},
    )

    # 11. 国务院知识产权规划
    ip_txt = html_to_text(RAW / "plan15_ip_cn.html")
    ip_txt = cut(ip_txt, r"知识产权是国家发展的战略性资源", r"扫一扫|分享到：|【打印】|相关链接|附件：|京ICP备|网站标识码")
    pre, arts = parse_bignumber(ip_txt)
    add(
        {
            "src_id": "national-special-ip", "level": "national_special",
            "title": "知识产权保护和运用“十五五”规划",
            "name": "知识产权十五五规划", "publish": "2026-07-27", "effective": "2026",
            "issuer": "国务院", "doc_no": "国发〔2026〕30号",
            "events": [{"date": "2026-07-27", "event": "国务院印发（国发〔2026〕30号）"}],
            "department": "tech_edu", "file": "plan15_ip_cn.html",
        },
        pre, arts,
        {"name": "中国政府网（国务院公报2026年第22号）", "url": "https://www.gov.cn/gongbao/2026/issue_12906/202608/content_7077789.html", "collected": "2026-11-26", "note": "公报版官方标注本文有删减；序言明示根据国家十五五规划纲要制定"},
    )

    # 12. 数字江苏规划
    jsd_txt = (RAW / "plan15_jsdigital2.txt").read_text(encoding="utf-8")
    jsd_txt = jsd_txt.replace("一､", "一、").replace("｡", "。")
    jsd_txt = cut(jsd_txt, r"数字江苏建设“十五五”规划\s*\n建设数字江苏", r"（完）|\Z")
    pre, arts = parse_bignumber(jsd_txt)
    add(
        {
            "src_id": "provincial-special-jsdigital", "level": "provincial_special",
            "title": "数字江苏建设“十五五”规划",
            "name": "数字江苏十五五规划", "publish": "2026-10-28", "effective": "2026",
            "issuer": "江苏省人民政府办公厅", "doc_no": "苏政办发〔2026〕53号",
            "events": [{"date": "2026-10-28", "event": "江苏省人民政府办公厅印发（苏政办发〔2026〕53号）"}],
            "department": "digital", "region": "江苏", "file": "plan15_jsdigital2.txt",
        },
        pre, arts,
        {"name": "江苏省人民政府网（发布）/ 新浪财经（全文转载）", "url": "https://www.jiangsu.gov.cn/art/2026/11/17/art_46144_11861186.html", "collected": "2026-11-26", "note": "政府网页面正文不完整，全文采用新浪财经转载版；序言明示根据《江苏省国民经济和社会发展第十五个五年规划纲要》制定"},
    )

    # 13. 数字广东规划（档案条目，全文扫描版无法提取）
    add(
        {
            "src_id": "provincial-special-gddigital", "level": "provincial_special",
            "title": "数字广东建设“十五五”规划",
            "name": "数字广东十五五规划", "publish": "2026-10-31", "effective": "2026",
            "issuer": "广东省人民政府", "doc_no": "粤府〔2026〕85号",
            "events": [{"date": "2026-10-31", "event": "广东省人民政府印发（粤府〔2026〕85号），2026-11-17对外发布"}],
            "department": "digital", "region": "广东", "file": "plan15_gddigital.pdf",
        },
        "", [],
        {"name": "广东省人民政府公报2026年第25期", "url": "https://www.gd.gov.cn/zwgk/gongbao/2026/25/content/post_4981231.html", "collected": "2026-11-26", "note": "待核实／待补充：官方仅提供扫描版PDF（17页无文本层），全文待补充；档案信息（文号、印发时间、发布机构）完整"},
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {"cycles": CYCLES, "levels": LEVELS, "departments": DEPARTMENTS, "docs": docs}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    # 摘要
    print(f"生成 {OUT}：{len(docs)} 件文档，{len(CYCLES)} 个期次档案")
    for d in docs:
        chars = sum(len(a["text"]) for a in d["articles"])
        print(f"  [{d['level']:>18}] {d['region']:<4} {d['name']:<14} 章/条数={len(d['articles']):>3} 正文={chars:>7}字 dept={d['department']}")


if __name__ == "__main__":
    main()
