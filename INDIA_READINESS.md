# Launching this in India: what is ready, what is not, and what is somebody else's decision

Written while going through the application as an Indian employer and an
Indian labourer would use it, not as its author. Everything below was
checked by running it, not by reading it. Where a figure appears, it was
measured.

The list is in the order I would do it, which is by what breaks a real
person's day — not by what is quickest.

**Where it stands now:** 91 test files, **all 91 passing, no failures**,
and the shared test database left exactly as it was found. No English left
on any Hindi screen, including the messages that only ever travel as JSON.
PF/ESI, a minimum wage floor, Aadhaar masked at rest and a backup you can
take yourself are all built and merged — the statutory rules and the wage
floor sit silent until you fill them in.

The zero is recent and it was not free. For many rounds the suite ran
"three failures, pre-existing, not a regression", and I reported it that
way each time. All three turned out to be tests measuring the wrong thing,
and two of them had been broken by my own earlier fixes being correct. A
gate that always shows three failures hides the fourth, and it did: one
round lost an afternoon to a failure I could not attribute because the
gate loop overwrote its own logs. Both are fixed. See *Round four* below.

**What is still yours, and I cannot do any of it from here:** the database
expiry (a running clock, and the most dangerous item in this document),
the 50% statutory cap on deductions, making the repository private, the
two passwords in its history, and the Aadhaar numbers already stored.
They are at the end, under *Still needs a decision from you*.

---

## Already fixed, in this pass

### 1. A mobile number written the way Indians write it — **was breaking sign-in**

The number is how people get in: it is what an OTP goes to and what a
worker's own login is called. It was handled by "keep the digits and
stop":

```
+91 98765 43210  ->  919876543210   ->  "No account found with this mobile number."
09876543210      ->  09876543210    ->  "No account found with this mobile number."
98765 43210      ->  9876543210     ->  found
```

Most people write their own number with +91 or a leading zero. They were
told their account did not exist. This is the single worst thing I found,
because it hits a new user on their first screen and looks like the app
not knowing them.

Also: it accepted a Dehradun landline (`0135 2345678`), a number starting
with 5 which cannot exist in India, and `1234567890`. Now: ten digits
beginning 6, 7, 8 or 9 — the whole range, 6 included, because a check
written for "starts with 9" locks out every Jio number.

Rows written in the old shape are still found, so fixing the input did not
break sign-in for the people it was meant to help.

### 2. The OTP was never sent to anybody

Six digits were generated, written to the **server log**, and the screen
said "OTP has been sent to 98xxxxxxxx. (Check server logs in demo mode)" —
true for whoever runs the server, a lie to the person holding the phone.
A second employer signing up could not get in at all.

Now sent through MSG91 or Twilio (`SMS_PROVIDER`), with `SMS_SETUP.md`
covering the **DLT registration** that Indian transactional SMS needs —
including the failure no software can detect, where an unregistered
template is accepted by the provider and dropped by the operator.

Plus three holes in the same path: the guesses were not counted (five now
spend the code), the codes came from `random` rather than `secrets`, and
the comparison returned early on the first wrong digit.

### 3. Paise in payments

Rounding only governed the monthly salary. An hourly worker at ₹118.75/hour
came out at **₹22,712.50** and a daily worker on ₹512.33 at **₹9,976.66** —
not amounts anybody hands over at a crusher gate. Now every computed figure
is rounded by the policy's own rule, in all four pay structures, while
amounts somebody **typed in** are left exactly as typed.

### 4. Hindi screens showing English

148 runs of Latin text on the Hindi screens; **19 of them already had a
Hindi translation that the template never asked for** — the whole salary
policy, every dropdown on Settings, every "Policy in force" row. Two
sentences were half-translated ("Generate payroll for नवंबर"), which reads
worse than either language.

This got to zero in a later pass — see **Hindi: finished** at the end,
which also explains why the honest before-figure is smaller than the one
this section quotes.

### 5. The live account's passwords were in a public repository

`tools/seed_uttaranchal.py` carried the admin's and the mukadam's passwords
in plain text. They come from the environment now.

**This is not fixed by that change.** Git keeps every version and the
repository is public, so those passwords are still readable in the history.
**They have to be changed in the app.** Nothing I can do from here does
that.

---

## Checked, and found correct

Worth saying, because these are the usual places an app written elsewhere
gets India wrong:

| Thing | State |
|---|---|
| Rupee grouping | `₹22,69,214` — lakh/crore, not `2,269,214` |
| Dates | `07 Aug 2026`, month names in the interface language. Never `08/07/2026`, which half the world reads as 8 July |
| Currency symbol | One `money` filter, 73 sites, no hardcoded `Rs.` |
| Aadhaar on screen | Masked to `XXXX XXXX 1234`, never on a payslip, not in any export — and since round three, only those four digits are stored at all |
| Hindi numerals | Latin digits kept, which is what Indian users expect for money |
| Night shift | 20:00–08:00 no longer counted as twelve hours late |
| Weekly off | An unmarked day is paid by default, so Sundays nobody marks cost nothing |
| Festival closures | The closure calendar covers Holi, Diwali and a plant shutdown, with or without pay |

---

## Round two: measured, then fixed

### 6. A cold start was 1,240 KB over 22 requests

Measured through a browser against a real server, counting what the
network carries. On 2G that is **254 seconds of transfer** before Render's
cold start even begins.

The icon fonts had been subsetted long ago — 147 KB down to 9.6 KB for the
111 icons this app draws. **The stylesheet never was.** It still named all
2,452 icons in 102 KB, and 2,336 of those names pointed at glyphs that had
already been removed from the font. Every first-time visitor downloaded
it.

