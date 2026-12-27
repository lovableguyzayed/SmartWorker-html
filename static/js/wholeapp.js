/* The whole app on the owner's phone, not only the screens he has opened.
 *
 * The main screens were always fetched ahead (app.js). Every worker's own
 * page, account, attendance and payslip was not, so each opened after a wait
 * the first time and not at all with no signal; nor was a photo that had not
 * been scrolled to. The server says which screens there are and gives each a
 * stamp of what is in it (/api/phone/pages); the ones whose stamp has changed
 * are fetched, one after the other, and sw.js puts them with the rest.
 *
 *   * Looked at when the app opens, comes back to the front, gets a signal,
 *     and every five minutes: what somebody changes on another phone is here
 *     without being asked for.
 *   * The list of stamps is in the store sw.js empties when the person
 *     changes, with the pages it is about.
 *   * Never in the way: one at a time, with a breath between, not while the
 *     app is out of sight, and not on a phone set to save data. */
(function () {
    'use strict';
    var ROW = 'whole-app';
    var EVERY = 5 * 60 * 1000;
    var running = false;
    var lastRun = 0;

    function owner() {
        var bar = document.getElementById('offline-indicator');
        return !!(bar && bar.dataset.backupMark);
    }
    function say(name, fallback) {
        return typeof window.syncText === 'function' ? window.syncText(name, fallback) : fallback;
    }
    function wait(ms) { return new Promise(function (done) { setTimeout(done, ms); }); }
    function mayRun() {
        return owner() && navigator.onLine && document.visibilityState === 'visible'
            && navigator.serviceWorker && navigator.serviceWorker.controller
            && !(navigator.connection && navigator.connection.saveData);
    }

    function photo(address) {
        return caches.match(address, { ignoreVary: true }).then(function (kept) {
            if (kept) return true;
            return new Promise(function (done) {
                var img = new Image();
                img.onload = function () { done(true); };
                img.onerror = function () { done(false); };
                img.src = address;
            });
        });
    }

    /* The files a screen asks for: the payslip has the PDF maker with it, and
     * without that it opens and does nothing. */
    var looked = {};
    async function filesOf(html) {
        var found = html.match(/(?:src|href)="\/static\/[^"]+"/g) || [];
        for (var i = 0; i < found.length; i += 1) {
            var address = found[i].replace(/^[^"]*"|"$/g, '').replace(/&amp;/g, '&');
            if (looked[address]) continue;
            looked[address] = true;
            if (!(await caches.match(address, { ignoreVary: true }))) await fetch(address).then(function (r) { return r.blob(); });
        }
    }

    /* What is really on the phone. The list can say more than there is: a
     * phone short of room lets pages go by itself, and so does a sign-out in
     * the middle of a run. A screen that is not there is fetched again. */
    async function onlyWhatIsHere(kept) {
        var here = {};
        var names = await caches.keys();
        for (var i = 0; i < names.length; i += 1) {
            (await (await caches.open(names[i])).keys()).forEach(function (one) {
                var at = new URL(one.url);
                here[at.pathname + at.search] = true;
            });
        }
        Object.keys(kept.pages).forEach(function (page) {
            if (!here[page]) { delete kept.pages[page]; kept.whole = false; }
        });
        return kept;
    }

    async function run() {
        if (running || !mayRun()) return false;
        running = true;
        lastRun = Date.now();
        try {
            var kept = (await window.phoneKeep.get(ROW).catch(function () {})) || { pages: {}, stamp: '' };
            await onlyWhatIsHere(kept);
            var res = await fetch('/api/phone/pages?have=' + encodeURIComponent(kept.whole ? kept.stamp : ''),
                { credentials: 'same-origin', headers: { Accept: 'application/json' } });
            if (res.redirected || !res.ok) return false;
            if (res.status === 204) { kept.at = Date.now(); await window.phoneKeep.put(ROW, kept); show(kept); return true; }
            var list = await res.json();
            var were = kept.pages;
            var now = { pages: {}, stamp: list.stamp, all: list.pages.length, photos: 0, at: kept.at, whole: false };
            // A screen that is no more, of a worker who was erased, is let go.
            list.pages.forEach(function (page) { if (were[page[0]]) now.pages[page[0]] = were[page[0]]; });
            var here = location.pathname + location.search;
            var newer = list.pages.filter(function (page) { return were[page[0]] !== page[1]; });
            for (var i = 0; i < newer.length; i += 1) {
                if (!mayRun()) return false;
                var url = newer[i][0];
                var got = await fetch(url, { credentials: 'same-origin', headers: { Accept: 'text/html', 'X-For-Phone': '1' } });
                if (got.redirected) return false;           // signed out meanwhile
                if (got.ok) {
                    await filesOf(await got.text());
                    now.pages[url] = newer[i][1];
                    if (were[url] && url === location.pathname + location.search && url === here && window.refreshScreen) {
                        window.refreshScreen();
                    }
                }
                if (i % 10 === 9) { await window.phoneKeep.put(ROW, now); show(now); }
                await wait(150);
            }
            for (var k = 0; k < list.photos.length; k += 1) {
                if (!mayRun()) return false;
                if (await photo(list.photos[k])) now.photos += 1;
            }
            now.allPhotos = list.photos.length;
            now.whole = Object.keys(now.pages).length === now.all;
            now.at = Date.now();
            await window.phoneKeep.put(ROW, now);
            show(now);
            return true;
        } catch (why) {
            return false;               // the signal went; it goes on next time
        } finally {
            running = false;
        }
    }

    function show(kept) {
        var line = document.querySelector('[data-whole-app]');
        if (!line) return;
        var text = say('partHere', 'Coming: {n} of {all} screens').replace('{n}', Object.keys(kept.pages || {}).length)
            .replace('{all}', kept.all || '…');
        if (kept.whole) {
            text = say('allHere', '{n} screens and {p} photos. Newest: {t}').replace('{n}', kept.all).replace('{p}', kept.photos || 0)
                .replace('{t}', new Date(kept.at).toLocaleString(document.documentElement.lang === 'hi' ? 'hi-IN' : 'en-IN',
                    { day: 'numeric', month: 'long', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' }));
        }
        line.textContent = text;
    }
    function showKept() {
        if (!document.querySelector('[data-whole-app]') || !window.phoneKeep) return;
        window.phoneKeep.get(ROW).then(function (kept) { if (kept) show(kept); }).catch(function () {});
    }

    window.wholeApp = run;
    window.addEventListener('load', function () { showKept(); setTimeout(run, 6000); });
    document.addEventListener('page:load', function () {
        showKept();
        if (Date.now() - lastRun > 60 * 1000) setTimeout(run, 3000);
    });
    window.addEventListener('online', function () { setTimeout(run, 4000); });
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible' && Date.now() - lastRun > 60 * 1000) setTimeout(run, 2000);
    });
    setInterval(run, EVERY);
})();
