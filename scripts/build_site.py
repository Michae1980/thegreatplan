#!/usr/bin/env python3
"""构建「五年规划通」(thegreatplan) 静态离线站点与规划衔接知识网络。

读取 data/plans.json（由 scripts/parse_corpus.py 生成），
产出 site/index.html、site/data/index.js、docs/ 分片、ft/ 全文检索分片与 PWA 资产。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
DATA_OUT = SITE / "data"
TEMPLATE = ROOT / "prototype" / "template.html"
CORPUS = ROOT / "data" / "plans.json"

CN_NUM = "一二三四五六七八九十"

CITE_RE = re.compile(r"《([^》\n]{4,64})》")
YMD_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def display_release_date(d: dict) -> str:
    """界面「发布日期」：优先取 release_date，无则回退至精确到日的 publish。"""
    v = (d.get("release_date") or "").strip()
    if YMD_RE.match(v):
        return v
    pb = (d.get("publish") or "").strip()
    if YMD_RE.match(pb):
        return pb
    if "release_date" in d:
        return "—"
    return pb or "待核实"


def display_sign_date(d: dict) -> str:
    """界面「落款日期」：仅在已写入 YYYY-MM-DD 时展示，否则为 —。不以成文日期替代。"""
    v = (d.get("sign_date") or "").strip()
    return v if YMD_RE.match(v) else "—"


PERIOD_RE = re.compile(r"(?:19|20)\d{2}\s*[—–\-～~至]+\s*(?:19|20)\d{2}")
CYCLE_MARK_RE = re.compile(r"[“\"]?(十[一二三四五]?五|[一二三四五六七八九]五)[”\"]?|第[一二三四五六七八九十]+个五年")
NO_DOC_NO_LEVELS = {
    "central_advice": "无（党的中央全会通过，不设文号）",
    "provincial_advice": "无（省级党委全会通过，不设文号）",
    "national_outline": "无（全国人民代表大会批准，不设文号）",
}


def display_plan_period(d: dict, cycle_period: dict[str, str]) -> str:
    """界面「规划期」：只用可判定的来源，不臆造。

    1) effective 已是「YYYY—YYYY」区间；2) 标题自带区间；
    3) 建议/纲要，或标题含期次标记（如“十五五”）的规划，规划期即该期次区间；
    4) 其余标「待核实」。
    """
    eff = (d.get("effective") or "").strip()
    m = PERIOD_RE.search(eff)
    if m:
        return re.sub(r"\s*[—–\-～~至]+\s*", "—", m.group(0))
    m = PERIOD_RE.search(d.get("title") or "")
    if m:
        return re.sub(r"\s*[—–\-～~至]+\s*", "—", m.group(0))
    period = cycle_period.get(d.get("cycle") or "", "")
    if period and (d.get("level", "").endswith(("_advice", "_outline")) or CYCLE_MARK_RE.search(d.get("title") or "")):
        return period
    return "待核实"


def display_doc_no(d: dict) -> str:
    """界面「文号」：建议与国家纲要本身不设文号，明示而非显示「待核实」。"""
    v = (d.get("doc_no") or "").strip()
    if v:
        return v
    return NO_DOC_NO_LEVELS.get(d.get("level", ""), "待核实")


def content_ver(text: str) -> str:
    """内容哈希版本号（10 位），用于 ?v= 缓存键：内容不变则版本不变。"""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def norm_title(s: str) -> str:
    s = (s or "").replace("《", "").replace("》", "").replace("〈", "").replace("〉", "")
    return re.sub(r"[\s\u3000]+", "", s)


def strip_paren(s: str) -> str:
    return re.sub(r"[（(].*?[）)]", "", s or "").strip()


def make_display_title(t: str) -> str:
    t = (t or "").strip()
    # 压缩重复空格（PDF 提取常带全角空格）
    t = re.sub(r"[ \t\u3000]+", " ", t)
    return t


PAGE_NOISE_PAT = re.compile(
    r"门户网站|www\.|时间：|来源[:：]|分享|【打印】|打印\s*$|字号|字体|日期：\s*\d|目\s*录|当前位置|责任编辑|扫一扫|相关阅读"
)


def clean_text_noise(s: str) -> str:
    """去除 PDF 私有区字体字符（如山东目录点线）与控制字符"""
    return re.sub(r"[\U00100000-\U0010FFFD\x00-\x08\x0b\x0c\x0e-\x1f]", "", s or "")


UNWRAP_HEAD_CUR_RE = re.compile(
    r"^(?:第[一二三四五六七八九十百]+[篇章节条]|专栏\s*[0-9０-９一二三四五六七八九十]+|表\s*[0-9０-９]+|图\s*[0-9０-９]+)"
)
UNWRAP_SUB_CUR_RE = re.compile(
    r"^(?:（[一二三四五六七八九十]+）|\([一二三四五六七八九十]+\)|[一二三四五六七八九十]+[、.．]|"
    r"[0-9０-９]{1,2}(?:\.[0-9０-９]{1,2})*[.、．]\s*\S)"
)
UNWRAP_HEAD_NXT_RE = re.compile(
    r"^(?:第[一二三四五六七八九十百]+[篇章节条]|专栏\s*[0-9０-９一二三四五六七八九十]+|表\s*[0-9０-９]+|图\s*[0-9０-９]+|"
    r"（[一二三四五六七八九十]+）|\([一二三四五六七八九十]+\)|[一二三四五六七八九十]+[、.．]|"
    r"[0-9０-９]{1,2}(?:\.[0-9０-９]{1,2})*[.、．]|—{2,}|注[:：]|[①②③④⑤⑥⑦⑧⑨⑩]|\|)"
)
UNWRAP_TABLE_END_RE = re.compile(r"(?:序号|约束性|预期性|规划目标|年均增长|指标名称|完成情况)$")
UNWRAP_TABLE_CELLS = {"指标", "单位", "属性", "约束性", "预期性", "规划目标", "年均/累计"}
UNWRAP_SENT_END_RE = re.compile(r"(?:[。！？：；:;.!?]|(?:[。！？；][）”」』】》]))$")
UNWRAP_PUNCT_IN_RE = re.compile(r"[，,。；;：:、]")
UNWRAP_SOFT_CONT_RE = re.compile(r"[，,、—－\-]$")


def _can_unwrap_pair(cur: str, nxt: str) -> bool:
    if not cur or not nxt:
        return False
    if cur.startswith("|") or nxt.startswith("|"):
        return False
    if UNWRAP_HEAD_CUR_RE.match(cur):
        return False
    if UNWRAP_SUB_CUR_RE.match(cur) and len(cur) <= 45 and "。" not in cur:
        return False
    if UNWRAP_TABLE_END_RE.search(cur):
        return False
    if not UNWRAP_PUNCT_IN_RE.search(cur) and len(cur) < 32:
        return False
    if UNWRAP_HEAD_NXT_RE.match(nxt) or nxt in UNWRAP_TABLE_CELLS:
        return False
    if UNWRAP_SENT_END_RE.search(cur):
        return False
    if UNWRAP_SOFT_CONT_RE.search(cur):
        return True
    if UNWRAP_PUNCT_IN_RE.search(cur) and len(cur) >= 14:
        return True
    return len(cur) >= 32


def unwrap_pdf_linebreaks(text: str) -> str:
    """合并 PDF 提取遗留的句中硬断行，同时严格保护标题、专栏、表格与完整段落。"""
    if not text or "\n" not in text:
        return text
    out: list[str] = []
    for raw_ln in text.split("\n"):
        ln = raw_ln.strip()
        if not ln:
            if out and out[-1] != "":
                out.append("")
            continue
        if out and out[-1] != "" and _can_unwrap_pair(out[-1], ln):
            prev = out[-1]
            sep = " " if (prev[-1].isascii() and prev[-1].isalnum() and ln[0].isascii() and ln[0].isalnum()) else ""
            out[-1] = prev + sep + ln
        else:
            out.append(ln)
    return "\n".join(out)


def make_summary(preamble: list, arts: list[dict]) -> str:
    cand = ""
    for p in (preamble or []):
        txt = re.sub(r"\s+", " ", clean_text_noise(p)).strip()
        if len(txt) >= 30 and not PAGE_NOISE_PAT.search(txt):
            cand = txt
            break
    if not cand and arts:
        cand = re.sub(r"\s+", " ", (arts[0].get("text") or "")).strip()
    if len(cand) > 130:
        cut = cand[:130]
        for sep in ("。", "；", "，"):
            i = cut.rfind(sep)
            if i >= 60:
                return cut[: i + 1]
        return cut + "…"
    return cand


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    import struct
    import zlib

    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)


def _generate_pwa_png(path: Path, size: int) -> None:
    """零依赖生成青翠科技绿圆角渐变 PWA 图标（icon-192.png / icon-512.png）。"""
    import struct
    import zlib

    rows = []
    radius = size * 0.22
    left_x1, left_x2 = int(size * 0.18), int(size * 0.47)
    left_y1, left_y2 = int(size * 0.22), int(size * 0.78)
    right_x1, right_x2 = int(size * 0.53), int(size * 0.82)
    top_y1, top_y2 = int(size * 0.22), int(size * 0.47)
    bot_y1, bot_y2 = int(size * 0.53), int(size * 0.78)

    for y in range(size):
        row = bytearray([0])
        t_y = y / max(1, size - 1)
        for x in range(size):
            dx = max(radius - x, 0.0, x - (size - 1 - radius))
            dy = max(radius - y, 0.0, y - (size - 1 - radius))
            if dx * dx + dy * dy > radius * radius:
                row.extend((0, 0, 0, 0))
                continue
            t = 0.5 * (x / max(1, size - 1) + t_y)
            r = int(15 + (2 - 15) * t)
            g = int(118 + (132 - 118) * t)
            b = int(110 + (199 - 110) * t)
            if left_x1 <= x <= left_x2 and left_y1 <= y <= left_y2:
                r = int(r * 0.78 + 255 * 0.22)
                g = int(g * 0.78 + 255 * 0.22)
                b = int(b * 0.78 + 255 * 0.22)
            elif right_x1 <= x <= right_x2 and top_y1 <= y <= top_y2:
                r, g, b = 240, 253, 250
            elif right_x1 <= x <= right_x2 and bot_y1 <= y <= bot_y2:
                r, g, b = 153, 246, 228
            row.extend((r, g, b, 255))
        rows.append(bytes(row))

    raw = b"".join(rows)
    ihdr = struct.pack("!IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, level=6))
        + _png_chunk(b"IEND", b"")
    )
    path.write_bytes(png)


PREVIEW_WIDTH = 720
PREVIEW_MAX_RATIO = 1.6  # 预览图最大高宽比：长图只截取首屏，点击再加载全图
FULL_JPEG_QUALITY = 80


def optimize_supplement_image(src: Path, dst: Path, preview: Path) -> None:
    """复制或压缩补充资料图片，并生成首屏预览 WebP。

    Pillow 为可选依赖：未安装时退回原样复制、不生成预览，前端自动回退到原图。
    仅当源文件比产物新时才重新处理，保证增量构建。
    """
    up_to_date = dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime
    preview_ok = preview.exists() and preview.stat().st_mtime >= src.stat().st_mtime
    if up_to_date and preview_ok:
        return
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        if not up_to_date:
            shutil.copy2(src, dst)
        return
    with Image.open(src) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        if not up_to_date:
            if src.suffix.lower() in (".jpg", ".jpeg"):
                import io
                buf = io.BytesIO()
                rgb.save(buf, "JPEG", quality=FULL_JPEG_QUALITY, progressive=True, optimize=True)
                data = buf.getvalue()
                if len(data) < src.stat().st_size * 0.95:
                    dst.write_bytes(data)
                else:
                    shutil.copy2(src, dst)
            else:
                shutil.copy2(src, dst)
        if not preview_ok:
            pw = min(w, PREVIEW_WIDTH)
            ph_full = max(1, round(h * pw / w))
            ph = min(ph_full, round(pw * PREVIEW_MAX_RATIO))
            # 先按比例裁出首屏区域再缩放，避免对超长图整体缩放的开销
            crop_h = min(h, round(ph * w / pw))
            pv = rgb.crop((0, 0, w, crop_h)).resize((pw, ph), Image.LANCZOS)
            pv.save(preview, "WEBP", quality=78, method=6)


SW_TEMPLATE = r"""// 由 scripts/build_site.py 生成，勿手改。
// 缓存策略：
//   页面（HTML）           网络优先，离线回退缓存
//   带 ?v= 的数据与分片     缓存优先（版本号=内容哈希，内容不变即永久命中）
//   其余同源静态资源       先返回缓存、后台更新（stale-while-revalidate）
//   图片                   缓存优先，最多保留 IMG_LIMIT 张
const SHELL = "tgp-shell-__SHELL_VER__";
const DATA = "tgp-data-v1";
const IMG = "tgp-img-v1";
const IMG_LIMIT = 160;
const PRECACHE = __PRECACHE__;
const KEEP = new Set([SHELL, DATA, IMG]);