```
all.min.css                 99.6 KB  ->  19.1 KB
fa-regular + fa-brands      375 KB in the repo  ->  deleted (never drawn)
QR scanner library          loaded in <head>    ->  loaded on demand
```

Cold start is 1,159 KB now. `tools/subset_icons.py` cuts the stylesheet as
well as the fonts, and keeps the complete originals in
`tools/fontawesome-full/` so it can be re-run after adding an icon without
narrowing a little more each time.

**Still open, and deliberately not done:** the QR library is 367 KB — a
third of what is left, and 73 seconds of 2G on its own. Modern Android
Chrome has a built-in `BarcodeDetector` that would make it unnecessary for
most phones. **This test environment does not have that API, so I cannot
verify it works**, and the scanner is a core feature — putting an untested
second camera path into it would be guessing. It needs trying on a real
Android phone.

### 7. The offline queue could sit full against a good connection

The queue drained on the `online` event and on startup. That covers the
signal returning while somebody is watching the screen, and opening the
app the next morning. It did not cover the way this app is actually used:

> mark attendance at the gate where there are no bars → pocket the phone →
> walk up to the office where there are → open the app again

The WebView was asleep for that walk, and does not reliably raise `online`
for a connection that came back while it slept. A whole shift's attendance
could wait in a phone for no reason. It now drains on `resume` and on
`visibilitychange` too.

Proven both ways: without the listener the queue stays full and three
checks fail; with it the row lands exactly once.

### 8. A debt disappeared when the man stopped coming in

The dues screen listed workers with status `active`. A labourer let go
mid-month holding three months of arrears is marked inactive — correctly —
and his debt vanished from the one screen that exists to show debts.

Everybody who has left is now walked too, and the ones who are square are
dropped. A departed worker who is still owed is labelled **"Has left ·
still owed"**, so nobody rings a man who left in August to ask why he is
not at the gate.

### 9. Two workers could be given one phone number, in silence

That number is how you ring a man, and it is the username of his own
login — so only the first of the two can ever have one, and that surfaces
much later, on a different screen.

It warns now and does **not** refuse: a family on a site shares one phone,
and blocking it would make an honest employer invent a fake number.

### What was checked here and held

An 11.8 MB photo off a phone camera is accepted and compressed in under a
second. A text file renamed `.jpg` is refused. The worker ID is generated
rather than typed, so it cannot collide. The offline queue sends exactly
once, never twice.

