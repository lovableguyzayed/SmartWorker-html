// ── The app updates itself ───────────────────────────────────
// The Android app is a window onto the server: every screen, every rule,
// every rupee of the payroll arithmetic is served, not compiled into the
// APK. So a deploy already IS the update — there was never a technical
// reason to uninstall and install again.
//
// What was missing was the telling. Two things keep a running app on the
// version it started with:
//
//   1. The WebView loads the document exactly once (NativeShell swaps
//      screens over XHR), so nothing ever re-reads the page the new build
//      would have served.
//   2. The service worker serves pages cache-first for an instant open, so
//      even a real navigation hands back the old screen.
//
// Together they can hold a phone on last month's build indefinitely, and
// the stale HTML carries the old ?v= stamps, so the old CSS and JS come
// with it. That is what made reinstalling look like the only way out.
//
// The fix is small: ask /healthz which build is answering, compare it with
// the build this document was rendered by, and if they differ, throw the
// cached pages away and reload once. No button and no prompt — the man at
// the gate should not be asked to approve an update he did not know about.
// He just finds the new screens there.
//
// What this does NOT cover: the shell itself — config.xml, Cordova plugins,
// Android permissions, the launcher icon, targetSdk. Those are inside the
// APK, and changing them still needs a new APK. Everything else is here.
(function () {
    'use strict';

    var meta = document.querySelector('meta[name="app-version"]');
    var RUNNING = ((meta && meta.getAttribute('content')) || '').trim();

    // 'unknown' is what a server outside Render reports, because
    // RENDER_GIT_COMMIT is only set there. With no build id to compare,
    // a check could produce nothing but false reloads, so there is no
    // check. Local development and self-hosted copies are unaffected.
    if (!RUNNING || RUNNING === 'unknown') return;

    // A resume costs one cheap request. /healthz does no database work, so
    // this is a header-sized round trip, not a page load. The throttle is
    // there for the phone that is switched to and from a dozen times while
    // the man walks the yard.
    var THROTTLE_MS = 60000;
    var SETTLE_MS = 5000;
    var PURGE_GRACE_MS = 300;

    var lastCheck = 0;
    var checking = false;

    // One reload per new build, remembered for this session. Without it a
    // deploy the reload cannot actually reach — the cached page comes back
    // regardless, or the server rolls back between two checks — would
    // reload the app in a loop. A loop is far worse than a stale screen:
    // it would throw away a half-typed attendance entry every few seconds.
    function alreadyHandled(commit) {
        try {
            return window.sessionStorage.getItem('sw-updated-to') === commit;
        } catch (e) {
            // Private mode, blocked site data: no memory, so no reload. A
            // missed update is recoverable; a reload loop is not.
            return true;
        }
    }

    function remember(commit) {
        try {
            window.sessionStorage.setItem('sw-updated-to', commit);
            return true;
        } catch (e) {
            return false;
        }
    }

    // The pages the service worker holds are exactly the stale ones. The
    // reload has to miss that cache to fetch the new HTML, and the new HTML
    // is what carries the new ?v= stamps for the stylesheet and the scripts.
    function purgeCachedPages() {
        return new Promise(function (resolve) {
            if (!navigator.serviceWorker || !navigator.serviceWorker.controller) {
                resolve();
                return;
            }
            try {
                navigator.serviceWorker.controller.postMessage({ type: 'purge-pages' });
            } catch (e) {
                resolve();
                return;
            }
            // The worker sends nothing back, so wait a moment rather than
            // racing the reload against its own cache deletes.
            window.setTimeout(resolve, PURGE_GRACE_MS);
        });
    }

    function check() {
        if (checking) return;
        if (Date.now() - lastCheck < THROTTLE_MS) return;
        checking = true;
        lastCheck = Date.now();

        fetch('/healthz', { cache: 'no-store', credentials: 'same-origin' })
            .then(function (res) {
                if (!res.ok) return null;
                return res.json();
            })
            .then(function (body) {
                var served = ((body && body.commit) || '').trim();
                if (!served || served === 'unknown') return;
                if (served === RUNNING) return;
                if (alreadyHandled(served)) return;
                if (!remember(served)) return;

                return purgeCachedPages().then(function () {
                    window.location.reload();
                });
            })
            .catch(function () {
                // Offline, or the probe did not answer. Nothing to do: the
                // app keeps working on what it has, and the next resume
                // asks again.
            })
            .then(function () {
                checking = false;
            });
    }

    // Resume is the moment that matters. The phone has been in a pocket, a
    // deploy has landed meanwhile, and the man is about to mark attendance
    // on yesterday's screens.
    document.addEventListener('visibilitychange', function () {
        if (!document.hidden) check();
    });
    document.addEventListener('resume', check, false);   // Cordova
    window.addEventListener('online', check);

    // And once after the app settles, so a phone left open all day does not
    // have to be switched away from and back to see a new build.
    window.setTimeout(check, SETTLE_MS);
})();
