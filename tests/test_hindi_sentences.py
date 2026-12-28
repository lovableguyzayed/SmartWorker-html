"""No sentence of the server's is half English on a Hindi phone.

test_flash_messages.py reads the sentences that are written out whole. Those
with a value in them were not read, and came out as "3 मज़दूरों पर “present”
लगा दिया", "Project archived कर दिया गया" or "रामू को site खदान 1 पर लगा दिया".

Here every one is read out of the code, its slots filled with what could stand
in them, and put through the table as the screen would.
"""
import ast
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
import i18n  # noqa: E402

fails = []
COUNT = re.compile(r'\b(len|count|num|total|skipped|done|left|days?|minutes|written|kept|missing|allowed|half_day_days|prorated_days|get_half_day_grace_minutes|unknown|settled|lost|n|ends|size|limit)\b|len\(')
#: Slots that hold one of the app's own words.
OWN = {'labels.get(action, action)': 'present', 'PER[old[0]]': 'a day', 'PER[new[0]]': 'a month', 'late_unit_label': 'hour', 'state': 'archived', 'status': 'present', 'entity_label': 'Site', 'user.status': 'active', 'month': 'December 2026'}
#: Marks and names that are the same in Hindi.
KEPT = re.compile(r'SmartWorker|WhatsApp|Google|UTR|QR|PDF|Excel|OTP|SMS|JPG|JPEG|PNG|GIF|WEBP|IFSC|PAN|UPI|HDFC\d+|ABCDE1234F|name@bank|Share|zip|Render|%\(\w+\)s')
#: Told to a log, a pattern, the database or a clock, and to nobody else.
QUIET = {'debug', 'info', 'warning', 'error', 'exception', 'critical', 'print', 'compile', 'text', 'execute', 'match', 'search', 'sub', 'split',
         'strftime', 'startswith'}
#: Half a sentence, tried whole below, or for nobody who reads Hindi.
NOT_ALONE = (
    'shift was written, ', 'If that is not right, ', 'Write the time they came in ', 'If they came just now, ',          # behind _said_of
    'Half-day rate will apply ', 'Minute-based pro-rata ', 'Overtime banked: ', 'रामू record(s) already had money paid',
    'For %(month)s. ',                                                                            # filled in before it is looked up
    'Type रामू exactly to confirm.', 'Service key not configured.',                                # the one-time setup; a server without its key
    ' is your SmartWorker code to ',                                                              # an SMS goes out as it was registered
)

def check(what, got, want):
    ok = got == want
    print('  %s %s' % ('PASS' if ok else 'FAIL', what))
    if not ok:
        fails.append(what)
        print('       got  %r\n       want %r' % (got, want))


def slot(value, spec):
    code = ast.unparse(value)
    if code in OWN:
        return OWN[code]
    if 'strftime' in code:
        return '05 Dec 2026'
    if 'money' in code:
        return '₹1,500'
    if 'f' in spec:
        return '1,500.00'
    if 'MONTH_NAMES' in code:
        return 'December'
    if code.endswith('year'):
        return '2026'
    if 'LABELS' in code:
        return 'Loan'
    return '3' if COUNT.search(code) else 'रामू'