One rough edge worth knowing: when the session expires while the app sits
in a pocket, the next save returns Flask's own `400 Bad Request — The CSRF
token is missing` page, in English, with no way back to the login screen.
It is not wrong, but it is not an answer either. Small, and not yet fixed.

---

## Round three: the four you handed back to me

These four had been sitting in this document as *your* decisions. You said
to build what I had recommended, so I did. Each is off or silent until you
use it, and each has its own test file.

### A. PF and ESI — built, and switched off until you switch it on

The whole difficulty is that the figure attached to each one behaves in two
opposite ways, and getting them the wrong way round is a real amount of
somebody's money:

| | What the figure means | A man on ₹30,000 |
|---|---|---|
| **ESI** 0.75% / 3.25%, ₹21,000 | an **eligibility line** — above it he is out of the scheme | nothing is deducted |
| **EPF** 12% / 12%, ₹15,000 | a **cap on the base** | 12% of ₹15,000 = **₹1,800** |

Treat ESI's figure as a cap and that man loses ₹157 he does not owe. Treat
EPF's as an eligibility line and he keeps ₹1,800 he does. Both are checked
from both sides of each figure.

Nothing is hardcoded — the rates change by notification, so you type in
your own, and **every rule is off until you switch it on**. An employer who
is not registered must not have money taken off his men's wages because an
application assumed he was.

The employer's share is recorded as your cost and never deducted from the
worker. Each line is named on the payslip with its percentage, because
"Deductions ₹1,800" with no name is a figure a man cannot check, and it is
the number he will be asked about at home.

Settings → Salary → Statutory deductions. `tests/test_statutory.py`, 23
checks.

### B. Minimum wage floor — a warning, never a block

Settings → Salary → Minimum wage. Your figures, against the position names
you already use ("Helper", "Operator"), plus one for everybody. A floor set
for a position beats the general one. Blank checks nothing.

It **warns and saves anyway**, and the third reason is the real one:

1. a floor the app enforced would be a floor from the wrong year the moment
   a notification lapsed, and you would be locked out of saving a correct
   wage by a stale number;
2. apprentices, part days, piece work and a man kept on his old rate
   pending arrears are all real, and none of them are a form error;
3. refused, an employer types in a figure he does not mean in order to get
   past the screen — and then the rate on record is a lie. A warning you
   read and override leaves the truth in the database.

A monthly man is judged on the monthly figure, never the daily one. An
hourly man is judged on the hours in *your* working day (eight unless you
say otherwise — a crusher on a ten-hour shift should not be measured
against somebody else's day). Piece rate is not judged at all.

`tests/test_min_wage.py`, 29 checks.

### C. Aadhaar — only the last four digits are kept now

A full Aadhaar is not needed to pay anybody: a bank account and IFSC, or a
UPI id, is what moves the money. It was held only so you could recognise
which card a man showed you, and four digits do that.

**Your existing numbers have not been touched.** Rows already holding
twelve digits are read correctly and will be replaced with four the next
time that worker is saved. Destroying data you entered is not mine to do —
if you want the old ones cleared now, say so.

One thing worth knowing, because it is the kind of change that quietly
eats data: once the form stops showing the full number, the Aadhaar box is
**empty**. An empty box that meant "delete" would wipe a man's Aadhaar
every time you opened him to change his wage. So an empty box leaves what
is on file alone, and removing one is a checkbox you tick on purpose.

`tests/test_aadhaar.py`, 24 checks.

### D. A backup, in your own hands

Settings → Company → **Download a backup**. One zip, one spreadsheet per
kind of record, a README inside in Hindi and English. Measured on the demo
data: 20 CSVs, 15 KB.

Not in it, and verified absent: password hashes, Supabase ids,
photographs and QR images (they would turn 15 KB into tens of megabytes
over 2G), and all but the last four digits of an Aadhaar.

It is one workspace's data and only that. `users` and `accounts` sit
outside the app's automatic tenant filter on purpose — the login layer
scopes them itself — and a backup is exactly where that exception would
quietly become one employer downloading another employer's workers and
their bank accounts. Every query is scoped by hand, and the test proves
it: written the careless way, another workspace's row and another
employer's login end up in the file.

A supervisor cannot take one. He can mark attendance; he cannot walk out
with the wage book.

`tests/test_backup.py`, 32 checks.

---

## Round four: the money that two screens disagreed about

The method that found most of this: take two places in the app that report
the same fact, and check they agree. Four of the nine below came out of
that, and they were the worst four, because each one was a figure somebody
would act on.

### 10. The account said a man was owed more than his own payslip did

Every deduction that comes off a wage — PF, ESI, a late cut, an unpaid
leave cut, a delay penalty — was computed, handed to the ledger, and
thrown away. Measured on the plainest case there is, a monthly man on
₹25,000 with EPF on:

| payroll screen | | his account | |
|---|---|---|---|
| gross | ₹25,000 | earned | ₹25,000 |
| deductions | ₹1,800 | **outstanding** | **₹25,000** |
| **net payable** | **₹23,200** | | |

₹1,800 apart, every month, compounding — ₹21,600 a year on one worker, and
the account is the figure read out at the gate when somebody asks what he
is owed. The advance had to stay counted once while fixing it: ₹25,000
with EPF and a ₹5,000 peshgi reads earned 23,200, drawn 5,000, owed
18,200. `d1a8621`, tests/test_ledger_deductions.py, 19 checks.

### 11. The payslip printed a leave balance it then refused to honour

Unused leave accrues from the joining date and three screens showed the
total. Whether those days can be TAKEN is a policy question, and the
answer is no unless you switch carry-forward on. Measured, ₹23,000, two
paid leaves a month, joined January, 21 days taken in October:

    the screens said   carried 18 days, chargeable 1 day
    the payslip said   unpaid leave 19 days, deduction ₹16,815

Both numbers were on the same payslip — "Carried 18" in one column, 19
days docked a few lines below. ₹15,930 apart. No pay changed; three
screens stopped describing a policy that was not running. `0361e63`,
tests/test_leave_carry_forward.py, 24 checks, both settings.

### 12. The worker's own payslip said he was paid more than he got

The slip's figure is computed fresh; the green Paid tick comes from the
saved record; nothing on it came from what was handed over. Pay a month of
ten days at ₹600, then mark five days the mukadam missed:

    the slip said          Net Payable ₹9,000, with a ✓ Paid
    actually handed over   ₹6,000

This is the sheet he keeps and would show anybody if he were short, and it
was arguing against him. It now carries the amount handed over and says
₹3,000 is still owed. `342baee` (and `6a2f8b6` for the employer's half of
the same gap), tests/test_slip_paid_amount.py, 22 checks.

### 13. A man who left mid-month vanished from the screen that pays him

Marked inactive — which the app's own button says "keeps all records" —
and then: payroll screen for October, **not there**, while his account
said ₹9,735 owed. His last wage could not be paid through the normal flow
at all. Same shape as the dues-screen bug fixed in round two; that fix
went to one screen and not the other. `ea0ceba`,
tests/test_leaver_payroll.py, 15 checks.

### 14. Money dated in the future fell through every screen that recovers it

₹5,000 of peshgi with the year typed wrong — 2027 for 2026 — and the app
said "Payroll updates automatically." It does not:

    his account      ₹3,600 owed → ₹3,600 owed   (nothing)
    this month's net ₹3,600      → ₹3,600        (nothing deducted)

The ledger's span stops at the end of the current month, so the row was in
no month payroll could deduct it from and no month the account could show
it in. Refused on both money routes now; back-dating still works, because
writing up Tuesday's cash on Thursday is ordinary. `232473c`,
tests/test_future_money.py, 15 checks.

### 15. Deleting a worker erased money nobody could then prove

One man's confirmation dialog read "64 attendance day(s)". What was
actually at stake was ₹6,08,225 no screen would ever show again. Delete
now refuses while the account has money in it, either direction — wages
owed to him, or peshgi to recover from him — and the bulk path refuses
too, which mattered more because ticking twenty boxes has no dialog at
all. A worker entered by mistake, at ₹0, still goes. `01bb95f`,
tests/test_delete_unsettled.py, 24 checks.

### 16. ESI was charged to a man it does not cover

A wage ceiling asks about the WAGE. ESI stops above ₹21,000 a month, so a
supervisor on ₹25,000 is never an ESI employee — but the test was applied
to what the month happened to pay, and a joining month pays a part month:

    joined the 1st,  earned ₹25,000   no ESI                      right
    joined the 25th, earned ₹6,734    ESI ₹51 + employer ₹219     wrong

Inside ESI in his joining month and outside it the next, and it recurs
every time a man leaves or is away long enough. The ceiling now asks about
the contracted wage; a daily rate is converted on the same basis the month
is priced at. EPF is unchanged, because it IS charged on wages paid.
`340c454`, tests/test_statutory_cover.py, 16 checks, both directions.

### 17. Overtime was recorded, shown, and paid at nothing

`overtime_enabled` defaults to on and the rate defaults to empty, so that
is the state every new worker starts in. Two hours extra on each of 26
days at ₹600 a day:

    52 hours on the payslip, ₹0 of overtime pay, and not one word anywhere

No rate is invented — what overtime is worth here is yours to say — but
the hours are now said, on the row and in a banner. A worker whose
overtime is switched OFF raises nothing, because that is a decision you
made. `b3c1c14`, tests/test_overtime_unpriced.py, 20 checks.

### 18. A man who left kept drawing for days nobody marked

Monthly pay is the salary minus the absences that were marked. For a man
still on the roll that is fine; for one who has left, nobody will ever
mark him absent again, so the rest of the month pays itself. Ten days
worked, then gone: still ₹23,000. The days are now counted on the screen.
Pay is NOT changed, because only you know the day he stopped and the app
has no field for it — guessing from the last marked day could underpay a
man his final wage, which is the worse of the two mistakes. `5086c16`,
tests/test_left_unmarked.py, 23 checks.

### 19. A toggle in the monthly form did nothing and said nothing

"No Work, No Pay" is read in one place — the daily-wage branch — and was
offered as a working switch in the monthly section too. 21 days present, 5
absent, ₹23,000: ₹20,345 whether it was on or off. You could switch it
off, watch it save, and believe you were paying ₹2,655 you were not.
`3bb5013`, tests/test_no_work_no_pay.py, 18 checks.

### 20. A man who starts next month was on the gate list, and got paid

Hiring somebody in December to start on the 1st is ordinary, and a joining
date in the future is accepted on purpose. What was not ordinary is that
every **browser** path then treated him as staff from the day he was typed
in, while the phone refused him:

| on 7 December, hired to start 1 January | what happened |
| --- | --- |
| the gate screen | listed him |
| mark one man | marked him |
| "mark all present" | marked him |
| the phone's API | **refused him** |

The phone was right. The rule lived inside one helper whose own comment
calls it the "single enforcement point ... so every caller inherits" — and
the two screens that actually mark attendance did not call it. The browser
and the phone disagreed about the same man on the same day.

Then the money. A daily man at ₹600, seven December days marked before a
1 January start:

| | |
| --- | --- |
| December payroll screen | gross **₹4,200**, net **₹4,200** |
| his own account | **₹0**, and no months at all |
| the dues screen | does not list him |

₹4,200 payable on the screen you pay from, invisible on both screens that
say what is owed — because a statement runs from the joining month onward
and December is before it. The same unreconcilable shape as money dated in
the future (#2 above), reached from the attendance side instead.

Fixed in two places, because neither covers the other. The gate screen and
both marking paths now apply the joining-date rule, so the day cannot be
recorded. And pay now drops any day before the joining date, so a day that
is **already** recorded cannot be paid — needed separately, because a
joining date can be edited to a later date after days were marked, and
nobody goes back to delete those rows. No existing figure moved: there
were zero such rows in the database when this was fixed.

This one sits right beside something recorded earlier as holding — "a
worker who joins AND leaves inside one month comes out right, with the
join date correctly capping the month". Both are true. The joining date
was capping the **period** a month is worked out over; it was not filtering
the **attendance rows** handed to the calculation. A check that holds can
sit one line away from one that does not.

`tests/test_prejoin_attendance.py`, 21 checks. Each one has a negative twin
on a worker who has joined, because a filter that excluded everybody would
have passed every positive check — and when that break was tried, the
twins were the only checks that caught it.

### 21. The attendance screen walked past today, with the money box

The date picker on the attendance screen stops at today — it is written
into the markup. The **"next day" arrow beside it was stopped by nothing**,
and the screen itself did not clamp either, so one tap landed on tomorrow
and a few more on next February.

Almost nothing works on a future day: attendance is refused there by six
separate guards. What still worked was the one thing that should not have —
the day panel's money box, which had no date guard at all, while **both**
money screens in the browser had one.

The same ₹5,000 advance, dated 10 February, entered from a 7 December
screen:

| | |
| --- | --- |
| the money screen in the browser | refused, nothing written |
| the day panel on the attendance screen | **saved it**, and replied "Advance Salary of ₹5,000.00 added" |

And then, on that worker: ₹10,000 of advances on his record, ₹5,000 showing
as drawn on his account, ₹5,000 deducted by this month's payroll — and not
a trace anywhere of the February one, because an account runs only to the
end of the current month. Money handed over, written down, and counted by
nothing. The identical hole to #2, closed there in the browser and still
open on the phone's side of the same app.

The money box now refuses a future date in the same words the browser uses,
so the one Hindi sentence already written covers all three places. The
attendance screen clamps a future date to today. **The arrow is left where
it is and past dates are untouched** — correcting last week's attendance is
an ordinary day's work, and a planned shutdown is still entered on the
closures screen, which takes a future date on purpose.

`tests/test_future_day_panel.py`, 21 checks, each with a past-date twin.
Teeth proved on four breaks; the two over-strict ones — a clamp that pins
every date to today, a guard that refuses every date — were caught only by
those twins.

### 22. One date box with no cap, and two ways a date ahead went wrong

The worker profile's "record a change" form has a single effective-date
box with no cap on it, and one dropdown offering **Salary change beside
Bonus**. A date ahead is wrong in two unrelated ways there, so it now gets
two different refusals.

**Money.** Bonus, incentive, refreshment and extra payment each write a
payment dated then, and an account runs only to the end of the current
month. On a monthly man at ₹23,000 with two open months behind him:

| | account says earned | this month's payroll |
| --- | --- | --- |
| nothing done | ₹46,000 | ₹23,000 |
| ₹5,000 bonus dated **today** | ₹51,000 | ₹28,000 |
| ₹5,000 bonus dated **15 February** | ₹46,000 | ₹23,000 |

The middle row is the control, and it is what proves it: the bonus works,
the date breaks it. All four kinds went in — ₹20,000 — counted by nothing.
This is the **third** place in the app with this same hole, after the two
money screens (#2) and the attendance day panel (#21). The refusal reuses
their sentence, so Hindi needed nothing new.

**A rate.** The opposite failure. The effective date was written into the
log and then ignored, and the new rate was applied at once. The same man,
raised to ₹26,000 "effective 15 February":

| | before | after |
| --- | --- | --- |
| his salary | ₹23,000 | **₹26,000 immediately** |
| **this** month's payroll | ₹23,000 | **₹26,000** |
| account earned, three open months | ₹46,000 | **₹52,000** |

A raise promised for February raised December, November and October — two
of them already closed in the employer's mind. Promotion does the same
thing whenever a salary is typed into it, so it is covered too; a
promotion carrying no salary is a record of a designation and is left
alone, dated ahead or not.

**What is still open, and it is your decision.** Honouring the date
properly needs a history of rates, so that pay can ask *what was he on in
October*. That changes how every month is computed and is not mine to
decide. The same gap means a **backdated** raise still re-rates every open
month — right for the months after it started, wrong for the ones before.
Refusing the future case is the honest half: a control that silently pays
three months at next year's rate is worse than one that says come back on
the day it starts.

`tests/test_future_effective_date.py`, 19 checks. Teeth proved on six
breaks, including each half of the guard on its own and the forgotten
promotion branch.

### 23. Payroll for a month that had not happened, generated and paid

A monthly man's pay is his salary minus the absences somebody marked. In a
month nobody has marked, that is the **whole salary** — right for a month
in progress, fiction for a month that has not begun.

The year dropdown on the payroll screen runs to next year, so in December
it offers 2027, and after December the next click is January. On 7 December
2026, that screen for **January 2027**:

| | |
| --- | --- |
| every monthly worker | his full salary — this one ₹23,000 |
| the roster's net total | **₹1,24,000** |
| pressing Generate payroll | wrote a row for all eleven, and said nothing |
| marking that row paid | worked — ₹23,000 recorded as settled |
| his own account | never saw a rupee of it |

A month nobody had worked a day of, frozen and settled, and invisible to
the statement because a statement stops at the end of the current month.
June 2027 behaved the same, and so would any month up to 2099 — the only
limits were month 1–12 and year 2020–2099.

**₹1,24,000 is the largest figure this trial has measured.** And the
"nobody marked this month" banner was showing the whole time, which for a
past month means *go and mark it* and for a future month is the wrong
prompt entirely.

The rule now has a name and is asked in all three places that needed it:
the screen lands on the current month instead; Generate payroll refuses,
which is the half that guards the money, because a saved row can be marked
paid; and the bulk version refuses too, since selecting a few workers
wrote the same rows. **The current month is still allowed and must be** —
wages are worked out before a month ends.

Naming it was the point rather than a tidiness: the previous bug of this
kind (#20) happened because the rule sat inside one helper, whose own note
called it the single place the rule was enforced, while the screens that
mattered never asked it.

`tests/test_future_month_payroll.py`, 24 checks, each with a current-month
or past-month twin. Teeth proved on six breaks across both files,
including the careless version that forgets the year and compares only the
month number.

### Selling this to other businesses: the isolation now has a guard

Not a bug — a question nobody had asked, and the one that matters most once
the app is sold to more than one business: **can one customer read another
customer's wage register?** Eighty-eight test files, and not one of them
tried.

The isolation is enforced by the application, not by the database. The app
connects to Postgres as the table owner, which bypasses Supabase Row Level
Security, so a single filter inside the app is all that stands between two
customers.

So it was attacked. A worker was created under the second account with a
₹31,000 salary and a ₹7,777 advance on him, and then, logged in as the
first account's owner, 39 ways were tried to reach or change him:

| | |
| --- | --- |
| nine screens that take a worker's id | all refused, no name and no figure |
| four listing screens | he appears on none |
| four export files an employer downloads | he is in none |
| eight attempts to change him | name, salary, status, money and attendance all untouched |

**No leak on any path tried.** Each blocking check has a twin on the first
account's own worker, so a test that simply refused everything could not
pass.

One thing worth knowing came out of proving the test could actually fail.
There are **two** layers of this protection, and when either one was
weakened on its own, nothing noticed — the other covered it. That is how a
safety layer rots unseen. The test now measures each layer separately, and
four of five deliberate breaks are caught. The fifth cannot be seen from
any screen, and that is written into the test rather than left looking like
a pass.

`tests/test_tenant_isolation.py`, 39 checks.

### Play Store: the privacy policy, and the field it caught

Google will not publish an app without a privacy policy at a URL anybody
can open, and its Data Safety form is a sworn declaration that apps get
removed for answering wrongly. Neither existed, so both were written — the
policy from the code, not from memory.

The policy is served by the app itself at **`https://<your-domain>/privacy`**,
in English and Hindi, with no login. It exists the moment your server does,
and it cannot drift out of step with a copy pasted somewhere else.

