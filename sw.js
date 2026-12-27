/* MacroDesk · Small Cap — Service Worker
 * Lot A : installable + hors-ligne.  Squelette push prêt pour le Lot B.
 * Stratégie :
 *   - pages HTML  -> network-first (toujours la dernière version, fallback cache hors-ligne)
 *   - data/*.json -> network-first (données fraîches, fallback dernier cache)
 *   - icônes/CSS/fonts -> cache-first (rapide)
 * Une seule copie par fichier (27/12/2026). Avant, elle était rangée sous l'adresse entière : une page
 * qui lit « data/x.json?t=<heure> » en laissait une de plus à chaque ouverture, jamais relue ni effacée.
 */
// VERSION nomme la réserve : la changer jette tout, y compris le moteur PDF des rapports et la page du
// GRC gardée hors ligne. Ne pas y toucher pour une simple retouche de ce fichier.
const VERSION = 'macrodesk-v4-2026-07-20';
const SHELL = 'shell-' + VERSION;
const RUNTIME = 'runtime-' + VERSION;

// App shell des 5 pages Small Cap (chemins relatifs au scope /macrodesks/)
const SHELL_ASSETS = [
  'smallcap.html',
  'decouvertes.html',
  'moniteur.html',
  'validateur.html',
  'portfolio.html',
  'smallcap_guide.html',
  'split.html',
  'manifest.json',
  'icons/icon-192.png',
  'icons/icon-512.png',
  'icons/icon-192-maskable.png',
  'icons/icon-512-maskable.png',
  'icons/apple-touch-icon.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL).then((cache) =>
      // addAll échoue en bloc si une ressource manque -> on tolère les absences
      Promise.allSettled(SHELL_ASSETS.map((url) => cache.add(url)))
    ).then(() => self.skipWaiting())
  );
});

// La réserve est commune à tout le site : on n'efface que NOS anciennes versions, jamais celle d'une
// autre appli (« Rapports terrain » garde la sienne, terrain-v1, pour s'ouvrir sans réseau).
const A_NOUS = /^(shell|runtime)-macrodesk-/;

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys.filter((k) => A_NOUS.test(k) && k !== SHELL && k !== RUNTIME).map((k) => caches.delete(k))
      )
    ).then(() => self.clients.claim())
  );
  menage();   // hors de waitUntil : tant que « activate » dure, le navigateur retient toutes les pages
});

function isHTML(req) {
  return req.mode === 'navigate' ||
    (req.headers.get('accept') || '').includes('text/html');
}
function isData(url) {
  return url.pathname.includes('/data/') && url.pathname.endsWith('.json');
}

// Le site est statique : la même page est servie quel que soit ce qui suit « ? ».
function sansParametre(url) {
  return url.origin + url.pathname;
}

/* Efface les copies en trop laissées du 20/07 au 27/12/2026. Une par une, pour que les pages ouvertes
   pendant ce temps passent entre deux. Interrompu, il reprend à l'ouverture suivante. */
let enMenage = null;
function menage() {
  return enMenage || (enMenage = (async () => {
    const donnees = await caches.open(RUNTIME);
    for (const r of await donnees.keys()) {
      const url = new URL(r.url);
      if (url.search && isData(url)) await donnees.delete(r);
    }
    const pages = await caches.open(SHELL);
    for (const r of (await pages.keys()).reverse()) {   // la plus récente d'abord
      const url = new URL(r.url);
      if (!url.search) continue;
      const page = sansParametre(url);
      const copie = await pages.match(r);
      if (copie && !(await pages.match(page))) await pages.put(page, copie);
      await pages.delete(r);
    }
  })().catch(() => { enMenage = null; }));
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  // Pages HTML : réseau d'abord, cache en secours (hors-ligne)
  if (isHTML(req)) {
    const page = sansParametre(url);
    event.waitUntil(menage());
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {   // une page d'erreur ne remplace pas la bonne copie
            const copy = res.clone();
            caches.open(SHELL).then((c) => c.put(page, copy));
          }
          return res;
        })
        .catch(() => caches.match(page).then((r) => r || caches.match('smallcap.html')))
    );
    return;
  }

  // Données JSON : réseau d'abord, dernier cache en secours
  if (isData(url)) {
    // « ?t=… » : adresse à usage unique, sa copie ne resservirait jamais. On laisse passer sans rien garder.
    if (url.search) return;
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(RUNTIME).then((c) => c.put(req, copy));
          }
          return res;
        })
        .catch(() => caches.match(req))
    );
    return;
  }

  // Icônes, CSS, polices (même origine ou CDN) : cache d'abord
  event.respondWith(
    caches.match(req).then((cached) => {
      if (cached) return cached;
      return fetch(req).then((res) => {
        if (res && res.status === 200 && (url.origin === location.origin || req.url.startsWith('https://cdn.') || req.url.includes('fonts.g'))) {
          const copy = res.clone();
          caches.open(RUNTIME).then((c) => c.put(req, copy));
        }
        return res;
      }).catch(() => cached);
    })
  );
});

/* ───────── Squelette notifications (activé au Lot B) ───────── */
self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = { body: event.data && event.data.text() }; }
  const title = data.title || 'MacroDesk — alerte';
  const options = {
    body: data.body || '',
    icon: 'icons/icon-192.png',
    badge: 'icons/icon-192.png',
    tag: data.tag || 'macrodesk',
    data: { url: data.url || 'moniteur.html' },
    requireInteraction: data.urgent === true   // 🔴 SORTIR reste affiché
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const target = (event.notification.data && event.notification.data.url) || 'smallcap.html';
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        if (client.url.includes(target) && 'focus' in client) return client.focus();
      }
      if (self.clients.openWindow) return self.clients.openWindow(target);
    })
  );
});
