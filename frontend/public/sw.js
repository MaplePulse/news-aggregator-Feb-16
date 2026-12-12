// Keeps only an offline copy of the home page. Everything else, including
// manifest.webmanifest and the icons, always comes from the network, so
// changes to the app's name or icon reach phones that visited before.
// Changing CACHE_NAME makes every phone delete its old caches on update.
const CACHE_NAME = "rpn-offline-v3";
const OFFLINE_URL = "/";

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.add(OFFLINE_URL))
  );
  // Activate new SW as soon as it's installed
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      // Delete every old cache, including the one that held the old manifest
      const keys = await caches.keys();
      await Promise.all(keys.map((k) => (k === CACHE_NAME ? null : caches.delete(k))));

      // Take control immediately
      await self.clients.claim();
    })()
  );
});

self.addEventListener("fetch", (event) => {
  // Only page loads are handled: try the network, fall back to the cached
  // home page if offline. Other requests are left to the browser as normal.
  if (event.request.mode !== "navigate") return;

  event.respondWith(
    (async () => {
      try {
        return await fetch(event.request);
      } catch {
        const cached = await caches.match(OFFLINE_URL);
        return cached || new Response("Offline", { status: 200, headers: { "Content-Type": "text/plain" } });
      }
    })()
  );
});
