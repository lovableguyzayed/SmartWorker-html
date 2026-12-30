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

    /* ── A worker added on this phone ──────────────────────────────────────
     * Not on the server yet, and at the gate already. He is on the list to be
     * marked, and in the one money is given from, by the number of his entry
     * (offline-sync.js), and is counted unless the server refused him. */
    function newMen(items) {
        return items.filter(function (item) { return item.url === '/add_worker'; }).map(function (item) {
            var form = said(item);
            var pay = form.get('pay_type');
            var rate = Number(form.get({ daily: 'daily_rate', monthly: 'monthly_salary', hourly: 'hourly_rate', project: 'project_rate' }[pay])) || 0;
            return { item: item, id: newManId(item), name: form.get('full_name') || '', since: form.get('join_date') || '',
                     phone: form.get('phone') || '', department: form.get('department'), work: [form.get('position'), (item.label && item.label.where) || form.get('department')].filter(Boolean).join(' • '),
                     month: Math.round(rate * ({ daily: 30, hourly: 30 * (Number(form.get('standard_working_hours')) || 8) }[pay] || 1)) };
        });
    }

    /* Before `next`, and whoever is there already is left as he is: a button of
     * his may be under a thumb. */
    function drawMen(men, box, next, draw) {
        var there = {};
        box.querySelectorAll('[data-new-man]').forEach(function (one) { there[one.dataset.newMan] = one; });
        men.forEach(function (man) {
            if (there[man.id]) { delete there[man.id]; return; }
            var one = draw(man);
            one.dataset.newMan = man.id;
            box.insertBefore(one, next);
        });
        Object.keys(there).forEach(function (id) { there[id].remove(); });
    }

    /* Attendance: a row like any other. And whom money is given to. */
    function paintMen(men) {
        var blank = document.getElementById('ep-new');
        if (blank) {
            var list = blank.parentNode;
            var here = men.filter(function (man) {
                return man.since <= dayBox().dataset.day && man.name.toLowerCase().indexOf(blank.dataset.search) !== -1;
            });
            drawMen(here, list, Array.prototype.filter.call(list.children, function (one) { return !one.dataset.newMan; })[0], function (man) {
                var row = blank.content.firstElementChild.cloneNode(true);
                goesBy(row, man.id, man.name);
                return row;
            });
            here.forEach(function (man) {
                var row = list.querySelector('[data-new-man="' + man.id + '"]');
                var line = syncText('newMan', 'New worker') + ' · '
                    + (man.item.refused ? syncText('refusedMan', 'Not added. Press the bar at the top.') : syncText('notMarked', 'not marked'));
                row.querySelector('.ep-name').textContent = man.name;
                // Under a mark of his that waits, for when that is taken off.
                if (row.serverSaid) row.serverSaid.line = line;
                else row.querySelector('[data-role="meta"]').textContent = line;
            });
            list.hidden = !list.querySelector('.ep-row');
        }
        var choice = document.getElementById('txn-worker');
        if (choice) {
            drawMen(men, choice, choice.querySelector('option:not([value=""]):not([data-new-man])'), function (man) {
                var option = document.createElement('option');
                option.value = man.id;
                option.textContent = man.name + ' (' + syncText('newMan', 'New worker') + ')';
                if (man.month) option.dataset.askAbove = man.month;
                return option;
            });
        }
    }

    /* The list of workers. */
    function paintCards(men) {
        var box = document.getElementById('men-waiting');
        if (!box) return;
        var shown = men.filter(function (man) {
            return (man.name + ' ' + man.phone).toLowerCase().indexOf(box.dataset.search) !== -1;
        });
        box.hidden = !shown.length;
        box.replaceChildren.apply(box, shown.map(function (man) {
            var state = stateOf(man.item);
            var card = el('button', 'block w-full text-left bg-white rounded-3xl shadow-lg border-2 p-4 '
                + (man.item.refused ? 'border-red-200' : 'border-dashed border-gray-200'));
            card.type = 'button';
            card.dataset.act = 'showEntries';
            card.append(el('div', 'text-lg font-semibold text-gray-800 break-words', man.name), el('div', 'text-sm text-gray-600', man.work),
                el('div', 'text-sm font-medium mt-2 ' + state.cls, state.text));
            return card;
        }));
    }

    /* A department written on a form that still waits is in the list of the next
     * one. Not on that form itself: there it is in the box, to be put right. */
    function paintDepartments(men) {
        var list = document.getElementById('department-list');
        if (!list) return;
        men.forEach(function (man) {
            var known = Array.prototype.some.call(list.options, function (one) { return one.value === (man.department || ''); });
            if (!known && !(correcting && correcting.id === man.item.id)) list.add(new Option(man.department, man.department));
        });
    }

    function goesBy(row, id, name) {
        row.dataset.worker = id;
        row.querySelectorAll('.ep-pill').forEach(function (pill) {
            pill.dataset.actArgs = JSON.stringify([id, pill.dataset.status]);
        });
        var gone = row.querySelector('[data-gone]');
        gone.dataset.gone = id;
        gone.dataset.actArgs = JSON.stringify([id, name]);
    }

    /* The server has given him his own number, and this screen is from before
     * that. He goes by it from here on, and is counted as one of the server's.
     * Unless he is there already: he had been added, and the answer was lost. */
    function hasNumber(item, worker) {
        document.querySelectorAll('[data-new-man="' + newManId(item) + '"]').forEach(function (one) {
            if (one.parentNode.querySelector('option[value="' + worker.id + '"], .ep-row[data-worker="' + worker.id + '"]')) {
                one.remove();
                return;
            }
            delete one.dataset.newMan;
            if (one.matches('option')) {
                one.value = worker.id;
                one.textContent = worker.name + ' (' + worker.code + ')';
                return;
            }
            goesBy(one, worker.id, worker.name);
            one.querySelectorAll('.ep-pill-on').forEach(function (pill) { pill.classList.remove('ep-pill-on'); });
            var name = one.querySelector('.ep-name');
            name.href = '/worker/' + worker.id;
            name.removeAttribute('data-act');
            one.querySelector('[data-role="meta"]').textContent = worker.code + ' · ' + syncText('notMarked', 'not marked');
            one.serverSaid = null;
        });
        var box = dayBox();
        var marks = readMarks();
        if (!box || worker.id in marks || closed(marks) || said(item).get('join_date') > box.dataset.day) return;
        marks[worker.id] = '';
        box.dataset.marks = JSON.stringify(marks);
        document.querySelectorAll('[data-count="unmarked"], [data-count="all"]').forEach(function (tile) {
            tile.dataset.base = Number(tile.dataset.base) + 1;
        });
        var rate = document.querySelector('[data-rate-of]');
        if (rate) rate.dataset.rateOf = Number(rate.dataset.rateOf) + 1;
    }

    /* On a day the business is shut nobody is waited for (_waiting_for_a_mark
     * in routes.py). */
    function closed(marks) {
        var left = document.querySelector('[data-count="unmarked"]');
        return !!left && !Number(left.dataset.base) && count(marks).unmarked > 0;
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
        document.dispatchEvent(new Event('marked'));        // the copy on the phone is older now (onphone.js)
        var box = dayBox();
        if (!box) return;
        var marks = readMarks();
        (rows || []).forEach(function (row) {
            if (row && String(row.id) in marks) marks[row.id] = (row.status || '') + (row.open ? '+' : '');
        });
        box.dataset.marks = JSON.stringify(marks);
    };

    var cameAs = {};        // {new man: the place of his entry among the others}

    function withWaiting(marks, items, open) {
        var out = Object.assign({}, marks);
        items.forEach(function (item) {
            var form = said(item);
            var what = form.get('status') || form.get('action');
            var who = form.get('worker_id');
            (who ? [who] : Object.keys(out)).forEach(function (id) {
                if (!(id in out)) return;
                // "All of them", pressed before he was added, was not about him.
                if (!who && cameAs[id] > item.id) return;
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
        var n = { present: 0, late: 0, absent: 0, open: 0, leave: 0, unmarked: 0, came: 0, away: 0, all: 0 };
        Object.keys(marks).forEach(function (id) {
            var status = marks[id].replace('+', '');
            n[status || 'unmarked'] += 1;
            n.all += 1;
            if (marks[id].slice(-1) === '+') n.open += 1;
        });
        n.came = n.present + n.late;
        n.away = n.absent;
        return n;
    }

    function paintDay(items, refused, men) {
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
        cameAs = {};
        if (!closed(marks)) {
            men.forEach(function (man) {
                if (man.since > box.dataset.day) return;
                marks[man.id] = '';
                cameAs[man.id] = man.item.id;
            });
        }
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
        if (rate) {
            rate.dataset.was = rate.dataset.was || rate.textContent;
            var of = Number(rate.dataset.rateOf) + after.all - before.all;
            rate.textContent = today.length || men.length ? (Math.round(1000 * figures.came / (of || 1)) / 10) + '%' : rate.dataset.was;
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
        document.querySelectorAll('[data-count]:not([data-count="all"])').forEach(function (tile) {
            tile.dataset.base = none[tile.dataset.count];
        });
        var rate = document.querySelector('[data-rate-of]');
        if (rate) rate.dataset.was = rate.textContent = '0%';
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
        note.textContent = syncText('notCounted', 'Entries still on this phone: {n}. They are not in these figures.')
            .replace('{n}', n);
    }

    window.paintEffects = function (here) {
        var counted = arrived.concat(here.waiting);
        var refusedMen = newMen(here.refused);
        paintMen(newMen(here.waiting).concat(refusedMen));
        paintCards(newMen(counted).concat(refusedMen));
        paintDepartments(newMen(counted).concat(refusedMen));
        paintMoney(payments(counted), payments(here.refused));
        paintDay(counted, here.refused, newMen(here.waiting));
        paintNote(here.waiting);
    };

    /* An entry has been saved by the server. True if this screen has already
     * been told what became of it. */
    window.hasArrived = function (item, data) {
        var rows = data.rows || (data.row ? [data.row] : null);
        var box = dayBox();
        if (item.url === '/add_worker' && data.worker) hasNumber(item, data.worker);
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

    /* Ask for this screen again, and for the kept ones that show the entry, so
     * that none of them says less than the phone just did. */
    window.askAgain = function () {
        // Only what this login may open (data-asks in base.html). A munshi's phone
        // asked for the owner's Transactions as well, and on a slow line "Access
        // Restricted" lay over whatever was opened next.
        (document.getElementById('offline-indicator').dataset.asks || '').split(' ').forEach(function (path) {
            if (path && path !== location.pathname) {
                fetch(path, { credentials: 'same-origin', headers: { Accept: 'text/html' } }).catch(function () {});
            }
        });
        if (arrived.length && window.refreshScreen) window.refreshScreen();
    };

    document.addEventListener('page:load', function () { arrived = []; });
})();
