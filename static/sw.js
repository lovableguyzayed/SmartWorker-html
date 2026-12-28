// Bump this whenever the caching rules change. Bumping it also wipes every
// older cache on activate, which is how a device holding stale assets from a
// previous version gets cleaned out.
const CACHE_NAME = 'smartworker-v55';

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
  // To somebody put out it says so. The copy is shown again to whoever is in
  // by then, with no signal, and must not tell his phone to forget everything.
  const headers = new Headers(fresh.headers);
  headers.delete('X-Signed-Out');
  await cache.put('/login', new Response(await fresh.blob(), { headers }));
}

// ignoreVary, because the page being opened and the copy stored here were asked
// for with different headers, and /login varies on them. Without it the copy is
// there and is never found.
function signInScreen() {
  return caches.match('/login', { ignoreVary: true });
}

// The first screen of whoever is signed in, and those they work on. If one is
// here, somebody is signed in: pages go when they sign out.
const HOMES = ['/dashboard', '/me'];
const WORKPLACES = ['/attendance', '/scan', '/me/team'];

async function onPhone(screens) {
  const cache = await caches.open(CACHE_NAME);
  for (const screen of screens) {
    if (await cache.match(screen, { ignoreVary: true })) return screen;
  }
  return null;
}

// Asked for a screen this phone does not have, with no signal. It used to be
// the sign-in screen, which told somebody signed in that they were not.
async function nothingKept() {
  if (!(await onPhone([...HOMES, ...WORKPLACES]))) return signInScreen();
  return new Response(`<!doctype html><html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>SmartWorker</title>
<style>body{margin:0;min-height:100vh;display:flex;flex-direction:column;align-items:center;
justify-content:center;gap:16px;padding:24px;box-sizing:border-box;text-align:center;
font:18px/1.5 sans-serif;color:#1f2937;background:#f9fafb}p{margin:0}small{color:#4b5563}
a{display:block;width:100%;max-width:280px;padding:14px;box-sizing:border-box;border-radius:14px;
text-decoration:none;font-weight:600;border:2px solid #0062CC;color:#0062CC}
a:first-of-type{background:#0062CC;color:#fff}</style></head><body>
<p>इंटरनेट नहीं है। यह स्क्रीन अभी इस फ़ोन में नहीं है।<br>
<small>No internet. This screen is not on this phone yet.</small></p>
<a href="/">होम / Home</a><a href="">फिर कोशिश करें / Try again</a></body></html>`,
    { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8', 'X-Not-On-Phone': '1' } });
}

// After a form submit (attendance, payroll, settings…) the next page loads
// must come from the network so the user sees their change. Outside that
// window, navigations are served cache-first for an instant native feel and
// silently revalidated in the background.
const MUTATION_WINDOW_MS = 15000;
// But not for ever. After this long on a slow line the kept screen is shown,
// and the server's replaces it when it comes.
const WAIT_FOR_FRESH_MS = 4000;
let lastMutationAt = 0;

// Every address that signs somebody in or out. A cached page is keyed by its
// URL alone: the browser does not show a service worker the Cookie header, so
// `Vary: Cookie` never separates one person's /payroll from the next one's.
// On a phone two people share, whoever signed in second was shown the first
// one's workers and wages. So the pages are dropped whenever the person
// changes. tests/test_logout_cache.py checks this list against routes.py.
const SESSION_PATHS = [
  '/login', '/login/verify-otp', '/register', '/register/details',
  '/logout', '/api/sign_out', '/account/delete', '/__setup'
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
    // The kept answers go with the kept pages: what an older version let
    // somebody see should not stay on his phone.
    caches.keys().then((keys) => {
      const old = keys.filter((k) => k !== CACHE_NAME && k !== OWED);
      return Promise.all(old.map((k) => caches.delete(k)).concat(old.length ? [forgetKept()] : []));
    })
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
  await forgetKept();
}

// The answers kept by onphone.js. Entries still to be sent are in another
// database, and stay.
function forgetKept() {
  return new Promise((resolve) => {
    const open = indexedDB.open('smartworker-keep', 1);
    open.onupgradeneeded = () => open.result.createObjectStore('keep', { keyPath: 'key' });
    open.onerror = () => resolve();
    open.onsuccess = () => {
      const tx = open.result.transaction('keep', 'readwrite');
      tx.objectStore('keep').clear();
      tx.oncomplete = tx.onerror = () => { open.result.close(); resolve(); };
    };
  });
}

// The daily copies of the business (backupcopy.js). They go when somebody signs
// out or deletes the account, or is turned out by a new password, and not when a
// session merely ends: a server that has lost everything ends every session, and
// that is the day they are for.
function forgetCopies() {
  return new Promise((resolve) => {
    const gone = indexedDB.deleteDatabase('smartworker-backup');
    gone.onsuccess = gone.onerror = gone.onblocked = () => resolve();
  });
}

// A sign-out is written down here first and then told to the server. With no
// signal the server did not hear of it, and the cookie that signs this phone in
// is out of this worker's reach: whoever opened the app when the signal was back
// was the owner again. So it is owed until the server says that nobody is signed
// in, and is settled before anything else is asked. In a store of its own: the
// others are emptied, and a new version of this file throws them away.
const OWED = 'smartworker-owed';
const SETTLE_MS = 6000;
let owed;                         // a promise of yes or no, once it was looked up
let settling = null;
let notHeardAt = 0;

function signOutOwed() {
  owed = owed || caches.has(OWED);
  return owed;
}

async function oweSignOut() {
  await (await caches.open(OWED)).put('/logout', new Response(''));
  owed = Promise.resolve(true);
}

// One at a time, and given up after a while: a sign-out that was still on its way
// when the next one had signed in would be theirs.
function settleSignOut() {
  if (!settling) {
    const stop = new AbortController();
    const late = setTimeout(() => stop.abort(), SETTLE_MS);
    settling = tellSignOut(stop.signal).catch((why) => { notHeardAt = Date.now(); throw why; })
      .finally(() => { clearTimeout(late); settling = null; });
  }
  return settling;
}

async function tellSignOut(signal) {
  const res = await fetch('/api/sign_out', {
    method: 'POST', credentials: 'same-origin', headers: { 'X-Sign-Out': '1' }, signal });
  if (!res.ok || !(await res.json()).success) throw new TypeError('not signed out');
  await caches.delete(OWED);
  owed = Promise.resolve(false);
}

// Every screen, and every sign-in, is asked for through here. The sign-in screen
// comes right after a sign-out nobody heard: the one kept here, not a second wait.
async function ask(request) {
  if (await signOutOwed()) {
    if (request.method === 'GET' && Date.now() - notHeardAt < 3000) throw new TypeError('no answer just now');
    await settleSignOut();
  }
  return fetch(request);
}

// Emptied before the request, so a sign-out with no signal still leaves
// nothing behind, and again after it, for whatever the old session asked for
// while the answer was on its way.
async function changePerson(request) {
  const path = new URL(request.url).pathname;
  const leaving = ['/logout', '/account/delete'].includes(path);
  if (path === '/logout') await oweSignOut();
  await forgetPerson();
  if (leaving) await forgetCopies();
  const response = path === '/logout'
    ? await settleSignOut().catch(() => {}).then(() => Response.redirect('/login', 303))
    : await ask(request);
  await forgetPerson();
  if (leaving) await forgetCopies();
  // The browser follows the redirect to /login without asking this worker, so
  // the screen to fall back to with no signal has to be fetched here.
  if (path === '/logout') storeSignInScreen().catch(() => {});
  return response;
}

self.addEventListener('message', (event) => {
  if (!event.data) return;
  if (event.data.type === 'purge-pages') event.waitUntil(purgeCachedPages());
  // Heard by the page, in an answer that does not come through here.
  if (event.data.type === 'signed-out') event.waitUntil(forgetAll(true));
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

// A page that used to open and is now answered by the sign-in screen means the
// session ended without a sign-out: it expired, or the login was removed. The
// sign-in screen itself says it when somebody was turned out.
function signedOut(request, response) {
  if (!response || response.type === 'opaqueredirect') return false;
  return putOut(response)
    || (response.redirected && new URL(response.url).pathname === '/login' && new URL(request.url).pathname !== '/login');
}

function putOut(response) {
  return Boolean(response.headers.get('X-Signed-Out'));
}

// Turned out by a new password, or switched off: on a phone that was lost the
// kept copies of the business must not outlive it. What is on the screen was
// kept too, so every window is told to leave it (onphone.js).
async function forgetAll(copiesToo) {
  await forgetPerson();
  if (copiesToo) await forgetCopies();
  const open = await self.clients.matchAll({ type: 'window' });
  open.forEach((client) => client.postMessage({ type: 'signed-out' }));
}

function cachePage(request, response, epoch) {
  if (epoch === sessionEpoch && signedOut(request, response)) {
    forgetAll(putOut(response)).catch(() => {});
    return response;
  }
  // Never cache auth redirects (e.g. /dashboard answered by /login) or errors
  if (!response || !response.ok || response.redirected) return response;
  // Nor a file. A backup kept here would be handed out again next month.
  if (/^attachment/i.test(response.headers.get('Content-Disposition') || '')) return response;
  keepPage(request, response.clone(), epoch).catch(() => {});
  return response;
}

// With the time by this phone's clock, so the screen can tell how old it is.
async function keepPage(request, copy, epoch) {
  const headers = new Headers(copy.headers);
  headers.set('X-Kept-At', String(Date.now()));
  await keep(request, new Response(await copy.blob(),
    { status: copy.status, statusText: copy.statusText, headers }), epoch);
}

// What differs between two copies of a screen that say the same thing.
function withoutTokens(html) {
  return html.replace(/nonce="[^"]*"|data-drawn="[^"]*"/g, '')
    .replace(/(csrf[-_]token"[^>]*(?:value|content)=")[^"]*/gi, '$1')
    .replace(/(CSRF\w*\s*=\s*["'])[^"']*/g, '$1');
}

// The kept screen is up; the server's has arrived behind it. If it says
// something else, the screen is told, and shows it (onphone.js).
async function keepAndTell(event, old, answer, epoch) {
  // The app is started, or opened from a link: the browser follows a redirect
  // by itself then, and this worker learns only that there was one. Asked again
  // the way a screen change asks, to learn where it leads: a phone turned out by
  // a new password opened on the kept screens, with nobody the wiser.
  const fresh = answer && answer.type === 'opaqueredirect'
    ? await fetch(event.request.url, { credentials: 'same-origin', headers: { Accept: 'text/html' } }) : answer;
  if (signedOut(event.request, fresh)) {
    if (epoch === sessionEpoch) await forgetAll(putOut(fresh));
    // This one was perhaps not open yet when all of them were told.
    await tell(event, { type: 'signed-out' });
    return;
  }
  if (!fresh || !fresh.ok || fresh.redirected) { cachePage(event.request, fresh, epoch); return; }
  const [before, after] = await Promise.all([old.text(), fresh.clone().text()]);
  if (withoutTokens(before) === withoutTokens(after)) {
    cachePage(event.request, fresh, epoch);
    return;
  }
  await keepPage(event.request, fresh, epoch);
  if (epoch === sessionEpoch) await tell(event, { type: 'page-fresh', url: event.request.url });
}

async function tell(event, message) {
  // A screen just being opened is not there to be told for a moment.
  for (let i = 0; i < 20; i += 1) {
    const id = event.resultingClientId || event.clientId;
    const client = id && await self.clients.get(id);
    if (client) { client.postMessage(message); return; }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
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
  // Nor anything else that is an answer and not a screen. onphone.js keeps the
  // few that are needed with no signal, where the page can say they are old.
  if (url.origin === self.location.origin && url.pathname.startsWith('/api/')) return;

  // Supabase Storage images (worker photos, company logo): cache-first so
  // they render instantly and remain visible offline. Filenames are unique
  // per upload, so stale cache entries are never wrong.
  if (url.origin !== self.location.origin) {
    if (url.hostname.endsWith('.supabase.co')) {
      event.respondWith(
        caches.match(request).then((cached) =>
          // Asked for with CORS, which the bucket allows: the way an <img> asks,
          // the answer is sealed, "ok" is never true, and no photo was ever kept.
          cached || fetch(request.url, { mode: 'cors', credentials: 'omit' })
            .catch(() => fetch(request)).then((res) => {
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
  // The address the app is opened at. Whoever is signed in goes straight to
  // their first screen, off the phone; the server is asked behind it. With no
  // signal and that one not here, to one they can work on.
  if (isPageRequest && url.pathname === '/') {
    event.respondWith(onPhone(HOMES).then((home) => (home
      ? Response.redirect(home, 302)
      : ask(request).then((res) => cachePage(request, res, epoch)).catch(async () => {
        const other = await onPhone(WORKPLACES);
        return other ? Response.redirect(other, 302) : nothingKept();
      }))));
    return;
  }

  // Fetched ahead for later (wholeapp.js): from the server, whatever is here.
  if (request.headers.get('X-For-Phone')) {
    event.respondWith(ask(request).then((res) => {
      if (res && res.ok && !res.redirected && epoch === sessionEpoch) {
        event.waitUntil(keepPage(request, res.clone(), epoch).catch(() => {}));
        return res;
      }
      return cachePage(request, res, epoch);
    }));
    return;
  }

  const alwaysAsk = url.pathname === '/login' || url.pathname === '/account/delete'
    || url.pathname.startsWith('/edit_worker/');
  // The form of a new worker is asked for, but not for ever: he can be added
  // with no signal (offline-sync.js), so on a line that carries nothing too.
  if (isPageRequest && !recentlyMutated && !alwaysAsk && url.pathname !== '/add_worker') {
    // Instant open: serve cached page immediately, refresh cache in background
    event.respondWith(
      caches.match(request).then((cached) => {
        if (cached) {
          const old = cached.clone();
          event.waitUntil(ask(request)
            .then((res) => keepAndTell(event, old, res, epoch)).catch(() => {}));
          return cached;
        }
        return ask(request).then((res) => cachePage(request, res, epoch)).catch(nothingKept);
      })
    );
    return;
  }

  if (isPageRequest && !alwaysAsk) {
    event.respondWith(caches.match(request).then((cached) => {
      const network = ask(request);
      if (!cached) return network.then((res) => cachePage(request, res, epoch)).catch(nothingKept);
      const old = cached.clone();
      return new Promise((resolve) => {
        let shown = false;
        const show = (res) => { shown = true; resolve(res); };
        const timer = setTimeout(() => show(cached), WAIT_FOR_FRESH_MS);
        event.waitUntil(network.then((res) => {
          clearTimeout(timer);
          if (shown) return keepAndTell(event, old, res, epoch);
          return show(cachePage(request, res, epoch));
        }).catch(() => { clearTimeout(timer); if (!shown) show(cached); }));
      });
    }));
    return;
  }

  // Fresh-data path: network-first with cache fallback for offline
  event.respondWith(
    ask(request)
      .then((res) => cachePage(request, res, epoch))
      .catch(() =>
        caches.match(request).then((cached) =>
          cached || (url.pathname === '/login' ? signInScreen()
            : isPageRequest ? nothingKept() : Response.error())
        )
      )
  );
});