`docs/PLAY_STORE_DATA_SAFETY.md` answers every question on the form with
the evidence beside it, including the two that are easy to get wrong:
nothing is "shared" in Google's sense (Supabase holds data on your behalf,
and the policy says so), and nothing is processed ephemerally.

What the code actually holds, which is what the form had to be answered
from:

| | |
| --- | --- |
| Aadhaar | **last four digits only** |
| **PAN** | **stored and displayed in full** |
| bank account, IFSC, UPI | in full — declared as financial information |
| photographs | of workers and of staff |
| location (GPS) | **none at all**, and switched off in the app |
| microphone | off |
| analytics, advertising, crash reporting | **none whatsoever** |

**And writing it caught something.** Listing every column to build those
answers turned up `pan_number` — a fully working, validated field, stored
and shown in full — which the first draft of the policy did not mention.
Answering the form from memory would have meant a false declaration to
Google, which is a reason apps are taken down.

So the policy is now tied to the code: every column on a worker or a user
must be either declared in the policy, in **both** languages, or recorded
as not personal. Add a field for a driving licence tomorrow and the test
suite stops and names it. Three further checks tie the page's claims to the
code rather than to themselves — that location is off, that the microphone
is off, and that Aadhaar really is truncated.

**Three things are still yours to fill in:** the company name, a contact
email and an address. The test prints them on every run until they are
done. The email has to be one somebody reads — Google expects a deletion
request to be acted on, and if you would rather not handle email, an
in-app "delete my account" button has to be built instead.

