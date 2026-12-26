"""32 区中文↔两位码归一化、期次/级别/行业简称扩展与中文数字条号辅助（纯标准库）。"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

# 32 国内行政区 + GLOBAL 官方代码、简称、全称与俗称映射（对齐 ISO 3166-2:CN 与 macro.json）
REGION_DEFINITIONS: List[Tuple[str, str, str, Tuple[str, ...]]] = [
    ("CN", "全国", "national", ("全国", "国家", "中央", "中国", "国家层面", "cn", "china")),
    ("BJ", "北京", "provincial", ("北京", "北京市", "京", "bj")),
    ("TJ", "天津", "provincial", ("天津", "天津市", "津", "tj")),
    ("HE", "河北", "provincial", ("河北", "河北省", "冀", "he")),
    ("SX", "山西", "provincial", ("山西", "山西省", "晋", "sx")),
    ("NM", "内蒙古", "provincial", ("内蒙古", "内蒙古自治区", "内蒙", "蒙", "nm")),
    ("LN", "辽宁", "provincial", ("辽宁", "辽宁省", "辽", "ln")),
    ("JL", "吉林", "provincial", ("吉林", "吉林省", "吉", "jl")),
    ("HL", "黑龙江", "provincial", ("黑龙江", "黑龙江省", "黑", "hl")),
    ("SH", "上海", "provincial", ("上海", "上海市", "沪", "sh")),
    ("JS", "江苏", "provincial", ("江苏", "江苏省", "苏", "js")),
    ("ZJ", "浙江", "provincial", ("浙江", "浙江省", "浙", "zj")),
    ("AH", "安徽", "provincial", ("安徽", "安徽省", "皖", "ah")),
    ("FJ", "福建", "provincial", ("福建", "福建省", "闽", "fj")),
    ("JX", "江西", "provincial", ("江西", "江西省", "赣", "jx")),
    ("SD", "山东", "provincial", ("山东", "山东省", "鲁", "sd")),
    ("HA", "河南", "provincial", ("河南", "河南省", "豫", "ha")),
    ("HB", "湖北", "provincial", ("湖北", "湖北省", "鄂", "hb")),
    ("HN", "湖南", "provincial", ("湖南", "湖南省", "湘", "hn")),
    ("GD", "广东", "provincial", ("广东", "广东省", "粤", "gd")),
    ("GX", "广西", "provincial", ("广西", "广西壮族自治区", "桂", "gx")),
    ("HI", "海南", "provincial", ("海南", "海南省", "琼", "hi")),
    ("CQ", "重庆", "provincial", ("重庆", "重庆市", "渝", "cq")),
    ("SC", "四川", "provincial", ("四川", "四川省", "川", "蜀", "sc")),
    ("GZ", "贵州", "provincial", ("贵州", "贵州省", "贵", "黔", "gz")),
    ("YN", "云南", "provincial", ("云南", "云南省", "云", "滇", "yn")),
    ("XZ", "西藏", "provincial", ("西藏", "西藏自治区", "藏", "xz")),
    ("SN", "陕西", "provincial", ("陕西", "陕西省", "陕", "秦", "sn")),
    ("GS", "甘肃", "provincial", ("甘肃", "甘肃省", "甘", "陇", "gs")),
    ("QH", "青海", "provincial", ("青海", "青海省", "青", "qh")),
    ("NX", "宁夏", "provincial", ("宁夏", "宁夏回族自治区", "宁", "nx")),
    ("XJ", "新疆", "provincial", ("新疆", "新疆维吾尔自治区", "新", "xj")),
    ("GLOBAL", "全球", "global", ("全球", "国际", "海外", "美联储", "global", "intl")),
]

CODE_TO_ZH: Dict[str, str] = {code: zh for code, zh, _, _ in REGION_DEFINITIONS}
ZH_TO_CODE: Dict[str, str] = {zh: code for code, zh, _, _ in REGION_DEFINITIONS}
REGION_LEVEL: Dict[str, str] = {code: lvl for code, _, lvl, _ in REGION_DEFINITIONS}

_REGION_ALIAS_MAP: Dict[str, str] = {}
for _code, _zh, _, _aliases in REGION_DEFINITIONS:
    _REGION_ALIAS_MAP[_code.lower()] = _code
    _REGION_ALIAS_MAP[_zh.lower()] = _code
    for _a in _aliases:
        _REGION_ALIAS_MAP[_a.lower()] = _code

# 五年期次归一化
CYCLE_ALIASES: Dict[str, str] = {
    "1st": "1st", "一五": "1st", "第一个五年计划": "1st", "1": "1st",
    "2nd": "2nd", "二五": "2nd", "第二个五年计划": "2nd", "2": "2nd",
    "3rd": "3rd", "三五": "3rd", "第三个五年计划": "3rd", "3": "3rd",
    "4th": "4th", "四五": "4th", "第四个五年计划": "4th", "4": "4th",
    "5th": "5th", "五五": "5th", "第五个五年计划": "5th", "5": "5th",
    "6th": "6th", "六五": "6th", "第六个五年计划": "6th", "6": "6th",
    "7th": "7th", "七五": "7th", "第七个五年计划": "7th", "7": "7th",
    "8th": "8th", "八五": "8th", "第八个五年计划": "8th", "8": "8th",
    "9th": "9th", "九五": "9th", "第九个五年计划": "9th", "9": "9th",
    "10th": "10th", "十五": "10th", "第十个五年计划": "10th", "10": "10th",
    "11th": "11th", "十一五": "11th", "第十一个五年规划": "11th", "11": "11th",
    "12th": "12th", "十二五": "12th", "第十二个五年规划": "12th", "12": "12th",
    "13th": "13th", "十三五": "13th", "第十三个五年规划": "13th", "13": "13th",
    "14th": "14th", "十四五": "14th", "第十四个五年规划": "14th", "14": "14th",
    "15th": "15th", "十五五": "15th", "第十五个五年规划": "15th", "15": "15th",
}

# 规划层级归一化
LEVEL_ALIASES: Dict[str, str] = {
    "central_advice": "central_advice",
    "中央建议": "central_advice",
    "中建": "central_advice",
    "national_outline": "national_outline",
    "国家纲要": "national_outline",
    "国纲": "national_outline",
    "国家总纲": "national_outline",
    "national_special": "national_special",
    "国家专项": "national_special",
    "国专": "national_special",
    "国家级专项": "national_special",
    "provincial_advice": "provincial_advice",
    "省级建议": "provincial_advice",
    "省建": "provincial_advice",
    "地方建议": "provincial_advice",
    "provincial_outline": "provincial_outline",
    "省级纲要": "provincial_outline",
    "省纲": "provincial_outline",
    "地方纲要": "provincial_outline",
    "provincial_special": "provincial_special",
    "省级专项": "provincial_special",
    "省专": "provincial_special",
    "地方专项": "provincial_special",
}

# 18 L1 重点行业别名 → sector_id
SECTOR_ALIASES: Dict[str, str] = {
    "basic_materials": "basic_materials",
    "l1-01": "basic_materials",
    "基础材料": "basic_materials",
    "战略材料": "basic_materials",
    "新材料": "basic_materials",
    "化工": "basic_materials",
    "钢铁": "basic_materials",
    "有色": "basic_materials",
    "石化": "basic_materials",
    "high_end_equip": "high_end_equip",
    "l1-02": "high_end_equip",
    "高端装备": "high_end_equip",
    "工业母机": "high_end_equip",
    "装备制造": "high_end_equip",
    "安全应急": "high_end_equip",
    "light_food_consumer": "light_food_consumer",
    "l1-03": "light_food_consumer",
    "轻工": "light_food_consumer",
    "纺织": "light_food_consumer",
    "食品": "light_food_consumer",
    "消费品": "light_food_consumer",
    "ic_electronics": "ic_electronics",
    "l1-04": "ic_electronics",
    "集成电路": "ic_electronics",
    "芯片": "ic_electronics",
    "半导体": "ic_electronics",
    "电子信息": "ic_electronics",
    "新型显示": "ic_electronics",
    "光电子": "ic_electronics",
    "nev_robotics": "nev_robotics",
    "l1-05": "nev_robotics",
    "新能源汽车": "nev_robotics",
    "新能源车": "nev_robotics",
    "智能网联": "nev_robotics",
    "机器人": "nev_robotics",
    "人形机器人": "nev_robotics",
    "具身智能": "nev_robotics",
    "汽车": "nev_robotics",
    "aerospace_lowalt": "aerospace_lowalt",
    "l1-06": "aerospace_lowalt",
    "航空航天": "aerospace_lowalt",
    "低空经济": "aerospace_lowalt",
    "低空": "aerospace_lowalt",
    "商业航天": "aerospace_lowalt",
    "大飞机": "aerospace_lowalt",
    "无人机": "aerospace_lowalt",
    "卫星互联网": "aerospace_lowalt",
    "ai_compute_security": "ai_compute_security",
    "l1-07": "ai_compute_security",
    "人工智能": "ai_compute_security",
    "ai": "ai_compute_security",
    "ai+": "ai_compute_security",
    "人工智能+": "ai_compute_security",
    "算力": "ai_compute_security",
    "算力网络": "ai_compute_security",
    "大模型": "ai_compute_security",
    "数据要素": "ai_compute_security",
    "网络安全": "ai_compute_security",
    "软件": "ai_compute_security",
    "biomed_health": "biomed_health",
    "l1-08": "biomed_health",
    "生物医药": "biomed_health",
    "医药": "biomed_health",
    "生命健康": "biomed_health",
    "生物制造": "biomed_health",
    "创新药": "biomed_health",
    "医疗器械": "biomed_health",
    "合成生物": "biomed_health",
    "frontier_future": "frontier_future",
    "l1-09": "frontier_future",
    "未来产业": "frontier_future",
    "前沿科技": "frontier_future",
    "量子": "frontier_future",
    "量子科技": "frontier_future",
    "脑机接口": "frontier_future",
    "可控核聚变": "frontier_future",
    "核聚变": "frontier_future",
    "6g": "frontier_future",
    "modern_energy": "modern_energy",
    "l1-10": "modern_energy",
    "现代能源": "modern_energy",
    "新能源": "modern_energy",
    "电力": "modern_energy",
    "新型电力系统": "modern_energy",
    "储能": "modern_energy",
    "氢能": "modern_energy",
    "光伏": "modern_energy",
    "风电": "modern_energy",
    "核电": "modern_energy",
    "green_circular_eco": "green_circular_eco",
    "l1-11": "green_circular_eco",
    "绿色低碳": "green_circular_eco",
    "循环经济": "green_circular_eco",
    "生态环保": "green_circular_eco",
    "环保": "green_circular_eco",
    "双碳": "green_circular_eco",
    "碳中和": "green_circular_eco",
    "urban_construction_re": "urban_construction_re",
    "l1-12": "urban_construction_re",
    "城市更新": "urban_construction_re",
    "房地产": "urban_construction_re",
    "现代建造": "urban_construction_re",
    "建筑": "urban_construction_re",
    "好房子": "urban_construction_re",
    "transport_logistics": "transport_logistics",
    "l1-13": "transport_logistics",
    "交通": "transport_logistics",
    "物流": "transport_logistics",
    "现代物流": "transport_logistics",
    "航运": "transport_logistics",
    "港口": "transport_logistics",
    "铁路": "transport_logistics",
    "finance_prof_services": "finance_prof_services",
    "l1-14": "finance_prof_services",
    "金融": "finance_prof_services",
    "现代金融": "finance_prof_services",
    "科技金融": "finance_prof_services",
    "专业服务": "finance_prof_services",
    "marine_econ": "marine_econ",
    "l1-15": "marine_econ",
    "海洋经济": "marine_econ",
    "海洋": "marine_econ",
    "深海": "marine_econ",
    "涉海": "marine_econ",
    "commerce_life_services": "commerce_life_services",
    "l1-16": "commerce_life_services",
    "商贸": "commerce_life_services",
    "商贸流通": "commerce_life_services",
    "生活服务": "commerce_life_services",
    "消费": "commerce_life_services",
    "零售": "commerce_life_services",
    "电商": "commerce_life_services",
    "culture_tourism_silver": "culture_tourism_silver",
    "l1-17": "culture_tourism_silver",
    "文旅": "culture_tourism_silver",
    "文化旅游": "culture_tourism_silver",
    "旅游": "culture_tourism_silver",
    "体育": "culture_tourism_silver",
    "银发经济": "culture_tourism_silver",
    "银发": "culture_tourism_silver",
    "康养": "culture_tourism_silver",
    "modern_agri_forestry": "modern_agri_forestry",
    "l1-18": "modern_agri_forestry",
    "现代农业": "modern_agri_forestry",
    "农业": "modern_agri_forestry",
    "农林牧渔": "modern_agri_forestry",
    "乡村振兴": "modern_agri_forestry",
    "粮食": "modern_agri_forestry",
    "种业": "modern_agri_forestry",
}

# 政策高频简称与同义检索词典
SEARCH_SYNONYMS: Dict[str, List[str]] = {
    "两重": ["国家重大战略", "重点领域安全能力", "“两重”"],
    "两新": ["大规模设备更新", "消费品以旧换新", "“两新”"],
    "ai+": ["人工智能+", "人工智能赋能", "“人工智能+”"],
    "人工智能+": ["人工智能+", "人工智能赋能", "大模型"],
    "新质生产力": ["新质生产力", "未来产业", "战略性新兴产业"],
    "低空": ["低空经济", "通用航空", "无人机"],
    "低空经济": ["低空经济", "通用航空", "低空空域"],
    "具身智能": ["具身智能", "人形机器人", "智能机器人"],
    "人形机器人": ["人形机器人", "具身智能", "智能机器人"],
    "统一大市场": ["全国统一大市场", "破除地方保护", "要素市场化"],
    "反内卷": ["“内卷式”竞争", "综合整治", "公平竞争"],
    "双碳": ["碳达峰", "碳中和", "绿色低碳"],
    "算电协同": ["算电协同", "算力", "绿色电力", "东数西算"],
    "商业航天": ["商业航天", "卫星互联网", "可重复使用"],
    "生物制造": ["生物制造", "合成生物"],
    "银发": ["银发经济", "养老服务", "智慧养老"],
    "银发经济": ["银发经济", "养老服务", "康养"],
    "海洋经济": ["海洋经济", "深海", "海洋强省"],
    "城市更新": ["城市更新", "城中村改造", "好房子"],
    "量子": ["量子科技", "量子计算", "量子通信"],
    "核聚变": ["核聚变", "聚变能", "可控核聚变"],
    "脑机接口": ["脑机接口", "神经技术"],
    "芯片": ["集成电路", "半导体", "先进制程"],
    "半导体": ["集成电路", "半导体", "芯片"],
    "氢能": ["氢能", "绿氢", "燃料电池"],
    "储能": ["新型储能", "抽水蓄能", "储能"],
    "超长期特别国债": ["超长期特别国债", "特别国债"],
    "四中全会": ["二十届四中全会", "四中全会", "十五五规划的建议"],
    "五经普": ["第五次全国经济普查", "五经普"],
}

# 中文数字 ↔ 阿拉伯数字映射（1~9999）
_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}
_REV_CN_DIGITS = "零一二三四五六七八九"
_ARTICLE_SEQ_RE = re.compile(r"^第?\s*[（(]?([零〇一二两三四五六七八九十百千\d]+)[）)]?\s*(章|节|篇|条|部分|项|款)?$")


def _dedupe_keep_order(items: List[str], cap: int = 6) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in items:
        v = str(item or "").strip()
        if not v:
            continue
        k = v.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(v)
        if len(out) >= cap:
            break
    return out


def normalize_region(raw: str | None) -> Optional[str]:
    """将省名/简称/全称/两位码统一归一化为标准两位码（CN / GD / ... / GLOBAL）。"""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    low = s.lower()
    if low in _REGION_ALIAS_MAP:
        return _REGION_ALIAS_MAP[low]
    # 去掉常见后缀再试
    stripped = re.sub(r"(维吾尔自治区|壮族自治区|回族自治区|自治区|特别行政区|省|市)$", "", s)
    if stripped.lower() in _REGION_ALIAS_MAP:
        return _REGION_ALIAS_MAP[stripped.lower()]
    return None


def region_code_to_zh(code: str | None) -> str:
    """将标准两位码转换为中文简称；未识别时原样返回。"""
    if not code:
        return ""
    norm = normalize_region(code)
    if norm and norm in CODE_TO_ZH:
        return CODE_TO_ZH[norm]
    return str(code)


def normalize_cycle(raw: str | None) -> Optional[str]:
    """将期次中文或数字（十五五 / 15th / 15）归一化为标准期次 id（如 15th）。"""
    if not raw:
        return None
    s = str(raw).strip().lower()
    s = re.sub(r"规划纲要|规划建议|规划|计划|时期", "", s)
    return CYCLE_ALIASES.get(s)


def normalize_level(raw: str | None) -> Optional[str]:
    """将规划层级中英文归一化为 6 级标准 id。"""
    if not raw:
        return None
    s = str(raw).strip().lower()
    return LEVEL_ALIASES.get(s)


def normalize_sector(raw: str | None) -> Optional[str]:
    """将 18 L1 行业别名/代码/slug 归一化为标准 sector_id。"""
    if not raw:
        return None
    s = str(raw).strip().lower()
    if s in SECTOR_ALIASES:
        return SECTOR_ALIASES[s]
    # 子串弱匹配（优先最长别名）
    for alias in sorted(SECTOR_ALIASES.keys(), key=len, reverse=True):
        if len(alias) >= 2 and alias in s:
            return SECTOR_ALIASES[alias]
    return None


def chinese_to_int(text: str) -> Optional[int]:
    """将中文数字（如 三十四 / 一百零二）或纯阿拉伯数字字符串转换为整数。"""
    s = str(text or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)

    total = 0
    current = 0
    for ch in s:
        if ch in _CN_DIGITS:
            current = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            if current == 0:
                current = 1
            total += current * unit
            current = 0
        else:
            return None
    return total + current


def int_to_chinese(num: int) -> str:
    """将 0~9999 的非负整数转换为常用中文数字。"""
    if num < 0 or num >= 10000:
        return str(num)
    if num < 10:
        return _REV_CN_DIGITS[num]
    if num == 10:
        return "十"
    if num < 20:
        return "十" + _REV_CN_DIGITS[num % 10]

    parts: List[str] = []
    thousands = num // 1000
    hundreds = (num % 1000) // 100
    tens = (num % 100) // 10
    ones = num % 10

    if thousands:
        parts.append(_REV_CN_DIGITS[thousands] + "千")
    if hundreds:
        parts.append(_REV_CN_DIGITS[hundreds] + "百")
    elif parts and (tens or ones):
        parts.append("零")
    if tens:
        if parts and tens == 1:
            parts.append("一十")
        else:
            parts.append(_REV_CN_DIGITS[tens] + "十")
    elif hundreds and ones:
        parts.append("零")
    if ones:
        parts.append(_REV_CN_DIGITS[ones])
    return "".join(parts)


def parse_article_seq(raw: int | str) -> Optional[int]:
    """将章条号输入（如 12 / '第十二章' / '（5）' / '第5条'）解析为正整数。"""
    if isinstance(raw, int):
        return raw if raw > 0 else None
    s = str(raw or "").strip()
    if not s:
        return None
    if s.isdigit():
        val = int(s)
        return val if val > 0 else None
    m = _ARTICLE_SEQ_RE.match(s)
    if m:
        val = chinese_to_int(m.group(1))
        return val if val and val > 0 else None
    return None


def normalize_query_tokens(query: str) -> List[List[str]]:
    """将用户检索词拆分为 AND 词组，并为每个词扩展政策高频简称变体。"""
    raw_tokens = [t.strip() for t in re.split(r"\s+", str(query or "").strip()) if t.strip()]
    groups: List[List[str]] = []
    for tok in raw_tokens:
        variants: List[str] = [tok]
        low = tok.lower()
        if low in SEARCH_SYNONYMS:
            variants.extend(SEARCH_SYNONYMS[low])
        groups.append(_dedupe_keep_order(variants, cap=6))
    return groups
