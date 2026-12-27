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
COUNT = re.compile(r'\b(len|count|num|total|skipped|done|left|days?|minutes|written|kept|missing|unknown|settled|lost|n|ends|size|limit)\b|len\(')
#: Slots that hold one of the app's own words.
OWN = {'state': 'archived', 'status': 'present', 'entity_label': 'Site', 'user.status': 'active', 'month': 'December 2026'}
#: Marks and names that are the same in Hindi.
KEPT = re.compile(r'SmartWorker|WhatsApp|Google|UTR|QR|PDF|Excel|OTP|SMS|JPG|JPEG|PNG|GIF|WEBP|IFSC|PAN|UPI|HDFC\d+|ABCDE1234F|Share|zip')
SPOKEN = ('flash', 'again', 'TooLong')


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
        return re.sub(r'%[sd]', lambda m: '3' if m.group(0) == '%d' else slot(given.pop(0), '') if given else 'रामू', said(node.left))
    return None                     # put together from pieces: tried by hand below


found = {}
for name in ('routes.py', 'bulk.py', 'restore.py', 'account_delete.py', 'models.py'):
    for node in ast.walk(ast.parse(open(os.path.join(ROOT, name), encoding='utf-8').read())):
        pieces = []
        if isinstance(node, ast.Call) and node.args and getattr(node.func, 'id', getattr(node.func, 'attr', '')) in SPOKEN:
            pieces = [node.args[0]]
        elif isinstance(node, ast.Dict):
            pieces = [v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value in ('text', 'message')]
        elif isinstance(node, ast.Return) and node.value is not None:
            pieces = node.value.elts if isinstance(node.value, ast.Tuple) else [node.value]
        for piece in pieces:
            for one in ([piece.body, piece.orelse] if isinstance(piece, ast.IfExp) else [piece]):
                text = said(one)
                # A sentence, not a key or an address.
                if text and re.match(r'[A-Zर₹\d]', text) and re.search(r'[a-z]{2,} [a-zA-Z₹\dर]', text) and re.search(r'[.!?…]$', text):
                    found.setdefault(text, '%s:%d' % (name, node.lineno))


def english(text):
    return re.findall(r'[A-Za-z]{3,}', KEPT.sub('', i18n.translate_flash(text, 'hi')))


print('== every sentence of the server, with something in its slots ==')
check('there are plenty of them', len(found) > 150, True)
check('none has English left in it', {at: (text, english(text)) for text, at in found.items() if english(text)}, {})

print('\n== those put together from pieces ==')
for text in ('Promotion recorded for रामू: Designation: हेल्पर → ऑपरेटर; Salary: ₹500 → ₹600', 'रामू assigned to project सड़क and site खदान 1.',
             'रामू assigned to site खदान 1.', 'रामू assigned to project सड़क.', 'Transaction cancelled. Payroll updates automatically.',
             'Transaction restored.', 'Project restored successfully.', 'Department saved successfully.', 'Task deleted successfully.',
             'Site name is required.', '4 worker(s) marked as absent.', 'रामू is now disabled.', 'Please fill in the name, phone.'):
    check(text, english(text), [])

print('\n== the words are the right ones ==')
check('marked', i18n.translate_flash('3 worker(s) marked as present.', 'hi'), '3 मज़दूरों पर “हाज़िर” लगा दिया।')
check('put on a site', i18n.translate_flash('रामू assigned to project सड़क and site खदान 1.', 'hi'), 'रामू को प्रोजेक्ट सड़क और साइट खदान 1 पर लगा दिया।')
check('in English they stay as they are', i18n.translate_flash('Project archived successfully.', 'en'), 'Project archived successfully.')

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
