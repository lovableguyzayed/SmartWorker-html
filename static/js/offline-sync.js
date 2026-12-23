const SW_DB_NAME = 'smartworker-offline';
const SW_DB_VERSION = 1;
const SW_STORE = 'sync-queue';

function openSyncDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(SW_DB_NAME, SW_DB_VERSION);
    req.onupgradeneeded = (e) => {
      const db = e.target.result;
      if (!db.objectStoreNames.contains(SW_STORE)) {
        db.createObjectStore(SW_STORE, { keyPath: 'id', autoIncrement: true });
      }
    };
    req.onsuccess = (e) => resolve(e.target.result);
    req.onerror = reject;
  });
}

/* A number for every entry, the same on every attempt to send it.
 *
 * The server can save a payment and the answer still be lost: the signal goes,
 * or the app is closed or reopened in that moment. The phone cannot tell that
 * from "it never arrived", so it sends again — and the payment was recorded
 * twice, on about one reopening in three when measured. The server keeps the
 * number next to the entry and turns a second copy away (_write_only_once in
 * routes.py). */
const ONCE_HEADER = 'X-Once';

function newRef() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

async function queueRequest(url, method, body, description, ref) {
  const db = await openSyncDB();
  return new Promise((resolve) => {
    const tx = db.transaction(SW_STORE, 'readwrite');
    tx.objectStore(SW_STORE).add({
      url, method, body, description, timestamp: Date.now(), ref: ref || newRef()
    });
    tx.oncomplete = resolve;
  });
}

async function getQueuedItems() {
  const db = await openSyncDB();
  return new Promise((resolve) => {
    const tx = db.transaction(SW_STORE, 'readonly');
    const req = tx.objectStore(SW_STORE).getAll();
    req.onsuccess = (e) => resolve(e.target.result);
    req.onerror = () => resolve([]);
  });
}

async function deleteQueuedItem(id) {
  const db = await openSyncDB();
  return new Promise((resolve) => {
    const tx = db.transaction(SW_STORE, 'readwrite');
    tx.objectStore(SW_STORE).delete(id);
    tx.oncomplete = resolve;
  });
}

async function updateOfflineUI() {
  const items = await getQueuedItems();
  const count = items.length;
  const isOnline = navigator.onLine;

  const indicator = document.getElementById('offline-indicator');
  const statusText = document.getElementById('offline-status-text');
  const pendingBadge = document.getElementById('pending-sync-badge');

  if (!indicator) return;

  if (!isOnline) {
    indicator.className = 'fixed top-0 left-0 right-0 z-50 bg-red-600 text-white text-center text-xs py-1.5 px-3 flex items-center justify-center gap-2';
    statusText.textContent = count > 0
      ? `Offline — ${count} item${count > 1 ? 's' : ''} waiting to sync`
      : 'You are offline — data will sync when connected';
    indicator.classList.remove('hidden');
  } else if (count > 0) {
    indicator.className = 'fixed top-0 left-0 right-0 z-50 bg-yellow-500 text-white text-center text-xs py-1.5 px-3 flex items-center justify-center gap-2';
    statusText.textContent = `Syncing ${count} pending item${count > 1 ? 's' : ''}...`;
    indicator.classList.remove('hidden');
  } else {
    indicator.classList.add('hidden');
  }

  if (pendingBadge) {
    pendingBadge.textContent = count;
    pendingBadge.classList.toggle('hidden', count === 0);
  }
}

function withCurrentCsrf(body) {
  const meta = document.querySelector('meta[name=csrf-token]');
  if (!meta) return body;
  const params = new URLSearchParams(body || '');
  params.set('csrf_token', meta.getAttribute('content'));
  return params.toString();
}

/* One drain at a time, and never two.
 *
 * Two 'online' events arriving close together — a phone finding the
 * network, flapping, and finding it again, or the event racing the sync
 * that DOMContentLoaded starts — had both handlers reach getQueuedItems()
 * before either had deleted anything. Both read the same row, both posted
 * it, both succeeded, and the item was written twice: a worker marked
 * present twice, or a wage payment recorded twice. Then both deleted it,
 * so the queue looked correct afterwards and nothing said otherwise.
 *
 * Found by tests/test_offline_queue.py, which fires the event by hand on
 * top of the browser's own and asserts the row lands exactly once.
 *
 * `again` covers the honest case for a second run: something queued while
 * a drain was in flight. It runs after, rather than alongside.
 */
let draining = false;
let drainAgain = false;

async function syncPendingItems() {
  if (!navigator.onLine) return;
  if (draining) { drainAgain = true; return; }
  draining = true;
  try {
    await drainQueue();
    while (drainAgain) {
      drainAgain = false;
      await drainQueue();
    }
  } finally {
    draining = false;
    drainAgain = false;
  }
}

