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
const WAITED_HEADER = 'X-Waited';
const CAN_WAIT_HEADER = 'X-Can-Wait';

function newRef() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

async function queueRequest(url, method, body, description, ref, tappedAt) {
  const db = await openSyncDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(SW_STORE, 'readwrite');
    tx.objectStore(SW_STORE).add({
      url, method, body, description, timestamp: tappedAt || Date.now(),
      ref: ref || newRef(), owner: syncUser(), label: entryLabel(url, body)
    });
    tx.oncomplete = resolve;
    // A phone with no room left must not be reported as "saved".
    tx.onerror = tx.onabort = () => reject(tx.error);
  });
}

async function putQueuedItem(item) {
  const db = await openSyncDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(SW_STORE, 'readwrite');
    tx.objectStore(SW_STORE).put(item);
    tx.oncomplete = resolve;
    tx.onerror = tx.onabort = () => reject(tx.error);
  });
}

function syncUser() {
  const bar = document.getElementById('offline-indicator');
  return (bar && bar.dataset.user) || '';
}

/* What is on this phone, for whoever is signed in. An entry refused by the
 * server stays until somebody has seen why; it is not sent again unasked.
 * Another login's entries are only counted. They hold names and amounts, and
 * sent from here they would be refused, or written under the wrong name. */
async function entriesHere() {
  const all = await getQueuedItems();
  const me = syncUser();
  const mine = all.filter((item) => !item.owner || item.owner === me);
  return {
    waiting: mine.filter((item) => !item.refused),
    refused: mine.filter((item) => item.refused),
    others: all.length - mine.length
  };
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

/* The business was deleted from this phone. Entries kept here for it have
 * nowhere to go, and hold names and amounts. (account_deleted.html) */
async function forgetDeletedLogin() {
  const page = document.querySelector('[data-deleted-login]');
  if (!page) return;
  for (const item of await getQueuedItems()) {
    if (item.owner === page.dataset.deletedLogin) await deleteQueuedItem(item.id);
  }
  updateOfflineUI();
}
document.addEventListener('DOMContentLoaded', () => forgetDeletedLogin().catch(() => {}));

let keptHere = 0;

/* Before signing out: what is still here goes only when this login comes
 * back. (confirmLogout in profile.html, and the worker's own screen.) */
function signOutQuestion(usual) {
  return keptHere
    ? syncText('leaving', 'Not uploaded yet: {n}. They will go only after you log in '
      + 'again on this phone. Sign out?').replace('{n}', keptHere)
    : usual;
}

document.addEventListener('submit', (event) => {
  if (!keptHere || !/\/logout$/.test(event.target.getAttribute('action') || '')) return;
  if (!confirm(signOutQuestion(''))) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }
}, true);

async function updateOfflineUI() {
  const indicator = document.getElementById('offline-indicator');
  const statusText = document.getElementById('offline-status-text');
  if (!indicator) return;

  const here = await entriesHere();
  const say = (name, fallback, n) => syncText(name, fallback).replace('{n}', n);
  keptHere = here.waiting.length + here.refused.length;
  const waiting = here.waiting.length
    ? say('waiting', 'Waiting to upload: {n}', here.waiting.length) : '';
  let text = '';
  let colour = 'bg-yellow-500';
  if (!navigator.onLine) {
    const since = window.keptSince ? window.keptSince() : '';
    text = [syncText('offline', 'No internet'),
      since && syncText('asOf', 'as of {t}').replace('{t}', since), waiting]
      .filter(Boolean).join(' · ');
    colour = 'bg-red-600';
  } else if (needsSignIn && waiting) {
    text = say('signIn', 'Log in again to upload: {n}. Press here.', here.waiting.length);
    colour = 'bg-red-600';
  } else if (here.refused.length) {
    text = say('refused', 'Not saved: {n}. Press here.', here.refused.length);
    colour = 'bg-red-600';
  } else if (waiting) {
    text = waiting;
  } else if (here.others && !syncUser()) {
    text = say('atSignIn', 'Not uploaded yet: {n}. They will go after you log in.', here.others);
  } else if (here.others) {
    text = say('others', 'Waiting for another login: {n}', here.others);
  }
  indicator.className = (text ? '' : 'hidden ') + 'fixed top-0 left-0 right-0 z-50 '
    + colour + ' text-white text-center text-xs py-1.5 px-3 flex items-center justify-center gap-2';
  statusText.textContent = text;
}

