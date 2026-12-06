#!/usr/bin/env python3
"""解析 data/raw/plan15_*_advice.html 并增量写入 data/plans.json（补齐 25 省区市十五五规划建议）。"""
from __future__ import annotations

import html as html_mod
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PLANS_PATH = ROOT / "data" / "plans.json"
MANIFEST_PATH = RAW / "provincial_advice_15_manifest.json"

# 复用 parse_corpus.py 的清洗、切分与分类函数（绝不调用其 main()）
sys.path.insert(0, str(ROOT / "scripts"))
import parse_corpus as pc  # noqa: E402

SRC_ID_MAP = {
    "tj": ("provincial-advice-tjs", "天津市委十五五规划建议"),
    "he": ("provincial-advice-hes", "河北省委十五五规划建议"),
    "sx": ("provincial-advice-sxs", "山西省委十五五规划建议"),
    "nm": ("provincial-advice-nmg", "内蒙古自治区党委十五五规划建议"),
    "ln": ("provincial-advice-lns", "辽宁省委十五五规划建议"),
    "jl": ("provincial-advice-jls", "吉林省委十五五规划建议"),
    "hlj": ("provincial-advice-hljs", "黑龙江省委十五五规划建议"),
    "ah": ("provincial-advice-ahs", "安徽省委十五五规划建议"),
    "fj": ("provincial-advice-fjs", "福建省委十五五规划建议"),
    "jx": ("provincial-advice-jxs", "江西省委十五五规划建议"),
    "ha": ("provincial-advice-has", "河南省委十五五规划建议"),
    "hb": ("provincial-advice-hbs", "湖北省委十五五规划建议"),
    "hn": ("provincial-advice-hns", "湖南省委十五五规划建议"),
    "gx": ("provincial-advice-gxz", "广西壮族自治区党委十五五规划建议"),
    "hi": ("provincial-advice-his", "海南省委十五五规划建议"),
    "cq": ("provincial-advice-cqs", "重庆市委十五五规划建议"),
    "sc": ("provincial-advice-scs", "四川省委十五五规划建议"),
    "gz": ("provincial-advice-gzs", "贵州省委十五五规划建议"),
    "yn": ("provincial-advice-yns", "云南省委十五五规划建议"),
    "xz": ("provincial-advice-xzz", "西藏自治区党委十五五规划建议"),
    "sn": ("provincial-advice-sns", "陕西省委十五五规划建议"),
    "gs": ("provincial-advice-gss", "甘肃省委十五五规划建议"),
    "qh": ("provincial-advice-qhs", "青海省委十五五规划建议"),
    "nx": ("provincial-advice-nxz", "宁夏回族自治区党委十五五规划建议"),
    "xj": ("provincial-advice-xjz", "新疆维吾尔自治区党委十五五规划建议（全会公报要点）"),
}

# 已核验的标题/通过日期兜底（仅用于页面正文中未打印括号通过句的少数页面）
VERIFIED_OVERRIDES = {
    "tj": {
        "title": "中共天津市委关于制定天津市国民经济和社会发展第十五个五年规划的建议",
    },
    "sc": {
        "pass_date": "2025-11-27",
        "issuer": "中国共产党四川省第十二届委员会第八次全体会议",
    },
    "xz": {
        "pass_date": "2025-11-26",
        "issuer": "中国共产党西藏自治区第十届委员会第九次全体会议",
    },
}