async function drainQueue() {
  const items = await getQueuedItems();
  let synced = 0;

  for (const item of items) {
    try {
      // The token captured when the request was queued may be hours old by
      // the time the signal returns; swap in the one this page holds.
      const body = withCurrentCsrf(item.body);
      const res = await fetch(item.url, {
        method: item.method,
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded',
          // Entries queued before they carried a number get one made of what
          // was stored with them, so it is still the same on every attempt.
          [ONCE_HEADER]: item.ref || `old-${item.timestamp}-${item.id}`
        },
        body: body,
        credentials: 'same-origin'
      });
      if (res.ok || res.redirected || res.status === 302) {
        await deleteQueuedItem(item.id);
        synced++;
      }
    } catch (err) {
      break;
    }
  }

  await updateOfflineUI();

  if (synced > 0) {
    showSyncToast(`${synced} item${synced > 1 ? 's' : ''} synced to server successfully!`, 'success');
  }
}

function showSyncToast(message, type = 'info') {
  const colors = { success: 'bg-green-600', warning: 'bg-yellow-600', info: 'bg-blue-600', error: 'bg-red-600' };
  const toast = document.createElement('div');
  toast.className = `fixed bottom-6 left-1/2 transform -translate-x-1/2 ${colors[type] || colors.info} text-white text-sm px-5 py-3 rounded-xl shadow-lg z-50 flex items-center gap-2 transition-all`;
  toast.innerHTML = `<i class="fas fa-${type === 'success' ? 'check-circle' : type === 'warning' ? 'exclamation-triangle' : 'info-circle'}"></i> ${message}`;
  document.body.appendChild(toast);
  setTimeout(() => { toast.style.opacity = '0'; setTimeout(() => toast.remove(), 400); }, 4000);
}

/* ---------------------------------------------------------------------
 * Queue attendance writes made with fetch().
 *
 * The form interception below only ever saw <form> submits, but the
 * attendance screen posts through fetch() — so on a site with no signal the
 * request simply threw, nothing was stored, and the worker was never marked.
 * Tested offline in a browser: the fetch threw TypeError, the queue was
 * empty, and nothing reached the server when the signal came back.
 *
 * Only what somebody does standing in a field with a phone is queued, and
 * only things that add a row. Replaying a payroll run, a cancel or a
 * delete after the fact would be dangerous — the state they were deciding
 * against is hours old by the time the signal returns — and none of them
 * is done at a gate.
 *
 * Money was added to this list after the scanner learned to record it. A
 * wage payment handed over at the gate is the same shape of act as marking
 * somebody present: it happens where there is no signal, it appends one
 * row, and losing it silently is worse than sending it late. Before this
 * the scanner's payment simply threw on a dead network and nothing was
 * stored, which is precisely the failure the attendance queue exists to
 * prevent.
 * ------------------------------------------------------------------- */
const OFFLINE_QUEUEABLE = [
  '/api/mark_attendance',
  '/mark_attendance',
  '/api/attendance/bulk',
  '/api/attendance/times',
  // Advances and wages recorded at the gate.
  //
  // The worker's confirmation is deliberately NOT here. It is
  // /api/transaction_ack/<id>, and a queued payment has no id yet — the
  // row does not exist until the queue drains. Queuing an acknowledgement
  // would mean storing a confirmation of something that has not been
  // written, against an id that will never match. Offline, the payment is
  // saved and the confirmation is taken the next time both people are in
  // front of the phone with a signal.
  '/api/worker_transaction',
];

/* What to tell the person, per endpoint. "Attendance saved on this phone"
 * on a payment would be a small lie at exactly the moment they are
 * watching to see their money recorded. */
const QUEUED_AS = {
  '/api/worker_transaction': 'Payment saved on this phone',
};

function queuedDescription(path) {
  return QUEUED_AS[path] || 'Attendance saved on this phone';
}

function isQueueable(url, method) {
  if ((method || 'GET').toUpperCase() !== 'POST') return false;
  let path;
  try {
    path = new URL(url, window.location.origin);
    if (path.origin !== window.location.origin) return false;
    path = path.pathname;
  } catch (_) {
    return false;
  }
  return OFFLINE_QUEUEABLE.indexOf(path) !== -1;
}

/* A queued write has not happened yet, so the caller is told so plainly
 * rather than being handed a fake success. The attendance screen reads
 * `success`, and `queued` lets it say "saved on this phone" instead of
 * "marked present". */
function queuedResponse(description) {
  return new Response(
    JSON.stringify({ success: false, queued: true, offline: true,
                     message: description }),
    { status: 202, headers: { 'Content-Type': 'application/json' } });
}

async function bodyToString(body) {
  if (!body) return '';
  if (typeof body === 'string') return body;
  if (body instanceof URLSearchParams) return body.toString();
  if (typeof FormData !== 'undefined' && body instanceof FormData) {
    return new URLSearchParams(body).toString();
  }
  return String(body);
}

/* Entries sent with a signal whose answer never came.
 *
 * The person sees nothing happen and presses Save again. That second press is
 * the same entry, so it has to carry the same number. An entry stops being
 * "unanswered" once the whole answer has been read, and a later payment that
 * happens to look the same is then a new one. Ten minutes at most: after that
 * the same amount to the same man is more likely meant than repeated. */
const unanswered = new Map();
const RETRY_WINDOW_MS = 10 * 60 * 1000;

