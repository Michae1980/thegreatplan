#!/usr/bin/env python3
"""批量抓取 25 省区市「十五五」规划建议官方全文到 data/raw/。"""
from __future__ import annotations

import json
import re
import ssl
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

# 25 个缺失省区市的候选官方 URL 列表（按权威度降序）
TARGETS: list[dict] = [
    {
        "abbr": "tj", "region": "天津",
        "urls": ["https://www.tj.gov.cn/sy/tjxw/202511/t20251128_7187091.html"],
        "source_name": "天津市人民政府门户网站",
        "release_date": "2025-11-28",
    },
    {
        "abbr": "he", "region": "河北",
        "urls": ["http://he.people.com.cn/n2/2025/1124/c192235-41420659.html"],
        "source_name": "人民网河北频道（来源：河北日报）",
        "release_date": "2025-11-24",
    },
    {
        "abbr": "sx", "region": "山西",
        "urls": [
            "https://www.shanxi.gov.cn/zcwjk/swwj/202512/t20251205_10007765.shtml",
            "http://www.shanxi.gov.cn/zcwjk/swwj/202512/t20251205_10007765.shtml",
            "http://www--shanxi--gov--cn-7af080a023.zipv6.gxzf.gov.cn/zcwjk/swwj/202512/t20251205_10007765.shtml",
        ],
        "source_name": "山西省人民政府门户网站",
        "release_date": "2025-12-05",
    },
    {
        "abbr": "nm", "region": "内蒙古",
        "urls": [
            "https://www.xlgl.gov.cn/xlgl/zx/qnyw/2025112410414467431/index.html",
            "http://nm.people.com.cn/n2/2025/1124/c196689-41420505.html",
        ],
        "source_name": "锡林郭勒盟行政公署网（来源：内蒙古日报）",
        "release_date": "2025-11-24",
    },
    {
        "abbr": "ln", "region": "辽宁",
        "urls": ["https://www.ln.gov.cn/web/ywdt/jrln/wzxx2018/2025120108454219962/index.shtml"],
        "source_name": "辽宁省人民政府门户网站",
        "release_date": "2025-12-01",
    },
    {
        "abbr": "jl", "region": "吉林",
        "urls": ["http://www.jl.gov.cn/szfzt/zcfg/swygwj/202512/t20251211_3517495.html"],
        "source_name": "吉林省人民政府门户网站",
        "release_date": "2025-12-11",
    },
    {
        "abbr": "hlj", "region": "黑龙江",
        "urls": ["https://www.hlj.gov.cn/hlj/c107856/202511/c00_31891379.shtml"],
        "source_name": "黑龙江省人民政府门户网站（来源：黑龙江日报）",
        "release_date": "2025-11-24",
    },
    {
        "abbr": "ah", "region": "安徽",
        "urls": ["http://www.ahjgbzw.gov.cn/content/detail/694487107f8b9acf198b4567.html"],
        "source_name": "安徽机构编制网（来源：安徽日报）",
        "release_date": "2025-12-19",
    },
    {
        "abbr": "fj", "region": "福建",
        "urls": ["http://www.fjjgdj.gov.cn/djyw/szyw/202511/t20251128_7039921.htm"],
        "source_name": "福建机关党建网（来源：福建日报）",
        "release_date": "2025-11-28",
    },
    {
        "abbr": "jx", "region": "江西",
        "urls": [
            "http://jx.people.com.cn/n2/2025/1215/c186330-41442241.html",
            "https://www.xunwu.gov.cn/xwxxxgk/gzybxwfj511/202512/988f978638294c2c9f7f3c010caf57b0.shtml",
        ],
        "source_name": "人民网江西频道（来源：江西日报）",
        "release_date": "2025-12-15",
    },
    {
        "abbr": "ha", "region": "河南",
        "urls": ["https://mail.hendzj.gov.cn/sitesources/hnsdzj/page_pc/ztlm/xxxcgcddesdjs/ywdt/article346b85f11fb04cd29061b9768c122af9.html"],
        "source_name": "河南省地震局官网（转载河南日报全文）",
        "release_date": "2025-12-08",
    },
    {
        "abbr": "hb", "region": "湖北",
        "urls": [
            "https://hubei.gov.cn/zwgk/hbyw/hbywqb/202512/t20251205_5827192.shtml",
            "http://www.hubei.gov.cn/zwgk/hbyw/hbywqb/202512/t20251205_5827192.shtml",
        ],
        "source_name": "湖北省人民政府门户网站",
        "release_date": "2025-12-05",
    },
    {
        "abbr": "hn", "region": "湖南",
        "urls": ["https://www.hunan.gov.cn/hnszf/hnyw/sy/hnyw1/202512/t20251213_33869695.html"],
        "source_name": "湖南省人民政府门户网站",
        "release_date": "2025-12-13",
    },
    {
        "abbr": "gx", "region": "广西",
        "urls": ["http://www.gxnews.com.cn/staticpages/20251207/newgx6934bf7b-21879725.shtml"],
        "source_name": "广西新闻网（来源：广西日报）",
        "release_date": "2025-12-07",
    },
    {
        "abbr": "hi", "region": "海南",
        "urls": [
            "http://hi.people.com.cn/n2/2025/1210/c231190-41437422.html",
            "https://xinwen.bjd.com.cn/content/s6938bc39e4b0377c883a6ab9.html",
        ],
        "source_name": "人民网海南频道（来源：海南日报）",
        "release_date": "2025-12-10",
    },
    {
        "abbr": "cq", "region": "重庆",
        "urls": ["https://www.12371.gov.cn/web/article/web/content_1451619865954177024.html"],
        "source_name": "七一网·中共重庆市委党建门户（来源：重庆日报）",
        "release_date": "2025-12-08",
    },
    {
        "abbr": "sc", "region": "四川",
        "urls": [
            "http://sc.people.com.cn/n2/2025/1210/c352280-41437512.html",
            "http://www.jingyan.gov.cn/jyx/gggs/202512/9204677ee2d14345bce08b4e5031632f/files/23d3a5db92aa498c8766b47078d1aebc.pdf",
        ],
        "source_name": "人民网四川频道（来源：四川日报）",
        "release_date": "2025-12-10",
    },
    {
        "abbr": "gz", "region": "贵州",
        "urls": ["https://www.chinanews.com.cn/txy/2025/12-01/10524571.shtml"],
        "source_name": "中国新闻网（来源：贵州日报）",
        "release_date": "2025-12-01",
    },
    {
        "abbr": "yn", "region": "云南",
        "urls": [
            "https://www.ynrd.gov.cn/html/2025/szyw2025_1229/4043906.html?show=2025new",
            "http://yn.people.com.cn/n2/2025/1229/c378439-41456901.html",
        ],
        "source_name": "云南人大网（来源：云南日报）",
        "release_date": "2025-12-29",
    },
    {
        "abbr": "xz", "region": "西藏",
        "urls": ["https://xinwen.bjd.com.cn/content/s693cd671e4b0377c883a9461.html"],
        "source_name": "北京日报客户端（转载西藏发布全文）",
        "release_date": "2025-12-13",
    },
    {
        "abbr": "gs", "region": "甘肃",
        "urls": ["http://www.gansu.gov.cn/gsszf/gsyw/202512/174262681.shtml"],
        "source_name": "甘肃省人民政府门户网站（来源：甘肃日报）",
        "release_date": "2025-12-29",
    },
    {
        "abbr": "qh", "region": "青海",
        "urls": [
            "http://www.qinghai.gov.cn/zwgk/system/2025/12/10/030088013.shtml",
            "http://qh.people.com.cn/n2/2025/1210/c182775-41437596.html",
        ],
        "source_name": "青海省人民政府门户网站（来源：青海日报）",
        "release_date": "2025-12-10",
    },
    {
        "abbr": "nx", "region": "宁夏",
        "urls": ["http://www.yanchijjjc.gov.cn/lzyw/202512/t20251202_1064826.html"],
        "source_name": "盐池县纪委监委网（转载宁夏日报全文）",
        "release_date": "2025-12-02",
    },
]


