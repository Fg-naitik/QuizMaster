/* Cache only versioned public assets. Authenticated pages and API responses are
   deliberately never cached, so a shared device cannot reveal private data. */
const STATIC_CACHE = "quizmaster-static-v1";
const STATIC_PREFIX = "/static/";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (event) => {
    const request = event.request;
    const url = new URL(request.url);
    if (request.method !== "GET" || url.origin !== self.location.origin || !url.pathname.startsWith(STATIC_PREFIX)) {
        return;
    }
    event.respondWith(
        caches.open(STATIC_CACHE).then((cache) =>
            cache.match(request).then((cached) => {
                const network = fetch(request).then((response) => {
                    if (response.ok) cache.put(request, response.clone());
                    return response;
                });
                return cached || network;
            })
        )
    );
});