function withCsrf(body, token) {
  const params = new URLSearchParams(body || '');
  params.set('csrf_token', token);
  return params.toString();
}

/* Set when the server says nobody, or somebody else, is signed in. */
let needsSignIn = false;

/* Asked before anything is sent. The token on the screen, and the name on it,
 * are from when the screen was drawn, which on a phone can be yesterday. */
async function tokenForSending() {
  const res = await fetchWithin(fetch, '/api/session',
    { cache: 'no-store', credentials: 'same-origin' }, SEND_LIMIT_MS);
  const now = await res.json();
  if (!now.csrf_token) throw new TypeError('not an answer from the app');
  needsSignIn = now.user !== syncUser();
  return needsSignIn ? null : now.csrf_token;
}

/* An answer that means "sign in first", to an entry sent straight away. */
async function wantsSignIn(res) {
  if (res.status === 401) return true;
  if (res.status !== 400) return false;
  const data = await res.clone().json().catch(() => null);
  return Boolean(data && data.expired);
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
  if (!navigator.onLine) { await retryLater(); return; }
  if (draining) { drainAgain = true; return; }
  draining = true;
  try {
    await oneTabSends(async () => {
      await drainQueue();
      while (drainAgain) {
        drainAgain = false;
        await drainQueue();
      }
    });
  } finally {
    draining = false;
    drainAgain = false;
  }
  await retryLater();
}

/* Open in two tabs, only one sends. The server turned the second copy away,
 * but both had read the list, and a mark and its correction could cross. The
 * browser lets go of the lock by itself if that tab is closed. */
async function oneTabSends(send) {
  if (!navigator.locks) { await send(); return; }
  await navigator.locks.request('smartworker-send', { ifAvailable: true }, async (lock) => {
    if (lock) await send();
  });
}

/* Other tabs draw their bar again when this one has sent something. */
const otherTabs = window.BroadcastChannel ? new BroadcastChannel('smartworker-entries') : null;
if (otherTabs) {
  otherTabs.onmessage = async () => { await updateOfflineUI(); await paintWaiting(); };
}

/* Weak signal raises no event when it gets better: the phone has said
 * "online" all along. So while anything is waiting, ask again. */
const RETRY_AFTER_S = 15;
let retryTimer = null;

async function retryLater() {
  clearTimeout(retryTimer);
  if (!(await entriesHere()).waiting.length) { weakUntil = 0; return; }
  retryTimer = setTimeout(syncPendingItems, RETRY_AFTER_S * 1000);
}

/* Longer than the host takes to wake a sleeping server, which is most of a
 * minute. Without an end to it, one request that is never answered would hold
 * up everything behind it until the app was closed. */
const SEND_LIMIT_MS = 90 * 1000;

/* How long a person is kept waiting before the entry goes into the phone
 * instead. The slowest answer from a server that is awake was well under a
 * second. */
const TAP_LIMIT_MS = 12 * 1000;

/* The host answering that it could not reach the app. Nobody has looked at
 * the entry, or nobody can say so. */
const NO_ANSWER = [502, 503, 504];

/* Set when a request gets no answer. Until then, and only while something is
 * waiting, the next man at the gate is not made to stand there again to
 * find out the same thing again. */
let weakUntil = 0;
const WEAK_FOR_MS = 60 * 1000;

