/* ==========================================================================
 * Money given to somebody on the list of workers, written where they are seen.
 *
 * An advance took eight presses: Transactions, the +, the worker out of a list
 * of all of them, the kind out of another, the sum, Save. On the card of the
 * worker there was not a word about money. It is four now: Workers, the button
 * on the card, a sum, and a button that says what it will write.
 *
 * It is sent the way the scanner sends it. So it waits on the phone when there
 * is no signal, and pressed twice it is written once (offline-sync.js). A sum
 * above a month's pay is asked about first (actions.js, data-ask-sum).
 *
 * Everything is listened for on the document: the screen under it is replaced
 * without this file being read again.
 * ========================================================================== */
(function () {
    'use strict';

    var pressed = null;             // the button on the card
    var sending = false;

    function box() { return document.getElementById('quick-money-modal'); }
    function form() { return document.getElementById('quick-money'); }

    function rupees(sum) {
        var paise = Math.round(sum * 100) % 100 ? 2 : 0;
        return '₹' + Number(sum).toLocaleString('en-IN', { minimumFractionDigits: paise, maximumFractionDigits: 2 });
    }

    /* The buttons as they stand, and the last one with what it will write. */
    function look() {
        var f = form();
        if (!f) return;
        var sum = parseFloat(f.amount.value), kind = f.txn_type.value;
        f.querySelectorAll('[data-kind]').forEach(function (one) {
            one.setAttribute('aria-pressed', String(one.dataset.kind === kind));
        });
        f.querySelectorAll('[data-sum]').forEach(function (one) {
            one.setAttribute('aria-pressed', String(Number(one.dataset.sum) === sum));
        });
        var save = f.querySelector('[type=submit]');
        save.disabled = sending || !(sum > 0);
        save.textContent = sum > 0 ? save.dataset[kind].replace('%(sum)s', rupees(sum)) : save.dataset.nothing;
    }

    window.quickMoney = function (button) {
        var f = form(), card = button.closest('[data-ms-item]');
        if (!f || !card) return;
        pressed = button;
        f.reset();
        f.worker_id.value = card.dataset.msItem;
        // Who it is, for the question about a large sum and for the list of
        // what waits on the phone.
        f.dataset.who = f.dataset.workerName = card.dataset.msLabel;
        f.dataset.askAbove = button.dataset.askAbove;
        var who = document.getElementById('quick-money-who');
        who.textContent = card.dataset.msLabel;
        document.getElementById('quick-money-code').textContent = button.dataset.code;

        // A list kept since last month says what was given in that month.
        var had = document.getElementById('quick-money-had'), month = f.date.value.slice(0, 7);
        had.dataset.worker = card.dataset.msItem;
        had.dataset.month = month;
        had.dataset.base = month === f.dataset.month ? button.dataset.had : 0;
        had.textContent = rupees(Math.round(had.dataset.base));
        if (window.paintWaiting) window.paintWaiting();     // and what is still on this phone

        look();
        box().classList.remove('hidden');
        who.focus({ preventScroll: true });
    };

    window.quickKind = function (button) { form().txn_type.value = button.dataset.kind; look(); };
    window.quickSum = function (button) { form().amount.value = button.dataset.sum; look(); };

    window.quickClose = function () {
        if (!box()) return;
        box().classList.add('hidden');
        // A sum left in it is somebody still writing: no newer list would be
        // shown over that (onphone.js, busy).
        form().reset();
        if (pressed && pressed.isConnected) pressed.focus({ preventScroll: true });
    };
    // Back in the app puts any box away by itself (app.js).
    document.addEventListener('backbutton', function () {
        setTimeout(function () { if (box() && box().classList.contains('hidden')) form().reset(); }, 0);
    });

    /* To the whole form, with what was chosen here (transactions.html). */
    window.quickWhole = function () {
        var f = form();
        try {
            sessionStorage.setItem('money-for', JSON.stringify({
                worker: f.worker_id.value, type: f.txn_type.value, amount: f.amount.value, at: Date.now() }));
        } catch (e) { /* it is opened with the + there */ }
    };

    /* The list as the server has it now. One asked for before this was written
     * may still be on its way, and would say that they had less: somebody would
     * write it again. Once the writing pauses, the other screens on the phone
     * that show the money (onphone.js, waiting.js). */
    var later = null;
    function freshen() {
        window.refreshScreen();
        clearTimeout(later);
        later = setTimeout(function () {
            if (!navigator.onLine || !navigator.serviceWorker || !navigator.serviceWorker.controller) return;
            ['/workers', '/transactions', '/dashboard'].forEach(function (screen) {
                if (screen === location.pathname + location.search) return;
                fetch(screen, { credentials: 'same-origin', headers: { 'Accept': 'text/html', 'X-For-Phone': '1' } }).catch(function () {});
            });
        }, 3000);
    }

    function tell(said) {
        var notes = said.messages || (said.message ? [{ category: 'error', text: said.message }] : []);
        var worst = said.success ? (notes.length > 1 ? 'warning' : 'success') : 'error';
        if (notes.length) showSyncToast(notes.map(function (note) { return note.text; }).join(' · '), worst);
    }

    document.addEventListener('submit', async function (event) {
        var f = form();
        // Not after "no" to "so much?".
        if (!f || event.target !== f || event.defaultPrevented) return;
        event.preventDefault();
        if (sending) return;
        sending = true;
        var of = pressed, sum = parseFloat(f.amount.value), advance = f.txn_type.value === 'advance';
        var answered = NativeShell.waiting(f.querySelector('[type=submit]'), true);
        var body = new FormData(f), said = null;
        look();
        try {
            var res = await fetch(f.action, { method: 'POST', body: body, credentials: 'same-origin' });
            said = await res.json();
        } catch (why) { /* no answer, or not one of the app's */ }
        sending = false;
        answered();
        look();
        if (!said) {
            showSyncToast(syncText('noAnswer', 'No answer from the server. Press the button '
                + 'again — it will not be recorded twice.'), 'error');
            return;
        }
        if (said.success) {
            // What is kept on the phone is counted from there (waiting.js).
            if (advance) of.dataset.had = Number(of.dataset.had) + sum;
            freshen();
        }
        // On a slow line the box may be open for the next one already.
        if ((said.success || said.queued) && pressed === of) window.quickClose();
        if (!said.queued) tell(said);       // of that one it has been said
    }, true);

    document.addEventListener('input', function (event) {
        if (event.target.form && event.target.form === form()) look();
    });
    // The keyboard leaves half the page. What is typed and the button under it
    // are both wanted on that half.
    window.addEventListener('resize', function () {
        var f = form();
        if (f && document.activeElement === f.amount) f.querySelector('[type=submit]').scrollIntoView({ block: 'nearest' });
    });
    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && box() && !box().classList.contains('hidden')) window.quickClose();
    });
})();
