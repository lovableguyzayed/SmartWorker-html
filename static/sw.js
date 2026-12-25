// Bump this whenever the caching rules change. Bumping it also wipes every
// older cache on activate, which is how a device holding stale assets from a
// previous version gets cleaned out.
const CACHE_NAME = 'smartworker-v50';

// Only the sign-in screen is pre-cached: it is what every miss falls back to
// with no signal. Every /static/ URL carries a ?v= content stamp (see
// _stamp_static_url in app.py), so listing bare paths here would only download
// a second, unused copy of each asset. They are cached at runtime instead, by
// the first page that asks for them.
//
// It is kept only if it really is the sign-in screen. Somebody already signed
// in is sent from /login to their home screen, and storing that would put their
// figures behind the sign-in address, for the next person to open.
async function storeSignInScreen() {
  const fresh = await fetch('/login', { credentials: 'same-origin' });
  if (!fresh.ok || fresh.redirected) return;
  const cache = await caches.open(CACHE_NAME);
  await cache.put('/login', fresh);
}

// ignoreVary, because the page being opened and the copy stored here were asked
// for with different headers, and /login varies on them. Without it the copy is
// there and is never found.
function signInScreen() {
  return caches.match('/login', { ignoreVary: true });
}

// After a form submit (attendance, payroll, settings…) the next page loads
// must come from the network so the user sees their change. Outside that
// window, navigations are served cache-first for an instant native feel and
// silently revalidated in the background.
const MUTATION_WINDOW_MS = 15000;
let lastMutationAt = 0;

// Every address that signs somebody in or out. A cached page is keyed by its
// URL alone: the browser does not show a service worker the Cookie header, so
// `Vary: Cookie` never separates one person's /payroll from the next one's.
// On a phone two people share, whoever signed in second was shown the first
// one's workers and wages. So the pages are dropped whenever the person
// changes. tests/test_logout_cache.py checks this list against routes.py.
const SESSION_PATHS = [
  '/login', '/login/verify-otp', '/register', '/register/details',
  '/logout', '/account/delete', '/__setup'
];

// Goes up each time the person changes. A page asked for before the change can
// arrive after it, and must not be written back into the emptied cache.
let sessionEpoch = 0;

function changesSession(pathname) {
  return SESSION_PATHS.some((p) => pathname === p || pathname.startsWith(p + '/'));
}

self.addEventListener('install', (event) => {
  event.waitUntil(storeSignInScreen().catch(() => {}));
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

// The cache key for a page is its URL, but the language comes from the
// session, so after a language switch every cached page is in the old
// language. They would each be served stale once before the background
// revalidate landed. app.js tells us the moment it sees the language change;
// dropping the page entries costs one network load per screen and nothing else
// (static assets and photos are keyed by content and stay).
async function purgeCachedPages() {
  await dropPages();
  // Offline, the copy in the old language is still there and still works.
  await storeSignInScreen().catch(() => {});
}

// Everything that belongs to the person signed in: their pages, and the photos
// that came with them. The app's own files and the empty sign-in screen stay.
async function dropPages(photosToo) {
  const cache = await caches.open(CACHE_NAME);
  const keys = await cache.keys();
  await Promise.all(keys.map(async (request) => {
    const url = new URL(request.url);
    if (url.origin !== self.location.origin
        || url.pathname.startsWith('/static/uploads/')) {
      if (photosToo) await cache.delete(request);
      return;
    }
    if (url.pathname.startsWith('/static/') || url.pathname === '/login') return;
    await cache.delete(request);
  }));
}

async function forgetPerson() {
  sessionEpoch += 1;
  await dropPages(true);
}

// Emptied before the request, so a sign-out with no signal still leaves
// nothing behind, and again after it, for whatever the old session asked for
// while the answer was on its way.
async function changePerson(request) {
  await forgetPerson();
  const response = await fetch(request);
  await forgetPerson();
  // The browser follows the redirect to /login without asking this worker, so
  // the screen to fall back to with no signal has to be fetched here.
  if (new URL(request.url).pathname === '/logout') storeSignInScreen().catch(() => {});
  return response;
}

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'purge-pages') {
    event.waitUntil(purgeCachedPages());
  }
});

// Writes to the cache only if the person has not changed since `epoch`. The
// second look is for a change that lands while the cache is being written.
async function keep(request, copy, epoch) {
  if (epoch !== sessionEpoch) return;
  const cache = await caches.open(CACHE_NAME);
  if (epoch !== sessionEpoch) return;
  await cache.put(request, copy);
  if (epoch !== sessionEpoch) await cache.delete(request);
}