function entryKey(path, body) {
  const pairs = body instanceof FormData || body instanceof URLSearchParams
    ? [...body.entries()] : [...new URLSearchParams(body || '').entries()];
  return path + '?' + JSON.stringify(pairs
    .filter(([name]) => name !== 'csrf_token')
    .map(([name, v]) => [name, v instanceof File ? [v.name, v.size, v.lastModified] : v]));
}

function refForEntry(key) {
  const before = unanswered.get(key);
  if (before && Date.now() - before.at < RETRY_WINDOW_MS) return before.ref;
  const ref = newRef();
  unanswered.set(key, { ref, at: Date.now() });
  return ref;
}

/* Which writes carry a number while there is a signal: every form the app
 * sends as a screen change, and the two screens that record money as JSON. */
const SENDS_MONEY = ['/api/worker_transaction', '/api/attendance/transaction'];

function sendsOnce(path, headers) {
  return !headers.has(ONCE_HEADER)
    && (SENDS_MONEY.includes(path) || (headers.get('Accept') || '').includes('text/html'));
}

async function fetchOnce(nativeFetch, url, path, init, headers) {
  const key = entryKey(path, init.body);
  const ref = refForEntry(key);
  headers.set(ONCE_HEADER, ref);
  const res = await nativeFetch(url, Object.assign({}, init, { headers }));
  // A 5xx is often the host answering for a server that did not, which says
  // nothing about whether the entry was saved.
  if (res.status < 500) {
    res.clone().arrayBuffer().then(() => {
      const now = unanswered.get(key);
      if (now && now.ref === ref) unanswered.delete(key);
    }, () => {});
  }
  return res;
}

function interceptOfflineFetch() {
  const nativeFetch = window.fetch.bind(window);
  window.fetch = async function (input, init) {
    const url = (typeof input === 'string') ? input : (input && input.url);
    const method = (init && init.method) || (input && input.method) || 'GET';

    if (navigator.onLine || !isQueueable(url, method)) {
      if (method.toUpperCase() === 'POST' && typeof input === 'string') {
        const target = new URL(url, window.location.href);
        const headers = new Headers(init.headers || {});
        if (target.origin === window.location.origin
            && sendsOnce(target.pathname, headers)) {
          return fetchOnce(nativeFetch, url, target.pathname, init, headers);
        }
      }
      return nativeFetch(input, init);
    }

    const body = await bodyToString(init && init.body);
    const path = new URL(url, window.location.origin).pathname;
    const saved = queuedDescription(path);
    // If it was already tried with a signal, it keeps the number it had then.
    const key = entryKey(path, init && init.body);
    await queueRequest(path, 'POST', body, saved, refForEntry(key));
    unanswered.delete(key);
    await updateOfflineUI();
    showSyncToast('No internet. ' + saved +
                  ' and will upload automatically.', 'warning');
    return queuedResponse(saved);
  };
}

function interceptOfflineForms() {
  document.addEventListener('submit', async (e) => {
    if (navigator.onLine) return;

    const form = e.target;
    const method = (form.method || 'GET').toUpperCase();
    if (method !== 'POST') return;

    const action = form.getAttribute('action') || window.location.pathname;
    if (action.includes('/login') || action.includes('/logout')) return;

    e.preventDefault();

    const formData = new FormData(form);
    const body = new URLSearchParams(formData).toString();
    const desc = form.dataset.offlineDesc || `Action: ${action}`;

    await queueRequest(action, method, body, desc);
    await updateOfflineUI();

    showSyncToast('Saved locally. Will upload when internet returns.', 'warning');
  });
}

window.addEventListener('online', async () => {
  await updateOfflineUI();
  await syncPendingItems();
});

window.addEventListener('offline', async () => {
  await updateOfflineUI();
  showSyncToast('You are now offline. Data will be saved locally.', 'warning');
});

// Coming back to the app is a chance to drain, and on a phone it is the
// likeliest one.
//
// The queue drained on 'online' and on startup, which covers the signal
// returning while somebody is looking at the screen, and opening the app
// the next morning. It did not cover the case this app is actually used
// in: marking attendance at a gate with no bars, putting the phone in a
// pocket, walking back up to the office, and opening it again. The
// WebView was paused for that walk and does not reliably fire 'online'
// for a connection that came back while it was asleep — so the queue
// could sit full with a perfectly good connection until the next cold
// start.
//
// Both events, because Cordova raises 'resume' and the browser raises
// 'visibilitychange', and the app ships as both. syncPendingItems()
// already refuses to run twice at once and returns immediately when
// offline, so asking twice costs nothing.
async function syncOnReturn() {
  if (!navigator.onLine) return;
  await updateOfflineUI();
  await syncPendingItems();
}

document.addEventListener('resume', syncOnReturn, false);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) syncOnReturn();
});

document.addEventListener('DOMContentLoaded', async () => {
  interceptOfflineFetch();
  interceptOfflineForms();
  await updateOfflineUI();

  if (navigator.onLine) {
    await syncPendingItems();
  }
});