async function fetchWithin(send, url, init, limit) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), limit);
  try {
    const res = await send(url, Object.assign({}, init, { signal: ctl.signal }));
    if (NO_ANSWER.includes(res.status)) throw new TypeError('no answer from the app');
    // Read here, so that an answer that stops halfway counts as none.
    const body = await res.arrayBuffer();
    const copy = new Response(res.status === 204 ? null : body,
      { status: res.status, statusText: res.statusText, headers: res.headers });
    // A Response made by hand forgets where it came from, and a screen change
    // needs the address it ended at.
    Object.defineProperty(copy, 'url', { value: res.url });
    Object.defineProperty(copy, 'redirected', { value: res.redirected });
    return copy;
  } catch (err) {
    weakUntil = Date.now() + WEAK_FOR_MS;
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

/* What the server said about one entry.
 *
 * Any answer at all used to count as "synced", and the entry was deleted: a
 * mark on a locked day, a payment the server turned down, a login that had
 * run out. Only a plain yes counts now. */
async function verdict(res) {
  const data = await res.json().catch(() => null);
  if (res.status === 401 || (data && (data.signed_out || data.expired))) return { signIn: true };
  // Nothing readable: some page in between answered, not the app.
  if (!data || res.status >= 500) return { later: true };
  if (res.ok && data.success !== false) return { saved: true, data };
  const why = (data.messages || []).find((m) =>
    m.category === 'error' || m.category === 'restricted');
  return { refused: (why && why.text) || data.message
    || syncText('noReason', 'The server did not accept this.') };
}

async function drainQueue() {
  if (!syncUser()) return;    // nobody is signed in on this screen
  const items = (await entriesHere()).waiting;
  if (!items.length) return;
  let token;
  try { token = await tokenForSending(); } catch (_) { token = null; }
  if (!token) { await updateOfflineUI(); return; }
  let synced = 0;
  const refused = [];
  const held = [];      // left for later in this round

  for (const item of items) {
    // Two marks for one man go in the order they were made. If the first has
    // to wait, so does the second.
    if (held.some((one) => sameMan(one, item))) { held.push(item); continue; }
    try {
      // The token stored with it may be hours old by now.
      const body = withCsrf(item.body, token);
      const res = await fetchWithin(fetch, item.url, {
        method: item.method,
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded',
          'Accept': 'application/json',
          // Entries queued before they carried a number get one made of what
          // was stored with them, so it is still the same on every attempt.
          [ONCE_HEADER]: item.ref || `old-${item.timestamp}-${item.id}`,
          // How long ago the button was pressed. A man marked at eight whose
          // entry arrives at two came at eight. Sent as a length of time and
          // not as a clock reading, because phones are often set wrong.
          [WAITED_HEADER]: String(Math.max(0, Math.round((Date.now() - item.timestamp) / 1000)))
        },
        body: body,
        credentials: 'same-origin'
      }, SEND_LIMIT_MS);
      const said = await verdict(res);
      if (said.signIn) { needsSignIn = true; break; }
      if (said.saved) {
        await deleteQueuedItem(item.id);
        synced++;
        await showArrived(item, said.data);
      } else if (said.refused) {
        item.refused = said.refused;
        await putQueuedItem(item);
        refused.push(item);
      } else {
        held.push(item);
      }
    } catch (err) {
      break;
    }
  }

  await updateOfflineUI();

  await paintWaiting();

  if (otherTabs && (synced || refused.length)) otherTabs.postMessage('changed');

  if (synced > 0) {
    showSyncToast(syncText('arrived', 'Uploaded: {n}').replace('{n}', synced), 'success');
  }
  if (refused.length === 1) {
    const who = refused[0].label && refused[0].label.who;
    showSyncToast((who ? who + ': ' : '') + refused[0].refused, 'error');
  } else if (refused.length) {
    showSyncToast(syncText('refused', 'Not saved: {n}. Press the bar at the top.')
      .replace('{n}', refused.length), 'error');
  }
}

function showSyncToast(message, type = 'info') {
  const colors = { success: 'bg-green-600', warning: 'bg-yellow-600', info: 'bg-blue-600', error: 'bg-red-600' };
  const toast = document.createElement('div');
  toast.className = `fixed bottom-6 left-1/2 transform -translate-x-1/2 ${colors[type] || colors.info} text-white text-sm px-5 py-3 rounded-xl shadow-lg z-50 flex items-center gap-2 transition-all`;
  toast.innerHTML = `<i class="fas fa-${type === 'success' ? 'check-circle' : type === 'warning' ? 'exclamation-triangle' : 'info-circle'}"></i>`;
  toast.append(document.createTextNode(' ' + message));   // may hold a name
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
  '/api/attendance/transaction',
];

