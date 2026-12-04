/*
 * ClipDrop Service Worker（手写，不使用 vite-plugin-pwa）
 * - 预缓存应用外壳
 * - 运行时缓存带哈希的 /assets/*
 * - 绝不拦截或缓存 /api/ 下的任何请求（API 与视频文件都不缓存）
 */

const VERSION = 'clipdrop-v1';
const SHELL_CACHE = `${VERSION}-shell`;
const ASSET_CACHE = `${VERSION}-assets`;

const SHELL_URLS = [
  '/',
  '/index.html',
  '/manifest.webmanifest',
  '/favicon.svg',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/icon-maskable-512.png',
  '/icons/apple-touch-icon.png',
  '/privacy.html',
  '/terms.html',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL_URLS))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== SHELL_CACHE && key !== ASSET_CACHE)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

function isCacheable(response) {
  return (
    response.status === 200 &&
    response.type === 'basic' &&
    !response.headers.has('Content-Range')
  );
}

async function cacheFirst(request, cacheName) {
  const cached = await caches.match(request);
  if (cached) return cached;

  const response = await fetch(request);
  if (isCacheable(response)) {
    const cache = await caches.open(cacheName);
    await cache.put(request, response.clone());
  }
  return response;
}

async function handleNavigate(request) {
  try {
    // no-store: a redeploy must never be masked by the browser HTTP cache, and
    // a revalidated 304 must not be mistaken for a usable response.
    const response = await fetch(request, { cache: 'no-store' });
    if (response.ok) {
      const url = new URL(request.url);
      if (SHELL_URLS.includes(url.pathname)) {
        const cache = await caches.open(SHELL_CACHE);
        const key = url.pathname === '/' ? '/index.html' : url.pathname;
        await cache.put(key, response.clone());
      }
      return response;
    }
  } catch {
    // 离线：回退到缓存
  }

  const cached = await caches.match(request, { ignoreSearch: true });
  if (cached) return cached;

  const shell = await caches.match('/index.html');
  if (shell) return shell;

  return new Response('当前没有网络连接，请联网后重试。', {
    status: 503,
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
}

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/')) return;

  if (request.mode === 'navigate') {
    event.respondWith(handleNavigate(request));
    return;
  }

  if (url.pathname.startsWith('/assets/')) {
    event.respondWith(cacheFirst(request, ASSET_CACHE));
    return;
  }

  if (SHELL_URLS.includes(url.pathname)) {
    event.respondWith(cacheFirst(request, SHELL_CACHE));
  }
});
