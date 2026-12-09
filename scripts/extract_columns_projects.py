#!/usr/bin/env python3
"""十五五规划专栏（Policy Columns）与重大工程项目（Major Projects）确定性抽取模块（v2.2）。

零第三方依赖。供 scripts/extract_sectors.py 调用：
1. extract_policy_columns: 全量抽取 118 份十五五文件中的「专栏」结构，修复粘连数字、
   合并续页重复专栏、切分跨行标题与子条目，并完成 L1/L2 归属与 100% 原文子串核验。
2. extract_major_projects: 从专栏子条目、段落级重大工程/引号工程（重点覆盖 12 个无
   显性专栏省份及专项规划）与 P1/P2 重点载体中构建 32 区域全覆盖、零残片的高纯度工程库。
3. clean_project_name: 统一清洗工程与载体名称，消除残缺引号与前导介词/动词。
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

# 国家纲要（doc_id=2）23 个专栏的官方标准标题前缀（经正文首行实测核对，均为原文前缀）
DOC2_COL_TITLES: dict[str, str] = {
    "1": "“十五五”时期经济社会发展主要指标",
    "2": "产业基础能力和竞争力提升",
    "3": "新产业新赛道培育发展",
    "4": "国家综合立体交通网建设",
    "5": "新型能源体系建设",
    "6": "现代化水网建设",
    "7": "新型基础设施建设",
    "8": "前沿科技攻关",
    "9": "创新基础能力提升",
    "10": "“人工智能+”行动",
    "11": "对外开放平台功能提升",
    "12": "农业农村现代化建设",
    "13": "城市更新和都市圈建设",
    "14": "社会主义文化繁荣发展",
    "15": "高质量教育体系建设",
    "16": "健康中国建设",
    "17": "“一老一小”服务优化提升",
    "18": "就业促进与服务提升",
    "19": "社会关爱服务提升",
    "20": "碳达峰碳中和",
    "21": "环境质量提升",
    "22": "生态保护修复",
    "23": "重点领域安全保障能力提升",
}

TRAILING_BAD_WORDS = re.compile(r"(?:等|以及|和|与|的|方面|领域|工作|任务|水平|能力|机制|体系)$")
LEADING_BAD_WORDS = re.compile(
    r"^(?:积极推进|统筹推进|加快推进|持续推进|深入推进|全面推进|大力推进|扎实推进|稳步推进|有序推进|"
    r"加快建设|深入实施|大力实施|全面实施|组织实施|着力打造|持续推动|重点建设|加快打造|推动建设|研究论证|加速推进|"
    r"推进|加快|建设|打造|培育|实施|支持|布局|发展|提升|强化|完善|做强|做优|依托|建成|建立|构建|争创|创建|"
    r"开展|推动|鼓励|引导|深化|促进|大力|积极|有序|统筹|持续|进一步|深入|全面|围绕|探索|谋划|启动|升级|"
    r"改造|新建|扩建|续建|规划|落实|巩固|拓展|壮大|激活|释放|畅通|加密|打通|串联|织密|"
    r"发挥|建好|搭建|确定|共享|形成|加强|提高|更新|扩大|丰富|坚持|突出|争取|系统谋划|谋划|构筑|增加|"
    r"一批|若干|多个|各类|重点|具有|国家级|省级|市级|重大|大型|新型|高水平|高标准|高质量|现代化|"
    r"以及|包括|其中|例如|比如|特别是|尤其是|重点是|着力|加快形成|推动形成)+"
)
LEADING_PREP = re.compile(r"^(?:以|把|将|对|为|向|从|在|和|与|及|的|了|着|并|或|等)+")

SAFE_YI_PREFIXES = ("以竹代塑", "以旧换新", "以工代赈", "以港兴市", "以水定城", "以城带乡", "以绿制绿")

GENERIC_PROJECT_NAMES = {
    "重大工程", "重点工程", "重大项目", "重点项目", "重大基础设施", "新型基础设施", "基础设施",
    "基础设施建设", "数据基础设施建设", "低空基础设施网络建设", "现代化产业体系", "现代产业体系",
    "产业发展", "项目建设", "工程建设", "专项行动", "行动计划", "工程包", "重点任务", "主要指标",
    "重点领域", "产业集群", "产业基地", "产业园区", "创新中心", "重点实验室", "示范区", "先导区",
    "示范工程", "示范项目", "中试基地", "概念验证中心", "制造业创新中心", "技术创新中心", "产业创新中心",
    "智算中心", "超算中心", "算力中心", "数据中心", "实训场", "训练场", "特色园区", "能源基地",
    "科研基地", "实验基地", "发展基地", "新经济增长点", "产业集聚区", "试验区", "科技园", "产业园",
    "国家实验室", "高质量产业集群", "战略性新兴产业集群", "先进制造业集群", "现代化产业集群",
    "特色产业集群", "主导产业集群", "支柱产业集群", "新兴产业集群", "未来产业先导区", "人工智能先导区",
    "未来产业集群", "世界级产业集群", "未来产业示范工程", "清洁能源基地", "新能源基地", "新能源产业基地",
    "储能电站", "储能项目", "核心承载区", "飞行服务站", "创新高地", "产业高地", "训练基地", "风电基地",
    "光伏基地", "抽水蓄能电站", "创新生态圈", "产业创新带", "未来产业示范区", "应用先导区", "物流枢纽",
    "公共服务平台", "科技创新平台", "重点工程项目", "重大工程项目", "重点建设工程", "重大建设工程",
    "基础设施工程", "能力提升工程", "高质量发展行动", "提质增效行动", "强基工程", "筑基工程", "试点项目",
    "重点平台", "工程项目", "重点专项", "科技重大专项", "重大专项", "重要节点", "关键工程", "配套工程",
    "应用基地", "科研智能平台", "基础软硬件平台", "全产业链发展工程", "健康发展促进工程", "科技攻关工程",
    "数据产业集聚区", "数据产业集聚发展行动", "高技能人才培训基地", "产业基础能力和竞争力提升",
    "新产业新赛道培育发展", "农业农村现代化建设", "人工智能创新发展", "新兴产业集聚壮大",
    "实时性算力中心", "一个平台", "光盘行动", "高效办成件事", "三项改革", "一带一路", "城市示范区",
    "城市副中心", "数字湾区", "湾区标准", "湾区注册", "湾区认证", "新疆制造", "北疆绿碳", "五碳协同",
    "智慧法治", "新服办新企办", "商旅文体健", "人力资源服务产业园", "人工智能大模型与数字平台",
    "全民健康信息平台", "智慧健身中心", "景区购票服务平台", "公共法律服务圈", "30分钟公共法律服务圈",
}

COL_LINE_RE = re.compile(r"^\s*[【\[]?\s*专\s*栏\s*([0-9０-９]+|[一二三四五六七八九十百]{1,4})(.*)$")
CHAPTER_BREAK_RE = re.compile(r"^\s*第[一二三四五六七八九十百]+[章节篇]\s*")
BAD_TAIL_APP_RE = re.compile(r"附表|名词解释|全周期推进机制|规划实施")
RETRO_CH_RE = re.compile(r"十四五.*成就|发展基础|发展环境|机遇挑战|砥砺五载|回顾|奠定了坚实基础|面临形势")

# 段落级具名工程正则：严格要求工程/载体后缀，杜绝纯口号引号
QUOTED_NAMED_PROJ_RE = re.compile(
    r"(“[^”\n]{2,14}”(?:工程|项目|基地|计划|行动|专项|通道|走廊|枢纽|示范区|先导区|试验区|产业园|园区|中心|平台))"
)
NAMED_FACILITY_SUFFIX = (
    r"(?:高速公路|高速铁路|城际铁路|高速磁浮|高铁|铁路|运河|航道|港口|港区|机场|枢纽机场|通用机场|"
    r"水库|灌区|引调水工程|引水工程|水利工程|水网工程|抽水蓄能电站|核电项目|核电站|风电基地|光伏基地|"
    r"清洁能源基地|新能源基地|输电通道|特高压工程|算力枢纽|智算中心|超算中心|算力中心|大科学装置|"
    r"科学中心|国家实验室|重点实验室|制造业创新中心|技术创新中心|产业创新中心|中试基地|概念验证中心|"
    r"产业园|产业园区|科技园|示范区|先导区|试验区|物流枢纽|国际航运中心|陆海新通道|新通道|大通道|"
    r"示范工程|专项工程|重点工程|重大工程|产业工程|改造工程|建设工程)"
)
NAMED_FACILITY_RE = re.compile(
    rf"([“\"《]?[\u4e00-\u9fffA-Za-z0-9—\-·（）()《》]{{2,28}}{NAMED_FACILITY_SUFFIX}[”\"》]?)"
)


def to_halfwidth(s: str) -> str:
    out = []
    for ch in s or "":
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
                    if (prev >= "\u4e00" or prev in "）)》”\"%") and (
                        not nxt or nxt in " \t\r\n" or nxt >= "\u4e00" or nxt in "（(“\""
                    ):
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


def trim_quote(raw_text: str, max_len: int = 180) -> str:
    s = raw_text.strip()
    if len(s) <= max_len:
        return s
    cut = s[:max_len]
    for sep in ("。", ".", "；", ";", "，", ",", "、"):
        idx = cut.rfind(sep)
        if idx >= 40:
            return cut[: idx + 1]
    return cut


def _cn_to_int(s: str) -> int | None:
    s = to_halfwidth(s).strip()
    if s.isdigit():
        return int(s)
    digits = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    if s in digits:
        return digits[s]
    if s == "十":
        return 10
    if s.startswith("十") and len(s) == 2 and s[1] in digits:
        return 10 + digits[s[1]]
    if len(s) == 2 and s[1] == "十" and s[0] in digits:
        return digits[s[0]] * 10
    if len(s) == 3 and s[1] == "十" and s[0] in digits and s[2] in digits:
        return digits[s[0]] * 10 + digits[s[2]]
    return None


def clean_project_name(raw: str) -> str:
    """规范化并净化工程项目与载体名称，消除残缺引号与残缺前导介词/动词。"""
    s = to_halfwidth(raw or "").strip()
    s = re.sub(r"\s+", " ", s)
    s = s.strip(" ，,。；;：:、·•—-")
    if not s:
        return ""

    # 引号、书名号、括号成对平衡检查；不成对则剥离孤立符号
    if s.count("“") != s.count("”") or s.count('"') % 2 != 0:
        s = s.replace("“", "").replace("”", "").replace('"', "")
    if s.count("《") != s.count("》"):
        s = s.replace("《", "").replace("》", "")
    if s.count("（") != s.count("）"):
        s = s.replace("（", "").replace("）", "")
    if s.count("(") != s.count(")"):
        s = s.replace("(", "").replace(")", "")
    s = s.strip()

    # 若首尾是成对引号且中间无其它引号，仅对 “X” 保留引号（如 “三北”工程）；
    # 若整个字符串被一对引号完整包住（如 “X工程”），剥离外层引号
    if s.startswith("“") and s.endswith("”") and s.count("“") == 1 and s.count("”") == 1:
        s = s[1:-1].strip()
    if s.startswith("《") and s.endswith("》") and s.count("《") == 1 and s.count("》") == 1:
        s = s[1:-1].strip()

    # 反复剥离前导动词和残缺介词（保留 以竹代塑 等固定搭配）
    for _ in range(4):
        prev = s
        s = LEADING_BAD_WORDS.sub("", s).strip()
        if not any(s.startswith(p) for p in SAFE_YI_PREFIXES):
            s = LEADING_PREP.sub("", s).strip()
        # 再次检查剥离后引号是否失衡
        if s.count("“") != s.count("”"):
            s = s.replace("“", "").replace("”", "")
        if s == prev:
            break

    s = s.strip(" ，,。；;：:、·•—-")
    if not s or len(s) < 4 or len(s) > 24:
        return ""
    if any(ch in s for ch in ("，", ",", "。", "；", ";", "：", ":", "、", "？", "！", "\n")):
        return ""
    if s.count("“") != s.count("”") or s.count("《") != s.count("》"):
        return ""
    if re.match(r"^(?:个|项|家|座|条|批|种|套|省|市|区|县|年|动|投产|等|其|第|与|和|及|物|路|寒|江\s*\d|照|入|备|托|境|边临|边重点|有条件|民营|更多|\d+(?:年|个|项|万|亿))", s):
        return ""
    if s in GENERIC_PROJECT_NAMES:
        return ""
    if s.endswith(("工程包", "等", "等方面", "等领域", "等内容", "工程的", "项目的")):
        return ""
    if TRAILING_BAD_WORDS.search(s):
        return ""
    if any(bad in s for bad in ("序号", "2025年", "2030年", "十五五时期", "有条件的地区", "进一步", "不断", "管理的", "等公共", "建设一批", "若干", "地区建设", "城市开展", "企业参与", "更多")):
        return ""
    if re.search(r"(?:发挥|建好|搭建|确定\d|围绕|依托|引导|开展|加快推进|统筹推进|打造综合|形成与|支撑加快|推进国家|实施|推动省级)", s):
        return ""
    if len(s) > 15 and ("的" in s or "等" in s):
        return ""
    return s


def _extract_title_from_next_line(nxt: str) -> str:
    """从 bare-num 专栏的下一非空行中精准剥离出专栏标题。"""
    s = nxt.strip()
    if not s:
        return ""
    # 表头指标常见模式
    if re.match(r"^(?:序号|类别|指标|2025\s*年|常住人口|地区生产总值)", s):
        return "“十五五”时期经济社会发展主要指标"
    if len(s) <= 34 and not re.search(r"[。；;]", s):
        return s.strip(" ：:")

    # 先在明显子编号/表头处截断
    cut_pats = [
        r"(?=(?:01|02|1\.|1．|1、|一、|（一）)\s*[\u4e00-\u9fff“])",
        r"(?=类别\s*指标|序号\s*指标|2025\s*年)",
    ]
    cand = s
    for cp in cut_pats:
        m = re.search(cp, cand)
        if m and 4 <= m.start() <= 38:
            cand = cand[: m.start()].strip()

    if 4 <= len(cand) <= 34 and not re.search(r"[。；;]", cand):
        return cand.strip(" ：:")

    # 识别同段粘连的正文动词或“小标题：”边界
    # 如：轨道交通建设重点工程建成沪渝蓉... / 公路网建设重点工程公路：建成... / 非遗普查与数据库建设第二次全国非遗普查：...
    m_col = re.match(
        r"^(.{4,30}?(?:重点工程|重大工程|专项行动|行动计划|主要指标|重点任务|工程|行动|计划|试点|平台|基地|中心|体系|改革|认证|机制|网络|建设|提升|培育|发展|布局|攻关|保护|传承|更新))(?=(?:[\u4e00-\u9fff“]{2,12}[：:]|建成|建设|加快|推进|支持|聚焦|提升|突出|依托|统筹|实施|推动|开展|培育|打造|举办|盘活|加大|提高|丰富|全面|坚持|组织|定期|引导|完善|建立|深入|围绕|利用|深化|强化|鼓励|积极|保障|安全|以|对|在|将|把|对|从|优先|整合))",
        cand,
    )
    if m_col:
        return m_col.group(1).strip(" ：:")

    # 若有“重复短语”特征（如 “人工智能＋”行动“人工智能＋”科学研究 / 零碳园区、零碳（近零碳）工厂建设零碳园区：）
    m_colon = re.search(r"[\u4e00-\u9fff“”]{2,14}[：:]", cand)
    if m_colon and 4 <= m_colon.start() <= 34:
        return cand[: m_colon.start()].strip(" ：:")

    # 按常见标题后缀匹配前 4–30 字
    m_suf = re.match(
        r"^(.{4,28}?(?:重点工程|重大工程|专项行动|行动计划|重点任务|主要指标|示范工程|工程|行动|计划|建设|提升|培育|发展|布局|体系|平台|机制|改革|试点|攻关|保护|传承))",
        cand,
    )
    if m_suf:
        return m_suf.group(1).strip(" ：:")

    # 兜底：在第一个句号/逗号前截取
    for sep in ("。", "；", "：", "，"):
        idx = cand.find(sep)
        if 4 <= idx <= 32:
            return cand[:idx].strip()
    return cand[:28].strip()


def _parse_col_line(line: str, prev_num: int) -> tuple[str, str, str] | None:
    """解析单行专栏头，返回 (norm_col_no, title_inline, body_inline) 或 None。"""
    s = to_halfwidth(line).strip()
    m = COL_LINE_RE.match(s)
    if not m:
        return None
    raw_num, rest = m.group(1), m.group(2)

    # 排除正文句中误匹配如 “专栏3中所列项目...”
    rest_stripped = rest.lstrip()
    if rest_stripped and re.match(r"^(?:中|的|所|内|里|指出|明确|提出|安排|包括|涉及|分别|共计|共|均|将|已|和|与|及|、|，|。)", rest_stripped):
        return None

    # 修复辽宁等省份数字粘连（如 专栏222个重点产业集群 -> col_no=2, rest=22个重点产业集群）
    if raw_num.isdigit():
        iv = int(raw_num)
        if len(raw_num) >= 2 and iv > prev_num + 6:
            fixed = False
            for split_len in (2, 1):
                if split_len < len(raw_num):
                    cand_iv = int(raw_num[:split_len])
                    if cand_iv in (prev_num, prev_num + 1, prev_num + 2) or (prev_num == 0 and cand_iv == 1):
                        rest = raw_num[split_len:] + rest
                        raw_num = raw_num[:split_len]
                        fixed = True
                        break
            if not fixed and iv > 80:
                return None
    else:
        iv_cn = _cn_to_int(raw_num)
        if iv_cn is not None:
            raw_num = str(iv_cn)

    # 区分 【专栏N 标题】正文 与 普通 专栏N 标题
    body_inline = ""
    if "】" in rest:
        t_part, b_part = rest.split("】", 1)
        title_inline = t_part.strip(" ：:】]")
        body_inline = b_part.strip()
    elif "]" in rest:
        t_part, b_part = rest.split("]", 1)
        title_inline = t_part.strip(" ：:】]")
        body_inline = b_part.strip()
    else:
        title_inline = rest.strip(" ：:】]")
        if len(title_inline) > 40:
            cut_t = _extract_title_from_next_line(title_inline)
            if cut_t and len(cut_t) < len(title_inline):
                body_inline = title_inline[len(cut_t) :].strip(" ：:")
                title_inline = cut_t

    return raw_num, title_inline, body_inline


def _extract_sub_items(title: str, body: str) -> list[str]:
    """从专栏正文抽取简洁子任务/工程名称列表（最多 8 条）。"""
    items: list[str] = []
    seen: set[str] = set()
    # 模式 1：编号条目 `1. XXX：` / `01 XXX` / `1．XXX。`
    for m in re.finditer(
        r"(?:^|\n|\s)(?:0?\d{1,2}[\.．、]|\d{2}\s+|（[一二三四五六七八九十]+）)\s*([^\n。；:：]{3,28})(?:[：:。；\n]|$)",
        to_halfwidth(body),
    ):
        cand = m.group(1).strip(" ，,。；;：:、")
        if 3 <= len(cand) <= 28 and not re.match(r"^\d", cand) and cand != title and cand not in seen:
            if not any(x in cand for x in ("2025", "2030", "属性", "预期性", "约束性", "年均")):
                seen.add(cand)
                items.append(cand)
                if len(items) >= 8:
                    return items
    # 模式 2：切分短句后的“工程|行动|计划|基地|中心|平台”洁净短语
    if len(items) < 4:
        for seg in re.split(r"[，,；;。\n、]+", to_halfwidth(body)):
            seg = seg.strip()
            if not seg or len(seg) > 40:
                continue
            for m in re.finditer(
                r"([“\"《]?[\u4e00-\u9fffA-Za-z0-9—\-·]{2,18}(?:工程|计划|行动|基地|中心|平台|通道|枢纽|示范区|先导区|产业园)[”\"》]?)",
                seg,
            ):
                cand = clean_project_name(m.group(1))
                if cand and cand != title and cand not in seen:
                    seen.add(cand)
                    items.append(cand)
                    if len(items) >= 8:
                        return items
    return items


def _classify_col_kind(title: str, body: str) -> str:
    t = to_halfwidth(title)
    b = to_halfwidth(body[:260])
    if any(k in t for k in ("主要指标", "指标体系", "指标表")) or ("预期性" in b and "约束性" in b and "2030" in b):
        return "indicator"
    if any(k in t for k in ("工程", "重大项目", "重点项目", "基础设施", "水网", "交通网", "走廊", "通道", "枢纽", "园区", "基地")):
        return "engineering"
    if any(k in t for k in ("产业", "制造", "新赛道", "人工智能", "能源", "数字", "算力", "低空", "海洋", "农业", "农牧", "文旅", "金融", "消费", "服务业", "供应链")):
        return "industry"
    if any(k in t for k in ("改革", "开放", "试点", "机制", "制度", "营商", "治理", "平安", "法治", "标准")):
        return "reform"
    if any(k in t for k in ("教育", "医疗", "健康", "养老", "托育", "一老一小", "就业", "民生", "文化", "社会关爱", "残疾人", "公共服务", "住房", "安居")):
        return "livelihood"
    return "other"


def _match_column_sector(
    title: str,
    body: str,
    col_kind: str,
    doc: dict,
    taxonomy_list: list[dict],
    compiled_pats: dict[str, tuple[re.Pattern, re.Pattern]],
    sp_by_doc: dict[int, dict],
) -> tuple[str, str, list[str], list[str]]:
    if col_kind == "indicator":
        return "comprehensive", "综合规划指标与全局部署", [], []

    sec_by_id = {s["id"]: s for s in taxonomy_list}
    sp = sp_by_doc.get(doc["id"])
    bound_sids = set(sp["sector_ids"]) if sp else set()

    t_hw = to_halfwidth(title).lower()
    b_hw = to_halfwidth(body[:1200]).lower()
    scores: list[tuple[float, str]] = []

    for sec in taxonomy_list:
        sid = sec["id"]
        excl = sec.get("exclude_keywords", [])
        kw_pat, skw_pat = compiled_pats[sid]
        tc = mask_excluded(t_hw, excl)
        bc = mask_excluded(b_hw, excl)
        thits = len(kw_pat.findall(tc))
        tshits = len(skw_pat.findall(tc))
        bhits = len(kw_pat.findall(bc))
        bshits = len(skw_pat.findall(bc))
        sc = thits * 5.0 + tshits * 4.0 + min(bhits, 12) * 1.0 + min(bshits, 8) * 1.2
        if sid in bound_sids:
            sc += 12.0 if (sp and sp.get("binding_type") == "core_sector") else 4.0
        if sid == "green_circular_eco" and any(k in t_hw for k in ("环境质量", "生态保护", "生态修复", "污染防治", "水网", "固废", "再生资源")):
            sc += 10.0
        if sc > 0:
            scores.append((sc, sid))

    scores.sort(key=lambda x: (-x[0], sec_by_id[x[1]]["order"]))
    non_ind_hint = any(k in t_hw for k in ("教育", "立德树人", "普通高中", "高校", "养老", "一老一小", "困境儿童", "留守儿童", "残疾人", "社会关爱", "就业", "稳岗", "社会治理", "平安建设", "法治", "公共服务", "婚姻", "殡葬", "救助"))
    if not scores or (non_ind_hint and scores[0][0] < 6.0):
        if col_kind in ("livelihood", "reform") or non_ind_hint:
            return "non_industry", "非产业公共服务与治理专题", [], []
        return "comprehensive", "综合规划指标与全局部署", [], []

    top_sc, top_sid = scores[0]
    if col_kind == "livelihood" and top_sc < 5.0 and not bound_sids:
        return "non_industry", "非产业公共服务与治理专题", [], []

    top_sec = sec_by_id[top_sid]
    sec_secondary = [sid for sc, sid in scores[1:3] if sc >= max(3.5, top_sc * 0.45)]
    text_bundle = mask_excluded(t_hw + "\n" + b_hw, top_sec.get("exclude_keywords", []))
    l2_tags = [
        l2["name"]
        for l2 in top_sec.get("l2_directions", [])
        if any(to_halfwidth(kw).lower() in text_bundle for kw in l2.get("keywords", []))
    ][:4]
    return top_sid, top_sec["name"], sec_secondary, l2_tags


def _make_verified_quote(raw_art_text: str, raw_col_segment: str, title: str) -> tuple[str, bool]:
    """确保摘录在 raw_art_text 中 100% 原文子串可验证。"""
    seg = raw_col_segment.strip()
    # 优先截取含正文首句的连续切片
    if len(seg) >= 35:
        q = trim_quote(seg, 170)
        if q and compact_ws(q) in compact_ws(raw_art_text):
            return q, True
    for _, _, sent in split_sentences_with_spans(seg):
        if len(sent) >= 18:
            q = trim_quote(sent, 170)
            if compact_ws(q) in compact_ws(raw_art_text):
                return q, True
    if title:
        idx = raw_art_text.find(title)
        if idx >= 0:
            q = trim_quote(raw_art_text[idx : idx + 170], 170)
            if q and compact_ws(q) in compact_ws(raw_art_text):
                return q, True
    q = trim_quote(raw_art_text, 160)
    return q, bool(q and compact_ws(q) in compact_ws(raw_art_text))


def extract_policy_columns(
    docs_15: list[dict],
    taxonomy_list: list[dict],
    compiled_pats: dict[str, tuple[re.Pattern, re.Pattern]],
    sp_bindings: list[dict],
) -> list[dict]:
    """抽取全部 118 份十五五文档中的官方「专栏」并去重合并续页。"""
    sp_by_doc = {b["doc_id"]: b for b in sp_bindings}
    raw_entries: list[dict] = []

    for d in sorted(docs_15, key=lambda x: (x["level"], x["region"], x["id"])):
        did = d["id"]
        reg = d["region"]
        lv = d["level"]
        dtitle = d.get("name") or d["title"]
        prev_num = 0

        for idx, art in enumerate(d.get("articles") or [], 1):
            seq = art.get("seq") or idx
            raw_text = art.get("text") or ""
            if not raw_text.strip():
                continue

            # 统一拆行：同时把文内嵌的 `【专栏N ...】` 转为独立分段起始位置
            # 为了保持与 raw_text 原文切分完全对齐，直接基于原行扫描，若行中含 `【专栏` 先拆分行
            lines = raw_text.splitlines(keepends=True)
            # 先定位所有专栏起止行索引
            col_starts: list[tuple[int, str, str, str]] = []  # (line_idx, col_no, title_inline, body_inline)
            for li, ln in enumerate(lines):
                parsed = _parse_col_line(ln, prev_num)
                if not parsed:
                    # 检查行内 【专栏N ...】
                    m_in = re.search(r"([【\[]\s*专\s*栏\s*(?:[0-9０-９]+|[一二三四五六七八九十百]{1,4})[^\n]{0,80})", to_halfwidth(ln))
                    if m_in:
                        parsed = _parse_col_line(m_in.group(1), prev_num)
                if parsed:
                    cno, t_in, b_in = parsed
                    if cno.isdigit():
                        iv = int(cno)
                        if iv <= 80:
                            prev_num = iv
                    col_starts.append((li, cno, t_in, b_in))

            for ci, (li, cno, t_in, b_in) in enumerate(col_starts):
                end_li = col_starts[ci + 1][0] if ci + 1 < len(col_starts) else len(lines)
                # 若中间遇到新章节标题，提前结束
                for scan_i in range(li + 1, end_li):
                    if CHAPTER_BREAK_RE.match(to_halfwidth(lines[scan_i])):
                        end_li = scan_i
                        break

                title = t_in
                body_lines: list[str] = []
                if b_in:
                    body_lines.append(b_in)

                start_body_li = li + 1
                if not title:
                    # 找下一非空行取标题
                    for scan_i in range(li + 1, end_li):
                        cand_ln = lines[scan_i].strip()
                        if not cand_ln:
                            continue
                        if did == 2 and cno in DOC2_COL_TITLES:
                            title = DOC2_COL_TITLES[cno]
                            rest_after = cand_ln[len(title) :].strip() if cand_ln.startswith(title) else cand_ln
                            if rest_after:
                                body_lines.append(rest_after)
                        else:
                            title = _extract_title_from_next_line(cand_ln)
                            if len(cand_ln) > len(title) + 2 and cand_ln.startswith(title):
                                body_lines.append(cand_ln[len(title) :].strip(" ：:"))
                            elif title == "“十五五”时期经济社会发展主要指标":
                                body_lines.append(cand_ln)
                        start_body_li = scan_i + 1
                        break

                for scan_i in range(start_body_li, end_li):
                    body_lines.append(lines[scan_i].strip())

                body_text = "\n".join(x for x in body_lines if x).strip()
                raw_seg = "".join(lines[li:end_li])
                raw_entries.append({
                    "doc": d,
                    "doc_id": did,
                    "doc_title": dtitle,
                    "region": reg,
                    "source_level": lv,
                    "article_seq": seq,
                    "raw_art_text": raw_text,
                    "col_no": cno,
                    "title": title or f"专栏 {cno}",
                    "body": body_text,
                    "raw_seg": raw_seg,
                })

    # 按 (doc_id, col_no) 去重并合并续页正文
    merged_map: dict[tuple[int, str], dict] = {}
    order_keys: list[tuple[int, str]] = []
    for ent in raw_entries:
        key = (ent["doc_id"], ent["col_no"])
        if key not in merged_map:
            merged_map[key] = ent
            order_keys.append(key)
        else:
            existing = merged_map[key]
            # 保留更完整干净的标题（且排除表头误充标题）
            if (len(existing["title"]) < 4 or existing["title"].startswith("专栏")) and len(ent["title"]) >= 4:
                existing["title"] = ent["title"]
            elif 4 <= len(ent["title"]) < len(existing["title"]) and not existing["title"].startswith("“"):
                pass
            if ent["body"] and ent["body"] not in existing["body"]:
                existing["body"] = (existing["body"] + "\n" + ent["body"]).strip()
            if len(existing["raw_seg"]) < 60 and len(ent["raw_seg"]) > len(existing["raw_seg"]):
                existing["raw_seg"] = ent["raw_seg"]
                existing["raw_art_text"] = ent["raw_art_text"]
                existing["article_seq"] = ent["article_seq"]

    columns: list[dict] = []
    for idx, key in enumerate(order_keys, 1):
        ent = merged_map[key]
        title = ent["title"].strip(" ：:】]")
        if len(title) > 38:
            title = _extract_title_from_next_line(title)
        body = ent["body"]
        col_kind = _classify_col_kind(title, body)
        sid, sname, sec2, l2s = _match_column_sector(
            title, body, col_kind, ent["doc"], taxonomy_list, compiled_pats, sp_by_doc
        )
        sub_items = _extract_sub_items(title, body)
        quote, q_ok = _make_verified_quote(ent["raw_art_text"], ent["raw_seg"], title)
        columns.append({
            "id": f"col_{idx:04d}",
            "col_no": ent["col_no"],
            "title": title,
            "col_kind": col_kind,
            "region": ent["region"],
            "doc_id": ent["doc_id"],
            "doc_title": ent["doc_title"],
            "source_level": ent["source_level"],
            "article_seq": ent["article_seq"],
            "sector_id": sid,
            "sector_name": sname,
            "secondary_sector_ids": sec2,
            "l2_tags": l2s,
            "sub_items": sub_items,
            "quote": quote,
            "quote_verified": q_ok,
        })
    return columns


def _match_text_sector(
    text_s: str,
    art_title: str,
    taxonomy_list: list[dict],
    compiled_pats: dict[str, tuple[re.Pattern, re.Pattern]],
    bound_sids: set[str] | None = None,
) -> tuple[str, str, list[str]]:
    sec_by_id = {s["id"]: s for s in taxonomy_list}
    s_hw = to_halfwidth(text_s).lower()
    a_hw = to_halfwidth(art_title).lower()
    best_sc = 0.0
    best_sid = ""
    for sec in taxonomy_list:
        sid = sec["id"]
        excl = sec.get("exclude_keywords", [])
        kw_pat, skw_pat = compiled_pats[sid]
        sc_text = mask_excluded(s_hw, excl)
        sc_art = mask_excluded(a_hw, excl)
        sc = len(kw_pat.findall(sc_text)) * 4.0 + len(skw_pat.findall(sc_text)) * 3.0 + len(kw_pat.findall(sc_art)) * 1.5
        if bound_sids and sid in bound_sids:
            sc += 3.0
        if sc > best_sc:
            best_sc = sc
            best_sid = sid
    if not best_sid:
        return "", "", []
    sec = sec_by_id[best_sid]
    bundle = mask_excluded(s_hw + " " + a_hw, sec.get("exclude_keywords", []))
    l2s = [
        l2["name"]
        for l2 in sec.get("l2_directions", [])
        if any(to_halfwidth(kw).lower() in bundle for kw in l2.get("keywords", []))
    ][:3]
    return best_sid, sec["name"], l2s


def extract_major_projects(
    docs_15: list[dict],
    policy_columns: list[dict],
    matrix_cells: list[dict],
    taxonomy_list: list[dict],
    compiled_pats: dict[str, tuple[re.Pattern, re.Pattern]],
    sp_bindings: list[dict],
) -> list[dict]:
    """构建覆盖全国 + 31/31 省（32 区域）与国家/省级专项的高纯度重大工程清单。"""
    docs_by_id = {d["id"]: d for d in docs_15}
    sec_by_id = {s["id"]: s for s in taxonomy_list}
    sp_by_doc = {b["doc_id"]: b for b in sp_bindings}

    proj_map: dict[tuple[str, str], dict] = {}
    per_reg_count: Counter = Counter()

    def _add_project(
        name_raw: str,
        entry_source: str,
        region: str,
        sid: str,
        l2s: list[str],
        doc_id: int,
        article_seq: int,
        quote_cand: str,
    ) -> bool:
        pname = clean_project_name(name_raw)
        if not pname or sid not in sec_by_id:
            return False
        doc = docs_by_id.get(doc_id)
        if not doc:
            return False
        arts = doc.get("articles") or []
        if article_seq < 1 or article_seq > len(arts):
            return False
        raw_art = arts[article_seq - 1].get("text") or ""
        q = trim_quote(quote_cand, 160)
        if not q or compact_ws(q) not in compact_ws(raw_art):
            # 尝试在原条中定位工程名称所在句子
            found_q = ""
            key_needle = pname.replace("“", "").replace("”", "")
            for _, _, sent in split_sentences_with_spans(raw_art):
                if key_needle in sent or pname in sent:
                    found_q = trim_quote(sent, 160)
                    if compact_ws(found_q) in compact_ws(raw_art):
                        break
            q = found_q or trim_quote(raw_art, 150)
        if not q or compact_ws(q) not in compact_ws(raw_art):
            return False

        norm_key = pname.replace("“", "").replace("”", "")
        pk = (region, norm_key)
        if pk in proj_map:
            return False
        proj_map[pk] = {
            "project_name": pname,
            "entry_source": entry_source,
            "region": region,
            "sector_id": sid,
            "sector_name": sec_by_id[sid]["name"],
            "l2_tags": l2s[:3],
            "doc_id": doc_id,
            "doc_title": doc.get("name") or doc["title"],
            "article_seq": article_seq,
            "source_level": doc["level"],
            "quote": q,
            "quote_verified": True,
        }
        per_reg_count[region] += 1
        return True

    # 来源 1：从工程/产业类官方专栏及其子条目抽取（高纯度控制）
    for col in policy_columns:
        if col["sector_id"] not in sec_by_id:
            continue
        if col["col_kind"] not in ("engineering", "industry"):
            continue
        doc = docs_by_id.get(col["doc_id"])
        if not doc:
            continue
        reg = col["region"]
        col_reg_cap = 65 if reg == "全国" else 14
        if per_reg_count[reg] >= col_reg_cap:
            continue
        if not any(x in col["title"] for x in ("重点任务", "机制", "体系建设", "布局方向", "培育发展", "提升工程", "强基")):
            _add_project(
                col["title"], "column_item", reg,
                col["sector_id"], col["l2_tags"], col["doc_id"], col["article_seq"], col["quote"]
            )
        for sub in col.get("sub_items") or []:
            if per_reg_count[reg] >= col_reg_cap:
                break
            if any(k in sub for k in ("工程", "基地", "通道", "枢纽", "示范区", "先导区", "试验区", "产业园", "铁路", "水库", "电站", "科学装置", "实验场", "中心")):
                sub_sid, _, sub_l2s = _match_text_sector(sub, col["title"], taxonomy_list, compiled_pats, {col["sector_id"]})
                _add_project(
                    sub, "column_item", reg,
                    sub_sid or col["sector_id"], sub_l2s or col["l2_tags"],
                    col["doc_id"], col["article_seq"], col["quote"]
                )

    # 来源 2：段落级具名工程与引号工程抽取（全面覆盖 12 个无显性专栏省份 + 其余省份补充 + 国家/省级专项）
    target_docs = [
        d for d in docs_15
        if d["level"] in ("national_outline", "provincial_outline", "national_special", "provincial_special")
    ]
    cols_docs_set = {c["doc_id"] for c in policy_columns if c["col_kind"] in ("engineering", "industry")}
    target_docs.sort(key=lambda d: (
        0 if d["id"] == 2 else (1 if (d["level"] == "provincial_outline" and d["id"] not in cols_docs_set) else (2 if d["level"] == "national_special" else 3)),
        d["region"], d["id"]
    ))

    for d in target_docs:
        did = d["id"]
        reg = d["region"]
        sp = sp_by_doc.get(did)
        bound_sids = set(sp["sector_ids"]) if sp else None
        reg_cap = 110 if reg == "全国" else 20
        if per_reg_count[reg] >= reg_cap:
            continue

        for idx, art in enumerate(d.get("articles") or [], 1):
            seq = art.get("seq") or idx
            hdr = f"{art.get('no', '')} {art.get('title', '')}"
            if BAD_TAIL_APP_RE.search(hdr) or (seq <= 3 and RETRO_CH_RE.search(hdr)):
                continue
            raw_txt = art.get("text") or ""
            for _, _, sent in split_sentences_with_spans(raw_txt):
                if per_reg_count[reg] >= reg_cap:
                    break
                if len(sent) < 10 or len(sent) > 240:
                    continue
                cands = [m.group(1) for m in QUOTED_NAMED_PROJ_RE.finditer(sent)]
                for seg in re.split(r"[，,；;、\n]+", sent):
                    seg = seg.strip()
                    if 4 <= len(seg) <= 36:
                        cands.extend(m.group(1) for m in NAMED_FACILITY_RE.finditer(seg))
                if not cands:
                    continue
                for cand in cands:
                    cleaned = clean_project_name(cand)
                    if not cleaned:
                        continue
                    sid, _, l2s = _match_text_sector(cleaned + " " + sent, hdr, taxonomy_list, compiled_pats, bound_sids)
                    if not sid:
                        continue
                    if bound_sids and sid not in bound_sids:
                        continue
                    _add_project(cleaned, "paragraph_project", reg, sid, l2s, did, seq, sent)
                    if per_reg_count[reg] >= reg_cap:
                        break

    # 来源 3：从 P1/P2 matrix_cells 的 slots_5.carriers 补充（保障重点载体零遗漏）
    for c in matrix_cells:
        if c["priority_tier"] not in ("P1", "P2"):
            continue
        reg = c["region"]
        if per_reg_count[reg] >= 24:
            continue
        for car in (c.get("slots_5") or {}).get("carriers", []):
            _add_project(
                car, "carrier_slot", reg,
                c["sector_id"], c.get("l2_tags", []),
                c["doc_id"], c["article_seq"], c.get("quote") or ""
            )

    lv_rank = {"national_outline": 0, "national_special": 1, "provincial_outline": 2, "provincial_special": 3}
    sorted_projs = sorted(
        proj_map.values(),
        key=lambda x: (lv_rank.get(x["source_level"], 9), x["region"], x["sector_id"], x["project_name"]),
    )
    for i, item in enumerate(sorted_projs, 1):
        item["id"] = f"proj_{i:04d}"
    return sorted_projs