CN_DIGITS = {"〇": "0", "○": "0", "零": "0", "一": "1", "二": "2", "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}


def cn_date_to_iso(y_s: str, m_s: str, d_s: str) -> str:
    def parse_num(s: str) -> int:
        if s.isdigit():
            return int(s)
        if len(s) == 4 and all(c in CN_DIGITS for c in s):
            return int("".join(CN_DIGITS[c] for c in s))
        if "十" in s:
            parts = s.split("十")
            a = int(CN_DIGITS.get(parts[0], "1")) if parts[0] else 1
            b = int(CN_DIGITS.get(parts[1], "0")) if len(parts) > 1 and parts[1] else 0
            return a * 10 + b
        return int("".join(CN_DIGITS.get(c, c) for c in s))

    return f"{parse_num(y_s):04d}-{parse_num(m_s):02d}-{parse_num(d_s):02d}"


def html_raw_to_lines(raw: str) -> str:
    h = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    h = re.sub(r"<(script|style|noscript|iframe|svg)[^>]*>.*?</\1>", "", h, flags=re.S | re.I)
    h = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</h[1-6]>|</section>|</article>|</tr>", "\n", h, flags=re.I)
    h = re.sub(r"<[^>]+>", "", h)
    txt = html_mod.unescape(h)
    txt = txt.replace("\u200b", "").replace("\ufeff", "").replace("\u2002", " ").replace("\u2003", " ").replace("\xa0", " ")
    txt = pc.clean_pua(txt)
    lines = [re.sub(r"[ \t\u3000]+", " ", ln).strip() for ln in txt.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def extract_body_from_html(html_path: Path) -> tuple[str, str]:
    """返回 (full_plain_text, main_container_plain_text)。"""
    raw = html_path.read_text(encoding="utf-8", errors="ignore")
    full_txt = html_raw_to_lines(raw)

    h = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    h = re.sub(r"<(script|style|noscript|iframe|svg)[^>]*>.*?</\1>", "", h, flags=re.S | re.I)
    containers = [
        r'<div[^>]+(?:id|class)=["\'][^"\']*(?:rm_txt_con|TRS_Editor|trs_editor|article-content|article_content|art_content|content_txt|zw-con|zwgk_content|xxgk_content|view-content|detail-content|detail_content|ucapcontent|pages_content|Zoom|zoom|con_txt|txt_cont|news_content|main_content|article-body|content-body|content_body|articleText|j-fontContent|left_zw|content_box|wz_con|text_con|article_txt|TRS_UEDITOR|view-article|detail-txt|news-detail-con|content-detail|article)[^"\']*["\'][^>]*>(.*)',
        r"<article[^>]*>(.*?)</article>",
    ]
    frag = ""
    for pat in containers:
        m = re.search(pat, h, flags=re.S | re.I)
        if m and len(m.group(1)) > 5000:
            frag = m.group(1)
            break
    body_txt = html_raw_to_lines(frag) if frag else full_txt
    return full_txt, body_txt


TAIL_STOP_RE = re.compile(
    r"^(责任编辑|编辑[:：]|编辑时间[:：]|责编[:：]|校对[:：]|审核[:：]|初审[:：]|复审[:：]|终审[:：]|"
    r"来源[:：]|信息来源[:：]|相关附件|附件[:：]|相关解读|分享到|扫一扫|【打印|打印本页|关闭窗口|【关闭|"
    r"相关链接|相关文章|相关阅读|相关新闻|上一篇|下一篇|上一条|下一条|版权所有|主办单位|主办[:：]|承办单位|承办[:：]|"
    r"网站标识码|京ICP备|津ICP备|冀ICP备|晋ICP备|蒙ICP备|辽ICP备|吉ICP备|黑ICP备|皖ICP备|闽ICP备|"
    r"赣ICP备|豫ICP备|鄂ICP备|湘ICP备|桂ICP备|琼ICP备|渝ICP备|川ICP备|黔ICP备|滇ICP备|藏ICP备|"
    r"陕ICP备|甘ICP备|青ICP备|宁ICP备|新ICP备|公网安备|我要纠错|纠错|返回顶部|热门评论|发表评论|"
    r"打开客户端|关注人民网|\(责编：|（责编：|\(编辑：|（编辑：|（责任编辑|【编辑[:：]|【纠错】|（完）|"
    r"（新华社|（来源：|【来源[:：]|附件下载|点赞|收藏|字号|字体|推荐阅读|延伸阅读|猜你喜欢|"
    r"联系方式[:：]|邮箱[:：]|温馨提示|请使用|CTRL\+S|文明上网|精选：|换一批)"
)

INLINE_TAIL_CUT_RE = re.compile(
    r"(?:\s*(?:附件[:：]|相关附件|相关解读|编辑时间[:：]|信息来源[:：]|（来源：|（责任编辑|【打印本页】|"
    r"【关闭窗口】|发表评论|文明上网|主办[:：]|承办[:：]|联系方式[:：]|邮箱[:：]|"
    r"请使用\s*CTRL\+S|CTRL\+S保存|中共山西省委关于制定国民经济和社会发展第十五个五年规划的建议\.pdf|"
    r"[^\s]+\.html-图片新闻|\[https?://)).*$",
    re.S | re.I,
)


def strip_inline_tail(text: str) -> str:
    return INLINE_TAIL_CUT_RE.sub("", text).rstrip()


def trim_advice_body(full_txt: str, body_txt: str, abbr: str) -> tuple[str, str, str, list[dict]]:
    pass_re = re.compile(
        r"[（(]\s*([2二][0〇○零][2二][5五])年([一二三四五六七八九十\d]{1,3})月([一二三四五六七八九十\d]{1,3})日\s*"
        r"(中国?共产党[^）)]+?全体会议)\s*通过\s*[）)]"
    )
    pass_date = ""
    issuer = ""
    m_pass = pass_re.search(full_txt)
    if m_pass:
        pass_date = cn_date_to_iso(m_pass.group(1), m_pass.group(2), m_pass.group(3))
        issuer = m_pass.group(4)

    ov = VERIFIED_OVERRIDES.get(abbr, {})
    if not pass_date and "pass_date" in ov:
        pass_date = ov["pass_date"]
    if not issuer and "issuer" in ov:
        issuer = ov["issuer"]

    title_re = re.compile(
        r"((?:中共|中国共产党|内蒙古自治区党委)[^\n<>。]{4,55}?第十五个五年规划的建议|"
        r"中共西藏自治区委员会关于制定“十五五”时期国民经济和社会发展规划的建议)"
    )
    title = ov.get("title", "")
    if not title:
        m_ti = title_re.search(full_txt[:4000])
        if m_ti:
            title = m_ti.group(1).strip()

    lines = body_txt.split("\n")
    pass_idx = next((i for i, ln in enumerate(lines[:80]) if pass_re.search(ln)), -1)
    if pass_idx >= 0:
        start_idx = pass_idx
    else:
        first_one = next((i for i, ln in enumerate(lines) if re.match(r"^一、", ln)), 0)
        start_idx = max(0, first_one - 3)

    body_lines = []
    for ln in lines[start_idx:]:
        if TAIL_STOP_RE.match(ln):
            if len("\n".join(body_lines)) > 4000:
                break
            continue
        if len(ln) < 35 and re.match(r"^(发布时间|日期|时间|点击率|浏览次数|访问量|作者|分享|微信|微博)", ln):
            continue
        if ".pdf" in ln.lower() and len("\n".join(body_lines)) > 4000:
            break
        if "c2635" in ln and len("\n".join(body_lines)) > 4000:
            break
        if "gov.cn]" in ln.lower() and len("\n".join(body_lines)) > 4000:
            break
        body_lines.append(ln)

    events = []
    if pass_date and issuer:
        events.append({"date": pass_date, "event": f"{issuer}通过"})

    return title, issuer, "\n".join(body_lines), events


def parse_advice_enhanced(text: str) -> tuple[str, list[dict]]:
    text = re.sub(r"(?m)^(\s*\d{1,2})．", r"\1.", text)
    pre, arts = pc.parse_advice(text)
    non_empty = [a for a in arts if (a.get("text") or "").strip()]
    if len(non_empty) >= 10:
        non_empty[-1]["text"] = strip_inline_tail(non_empty[-1]["text"])
        return pre, non_empty

    lines = pc.clean_lines(text)
    preamble, units = pc.split_by_pattern(
        lines, pc.BIGNUM_RE, None,
        key_fn=lambda no: f"sec_{pc.cn2int(re.match(r'^([' + pc.CN_NUM + r']{1,3})、', no).group(1))}",
    )
    cn_sub_re = re.compile(r"(?:^|\n)\s*（([" + pc.CN_NUM + r"]{1,3})）")
    arts2 = []
    seq = 0
    for u in units:
        group = u["no"]
        body = u["text"]
        if cn_sub_re.search(body):
            parts = cn_sub_re.split(body)
            lead = parts[0].strip()
            if lead:
                arts2.append({
                    "no": u["no"], "num": pc.cn2int(re.match(r"^([" + pc.CN_NUM + r"]{1,3})、", u["no"]).group(1)),
                    "sub": "", "title": u["title"], "text": pc.merge_wrapped_lines(lead),
                    "group": group, "path": [group], "kind": "head",
                })
            i = 1
            while i + 1 < len(parts):
                pno, ptxt = parts[i], parts[i + 1]
                i += 2
                ptxt = pc.merge_wrapped_lines(ptxt)
                if not ptxt:
                    continue
                seq += 1
                tm = re.match(r"^(.{4,48}?。)\s*(.*)$", ptxt, re.S)
                title, rest = (tm.group(1), tm.group(2)) if tm else ("", ptxt)
                no_str = f"（{pno}）{title.strip('。')}" if title else f"{u['no']}（{pno}）"
                arts2.append({
                    "no": no_str, "num": seq, "sub": "", "title": title.strip("。"),
                    "text": rest.strip() or ptxt, "group": group, "path": [group], "kind": "article",
                })
        else:
            body_clean = pc.merge_wrapped_lines(body)
            if body_clean:
                seq += 1
                arts2.append({
                    "no": u["no"], "num": pc.cn2int(re.match(r"^([" + pc.CN_NUM + r"]{1,3})、", u["no"]).group(1)),
                    "sub": "", "title": u["title"], "text": body_clean,
                    "group": group, "path": [group], "kind": "article",
                })
    if arts2:
        arts2[-1]["text"] = strip_inline_tail(arts2[-1]["text"])
        return pc.merge_wrapped_lines("\n".join(preamble)), arts2

    pre3, arts3 = pc.parse_bignumber(text)
    if arts3:
        arts3[-1]["text"] = strip_inline_tail(arts3[-1]["text"])
    return pre3, arts3


def parse_xj_communique(txt: str) -> tuple[str, list[dict]]:
    lines = txt.split("\n")
    start_idx = next((i for i, ln in enumerate(lines) if "中国共产党新疆维吾尔自治区第十届委员会第十五次全体会议11月10日至11日" in ln), 0)
    body_lines = []
    for ln in lines[start_idx:]:
        if TAIL_STOP_RE.match(ln) or ln.startswith("相关报道") or ln.startswith("网站地图"):
            if len("\n".join(body_lines)) > 1500:
                break
            continue
        body_lines.append(ln)

    preamble = (
        "【官方公开口径说明】2025年11月10日至11日，中国共产党新疆维吾尔自治区第十届委员会第十五次全体会议审议通过"
        "《中共新疆维吾尔自治区委员会关于制定自治区国民经济和社会发展第十五个五年规划的建议》。"
        "因自治区官方未对外单独公开发布《建议》全文文本，本条依据新疆维吾尔自治区人民政府门户网站发布的十届十五次全会官方新闻通稿整理收录，"
        "完整保留全会审议通过的“十五五”指导思想、九大主要目标与重点任务部署。"
    )
    arts = []
    for idx, ln in enumerate(body_lines, 1):
        clean_ln = pc.norm_ws(ln)
        if len(clean_ln) < 20:
            continue
        tm = re.match(r"^(.{6,36}?[。，])", clean_ln)
        t = tm.group(1).rstrip("。，") if tm else f"全会要点第{idx}段"
        arts.append({
            "no": f"第{len(arts)+1}段 {t}",
            "num": len(arts) + 1,
            "sub": "",
            "title": t,
            "text": clean_ln,
            "group": "中国共产党新疆维吾尔自治区第十届委员会第十五次全体会议通稿",
            "path": ["中国共产党新疆维吾尔自治区第十届委员会第十五次全体会议通稿"],
            "kind": "article",
        })
    return preamble, arts


def main() -> None:
    apply = "--apply" in sys.argv
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    plans = json.loads(PLANS_PATH.read_text(encoding="utf-8"))
    docs = plans["docs"]

    existing_15_adv = {d["region"] for d in docs if d.get("cycle") == "15th" and d.get("level") == "provincial_advice"}
    next_id = max(d["id"] for d in docs) + 1

    new_docs = []
    issues = []

    for abbr, info in manifest.items():
        region = info["region"]
        if region in existing_15_adv:
            print(f"[SKIP] {region} already exists")
            continue
        html_p = RAW / info["file"]
        full_txt, body_txt = extract_body_from_html(html_p)
        src_id, short_name = SRC_ID_MAP[abbr]
        rel_date = info["release_date"]

        if info.get("is_communique"):
            title = "中共新疆维吾尔自治区委员会关于制定自治区国民经济和社会发展第十五个五年规划的建议（全会公报要点）"
            issuer = "中国共产党新疆维吾尔自治区第十届委员会第十五次全体会议"
            events = [{"date": "2025-11-11", "event": "中国共产党新疆维吾尔自治区第十届委员会第十五次全体会议通过"}]
            pre, arts = parse_xj_communique(body_txt)
            note = f"官方十届十五次全会通稿整理（{len(arts)}段；自治区官方未单独公开《建议》原文，待后续如有全文发布再补齐）"
        else:
            title, issuer, body, events = trim_advice_body(full_txt, body_txt, abbr)
            if not title:
                title = f"中共{region}省委关于制定{region}省国民经济和社会发展第十五个五年规划的建议"
            pre, arts = parse_advice_enhanced(body)
            note = f"官方完整全文（{len(arts)}条/节）"

        total_chars = sum(len(a.get("text", "")) for a in arts)
        doc = pc.make_doc(
            next_id,
            {
                "src_id": src_id,
                "level": "provincial_advice",
                "department": "comprehensive",
                "title": title,
                "name": short_name,
                "publish": rel_date,
                "effective": "2026—2030年",
                "issuer": issuer,
                "doc_no": "",
                "events": events,
                "cycle": "15th",
                "cycle_label": "十五五",
                "region": region,
                "file": info["file"],
            },
            pre,
            arts,
            {
                "name": info["source_name"],
                "url": info["used_url"],
                "collected": "2026-12-06",
                "note": note,
            },
        )
        doc["release_date"] = rel_date
        doc["sign_date"] = ""
        doc["date_sources"] = {
            "release_date": f"核验发布页日期 {rel_date}；{info['used_url']}",
            "sign_date": f"无落款日期字段；{info['used_url']}",
        }
        next_id += 1
        new_docs.append(doc)

        last_tail = arts[-1]["text"][-36:].replace("\n", " ") if arts else ""
        ev_date = events[0]["date"] if events else "MISSING"
        print(f"[{abbr:>3}] {region:<4} | arts={len(arts):>2} | chars={total_chars:>5} | pass={ev_date:<10} | pub={rel_date} | tail=…{last_tail}")
        if total_chars < 2500 or len(arts) < 5 or not events or not issuer:
            issues.append((abbr, region, len(arts), total_chars, ev_date, title))

    print(f"\nPrepared {len(new_docs)} new provincial_advice docs. Issues: {len(issues)}")
    for iss in issues:
        print("  ISSUE:", iss)

    if apply:
        docs.extend(new_docs)
        PLANS_PATH.write_text(json.dumps(plans, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"WRITTEN {PLANS_PATH}: total docs = {len(docs)}")


if __name__ == "__main__":
    main()
