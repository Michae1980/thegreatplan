#!/usr/bin/env python3
"""抓取 data/supplements.json 中官方一图读懂图片与政策解读/起草说明全文到本地。"""
from __future__ import annotations

import hashlib
import html as html_mod
import json
import re
import ssl
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUP_PATH = ROOT / "data" / "supplements.json"
ASSETS_DIR = ROOT / "data" / "supplements_assets"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

SKIP_IMG_RE = re.compile(
    r"(logo|banner|icon|qrcode|ewm|weixin|wx|weibo|share|print|close|arrow|btn|button|bg|header|footer|top|nav|flag|guohui|emblem|jiucuo|red\.png|blue\.png|bszs|conac|gov_icon|slh|wza|aria|search|home|back|dot|line|blank|spacer|loading|default)",
    re.I,
)

CHROME_LINE_RE = re.compile(
    r"^(首页|当前位置|您当前的位置|政务公开|政策解读|政策图解|分享到|扫一扫|打印|关闭|字号|字体|大\s*中\s*小|【\s*打印|【\s*关闭|收藏|纠错|我要纠错|返回顶部|网站地图|联系我们|关于我们|网站声明|主办单位|承办单位|版权所有|网站标识码|京ICP备|沪ICP备|粤ICP备|苏ICP备|鲁ICP备|湘ICP备|晋ICP备|辽ICP备|冀ICP备|闽ICP备|皖ICP备|鄂ICP备|川ICP备|公网安备|无障碍|适老化|登录|注册|搜索|热词|来源[:：]|发布时间[:：]|发布日期[:：]|时间[:：]|日期[:：]|浏览次数|点击率|作者[:：]|编辑[:：]|责任编辑|相关链接|相关政策|相关文件|相关文章|上一篇|下一篇|点赞|微信|微博|QQ空间|手机版|微信公众号|客户端|小程序|如果内容不能正常显示)"
)


def fetch_bytes(url: str, referer: str | None = None, timeout: int = 20) -> tuple[bytes, str]:
    hdrs = dict(HEADERS)
    if referer:
        hdrs["Referer"] = referer
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
        ctype = resp.headers.get("Content-Type", "")
        return resp.read(), ctype


def decode_html(raw: bytes, ctype: str) -> str:
    m = re.search(r"charset=([a-zA-Z0-9_-]+)", ctype, re.I)
    encs = [m.group(1)] if m else []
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


def extract_main_html(doc_html: str) -> str:
    # Remove scripts, styles, nav, header, footer, comments
    cleaned = re.sub(r"<!--.*?-->", "", doc_html, flags=re.S)
    cleaned = re.sub(r"<(script|style|noscript|iframe|svg)[^>]*>.*?</\1>", "", cleaned, flags=re.S | re.I)
    # Try common Chinese gov CMS main content containers
    container_pats = [
        r'<div[^>]+(?:id|class)=["\'][^"\']*(?:TRS_Editor|trs_editor|article-content|article_content|art_content|content_txt|zw-con|zwgk_content|xxgk_content|view-content|detail-content|detail_content|ucapcontent|pages_content|Zoom|zoom|con_txt|txt_cont|news_content|main_content|article-body|content-body|content_body|articleText|j-fontContent|content_box)[^"\']*["\'][^>]*>(.*)',
        r"<article[^>]*>(.*?)</article>",
    ]
    for pat in container_pats:
        m = re.search(pat, cleaned, flags=re.S | re.I)
        if m and len(m.group(1)) > 200:
            sub = m.group(1)
            # Cut off at obvious footer / related links / share blocks
            sub = re.split(
                r'<div[^>]+(?:id|class)=["\'][^"\']*(?:footer|bottom|related|xgwj|xglj|xgyd|share|fenxiang|page-turn|prev-next|copyright)[^"\']*["\']',
                sub,
                maxsplit=1,
                flags=re.I,
            )[0]
            return sub
    # Fallback: strip header/footer tags
    cleaned = re.sub(r"<(header|footer|nav|aside)[^>]*>.*?</\1>", "", cleaned, flags=re.S | re.I)
    return cleaned


