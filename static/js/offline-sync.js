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
const CAN_ASK_HEADER = 'X-Can-Ask';

function newRef() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

async function queueRequest(url, method, body, description, ref, tappedAt, photo) {
  const db = await openSyncDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(SW_STORE, 'readwrite');
    tx.objectStore(SW_STORE).add(Object.assign({
      url, method, body, description, timestamp: tappedAt || Date.now(),
      ref: ref || newRef(), owner: syncUser(), label: entryLabel(url, body)
    }, photo ? { photo } : {}));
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
    // An entry put here just after a new man got his number still has the old one.
    req.onsuccess = (e) => resolve(e.target.result.map((item) => Object.assign(item, { body: withNumber(item.body) })));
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

/* ---------------------------------------------------------------------
 * A worker added with no signal.
 *
 * He is at the gate this morning, and is marked and paid on the phone he was
 * added on. Until the server has written him down he has no number there. He
 * goes by the one of his entry, 'new-…': on the screens (waiting.js), and in
 * whatever is kept here for him. When the server answers with his own, all of
 * that is given it in the one step that lets go of his entry, and goes after
 * him. A worker the server does not accept stays, and so does what is his,
 * until he is put right or removed.
 * ------------------------------------------------------------------- */
const NEW_MAN = '/add_worker';

function newManId(item) { return 'new-' + item.ref; }

/* The new man an entry is about, or ''. */
function newManIn(body) {
  const who = new URLSearchParams(body || '').get('worker_id') || '';
  return who.startsWith('new-') ? who : '';
}

/* {'new-…': '123'}: for a press made while his number was on its way. */
const numbered = {};

function withNumber(body) {
  const now = numbered[newManIn(body)];
  if (!now) return body;
  const said = new URLSearchParams(body);
  said.set('worker_id', now);
  return said.toString();
}

/* He is written down. False if he was put right here after this was sent. */
async function settle(item, worker, items) {
  if (worker) numbered[newManId(item)] = String(worker.id);
  let same = true;
  const db = await openSyncDB();
  await new Promise((resolve, reject) => {
    const tx = db.transaction(SW_STORE, 'readwrite');
    tx.objectStore(SW_STORE).openCursor().onsuccess = (e) => {
      const at = e.target.result;
      if (!at) return;
      const one = at.value;
      if (one.id === item.id) {
        same = one.changed === item.changed;
        at.delete();
      } else if (newManIn(one.body) === newManId(item)) {
        at.update(Object.assign(one, { body: withNumber(one.body) }));
      }
      at.continue();
    };
    tx.oncomplete = resolve;
    tx.onerror = tx.onabort = () => reject(tx.error);
  });
  items.forEach((one) => { one.body = withNumber(one.body); });     // read before he had it
  if (otherTabs) otherTabs.postMessage({ numbered });
  return same;
}

/* As the server keeps it: of the Aadhaar four figures, of a photo 640 points.
 * The whole number has no business lying on a phone, and a photo straight off
 * the camera would hold up everything behind it on a weak line. */
async function newManToKeep(form) {
  const said = new URLSearchParams();
  form.forEach((value, name) => { if (!(value instanceof File)) said.append(name, value); });
  const card = (said.get('aadhaar_number') || '').replace(/\D/g, '');
  if (card.length === 12) said.set('aadhaar_number', card.slice(-4));
  said.delete('csrf_token');
  const file = form.get('profile_image');
  const chosen = file instanceof File && file.size > 0;
  const photo = chosen ? await smallPhoto(file) : null;
  return { body: said.toString(), photo, lost: chosen && !photo };
}

async function smallPhoto(file) {
  const picture = new Image();
  picture.src = URL.createObjectURL(file);
  try {
    await picture.decode();
    const by = Math.min(1, 640 / Math.max(picture.naturalWidth, picture.naturalHeight));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(picture.naturalWidth * by);
    canvas.height = Math.round(picture.naturalHeight * by);
    canvas.getContext('2d').drawImage(picture, 0, 0, canvas.width, canvas.height);
    return await new Promise((done) => canvas.toBlob(done, 'image/jpeg', 0.85));
  } catch (_) {
    return null;            // not a picture this phone can read
  } finally {
    URL.revokeObjectURL(picture.src);
  }
}

/* The form of a new worker, saved with no signal: on to the list of workers,
 * as it goes with one, and he is in it. From a munshi's form, on to the list of
 * the day (data-then in new_man.html). */
const keeping = new Set();

function listAfter(form) {
  return (form && form.dataset.then) || '/workers';
}

async function keepNewMan(body, form, ref, tappedAt) {
  if (keeping.has(ref)) return;       // pressed again while his photo was made small
  keeping.add(ref);
  const heard = NativeShell.waiting(document.querySelector('button[form=worker-form]'), true);
  let man;
  try {
    man = await newManToKeep(body);
    await queueRequest(NEW_MAN, 'POST', man.body, queuedDescription(NEW_MAN), ref, tappedAt, man.photo);
  } catch (_) {             // no room on the phone
    showSyncToast(syncText('notKept', 'No internet. This was not saved. '
      + 'Do it again when the internet is back.'), 'error');
    return;
  } finally {
    keeping.delete(ref);
    heard();
  }
  const next = listAfter(form);
  if (form) form.reset();
  await updateOfflineUI();
  await NativeShell.visit(next);
  sayKept(man);
  if (navigator.onLine) syncPendingItems();
}

function sayKept(man) {
  showSyncToast([queuedDescription(NEW_MAN) + '.', syncText('laterMan', 'They will be added by themselves when the internet is back.'),
    man.lost ? syncText('noPhoto', 'The photo could not be kept. Add it later in the profile.') : ''].filter(Boolean).join(' '), 'warning');
}

/* Putting him right, before he goes or after he was not accepted. */
let correcting = null;      // his entry; it is not sent meanwhile

async function correctEntry(id) {
  correcting = (await getQueuedItems()).find((one) => one.id === id) || null;
  if (!correcting) { await showEntries(); return; }
  closeEntries();
  if (window.location.pathname === NEW_MAN) { fillInAgain(); return; }
  await NativeShell.visit(NEW_MAN);
  if (window.location.pathname !== NEW_MAN) correcting = null;    // the form is not on this phone
}

function fillInAgain() {
  const form = document.getElementById('worker-form');
  if (!correcting || !form) return;
  const said = new URLSearchParams(correcting.body);
  const fields = () => [...form.querySelectorAll('[name]')].filter((field) => !field.disabled
    && field.type !== 'hidden' && field.type !== 'file');
  const fill = () => fields().forEach((field) => {
    if (field.type === 'checkbox') field.checked = said.has(field.name);
    else if (field.type === 'radio') field.checked = said.get(field.name) === field.value;
    else field.value = said.get(field.name) || '';
  });
  // The department may have been written there, and be in no list yet.
  const list = document.getElementById('department-list');
  if (list) writeDepartment(![...list.options].some((one) => one.value === (said.get('department') || '')));
  // Choosing how he is paid opens other boxes, and those open others.
  for (let i = 0; i < 2; i += 1) {
    fill();
    fields().forEach((field) => {
      if (field.matches('select, [type=checkbox]')) field.dispatchEvent(new Event('change', { bubbles: true }));
    });
  }
  fill();
  form.dataset.entry = correcting.id;
  form.querySelectorAll('[data-why]').forEach((old) => old.remove());
  if (correcting.refused) {
    const why = document.createElement('p');
    why.dataset.why = '';
    why.className = 'bg-red-50 text-red-700 rounded-2xl p-3 text-sm font-medium';
    why.textContent = correcting.refused;
    form.prepend(why);
    const more = document.getElementById('more-details');
    if (more) more.open = true;
  }
}

document.addEventListener('submit', async (event) => {
  const form = event.target;
  if (!form.dataset || !form.dataset.entry) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  const man = await newManToKeep(new FormData(form));
  const item = (await getQueuedItems()).find((one) => one.id === Number(form.dataset.entry));
  if (item) {
    delete item.refused;
    if (man.photo) item.photo = man.photo;
    await putQueuedItem(Object.assign(item, {
      body: man.body, changed: (item.changed || 0) + 1, label: entryLabel(NEW_MAN, man.body) }));
  }
  correcting = null;
  await updateOfflineUI();
  await NativeShell.visit(listAfter(form));
  if (item) sayKept(man);
  else showSyncToast(tooLate(new URLSearchParams(man.body).get('full_name')), 'warning');
  syncPendingItems();
}, true);

function tooLate(who) {
  return syncText('tooLate', '{who} was saved before this change. Open the profile and change it there.')
    .replace('{who}', who || '');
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
  makeRoom();
}

/* The bar lies over the top of the screen, and the screen makes room for it
 * (.bar-room in base.html). It hid the name of the screen, and a third of the
 * buttons beside it.
 *
 * Not under a thumb, though: whoever marks forty names in a row does not look
 * up, and the next "present" would be the man above's. So the screen moves when
 * they pause, or when another one comes; and for the half second in which it
 * does, nothing on it can be pressed. */
const PAUSE_MS = 1200;
let pressedAt = 0;
let roomLater = null;
window.addEventListener('pointerdown', () => { pressedAt = Date.now(); }, { capture: true, passive: true });
window.addEventListener('resize', () => makeRoom());

function makeRoom(newScreen) {
  clearTimeout(roomLater);
  const bar = document.getElementById('offline-indicator');
  const root = document.documentElement;
  const room = (bar ? bar.offsetHeight : 0) + 'px';
  if (room === (root.style.getPropertyValue('--bar-room') || '0px')) return;
  const pause = pressedAt + PAUSE_MS - Date.now();
  if (pause > 0 && !newScreen) { roomLater = setTimeout(makeRoom, pause); return; }
  root.style.setProperty('--bar-room', room);
  if (newScreen) return;
  root.classList.add('bar-moves');
  setTimeout(() => root.classList.remove('bar-moves'), 500);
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
  otherTabs.onmessage = async (event) => {
    Object.assign(numbered, event.data.numbered);
    await updateOfflineUI();
    await paintWaiting();
  };
}

/* Weak signal raises no event when it gets better: the phone has said
 * "online" all along. So while anything is waiting, ask again. */
const RETRY_AFTER_S = 15;
let retryTimer = null;

async function retryLater() {
  clearTimeout(retryTimer);
  if (!(await entriesHere()).waiting.length) { weakUntil = 0; toldOnRows = false; return; }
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

/* Whether one entry goes behind another. Two marks for one man go in the
 * order they were made, or the older one wins. Nothing about a new man goes
 * before him, nor does a mark for everybody he was among. */
function goesBehind(item, one) {
  if (one.url !== NEW_MAN) return sameMan(one, item);
  const who = new URLSearchParams(item.body).get('worker_id');
  return who === newManId(one) || (!who && MARKS.includes(item.url));
}

/* As it always was, or as a form with a file in it if there is a photo. */
function packed(item, token) {
  const said = withCsrf(item.body, token);
  const headers = item.changed ? { 'X-Change': String(item.changed) } : {};
  if (!item.photo) return { body: said, headers: Object.assign(headers, { 'Content-Type': 'application/x-www-form-urlencoded' }) };
  const form = new FormData();
  new URLSearchParams(said).forEach((value, name) => form.append(name, value));
  form.append('profile_image', item.photo, 'photo.jpg');
  return { body: form, headers };
}

async function drainQueue() {
  if (!syncUser()) return;    // nobody is signed in on this screen
  const here = await entriesHere();
  const items = here.waiting;
  if (!items.length) return;
  let token;
  try { token = await tokenForSending(); } catch (_) { token = null; }
  if (!token) { await updateOfflineUI(); return; }
  let synced = 0;
  const refused = [];
  const held = [];      // left for later in this round
  const notes = [];     // what is said of a new man, now that he is in

  for (const item of items) {
    // What is his waits with a man the server did not accept.
    if (here.refused.concat(refused).some((one) => one.url === NEW_MAN && newManIn(item.body) === newManId(one))) continue;
    // If the one before has to wait, so does this.
    if ((correcting && correcting.id === item.id) || held.some((one) => goesBehind(item, one))) {
      held.push(item);
      continue;
    }
    try {
      // The token stored with it may be hours old by now.
      const sent = packed(item, token);
      const res = await fetchWithin(fetch, item.url, {
        method: item.method,
        headers: Object.assign(sent.headers, {
          'Accept': 'application/json',
          // Entries queued before they carried a number get one made of what
          // was stored with them, so it is still the same on every attempt.
          [ONCE_HEADER]: item.ref || `old-${item.timestamp}-${item.id}`,
          // How long ago the button was pressed. A man marked at eight whose
          // entry arrives at two came at eight. Sent as a length of time and
          // not as a clock reading, because phones are often set wrong.
          [WAITED_HEADER]: String(Math.max(0, Math.round((Date.now() - item.timestamp) / 1000)))
        }),
        body: sent.body,
        credentials: 'same-origin'
      }, SEND_LIMIT_MS);
      const said = await verdict(res);
      if (said.signIn) { needsSignIn = true; break; }
      if (said.saved) {
        if (item.url === NEW_MAN) {
          const same = await settle(item, said.data.worker, items);
          if (!same || (said.data.duplicate && said.data.change !== (item.changed || 0))) {
            notes.push({ category: 'warning', text: tooLate(item.label.who) });
          }
          if (!said.data.duplicate) notes.push(...(said.data.messages || []).filter((note) => note.category !== 'info'));
        } else {
          await deleteQueuedItem(item.id);
        }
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
      // A photo that does not get through on this line: the small ones may.
      if (item.photo) { held.push(item); continue; }
      break;
    }
  }

  await updateOfflineUI();

  await paintWaiting();

  if (otherTabs && (synced || refused.length)) otherTabs.postMessage('changed');

  if (synced) window.askAgain();

  // In one note: of two, the second lay over the first.
  const said = [];
  const well = notes.filter((note) => note.category === 'success');
  const rest = notes.filter((note) => note.category !== 'success');
  if (synced) said.push(syncText('arrived', 'Uploaded: {n}').replace('{n}', synced));
  (well.length > 2 ? rest : well.concat(rest)).forEach((note) => said.push(note.text));
  if (refused.length === 1) {
    const who = refused[0].label && refused[0].label.who;
    said.push((who ? who + ': ' : '') + refused[0].refused);
  } else if (refused.length) {
    said.push(syncText('refused', 'Not saved: {n}. Press the bar at the top.').replace('{n}', refused.length));
  }
  if (said.length) showSyncToast(said.join(' · '), refused.length ? 'error' : rest.length ? 'warning' : 'success');
}

function showSyncToast(message, type = 'info') {
  const colors = { success: 'bg-green-600', warning: 'bg-yellow-600', info: 'bg-blue-600', error: 'bg-red-600' };
  // One at a time, but for a refusal, which stays until it can have been read.
  document.querySelectorAll('.sync-toast:not(.bg-red-600)').forEach((old) => old.remove());
  const toast = document.createElement('div');
  toast.className = `sync-toast fixed bottom-6 left-1/2 transform -translate-x-1/2 ${colors[type] || colors.info} text-white text-sm px-5 py-3 rounded-xl shadow-lg z-50 flex items-center gap-2 transition-all`;
  // Over the bar at the foot, not on it: a long one is there for twenty
  // seconds, and "Attendance" under it could not be pressed. Gone at a touch.
  const bar = document.querySelector('.app-bottom-nav');
  if (bar && bar.offsetHeight) toast.style.bottom = `${window.innerHeight - bar.getBoundingClientRect().top + 24}px`;
  toast.style.width = 'max-content';      // it was half as wide as the screen, and twice as tall
  toast.style.maxWidth = 'calc(100vw - 2rem)';
  toast.addEventListener('click', () => toast.remove());
  toast.innerHTML = `<i class="fas fa-${type === 'success' ? 'check-circle' : type === 'warning' ? 'exclamation-triangle' : 'info-circle'}"></i>`;
  toast.append(document.createTextNode(' ' + message));   // may hold a name
  document.body.appendChild(toast);
  setTimeout(() => { toast.style.opacity = '0'; setTimeout(() => toast.remove(), 400); }, timeToRead(message, 4000));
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
 * and a mukadam's list. And a new worker. */
const WAITING_FORMS = ['/transactions/save', '/me/team/mark', '/me/team/transaction', NEW_MAN];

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
  if (path === NEW_MAN) return syncText('savedMan', 'New worker saved on this phone');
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
  if (path === NEW_MAN) {
    const where = document.querySelector('#worker-form [name=department] option:checked, #worker-form [name=place] option:checked');
    return { who: said.get('full_name') || '', what: syncText('newMan', 'New worker'),
             where: where ? where.textContent.trim() : said.get('department') };
  }
  const id = said.get('worker_id');
  let who = '';
  if (id) {
    const row = document.querySelector(`.ep-row[data-worker="${CSS.escape(id)}"] .ep-name`);
    const option = document.querySelector(`select[name=worker_id] option[value="${CSS.escape(id)}"],
      #dv-txn-worker option[value="${CSS.escape(id)}"]`);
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
let toldOnRows = false;     // until everything has gone

async function keepOnPhone(path, body, ref, tappedAt) {
  const said = queuedDescription(path);
  const text = await bodyToString(body);
  // Pressing "present" again because the row has not changed yet is the same
  // mark. It is one line in the list behind the bar, not two. Unless he was
  // marked otherwise in between: "present, absent, present" was kept as absent.
  const his = (await entriesHere()).waiting.filter((item) => sameMan(item, { url: path, body: text }));
  const last = his[his.length - 1];
  const again = last && entryKey(last.url, last.body) === entryKey(path, text)
    && tappedAt - last.timestamp < RETRY_WINDOW_MS;
  if (!again) await queueRequest(path, 'POST', text, said, ref, tappedAt);
  await updateOfflineUI();
  await paintWaiting();
  // On a list the row says so. In words for the first man only: with each the
  // note would lie again over the names still to come.
  const who = MARKS.includes(path) && new URLSearchParams(text).get('worker_id');
  const row = who && document.querySelector(`.ep-row[data-worker="${CSS.escape(who)}"]`);
  if (!row || !toldOnRows) showSyncToast(said + '. ' + syncText('later', 'It will upload by itself.'), 'warning');
  toldOnRows = toldOnRows || Boolean(row);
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
  if (newManIn(body)) return true;        // the server does not know him yet
  let items;
  try { items = (await entriesHere()).waiting; } catch (_) { return false; }
  if (!items.length) return false;
  if (Date.now() < weakUntil) return true;
  const mine = { url: path, body: new URLSearchParams(body).toString() };
  return items.some((item) => goesBehind(mine, item));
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
  if (path === NEW_MAN) {
    await keepNewMan(body, form, ref, unanswered.get(key).at);
    unanswered.delete(key);
    return;
  }
  if (!(await sureOnPhone(path, body))) return;
  await keepOnPhone(path, body, ref, unanswered.get(key).at);
  unanswered.delete(key);
  // Left filled in and open, the form asks to be sent again.
  if (form) {
    form.reset();
    const modal = form.closest('[id$="-modal"]');
    if (modal) modal.classList.add('hidden');
  }
}

/* What is waiting, on every screen it belongs to (waiting.js). */
async function paintWaiting() {
  let here;
  try { here = await entriesHere(); } catch (_) { return; }
  window.paintEffects(here);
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
    row.append(item.url === NEW_MAN
      ? button(syncText('correct', 'Correct'), 'correctEntry', item.id, 'bg-accent text-white')
      : button(syncText('again', 'Send again'), 'sendEntryAgain', item.id, 'bg-accent text-white'));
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
  const all = await getQueuedItems();
  const item = all.find((one) => one.id === id);
  // What was marked and paid for him here is about nobody without him.
  const his = item && item.url === NEW_MAN ? all.filter((one) => newManIn(one.body) === newManId(item)) : [];
  if (!confirm(his.length
    ? syncText('sureRemoveMan', 'Remove {who} from the phone? What was written for them here goes too: {n}.')
      .replace('{who}', item.label.who).replace('{n}', his.length)
    : syncText('sureRemove', 'Remove this entry from the phone? It will not be saved.'))) return;
  for (const one of his) await deleteQueuedItem(one.id);
  await deleteQueuedItem(id);
  await updateOfflineUI();
  await paintWaiting();
  await showEntries();
}

/* And when it has arrived, the list shows what the server made of it. */
async function showArrived(item, data) {
  window.hasArrived(item, data);
  if (!MARKS.includes(item.url) || !document.querySelector('.ep-row')) return;
  if (new URLSearchParams(item.body).get('date') !== window.EP_DATE) return;
  if (data.row || data.rows) {
    window.epApplyStats(data.stats);
    window.epApplyRows(data.rows || [data.row]);
    window.dvFollow(data);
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
    // The yes to a question does not make it another entry.
    .filter(([name]) => !['csrf_token', 'again', 'so_much'].includes(name))
    // No photo chosen is a file as well, made anew with the time of each look
    // at it: the same worker, saved again, was another entry, and was added twice.
    .map(([name, v]) => [name, v instanceof File ? v.size && [v.name, v.size, v.lastModified] : v]));
}

function refForEntry(key) {
  const before = unanswered.get(key);
  if (before && Date.now() - before.at < RETRY_WINDOW_MS) return before.ref;
  const ref = newRef();
  unanswered.set(key, { ref, at: Date.now() });
  return ref;
}

/* The same money once more: this worker, this day, this kind, this sum. Or an
 * advance with which the month's come to more than the month is worth.
 *
 * A mukadam gave an advance and wrote it, the owner heard of it and wrote it
 * too, and twice as much was cut from the wages. The server knows, writes
 * nothing, and answers with the question (before_writing in routes.py). A yes
 * goes with the entry, under the number it had, and stays with it if it ends up
 * waiting on this phone. It is of what is there now: 'again' says how many of
 * the same, 'so_much' what the month comes to. After a no nothing was written,
 * and the form is as it was filled in.
 *
 * Asked between two sendings, not within one: its time runs on meanwhile. */
async function orAsk(send, init) {
  if (!init.body || !init.body.set) return send(init);
  init.headers.set(CAN_ASK_HEADER, 'same month');
  for (;;) {
    const res = await send(init);
    const said = res.status === 409 && await res.clone().json().catch(() => null);
    if (!said || !said.ask) return res;
    if (!window.confirm(said.ask)) return declined();
    if (said.same) init.body.set('again', said.same);
    if (said.so_much) init.body.set('so_much', said.so_much);
  }
}

function declined() {
  return new Response(JSON.stringify({ success: false, declined: true, messages: [] }),
    { status: 200, headers: { 'Content-Type': 'application/json', 'X-Declined': '1' } });
}

/* The same questions with no signal, from what is on this phone: the entries
 * still waiting here, and what the server had when the screen was drawn
 * (templates/_money_lately.html). What another phone has written since is not
 * known here. The server finds it when this arrives, and tells the owner. */
const MONEY = ['/api/worker_transaction', '/api/attendance/transaction', '/transactions/save', '/me/team/transaction'];
const IN_ADVANCE = ['advance', 'cash_advance', 'loan'];     // as in routes.py

async function sureOnPhone(path, body) {
  const said = new URLSearchParams(body);
  if (!MONEY.includes(path)) return true;
  const today = new Date(Date.now() + 5.5 * 3600 * 1000).toISOString().slice(0, 10);      // in India
  const day = said.get('date') || today;
  const waiting = (await entriesHere()).waiting.filter((item) => MONEY.includes(item.url))
    .map((item) => new URLSearchParams(item.body));
  const drawn = document.getElementById('money-lately');
  const kinds = JSON.parse(document.getElementById('offline-indicator').dataset.money);
  const lang = document.documentElement.lang === 'hi' ? 'hi-IN' : 'en-IN';
  const rupees = (sum) => '₹' + sum.toLocaleString('en-IN', { minimumFractionDigits: sum % 1 ? 2 : 0, maximumFractionDigits: 2 });
  const words = (name, fallback, more) => Object.entries(Object.assign({
    who: entryLabel(path, body).who.replace(/\s*\([^)]*\)\s*$/, ''), by: '',
  }, more)).reduce((text, [slot, is]) => text.replace('{' + slot + '}', () => is), syncText(name, fallback));
  const asked = [], yes = {};

  const as = (who, kind, sum, on) => [who, kind, Math.round(sum * 100), on || today].join('|');
  const of = (one) => as(one.get('worker_id'), one.get('txn_type'), one.get('amount'), one.get('date'));
  const there = drawn ? JSON.parse(drawn.dataset.lately).map((one) => as(...one)) : [];
  const same = waiting.map(of).concat(there).filter((one) => one === of(said)).length;
  if (same && !said.get('again')) {
    yes.again = same;
    asked.push(words(day === today ? 'sameToday' : 'sameDay',
      '{who}: {sum}, {what}. The same is already written for {day}. Write it again?', {
        sum: rupees(Number(said.get('amount'))), what: (kinds[said.get('txn_type')] || [])[1] || '',
        day: new Date(day + 'T00:00').toLocaleDateString(lang, { day: 'numeric', month: 'long' }) }));
  }

  const month = monthWith(said, day, waiting, drawn, kinds);
  if (month && month.sum > (Number(said.get('so_much')) || 0) + 0.005) {
    yes.so_much = month.sum;
    asked.push(words('month' + month.words, '{who}: with this, the advances of {month} come to {sum}. Is that right?', {
      sum: rupees(month.sum), pay: rupees(month.above),
      month: new Date(day + 'T00:00').toLocaleDateString(lang, { month: 'long' }) }));
  }

  if (!asked.length) return true;
  const sure = window.confirm(asked.join('\n\n'));
  if (sure && body.set) Object.keys(yes).forEach((name) => body.set(name, yes[name]));
  return sure;
}

/* What the month's advances come to with this one, if it takes them past what
 * the month is worth, or ten days' pay further than that (goes_past in
 * routes.py). Of the month the screen was drawn in: of another this phone
 * does not know what was given. Nor on a screen kept since before the figures
 * were on it. A worker added on this phone was given nothing that is not here
 * too, and what they earn is on the list money is given from. */
function monthWith(said, day, waiting, drawn, kinds) {
  if (!drawn || !drawn.dataset.month || !IN_ADVANCE.includes(said.get('txn_type'))) return null;
  const known = JSON.parse(drawn.dataset.month), id = said.get('worker_id'), sum = Number(said.get('amount'));
  if (known.month !== day.slice(0, 7)) return null;
  const added = newManIn(said) && document.querySelector(`#txn-worker option[value="${CSS.escape(id)}"]`);
  const [had, above, words] = known.of[id] || [0, Number(added && added.dataset.askAbove) || 0, 0];
  const all = waiting.filter((one) => one.get('worker_id') === id && (one.get('date') || day).slice(0, 7) === known.month
      && (kinds[one.get('txn_type')] || [])[0] === 'deduction')
    .reduce((total, one) => total + Number(one.get('amount')), had);
  const past = (total) => Math.ceil(3 * (Math.round(total * 100) - above * 100) / (above * 100));
  // Above it all by itself: that was asked where it was typed (actions.js).
  if (!above || sum > above || past(all + sum) <= Math.max(0, past(all))) return null;
  return { sum: Math.round((all + sum) * 100) / 100, above, words };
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
    const answer = await orAsk((now) => fetchWithin(nativeFetch, url, now, TAP_LIMIT_MS),
      Object.assign({}, init, { headers }));
    if (await wantsSignIn(answer)) throw new TypeError('sign in first');
    if (answer.status < 500) unanswered.delete(key);
    return answer;
  }
  // It cannot wait on the phone, so the person is told in the end. A photo on
  // a weak line may honestly take longer than any limit.
  const withFile = init.body instanceof FormData
    && [...init.body.values()].some((v) => v instanceof File && v.size);
  const res = await orAsk((now) => (withFile ? nativeFetch(url, now)
    : fetchWithin(nativeFetch, url, now, SEND_LIMIT_MS)), Object.assign({}, init, { headers }));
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
    // The screen may still have him without his number.
    const known = numbered[newManIn(init.body)];
    if (known && init.body.set) init.body.set('worker_id', known);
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
        const res = await orAsk((now) => fetchWithin(nativeFetch, url, now, TAP_LIMIT_MS),
          Object.assign({}, init, { headers }));
        if (!(await wantsSignIn(res))) {
          if (res.status < 500) unanswered.delete(key);
          return res;
        }
      } catch (_) { /* no answer: it goes on the phone */ }
    }
    if (!(await sureOnPhone(path, init.body))) return declined();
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
  // After the form's own script, which runs once the screen is in place.
  if (window.location.pathname === NEW_MAN) setTimeout(fillInAgain);
  else correcting = null;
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
