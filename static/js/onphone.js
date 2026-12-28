/* ==========================================================================
 * What the phone already has, shown before the server answers.
 *
 * sw.js keeps every screen. This file does what the screen itself has to do:
 *
 *   1. a kept screen is replaced when the server's newer one arrives
 *   2. a screen kept since yesterday is not marked on yesterday's date
 *   3. the last answer about a worker or a day is kept in IndexedDB ("keep"),
 *      for the gate with no signal. Answers are not kept by the service worker.
 *   4. a name is looked for in the lists that are here, when the server that
 *      does it otherwise cannot be asked
 *
 * Entries still to be sent are another store: offline-sync.js.
 * ========================================================================== */
(function () {
    'use strict';

    var DAY_MS = 24 * 3600 * 1000;

    function shell() {
        // app.js declares it with const, which does not put it on window.
        return typeof NativeShell === 'undefined' ? null : NativeShell;
    }

    /* ── The clock ────────────────────────────────────────────────────────
     * A phone's clock is often wrong, so today is not read off it. The screen
     * says when the server drew it; the phone's clock is only used to measure
     * how long ago that was. */
    var drawn = null;          // {server: ms, phone: ms}

    function drawnAt() {
        var bar = document.getElementById('offline-indicator');
        return Number(bar && bar.dataset.drawn) || 0;
    }

    function istDay(ms) {
        return new Date(ms + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
    }

    function serverNow() {
        return drawn ? drawn.server + Math.max(0, Date.now() - drawn.phone) : 0;
    }

    /* When this very screen was put on the phone; now, if it just arrived. */
    async function readClock() {
        var server = drawnAt();
        if (!server) { drawn = null; return; }
        var phone = Number(document.getElementById('offline-indicator').dataset.keptAt);
        if (phone) { drawn = { server: server, phone: phone }; return; }       // looked for on the phone, below
        phone = Date.now();
        try {
            var kept = await caches.match(location.href, { ignoreVary: true });
            var at = kept && Number(kept.headers.get('X-Kept-At'));
            if (at && (await kept.text()).indexOf('data-drawn="' + server + '"') !== -1) phone = at;
        } catch (e) { /* no storage: it cannot be a kept one */ }
        drawn = { server: server, phone: phone };
    }

    /* ── A new day ──────────────────────────────────────────────────────── */
    function turnTheDay() {
        if (!drawn) return;
        var was = istDay(drawn.server);
        var now = istDay(serverNow());
        // Somebody who asked for a day by name gets that day.
        if (was === now || new URLSearchParams(location.search).get('date')) return;

        if (window.EP_DATE === was) window.EP_DATE = now;
        if (window.DV_SELECTED === was) window.DV_SELECTED = now;
        if (window.SCAN_TODAY === was) window.SCAN_TODAY = now;
        document.querySelectorAll('input[name="date"]').forEach(function (input) {
            if (input.max === was) input.max = now;
            if (input.value !== was) return;
            input.defaultValue = now;
            input.value = now;
        });
        // The form of a new worker, filled in with the day it was drawn. Not
        // one that is being put right (offline-sync.js): that day was written.
        if (document.querySelector('#worker-form:not([data-entry])') && location.pathname === '/add_worker') {
            [['join_date', was, now], ['account_from', was.slice(0, 8) + '01', now.slice(0, 8) + '01']].forEach(function (day) {
                var input = document.querySelector('#worker-form [name=' + day[0] + ']');
                if (input && input.value === day[1]) input.value = input.defaultValue = day[2];
            });
        }
        document.querySelectorAll('[data-ms-param-date="' + was + '"]').forEach(function (bar) {
            bar.setAttribute('data-ms-param-date', now);
        });
        document.querySelectorAll('[data-gone][data-date="' + was + '"]').forEach(function (el) {
            el.dataset.date = now;
            el.classList.add('hidden');
        });

        // What was marked was marked for yesterday.
        var blank = window.syncText ? syncText('notMarked', 'not marked') : 'not marked';
        document.querySelectorAll('.ep-row').forEach(function (row) {
            row.querySelectorAll('.ep-pill-on').forEach(function (p) { p.classList.remove('ep-pill-on'); });
            row.querySelectorAll('.ep-extra, .ep-adjust').forEach(function (el) { el.style.display = 'none'; });
            row.dataset.left = '';
            var meta = row.querySelector('[data-role="meta"]');
            if (meta) meta.textContent = meta.textContent.split(' · ')[0].trim() + ' · ' + blank;
        });
        document.querySelectorAll('[data-role="team-status"]').forEach(function (el) { el.textContent = blank; });
        if (window.dayIsNew) window.dayIsNew(now);
        document.querySelectorAll('[data-only-today]').forEach(function (el) { el.style.display = 'none'; });
        var header = document.getElementById('current-date');
        if (header) header.textContent = dateWords(serverNow(), true);
        document.querySelectorAll('.ep-group').forEach(function (el) { el.style.display = 'none'; });
        var day = document.querySelector('.att-day span');
        if (day && day.firstChild) day.firstChild.textContent = dateWords(serverNow(), true) + ' ';
        drawn = { server: serverNow(), phone: Date.now(), since: drawn.since || drawn.server };
        if (window.paintWaiting) window.paintWaiting();
    }

    function dateWords(ms, weekday) {
        var lang = document.documentElement.lang === 'hi' ? 'hi-IN' : 'en-IN';
        return new Date(ms).toLocaleDateString(lang, {
            timeZone: 'Asia/Kolkata', weekday: weekday ? 'short' : undefined,
            day: 'numeric', month: weekday ? 'long' : 'short',
            year: weekday ? 'numeric' : undefined });
    }

    /* "24 Dec, 7:10 pm": how old the figures on this screen are, when there is
     * no signal to bring newer ones. '' while they are fresh. */
    window.keptSince = function () {
        if (!drawn) return '';
        var since = drawn.since || drawn.server;
        if (serverNow() - since < 10 * 60 * 1000) return '';
        var lang = document.documentElement.lang === 'hi' ? 'hi-IN' : 'en-IN';
        return dateWords(since) + ', ' + new Date(since).toLocaleTimeString(lang, {
            timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit' });
    };

    async function lookAtClock() {
        await readClock();
        turnTheDay();
        if (window.updateOfflineUI) window.updateOfflineUI();
    }
    window.onPhoneClock = lookAtClock;

    document.addEventListener('DOMContentLoaded', lookAtClock);
    document.addEventListener('page:load', lookAtClock);
    // Left open in the pocket since last night.
    document.addEventListener('visibilitychange', function () { if (!document.hidden) turnTheDay(); });
    document.addEventListener('resume', turnTheDay);
    setInterval(turnTheDay, 60 * 1000);

    /* ── The newer screen ─────────────────────────────────────────────────
     * The kept screen is shown at once and the server's is fetched behind it.
     * It used to be shown only the next time. Not while somebody is typing,
     * choosing, or has something open: it waits for them. */
    var fresher = null;

    function busy() {
        var on = document.activeElement;
        if (on && /^(INPUT|SELECT|TEXTAREA)$/.test(on.tagName)) return true;
        if (window.MultiSelect && window.MultiSelect.scope) return true;
        // A list is being marked, and the newer one has them in another order.
        if (Date.now() - (window.markedAt || 0) < 60 * 1000) return true;
        // A day is open on Attendance.
        if (document.querySelector('#day-panel-body > :not(.dv-muted)')) return true;
        if (document.querySelector('[id$="-modal"]:not(.hidden)')) return true;
        return Array.prototype.some.call(
            document.querySelectorAll('#mobile-app input, #mobile-app select, #mobile-app textarea'),
            function (field) {
                if (field.type === 'hidden') return false;
                if (field.type === 'checkbox' || field.type === 'radio') {
                    return field.checked !== field.defaultChecked;
                }
                if (field.tagName === 'SELECT') {
                    if (!field.options.length) return false;
                    var first = Array.prototype.findIndex.call(field.options,
                        function (o) { return o.defaultSelected; });
                    return field.selectedIndex !== Math.max(0, first);
                }
                return field.value !== field.defaultValue;
            });
    }

    async function showFresher() {
        var app = shell();
        if (!fresher || !app) return;
        if (fresher.url !== location.href.split('#')[0] || Date.now() > fresher.until) { fresher = null; return; }
        // The camera would start again.
        if (location.pathname === '/scan') { fresher = null; return; }
        if (busy() || app.navigating) return;
        var want = fresher;
        fresher = null;
        var html = want.html;
        if (!html) {
            var kept = await caches.match(want.url, { ignoreVary: true });
            if (!kept) return;
            html = await kept.text();
        }
        if (want.url !== location.href.split('#')[0] || busy() || app.navigating) return;
        app.saveScroll();
        document.dispatchEvent(new Event('page:before-swap'));
        var notes = Array.prototype.slice.call(document.querySelectorAll('.sync-toast'));
        app.render(html, location.href, false);
        // The same screen with newer figures, not another screen arriving. What
        // was being said, "added, with ID CO005", is let finish.
        notes.forEach(function (note) { document.body.appendChild(note); });
        var screen = document.getElementById('mobile-app');
        if (screen) screen.classList.remove('screen-pop', 'screen-push');
    }

    /* The screen as the server has it now, after something has reached it. */
    window.refreshScreen = async function () {
        var url = location.href.split('#')[0];
        try {
            var res = await window.fetch(url, { credentials: 'same-origin', headers: { Accept: 'text/html' } });
            if (!res.ok || res.redirected) return;
            fresher = { url: url, html: await res.text(), until: Date.now() + 5 * 60 * 1000 };
            showFresher();
        } catch (e) { /* the next opening will have it */ }
    };
    setInterval(showFresher, 3000);
    // That was the screen before this one.
    document.addEventListener('page:load', function () { window.markedAt = 0; });

    /* Nobody is signed in any more. Not out of somebody's hands: what is being
     * typed is let finish, and an entry on its way gets its answer first, or
     * is put on the phone (offline-sync.js). */
    function leave(since) {
        if (location.pathname === '/login') return;
        var sending = typeof unanswered !== 'undefined' && unanswered.size && Date.now() - since < 30 * 1000;
        if (busy() || sending) setTimeout(leave, 1000, since); else location.replace('/login');
    }

    /* ── A name, looked for on the phone ─────────────────────────────────
     * The server looks through the names. With no signal nobody did: "this
     * screen is not on this phone", over a list that was on it. So it is done
     * here: the list without the search, and the pages after it, which are on
     * the phone, with only the rows that have the name left in. They are the
     * server's own rows, so they are pressed and marked like any other.
     *
     * In the templates: data-kept-list, and on each row data-find-text. */
    var LISTS = /^\/(attendance|workers|assignments)$/;
    var PATIENCE_MS = 4500;             // sw.js shows a kept screen after four seconds, if there is one

    function typedIn(url) { return (url.searchParams.get('search') || '').trim().toLowerCase(); }

    /* Its address with what says nothing left out: "site=0", or the date when it
     * is today. That one would open the whole day under the list (attendance.html). */
    function plain(url) {
        var today = istDay(serverNow() || Date.now()), said = new URLSearchParams();
        url.searchParams.forEach(function (value, name) {
            if (/^(0|all|\s*)$/.test(value) || (name === 'date' && value === today)) return;
            said.append(name, value.trim());
        });
        said.sort();
        return url.pathname + (said.toString() ? '?' + said : '');
    }

    /* The list it is about, all of it. */
    function listOf(url) {
        var whole = new URL(url.href);
        ['search', 'start', 'page'].forEach(function (name) { whole.searchParams.delete(name); });
        return plain(whole);
    }

    async function readKept(kept) {
        if (!kept) return null;
        var doc = new DOMParser().parseFromString(await kept.text(), 'text/html');
        return { at: Number(kept.headers.get('X-Kept-At')) || 0, doc: doc, list: doc.querySelector('[data-kept-list]'),
                 next: doc.querySelector('[data-kept-pager] [rel=next]') };
    }

    /* The newest copy of its first page. */
    async function firstPageOf(url) {
        var want = listOf(url), newest = null, at = -1;
        var stores = await caches.keys();
        for (var i = 0; i < stores.length; i += 1) {
            var store = await caches.open(stores[i]);
            var here = (await store.keys()).filter(function (one) {
                var page = new URL(one.url), say = page.searchParams;
                return page.origin === location.origin && page.pathname === url.pathname && !typedIn(page)
                    && !(say.get('start') > 0) && !(say.get('page') > 1) && listOf(page) === want;
            });
            for (var k = 0; k < here.length; k += 1) {
                var kept = await store.match(here[k], { ignoreVary: true });
                var when = Number(kept && kept.headers.get('X-Kept-At')) || 0;
                if (kept && when > at) { newest = kept; at = when; }
            }
        }
        return readKept(newest);
    }

    /* The screen the server would have answered with, or null. */
    async function lookHere(url) {
        var first = await firstPageOf(url);
        if (!first || !first.list) return null;
        var doc = first.doc, list = first.list, typed = typedIn(url), oldest = first, some = false;
        function all(what) { return Array.prototype.slice.call(doc.querySelectorAll(what)); }
        function rows(group) {
            return all('[data-kept-list] [data-find-text]' + (group && group !== 'all' ? '[data-kept-group="' + group + '"]' : ''));
        }

        if (typed) {
            var there = {};
            rows().forEach(function (row) { there[row.dataset.findText] = true; });
            for (var next = first.next, turned = {}; next && !turned[next.getAttribute('href')];) {
                turned[next.getAttribute('href')] = true;
                var more = await readKept(await caches.match(next.getAttribute('href'), { ignoreVary: true }));
                if (!more || !more.list) { some = true; break; }
                if (more.at < oldest.at) oldest = more;
                Array.prototype.slice.call(more.list.children).forEach(function (one) {
                    if (one.matches('[data-find-text]') ? there[one.dataset.findText]
                        : !one.dataset.keptHead || list.querySelector('[data-kept-head="' + one.dataset.keptHead + '"]')) return;
                    there[one.dataset.findText] = true;
                    list.appendChild(one);
                });
                next = more.next;
            }
            // Somebody moves to another page when he is marked, and is on neither
            // if these two were put on the phone at different times.
            var pager = doc.querySelector('[data-kept-pager]'), looked = rows().length;
            if (pager && looked < Number(pager.dataset.keptPager)) some = true;
            rows().forEach(function (row) {
                if (row.dataset.findText.toLowerCase().indexOf(typed) === -1) row.remove();
            });
            all('[data-kept-count]').forEach(function (word) { word.textContent = rows(word.dataset.keptCount).length; });
            all('[data-kept-head]').forEach(function (head) { if (!rows(head.dataset.keptHead).length) head.remove(); });
            all('[data-kept-pager]').forEach(function (nav) { nav.remove(); });
            all('[data-kept-part]').forEach(function (line) {
                line.hidden = !some;
                line.textContent = line.textContent.replace('{n}', looked);
            });
            if (!rows().length) {
                var none = doc.querySelector('[data-kept-none]');
                if (none) list.before(none.content);
                all('[data-with-names], [data-ms-bar]').forEach(function (one) { one.remove(); });
            }
            all('[data-search]').forEach(function (one) { one.setAttribute('data-search', typed); });
            all('input[name=search]').forEach(function (box) { box.setAttribute('value', url.searchParams.get('search').trim()); });
        }
        // As old as the oldest of what it was put together from.
        var bar = doc.getElementById('offline-indicator');
        bar.setAttribute('data-drawn', oldest.doc.getElementById('offline-indicator').dataset.drawn);
        bar.setAttribute('data-kept-at', oldest.at);
        var page = new Response('<!doctype html>' + doc.documentElement.outerHTML, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
        Object.defineProperty(page, 'url', { value: new URL(plain(url), location.href).href });
        return { keptAt: oldest.at, page: page };
    }

    /* `asked` is on its way to the server (NativeShell.visit). Its answer, if
     * there is one in a few seconds; otherwise what can be found here, and the
     * server's instead of that when it does come. */
    window.orFromPhone = async function (href, asked) {
        var url = new URL(href, location.href);
        if (!LISTS.test(url.pathname) || url.searchParams.get('start') > 0 || url.searchParams.get('page') > 1) return asked;
        var answer = await Promise.race([asked.catch(function () { return 'none'; }),
            new Promise(function (go) { setTimeout(go, PATIENCE_MS); })]);
        var kept = Number(answer && answer.headers && answer.headers.get('X-Kept-At'));
        if (answer && answer !== 'none' && answer.status < 500 && !(kept && typedIn(url) && !navigator.onLine)) return answer;
        var own = await lookHere(url).catch(function () { return null; });
        // This very search, kept since it was last made, unless the list is newer.
        if (kept && !(own && own.keptAt > kept)) return answer;
        if (!own) return asked;
        if (!answer) {
            asked.then(async function (late) {
                if (!late.ok || late.redirected) return;
                var html = await late.text();
                await new Promise(function (go) { setTimeout(go, 1000); });       // what was found here is up by then
                fresher = { url: own.page.url, html: html, until: Date.now() + 5 * 60 * 1000 };
                showFresher();
            }).catch(function () {});
        }
        return own.page;
    };

    // It was put together with no signal, and there is one again.
    window.addEventListener('online', function () {
        setTimeout(function () {
            if (document.getElementById('offline-indicator').dataset.keptAt) window.refreshScreen();
        }, 1500);
    });

    /* ── The list of the day, kept as it is ───────────────────────────────
     * It goes on over the page when there are more than fifty. A munshi at the
     * gate had on his phone those pages he had turned to, and whoever is marked
     * moves from one to another: so when the first has come anew, the ones after
     * it come behind it.
     *
     * And the copy was from before he marked anybody. The signal went, he opened
     * the list again, and all those he had marked were "not marked". */
    function mayAsk() {
        return navigator.onLine && navigator.serviceWorker && navigator.serviceWorker.controller;
    }

    async function keepPage(address) {
        var res = await window.fetch(address, { credentials: 'same-origin', headers: { Accept: 'text/html', 'X-For-Phone': '1' } });
        return res.ok && !res.redirected ? readKept(res) : null;
    }

    async function keepAfter(page) {
        for (var i = 0; page && page.next && i < 20; i += 1) {
            page = await keepPage(page.next.getAttribute('href'));
            await new Promise(function (go) { setTimeout(go, 150); });
        }
    }

    var followedAt = 0;
    async function keepWhatFollows() {
        if (location.pathname !== '/attendance' || !document.querySelector('[data-kept-pager] [rel=next]')) return;
        if (!mayAsk() || Date.now() - followedAt < 60 * 1000) return;
        try {
            var page = await firstPageOf(new URL('/attendance', location.href));
            var after = page && page.next && await caches.match(page.next.getAttribute('href'), { ignoreVary: true });
            if (after && Number(after.headers.get('X-Kept-At')) > page.at) return;
            followedAt = Date.now();
            await keepAfter(page);
        } catch (why) { followedAt = 0; }           // the signal went; next time
    }
    function soonKeep() { setTimeout(keepWhatFollows, 2000); }
    document.addEventListener('DOMContentLoaded', soonKeep);
    document.addEventListener('page:load', soonKeep);

    var marked = null;              // {first, last: when, page: the list} what the copy has not got
    document.addEventListener('marked', function () {
        var other = location.pathname === '/attendance' && window.EP_DATE && window.EP_DATE !== istDay(serverNow());
        marked = { first: marked ? marked.first : Date.now(), last: Date.now(), page: '/attendance' + (other ? '?date=' + window.EP_DATE : '') };
    });
    async function keepMarks() {
        if (!marked || !mayAsk()) return;
        var was = marked;
        marked = null;
        try {
            await keepAfter(await keepPage(was.page));
        } catch (why) {                     // the line carries nothing: in a quarter of a minute
            var later = Date.now() + 12 * 1000;
            marked = marked || { first: later, last: later, page: was.page };
        }
    }
    // When they pause, or every half minute if they do not; or leave the screen.
    setInterval(function () {
        if (marked && (Date.now() - marked.last > 3000 || Date.now() - marked.first > 30 * 1000)) keepMarks();
    }, 1000);
    document.addEventListener('page:before-swap', keepMarks);

    if (navigator.serviceWorker) {
        navigator.serviceWorker.addEventListener('message', function (event) {
            if (event.data && event.data.type === 'signed-out') { setTimeout(leave, 1000, Date.now()); return; }
            if (!event.data || event.data.type !== 'page-fresh') return;
            fresher = { url: event.data.url, until: Date.now() + 5 * 60 * 1000 };
            showFresher();
        });
    }

    /* ── "keep": the last answer about a worker, or a day ─────────────────
     * sw.js empties this store when somebody signs out. */
    var KEPT = /^\/api\/(worker_lookup$|attendance\/day\/)/;
    var LIMIT_MS = 12 * 1000;

    function store(mode, work) {
        return new Promise(function (resolve, reject) {
            var open = indexedDB.open('smartworker-keep', 1);
            open.onupgradeneeded = function () {
                open.result.createObjectStore('keep', { keyPath: 'key' });
            };
            open.onerror = function () { reject(open.error); };
            open.onsuccess = function () {
                var db = open.result;
                var tx = db.transaction('keep', mode);
                var got = work(tx.objectStore('keep'));
                tx.oncomplete = function () { db.close(); resolve(got && got.result); };
                tx.onerror = tx.onabort = function () { db.close(); reject(tx.error); };
            };
        });
    }

    /* For the list of screens that are on the phone (wholeapp.js). */
    window.phoneKeep = {
        get: function (key) {
            return store('readonly', function (all) { return all.get(key); }).then(function (row) { return row && row.data; });
        },
        put: function (key, data) {
            return store('readwrite', function (all) { return all.put({ key: key, at: Date.now(), data: data }); });
        }
    };

    function keepAnswer(key, data) {
        store('readwrite', function (all) {
            all.put({ key: key, at: Date.now(), data: data });
            all.openCursor().onsuccess = function (e) {
                var row = e.target.result;
                if (!row) return;
                if (Date.now() - row.value.at > 14 * DAY_MS) row.delete();
                row.continue();
            };
        }).catch(function () {});
    }

    async function keptAnswer(key) {
        var row = await store('readonly', function (all) { return all.get(key); }).catch(function () {});
        if (!row) return null;
        var data = row.data;
        // Who he is still holds. Whether he is in does not, a day later.
        if (data.worker && istDay(row.at) !== istDay(Date.now())) {
            data.attendance = { status: null, check_in: null, check_out: null, overtime_minutes: 0,
                                late_minutes: 0, can_check_in: true, can_check_out: false, shift_open: false };
            data.closure = null;
        }
        return new Response(JSON.stringify(data),
            { status: 200, headers: { 'Content-Type': 'application/json', 'X-Kept': '1' } });
    }

    /* Put out by a new password, or switched off. sw.js sees the screens and
     * not the answers, and an app that lies open asks for answers only: it is
     * told by whoever hears of it first. */
    function heard(res) {
        var worker = navigator.serviceWorker && navigator.serviceWorker.controller;
        if (worker && res.headers.get('X-Signed-Out')) worker.postMessage({ type: 'signed-out' });
        return res;
    }

    var plainFetch = window.fetch.bind(window);
    function nativeFetch(input, init) { return plainFetch(input, init).then(heard); }
    window.fetch = async function (input, init) {
        var method = ((init && init.method) || 'GET').toUpperCase();
        var bar = document.getElementById('offline-indicator');
        var user = bar && bar.dataset.user;
        if (typeof input !== 'string' || method !== 'GET' || !user) return nativeFetch(input, init);
        var url = new URL(input, location.href);
        if (url.origin !== location.origin || !KEPT.test(url.pathname)) return nativeFetch(input, init);

        var key = user + ' ' + url.pathname + url.search.toUpperCase();
        try {
            // A screen with a limit of its own (the day on Attendance) keeps it.
            var res = init && init.signal ? await nativeFetch(input, init)
                : await window.fetchWithin(nativeFetch, input, init, LIMIT_MS);
            if (NO_ANSWER.indexOf(res.status) !== -1) throw new TypeError('no answer from the app');
            if (res.ok) {
                res.clone().json().then(function (data) {
                    var now = document.getElementById('offline-indicator');
                    if (data.success && now && now.dataset.user === user) keepAnswer(key, data);
                }).catch(function () {});
            }
            return res;
        } catch (err) {
            var kept = await keptAnswer(key);
            if (kept) return kept;
            throw err;
        }
    };
})();