`tests/test_privacy_policy.py`. Five deliberate breaks, all five caught —
two of them only after the test's own weaknesses were found and fixed.

### 24. One wage, handed over once, recorded two ways, counted twice

There are two ways in this app to say a month's wage was paid, and they did
not know about each other: a **wage payment** on the transactions screen,
and the **Paid tick** on the payroll screen. The worker's account added
both.

On ₹23,000 a month, in either order:

| | |
| --- | --- |
| a ₹23,000 wage payment recorded | paid ₹23,000, square ✓ |
| then the month ticked Paid | **paid ₹46,000 — the man ₹23,000 in credit** |

And worse on a part payment, which is the case an employer actually meets:

| | |
| --- | --- |
| ₹10,000 of ₹23,000 handed over | paid ₹10,000, ₹13,000 still owed ✓ |
| the payroll row still read | **"pending", paid ₹0** |
| so he ticks the month Paid | **paid ₹33,000 — ₹10,000 in credit** |

**The app itself invited the mistake.** After ₹10,000 had been handed over
the row still read "pending", so of course the tick gets pressed — and
nothing warned him; the message said only "marked as Paid". That ₹10,000 of
phantom credit is money an employer would hold back from next month's wage.

Fixed in two different ways on purpose:

- **The tick now tops up instead of adding.** It subtracts whatever is
  already on record for that month and says so. Arithmetic is the right
  answer here, because the tick means "this month is settled", which is a
  claim about a total.