/* The same two things done from an ordinary form: the Transactions screen,
 * and a mukadam's list. */
const WAITING_FORMS = ['/transactions/save', '/me/team/mark', '/me/team/transaction'];

const MARKS = ['/api/mark_attendance', '/mark_attendance', '/api/attendance/bulk',
               '/api/attendance/times', '/me/team/mark'];

function canWait(path, body) {
  if (!WAITING_FORMS.includes(path)) return false;
  // Changing an old entry is not adding one. It is decided against what the
  // screen shows now, so it is not sent later.
  return !new URLSearchParams(body).get('id');
}

/* What to tell the person, per endpoint. "Attendance saved on this phone"
 * on a payment would be a small lie at exactly the moment they are
 * watching to see their money recorded. */
function queuedDescription(path) {
  return MARKS.includes(path)
    ? syncText('savedMark', 'Attendance saved on this phone')
    : syncText('savedPay', 'Payment saved on this phone');
}

/* The page carries these in the language it was drawn in (base.html). */
function syncText(name, fallback) {
  const bar = document.getElementById('offline-indicator');
  if (!bar || !bar.dataset.texts) return fallback;
  return JSON.parse(bar.dataset.texts)[name] || fallback;
}

/* Who and what an entry is, read off the screen it was made on. Later, all
 * that is left of it is a number. */
function entryLabel(url, body) {
  const said = new URLSearchParams(body || '');
  const path = new URL(url, window.location.href).pathname;
  const id = said.get('worker_id');
  let who = '';
  if (id) {
    const row = document.querySelector(`.ep-row[data-worker="${Number(id)}"] .ep-name`);
    const option = document.querySelector(`select[name=worker_id] option[value="${Number(id)}"]`);
    const card = [...document.querySelectorAll('input[name=worker_id]')]
      .filter((input) => input.value === id)
      .map((input) => input.closest('[data-worker-name]')).find(Boolean);
    const scanned = window.currentWorker;
    who = (row && row.textContent)
      || (scanned && String(scanned.id) === id && document.getElementById('result-card') && scanned.name)
      || (option && option.textContent) || (card && card.dataset.workerName) || '';
  } else if (said.has('bulk_action') || path === '/api/attendance/bulk') {
    who = syncText('all', 'All workers');
  }
  let what = '';
  if (MARKS.includes(path)) {
    const status = said.get('status') || said.get('action') || '';
    what = syncText(status, status);
  } else if (said.has('amount')) {
    const type = said.get('txn_type');
    const named = [...document.querySelectorAll('select[name=txn_type] option, #pay-type option')]
      .find((option) => option.value === type);
    what = '₹' + said.get('amount') + (named ? ' · ' + named.textContent.trim() : '');
  }
  return { who: who.trim(), what };
}

/* Puts an entry on the phone and says so. */
async function keepOnPhone(path, body, ref, tappedAt) {
  const said = queuedDescription(path);
  const text = await bodyToString(body);
  // Pressing "present" again because the row has not changed yet is the same
  // mark. It is one line in the list behind the bar, not two.
  const again = MARKS.includes(path) && (await entriesHere()).waiting.some((item) =>
    entryKey(item.url, item.body) === entryKey(path, text)
    && tappedAt - item.timestamp < RETRY_WINDOW_MS);
  if (!again) await queueRequest(path, 'POST', text, said, ref, tappedAt);
  await updateOfflineUI();
  await paintWaiting();
  showSyncToast(said + '. ' + syncText('later', 'It will upload by itself.'), 'warning');
  if (navigator.onLine) syncPendingItems();
  return said;
}