def extract_images(main_html: str, full_html: str, base_url: str, item_id: str) -> list[str]:
    candidates = []
    for scope in (main_html, full_html):
        for m in re.finditer(r'<img[^>]+(?:src|oldsrc|data-src|data-original)=["\']([^"\']+)["\'][^>]*>', scope, re.I):
            tag = m.group(0)
            src = html_mod.unescape(m.group(1).strip())
            if not src or src.startswith("data:"):
                continue
            if SKIP_IMG_RE.search(src):
                continue
            # Check explicit tiny dimensions in tag
            mw = re.search(r'\bwidth=["\']?(\d+)', tag, re.I)
            mh = re.search(r'\bheight=["\']?(\d+)', tag, re.I)
            if mw and int(mw.group(1)) < 220:
                continue
            if mh and int(mh.group(1)) < 160:
                continue
            full_u = urllib.parse.urljoin(base_url, src)
            if full_u not in candidates:
                candidates.append(full_u)
        if candidates:
            break

    saved: list[str] = []
    for idx, img_url in enumerate(candidates[:12], 1):
        try:
            data, ctype = fetch_bytes(img_url, referer=base_url, timeout=20)
        except Exception:
            continue
        # Filter out small icons/placeholders (< 18 KB) or HTML error pages
        if len(data) < 18000:
            continue
        if data[:15].lstrip().startswith((b"<!DOCTYPE", b"<html", b"<HTML", b"<?xml")):
            continue
        ext = ".jpg"
        if data.startswith(b"\x89PNG"):
            ext = ".png"
        elif data.startswith(b"RIFF") and b"WEBP" in data[:16]:
            ext = ".webp"
        elif data.startswith(b"GIF8"):
            ext = ".gif"
        elif ".png" in img_url.lower():
            ext = ".png"
        elif ".webp" in img_url.lower():
            ext = ".webp"
        fname = f"{item_id}_{idx}{ext}"
        (ASSETS_DIR / fname).write_bytes(data)
        saved.append(f"./assets/supplements/{fname}")
    return saved


def html_to_clean_text(fragment: str) -> str:
    txt = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</h[1-6]>|</tr>", "\n", fragment, flags=re.I)
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = html_mod.unescape(txt)
    txt = txt.replace("\xa0", " ").replace("\u3000", " ").replace("\r", "")
    lines = []
    for raw_ln in txt.split("\n"):
        ln = re.sub(r"[ \t]+", " ", raw_ln).strip()
        if not ln:
            continue
        if CHROME_LINE_RE.match(ln) and len(ln) < 48:
            continue
        if len(ln) <= 3 and not re.match(r"^[一二三四五六七八九十\d]+[、.．]?$", ln):
            continue
        if re.match(r"^(相关链接|相关文件|相关政策|附件[:：]|扫一扫|【打印】|【关闭】|打印本页|关闭窗口)", ln):
            if len("\n".join(lines)) > 200:
                break
            continue
        lines.append(ln)
    # Deduplicate consecutive identical lines
    dedup = []
    for ln in lines:
        if not dedup or dedup[-1] != ln:
            dedup.append(ln)
    return "\n".join(dedup).strip()


def main() -> None:
    import sys
    only_missing = "--only-missing" in sys.argv
    sup = json.loads(SUP_PATH.read_text(encoding="utf-8"))
    items = sup.get("items", [])

    img_ok = 0
    txt_ok = 0
    failed = []

    for it in items:
        sid = it["id"]
        url = it["url"]
        itype = it["type"]
        if only_missing and (it.get("images") or it.get("content")):
            if it.get("images"):
                img_ok += 1
            if it.get("content"):
                txt_ok += 1
            continue
        # Skip index/directory pages that don't host a single article/infographic
        if url.endswith("/") or "index.html" in url or "col370903" in url:
            print(f"[SKIP-INDEX] {sid} ({itype}) {url}")
            continue
        try:
            raw, ctype = fetch_bytes(url, timeout=22)
            doc_html = decode_html(raw, ctype)
        except Exception as exc:
            failed.append((sid, str(exc)))
            print(f"[ERR] {sid}: {exc}")
            continue

        main_html = extract_main_html(doc_html)
        imgs = extract_images(main_html, doc_html, url, sid)
        if imgs:
            it["images"] = imgs
            img_ok += 1

        # Extract full text for qa/explanation/briefing, or when infographic has substantial text (>= 300 chars)
        body_txt = html_to_clean_text(main_html)
        if itype in ("qa", "explanation", "briefing"):
            if len(body_txt) >= 180:
                it["content"] = body_txt
                txt_ok += 1
        else:
            # For infographic: only attach text if substantial AND not just a tiny caption
            if len(body_txt) >= 400:
                it["content"] = body_txt
                txt_ok += 1

        print(f"[OK] {sid:<10} type={itype:<11} imgs={len(imgs):>2} text_len={len(it.get('content','')):>5} | {it['title'][:34]}")

    SUP_PATH.write_text(json.dumps(sup, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDONE: total={len(items)}, items_with_images={img_ok}, items_with_fulltext={txt_ok}, failed={len(failed)}")
    if failed:
        print("FAILED:", failed[:15])


if __name__ == "__main__":
    main()