def said(node):
    """The sentence this piece of code makes, or None if it cannot be told."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return ''.join(v.value if isinstance(v, ast.Constant) else slot(v.value, ast.unparse(v.format_spec) if v.format_spec else '')
                       for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(said(node.left), str):
        given = list(node.right.elts) if isinstance(node.right, ast.Tuple) else [node.right]
        def value(m):
            code = given.pop(0) if given else None
            if m.group(0) == '%s':
                return slot(code, '') if code is not None else 'रामू'
            return '2026' if code is not None and ast.unparse(code).endswith('year') else '3'
        return re.sub(r'%[sdg]', value, said(node.left))
    return None                     # put together from pieces: tried by hand below


def sentences(node):
    """Every string that is made anywhere below here, whatever becomes of it. Those kept in a variable first
    ("message = ...") were not looked at, and marking somebody, the most used button there is, was English."""
    if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)):
        for n, part in enumerate(node.body):
            if n or not (isinstance(part, ast.Expr) and isinstance(part.value, ast.Constant)):
                yield from sentences(part)
        return
    if isinstance(node, ast.Call) and getattr(node.func, 'id', getattr(node.func, 'attr', '')) in QUIET:
        return
    text = said(node)
    if text is not None:
        yield text, node.lineno
        return
    for part in ast.iter_child_nodes(node):
        yield from sentences(part)


found = {}
for name in ('routes.py', 'bulk.py', 'restore.py', 'account_delete.py', 'models.py', 'reminders.py', 'authguard.py', 'supabase_auth.py', 'sms.py', 'storage.py',
             'salary.py', 'terms.py', 'ledger.py', 'app.py', 'backup.py'):
    for text, line in sentences(ast.parse(open(os.path.join(ROOT, name), encoding='utf-8').read())):
        text = text.strip()
        # A sentence, not a key or an address.
        if '\n' not in text and re.match(r'[A-Zर₹\d]', text) and re.search(r'[a-z]{2,} [a-zA-Z₹\dर]', text) and re.search(r'[.!?…]$', text):
            if not any(half in text for half in NOT_ALONE):
                found.setdefault(text, '%s:%d' % (name, line))


def english(text):
    """What is left of it on a Hindi screen, or on a Hindi payslip."""
    return min((re.findall(r'[A-Za-z]{3,}', KEPT.sub('', put(text, 'hi'))) for put in (i18n.translate_flash, i18n.translate_note)), key=len)


print('== every sentence of the server, with something in its slots ==')
check('there are plenty of them', len(found) > 350, True)
check('none has English left in it', {at: (text, english(text)) for text, at in found.items() if english(text)}, {})

print('\n== those put together from pieces ==')
for text in ('Promotion recorded for रामू: Designation: हेल्पर → ऑपरेटर; Salary: ₹500 → ₹600', 'रामू assigned to project सड़क and site खदान 1.',
             'रामू assigned to site खदान 1.', 'रामू assigned to project सड़क.', 'Transaction cancelled. Payroll updates automatically.',
             'Transaction restored.', 'Project restored successfully.', 'Department saved successfully.', 'Task deleted successfully.',
             'Site name is required.', '4 worker(s) marked as absent.', 'रामू is now disabled.', 'Please fill in the name, phone.',
             'Shift closed successfully. Half-day rate will apply (includes 20 min grace window).', 'Shift closed. Overtime: 45 minute(s) (₹60.0).',
             'Shift closed. Overtime: 45 minute(s). Minute-based pro-rata daily wage will apply (after 20 min grace window).',
             'Closed 2 shifts. Overtime banked: 90 minute(s).', 'Checked out 1 shift.', 'Marked 3 मज़दूर on leave.', 'Marked 1 worker half day.',
             'Payroll generated for 6 worker(s) — October 2026. 2 record(s) already had money paid, so nothing was changed there.',
             'रामू: the start of the shift was written, 9:00 AM. If they came just now, press Late.',
             'रामू: the whole shift was written, 9:00 AM to 6:00 PM. Write the time they came in Adjust times.',
             'रामू: the end of the shift was written, 6:00 PM. If that is not right, use Adjust times.',
             'Login ready for रामू.\nUsername: 9811100000\nPassword: 123456\nWrite it down — it cannot be shown again.'):
    check(text, english(text), [])

print('\n== the words are the right ones ==')
check('marked', i18n.translate_flash('3 worker(s) marked as present.', 'hi'), '3 मज़दूरों पर “हाज़िर” लगा दिया।')
check('put on a site', i18n.translate_flash('रामू assigned to project सड़क and site खदान 1.', 'hi'), 'रामू को प्रोजेक्ट सड़क और साइट खदान 1 पर लगा दिया।')
check('marked, one by one', i18n.translate_flash('Attendance marked successfully.', 'hi'), 'हाज़िरी लग गई।')
check('late', i18n.translate_flash('Check-in captured — 154 min late.', 'hi'), 'आने का समय लिख दिया, 154 मिनट देर से।')
check('gone home, with overtime', i18n.translate_flash('Shift closed. Overtime: 45 minute(s) (₹60.0).', 'hi'), '“घर गया” लिख दिया। ओवरटाइम: 45 मिनट (₹60.0)।')
check('payroll', i18n.translate_flash('Payroll generated for 6 worker(s) — October 2026.', 'hi'), 'अक्टूबर 2026: 6 मज़दूरों का वेतन बन गया।')
check('in English they stay as they are', i18n.translate_flash('Project archived successfully.', 'en'), 'Project archived successfully.')

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