/* Marks that touch the same worker; one for everybody touches them all. */
function sameMan(one, other) {
  if (!MARKS.includes(one.url) || !MARKS.includes(other.url)) return false;
  const a = new URLSearchParams(one.body).get('worker_id');
  const b = new URLSearchParams(other.body).get('worker_id');
  return !a || !b || a === b;
}

/* Whether this entry has to go behind what is already waiting. Two marks for
 * one man must arrive in the order they were made, or the older one wins. */
async function mustWait(path, body) {
  let items;
  try { items = (await entriesHere()).waiting; } catch (_) { return false; }
  if (!items.length) return false;
  if (Date.now() < weakUntil) return true;
  const mine = { url: path, body: new URLSearchParams(body).toString() };
  return items.some((item) => sameMan(item, mine));
}

/* A form whose answer never came (called by NativeShell.visit). */
async function keepUnsentForm(href, body, form) {
  const path = new URL(href, window.location.href).pathname;
  if (!canWait(path, body)) {
    showSyncToast(syncText('noAnswer', 'No answer from the server. Press the button '
      + 'again — it will not be recorded twice.'), 'error');
    return;
  }
  const key = entryKey(path, body);
  const ref = refForEntry(key);
  await keepOnPhone(path, body, ref, unanswered.get(key).at);
  unanswered.delete(key);
  // Left filled in and open, the form asks to be sent again.
  if (form) {
    form.reset();
    const modal = form.closest('[id$="-modal"]');
    if (modal) modal.classList.add('hidden');
  }
}

/* On the attendance list, a man whose mark is still on the phone says so. */
async function paintWaiting() {
  if (!document.querySelector('.ep-row, [data-gone]')) return;
  let here;
  try { here = await entriesHere(); } catch (_) { return; }
  here.refused.concat(here.waiting).forEach((item) => {
    const said = new URLSearchParams(item.body);
    if (!MARKS.includes(item.url) || said.get('date') !== window.EP_DATE) return;
    const meta = document.querySelector(
      `.ep-row[data-worker="${Number(said.get('worker_id'))}"] [data-role="meta"]`);
    if (meta) {
      meta.textContent = item.refused
        ? syncText('refusedRow', 'Not saved. Press the bar at the top.')
        : syncText('waitingRow', 'On this phone, waiting to upload');
    }
  });
  paintGoneHome(here.waiting);
}

/* With no signal the server has not drawn "Gone home" for a man marked this
 * morning; his arrival is still here. So it is shown, and hidden, by what is
 * waiting on the phone, in the order it was done. */
function paintGoneHome(waiting) {
  waiting.slice().sort((a, b) => a.timestamp - b.timestamp).forEach((item) => {
    if (!MARKS.includes(item.url)) return;
    const said = new URLSearchParams(item.body);
    const what = said.get('status') || said.get('action');
    if (!['present', 'late', 'absent', 'leave', 'half', 'gone', 'close'].includes(what)) return;
    const who = said.get('worker_id');
    document.querySelectorAll('[data-gone]').forEach((el) => {
      if (el.dataset.date !== said.get('date') || (who && el.dataset.gone !== who)) return;
      el.classList.toggle('hidden', what !== 'present' && what !== 'late');
    });
  });
}

/* The list behind the bar: each entry, whether it is waiting or was refused,
 * and why. */
