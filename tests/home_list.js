/* Today's attendance on Home, read off the screen: what it says, row by row, and
 * whatever is wrong with the way it lies. `near`: the status is under the name
 * (dashboard.html). For tests/test_home_list.py, and for a real phone in
 * tests/android/english.py. */
() => { const place = document.querySelector('.att-slide'), rows = [...document.querySelectorAll('.att-row:not(.att-headrow)')], wrong = [], at = (e) => e.getBoundingClientRect(), said = (e) => e.textContent.trim().replace(/\s+/g, ' ');
    const near = place.firstElementChild.classList.contains('att-near');
    for (const row of rows) {
        const name = row.querySelector('.att-name'), status = row.querySelectorAll('.att-status'), id = row.querySelector('.att-id'), times = [row.children[1], row.children[2]].map(at), text = name.firstChild;
        for (const word of text.data.matchAll(/\S+/g)) {
            const r = document.createRange(); r.setStart(text, word.index); r.setEnd(text, word.index + word[0].length);
            if (new Set([...r.getClientRects()].map((q) => Math.round(q.top / 6))).size > 1) wrong.push('broken: ' + word[0]);
        }
        if (name.scrollHeight > name.clientHeight + 6) wrong.push('not all of it: ' + said(name));
        if (status.length !== 1) { wrong.push(status.length + ' times its status: ' + said(name)); continue; }
        const s = at(status[0]), own = at(row.children[0]), box = at(place);
        if (!s.width || s.left < box.left || s.right > box.right + 1 || s.bottom > own.bottom + 1 || s.top < own.top - 1) wrong.push('its status is not in its row: ' + said(name));
        if (near && (s.top < at(name).bottom - 1 || s.right > times[0].left + 1)) wrong.push('its status is not under the name: ' + said(name));
        if (near && (at(id).top < at(name).bottom - 1 || at(id).left !== at(name).left)) wrong.push('its number is not under the name: ' + said(name));
        if (!near && s.left < times[1].right - 1) wrong.push('its status is not in its column: ' + said(name));
    }
    const heads = [...document.querySelectorAll('.att-h')].filter((e) => e.offsetWidth);
    if (new Set(rows.map((r) => Math.round(at(r.children[1]).left))).size > 1 || Math.abs(at(heads[1]).left - at(rows[0].children[1]).left) > 1) wrong.push('the times are not in one column');
    if (place.scrollWidth > place.clientWidth) wrong.push('wider than its place by ' + (place.scrollWidth - place.clientWidth));
    return { near, wrong, heads: heads.length, high: place.offsetHeight, says: rows.map((r) => [said(r.querySelector('.att-name')), said(r.querySelector('.att-id')), said(r.children[1]), said(r.children[2]), said(r.querySelector('.att-status')), getComputedStyle(r.querySelector('.att-status')).color].join(' | ')) }; }
