const CACHE_NAME = 'ces-sarom-salas-v4';
const APP_SHELL = ['/', '/index.html', '/logo-ces.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // NetworkOnly para chamadas de API e healthcheck (nunca servir respostas falsas em cache)
  if (url.pathname.startsWith('/api/') || url.pathname === '/health' || url.pathname.startsWith('/hikvision/')) {
    return;
  }

  if (request.method !== 'GET') {
    return;
  }

  // Navegação SPA (/salas, /salas/grade, etc.): rede primeiro com fallback offline para index.html
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((resp) => {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put('/index.html', clone));
          return resp;
        })
        .catch(() => caches.match('/index.html'))
    );
    return;
  }

  // Assets estáticos (JS, CSS, fontes, imagens): CacheFirst com atualização em background
  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) {
        return cached;
      }
      return fetch(request).then((resp) => {
        if (resp && resp.status === 200 && url.origin === self.location.origin) {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
        }
        return resp;
      });
    })
  );
});
