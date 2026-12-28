/* ==========================================================================
 * Actions — one delegated dispatcher, so no element needs an inline handler.
 *
 * A Content-Security-Policy worth having forbids `script-src 'unsafe-inline'`,
 * and that single directive is what stops an injected <script> or a crafted
 * attribute from running. But it does not distinguish our inline code from an
 * attacker's: an `onclick="showEditModal()"` written by us is blocked by
 * exactly the same rule. So the markup declares what it wants instead of how
 * to do it, and this file does it:
 *
 *     <button data-act="showEditModal">                 showEditModal(el, ev)
 *     <button data-act="bulkAction" data-act-args='["present"]'>
 *                                                       bulkAction('present', el, ev)
 *     <form   data-confirm="Delete this site?">         asks before submitting
 *     <select data-act="submit-form">                   submits the form it is in
 *
 * Arguments are JSON, parsed with JSON.parse. Nothing here evaluates a string
 * as code — no eval, no new Function, no setTimeout('...') — because a
 * dispatcher that did would hand back the hole the policy just closed, and
 * would need 'unsafe-eval' to run at all.
 *
 * Everything is delegated from `document`, for the same two reasons the
 * selection layer is: app.js replaces document.body.innerHTML on every
 * navigation, so listeners bound to individual elements would die on the
 * first screen change — and markup built in JavaScript after load, like the
 * attendance day view's panel, is covered without having to re-bind anything.
 * ========================================================================== */
