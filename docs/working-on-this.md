# Working on this: what cost me time, so it does not cost you any

Written at the end of a long pass over the application, by the person who
made every mistake below. None of it is style advice. Each item is here
because it wasted an hour or produced a wrong answer I nearly recorded as
a finding.

---

## The test suite

**The gate is zero failures.** `for f in tests/test_*.py; do python3 "$f";
done` — 84 files, all passing. Browser tests need
`UX_CHROME=/opt/pw-browsers/chromium-1243/chrome-linux64/chrome`, or they
look for a path that does not exist here.

**Do not accept a standing failure.** For many rounds this suite ran
"three failures, pre-existing, not a regression", and that was true and
useless. All three were tests measuring the wrong thing, two of them
broken by correct fixes elsewhere:

* one compared the after-rows-minus-leavers against a before-list that
  included everybody, which is the same set only while no departed worker
  is owed anything — and the fixture has one, owed ₹1,08,000;
* one had a daily case made vacuous by a borrowed worker's twelve-hour
  shift: `24 × 512.33 × 515/720 = 8794.9983`, whole inside the file's own
  0.004 tolerance, so the "no rounding" half proved nothing;
* one compared a per-worker query count against a month span.

A gate that always shows three failures hides the fourth, and it did:
`test_offline_queue` failed once and it took a whole round to notice it
was not one of the three.

**Give each test its own log.** The loop used to write every test's output
to one file, so the next test overwrote the evidence. A failure in a
sequential run of 84 files then cannot be attributed at all.

**Clean up what the ROUTE touched, not what the test made.**
`/payroll/save` saves the whole month for every worker on the roster. A
test that scrubs only its own worker leaves ten rows behind and turns the
month into a saved month for the entire fixture. Record what the month
already had, remove the rest. Same lesson, twice: a deliberate break left
a ₹500 advance on a fixture worker and two unrelated tests failed on it
afterwards.

**Prove the test has teeth.** Break the code the way a careless
implementation would, watch the test fail, restore, and write down which
check caught it. Twice this caught a test that proved nothing:

* a layout check whose injected break was overridden by the rule's own
  later declaration three lines down — the measurement came out identical
  and I nearly recorded it as proof;
* a single unsigned "worth ₹X more/less" badge, which told a worker who
  had been *overpaid* ₹1,200 that ₹1,200 was still owed.

**Build the fixture with `tools/make_test_fixture.py`.**
`tools/seed_uttaranchal.py` builds live-shaped data and only guards the
fixture. Running it to fix an empty database replaces the test data.

---

## Money

**Two places reporting the same fact is where the bugs are.** Four of the
worst findings in this pass came from taking a pair of screens and
checking they agree. Each one was a figure somebody would act on:

| | |
|---|---|
| the account said owed vs the payslip said payable | ₹1,800 apart, every month |
| the payslip's carried leave vs its own deduction | ₹15,930 apart, same sheet |
| the payroll row vs the account after a correction | ₹3,000, silent |
| the payslip's figure vs what was handed over | ₹9,000 printed on ₹6,000 paid |

Pairs checked and found sound, so nobody need look again: the CSV and
xlsx exports take their figures from the same `_build_payroll_rows` the
screen does; `/me` and `/me/payslip` share `_worker_slip_context`; the
dashboard carries no money at all.

**`roster_query()` defaults to `status='active'`, and every screen built
on it inherits that.** Two separate screens lost a departed worker's money
to this — the dues screen, then the payroll screen a round later. If a
screen answers a question about money rather than about who is on the
roll, it must walk the leavers too.

**The ledger is given deductions. Use them.** `ledger.build()` once
unpacked `gross, _deductions, _net` and booked the gross, so every
statement overstated what was owed by whatever had been deducted. Note
that `_ledger_month`'s figure deliberately excludes transaction
deductions: the ledger allocates advances itself, and counting them twice
takes the same ₹5,000 off twice.

**A warning, not a silent correction.** Where only the employer can know
the answer — the day a man actually stopped coming, what overtime is
worth here, whether carry-forward applies — say the number and leave the
arithmetic alone. Guessing a leaving date from the last marked day can
underpay a man his final wage, which is worse than overpaying.

**Do not print a figure that does not add up.** A warning about unmarked
days once carried a rupee value: days × the month's daily rate. The basis
is 26 days and October has 31, so ten days present scored ₹8,850 worked
plus ₹17,700 unmarked against a salary of ₹23,000 — the parts exceeded
the whole. Day counts are exact; that derived figure was not.

---

## Hindi

**A flash is translated by its SHAPE, and whatever sits in a `%s` slot is
copied across untouched.** So never build a word like "a day" or "every
worker" into a slot — give each variant its own sentence, and translate
the word before it goes in. A pattern cannot look a captured group up in
the dictionary either.

**Stored prose stays canonical English; translate at display.** That is
what `i18n.translate_note` and the note patterns are for. I broke this by
making `bulk._plural()` translate, which was right for messages and wrong
for the one caller that writes a notification title to the database — a
Hindi-speaking admin stored `3 मज़दूर — present`, half translated,
permanently, and unreachable by the display translator afterwards.
`bulk._plural_en()` serves stored text now.

**The sweep in `tools/ux` reads rendered HTML.** It cannot see anything
that only ever travels as JSON. It reported zero gaps while all 32 bulk
action messages sat in English. Scan `jsonify()` and `_msg()` call sites
with `ast`, which is what `tests/test_flash_messages.py` now does.

**Check the plumbing before blaming it.** I wrote that bulk messages were
untranslated because "this path has no display to hook". Wrong: an
`after_request` hook had been translating `messages[].text` all along, and
the table simply had no entry for any of them. The clue was a Hindi shape
written for `worker(s)` that had never fired, because the code says
`workers`.

---

## This environment

* SQLite here, Postgres in production. Schema work goes through the ORM,
  never `information_schema`.
* `python3` is 3.11 but a bare `pip` targets 3.13. Use `python3 -m pip`.
* A comment inside a template's `<script>` block is served to the phone,
  and `tests/test_scan_payment.py` reads the rendered Hindi page looking
  for English. Do not quote an English UI string in one.
* `str.replace` on a target that does not match is a silent no-op — check
  the insert landed rather than trusting a script that printed "ok". A
  Python slice between two markers is worse: `s.index()` finds the FIRST
  match, and one such slice duplicated 90,000 characters of `i18n.py`.
  Use targeted per-item replacements and read the diff stat.
* Wait on conditions, not on clocks, in browser tests. A fixed
  `wait_for_timeout` passes on an idle machine and fails on a busy one,
  and this suite runs several browser tests back to back.

---

## What is deliberately not done

`INDIA_READINESS.md` has the list and the reasoning. The short version:
the free database expiry, the 50% statutory cap on deductions under
section 7(3) of the Payment of Wages Act, the Aadhaar rows that predate
masking, making the repository private, and the two passwords in its
history. All of them change something only the owner can decide, and none
of them is a code problem.
