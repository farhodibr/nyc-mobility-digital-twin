const CACHE = "nyc-driver-shell-v6";
const SHELL = ["driver.html", "driver.css?v=5", "driver.js?v=6", "driver.webmanifest", "driver-192.png", "driver-512.png"];
const assets = new Set(SHELL.map(path => new URL(path, self.registration.scope).pathname));
self.addEventListener("install", event => event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL))));
self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin || !assets.has(url.pathname)) return;
  event.respondWith(fetch(event.request).catch(async () =>
    (await caches.open(CACHE)).match(url.pathname, { ignoreSearch: true })));
});