(function () {
    'use strict';

    /* How long a message stays before it goes by itself. Five seconds, or
     * three, was over before somebody who reads slowly had got to the end of
     * why his entry was refused. */
    window.timeToRead = function (text, least) {
        return Math.max(least, String(text || '').trim().split(/\s+/).length * 900);
    };

    /* Verbs that belong to no page in particular. A page's own function is
     * looked up on window by name; these are the handful of things that were
     * written inline precisely because there was no function to call. */
    var VERBS = {
        /* <select data-act="submit-form"> — the filter selects that reload
         * the screen the moment you pick something. */
        'submit-form': function (el) {
            var form = el.form || (el.closest && el.closest('form'));
            if (form) form.submit();
        },

        /* The avatar picker: submit only once a file has actually been
         * chosen, so dismissing the file dialog does not post an empty form. */
        'submit-form-if-file': function (el) {
            if (!el.files || !el.files.length) return;
            var form = el.form || (el.closest && el.closest('form'));
            if (form) form.submit();
        },

        /* Dismiss the nearest enclosing thing — a flash toast, a modal.
         * data-act-target carries the selector to climb to. */
        'remove-closest': function (el) {
            var sel = el.getAttribute('data-act-target');
            var target = sel && el.closest ? el.closest(sel) : null;
            if (target) target.remove();
        },

        /* Further down on the same screen. Not a link to "#there": a press on
         * one is a step in the browser's history, which app.js answers by
         * opening the screen again, at the top. */
        'scroll-to': function (el) {
            var target = document.getElementById(el.getAttribute('data-act-target'));
            if (target) target.scrollIntoView({ block: 'start' });
        },

        /* Dismiss something by id, for a panel that is not an ancestor. */
        'remove-target': function (el) {
            var target = document.getElementById(el.getAttribute('data-act-target'));
            if (target) target.remove();
        },

        /* Printing, on a platform that cannot print.
         *
         * window.print() is the right call in a browser. An Android
         * WebView does not implement it: printing there goes through the
         * native PrintManager, and nothing in the page can reach that. So
         * in the APK this verb did nothing at all — no dialog, no error,
         * no file — and the worker report's only control is a button
         * labelled "Save PDF" that calls it. A button that is silent is
         * indistinguishable from a broken app.
         *
         * A screen that can build its own PDF says so by defining
         * downloadPDF (see static/js/pdfpage.js). Inside the app that is
         * the route taken: the file is written with cordova-plugin-file
         * and handed to a viewer, and every Android PDF viewer can print.
         * A screen that cannot gets told so, rather than nothing. */
        'print': function () {
            var inApp = !!(window.cordova && window.cordova.file);
            // With the remote-bridge plugin's print action (app.js sets the
            // flag), window.print opens Android's print service, which can
            // also save a text PDF; that is the better route when present.
            if (inApp && window.SmartWorkerNativePrint) {
                window.print();
                return;
            }
            if (inApp && typeof window.downloadPDF === 'function') {
                window.downloadPDF();
                return;
            }
            if (inApp) {
                window.alert(syncText('noPrint', 'This device cannot print directly from the app. '
                           + 'Save the PDF and print it from there.'));
                return;
            }
            window.print();
        }
    };

    function argsOf(el) {
        var raw = el.getAttribute('data-act-args');
        if (!raw) return [];
        try {
            var value = JSON.parse(raw);
            return Array.isArray(value) ? value : [value];
        } catch (e) {
            // A malformed attribute should cost one dead control, not the
            // whole screen, so fall through to calling with no arguments.
            return [];
        }
    }

    /* Call the named action. Page functions receive their declared arguments
     * first and then the element and the event, which is the order the inline
     * versions used — `bulkAction('present', this)` becomes
     * data-act-args='["present"]' and still arrives as (status, button). A
     * function that wants neither simply ignores the extra parameters. */
    function run(el, event) {
        var name = el.getAttribute('data-act');
        if (!name) return;
        var fn = VERBS[name] || window[name];
        if (typeof fn !== 'function') return;
        var result = fn.apply(null, argsOf(el).concat([el, event]));
        // `onsubmit="return foo()"` cancelled the submit by returning false.
        if (result === false && event.cancelable) event.preventDefault();
    }

    /* data-confirm asks before letting a submit through. It replaces
     * `onsubmit="return confirm('…')"`, which is how every destructive form
     * in the application used to guard itself. */
    function confirmed(el) {
        var question = el.getAttribute('data-confirm');
        return !question || window.confirm(question);
    }

    /* A nought too many. Asked here, where it is typed, so that it is asked
     * without a signal as well. `above` is a month of the worker's pay, or a
     * round sum for a mukadam, who is not told what anybody earns. */
    window.sureOfSum = function (sum, above, who, seesPay) {
        sum = parseFloat(sum);
        above = Number(above);
        if (!(sum > above) || !above) return true;
        var rupees = function (n) { return '₹' + n.toLocaleString('en-IN', { maximumFractionDigits: 2 }); };
        return window.confirm(syncText(seesPay ? 'bigSum' : 'bigSumOnly', '{who}: {sum}?')
            .replace('{who}', (who || '').trim()).replace('{sum}', rupees(sum)).replace('{month}', rupees(above)));
    };

    /* <form data-ask-sum>: the figures are on the form, or on the worker
     * chosen in it. */
    function sureOfForm(form) {
        var field = form.querySelector('[name=amount]');
        if (!form.hasAttribute('data-ask-sum') || !field || !field.offsetParent) return true;
        var chosen = form.querySelector('select[name=worker_id]');
        var from = chosen ? chosen.options[chosen.selectedIndex] : form;
        return window.sureOfSum(field.value, from && from.dataset.askAbove,
            chosen ? from.textContent.replace(/\s*\([^)]*\)\s*$/, '') : form.dataset.who, form.dataset.askSum === 'month');
    }

    function closest(target, selector) {
        return target && target.closest ? target.closest(selector) : null;
    }

    document.addEventListener('click', function (event) {
        var el = closest(event.target, '[data-act]');
        if (!el) return;
        // A click-time confirmation, for a button that is not a submit.
        if (!confirmed(el)) { event.preventDefault(); return; }
        run(el, event);
    });

    document.addEventListener('change', function (event) {
        var el = closest(event.target, '[data-act]');
        // Only react to the element that changed, never to an ancestor that
        // happens to carry a click action of its own.
        if (el && el === event.target) run(el, event);
    });

    document.addEventListener('submit', function (event) {
        var form = closest(event.target, 'form');
        if (!form) return;
        if (!confirmed(form) || !sureOfForm(form)) { event.preventDefault(); return; }
        if (form.hasAttribute('data-act')) run(form, event);
    }, true);   // capture, so the question is asked before anything else submits

    /* Finding somebody in a long list (templates/_find.html). A row is hidden
     * and not taken out: what is chosen stays chosen, and "select all" takes
     * only what is on the screen (multiselect.js). */
    function find(box) {
        var words = box.querySelector('[data-find]').value.trim().toLowerCase().split(/\s+/);
        var pick = box.querySelector('[data-find-pick][aria-pressed=true]');
        var state = pick ? pick.getAttribute('data-find-pick') : '';
        var rows = document.querySelectorAll('#' + box.getAttribute('data-find-in') + ' [data-find-text]');
        var left = 0;
        rows.forEach(function (row) {
            var text = row.getAttribute('data-find-text').toLowerCase();
            row.hidden = !(words.every(function (word) { return text.indexOf(word) !== -1; })
                && (!state || row.getAttribute('data-find-state') === state));
            if (!row.hidden) left += 1;
        });
        box.querySelector('[data-find-none]').hidden = left > 0;
        var all = box.querySelector('[data-find-all]');
        if (all) {
            all.hidden = !words[0];
            all.href = all.getAttribute('data-find-all') + encodeURIComponent(words.join(' '));
        }
        if (window.MultiSelect && window.MultiSelect.scope) window.MultiSelect.refresh();
    }
    document.addEventListener('input', function (event) {
        var box = closest(event.target, '[data-find]') && closest(event.target, '[data-find-in]');
        if (box) find(box);
    });
    document.addEventListener('click', function (event) {
        var button = closest(event.target, '[data-find-pick]');
        var box = button && closest(button, '[data-find-in]');
        if (!box) return;
        box.querySelectorAll('[data-find-pick]').forEach(function (other) {
            other.setAttribute('aria-pressed', other === button ? 'true' : 'false');
        });
        find(box);
    });

    /* The font stylesheet is fetched as a preload and promoted to a real
     * stylesheet once it arrives, which used to be `onload="this.media='all'"`.
     * Same trick, no inline attribute. */
    function promote(link) {
        if (link.sheet) { link.media = 'all'; return; }
        link.addEventListener('load', function () { link.media = 'all'; });
    }
    function promoteAll() {
        var links = document.querySelectorAll('link[data-swap-media]');
        Array.prototype.forEach.call(links, promote);
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', promoteAll);
    } else {
        promoteAll();
    }
    // app.js swaps the body on navigation; the head survives, but a freshly
    // served page runs this file again, so re-promoting is harmless.
    document.addEventListener('smartworker:navigated', promoteAll);
}());