- **The other order warns, and the arithmetic is left alone.** A second
  payment against a paid month can be genuine — an arrear, a correction —
  and refusing real money entry is the worse mistake. The warning names the
  remedy: untick the month instead. It replaced a note that said "the
  amount is recorded in their account", which was reassuring and wrong in
  exactly this case.

An **advance** against a paid month is a different thing and keeps its own
message: that is money taken, not the same wage recorded twice.

**What is still yours to decide.** In the reverse order, ignoring the
warning still produces the wrong figure, and the payroll row still reads
"pending" when a transaction has part-paid the month. Making the double
count *impossible* means choosing which of the two records is the single
truth — and that changes what the app says people are owed on data you
already have. That is a decision, not a cleanup.

**And the first fix was only half of it.** Stopping the account from
counting twice left the screen lying in the other direction: pay ₹23,000,
record it, tick the month, and the account read ₹0 outstanding — correctly
— while the payroll screen still read **Pending, ₹23,000 still owed**. One
disagreement traded for another.

The deeper fault was older than that fix and is why the bug existed at
all: **the payroll row only ever looked at the Paid tick.** A month paid in
full on the account read "pending", so ticking it was the obvious next
press. The row now counts both:

| | badge | paid | still owed |
| --- | --- | --- | --- |
| a fresh month | pending | ₹0 | ₹23,000 |
| paid in full on the account | **paid** | ₹23,000 | **₹0** |
| part paid on the account | **partial** | ₹10,000 | ₹13,000 |
| ticked, nothing on the account | paid | ₹23,000 | ₹0 |
| an **advance** on the account | pending | ₹0 | ₹22,500 |

The badge has one rule now, asked from two places, because a badge with two
rules is the shape of this whole bug. And **"Mark Pending" no longer
appears** on a month settled on the account: it could not un-pay it, the
money really was handed over, and pressing it did nothing — which reads as
a broken button. The row says "Paid on their account" instead.

**One thing is now knowingly inconsistent, and it is the decision above.**
The badge counts payments on the account; *generating payroll* still does
not, so a month paid only on the account can be regenerated even though it
reads Paid. That is better than before — when the badge was wrong too —
but it is only resolved by choosing which record is the single truth.