self.addEventListener("install", e => {
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(
    caches.keys()
      .then(ks => Promise.all(ks.filter(k => !KEEP.has(k)).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function okToCache(res) { return res && res.status === 200 && res.type === "basic"; }

// 同一路径只保留最新版本，避免 ?v= 旧版本条目无限累积
async function putVersioned(cacheName, req, res) {
  const cache = await caches.open(cacheName);
  const path = new URL(req.url).pathname;
  const keys = await cache.keys();
  await Promise.all(keys.filter(k => new URL(k.url).pathname === path && k.url !== req.url).map(k => cache.delete(k)));
  await cache.put(req, res);
}

async function trimCache(cacheName, limit) {
  const cache = await caches.open(cacheName);
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - limit; i++) await cache.delete(keys[i]);
}

async function networkFirst(req) {
  try {
    const res = await fetch(req);
    if (okToCache(res)) { const c = await caches.open(SHELL); c.put(req, res.clone()); }
    return res;
  } catch (err) {
    return (await caches.match(req, { ignoreSearch: true })) || (await caches.match("./index.html")) || Response.error();
  }
}

async function cacheFirst(req, cacheName, versioned) {
  const hit = await caches.match(req);
  if (hit) return hit;
  try {
    const res = await fetch(req);
    if (okToCache(res)) {
      const copy = res.clone();
      if (versioned) putVersioned(cacheName, req, copy);
      else caches.open(cacheName).then(c => c.put(req, copy)).then(() => cacheName === IMG && trimCache(IMG, IMG_LIMIT));
    }
    return res;
  } catch (err) {
    // 离线且精确版本未命中时，退回同路径的任意旧版本
    return (await caches.match(req, { ignoreSearch: true })) || Response.error();
  }
}

async function staleWhileRevalidate(req, event) {
  const hit = await caches.match(req);
  const update = fetch(req).then(res => {
    if (okToCache(res)) { const copy = res.clone(); caches.open(DATA).then(c => c.put(req, copy)); }
    return res;
  }).catch(() => hit);
  if (hit) { event.waitUntil(update.catch(() => {})); return hit; }
  return update;
}

self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (req.mode === "navigate" || req.destination === "document") { e.respondWith(networkFirst(req)); return; }
  if (req.destination === "image" || /\.(?:jpe?g|png|webp|gif|svg)$/i.test(url.pathname)) { e.respondWith(cacheFirst(req, IMG, false)); return; }
  if (url.searchParams.has("v")) { e.respondWith(cacheFirst(req, DATA, true)); return; }
  e.respondWith(staleWhileRevalidate(req, e));
});
"""


def build_pwa_assets(shell_ver: str, precache: list[str]) -> None:
    icon_svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0f766e"/>
      <stop offset="58%" stop-color="#0d9488"/>
      <stop offset="100%" stop-color="#0284c7"/>
    </linearGradient>
  </defs>
  <rect width="64" height="64" rx="14" fill="url(#g)"/>
  <text x="32" y="43" text-anchor="middle" fill="#ffffff" font-size="30" font-weight="700"
        font-family="-apple-system,BlinkMacSystemFont,PingFang SC,Microsoft YaHei,sans-serif">规</text>
</svg>
"""
    manifest = {
        "name": "五年规划通 · 中国历次五年计划（规划）文件知识库",
        "short_name": "五年规划通",
        "start_url": "./index.html",
        "display": "standalone",
        "background_color": "#f5f7f8",
        "theme_color": "#0f766e",
        "icons": [
            {"src": "./icon.svg", "sizes": "any", "type": "image/svg+xml"},
            {"src": "./icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "./icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
    }
    sw_js = SW_TEMPLATE.replace("__SHELL_VER__", shell_ver).replace("__PRECACHE__", json.dumps(precache, ensure_ascii=False))
    (SITE / "icon.svg").write_text(icon_svg, encoding="utf-8")
    for sz in (192, 512):
        icon_path = SITE / f"icon-{sz}.png"
        if not icon_path.exists():
            _generate_pwa_png(icon_path, sz)
    (SITE / "manifest.webmanifest").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (SITE / "sw.js").write_text(sw_js, encoding="utf-8")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")


def main() -> None:
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    cycles: list[dict] = corpus["cycles"]
    levels: list[dict] = corpus["levels"]
    departments: list[dict] = corpus["departments"]
    raw_docs: list[dict] = corpus["docs"]

    LEVEL_RANK = {x["id"]: x["rank"] for x in levels}
    CYCLE_LABEL = {c["id"]: c["label"] for c in cycles}
    CYCLE_PERIOD = {c["id"]: c.get("period", "") for c in cycles}
    DOC_STATUS = {"full": "in_force", "archive": "upcoming"}

    for d in raw_docs:
        arts = d.get("articles") or []
        d["status_full"] = "full" if arts else "archive"
        d["preamble"] = [clean_text_noise(x) for x in (d.get("preamble") or [])]
        for i, a in enumerate(arts, 1):
            a["seq"] = i
            a["links"] = []
            a["text"] = clean_text_noise(re.sub(r"[ \t\u3000]+\n", "\n", a.get("text") or "")).strip()

    # ---------- 1) 按期次构建别名表（用于序言依据与正文提及解析） ----------
    alias_by_cycle: dict[str, dict[str, int]] = defaultdict(dict)
    for d in raw_docs:
        cyc = d.get("cycle", "15th")
        did = d["id"]
        amap = alias_by_cycle[cyc]
        for v in {norm_title(d.get("title") or ""), norm_title(d.get("name") or ""),
                  strip_paren(norm_title(d.get("title") or ""))}:
            if len(v) >= 6 and v not in amap:
                amap[v] = did

    def resolve_ref(raw: str, cyc: str) -> int | None:
        amap = alias_by_cycle.get(cyc, {})
        for c in (norm_title(raw), strip_paren(norm_title(raw))):
            if len(c) >= 6 and c in amap:
                return amap[c]
        return None

    # ---------- 2) 衔接网络（按期次隔离 + 序言原文核验 + 正文提及入图） ----------
    edges: dict[tuple[int, int], dict] = {}
    raw_link_count = 0
    tier_rank = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}

    def upsert_edge(fid: int, tid: int, rel: str, tier: str, score: int, note: str, pair: dict | None = None) -> None:
        nonlocal raw_link_count
        if fid == tid or not fid or not tid:
            return
        key = (fid, tid)
        rec = edges.get(key)
        if not rec:
            rec = {"from_doc_id": fid, "to_doc_id": tid, "rel_kind": rel, "tier": tier,
                   "score": score, "count": 0, "pairs": [], "_seen": set()}
            edges[key] = rec
        rec["count"] += 1
        raw_link_count += 1
        if tier_rank[tier] < tier_rank[rec["tier"]]:
            rec["tier"], rec["rel_kind"], rec["score"] = tier, rel, max(rec["score"], score)
        else:
            rec["score"] = max(rec["score"], score)
        if pair:
            pkey = (pair.get("from_seq", 0), pair.get("to_seq", 0), pair.get("to_art_no", ""))
            if pkey not in rec["_seen"] and len(rec["pairs"]) < 6:
                rec["_seen"].add(pkey)
                rec["pairs"].append(pair)

    def art_pair(src: dict, note: str) -> dict:
        arts = src.get("articles") or []
        first = arts[0] if arts else {}
        return {"from_art_no": first.get("no", "序言"), "from_seq": first.get("seq", 1),
                "to_art_no": "全文", "to_seq": 1, "note": note}

    BASIS_RE = re.compile(r"(?:根据|依据)[^。\n]{0,120}")

    # 2a. 文本核验驱动：扫描序言/首章中的“根据/依据《...》”建立 L1 编制依据
    for d in raw_docs:
        cyc = d.get("cycle", "15th")
        did = d["id"]
        head_txt = "\n".join(d.get("preamble") or []) + "\n" + ((d.get("articles") or [{}])[0].get("text", "")[:800])
        for bm in BASIS_RE.finditer(head_txt):
            clause = bm.group(0)
            for cm in CITE_RE.finditer(clause):
                raw_ref = cm.group(1)
                tid = resolve_ref(raw_ref, cyc)
                if tid and tid != did:
                    upsert_edge(
                        tid, did, "basis", "L1", 96,
                        f"序言原文明示根据《{raw_ref}》编制／制定",
                        art_pair(d, f"序言原文：{clause[:90]}"),
                    )

    # 2b. 正文提及抽取（L5）：不再过滤“中共”开头，同时写入章条抽屉与 doc_links
    for d in raw_docs:
        cyc = d.get("cycle", "15th")
        did = d["id"]
        for a in d.get("articles") or []:
            text = a.get("text") or ""
            if "《" not in text:
                continue
            seen_in_art: set[int] = set()
            for m in CITE_RE.finditer(text):
                raw_ref = m.group(1)
                if len(raw_ref) < 6:
                    continue
                tid = resolve_ref(raw_ref, cyc)
                if not tid or tid == did or tid in seen_in_art:
                    continue
                seen_in_art.add(tid)
                if len(a["links"]) < 8:
                    a["links"].append({
                        "doc_id": tid, "tier": "L5",
                        "target_art_no": "全文", "target_seq": 1,
                        "note": f"正文提及《{raw_ref}》",
                    })
                upsert_edge(
                    did, tid, "mentions", "L5", 52,
                    f"正文提及《{raw_ref}》",
                    {"from_art_no": a.get("no", f"第{a['seq']}章"), "from_seq": a["seq"],
                     "to_art_no": "全文", "to_seq": 1, "note": f"正文提及《{raw_ref}》"},
                )

    # 2c. 按期次分组构建体系性上下衔接（避免跨期串线，且如实标注体系关系 vs 序言明示）
    docs_by_cycle: dict[str, list[dict]] = defaultdict(list)
    for d in raw_docs:
        docs_by_cycle[d.get("cycle", "15th")].append(d)

    for cyc, cdocs in docs_by_cycle.items():
        by_level: dict[str, list[dict]] = defaultdict(list)
        by_region_outline: dict[str, dict] = {}
        for d in cdocs:
            by_level[d["level"]].append(d)
            if d["level"] == "provincial_outline":
                by_region_outline[d["region"]] = d

        central_advice = next((d for d in cdocs if d["level"] == "central_advice"), None)
        national_outline = next((d for d in cdocs if d["level"] == "national_outline"), None)

        # 中央建议 → 国家纲要（若早期文本序言未带书名号，补录体系依据）
        if central_advice and national_outline and (central_advice["id"], national_outline["id"]) not in edges:
            upsert_edge(central_advice["id"], national_outline["id"], "basis", "L1", 94,
                        f"体系依据：{national_outline['name']}根据{central_advice['name']}编制",
                        art_pair(national_outline, f"体系依据：国家规划纲要根据《{central_advice['title']}》编制"))

        # 省级建议 → 同省纲要（若序言未明示，补录体系依据并如实注明）
        for adv in by_level.get("provincial_advice", []):
            ol = by_region_outline.get(adv["region"])
            if ol and (adv["id"], ol["id"]) not in edges:
                upsert_edge(adv["id"], ol["id"], "basis", "L1", 92,
                            f"体系依据：{ol['name']}承接{adv['name']}编制",
                            art_pair(ol, f"体系依据：同省规划纲要承接《{adv['title']}》编制"))

        # 国家纲要 → 国家级专项（仅补录未通过序言明示命中的档案待补件）
        for sp in by_level.get("national_special", []):
            if national_outline and (national_outline["id"], sp["id"]) not in edges:
                note = ("待核实：扫描版全文未提取，依据国家级专项规划属性承接国家纲要"
                        if sp["status_full"] == "archive"
                        else f"体系依据：国家级专项规划承接《{national_outline['name']}》")
                upsert_edge(national_outline["id"], sp["id"], "basis", "L1", 90, note,
                            {"from_art_no": "档案" if sp["status_full"] == "archive" else "序言",
                             "from_seq": 0 if sp["status_full"] == "archive" else 1,
                             "to_art_no": "全文", "to_seq": 1, "note": note})

        # 省级纲要 → 省级专项（仅补录未通过序言明示命中的档案待补件）
        for sp in by_level.get("provincial_special", []):
            ol = by_region_outline.get(sp.get("region"))
            if ol and (ol["id"], sp["id"]) not in edges:
                note = ("待核实：扫描版全文未提取，依据发布机关与文号判定承接关系"
                        if sp["status_full"] == "archive"
                        else f"体系依据：同省专项规划承接《{ol['name']}》")
                upsert_edge(ol["id"], sp["id"], "basis", "L1", 90, note,
                            {"from_art_no": "档案" if sp["status_full"] == "archive" else "序言",
                             "from_seq": 0 if sp["status_full"] == "archive" else 1,
                             "to_art_no": "全文", "to_seq": 1, "note": note})

        # 承接贯彻（L2）：中央建议 → 省级建议
        for adv in by_level.get("provincial_advice", []):
            if central_advice and (central_advice["id"], adv["id"]) not in edges:
                upsert_edge(central_advice["id"], adv["id"], "carries", "L2", 88,
                            "省委建议贯彻党中央规划建议与全会精神",
                            art_pair(adv, "开篇明示：全面贯彻党中央决策部署与全会精神，就制定本省规划提出建议"))

        # 规划衔接（L3）：国家纲要 → 省级纲要（制度性上下衔接）
        for ol in by_level.get("provincial_outline", []):
            if national_outline and (national_outline["id"], ol["id"]) not in edges:
                upsert_edge(national_outline["id"], ol["id"], "aligns", "L3", 70,
                            f"{ol['region']}纲要纳入国家规划体系上下衔接",
                            {"from_art_no": "全文", "from_seq": 1, "to_art_no": "全文", "to_seq": 1,
                             "note": "制度性衔接：省级纲要落实国家纲要总体部署（非条文级引用）"})

    # ---------- 4) 组装卡片与分片 ----------
    data_out = DATA_OUT
    (data_out / "docs").mkdir(parents=True, exist_ok=True)
    old_ft_dir = data_out / "ft"
    if old_ft_dir.exists():
        shutil.rmtree(old_ft_dir)
    idx_dir = data_out / "idx"
    idx_dir.mkdir(parents=True, exist_ok=True)
    for old_idx in idx_dir.glob("idx_*.js"):
        old_idx.unlink()
    live_ids = {d["id"] for d in raw_docs}
    for old_doc in (data_out / "docs").glob("doc_*.js"):
        m = re.fullmatch(r"doc_(\d+)\.js", old_doc.name)
        if m and int(m.group(1)) not in live_ids:
            old_doc.unlink()

    # 构建期二元组倒排索引（替代 23MB 原文复制分片）：term -> {doc_idx: art_hit_count}
    idx_doc_ids: list[int] = [d["id"] for d in raw_docs]
    idx_term_doc_cnt: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    IDX_TOK_RE = re.compile(r"[\u4e00-\u9fff]+|[a-z0-9]+")

    def _index_unit(doc_i: int, text: str) -> None:
        if not text:
            return
        seen: set[str] = set()
        for tok in IDX_TOK_RE.findall(text.lower()):
            if ord(tok[0]) >= 0x4E00:
                if len(tok) == 1:
                    seen.add(tok)
                else:
                    for k in range(len(tok)):
                        seen.add(tok[k])
                        if k + 1 < len(tok):
                            seen.add(tok[k : k + 2])
            elif len(tok) >= 2:
                seen.add(tok)
        for term in seen:
            idx_term_doc_cnt[term][doc_i] += 1
    doc_versions: dict[str, str] = {}
    index_docs: list[dict] = []
    degree: Counter = Counter()
    for (fid, tid), rec in edges.items():
        degree[fid] += rec["count"]
        degree[tid] += rec["count"]

    total_articles = 0
    # 预加载已核验的标准指标库，用于将 PDF 纲要中被压平的十五五主指标表替换为规范 Markdown 表格
    ind_md_by_doc_seq: dict[tuple[int, int], tuple[str, str]] = {}
    ind_src_pre = ROOT / "data" / "indicators.json"
    if ind_src_pre.exists():
        _ind = json.loads(ind_src_pre.read_text(encoding="utf-8"))
        _cm = {m["id"]: m for m in _ind.get("canonical_metrics", [])}
        _grp_recs: dict[tuple[int, int], list[dict]] = defaultdict(list)
        for _r in _ind.get("indicator_records", []):
            if _r["doc_id"] in (2, 3, 5):
                _grp_recs[(_r["doc_id"], _r["article_seq"])].append(_r)
        for (_did, _seq), _rlist in _grp_recs.items():
            lines_md = ["| 类别 | 指标 | 2025年 | 2030年 | 年均/累计 | 属性 |", "| --- | --- | --- | --- | --- | --- |"]
            for _r in _rlist:
                _cat = _cm.get(_r["canonical_id"], {}).get("category", "")
                lines_md.append(f"| {_cat} | {_r['raw_name']} | {_r.get('base_2025') or '—'} | {_r.get('target_2030') or '—'} | {_r.get('annual_or_cum') or '—'} | {_r.get('nature') or ''} |")
            marker = "专栏1" if _did == 2 else ("十五五”经济社会发展主要指标" if _did == 3 else "专栏１")
            ind_md_by_doc_seq[(_did, _seq)] = (marker, "\n".join(lines_md))

    for doc_i, d in enumerate(raw_docs):
        did = d["id"]
        lv_id = d["level"]
        arts = d.get("articles") or []
        total_articles += len(arts)
        status_full = d.get("status_full", "full" if arts else "archive")

        doc_articles_out = []
        for a in arts:
            art_no = (a.get("no") or f"第{a['seq']}章").replace("\u3000", " ")
            grp = (a.get("group") or "").replace("\u3000", " ")
            txt = a.get("text") or ""
            if (did, a["seq"]) in ind_md_by_doc_seq:
                marker, md_tbl = ind_md_by_doc_seq[(did, a["seq"])]
                m_idx = txt.find(marker)
                if m_idx >= 0:
                    # 保留表格后的“注：...”及后续正文（若有）
                    note_m = re.search(r"\n(注[:：][^\n]+(?:\n④[^\n]+)?)", txt[m_idx:])
                    tail_note = ("\n" + note_m.group(1).strip()) if note_m else ""
                    head_title = "专栏1 “十五五”时期经济社会发展主要指标" if did in (2, 5) else "表2 “十五五”经济社会发展主要指标"
                    txt = txt[:m_idx].rstrip() + f"\n\n{head_title}\n{md_tbl}{tail_note}"
            # 清理山东等 PDF 残留的孤立页码横线与句中硬断行
            txt = re.sub(r"(?m)^[—–-]\s*$", "", txt).strip()
            txt = unwrap_pdf_linebreaks(txt)
            txt = re.sub(r"\n{3,}", "\n\n", txt)
            doc_articles_out.append({
                "id": did * 100000 + a["seq"],
                "seq": a["seq"],
                "no": art_no,
                "heading": grp,
                "kind": a.get("kind", "article"),
                "text": txt,
                "links": a.get("links") or [],
            })
            if txt:
                _index_unit(doc_i, f"{art_no} {grp} {txt}")

        pre_text = "\n".join(p.strip() for p in (d.get("preamble") or []) if p and p.strip())
        if pre_text:
            _index_unit(doc_i, pre_text)

        payload = {"id": did, "preamble": d.get("preamble") or [], "articles": doc_articles_out}
        doc_js = "window.__thegreatplanDocLoaded&&window.__thegreatplanDocLoaded(%d,%s);" % (
            did, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        doc_versions[str(did)] = content_ver(doc_js)
        doc_path = data_out / "docs" / f"doc_{did}.js"
        if not doc_path.exists() or doc_path.read_text(encoding="utf-8") != doc_js:
            doc_path.write_text(doc_js, encoding="utf-8")

        region = d.get("region", "全国")
        status = DOC_STATUS[status_full]
        cycle_label = CYCLE_LABEL.get(d.get("cycle", "15th"), "十五五")
        revision_badge = f"{cycle_label} · {region}"

        version_note, version_level = "", ""
        if status_full == "archive":
            version_level = "upcoming"
            version_note = "官方仅提供扫描版文本，全文待核实补充（档案信息完整）"

        # 严格单一领域归属：综合类纲要/建议仅归入 comprehensive，专项规划归入具体细分领域
        covered_domains = [d["department"]]

        summary_txt = make_summary(d.get("preamble"), arts)
        if not summary_txt:
            summary_txt = d["source"].get("note", "") or f"{d.get('issuer', '')}印发，档案待补充。"

        index_docs.append({
            "id": did,
            "framework": lv_id,
            "domain": d["department"],
            "covered_domains": covered_domains,
            "doc_type": lv_id,
            "title": d["title"],
            "display_title": make_display_title(d.get("name") or d["title"]),
            "series_badge": next(x["short"] for x in levels if x["id"] == lv_id),
            "revision_badge": revision_badge,
            "doc_no": d.get("doc_no") or "待核实",
            "issuer": d.get("issuer") or "待核实",
            "pub_date": display_release_date(d),
            "sign_date": display_sign_date(d),
            "pass_date": next((ev.get("date", "").strip() for ev in (d.get("events") or []) if YMD_RE.match((ev.get("date") or "").strip())), ""),
            "effective_date": d.get("effective") or "待核实",
            "plan_period": display_plan_period(d, CYCLE_PERIOD),
            "doc_no_display": display_doc_no(d),
            "status": status,
            "region": region,
            "cycle": d.get("cycle", "15th"),
            "cycle_label": cycle_label,
            "topic_id": d.get("cycle", "15th"),
            "topic_label": cycle_label,
            "summary": summary_txt,
            "version_note": version_note,
            "version_level": version_level,
            "versions": [],
            "article_count": len(arts),
            "total_degree": degree[did],
            "authority_rank": LEVEL_RANK.get(lv_id, 9),
            "source_name": d["source"]["name"],
            "source_url": d["source"]["url"],
            "source_note": d["source"].get("note", ""),
            "counterparts": [],
        })

    # 跨期纵向对照关联：纲要/建议按 (层级, 地区, 领域) 互链；专项规划按规范化 src_id（去期次后缀）精准 1-to-1 互链
    src_id_by_id = {d["id"]: d.get("src_id", "") for d in raw_docs}
    by_cp_key: dict[tuple, list[dict]] = defaultdict(list)
    for d in index_docs:
        if d["framework"] in ("national_special", "provincial_special"):
            base_sid = re.sub(r"-(?:1[0-5]th|[1-9](?:st|nd|rd|th))$", "", src_id_by_id.get(d["id"], ""))
            if base_sid:
                by_cp_key[("special", d["framework"], d["region"], base_sid)].append(d)
        else:
            by_cp_key[(d["framework"], d["region"], d["domain"])].append(d)
    for grp in by_cp_key.values():
        if len(grp) < 2:
            continue
        for d in grp:
            d["counterparts"] = [
                {
                    "id": o["id"],
                    "cycle": o["cycle"],
                    "cycle_label": o["cycle_label"],
                    "display_title": o["display_title"],
                }
                for o in grp
                if o["id"] != d["id"] and o["cycle"] != d["cycle"]
            ]

    doc_links = []
    for i, ((fid, tid), rec) in enumerate(sorted(edges.items()), 1):
        doc_links.append({
            "id": i,
            "from_doc_id": fid, "to_doc_id": tid,
            "rel_kind": rec["rel_kind"], "tier": rec["tier"],
            "score": rec["score"], "count": rec["count"],
            "pairs": rec["pairs"],
        })

    # ---------- 5) 构建期二元组倒排索引（16 哈希桶 + VLQ 差值压缩，按词按需加载） ----------
    VLQ_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"

    def _vlq_encode(nums: list[int]) -> str:
        out: list[str] = []
        for n in nums:
            while n >= 32:
                out.append(VLQ_ALPHABET[(n & 31) | 32])
                n >>= 5
            out.append(VLQ_ALPHABET[n])
        return "".join(out)

    idx_buckets: list[dict[str, str]] = [{} for _ in range(16)]
    for term, dmap in idx_term_doc_cnt.items():
        prev = 0
        nums: list[int] = []
        for di in sorted(dmap):
            nums.append(di - prev)
            nums.append(dmap[di])
            prev = di
        idx_buckets[ord(term[0]) & 15][term] = _vlq_encode(nums)

    idx_shards_meta = []
    for b_idx, bucket in enumerate(idx_buckets):
        sid = f"{b_idx:x}"
        fname = f"idx/idx_{sid}.js"
        content = 'window.__thegreatplanIdxShardLoaded&&window.__thegreatplanIdxShardLoaded("%s",%s);' % (
            sid, json.dumps(bucket, ensure_ascii=False, separators=(",", ":")))
        (data_out / fname).write_text(content, encoding="utf-8")
        idx_shards_meta.append({
            "id": sid, "file": fname, "v": content_ver(content),
            "terms": len(bucket),
            "kb": round(len(content.encode("utf-8")) / 1024, 1),
        })

    # ---------- 6) 首页动态（规划时间线，聚焦十五五主线） ----------
    home_news = []
    for d in sorted(raw_docs, key=lambda x: x["id"]):
        if d.get("cycle", "15th") != "15th":
            continue
        for ev in d.get("events") or []:
            home_news.append({
                "category": "enacted" if ev["date"] >= "2026" else "upcoming",
                "tag": "规划进程",
                "date": ev["date"],
                "source": d.get("issuer") or d["source"]["name"],
                "title": f"《{d['name']}》：{ev['event']}",
                "summary": d.get("source", {}).get("note", "") or make_summary(d.get("preamble"), d.get("articles") or []),
                "doc_query": d["name"],
            })
    home_news.append({
        "category": "policy", "tag": "官方来源", "date": "持续更新",
        "source": "中国政府网",
        "title": "中国政府网“十五五”规划专题",
        "summary": "权威官方发布平台：中央建议、国家纲要、国务院专项规划与各地规划文件的标准文本与解读。",
        "url": "https://www.gov.cn/",
    })

    # 合并 events.json 非 D 层最近 12 条已发生事件 + 未来 30 天预排
    ev_src_for_news = ROOT / "data" / "events.json"
    if ev_src_for_news.exists():
        ev_raw_news = json.loads(ev_src_for_news.read_text(encoding="utf-8"))
        ev_list_news = ev_raw_news.get("events", [])
        occurred_non_d = [
            ev for ev in ev_list_news
            if ev.get("layer") != "D"
            and ev.get("status") != "planned"
            and "external_shock" not in (ev.get("tags") or [])
        ]
        occurred_non_d.sort(
            key=lambda ev: (ev.get("release_date") or ev.get("date_start") or ""),
            reverse=True,
        )
        for ev in occurred_non_d[:12]:
            is_ae = ev.get("layer") in ("A", "E")
            decs = ev.get("decisions") or []
            ev_sum = decs[0].get("text", "") if decs else (ev.get("note") or "")
            home_news.append({
                "category": "meeting" if is_ae else "policy_action",
                "tag": "会议决定" if is_ae else "政策落地",
                "date": ev.get("release_date") or ev.get("date_start") or "",
                "source": ev.get("organizer") or (ev.get("source") or {}).get("name", ""),
                "title": ev.get("title", ""),
                "summary": ev_sum,
                "event_id": ev["id"],
                "url": (ev.get("source") or {}).get("url", ""),
            })

        ref_iso = max(date.today().isoformat(), ev_raw_news.get("updated_at") or "2026-01-01")
        ref_dt = date.fromisoformat(ref_iso)
        cutoff_iso = (ref_dt + timedelta(days=30)).isoformat()
        real_keys = {
            (str(ev.get("date_start", ""))[:7], ev.get("layer"), ev.get("type"))
            for ev in ev_list_news
        }
        planned_items: list[dict] = []
        for ev in ev_list_news:
            ds = ev.get("date_start") or ""
            if (
                ev.get("layer") != "D"
                and ev.get("status") == "planned"
                and "external_shock" not in (ev.get("tags") or [])
                and ref_iso < ds <= cutoff_iso
            ):
                planned_items.append({
                    "category": "planned_ev",
                    "tag": "即将发布",
                    "date": ds,
                    "source": ev.get("organizer") or "官方预排",
                    "title": ev.get("title", ""),
                    "summary": ev.get("note") or "计划中日程，具体以官方发布为准。",
                    "event_id": ev["id"],
                })
        # 投射 ref_dt 至 cutoff_dt 所跨月份的惯例日历项（排除 D 层）
        seen_ym: set[tuple[int, int]] = set()
        for day_off in range(1, 31):
            cur_d = ref_dt + timedelta(days=day_off)
            seen_ym.add((cur_d.year, cur_d.month))
        for yy, mm in sorted(seen_ym):
            ym = f"{yy:04d}-{mm:02d}"
            cand_iso = f"{ym}-15"
            if not (ref_iso < cand_iso <= cutoff_iso):
                continue
            for cal in ev_raw_news.get("calendar", []):
                if cal.get("layer") == "D" or mm not in (cal.get("expected_months") or []):
                    continue
                if (ym, cal.get("layer"), cal.get("type")) in real_keys:
                    continue
                planned_items.append({
                    "category": "planned_ev",
                    "tag": "即将发布",
                    "date": cand_iso,
                    "source": "历年惯例预排",
                    "title": str(cal.get("title_tpl", "")).replace("{year}", str(yy)),
                    "summary": cal.get("note") or "历年惯例，以当年官方发布为准。",
                    "event_id": f"virt-{cal['id']}-{ym}",
                })
        home_news.extend(planned_items)

    # 事件排序（日期倒序：最新在前，非日期项排末尾）
    def news_sort_key(n):
        d = n.get("date", "")
        if re.match(r"^\d{4}-\d{2}-\d{2}$", d):
            return (0, -int(d.replace("-", "")))
        return (1, 0)
    home_news.sort(key=news_sort_key)

    # ---------- 7) 汇总输出 index.js ----------
    connected_count = sum(1 for d in index_docs if d["total_degree"] > 0)
    index_payload = {
        "meta": {
            "built_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "document_count": len(index_docs),
            "article_count": total_articles,
            "raw_link_count": raw_link_count,
            "doc_link_count": len(doc_links),
            "connected_doc_count": connected_count,
            "idx_shards": idx_shards_meta,
            "idx_doc_ids": idx_doc_ids,
            "doc_versions": doc_versions,
        },
        "taxonomy": {
            "frameworks": [{"id": x["id"], "label": x["label"], "short": x["short"]} for x in levels],
            "domains": [{"id": x["id"], "label": x["label"], "short": x["short"]} for x in departments],
            "topics": [{"id": c["id"], "label": c["label"], "full": c["full"],
                        "period": c["period"], "status": c["status"], "note": c["note"]} for c in cycles],
            "statuses": [
                {"id": "in_force", "label": "全文收录"},
                {"id": "upcoming", "label": "档案待补"},
            ],
        },
        "home_news": home_news,
        "hot_queries": ["十五五 现代化产业体系", "人工智能+ 行动", "粤港澳大湾区 纲要", "新质生产力 科技", "共同富裕 民生", "碳达峰 绿色"],
        "documents": index_docs,
        "doc_links": doc_links,
    }
    index_js = "window.THEGREATPLAN_INDEX=" + json.dumps(index_payload, ensure_ascii=False, separators=(",", ":")) + ";"
    (data_out / "index.js").write_text(index_js, encoding="utf-8")

    # ---------- 8) 编译独立标准量化指标库 indicators.js ----------
    ind_src = ROOT / "data" / "indicators.json"
    ind_stats = {"records": 0, "decompositions": 0}
    if ind_src.exists():
        ind_raw = json.loads(ind_src.read_text(encoding="utf-8"))
        doc_map = {d["id"]: d for d in index_docs}
        canon_map = {m["id"]: m for m in ind_raw.get("canonical_metrics", [])}
        records = ind_raw.get("indicator_records", [])
        # 找出国家基准记录（十五五 national_outline）
        nat_by_canon = {}
        for r in records:
            dm = doc_map.get(r["doc_id"])
            if dm and dm["framework"] == "national_outline" and dm.get("cycle", "15th") == "15th":
                nat_by_canon[r["canonical_id"]] = r

        def eval_compare(rec: dict, canon: dict, nat: dict | None) -> tuple[str, str]:
            dm = doc_map.get(rec["doc_id"])
            if dm and dm["framework"] == "national_outline":
                return "baseline", "国家基准"
            if not nat:
                return "provincial_only", "地方/专项特色"
            qtag = rec.get("qual_tag") or ""
            if qtag == "diff_caliber":
                return "diff_caliber", "口径不同"
            if qtag == "national_task" or rec.get("op") == "task":
                return "national_task", "承接国家下达"
            if qtag == "quota" or canon.get("direction") == "quota":
                return "quota", "总量配额分解"
            if qtag == "regional_endowment":
                return "regional_endowment", "禀赋底线目标"
            if qtag == "above_national_avg":
                return "higher", "高于全国平均"
            if qtag == "explicit_target" and (nat.get("qual_tag") == "reasonable_range"):
                return "explicit", "地方量化落地"
            if rec.get("op") == "qual" and nat.get("op") == "qual":
                if qtag and qtag == (nat.get("qual_tag") or ""):
                    return "aligned", "与国家一致"
                return "diff_caliber", "表述差异"
            rv, nv = rec.get("num_val"), nat.get("num_val")
            if rv is not None and nv is not None:
                diff = round(rv - nv, 2)
                direction = canon.get("direction", "higher_better")
                if abs(diff) < 1e-6:
                    return "aligned", "与国家一致"
                better = (diff > 0) if direction == "higher_better" else (diff < 0)
                sign = "+" if diff > 0 else ""
                unit = canon.get("unit", "")
                if direction == "lower_better":
                    return ("higher", f"严于国家 ({sign}{diff}{unit})") if better else ("lower", f"宽于国家 ({sign}{diff}{unit})")
                return ("higher", f"高于国家 ({sign}{diff}{unit})") if better else ("lower", f"低于国家 ({sign}{diff}{unit})")
            return "uncomparable", "待比对"

        enriched_records = []
        for r in records:
            dm = doc_map.get(r["doc_id"], {})
            cm = canon_map.get(r["canonical_id"], {})
            nat = nat_by_canon.get(r["canonical_id"])
            cmp_status, cmp_label = eval_compare(r, cm, nat)
            disp_val = r["target_2030"] if r.get("target_2030") not in ("", "—", None) else r.get("annual_or_cum", "—")
            enriched_records.append({
                **r,
                "doc_name": dm.get("display_title", ""),
                "doc_level": dm.get("framework", ""),
                "doc_level_short": dm.get("series_badge", ""),
                "region": dm.get("region", ""),
                "metric_name": cm.get("name", r.get("raw_name", "")),
                "category": cm.get("category", "综合"),
                "unit": cm.get("unit", ""),
                "direction": cm.get("direction", "higher_better"),
                "display_target": disp_val,
                "cmp_status": cmp_status,
                "cmp_label": cmp_label,
            })

        cov_enriched = []
        for c in ind_raw.get("coverage_notes", []):
            dm = doc_map.get(c["doc_id"], {})
            cov_enriched.append({
                **c,
                "doc_name": dm.get("display_title", ""),
                "region": dm.get("region", ""),
                "doc_level_short": dm.get("series_badge", ""),
            })

        ind_payload = {
            "version": ind_raw.get("version", "1.0"),
            "cycle": ind_raw.get("cycle", "15th"),
            "cycle_label": ind_raw.get("cycle_label", "十五五"),
            "period": ind_raw.get("period", "2026—2030"),
            "updated_at": ind_raw.get("updated_at", ""),
            "canonical_metrics": ind_raw.get("canonical_metrics", []),
            "records": enriched_records,
            "decomposition_links": ind_raw.get("decomposition_links", []),
            "coverage_notes": cov_enriched,
            "cycle_comparisons": ind_raw.get("cycle_comparisons", []),
            "provincial_closures": ind_raw.get("provincial_closures", []),
        }
        ind_js = "window.THEGREATPLAN_INDICATORS=" + json.dumps(ind_payload, ensure_ascii=False, separators=(",", ":")) + ";"
        (data_out / "indicators.js").write_text(ind_js, encoding="utf-8")
        ind_stats = {
            "records": len(enriched_records),
            "decompositions": len(ind_payload["decomposition_links"]),
            "provincial_closures": sum(len(p.get("items", [])) for p in ind_payload["provincial_closures"]),
        }

    # ---------- 9) 编译独立宏观经济年度统计库 macro.js ----------
    macro_src = ROOT / "data" / "macro.json"
    macro_stats = {"indicators": 0, "regions": 0}
    if macro_src.exists():
        macro_raw = json.loads(macro_src.read_text(encoding="utf-8"))
        macro_js = "window.THEGREATPLAN_MACRO=" + json.dumps(macro_raw, ensure_ascii=False, separators=(",", ":")) + ";"
        (data_out / "macro.js").write_text(macro_js, encoding="utf-8")
        macro_stats = {
            "indicators": len(macro_raw.get("indicators", [])),
            "regions": len(macro_raw.get("regions", [])),
        }

    # ---------- 10) 编译补充说明与资料库 supplements.js 与本地图片资产 ----------
    sup_src = ROOT / "data" / "supplements.json"
    sup_assets_src = ROOT / "data" / "supplements_assets"
    sup_assets_dst = SITE / "assets" / "supplements"
    sup_stats = {"items": 0, "docs": 0, "images": 0}
    if sup_src.exists():
        sup_raw = json.loads(sup_src.read_text(encoding="utf-8"))
        sup_items = sup_raw.get("items", [])
        previews: dict[str, str] = {}
        if sup_assets_src.exists():
            sup_assets_dst.mkdir(parents=True, exist_ok=True)
            (sup_assets_dst / "preview").mkdir(parents=True, exist_ok=True)
            live_img_names = {Path(rel).name for it in sup_items for rel in (it.get("images") or [])}
            for old_f in sup_assets_dst.glob("*"):
                if old_f.is_file() and old_f.name not in live_img_names:
                    old_f.unlink()
            live_stems = {Path(n).stem for n in live_img_names}
            for old_p in (sup_assets_dst / "preview").glob("*.webp"):
                if old_p.stem not in live_stems:
                    old_p.unlink()
            copied_imgs = 0
            for fn in sorted(live_img_names):
                sf = sup_assets_src / fn
                if sf.exists():
                    df = sup_assets_dst / fn
                    pf = sup_assets_dst / "preview" / f"{sf.stem}.webp"
                    optimize_supplement_image(sf, df, pf)
                    if pf.exists():
                        previews[f"./assets/supplements/{fn}"] = f"./assets/supplements/preview/{pf.name}"
                    copied_imgs += 1
            sup_stats["images"] = copied_imgs
            sup_stats["previews"] = len(previews)
        sup_out = dict(sup_raw)
        sup_out["previews"] = previews
        sup_js = "window.THEGREATPLAN_SUPPLEMENTS=" + json.dumps(sup_out, ensure_ascii=False, separators=(",", ":")) + ";"
        (data_out / "supplements.js").write_text(sup_js, encoding="utf-8")
        sup_stats["items"] = len(sup_items)
        sup_stats["docs"] = len({x.get("doc_id") for x in sup_items if x.get("doc_id")})

    # ---------- 10b) 编译十五五重点行业全景数据 sectors.js 与独立前端引擎 sectors_ui.js ----------
    sec_src = ROOT / "data" / "sectors.json"
    sec_stats = {"l1": 0, "matrix_cells": 0, "columns": 0, "projects": 0, "evolution_regions": 0, "kb": 0.0}
    if sec_src.exists():
        sec_raw = json.loads(sec_src.read_text(encoding="utf-8"))
        slim_tax = [
            {
                "id": s["id"],
                "code": s["code"],
                "name": s["name"],
                "short_name": s.get("short_name", s["name"]),
                "pillar_id": s["pillar_id"],
                "order": s["order"],
                "regionally_bounded": bool(s.get("regionally_bounded")),
                "gbt4754_sections": s.get("gbt4754_sections", []),
                "national_outline_refs": s.get("national_outline_refs", []),
                "l2_directions": [{"id": d["id"], "name": d["name"]} for d in s.get("l2_directions", [])],
                "indicator_ids": s.get("indicator_ids", []),
                "macro_ids": s.get("macro_ids", []),
            }
            for s in sec_raw.get("taxonomy", [])
        ]
        nat_recs = [
            r for r in sec_raw.get("sector_records", [])
            if r.get("level") in ("central_advice", "national_outline", "national_special")
        ]
        sec_payload = {
            "version": sec_raw.get("version", "2.0.0"),
            "updated_at": sec_raw.get("updated_at", ""),
            "pillars": sec_raw.get("pillars", []),
            "taxonomy": slim_tax,
            "provincial_capacity": sec_raw.get("provincial_capacity", []),
            "aliases_and_clusters": sec_raw.get("aliases_and_clusters", []),
            "special_plan_bindings": sec_raw.get("special_plan_bindings", []),
            "non_industry_topics": sec_raw.get("non_industry_topics", []),
            "province_sector_matrix": sec_raw.get("province_sector_matrix", []),
            "vertical_chains": sec_raw.get("vertical_chains", []),
            "national_records": nat_recs,
            "cross_cutting_indexes": sec_raw.get("cross_cutting_indexes", {}),
            "advice_outline_evolution": sec_raw.get("advice_outline_evolution", []),
            "unmapped_industry_residual": sec_raw.get("unmapped_industry_residual", {}),
            "audit_summary": sec_raw.get("audit_summary", {}),
        }
        sec_js = "window.THEGREATPLAN_SECTORS=" + json.dumps(sec_payload, ensure_ascii=False, separators=(",", ":")) + ";"
        (data_out / "sectors.js").write_text(sec_js, encoding="utf-8")
        xidx = sec_payload.get("cross_cutting_indexes", {})
        sec_stats = {
            "l1": len(slim_tax),
            "matrix_cells": len(sec_payload["province_sector_matrix"]),
            "columns": len(xidx.get("policy_columns_index", [])),
            "projects": len(xidx.get("major_projects_index", [])),
            "evolution_regions": len(sec_payload.get("advice_outline_evolution", [])),
            "kb": round(len(sec_js.encode("utf-8")) / 1024, 1),
        }

    sec_ui_src = ROOT / "prototype" / "sectors.js"
    if sec_ui_src.exists():
        shutil.copy2(sec_ui_src, data_out / "sectors_ui.js")

    # ---------- 10c) 编译政策动态事件库 events.js 与独立前端引擎 events_ui.js ----------
    ev_src = ROOT / "data" / "events.json"
    ev_stats = {"events": 0, "briefs": 0, "kb": 0.0}
    if ev_src.exists():
        ev_raw = json.loads(ev_src.read_text(encoding="utf-8"))
        tax_lookup: dict[str, str] = {}
        tax_src = ROOT / "data" / "sectors_taxonomy.json"
        if tax_src.exists():
            tax_json = json.loads(tax_src.read_text(encoding="utf-8"))
            for item in tax_json.get("taxonomy", []):
                if isinstance(item, dict) and item.get("id"):
                    tax_lookup[item["id"]] = item.get("short_name") or item.get("name") or item["id"]
        canon_lookup: dict[str, str] = {}
        if ind_src.exists():
            ind_json = json.loads(ind_src.read_text(encoding="utf-8"))
            for m in ind_json.get("canonical_metrics", []):
                if isinstance(m, dict) and m.get("id"):
                    canon_lookup[m["id"]] = m.get("name") or m["id"]
        macro_lookup: dict[str, dict[str, str]] = {}
        region_lookup: dict[str, str] = {}
        if macro_src.exists():
            macro_json = json.loads(macro_src.read_text(encoding="utf-8"))
            for m in macro_json.get("indicators", []):
                if isinstance(m, dict) and m.get("id"):
                    macro_lookup[m["id"]] = {"name": m.get("name") or m["id"], "unit": m.get("unit") or ""}
            for r in macro_json.get("regions", []):
                if isinstance(r, dict) and r.get("id"):
                    region_lookup[r["id"]] = r.get("name") or r["id"]
        region_lookup.setdefault("GLOBAL", "全球 / 外部环境")
        briefs_archive: list[dict[str, str]] = []
        briefs_dir = ROOT / "data" / "briefs"
        if briefs_dir.exists():
            for bf in sorted(briefs_dir.glob("*.md"), reverse=True):
                btxt = bf.read_text(encoding="utf-8")
                btitle = bf.stem
                for line in btxt.splitlines():
                    if line.startswith("# "):
                        btitle = line[2:].strip()
                        break
                briefs_archive.append({
                    "id": bf.stem,
                    "title": btitle,
                    "period": bf.stem,
                    "filename": bf.name,
                    "content": btxt,
                })
        ev_payload = dict(ev_raw)
        ev_payload["briefs_archive"] = briefs_archive
        ev_payload["_lookups"] = {
            "sectors": tax_lookup,
            "canonical": canon_lookup,
            "macro": macro_lookup,
            "regions": region_lookup,
        }
        ev_js = "window.THEGREATPLAN_EVENTS=" + json.dumps(ev_payload, ensure_ascii=False, separators=(",", ":")) + ";"
        (data_out / "events.js").write_text(ev_js, encoding="utf-8")
        ev_stats = {
            "events": len(ev_raw.get("events", [])),
            "briefs": len(briefs_archive),
            "kb": round(len(ev_js.encode("utf-8")) / 1024, 1),
        }

    ev_ui_src = ROOT / "prototype" / "events.js"
    if ev_ui_src.exists():
        shutil.copy2(ev_ui_src, data_out / "events_ui.js")

    pano_src = ROOT / "prototype" / "panorama.js"
    if pano_src.exists():
        shutil.copy2(pano_src, data_out / "panorama.js")

    pano_assets_src = ROOT / "data" / "panorama_assets"
    pano_assets_dst = SITE / "assets" / "panorama"
    if pano_assets_src.exists():
        pano_assets_dst.mkdir(parents=True, exist_ok=True)
        for sf in sorted(pano_assets_src.glob("*")):
            if sf.is_file():
                df = pano_assets_dst / sf.name
                if not df.exists() or df.stat().st_size != sf.stat().st_size or df.stat().st_mtime < sf.stat().st_mtime:
                    shutil.copy2(sf, df)

    app_css_src = ROOT / "prototype" / "app.css"
    app_css_dst = SITE / "assets" / "app.css"
    if app_css_src.exists():
        app_css_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(app_css_src, app_css_dst)

    proto_assets_src = ROOT / "prototype" / "assets"
    visual_precache: list[str] = []
    if proto_assets_src.exists():
        (SITE / "assets").mkdir(parents=True, exist_ok=True)
        for sf in sorted(proto_assets_src.glob("*")):
            if sf.is_file():
                shutil.copy2(sf, SITE / "assets" / sf.name)
                visual_precache.append(f"./assets/{sf.name}")

    shell_assets: list[str] = []
    if TEMPLATE.exists():
        html_txt = TEMPLATE.read_text(encoding="utf-8")
        if app_css_dst.exists():
            css_ver = content_ver(app_css_dst.read_text(encoding="utf-8"))
            css_url = f"./assets/app.css?v={css_ver}"
            html_txt = html_txt.replace('"./assets/app.css"', f'"{css_url}"')
            shell_assets.append(css_url)
        for fn in ("index.js", "indicators.js", "macro.js", "supplements.js", "panorama.js", "sectors.js", "sectors_ui.js", "events.js", "events_ui.js"):
            fp = data_out / fn
            ver = content_ver(fp.read_text(encoding="utf-8")) if fp.exists() else "0"
            url = f"./data/{fn}?v={ver}"
            html_txt = html_txt.replace(f'"./data/{fn}"', f'"{url}"')
            shell_assets.append(url)
        (SITE / "index.html").write_text(html_txt, encoding="utf-8")
    shell_ver = content_ver("|".join(shell_assets) + (SITE / "index.html").read_text(encoding="utf-8"))
    build_pwa_assets(shell_ver, ["./", "./index.html", *shell_assets, *visual_precache, "./icon.svg", "./icon-192.png", "./icon-512.png"])

    stats = {
        "site_dir": "site/",
        "documents": len(index_docs),
        "connected": connected_count,
        "articles": total_articles,
        "doc_links": len(doc_links),
        "tiers": dict(Counter(e["tier"] for e in doc_links)),
        "rel_kinds": dict(Counter(e["rel_kind"] for e in doc_links)),
        "idx_shards": len(idx_shards_meta),
        "idx_terms": sum(s["terms"] for s in idx_shards_meta),
        "idx_total_kb": round(sum(s["kb"] for s in idx_shards_meta), 1),
        "idx_max_shard_kb": max((s["kb"] for s in idx_shards_meta), default=0),
        "index_js_kb": round(len(index_js.encode("utf-8")) / 1024, 1),
        "indicator_records": ind_stats["records"],
        "indicator_decompositions": ind_stats["decompositions"],
        "provincial_closure_items": ind_stats.get("provincial_closures", 0),
        "supplement_items": sup_stats["items"],
        "supplement_docs": sup_stats["docs"],
        "supplement_images": sup_stats["images"],
        "macro_indicators": macro_stats["indicators"],
        "macro_regions": macro_stats["regions"],
        "sectors_l1": sec_stats["l1"],
        "sectors_matrix_cells": sec_stats["matrix_cells"],
        "sectors_columns": sec_stats["columns"],
        "sectors_projects": sec_stats["projects"],
        "sectors_evolution_regions": sec_stats["evolution_regions"],
        "sectors_js_kb": sec_stats["kb"],
        "events_records": ev_stats["events"],
        "events_briefs": ev_stats["briefs"],
        "events_js_kb": ev_stats["kb"],
    }
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
