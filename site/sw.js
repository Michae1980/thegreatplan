// 由 scripts/build_site.py 生成，勿手改。
// 缓存策略：
//   页面（HTML）           网络优先，离线回退缓存
//   带 ?v= 的数据与分片     缓存优先（版本号=内容哈希，内容不变即永久命中）
//   其余同源静态资源       先返回缓存、后台更新（stale-while-revalidate）
//   图片                   缓存优先，最多保留 IMG_LIMIT 张
const SHELL = "tgp-shell-f179cb98e5";
const DATA = "tgp-data-v1";
const IMG = "tgp-img-v1";
const IMG_LIMIT = 160;
const PRECACHE = ["./", "./index.html", "./assets/app.css?v=d9755ffb9e", "./data/index.js?v=62c5882c55", "./data/indicators.js?v=077a8e9f3e", "./data/macro.js?v=561b74a4ca", "./data/supplements.js?v=c4c5587cdd", "./data/panorama.js?v=c6c8f7bab0", "./data/sectors.js?v=4a303fc460", "./data/sectors_ui.js?v=7b481abd3f", "./data/events.js?v=52a4c1edfa", "./data/events_ui.js?v=479e919c70", "./assets/bg-dark.webp", "./assets/bg-light.webp", "./assets/brand-mark.png", "./icon.svg", "./icon-192.png", "./icon-512.png"];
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
