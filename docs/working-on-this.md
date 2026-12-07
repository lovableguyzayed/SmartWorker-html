# Working on this: what cost me time, so it does not cost you any

Written at the end of a long pass over the application, by the person who
made every mistake below. None of it is style advice. Each item is here
because it wasted an hour or produced a wrong answer I nearly recorded as
a finding.

---

## The test suite

**The gate is zero failures.** `for f in tests/test_*.py; do python3 "$f";
done` — 91 files, all passing. Browser tests need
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
already had, remove the rest. Same lesson, **three times now**:

* a deliberate break left a ₹500 advance on a fixture worker, and two
  unrelated tests failed on it afterwards;
* `/payroll/save` in one test turned October into a saved month for all
  ten fixture workers (10 payroll rows before, 20 after);
* a throwaway probe posted `/mark_attendance` with `bulk_action` on
  **today's** date. That marks the entire roster, and the probe tidied up
  only the one worker it had made. All ten fixture workers got a row for
  today, `test_attendance_dayview` could no longer find anybody unmarked,
  and `test_attendance_tab` saw one group where it expects two. A whole
  gate run wasted, and for some minutes it looked like my own fix had
  broken two attendance screens.

Three things make this specific trap worth its own paragraph. It is a
**probe**, not a test, so it escapes the care a committed test gets. The
route is **bulk**, so its reach is the roster and not the argument. And
the date is **today**, which is the one date half the suite depends on.
Before posting any bulk route in a throwaway script, ask what it writes
for the other ten workers — or give it a date nothing else uses, the way
`tests/test_prejoin_attendance.py` picks a day of this month that has no
attendance at all and asserts it is empty before using it.

The repair, when it happens anyway: every row my bulk call wrote carried
`marked_via='bulk'`, which is what told me they were all mine rather than
fixture data. Delete today's rows and run `tools/make_test_fixture.py`
with `DATABASE_URL` pointed at the instance file — it rebuilds the three
manual 09:00 rows it seeds, and only when no row for today exists.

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

**The phone and the browser are a pair too.** The two sides of this app
reach the same data by different routes, and where only one of them
enforces a rule, the one that enforces it is usually right. A joining
date in the future was refused by `/api/mark_attendance` and accepted by
the gate screen, "mark one man" and "mark all present" — so a man hired
to start on the 1st was marked present in the previous month and the
payroll screen offered ₹4,200 for him, while his own account showed ₹0
and no months at all. When a guard exists on one route, grep for every
other route that should have it.

That grep found the next bug straight away, which is why this paragraph
is worth trusting. The future-date rule on money existed on
`/transactions/save` and the supervisor route and not on
`/api/attendance/transaction`, the day panel's money box. The same
₹5,000 dated 10 February: refused by the browser, saved by the phone with
a cheerful "Advance Salary of ₹5,000.00 added", and then absent from the
account, from payroll and from dues, because a statement stops at the end
of the current month. **Two rounds, two bugs, both money, both found this
way and neither from a list.** Prefer the method to the list.

**A control can be capped while the control beside it is not.** The
attendance date picker carries `max="{{ today }}"`. The "next day" arrow
next to it carried nothing, and the route did not clamp either, so the
cap was decoration. Two lessons in one: a cap in the markup is a hint
about intent, not an enforcement — the server has to say it too; and when
you find one control capped, look at every other way to change the same
value. The supervisor's team screen had the inverse and was therefore
sound: its selector was uncapped but its route clamped.

**A rule written inside a helper is not a rule the code obeys.** That
one lived in `_visible_active_workers`, whose own docstring calls it the
"single enforcement point ... so every caller inherits them" — and the
two screens that actually mark attendance never called it. A comment
claiming enforcement is a claim, not enforcement. Name the rule
(`employed_on`) and call it from each place, so the grep for the name
finds every site that respects it and, more usefully, the ones that do
not.

**A check that holds can sit one line from one that does not.** This
document already recorded that a worker joining and leaving inside one
month "comes out right, with the join date correctly capping the month".
True — the joining date capped the *period* a month is computed over. It
was never filtering the *attendance rows* handed to the computation. Both
statements are about the same date field, three lines apart in the same
function. Verifying one tells you nothing about the other.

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

**A document that makes claims about the code must be tied to the code.**
`templates/privacy.html` says what the app stores; Google's Data Safety
form repeats those claims as a declaration. So
`tests/test_privacy_policy.py` requires every column on `Worker` and `User`
to be in one of two lists — `DECLARED` (with the phrase that must appear in
**both** language versions) or `NOT_PERSONAL` — and fails by name on a
column in neither. Three further checks tie claims to the code instead of
to each other: `geolocation=()`, `microphone=()`, and `raw[-4:]`.