async function showEntries() {
  if (needsSignIn && navigator.onLine && (await entriesHere()).waiting.length) {
    window.location.href = '/login?next='
      + encodeURIComponent(window.location.pathname + window.location.search);
    return;
  }
  if (!syncUser()) return;
  const modal = document.getElementById('entries-modal');
  const list = document.getElementById('entries-list');
  const here = await entriesHere();
  const mine = here.refused.concat(here.waiting);
  if (!modal || !list || (!mine.length && !here.others)) {
    if (modal) modal.classList.add('hidden');
    return;
  }
  const line = (text, cls) => {
    const el = document.createElement('div');
    el.className = cls;
    el.textContent = text;
    return el;
  };
  const button = (text, act, id, cls) => {
    const el = document.createElement('button');
    el.type = 'button';
    el.className = 'tap-target flex-1 p-3 rounded-xl text-sm font-medium ' + cls;
    el.textContent = text;
    el.dataset.act = act;
    el.dataset.actArgs = JSON.stringify([id]);
    return el;
  };
  const lang = document.documentElement.lang === 'hi' ? 'hi-IN' : 'en-IN';
  list.replaceChildren(...mine.map((item) => {
    const label = item.label || {};
    const day = new URLSearchParams(item.body).get('date');
    const when = day ? new Date(day + 'T00:00') : new Date(item.timestamp);
    const box = document.createElement('div');
    box.className = 'border border-lightGray rounded-xl p-3';
    box.append(
      line(label.who || label.what || item.description, 'font-semibold text-gray-800'),
      line([label.who && label.what,
        when.toLocaleDateString(lang, { day: 'numeric', month: 'short' })]
        .filter(Boolean).join(' · '), 'text-sm text-gray-600'),
      line(item.refused || syncText('waitingRow', 'On this phone, waiting to upload'),
        'text-sm mt-1 ' + (item.refused ? 'text-red-700' : 'text-gray-600')));
    const row = document.createElement('div');
    row.className = 'flex gap-2 mt-3';
    row.append(button(syncText('again', 'Send again'), 'sendEntryAgain', item.id,
      'bg-accent text-white'));
    row.append(button(syncText('remove', 'Remove'), 'removeEntry', item.id,
      'border border-lightGray text-red-700'));
    box.append(row);
    return box;
  }));
  if (here.others) {
    list.append(line(syncText('others', 'Waiting for another login: {n}')
      .replace('{n}', here.others), 'text-sm text-gray-600'));
  }
  modal.classList.remove('hidden');
}

function closeEntries() {
  document.getElementById('entries-modal').classList.add('hidden');
}

async function sendEntryAgain(id) {
  const item = (await getQueuedItems()).find((one) => one.id === id);
  if (!item) return;
  if (!navigator.onLine) {
    showSyncToast(syncText('offline', 'No internet') + '. '
      + syncText('later', 'It will upload by itself.'), 'warning');
    return;
  }
  delete item.refused;
  await putQueuedItem(item);
  await updateOfflineUI();
  await syncPendingItems();
  await showEntries();
}

async function removeEntry(id) {
  if (!confirm(syncText('sureRemove', 'Remove this entry from the phone? It will not be saved.'))) return;
  await deleteQueuedItem(id);
  await updateOfflineUI();
  await showEntries();
}

