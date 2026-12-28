/* A whole copy of the business on the owner's own phone, one a day.
 *
 * The same zip as "Download a backup", fetched by itself once a day while the
 * app is open, and the last three days kept. For the day the server is gone,
 * or there is no signal: it is a copy he did not have to remember to take.
 *
 *   * A new one is written only when it is whole; the old ones go after it is
 *     in, in the same breath. A half-arrived file never replaces a good copy.
 *   * Only for the owner (data-backup-mark, templates/base.html). The copies
 *     go when somebody signs out (static/sw.js); a session that merely ended,
 *     because the server lost everything, leaves them.
 *   * The mark is made of the owner's mobile number, so that the same person
 *     finds the copy again in a new account, and nobody else does.
 *   * A copy on this phone goes with the phone, so it is not a backup that was
 *     sent away: the reminder of seven days goes on (reminders.py). */
(function () {
    'use strict';
    var DAYS = 3;
    var LARGEST = 30 * 1024 * 1024;
    var busy = false;
    var restUntil = 0;

    function bar() { return document.getElementById('offline-indicator'); }
    function mark() { var b = bar(); return (b && b.dataset.backupMark) || ''; }
    function say(name, fallback) {
        return typeof window.syncText === 'function' ? window.syncText(name, fallback) : fallback;
    }
    function today() {      // in India, whatever the phone's clock is set to
        return new Date(Date.now() + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
    }

    function store(mode, work) {
        return new Promise(function (resolve, reject) {
            var open = indexedDB.open('smartworker-backup', 1);
            open.onupgradeneeded = function () { open.result.createObjectStore('copies', { keyPath: 'key' }); };
            open.onerror = function () { reject(open.error); };
            open.onsuccess = function () {
                var tx = open.result.transaction('copies', mode);
                var answer = work(tx.objectStore('copies'));
                tx.oncomplete = function () { open.result.close(); resolve(answer && answer.result); };
                tx.onerror = tx.onabort = function () { open.result.close(); reject(tx.error); };
            };
        });
    }

    /* The owner's copies, newest first. */
    function copies() {
        var who = mark();
        if (!who || !window.indexedDB) return Promise.resolve([]);
        return store('readonly', function (box) { return box.getAll(); }).then(function (all) {
            return all.filter(function (one) { return one.mark === who; })
                .sort(function (a, b) { return a.taken < b.taken ? 1 : -1; });
        });
    }

    /* Whole? Its size is what the server said, and a zip's first and last
     * words are where they belong. */
    function whole(bytes, size) {
        var view = new DataView(bytes);
        return size > 0 && bytes.byteLength === size && size > 100
            && view.getUint32(0, true) === 0x04034b50 && view.getUint32(size - 22, true) === 0x06054b50;
    }

    /* Somebody can sign out while the file is on its way. It must not be
     * written into the place that was just emptied. */
    function stillHere() {
        return fetch('/settings/backup?copy=1&still=1', { credentials: 'same-origin' }).then(function (res) {
            return res.status === 204 && !res.redirected;
        });
    }

    function take() {
        var who = mark();
        if (!who || !window.indexedDB || !navigator.onLine || busy || Date.now() < restUntil) return Promise.resolve(false);
        busy = true;
        return copies().then(function (kept) {
            if (kept.length && kept[0].day === today()) return false;
            return fetch('/settings/backup?copy=1', { credentials: 'same-origin' }).then(function (res) {
                // 204: no workers yet, so nothing to keep.
                if (res.status !== 200 || !/zip/.test(res.headers.get('Content-Type') || '')) return false;
                var size = Number(res.headers.get('X-File-Size'));
                var name = (/filename="?([^"';]+)/.exec(res.headers.get('Content-Disposition') || '') || [])[1];
                var taken = res.headers.get('X-Taken') || '';
                if (size > LARGEST) return false;
                var bytes;
                return res.arrayBuffer().then(function (all) {
                    bytes = all;
                    if (!whole(bytes, size) || !name || mark() !== who) return false;
                    return stillHere();
                }).then(function (yes) {
                    if (!yes) return false;
                    var one = { key: who + ':' + taken.slice(0, 10), mark: who, day: taken.slice(0, 10), taken: taken,
                                name: name, size: size, bytes: bytes };
                    return store('readwrite', function (box) {
                        box.put(one);
                        kept.filter(function (old) { return old.key !== one.key; }).slice(DAYS - 1)
                            .forEach(function (old) { box.delete(old.key); });
                    }).then(function () { return true; });
                });
            });
        }).then(function (done) {
            busy = false;
            if (done) show(); else restUntil = Date.now() + 30 * 60 * 1000;
            return done;
        }, function (why) {
            busy = false;
            restUntil = Date.now() + 30 * 60 * 1000;
            console.error('No copy kept today', why);
            return false;
        });
    }

    /* ---- what has not reached the server goes into the file as well ---- */

    var table = null;
    function crc32(bytes) {
        if (!table) {
            table = [];
            for (var n = 0; n < 256; n += 1) {
                var c = n;
                for (var k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
                table[n] = c >>> 0;
            }
        }
        var crc = 0xffffffff;
        for (var i = 0; i < bytes.length; i += 1) crc = table[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
        return (crc ^ 0xffffffff) >>> 0;
    }

    /* One more file at the end of a zip, stored as it is. */
    function withFile(zip, name, text) {
        var data = new TextEncoder().encode(text);
        var title = new TextEncoder().encode(name);
        var old = new DataView(zip);
        var end = zip.byteLength - 22;
        var count = old.getUint16(end + 10, true);
        var listSize = old.getUint32(end + 12, true);
        var listAt = old.getUint32(end + 16, true);
        var crc = crc32(data);
        var now = new Date();
        var clock = (now.getHours() << 11) | (now.getMinutes() << 5) | (now.getSeconds() >> 1);
        var day = ((now.getFullYear() - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
        function facts(view, at) {
            view.setUint16(at, 20, true); view.setUint16(at + 2, 0x0800, true); view.setUint16(at + 4, 0, true);
            view.setUint16(at + 6, clock, true); view.setUint16(at + 8, day, true); view.setUint32(at + 10, crc, true);
            view.setUint32(at + 14, data.length, true); view.setUint32(at + 18, data.length, true);
            view.setUint16(at + 22, title.length, true);
        }
        var head = new DataView(new ArrayBuffer(30));
        head.setUint32(0, 0x04034b50, true);
        facts(head, 4);
        var line = new DataView(new ArrayBuffer(46));
        line.setUint32(0, 0x02014b50, true);
        line.setUint16(4, 20, true);
        facts(line, 6);
        line.setUint32(42, listAt, true);
        var tail = new DataView(new ArrayBuffer(22));
        tail.setUint32(0, 0x06054b50, true);
        tail.setUint16(8, count + 1, true); tail.setUint16(10, count + 1, true);
        tail.setUint32(12, listSize + 46 + title.length, true);
        tail.setUint32(16, listAt + 30 + title.length + data.length, true);
        return new Blob([zip.slice(0, listAt), head, title, data, zip.slice(listAt, listAt + listSize), line, title, tail],
                        { type: 'application/zip' });
    }

    function file(one) {
        var waiting = typeof window.entriesHere === 'function'
            ? window.entriesHere().catch(function () { return null; }) : Promise.resolve(null);
        return waiting.then(function (here) {
            var entries = here ? here.waiting.concat(here.refused) : [];
            if (!entries.length) return new Blob([one.bytes], { type: 'application/zip' });
            return withFile(one.bytes, 'not_on_the_server_yet.json', JSON.stringify(entries.map(function (item) {
                var body = {};
                new URLSearchParams(item.body || '').forEach(function (value, key) {
                    if (!/csrf|password|token/i.test(key)) body[key] = value;
                });
                return { when: new Date(item.timestamp).toISOString(), what: item.label || item.description || '',
                         refused: !!item.refused, address: item.url, entry: body };
            }), null, 1));
        });
    }

    /* ---- on the screen ------------------------------------------------- */

    function when(one) {
        var lang = document.documentElement.lang === 'hi' ? 'hi-IN' : 'en-IN';
        return new Date(one.taken + '+05:30').toLocaleString(lang, {
            day: 'numeric', month: 'long', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
    }

    /* On Home, while the business has nobody in it (dashboard.html). */
    function offer() {
        var place = document.querySelector('[data-old-business]');
        if (!place) return;
        copies().then(function (kept) {
            place.hidden = !kept.length;
            if (kept.length) place.querySelector('[data-copy-when]').textContent = when(kept[0]);
        }).catch(function () { place.hidden = true; });
    }

    function show() {
        offer();
        var place = document.querySelector('[data-phone-copies]');
        if (!place) return;
        var pattern = place.querySelector('template');
        copies().then(function (kept) {
            place.querySelectorAll('[data-copy]').forEach(function (row) { row.remove(); });
            place.hidden = !kept.length;
            kept.forEach(function (one) {
                var row = pattern.content.firstElementChild.cloneNode(true);
                row.dataset.copy = one.key;
                row.querySelector('[data-copy-when]').textContent = when(one);
                place.appendChild(row);
            });
        }).catch(function () { place.hidden = true; });
    }

    function named(key) {
        return copies().then(function (kept) {
            var one = kept.filter(function (x) { return x.key === key; })[0];
            if (!one) throw new Error('that copy is gone');
            return one;
        });
    }

    var DO = {
        save: function (one) {
            return file(one).then(function (blob) {
                return window.SmartWorkerSave.blob(blob, one.name, 'application/zip');
            }).then(function (result) {
                window.SmartWorkerSave.toast(result);
                window.SmartWorkerSave.told('/settings/backup/saved', result, one.taken);
            });
        },
        send: function (one) {
            return file(one).then(function (blob) {
                return window.SmartWorkerSave.share(blob, one.name, 'application/zip', one.name, true);
            }).then(function (result) {
                // A download goes to the phone, "share" to somebody else. A
                // sheet that was closed again is neither.
                if (result.via === 'share') window.SmartWorkerSave.told('/settings/backup/saved', result, one.taken);
            });
        },
        load: function (one) {
            var box = document.getElementById('backup-file');
            var bag = new DataTransfer();
            bag.items.add(new File([one.bytes], one.name, { type: 'application/zip' }));
            box.files = bag.files;
            box.form.requestSubmit();
        }
    };

    document.addEventListener('click', function (event) {
        var button = event.target.closest && event.target.closest('[data-copy-do]');
        if (!button || button.disabled) return;
        event.preventDefault();
        button.disabled = true;
        named(button.closest('[data-copy]').dataset.copy).then(DO[button.dataset.copyDo])
            .catch(function (why) { window.SmartWorkerSave.fail(why); })
            .then(function () { button.disabled = false; });
    });

    /* "Download a backup" with no signal: the last copy on this phone, and
     * says of which day it is. (filesave.js) */
    window.lastPhoneCopy = function () {
        return copies().then(function (kept) {
            if (!kept.length) return null;
            return DO.save(kept[0]).then(function () {
                window.MultiSelect.toast(say('oldCopy', 'No internet. This is the copy from {t}.').replace('{t}', when(kept[0])), 'warning');
                return kept[0];
            });
        });
    };

    window.phoneCopies = copies;
    window.takePhoneCopy = take;

    // Not while the first screen is still being drawn.
    function soon() { setTimeout(take, 15000); }
    window.addEventListener('load', function () { show(); soon(); });
    document.addEventListener('page:load', show);
    window.addEventListener('online', function () { restUntil = 0; soon(); });
    document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'visible') soon(); });
})();