**And then the screen fix broke the worker's own payslip.** I had just
written down the rule "measure the other side after the change" and then
shipped without measuring the third side. On the same month — ₹23,000 paid
as a recorded payment, then ticked — the screen read correctly and **the
slip said:**

> "₹0 was handed over for this month. ₹23,000 is still owed, because the
> attendance changed after payment."

False, and the reason invented: the attendance had not changed. That is the
sheet a worker is shown and read out, so it is the worst of the three
places to be wrong — and it was my doing, because before the screen fix the
tick held the whole figure and the slip was right. The slip now counts both
records, like the screen.

The warning that sentence belongs to still works, and that is checked: a
daily man paid for ten days is told nothing about a shortfall, and five more
days marked afterwards tells him, naming ₹6,000 as handed over.

Two further pairs were checked rather than assumed, and are sound: all
three payslip routes share one context, so the employer's copy and the
worker's own cannot disagree; and the CSV and xlsx exports share the
screen's builder, so they already had the fix.

**Then I backed the whole fix out, because it rewrote paid history.** The
test suite stopped it — 90 of 91 — and chasing that failure found something
worse than the bug.

The stored "paid" figure is not only the tick's. It is what the app reads to
decide whether a month is **frozen**, and freezing is what stops a month
that has been paid from being rewritten later. Subtracting the account's
payment from it left such a month unfrozen. Measured — ₹600 a day, ten days
paid at ₹6,000, five more days marked afterwards, payroll regenerated:

| | frozen? | the saved figure |
| --- | --- | --- |
| settled by the tick alone | yes | held at ₹6,000 |
| settled with a payment on the account | **no** | **₹6,000 became ₹9,000** |

Rewriting what a man was paid is worse than a wrong total on a screen. So
the arithmetic is back as it was, and **the double count is now said out
loud on every path that can cause it** — the tick, the part-payment box,
bulk mark-paid, and recording a payment against a month already ticked —
each naming the remedy. The payslip went back to printing what you
**declared** was handed over, which is what the man received; the combined
figure would have printed ₹46,000 on a ₹23,000 wage.

Two things were kept, because they are right on their own and they remove
the *invitation* to the mistake: the payroll screen counts payments on the
account, so a month paid there no longer reads "Pending, ₹23,000 still
owed"; and the part-payment box is pre-filled with the tick's own figure,
so opening it and pressing save changes nothing.

**The decision, with the shape of the fix.** Counting it once belongs in one
place — the account — taking the *larger* of the two records for a month
rather than their sum, because the tick claims a total and the payments are
evidence of part of it. One question is open even then: under the
oldest-first setting a payment can be carried back to an older debt, so
"the payments for this month" has no fixed meaning. Answering that changes
what the app says people are owed on records you already have. It is yours.

`tests/test_double_settlement.py`, 44 checks, rewritten to the honest
state: the warnings on every path, the freezing guard in both directions,
and the double-count figures asserted on purpose, so that fixing the
semantics makes this file fail and be read.

Two probes along the way looked for a subject instead of a claim and proved
nothing — a bare `23,000`, which the gross and net carry too, and a query
widened to every kind of transaction with no worker who had both a payroll
row and an advance. Both fixed. And `test_payment_flow`, the test that
caught all this, needed no change in the end: its expectations were right
and my arithmetic was wrong.

### Also fixed since this document was last brought up to date

Written short because each one is small, and the commit carries the detail:

* **A paid month went on showing a figure it was no longer worth.** Marking
  a month paid freezes it, correctly — but attendance gets corrected after
  the money is handed over, and the screen said nothing. Ten days paid at
  ₹6,000, five missed days marked afterwards: the row still read ₹6,000
  under a green Paid tick while his account read ₹3,000 owed. Both figures
  were right; only the silence was wrong. Now the row says it, in rupees,
  in both directions. `6a2f8b6`, tests/test_frozen_month_drift.py.
* **The payslip told a worker he was paid more than he got.** `342baee`,
  tests/test_slip_paid_amount.py.
* **A regression of my own, and an untranslated notification title.** The
  fix that translated bulk messages had started writing Hindi into *stored*
  notification titles, where the display translator can never reach them —
  so they were wrong permanently. Stored prose stays English and is
  translated on the way to the screen. `4578cc3`,
  tests/test_notification_title.py.
* **A settled worker's delete destroyed a register the law asks you to
  keep.** The Minimum Wages (Central) Rules want wage and attendance
  registers kept three years after the last entry. Delete now says what it
  will erase, and says that inactive keeps everything. `a81689a`,
  tests/test_wage_register.py.
* **A very long Hindi name on a phone screen**, locked in so it cannot
  regress. Not a bug — a measurement that now has a test. `bc7abde`,
  tests/test_long_names.py.

### Hindi, the half that could not be seen

Every bulk action — tick boxes, press delete, mark paid — answered in
English on a Hindi screen. All 32 messages. The plumbing was there all
along; the translation table had no entry for any of them, so the hook
looked each one up, found nothing, and correctly passed the English
through. The sweep in `tools/ux` could not see them because it reads
rendered HTML and these only ever travel as JSON. One of them already had
a Hindi translation written that had never once fired, and that is what
gave it away. Four more were found by scanning every `jsonify()` in
routes.py, among them the whole password-reset flow. `c26e856`.

### What was checked here and held

Said plainly so nobody looks twice: the CSV and xlsx exports cannot
disagree with the payroll screen (same code builds both); `/me` and
`/me/payslip` cannot disagree with each other (same context); the
dashboard carries no money at all; February and leap years are handled
properly; future-dated **attendance** was already refused in six places;
and a worker who joins AND leaves inside one month comes out right —
joined the 10th, worked eleven days, ₹9,735 monthly or ₹6,600 daily, with
both accounts agreeing and the join date correctly capping the month.

