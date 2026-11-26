/* EBF Daily Deals — service worker.
   Chrome will not offer to install a site without one. This stays
   deliberately thin: it serves the shell from cache only when the
   network fails, so deals are never shown from a stale cache. */

const SHELL = 'ebf-shell-v1';
const FALLBACK = '/index.html';

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll([FALLBACK])).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== SHELL).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== self.location.origin) return;

  /* Network first, always. Prices and deals must never come from cache.
     The cached shell is only a lifeline when the network is gone. */
  e.respondWith(
    fetch(req).catch(() => caches.match(req).then((hit) => hit || (req.mode === 'navigate' ? caches.match(FALLBACK) : undefined)))
  );
});

/* ------------------------------------------------------------------
   PRICE ALERTS — push notifications

   The sweep sends a JSON payload; this turns it into the notification a
   shopper actually sees. Keep it defensive: a push that arrives malformed
   must still show something rather than throw, because a service worker
   that throws inside a push event can have its subscription dropped by the
   browser.

   Safari 18.4+ can render a "declarative" push with no service worker code
   at all, and the sweep sends that shape too. This handler is what every
   other browser uses, and what Safari falls back to.
   ------------------------------------------------------------------ */
self.addEventListener('push', (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = {}; }

  // Declarative Web Push puts the same fields under notification{}.
  const n = d.notification || d;

  const title = n.title || 'Price drop on something you watch';
  const opts = {
    body: n.body || '',
    icon: n.icon || '/assets/logo-ebf-128.png',
    badge: n.badge || '/assets/logo-ebf-128.png',
    image: n.image || undefined,
    // Collapse repeats of the same product into one notification rather
    // than stacking them up on the lock screen.
    tag: n.tag || ('ebf-' + (n.product_key || Date.now())),
    renotify: false,
    requireInteraction: false,
    data: {
      url: (n.navigate || (n.data && n.data.url) || '/alerts.html'),
      product_key: n.product_key || (n.data && n.data.product_key) || ''
    }
  };
  e.waitUntil(self.registration.showNotification(title, opts));
});

self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const target = (e.notification.data && e.notification.data.url) || '/';
  e.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    // Reuse a tab that is already on the site instead of piling up new ones.
    for (const w of wins) {
      if (w.url.indexOf(self.location.origin) === 0 && 'focus' in w) {
        try { await w.navigate(target); } catch (err) { /* cross-origin target */ }
        return w.focus();
      }
    }
    if (self.clients.openWindow) return self.clients.openWindow(target);
  })());
});

/* The browser can retire a subscription on its own -- after a long idle
   period, or when the user clears site data. When that happens it fires
   this, and the old endpoint in our table is dead. Re-subscribe with the
   same key and tell the site, which saves the new endpoint next time a
   page is open. */
self.addEventListener('pushsubscriptionchange', (e) => {
  e.waitUntil((async () => {
    try {
      const old = e.oldSubscription || await self.registration.pushManager.getSubscription();
      const key = (old && old.options && old.options.applicationServerKey) || null;
      if (!key) return;
      const fresh = await self.registration.pushManager.subscribe({
        userVisibleOnly: true, applicationServerKey: key
      });
      const wins = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
      wins.forEach((w) => w.postMessage({ type: 'ebf-push-resubscribed', sub: fresh.toJSON() }));
    } catch (err) { /* nothing useful to do here */ }
  })());
});
