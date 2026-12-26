// オフライン対応（PWA）の Service Worker。
// 本体は index.html 1ファイルに問題・解説・カードまで入っているので、
// それをキャッシュすれば学習機能のほぼ全部がオフラインで動く。
// 学習記録は localStorage にあるため、ここでは扱わない。
// Firebase（ログイン・同期・参考書）と外部リンクはオンライン専用のまま。
//
// 更新のしかた: 画面はキャッシュからすぐ出し、裏で新しい index.html を
// 取りに行く（stale-while-revalidate）。内容が変わっていたらページへ知らせ、
// 利用者が再読み込みしたときに新しい版になる。sw.js 自体を変えたときは
// VERSION を上げること（古いキャッシュは activate で消える）。
const VERSION = "v1";
const APP_CACHE = `saa-study-app-${VERSION}`;
const FONT_CACHE = `saa-study-fonts-${VERSION}`;

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(APP_CACHE)
      .then((cache) => cache.add("./"))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys
          .filter((key) => key.startsWith("saa-study-") && key !== APP_CACHE && key !== FONT_CACHE)
          .map((key) => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);

  // Google Fonts は一度読めたらキャッシュから出す（オフラインでも字形を保つ）。
  // 読めなかったときは CSS のローカルフォント指定にフォールバックする。
  if (url.hostname === "fonts.googleapis.com" || url.hostname === "fonts.gstatic.com") {
    event.respondWith(cacheFirst(request, FONT_CACHE));
    return;
  }

  // 画面遷移（/saa-study/ と index.html）だけを扱う。index.local.html など別の
  // ページ、アイコン、Firebase など外部への通信には触らない。
  if (request.mode === "navigate" && url.origin === self.location.origin
      && (url.pathname.endsWith("/") || url.pathname.endsWith("/index.html"))) {
    event.respondWith(appShell(event));
  }
});

async function cacheFirst(request, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) {
    await cache.put(request, response.clone());
  }
  return response;
}

// アプリ本体（index.html）。キャッシュがあれば即座に返し、裏で更新を確認する。
async function appShell(event) {
  const cache = await caches.open(APP_CACHE);
  const shellUrl = new URL("./", self.registration.scope).href;
  const cached = await cache.match(shellUrl, { ignoreSearch: true });

  const update = (async () => {
    try {
      const response = await fetch(shellUrl, { cache: "no-cache" });
      if (!response.ok) return null;
      // GitHub Pages の ETag は中身が同じでも配信のたびに変わるので、本文で比べる
      const changed = cached && await (await cache.match(shellUrl)).text() !== await response.clone().text();
      await cache.put(shellUrl, response.clone());
      if (changed) {
        const clients = await self.clients.matchAll({ type: "window" });
        for (const client of clients) client.postMessage({ type: "SAA_APP_UPDATED" });
      }
      return response;
    } catch (e) {
      console.warn("新しい版を確認できませんでした（オフラインか、保存の失敗）：", e);
      return null; // キャッシュで続行する
    }
  })();

  if (cached) {
    event.waitUntil(update);
    return cached;
  }
  const response = await update;
  if (response) return response;
  return new Response(
    "オフラインのため読み込めませんでした。一度オンラインで開くと、次からはオフラインでも使えます。",
    { status: 503, headers: { "Content-Type": "text/plain; charset=utf-8" } }
  );
}
