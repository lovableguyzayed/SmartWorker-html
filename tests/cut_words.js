/* What is broken on the screen that is open, read off the screen itself.
 *
 *   broken  a word with its beginning on one line and its end on the next
 *   out     words that stand out of the button, tile or pill they are in
 *   over    words that lie on other words, or under a coloured dot
 *   cut     what a list box or an empty box says does not fit in it
 *   half    a line of which only the upper half can be seen
 *   aside   a column of a table that is off the side of the screen
 *
 * `typed`: words that people typed (names, places). One of those may be wider
 * than any column there is, so it is not counted when it is broken.
 *
 * Used by test_words_fit.py in a browser and by android/english.py on a phone.
 */
(typed) => {
    const found = { broken: [], out: [], over: [], cut: [], half: [], aside: [] };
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
    const slides = (e) => up(e, (n, s) => s.overflowX === 'auto' || s.overflowX === 'scroll');
    const lidOf = (e) => up(e, (n, s) => s.overflowY === 'hidden' && n);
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
        const lid = lidOf(e), floor = lid ? lid.getBoundingClientRect().bottom : Infinity, every = wide(range);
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
        const box = boxOf(e);
        if (box && !slides(e)) {
            const b = box.getBoundingClientRect(), by = Math.max(Math.max(...rects.map((q) => q.right)) - b.right, b.left - Math.min(...rects.map((q) => q.left)));
            if (by > 0.3) found.out.push(short(t) + ' by ' + by.toFixed(1) + 'px, ' + where(box));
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
        }
    }
    const pen = document.createElement('canvas').getContext('2d');
    for (const e of document.querySelectorAll('select')) {
        if (!e.clientWidth || hidden(e) || !e.selectedOptions[0]) continue;
        const s = getComputedStyle(e), t = e.selectedOptions[0].text.trim();
        pen.font = s.font;
        // The arrow the phone draws takes its own room.
        const room = e.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) - (s.appearance === 'none' ? 0 : 18);
        if (pen.measureText(t).width > room + 1 && !known.has(t.split(' ')[0])) found.cut.push(t + ', ' + room.toFixed(0) + ' of ' + pen.measureText(t).width.toFixed(0) + 'px, ' + (e.name || e.id));
    }
    for (const e of document.querySelectorAll('input[placeholder]')) {
        if (!e.clientWidth || e.value || hidden(e) || ['date', 'time', 'number'].includes(e.type)) continue;
        e.value = e.placeholder;
        const not = e.scrollWidth > e.clientWidth + 1;
        e.value = '';
        if (not) found.cut.push(e.placeholder + ', ' + (e.name || e.id));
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