It paid on the day it was written: enumerating the columns turned up
`pan_number`, a working validated field stored and shown in full, which the
first draft of the policy did not mention. The same trick suits any file
that restates the code — a README feature list, an API doc, a compliance
answer.

**Assert the claim, not the subject.** Proving that policy test could fail
exposed a weakness in it: deleting the entire Aadhaar sentence from the
Hindi page passed, because the probe was the single word `आधार` and that
word still stood in the PAN paragraph beside it. A one-word probe only
proves the topic is mentioned somewhere. The substantive sentences are now
checked as sentences. Related: strip HTML tags before matching, because the
page marks key words with `<strong>` and that breaks a phrase in the middle.

**Make the break realistic or it proves nothing.** The first attempt at
"somebody adds a personal field" added a column to `models.py` alone — and
the test crashed at import, because `app.py` queries the table at startup
and the column was not in the database. A column is really added in two
places, model and migration list; done that way, the check caught it and
named `driving_licence`. A break that cannot happen is not evidence.

**Defence in depth hides a rotted layer, so measure each layer alone.**
Tenant isolation has two: the `with_loader_criteria` hook in `tenancy.py`
and the explicit `account_id` filter in `tenant_get` / `tenant_get_or_404`.
Weakening either one on its own produced **no observable leak** — the other
covered it — so a test written only against routes passes while half the
protection is gone. Breaking both at once leaked immediately (account 1
read account 2's worker, http 200). The fix for the test, not the code: do
the per-layer checks **outside a request context**, where
`current_account_id()` is `None` and the hook adds no criteria, so only the
helper's own filter can refuse. Watch for this shape anywhere two
mechanisms enforce one rule.

**Flask's test client preserves its request context.** The first version of
those per-layer checks sat inside `with app.test_client()` and passed for
the wrong reason: `current_account_id()` answered `1` there, not `None`, so
the hook was still doing the work and the checks proved nothing about the
layer they named. An `app.app_context()` nested inside a client block is
not a request-free context. Assert the precondition (`current_account_id()
is None`) rather than assuming it.

**A stored figure's meaning is load-bearing. Changing it is not a fix.**
`PayrollRecord.paid_amount` looks like "what the tick put there", so I made
three routes store the difference after the account's wage payment. But
`payment_state`, `_month_is_settled` and `_build_payroll_rows`'s `frozen`
all read it, and `frozen` is what stops a paid month being recalculated —
so a month settled with an account payment beside it stopped being frozen
and a later correction **rewrote its stored figure**: ₹6,000 became ₹9,000.
Before changing what a column *means*, grep every reader of it and ask what
each one concludes from the old meaning. Here the answer was "stop" — the
arithmetic went back and the problem is warned about instead. Rewriting
what somebody was paid is worse than a wrong total on a screen.

**When a test fails on your change, suspect the change first.** The failing
checks were in `test_payment_flow`, and its expectations looked out of
date — I had changed the behaviour deliberately, so of course they did. The
honest step was to measure the *account* in that exact scenario before
touching the test: ₹11,500 declared, ₹20,500 counted. The test had been
right the whole time. A test you are about to rewrite is the last thing
standing between a regression and `main`.

**Count the sides before you call it two.** Having written the rule below,
I applied it to the payroll screen and the account and shipped — and broke
the third side, the worker's own payslip, which told him "₹0 was handed
over for this month. ₹23,000 is still owed, because the attendance changed
after payment." False, with an invented reason, on the sheet he is read
out. One money fact in this app is reported in **four** places: the payroll
screen, the running account, the payslip, and the exports. Two of those I
checked; two I assumed. The exports happened to share the screen's builder
and were fine; the slip had its own computation and was not. So: grep for
every reader of the figure before changing it, not after.

**Fixing one side of a disagreement is not fixing it.** The account was
counting one wage twice; stopping that left the payroll screen reading
"Pending, ₹23,000 still owed" on a month that had been paid and recorded.
One wrong figure traded for another, and I nearly stopped there and
reported it done. When two places disagree, the fix is finished when
**both** say the same true thing — so measure the other side after the
change, not just the one you set out to fix. Here the other side turned out
to hold the original cause: the row only ever looked at the Paid tick, so a
month paid on the account read "pending", which is what made the tick get
pressed a second time.

**Two ways to record one fact is a bug waiting on a user.** A month's wage
could be recorded as a `wage_payment` transaction OR as the payroll Paid
tick, and `ledger._allocate()` added both — the payroll figure for the
month, then settlement transactions on top. One wage, paid once, recorded
both ways, came out as ₹46,000 settled against a ₹23,000 month and the man
₹23,000 in credit; a ₹10,000 part payment followed by the tick came out
₹10,000 in credit. **The screen caused it:** the row still read "pending"
after ₹10,000 had been handed over, so the tick was the obvious next press.
Look for this shape wherever two screens can assert the same thing.

**Fix the arithmetic or warn, by what the action claims.** The two halves
of that bug got different treatment on purpose. The tick means "this month
is settled" — a claim about a *total*, so topping up instead of adding is
simply correct. A payment entered against an already-paid month is a claim
about *an event*, and a second event can be genuine (an arrear, a
correction), so that one warns and leaves the figures alone: refusing real
money entry is the worse error. Same rule as the leaving-date case — where
only the employer can know, say the number and leave the arithmetic alone.

**One bug, found four times: a figure dated outside the ledger span.**
`ledger.build()` runs from the joining month to the end of the current
month. Anything money-shaped dated outside that window is written, is
believed by the screen that wrote it, and is invisible to the account and
to dues — so it can never be reconciled. Four places had it, and they read
as four bugs only because they were found one at a time:

| where | dated | measured |
|---|---|---|
| the two browser money routes | next year | ₹5,000 advance (`232473c`) |
| the attendance day panel | 10 February | ₹5,000, browser refused it, phone saved it |
| bonus / incentive / refreshment / extra payment | 15 February | ₹20,000, control proved the date was the cause |
| payroll generate + bulk generate | January 2027 | **₹1,24,000** roster net, frozen AND marked paid |

So the question to ask of any new write is not "is this date validated"
but **"can this land outside the span the statement covers"**. The date
rules now have names — `employed_on`, `month_has_started` — and the
future-money sentence is shared by four routes.

**A control that offers a value the server must refuse.** Three instances
in two rounds: the payroll year dropdown offers next year; the
effective-date box on the worker profile has no `max` at all; the
attendance next-day arrow had no cap beside a picker that did. Each time
the fix was on the server — clamp on read, refuse on write — and the
control was left alone, because a dropdown is a convenience and the server
is the rule. Looking only at the markup would have found the arrow and
missed the other two.

**Enumerate the write sites, then check each against the whole rule.**
The ad-hoc version of the phone-and-browser grep found two bugs; doing it
exhaustively found two more in one pass. The sweep is two greps:
`WorkerTransaction(` and `AttendanceRecord(` outside `tests/`, six sites
each, mapped to their routes. `/api/worker_transaction` came out sound,
which is worth knowing too. `/worker/<id>/modify` came out with the
future-money hole on four payment kinds AND a separate rate bug, and
`promotion` turned out to run the same `setattr` as `salary_change`
whenever a salary is typed into it — a second branch nobody would think
to look at from the name.

**A date box with no `max` next to a dropdown that mixes kinds.** One
effective-date field serves Salary change, Bonus, Promotion and Leave
credit on the same form. A date ahead is correct for a designation and a
leave credit, wrong for money, and wrong in a *different* way for a rate.
When one input feeds several kinds of write, the rule is per kind, and the
refusals need separate sentences — a shape with the reason in a `%s` would
have been a lie in Hindi.

**An effective date that nothing reads is worse than no field.** The form
asked for one, stored it in `worker_modifications`, and then set the rate
immediately. Measured: a raise to ₹26,000 marked effective next February
moved this month's payroll to ₹26,000 and the account's earned total from
₹46,000 to ₹52,000, re-rating three open months. Honouring it needs a rate
history the pay code can query ("what was he on in October"), which is a
change to how every month is computed — so the future case is refused and
the gap is written down rather than papered over. The backdated case still
re-rates every open month.

**There are two translation tables, and `translate_flash` hides the
difference.** `FLASH_MESSAGES` is for messages the app flashes;
`TRANSLATIONS` is for interface strings. `translate_flash` consults the
interface table **last, as a fallback**, so an entry in the wrong one
still returns Hindi at runtime and any check made through
`translate_flash` passes. Only `test_flash_messages`, which reads
`FLASH_MESSAGES['hi']` directly, can see it — and it did, costing a gate
run. The trap was the anchor: grepping for a remembered sentence
(`'Amount must be greater than zero.'`) and inserting beside it, without
noticing that one is in the interface table *on purpose*, because the
scanner raises it in JavaScript and an endpoint returns it in JSON. **When
adding a translation, assert membership in the table you meant**, not that
`translate_flash` returns something different.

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
