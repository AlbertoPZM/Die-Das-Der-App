// Guarda la app en el teléfono para que abra aunque la red falle.
// La página y la lista de audios se piden primero a internet (con límite de tiempo)
// y, si no llegan, se usa la copia guardada. Las fuentes se guardan la primera vez.
const CACHE = 'derdiedas-v1';
const CORE = ['./', './index.html', './audio/index.json'];
const TIMEOUT_MS = 3000;

self.addEventListener('install', (e) => {
  e.waitUntil(
    caches.open(CACHE)
      .then((c) => Promise.all(CORE.map((u) => c.add(u).catch(() => {}))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function networkFirst(req, cacheKey) {
  return caches.open(CACHE).then((cache) => {
    const fromNet = fetch(req).then((res) => {
      if (res && res.ok) cache.put(cacheKey || req, res.clone());
      return res;
    });
    const timeout = new Promise((resolve) => setTimeout(resolve, TIMEOUT_MS));
    return Promise.race([fromNet, timeout])
      .then((res) => res || cache.match(cacheKey || req).then((c) => c || fromNet))
      .catch(() => cache.match(cacheKey || req).then((c) => c || Response.error()));
  });
}

function cacheFirst(req) {
  return caches.open(CACHE).then((cache) =>
    cache.match(req).then((hit) =>
      hit ||
      fetch(req).then((res) => {
        if (res && (res.ok || res.type === 'opaque')) cache.put(req, res.clone());
        return res;
      })
    )
  );
}

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  // Fuentes de Google: se guardan la primera vez.
  if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    e.respondWith(cacheFirst(req));
    return;
  }
  if (url.origin !== self.location.origin) return;

  // La app misma.
  if (req.mode === 'navigate' || url.pathname.endsWith('/index.html') || url.pathname.endsWith('/')) {
    e.respondWith(networkFirst(req, './index.html'));
    return;
  }
  // Lista de grabaciones.
  if (url.pathname.endsWith('/audio/index.json')) {
    e.respondWith(networkFirst(req));
    return;
  }
  // Los mp3 no se tocan: Safari los pide por partes y es más seguro dejarlos pasar directo.
});