function cachePage(request, response, epoch) {
  // A page that used to open and is now answered by the sign-in screen means
  // the session ended without a sign-out: it expired, or the login was removed.
  if (response && response.redirected && epoch === sessionEpoch
      && new URL(response.url).pathname === '/login'
      && new URL(request.url).pathname !== '/login') {
    forgetPerson().catch(() => {});
    return response;
  }
  // Never cache auth redirects (e.g. /dashboard answered by /login) or errors
  if (!response || !response.ok || response.redirected) return response;
  // Nor a file. A backup kept here would be handed out again next month.
  if (/^attachment/i.test(response.headers.get('Content-Disposition') || '')) return response;
  keep(request, response.clone(), epoch).catch(() => {});
  return response;
}

self.addEventListener('fetch', (event) => {
  const { request } = event;

  const url = new URL(request.url);

  if (request.method !== 'GET') {
    lastMutationAt = Date.now();
    if (url.origin === self.location.origin && changesSession(url.pathname)) {
      event.respondWith(changePerson(request));
    }
    return; // POST/PUT/DELETE go straight to the network (offline-sync.js queues them)
  }

  // Whose page this is, decided when it is asked for, not when it arrives.
  const epoch = sessionEpoch;

  // The liveness probe must never be answered from cache. update.js compares
  // the build it reports against the build the open document came from, and a
  // cached answer is a stale build number — the one thing that comparison
  // cannot survive. Returning without respondWith leaves it to the browser,
  // which means the network, which is the only honest answer here.
  if (url.origin === self.location.origin && url.pathname === '/healthz') return;
  // Nor may "who is signed in, and with what token".
  if (url.origin === self.location.origin && url.pathname === '/api/session') return;

  // Supabase Storage images (worker photos, company logo): cache-first so
  // they render instantly and remain visible offline. Filenames are unique
  // per upload, so stale cache entries are never wrong.
  if (url.origin !== self.location.origin) {
    if (url.hostname.endsWith('.supabase.co')) {
      event.respondWith(
        caches.match(request).then((cached) =>
          cached || fetch(request).then((res) => {
            // Only cache successful image responses — never a 403/404 (e.g.
            // before Storage is configured), which would otherwise be served
            // as a permanently broken image even after the bucket is fixed.
            if (res && res.ok) {
              keep(request, res.clone(), epoch).catch(() => {});
            }
            return res;
          })
        )
      );
    }
    return; // other cross-origin requests (fonts) go straight to the network
  }

  // Static assets. Never cache errors — a 404 for an uploaded image (e.g.
  // wiped by a redeploy) must not be pinned in the cache, or the image stays
  // broken forever even after a successful re-upload.
  if (url.pathname.startsWith('/static/')) {
    const store = (res) => {
      if (res && res.ok) {
        const clone = res.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
      }
      return res;
    };

    // A stamped URL (?v=<content hash>) can only ever name one version of one
    // file, so serving it from cache forever is both safe and the fastest
    // thing we can do.
    if (url.searchParams.has('v')) {
      event.respondWith(
        caches.match(request).then((cached) => cached || fetch(request).then(store))
      );
      return;
    }

    // An unstamped URL is a path that could change under us — anything
    // referenced from inside a stylesheet or script rather than through
    // url_for. Serve the cached copy for speed but always refresh it in the
    // background, so a stale asset survives at most one load. Pure
    // cache-first here is what pinned a months-old custom.css on real
    // devices, leaving the calendar with no grid rules at all.
    event.respondWith(
      caches.match(request).then((cached) => {
        const fresh = fetch(request).then(store).catch(() => cached);
        return cached || fresh;
      })
    );
    return;
  }

  // SPA screen changes arrive as fetch() with Accept: text/html rather than
  // real navigations — treat both as page requests for instant cache serving.
  const isPageRequest = request.mode === 'navigate'
    || (request.headers.get('accept') || '').includes('text/html');
  const recentlyMutated = Date.now() - lastMutationAt < MUTATION_WINDOW_MS;

  // The sign-in screen carries a token for one session. A kept copy, opened
  // after that session is gone, refuses the first right password. It is kept
  // only for when there is no signal. Nor may what a deletion would destroy
  // be read off yesterday's copy. Nor a worker's form: it is sent back whole,
  // so a wage changed on another phone would be changed back by saving it.
  const alwaysAsk = url.pathname === '/login' || url.pathname === '/account/delete'
    || url.pathname === '/add_worker' || url.pathname.startsWith('/edit_worker/');
  if (isPageRequest && !recentlyMutated && !alwaysAsk) {
    // Instant open: serve cached page immediately, refresh cache in background
    event.respondWith(
      caches.match(request).then((cached) => {
        const network = fetch(request)
          .then((res) => cachePage(request, res, epoch))
          .catch(() => cached || signInScreen());
        if (cached) {
          event.waitUntil(network.catch(() => {}));
          return cached;
        }
        return network;
      })
    );
    return;
  }

  // Fresh-data path: network-first with cache fallback for offline
  event.respondWith(
    fetch(request)
      .then((res) => cachePage(request, res, epoch))
      .catch(() =>
        caches.match(request).then((cached) =>
          cached || signInScreen()
        )
      )
  );
});