/* And when it has arrived, the list shows what the server made of it. */
async function showArrived(item, data) {
  if (!MARKS.includes(item.url) || !document.querySelector('.ep-row')) return;
  if (new URLSearchParams(item.body).get('date') !== window.EP_DATE) return;
  if (data.row || data.rows) {
    window.epApplyStats(data.stats);
    window.epApplyRows(data.rows || [data.row]);
    window.dvFollow(data);
  } else if (window.NativeShell && !document.querySelector('input:focus')) {
    window.NativeShell.visit(window.location.href, { push: false });
  }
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

/* Which other writes carry a number while there is a signal: every form the
 * app sends as a screen change. */
function sendsOnce(headers) {
  return !headers.has(ONCE_HEADER)
    && (headers.get('Accept') || '').includes('text/html');
}

async function fetchOnce(nativeFetch, url, path, init, headers) {
  const key = entryKey(path, init.body);
  const ref = refForEntry(key);
  headers.set(ONCE_HEADER, ref);
  if (canWait(path, init.body)) {
    if (await mustWait(path, init.body)) throw new TypeError('others are waiting');
    headers.set(CAN_WAIT_HEADER, '1');
    const answer = await fetchWithin(nativeFetch, url,
      Object.assign({}, init, { headers }), TAP_LIMIT_MS);
    if (await wantsSignIn(answer)) throw new TypeError('sign in first');
    if (answer.status < 500) unanswered.delete(key);
    return answer;
  }
  // It cannot wait on the phone, so the person is told in the end. A photo on
  // a weak line may honestly take longer than any limit.
  const withFile = init.body instanceof FormData
    && [...init.body.values()].some((v) => v instanceof File && v.size);
  const sending = Object.assign({}, init, { headers });
  const res = await (withFile ? nativeFetch(url, sending)
    : fetchWithin(nativeFetch, url, sending, SEND_LIMIT_MS));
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
    if (method.toUpperCase() !== 'POST' || typeof input !== 'string') {
      return nativeFetch(input, init);
    }

    const target = new URL(url, window.location.href);
    const path = target.pathname;
    const headers = new Headers(init.headers || {});
    if (target.origin !== window.location.origin || headers.has(ONCE_HEADER)) {
      return nativeFetch(input, init);
    }
    const isForm = (headers.get('Accept') || '').includes('text/html');
    if (isForm || !isQueueable(url, method)) {
      return sendsOnce(headers)
        ? fetchOnce(nativeFetch, url, path, init, headers)
        : nativeFetch(input, init);
    }

    // Attendance and money. Sent if it can be, kept on the phone if not.
    //
    // It used to be kept only when the phone itself said it was offline. One
    // bar that carries nothing, or a server still waking up, is "online", and
    // there the mark was simply lost. The entry keeps the number it was first
    // tried with, so if that attempt did arrive it is not written twice.
    const tappedAt = Date.now();
    const key = entryKey(path, init.body);
    const ref = refForEntry(key);
    if (navigator.onLine && !(await mustWait(path, init.body))) {
      headers.set(ONCE_HEADER, ref);
      headers.set(CAN_WAIT_HEADER, '1');
      try {
        const res = await fetchWithin(nativeFetch, url,
          Object.assign({}, init, { headers }), TAP_LIMIT_MS);
        if (!(await wantsSignIn(res))) {
          if (res.status < 500) unanswered.delete(key);
          return res;
        }
      } catch (_) { /* no answer: it goes on the phone */ }
    }
    const saved = await keepOnPhone(path, init.body, ref, tappedAt);
    unanswered.delete(key);
    return queuedResponse(saved);
  };
}

function interceptOfflineForms() {
  document.addEventListener('submit', async (e) => {
    // Already answered "no" to "are you sure?" (actions.js).
    if (navigator.onLine || e.defaultPrevented) return;

    const form = e.target;
    const method = (form.method || 'GET').toUpperCase();
    if (method !== 'POST') return;

    const action = form.getAttribute('action') || window.location.pathname;
    if (action.includes('/login') || action.includes('/logout')) return;

    e.preventDefault();

    const formData = new FormData(form);
    if (canWait(new URL(action, window.location.href).pathname, formData)) {
      await keepUnsentForm(action, formData, form);
      return;
    }
    // Everything else changes something that is already there, and is decided
    // against what the screen shows now. It used to be kept as well, said
    // "saved", and went by itself hours later, over whatever had been changed
    // since. The form stays as it was filled in.
    showSyncToast(syncText('notKept', 'No internet. This was not saved. '
      + 'Do it again when the internet is back.'), 'error');
  });
}

window.addEventListener('online', async () => {
  await updateOfflineUI();
  await syncPendingItems();
});

window.addEventListener('offline', async () => {
  await updateOfflineUI();
  showSyncToast(syncText('nowOffline', 'No internet. Attendance and payments stay on this '
    + 'phone and go by themselves. Other changes will not be saved.'), 'warning');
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

// Changing screens redraws the bar at the top as well, hidden.
let lastUser = null;
document.addEventListener('page:load', () => {
  updateOfflineUI();
  paintWaiting();
  // Somebody has just signed in: what they left here can go now.
  if (syncUser() !== lastUser) {
    lastUser = syncUser();
    needsSignIn = false;
    syncPendingItems();
  }
});

document.addEventListener('DOMContentLoaded', async () => {
  interceptOfflineFetch();
  interceptOfflineForms();
  lastUser = syncUser();
  await updateOfflineUI();
  await paintWaiting();

  if (navigator.onLine) {
    await syncPendingItems();
  }
});
