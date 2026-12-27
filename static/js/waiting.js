/* ==========================================================================
 * What is still on this phone, shown where it will be once the server has it.
 *
 * An advance given with no signal was in the list behind the bar and nowhere
 * else: Transactions did not have it, and the account still owed the man the
 * whole sum. Somebody gave it, or typed it, again.
 *
 * The figures on the screen stay the server's (data-base). What is waiting is
 * added on top each time, so nothing is counted twice when it arrives, and an
 * entry that is removed is taken off again. An entry the server refused is
 * shown and not counted.
 * ========================================================================== */
(function () {
    'use strict';

    /* Sent and saved, on a screen drawn before that. They count until the
     * screen has been asked for again. */
    var arrived = [];

    function money(value, places) {
        var paise = Math.round(Math.abs(value) * 100);
        if (places === 0) paise = Math.round(paise / 100) * 100;
        var text = '₹' + Math.floor(paise / 100).toLocaleString('en-IN');
        if (places !== 0 && paise % 100) text += '.' + String(paise % 100).padStart(2, '0');
        return (value < 0 && paise ? '−' : '') + text;
    }

    function said(item) {
        return new URLSearchParams(item.body);
    }

    /* {advance: ['deduction', 'पेशगी'], …} from base.html */
    function kinds() {
        var bar = document.getElementById('offline-indicator');
        return JSON.parse((bar && bar.dataset.money) || '{}');
    }

    /* ── Money ──────────────────────────────────────────────────────────── */
    function payments(items) {
        var known = kinds();
        return items.map(function (item) {
            var form = said(item);
            var kind = known[form.get('txn_type')];
            if (!kind || !(Number(form.get('amount')) > 0)) return null;
            return { item: item, worker: form.get('worker_id'), kind: kind[0], label: kind[1],
                     amount: Number(form.get('amount')), date: form.get('date') || '',
                     note: form.get('description') || '' };
        }).filter(Boolean);
    }

    /* On what a man is still owed: money he was handed takes it down, a bonus
     * puts it up. */
    function change(list) {
        return list.reduce(function (sum, p) {
            return sum + (p.kind === 'earning' ? p.amount : -p.amount);
        }, 0);
    }

    function dayWords(iso) {
        var lang = document.documentElement.lang === 'hi' ? 'hi-IN' : 'en-IN';
        return iso ? new Date(iso + 'T00:00').toLocaleDateString(lang,
            { day: 'numeric', month: 'short', year: 'numeric' }) : '';
    }

    function el(tag, cls, text) {
        var node = document.createElement(tag);
        node.className = cls;
        if (text) node.textContent = text;
        return node;
    }

    function stateOf(item) {
        if (item.refused) return { text: item.refused, cls: 'text-red-700' };
        if (arrived.indexOf(item) !== -1) return { text: syncText('reached', 'On the server now'), cls: 'text-green-700' };
        return { text: syncText('waitingRow', 'On this phone, waiting to upload'), cls: 'text-amber-700' };
    }

    function paintMoney(counted, refused) {
        document.querySelectorAll('[data-wait-sum]').forEach(function (tile) {
            var here = counted.filter(function (p) {
                return p.kind === tile.dataset.waitSum && p.date.slice(0, 7) === tile.dataset.month
                    && (!Number(tile.dataset.worker) || tile.dataset.worker === p.worker);
            });
            tile.textContent = money(Number(tile.dataset.base)
                + here.reduce(function (sum, p) { return sum + p.amount; }, 0), 0);
        });

        var list = document.getElementById('txn-waiting');
        if (list) {
            var rows = counted.concat(refused).filter(function (p) {
                return p.date.slice(0, 7) === list.dataset.month
                    && (!Number(list.dataset.worker) || list.dataset.worker === p.worker);
            }).sort(function (a, b) { return b.item.timestamp - a.item.timestamp; });
            list.replaceChildren.apply(list, rows.map(card));
            var none = document.getElementById('txn-empty');
            if (none) none.classList.toggle('hidden', rows.length > 0);
        }

        var off = 0;
        document.querySelectorAll('[data-owed]').forEach(function (figure) {
            var mine = counted.filter(function (p) { return p.worker === figure.dataset.owed; });
            var base = Number(figure.dataset.base);
            var now = base + change(mine);
            // Below nothing: the word over it says so, not a minus sign.
            var word = document.querySelector('[data-owed-word="' + figure.dataset.owed + '"]');
            if (word) word.textContent = now < 0 ? word.dataset.over : word.dataset.still;
            figure.textContent = money(word ? Math.abs(now) : now);
            off += Math.max(0, now) - Math.max(0, base);
            var note = document.querySelector('[data-owed-note="' + figure.dataset.owed + '"]');
            if (!note) return;
            note.classList.toggle('hidden', !mine.length);
            note.textContent = mine.map(function (p) { return p.label + ' ' + money(p.amount); })
                .concat(mine.length ? stateOf(mine[0].item).text : []).join(' · ');
        });
        var total = document.querySelector('[data-owed-total]');
        if (total) total.textContent = money(Number(total.dataset.base) + off);
    }

    function nameOf(p) {
        if (p.item.label && p.item.label.who) return p.item.label.who;
        var option = document.querySelector('select[name=worker_id] option[value="' + Number(p.worker) + '"]');
        return option ? option.textContent.trim() : '';
    }

    function card(p) {
        var state = stateOf(p.item);
        var box = el('button', 'w-full text-left bg-white rounded-3xl shadow border-2 p-4 '
            + (p.item.refused ? 'border-red-200' : 'border-dashed border-gray-200'));
        box.type = 'button';
        box.dataset.act = 'showEntries';
        var line = el('div', 'flex items-center justify-between gap-2');
        var left = el('div', 'min-w-0');
        left.append(el('div', 'font-semibold text-gray-800 name-wrap', nameOf(p)),
            el('div', 'text-xs text-gray-500', p.label + ' • ' + dayWords(p.date)));
        if (p.note) left.append(el('div', 'text-xs text-gray-500 truncate', p.note));
        line.append(left, el('div', 'font-bold shrink-0 ' + (p.kind === 'earning' ? 'text-green-700' : 'text-red-700'),
            (p.kind === 'earning' ? '+' : '−') + money(p.amount)));
        box.append(line, el('div', 'text-sm font-medium mt-2 ' + state.cls, state.text));
        return box;
    }

    /* ── A day's attendance ─────────────────────────────────────────────────
     * {worker: 'present+'} as the server has it: the status, and + while his
     * shift is open. '' is somebody nobody has marked. */
    function dayBox() { return document.getElementById('day-marks'); }

    function readMarks() {
        var box = dayBox();
        return box ? JSON.parse(box.dataset.marks) : {};
    }

    /* The server's own answer about some rows (attendance.html, scan.html). */
    window.markedOnServer = function (rows) {
        var box = dayBox();
        if (!box) return;
        var marks = readMarks();
        (rows || []).forEach(function (row) {
            if (row && String(row.id) in marks) marks[row.id] = (row.status || '') + (row.open ? '+' : '');
        });
        box.dataset.marks = JSON.stringify(marks);
    };

    function withWaiting(marks, items, open) {
        var out = Object.assign({}, marks);
        items.forEach(function (item) {
            var form = said(item);
            var what = form.get('status') || form.get('action');
            var who = form.get('worker_id');
            (who ? [who] : Object.keys(out)).forEach(function (id) {
                if (!(id in out)) return;
                var was = out[id];
                // "The rest" is whoever nobody has marked.
                if (!who && was && what !== 'close') return;
                var atWork = /^(present|late)/.test(was);
                if (what === 'present') out[id] = atWork ? was : 'present' + open;
                else if (what === 'late') out[id] = 'late' + (atWork ? was.replace(/^\w+/, '') : open);
                else if (what === 'half') out[id] = 'present';
                else if (what === 'absent' || what === 'leave') out[id] = what;
                else if (what === 'gone' || what === 'close') out[id] = was.replace('+', '');
            });
        });
        return out;
    }

    function count(marks) {
        var n = { present: 0, late: 0, absent: 0, open: 0, leave: 0, unmarked: 0, came: 0, away: 0 };
        Object.keys(marks).forEach(function (id) {
            var status = marks[id].replace('+', '');
            n[status || 'unmarked'] += 1;
            if (marks[id].slice(-1) === '+') n.open += 1;
        });
        n.came = n.present + n.late;
        n.away = n.absent;
        return n;
    }

    function paintDay(items, refused) {
        var box = dayBox();
        if (!box) return;
        var ofThisDay = function (item) {
            return MARKS.indexOf(new URL(item.url, location.href).pathname) !== -1
                && said(item).get('date') === box.dataset.day;
        };
        var today = items.filter(ofThisDay);
        var turnedDown = refused.filter(ofThisDay);
        var marks = readMarks();
        var before = count(marks);
        var after = count(withWaiting(marks, today, box.dataset.day === box.dataset.today ? '+' : ''));
        var figures = {};
        document.querySelectorAll('[data-count]').forEach(function (tile) {
            var key = tile.dataset.count;
            var now = Number(tile.dataset.base) + after[key] - before[key];
            figures[key] = now;
            tile.textContent = (tile.dataset.words || '%n').replace('%n', now);
            if (tile.dataset.hideAtZero) {
                document.querySelector(tile.dataset.hideAtZero).classList.toggle('hidden', now <= 0);
            }
        });
        var rate = document.querySelector('[data-rate-of]');
        if (rate && today.length) {
            rate.textContent = (Math.round(1000 * figures.came / (Number(rate.dataset.rateOf) || 1)) / 10) + '%';
        }

        // The rows: Attendance, and a mukadam's own list.
        document.querySelectorAll('.ep-row, [data-role="team-status"]').forEach(function (row) {
            var last = today.filter(function (item) {
                var who = said(item).get('worker_id');
                if (who) return who === row.dataset.worker;
                // "All present", "close shifts": only whom it changes.
                var one = {};
                one[row.dataset.worker] = marks[row.dataset.worker] || '';
                return withWaiting(one, [item], '+')[row.dataset.worker] !== one[row.dataset.worker];
            }).pop();
            var line = row.matches('.ep-row') ? row.querySelector('[data-role="meta"]') : row;
            var pills = Array.prototype.slice.call(row.querySelectorAll('.ep-pill'));
            var on = function (status) {
                pills.forEach(function (p) { p.classList.toggle('ep-pill-on', p.dataset.status === status); });
            };
            // Not counted and no button pressed, but the row says so.
            var no = !last && turnedDown.filter(function (item) {
                return said(item).get('worker_id') === row.dataset.worker;
            }).pop();
            if (!last && !no) {
                if (row.serverSaid) {
                    line.textContent = row.serverSaid.line;
                    on(row.serverSaid.on);
                    row.serverSaid = null;
                }
                return;
            }
            if (!row.serverSaid) {
                var lit = pills.filter(function (p) { return p.classList.contains('ep-pill-on'); })[0];
                row.serverSaid = { line: line.textContent, on: lit && lit.dataset.status };
            }
            if (no) {
                on(row.serverSaid.on);
                line.textContent = syncText('refusedRow', 'Not saved. Press the bar at the top.');
                return;
            }
            var what = said(last).get('status') || said(last).get('action');
            var isMark = ['present', 'absent', 'late', 'leave', 'half'].indexOf(what) !== -1;
            on(isMark ? what : row.serverSaid.on);
            line.textContent = (isMark && !pills.length ? syncText(what, what) + ' · ' : '') + stateOf(last).text;
        });
    }

    /* Yesterday's kept screen, opened today (onphone.js). */
    window.dayIsNew = function (day) {
        var box = dayBox();
        if (!box) return;
        var marks = readMarks();
        Object.keys(marks).forEach(function (id) { marks[id] = ''; });
        box.dataset.marks = JSON.stringify(marks);
        box.dataset.day = box.dataset.today = day;
        var none = count(marks);
        document.querySelectorAll('[data-count]').forEach(function (tile) {
            tile.dataset.base = none[tile.dataset.count];
        });
        var rate = document.querySelector('[data-rate-of]');
        if (rate) rate.textContent = '0%';
        document.querySelectorAll('.ep-row, [data-role="team-status"]').forEach(function (row) { row.serverSaid = null; });
    };

    /* ── A screen that is worked out by the server ────────────────────────
     * Payroll cannot be redone here. It says what it does not have in it. */
    function paintNote(items) {
        var main = document.querySelector('main');
        var path = location.pathname;
        var one = /^\/(?:worker|worker_attendance|payroll\/slip)\/(\d+)(?!.*\/account)/.exec(path);
        if (!main || !(one || /^\/payroll/.test(path))) return;
        var n = items.filter(function (item) {
            var who = said(item).get('worker_id');
            return !one || !who || who === one[1];
        }).length;
        var note = document.getElementById('not-in-figures');
        if (!n) { if (note) note.remove(); return; }
        if (!note) {
            note = el('button', 'tap-target w-full text-left bg-amber-50 rounded-2xl p-3 mb-4 text-sm font-medium text-gray-800');
            note.type = 'button';
            note.id = 'not-in-figures';
            note.dataset.act = 'showEntries';
            main.prepend(note);
        }
        note.textContent = syncText('notCounted', '{n} entries are still on this phone. They are not in these figures.')
            .replace('{n}', n);
    }

    window.paintEffects = function (here) {
        var counted = arrived.concat(here.waiting);
        paintMoney(payments(counted), payments(here.refused));
        paintDay(counted, here.refused);
        paintNote(here.waiting);
    };

    /* An entry has been saved by the server. True if this screen has already
     * been told what became of it. */
    window.hasArrived = function (item, data) {
        var rows = data.rows || (data.row ? [data.row] : null);
        var box = dayBox();
        if (box && box.dataset.live && rows && data.stats) {
            window.markedOnServer(rows);
            document.querySelectorAll('[data-count]').forEach(function (tile) {
                if (typeof data.stats[tile.dataset.count] === 'number') {
                    tile.dataset.base = data.stats[tile.dataset.count];
                }
            });
            return;
        }
        arrived.push(item);
    };

    /* Ask for this screen again, and for the two kept ones that show the
     * entry, so that none of them says less than the phone just did. */
    window.askAgain = function () {
        ['/dashboard', '/transactions', '/attendance'].forEach(function (path) {
            if (path !== location.pathname) {
                fetch(path, { credentials: 'same-origin', headers: { Accept: 'text/html' } }).catch(function () {});
            }
        });
        if (arrived.length && window.refreshScreen) window.refreshScreen();
    };

    document.addEventListener('page:load', function () { arrived = []; });
})();
