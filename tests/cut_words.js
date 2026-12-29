/* What is broken on the screen that is open, read off the screen itself.
 *
 *   broken  a word with its beginning on one line and its end on the next
 *   out     words that stand out of the button, tile or pill they are in
 *   over    words that lie on other words, touch them, or lie under a coloured dot
 *   under   words that a button or a pill beside them has come to lie on
 *   cut     what a list box can say, what an empty box asks for, or the
 *           number, date or hour that stands in one, does not fit in it
 *   half    a line of which only the upper half can be seen
 *   aside   a column of a table that is off the side of the screen
 *
 * `typed`: words that people typed (names, places). One of those may be wider
 * than any column there is, so it is not counted when it is broken.
 *
 * Used by test_words_fit.py in a browser and by android/english.py on a phone.
 */
(typed) => {
    const found = { broken: [], out: [], over: [], under: [], cut: [], half: [], aside: [] };
    // What is below the screen is not laid out until it is scrolled to; here it is.
    const drawn = new CSSStyleSheet();
    drawn.replaceSync('* { content-visibility: visible !important; }');
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, drawn];
    const known = new Set(typed || []);
    const up = (e, stop) => { for (let n = e; n && n !== document.body; n = n.parentElement) { const got = stop(n, getComputedStyle(n)); if (got) return got; } return null; };
    const folded = (e) => up(e, (n) => n.tagName === 'DETAILS' && !n.open && !(e.closest('summary') && e.closest('summary').parentElement === n));
    const hidden = (e) => folded(e) || e.closest('.sr-only, .slip-watermark, [data-paper]') || up(e, (n, s) => s.display === 'none' || s.visibility === 'hidden' || Number(s.opacity) < 0.05);
    const floats = (e) => up(e, (n, s) => s.position === 'fixed' || s.position === 'sticky');
    const boxOf = (e) => up(e, (n, s) => (s.display === 'inline' ? null : (s.backgroundColor !== 'rgba(0, 0, 0, 0)' || s.backgroundImage !== 'none' || parseFloat(s.borderLeftWidth) > 0) && n));
    const box = (e) => up(e, (n, s) => s.display !== 'inline' && n);
    const slides = (e) => up(e, (n, s) => s.overflowX === 'auto' || s.overflowX === 'scroll');
    const lidOf = (e) => up(e, (n, s) => ['hidden', 'clip'].includes(s.overflowY) && n);
    const where = (e) => { const c = e.closest('[id]'); return (c ? '#' + c.id + ' ' : '') + e.tagName.toLowerCase() + '.' + String(e.className.baseVal ?? e.className).split(' ').slice(0, 3).join('.'); };
    const short = (t) => t.trim().replace(/\s+/g, ' ').slice(0, 44);
    const lines = (rects) => new Set(rects.map((r) => Math.round(r.top / 4))).size;
    const wide = (r) => [...r.getClientRects()].filter((q) => q.width > 1 && q.height > 1);

    const words = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const seen = [];
    for (let n; (n = words.nextNode());) {
        const e = n.parentElement, t = n.textContent;
        if (!t.trim() || ['SCRIPT', 'STYLE', 'OPTION', 'NOSCRIPT', 'TITLE', 'TEMPLATE'].includes(e.tagName) || hidden(e)) continue;
        const range = document.createRange();
        range.selectNodeContents(n);
        // What is cut off is cut off at the inside of the border.
        const lid = lidOf(e), floor = lid ? lid.getBoundingClientRect().bottom - parseFloat(getComputedStyle(lid).borderBottomWidth) : Infinity, every = wide(range);
        const rects = every.filter((q) => q.top < floor - 6);
        if (!rects.length) continue;

        for (const w of t.matchAll(/\S+/g)) {
            // A hyphen, a slash or a soft hyphen is a place to break at.
            if (w[0].length < 3 || known.has(w[0].replace(/[,.()]/g, '')) || /[\u00ad]|[/@–—-]/.test(w[0].slice(1, -1))) continue;
            const one = document.createRange();
            one.setStart(n, w.index);
            one.setEnd(n, w.index + w[0].length);
            const at = wide(one).filter((q) => q.top < floor - 6);
            if (at.length && lines(at) > 1) found.broken.push(w[0] + ' in "' + short(t) + '" ' + where(e));
        }
        const held = boxOf(e);
        if (held && !slides(e)) {
            const b = held.getBoundingClientRect(), by = Math.max(Math.max(...rects.map((q) => q.right)) - b.right, b.left - Math.min(...rects.map((q) => q.left)));
            if (by > 0.3) found.out.push(short(t) + ' by ' + by.toFixed(1) + 'px, ' + where(held));
        }
        if (lid && every.some((q) => q.top < floor - 3 && q.bottom > floor + 5)) found.half.push(short(t) + ' ' + where(lid));
        if (!floats(e) && !slides(e)) for (const q of rects) seen.push({ n, e, t: short(t), q, tall: 6 });
    }
    // The dots: nothing in them, and a colour.
    for (const e of document.querySelectorAll('span, i, div')) {
        if (e.childNodes.length) continue;
        const q = e.getBoundingClientRect();
        if (q.width > 3 && q.width < 14 && q.height > 3 && q.height < 14 && getComputedStyle(e).backgroundColor !== 'rgba(0, 0, 0, 0)' && !hidden(e) && !floats(e)) seen.push({ n: e, e, t: 'a dot', q, tall: 2 });
    }
    seen.sort((a, b) => a.q.top - b.q.top);
    for (let i = 0; i < seen.length; i++) {
        for (let j = i + 1; j < seen.length && seen[j].q.top < seen[i].q.bottom; j++) {
            const a = seen[i], b = seen[j];
            if (a.n === b.n || (a.tall === 2 && b.tall === 2) || (a.tall === 2 && b.e.contains(a.e)) || (b.tall === 2 && a.e.contains(b.e))) continue;
            const x = Math.min(a.q.right, b.q.right) - Math.max(a.q.left, b.q.left), y = Math.min(a.q.bottom, b.q.bottom) - Math.max(a.q.top, b.q.top);
            if (x > 1.5 && y > Math.min(a.tall, b.tall)) found.over.push('"' + a.t + '" and "' + b.t + '" ' + where(a.e));
            // Two boxes with nothing between their words read as one word.
            else if (x > -2 && y > 6 && a.tall !== 2 && b.tall !== 2 && box(a.e) !== box(b.e) && !box(a.e).contains(box(b.e)) && !box(b.e).contains(box(a.e))) found.over.push('"' + a.t + '" touches "' + b.t + '" ' + where(a.e));
        }
    }
    // A button that has no room beside a sum is drawn over it. What lies on
    // something on purpose, a camera on a photo or a rupee sign in a box, was put
    // there (absolute), and through a tint one can read.
    const put = (e) => up(e, (n, s) => s.position === 'absolute');
    const solid = (s) => s.backgroundImage !== 'none' || Number((s.backgroundColor.match(/[\d.]+/g) || [])[3] ?? 1) > 0.5;
    const covers = [...document.querySelectorAll('button, a, [class*=rounded]')].filter((e) => boxOf(e) === e && solid(getComputedStyle(e)) && !hidden(e) && !floats(e) && !slides(e) && !put(e)).map((e) => ({ e, q: e.getBoundingClientRect() }));
    for (const a of seen) {
        if (a.tall === 2 || put(a.e)) continue;
        for (const b of covers) {
            const x = Math.min(a.q.right, b.q.right) - Math.max(a.q.left, b.q.left), y = Math.min(a.q.bottom, b.q.bottom) - Math.max(a.q.top, b.q.top);
            if (x > 2 && y > 5 && a.e.compareDocumentPosition(b.e) === Node.DOCUMENT_POSITION_FOLLOWING) found.under.push('"' + a.t + '" by ' + x.toFixed(0) + 'x' + y.toFixed(0) + 'px, ' + where(b.e));
        }
    }
    // Every choice of a list box, not only the one that is made now, laid out
    // beside the page as the box would show it. The arrow the phone draws takes
    // room of its own: a box that holds only "M" shows how much. And where the
    // phone enlarges letters by itself, a size that was read off the page must
    // not be enlarged once more.
    const lay = (tag, look) => { const e = document.createElement(tag); e.style.cssText = 'position:absolute;visibility:hidden;width:max-content;min-width:0;min-height:0;padding:0;border:0;' + look; document.body.append(e); return e; };
    const one = lay('div', 'font:16px sans-serif'), bare = lay('select', 'font:16px sans-serif');
    one.textContent = 'M';
    bare.add(new Option('M'));
    const arrow = bare.getBoundingClientRect().width - one.getBoundingClientRect().width, zoom = parseFloat(getComputedStyle(one).fontSize) / 16;
    one.remove(); bare.remove();
    for (const e of document.querySelectorAll('select')) {
        if (!e.clientWidth || hidden(e)) continue;
        const s = getComputedStyle(e);
        const room = e.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) - (s.appearance === 'none' ? 0 : arrow);
        const tall = e.clientHeight - parseFloat(s.paddingTop) - parseFloat(s.paddingBottom);
        for (const o of e.options) {
            const t = o.text.trim();
            if (!t || t.split(/[\s(]+/).some((w) => known.has(w.replace(/[,.()]/g, '')))) continue;
            const line = lay('div', ''), said = document.createElement('span');
            line.style.font = s.font;
            line.style.fontSize = parseFloat(s.fontSize) / zoom + 'px';
            line.style.width = room + 'px';
            line.style.whiteSpace = s.whiteSpace;
            said.textContent = t;
            line.append(said);
            const asks = said.getBoundingClientRect();
            line.remove();
            if (asks.width > room + 1.5 || asks.height > tall + 1) found.cut.push(t + ', ' + asks.width.toFixed(0) + 'x' + asks.height.toFixed(0) + ' in ' + room.toFixed(0) + 'x' + tall.toFixed(0) + (o.selected ? '' : ' if it is chosen') + ', ' + (e.name || e.id));
        }
    }
    // A date or an hour: its box, made as wide as it asks to be, against its box here.
    for (const e of document.querySelectorAll('input[type=date], input[type=time], input[type=month]')) {
        if (!e.clientWidth || hidden(e) || getComputedStyle(e).opacity === '0') continue;
        const free = e.cloneNode();
        free.removeAttribute('id'); free.removeAttribute('name');
        for (const [k, v] of [['position', 'absolute'], ['visibility', 'hidden'], ['width', 'max-content'], ['min-width', '0']]) free.style.setProperty(k, v, 'important');
        e.after(free);
        const asks = free.offsetWidth;
        free.remove();
        if (asks > e.offsetWidth + 1) found.cut.push('a ' + e.type + ' by ' + (asks - e.offsetWidth) + 'px, ' + (e.name || e.id));
    }
    // What an empty box asks for, and a number or a code that stands in one.
    for (const e of document.querySelectorAll('input')) {
        if (!e.clientWidth || hidden(e) || ['date', 'time', 'month', 'checkbox', 'radio', 'file', 'submit', 'button', 'range'].includes(e.type)) continue;
        const kept = e.value, type = e.type, says = kept || e.placeholder;
        if (!says || (kept && /\s/.test(kept))) continue;
        if (!kept) { if (type === 'number') e.type = 'text'; e.value = says; }
        const not = e.scrollWidth > e.clientWidth + 1;
        if (!kept) { e.value = ''; e.type = type; }
        if (not) found.cut.push(says + ', ' + (e.name || e.id));
    }
    for (const e of document.querySelectorAll('table')) {
        if (hidden(e) || !e.rows.length) continue;
        const last = e.rows[0].cells[e.rows[0].cells.length - 1].getBoundingClientRect(), frame = up(e, (n, s) => s.overflowX !== 'visible' && n);
        const edge = Math.min(innerWidth, frame ? frame.getBoundingClientRect().right : innerWidth);
        if (last.width && last.right > edge + 2) found.aside.push(short(e.rows[0].innerText) + ' by ' + (last.right - edge).toFixed(0) + 'px');
    }
    if (document.documentElement.scrollWidth > innerWidth + 1) found.aside.push('the whole screen by ' + (document.documentElement.scrollWidth - innerWidth) + 'px');
    document.adoptedStyleSheets = document.adoptedStyleSheets.filter((s) => s !== drawn);
    for (const k in found) found[k] = [...new Set(found[k])];
    return found;
}