def fetch_url(url: str, timeout: int = 25) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
        ctype = resp.headers.get("Content-Type", "")
        return resp.read(), ctype


def decode_html(raw: bytes, ctype: str) -> str:
    encs = []
    m = re.search(r"charset=([a-zA-Z0-9_-]+)", ctype, re.I)
    if m:
        encs.append(m.group(1))
    m2 = re.search(rb'charset=["\']?([a-zA-Z0-9_-]+)', raw[:4000], re.I)
    if m2:
        encs.append(m2.group(1).decode("ascii", "ignore"))
    encs.extend(["utf-8", "gb18030", "gbk"])
    for enc in encs:
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def resolve_shaanxi() -> str | None:
    """从商洛学院研究生工作部政策文件页提取陕西十五五规划建议链接。"""
    index_url = "http://yjsc.slxy.edu.cn/zczx/zcwj.htm"
    try:
        raw, ctype = fetch_url(index_url, timeout=20)
        html_txt = decode_html(raw, ctype)
        m = re.search(r'href=["\']([^"\']+)["\'][^>]*>[^<]*中共陕西省委关于制定国民经济和社会发展第十五个五年规划的建议', html_txt)
        if m:
            return urllib.parse.urljoin(index_url, m.group(1))
    except Exception as exc:
        print(f"[WARN] resolve_shaanxi failed: {exc}")
    return None


