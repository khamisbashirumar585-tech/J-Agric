/* J-AGRIC AI service worker: lets the app open without internet.
 *  - Pages: network first, falling back to the last saved copy of the app.
 *  - Built files (/assets/...), icons: saved on first use and reused.
 *  - A few public lists the forms need (LGAs, wards, crops) are saved so forms still open offline.
 *  - Private data (anything with a sign-in) is NEVER saved here.
 * Bump VERSION to force phones to drop old copies. */
const VERSION = "v1";
const SHELL = `jagric-shell-${VERSION}`;
const PUBLIC_API = `jagric-public-${VERSION}`;
const PUBLIC_PATHS = [/\/locations\/lgas(\/[^/]+\/wards)?$/, /\/storage\/crops$/];

async function precache() {
  const cache = await caches.open(SHELL);
  await cache.addAll(["/", "/favicon.svg", "/manifest.webmanifest"]);
  try {
    // Every built file, so pages you have never opened still work offline. A failure here is not fatal.
    const list = await (await fetch("/precache.json", { cache: "no-store" })).json();
    await Promise.all(list.files.map((file) => cache.add(file).catch(() => undefined)));
  } catch (error) {
    /* the app still works; files are saved as they are used */
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(precache().then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => ![SHELL, PUBLIC_API].includes(key)).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

async function networkFirst(request, cacheName, fallbackKey) {
  const cache = await caches.open(cacheName);
  try {
    const response = await fetch(request);
    if (response.ok) cache.put(fallbackKey || request, response.clone());
    return response;
  } catch (error) {
    const cached = await cache.match(fallbackKey || request);
    if (cached) return cached;
    throw error;
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(SHELL);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) cache.put(request, response.clone());
  return response;
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);

  if (url.origin === self.location.origin) {
    if (request.mode === "navigate") {
      event.respondWith(networkFirst(request, SHELL, "/"));
      return;
    }
    if (url.pathname.startsWith("/api/") || url.pathname === "/health" || url.pathname === "/ready") {
      const isPublic = !request.headers.has("Authorization") && PUBLIC_PATHS.some((re) => re.test(url.pathname.replace(/^\/api/, "")));
      if (isPublic) event.respondWith(networkFirst(request, PUBLIC_API));
      return; // everything else goes straight to the network
    }
    if (url.pathname.startsWith("/assets/") || /\.(png|svg|webmanifest|ico|woff2?)$/.test(url.pathname)) {
      event.respondWith(cacheFirst(request));
    }
    return;
  }

  // A separate API server: save only the same public lists, and only when no sign-in is attached.
  const isPublic = !request.headers.has("Authorization") && PUBLIC_PATHS.some((re) => re.test(url.pathname));
  if (isPublic) event.respondWith(networkFirst(request, PUBLIC_API));
});