---

## Round four's own lesson: the gate

For many rounds this document could have said "three tests fail, they are
pre-existing". It would have been true and useless. They were:

* **test_departed_dues** compared the after-rows-minus-leavers against a
  before-list that included everybody. Those are the same set only while
  no departed worker is owed anything — and the fixture has one, owed
  ₹1,08,000, who is on that screen *because of* the fix the test exists to
  protect.
* **test_whole_rupees** had a daily case made vacuous by the borrowed
  worker's twelve-hour shift: 24 × ₹512.33 × 515/720 = ₹8,794.9983, whole
  inside the file's own tolerance. It had been proving nothing.
* **test_dues_queries** compared a per-worker query count against a month
  span. The real protection — a query budget — passed throughout at 40
  against 70.

All three fixed in `79c41a1`, and the bounds re-proved by breaking the
code they guard. The gate is zero now, so a failure in it means something.

---

---

## Still needs a decision from you

### The database will expire — and the clock has been running a month

Render's free Postgres is deleted 30 days after creation, plus a 14-day
grace period, **with no backup of any kind**. That is not a risk, it is a
schedule. More than a month has passed since this was first written down,
and I cannot see your Render account to tell you how much of the grace
period is left.

Everything else in this document — twenty-four fixed bugs, 91 passing tests —
is worth exactly nothing the day that database is deleted. The roster, the
attendance, the accounts, the arrears: all of it.

Two things, both about five minutes:

1. **Press Settings → backup** and keep the ZIP somewhere that is not
   Render. It is built, it works, it writes 20 CSVs — the roster,
   attendance, payroll, transactions, the lot.
2. **Check `DATABASE_URL` and the plan on Render**, and when that database
   was created.

Where this is hosted is your call. Taking the backup is not really a call
at all.

### The 50% legal cap on deductions

There is no cap on what deductions can take. Measured: a daily man at ₹600
with ten days worked and a late-policy rule of ₹10 a minute, where each day
was logged as arriving ten hours late — which one bad scan, or a night
shift with no shift time set, will do:

    gross ₹6,000   late deduction ₹60,000   net −₹54,000

The payslip tells the worker he owes his employer ₹54,000.

**Section 7(3) of the Payment of Wages Act** caps total deductions at 50%
of wages (75% where co-operative society dues are involved). Applying that
cap changes what people are actually paid, in both directions, so I am not
doing it on my own judgement. Say the word and it goes in with a test.

### The Aadhaar numbers already in the database

New saves keep only the last four digits. The rows that were stored before
that change still hold whatever was entered. Rewriting existing rows
destroys data, so it waits for you to ask.

### The repository is public, and the old passwords are in its history

Two things I have flagged before and cannot do for you:

* **Make the repository private.** It is public today.
* **Change the passwords for Javed and imran.** They were committed once.
  Removing them from the current files, which is done, does not remove
  them from git history — and a child's photograph is in there too.

Rotating a password takes a minute and makes the leaked one worthless.
Until then it is a live credential sitting in a public place.

### The QR scanner's fallback — I recommend against it

There is a faster camera API (`BarcodeDetector`) some phones have. I am
**not** changing the scanner to use it, because there is no such API in
this environment to test against, and the scanner is how attendance gets
marked at the gate. An untested change to a core path is worse than a
slightly slower one that works.

---

## Watching, not yet acted on

* **Slow first load.** Render's free instance sleeps after 15 minutes and
  takes about a minute to wake, which is most of what you feel as
  slowness. Nothing in the code will fix that; a paid instance or a Mumbai
  VPS will.
* **Notifications written before they were reworked.** Six rows in the demo
  database are in the old shape. They now read correctly in Hindi, by
  pattern, because your live database may hold the same ones — but they are
  stale rows, not something the app writes any more.

---

## Hindi: finished, and the measuring tool was lying first

Measured with `tools/ux/hindi_gaps.py`, which renders every screen in
Hindi and reports runs of Latin text. The same tool against the old code
and the new:

| | English runs on Hindi screens |
|---|---|
| Before | **65** across 13 screens |
| After | **0** |

It first reported 92. Twenty-seven of those were the tool's own false
positives — it read the arrow entity `&rarr;` as the word "rarr", did not
know PNG, ESI and EPF were acronyms that stay, and did not treat staff
names, site addresses or email addresses as data the way it already
treated worker names. Fixing those is honest measurement, not translation,
which is why the before-figure here is 65 and not 92.

What was genuinely in English: keywords the app had written itself and
printed raw (`permanent`, `active`, `daily`, `pending`, `not marked`) in
the middle of Hindi on the worker list and profile; composites where the
English is glued to a figure in the markup (`₹800/day`, `20 min`,
`36 day(s) delayed`, `Gross ₹1,33,000`); four paragraphs never wrapped for
translation at all; and one label that *could never* have been translated,
because it is assembled in the template — so the dictionary entry somebody
wrote for it was dead the day it was written.

Two real bugs surfaced on the way:

* a worker called **Augustine** appeared as "अगस्तine" — his own name,
  half rewritten, on the screen his employer reads out to him. The month
  swapper was matching substrings instead of whole words.
* the one word that says what actually happened — present, absent, late —
  came through in English inside otherwise-Hindi notifications, because a
  pattern can reorder a sentence but cannot look a captured group up in
  the dictionary.
