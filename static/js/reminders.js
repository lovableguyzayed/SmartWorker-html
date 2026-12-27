/* ==========================================================================
 * Hands the phone its plan of reminders.
 *
 * What to remind of, and when, is decided in one place: reminders.py. This
 * file asks for that plan and gives it to the app (Reminders.java), which sets
 * the phone's own alarms. Only entries still waiting on this phone are made
 * here, because the server cannot know of them.
 *
 * Nothing is asked of anybody when the app opens. There is a card on Home;
 * Android's own question comes after "Turn on".
 * ========================================================================== */
(function () {
    'use strict';

    var EVERY_MS = 10 * 60 * 1000;      // asked again at most this often, unless something was saved
    var ready = null;                   // {state: ...} once the app has answered
    var lastAsked = 0;

    function me() {
        var bar = document.getElementById('offline-indicator');
        return (bar && bar.dataset.user) || '';
    }

    /* Per login: two people may share the phone. */
    function saved(name, value) {
        var key = 'remind-' + name + '-' + me();
        try {
            if (value === undefined) return localStorage.getItem(key);
            if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value);
        } catch (e) { /* storage blocked: reminders stay off */ }
        return null;
    }

    function native(action, args) {
        return new Promise(function (resolve, reject) {
            if (!window.cordova || !window.cordova.exec) { reject(new Error('no app')); return; }
            window.cordova.exec(resolve, reject, 'RemoteBridge', action, args || []);
        });
    }

    function inApp() {
        return Boolean(window.cordova) || /SmartWorkerApp\//.test(navigator.userAgent);
    }

    function off() {
        return (saved('off') || '').split(',').filter(Boolean);
    }

    function address() {
        return '/api/reminders' + (off().length ? '?off=' + off().join(',') : '');
    }

    /* ── The plan ─────────────────────────────────────────────────────────── */
    function wanted() { return Boolean(ready && me() && saved('on') === '1'); }

    async function hand(force) {
        if (!wanted()) return;
        await handWaiting();
        if (!navigator.onLine || (!force && Date.now() - lastAsked < EVERY_MS)) return;
        lastAsked = Date.now();
        var from = address() + (force ? (off().length ? '&' : '?') + 'fresh=1' : '');
        var res = await fetch(from, { credentials: 'same-origin', cache: 'no-store' });
        if (!res.ok) return;
        var plan = await res.json();
        if (!plan.success || plan.user !== me()) return;
        saved('words', JSON.stringify({ on_phone: plan.on_phone, test: plan.test }));
        await native('remindPlan', [plan, location.origin, address()]);
        await handWaiting();
    }

    /* Entries on this phone: four times a day while there are any, and as soon
     * as the internet is back even if the app is closed. */
    async function handWaiting() {
        var words = JSON.parse(saved('words') || '{}').on_phone;
        var n = 0;
        if (words && window.entriesHere) {
            var here = await window.entriesHere();
            n = here.waiting.length;
        }
        if (!n) { await native('remindWaiting', [null]); return; }
        var fill = function (text) { return text.replace('%n', n); };
        await native('remindWaiting', [{
            count: n, title: fill(words.title), body: fill(words.body),
            back: words.back, open: fill(words.open), hours: [10, 13, 16, 19],
            // The list of them, not only the screen they are on.
            url: (document.querySelector('a[href="/me"]') ? '/me' : '/dashboard') + '?entries=1'
        }]);
    }

    /* ── Turning it on and off ────────────────────────────────────────────── */
    window.remindTurnOn = async function () {
        saved('on', '1');
        saved('later', null);
        try { ready = await native('remindAsk'); } catch (e) { /* said on the screen */ }
        draw();
        await hand(true);
    };

    window.remindLater = function () {
        saved('later', '1');
        draw();
    };

    window.remindTurnOff = async function () {
        saved('on', null);
        saved('later', '1');
        await native('remindForget');
        draw();
    };

    window.remindPhoneSettings = function () { native('remindSettings').catch(function () {}); };

    window.remindShowOne = async function () {
        await hand(true);
        var words = JSON.parse(saved('words') || '{}').test;
        if (words) await native('remindShow', [{ title: words.title, body: words.body, url: '/reminders' }]);
    };

    document.addEventListener('change', function (e) {
        var box = e.target.closest && e.target.closest('[data-remind-kind]');
        if (!box) return;
        var now = off().filter(function (key) { return key !== box.dataset.remindKind; });
        if (!box.checked) now.push(box.dataset.remindKind);
        saved('off', now.join(','));
        hand(true).catch(function () {});
    });

    /* ── The card on Home, and the reminders screen ───────────────────────── */
    function draw() {
        var card = document.getElementById('remind-card');
        if (card) card.classList.toggle('hidden', !(ready && me() && !saved('on') && !saved('later')));
        if (!document.getElementById('remind-screen')) return;
        var on = saved('on') === '1';
        var show = !inApp() ? 'browser' : !ready ? 'old' : !on ? 'off' : ready.allowed ? 'on' : 'blocked';
        document.querySelectorAll('[data-remind]').forEach(function (part) {
            part.classList.toggle('hidden', part.dataset.remind !== show);
        });
        document.querySelectorAll('[data-remind-kind]').forEach(function (box) {
            box.checked = off().indexOf(box.dataset.remindKind) === -1;
        });
    }

    /* Whoever left takes his reminders with him: from the sign-in screen, and
     * already when the button is pressed, in case that screen never opens. */
    function forgetIfNobody() {
        if (ready && !me()) native('remindForget').catch(function () {});
    }

    document.addEventListener('submit', function (e) {
        if (/\/logout$/.test(e.target.getAttribute('action') || '') && !e.defaultPrevented) window.remindSigningOut();
    });
    window.remindSigningOut = function () { if (ready) native('remindForget').catch(function () {}); };

    async function look() {
        if (!ready && window.cordova) {
            try { ready = await native('remindState'); } catch (e) { ready = null; }   // an app from before this
        } else if (ready) {
            try { ready = await native('remindState'); } catch (e) { /* as it was */ }
        }
        draw();
        forgetIfNobody();
        if (new URLSearchParams(location.search).get('entries') && window.showEntries) window.showEntries();
        // After the screen, not before it.
        if (ready) setTimeout(function () { hand(false).catch(function () {}); }, 1500);
    }

    /* A reminder pressed while the app is open (Reminders.java calls this). */
    window.openReminder = function (path) {
        if (!/^\/[^/\\]/.test(path)) return;
        if (typeof NativeShell !== 'undefined') NativeShell.visit(new URL(path, location.origin).href);
        else location.href = path;
    };

    /* Something was saved: what the phone was going to say may be done.
     *
     * Asked again when the entering is over, and at once when the app is left.
     * It was asked after every single entry, and for the answer the server
     * works out what everybody is owed: thirty men marked were thirty times
     * that, on the same small machine that was saving the next one. What still
     * waits on this phone it knows by itself, and is told right away. */
    var QUIET_MS = 40 * 1000;
    var soon = null, near = null, anew = false;

    function askSoon(force) {
        anew = anew || force;
        clearTimeout(near);
        near = setTimeout(function () { if (wanted()) handWaiting().catch(function () {}); }, 2500);
        clearTimeout(soon);
        soon = setTimeout(askNow, QUIET_MS);
    }

    function askNow() {
        if (!soon) return;
        var force = anew;
        clearTimeout(soon);
        soon = null;
        anew = false;
        hand(force).catch(function () {});
    }

    document.addEventListener('visibilitychange', function () { if (document.hidden) askNow(); });
    document.addEventListener('pause', askNow);         // the app's own word for it

    function afterSaving() {
        var send = window.fetch;
        window.fetch = function (input, init) {
            var going = send.apply(window, arguments);
            if (((init && init.method) || 'GET').toUpperCase() === 'POST') {
                going.then(function (res) { if (res.ok) askSoon(true); }, function () { askSoon(false); });
            }
            return going;
        };
    }

    document.addEventListener('DOMContentLoaded', function () {
        draw();
        afterSaving();
        document.addEventListener('deviceready', look, { once: true });
    });
    document.addEventListener('page:load', look);
    document.addEventListener('resume', look);
})();