def main() -> None:
    sn_url = resolve_shaanxi()
    targets = list(TARGETS)
    if sn_url:
        print(f"[RESOLVED] 陕西 -> {sn_url}")
        targets.append({
            "abbr": "sn", "region": "陕西",
            "urls": [sn_url],
            "source_name": "商洛学院发展规划处（转载陕西日报全文）",
            "release_date": "2025-12-08",
        })
    else:
        print("[MISS] 陕西 URL 未解析到")

    results = {}
    for t in targets:
        abbr = t["abbr"]
        region = t["region"]
        ok = False
        for url in t["urls"]:
            try:
                raw, ctype = fetch_url(url)
                if url.lower().endswith(".pdf") or "pdf" in ctype.lower():
                    out_p = RAW / f"plan15_{abbr}_advice.pdf"
                    out_p.write_bytes(raw)
                    print(f"[OK-PDF] {region} ({abbr}): {len(raw)} bytes <- {url}")
                    results[abbr] = {**t, "used_url": url, "file": out_p.name, "size": len(raw)}
                    ok = True
                    break
                txt = decode_html(raw, ctype)
                # 确认不是空白错误页或被拦截页
                if len(txt) < 8000 or ("十五五" not in txt and "第十五个五年" not in txt):
                    print(f"[SHORT] {region} ({abbr}): {len(txt)} chars <- {url}")
                    continue
                out_p = RAW / f"plan15_{abbr}_advice.html"
                out_p.write_text(txt, encoding="utf-8")
                print(f"[OK-HTML] {region} ({abbr}): {len(txt)} chars <- {url}")
                results[abbr] = {**t, "used_url": url, "file": out_p.name, "size": len(txt)}
                ok = True
                break
            except Exception as exc:
                print(f"[ERR] {region} ({abbr}) {url}: {exc}")
        if not ok:
            print(f"[FAIL] {region} ({abbr})")

    manifest_p = RAW / "provincial_advice_15_manifest.json"
    manifest_p.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nFetched {len(results)}/{len(targets)} provinces. Manifest -> {manifest_p}")


if __name__ == "__main__":
    main()
