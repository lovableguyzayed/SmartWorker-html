# Google Play Data Safety: the answers, and the evidence for each

Google's Data Safety form is a sworn declaration. Getting it wrong is one of
the common reasons an app is removed, and "I did not know the app collected
that" is not a defence. So every answer below was taken from the code, and
the evidence is named beside it. Where the code changes, this file and
`templates/privacy.html` have to change with it —
`tests/test_privacy_policy.py` fails if a new personal-data column appears
in `Worker` or `User` and is not accounted for.

**Privacy policy URL to give Google:** `https://<your-domain>/privacy`
(served by the app itself — route `privacy` in `routes.py`).

**Before you submit:** three placeholders in the policy page are still
unfilled — `[COMPANY NAME]`, `[CONTACT EMAIL]`, `[ADDRESS]`. The test prints
them as a NOTICE on every run until they are filled.

---

## 1. Does your app collect or share any of the required user data types?

**Yes.** The app stores data an employer enters about themselves and about
their workers.

A note on the wording Google uses: *collected* means it leaves the device
and reaches a server. All of the below is collected in that sense, because
the app is a window onto a server — `www/index.html` loads the site
(`APP_URL`), so everything typed in is sent to the server by definition.
Nothing is processed "on device only".

---

## 2. Data types — what to tick

### Personal info

| Google's data type | Tick | Why, and where it is in the code |
|---|---|---|
| Name | ✅ | `Worker.full_name`, `User.full_name`, `User.username` |
| Email address | ✅ | `Worker.email`, `User.email` |
| Phone number | ✅ | `Worker.phone`, `User.phone` — also used for OTP sign-in (`sms.py`) |
| Address | ✅ | `Worker.address` |
| **Government ID** | ✅ | `Worker.aadhaar_number` (**last 4 digits only** — `routes.py`: `worker.aadhaar_number = raw[-4:]`) and `Worker.pan_number` (**stored and displayed in full**) |
| Other info | ✅ | `Worker.position`, `department`, `join_date`, `worker_id` (employee number) |
| Race / ethnicity, political, religious, sexual orientation | ❌ | no such field exists |

### Financial info

| Google's data type | Tick | Why |
|---|---|---|
| **Other financial info** | ✅ | `Worker.bank_account_name`, `bank_account_number`, `bank_ifsc`, `upi_id` — entered so wages can be paid. Also wage figures: rates, salary, advances, old balance (`Worker.opening_balance`), deductions, monthly payroll |
| Payment info (card etc.) | ❌ | the app takes no payments and stores no card |
| Purchase history | ❌ | none |
| Credit score | ❌ | none |

### Photos and videos

| | Tick | Why |
|---|---|---|
| **Photos** | ✅ | `Worker.profile_image`, `User.profile_image`. Camera is used for this and for reading QR codes at the gate |
| Videos | ❌ | none |

### Location

| | Tick | Why |
|---|---|---|
| Approximate location | ❌ | **none** |
| Precise location | ❌ | **none** |

This is worth being confident about, because many apps get it wrong through
a library they did not write. Here it is switched off deliberately:
`app.py` sends `Permissions-Policy: ... geolocation=() ...`, and a search of
the whole project for `geolocation`, `latitude`, `longitude`, `gps` and
`coords` finds that header and nothing else.

### Audio

| | Tick | Why |
|---|---|---|
| Voice, sound recordings, music files | ❌ | **none** — `microphone=()` in the same header |

### App activity / App info and performance / Device or other IDs

| | Tick | Why |
|---|---|---|
| App interactions | ❌ | no analytics library of any kind is installed |
| In-app search history | ❌ | not stored |
| Crash logs / diagnostics | ❌ | no crash-reporting SDK |
| Device or other IDs | ❌ | none collected |

Evidence: the only Cordova plugins in `config.xml` are
`cordova-plugin-network-information`, `cordova-plugin-file`,
`cordova-plugin-file-opener2` and the project's own
`smartworker-remote-bridge`. There is no analytics, advertising,
attribution or crash-reporting SDK. If one is ever added, these answers
must change.

### Contacts, Calendar, Messages, Files, Health, Web browsing

All ❌. The app reads no contacts, no call log, no SMS, no calendar, no
health data and no browsing history. File access exists only to save the
exports and PDFs the employer asks for.

---

## 3. For each type collected, Google asks three things

Same answers for every type above:

**Is this data collected, shared, or both?**
**Collected — not shared.** "Shared" in Google's sense means passed to
another company for their own use. That does not happen. Data is held on
the publisher's own server, and **Supabase** stores the photographs and
runs the sign-in service *on the publisher's behalf* — which Google counts
as a service provider, not sharing. Say so in the policy (it is said) and
do not tick "shared".

**Is this data processed ephemerally?**
**No.** It is stored — that is the purpose of the app.

**Is data collection required or optional?**
Mixed, and answer per type honestly:

- **Required:** name, phone number (sign-in is by phone and OTP), and the
  worker fields the add-worker form will not save without — name, phone,
  position, department, joining date.
- **Optional:** email, address, photograph, bank details, UPI, Aadhaar last
  four, PAN. A worker can be created and paid without any of these.

**Why is this data collected?** Tick **App functionality** and
**Account management**. Do **not** tick Advertising, Marketing,
Analytics, Personalisation or Fraud prevention — none of those happen.

---

## 4. Data security and deletion

**Is data encrypted in transit?** **Yes** — the app loads the site over
HTTPS only, and `www/index.html` pins its Content-Security-Policy to
`https://` origins.

**Do you provide a way for users to request data deletion?** **Yes**, and
you must be able to honour it:

- the employer can export everything as a ZIP from *Settings → Backup*;
- an employer may permanently delete a worker's record from inside the app,
  and the app states how many attendance days, payroll months and money
  entries will be destroyed before it does;
- the owner can delete the whole account in the app: *Profile → Delete this
  account for good*. It takes effect at once and removes every row, picture
  and login of that business;
- the web address Play Console asks for is `/privacy#delete-account`. The
  email on that page is for somebody who cannot open the app, so it still
  **has to be read**.

**Data retention:** data is kept until the employer deletes it. Keeping wage
and attendance registers for three years is the employer's own duty, so the
deletion screen says so and offers the backup first.

---

## 5. Two things to settle before you submit

1. **The repository is public and its history holds real passwords.** This
   is not part of the form, but it is part of launching. Anybody can read
   the code and old credentials today.
2. **Aadhaar rows that predate the masking.** New saves keep only the last
   four digits. If your live database still holds full twelve-digit numbers
   entered before that change, the policy on the page is not true of those
   rows. The fix is to truncate them — one decision, and it is yours.
   (Checked on the test database here: zero Aadhaar, bank and UPI rows, so
   nothing to clean *in this copy*. Your live database may differ.)

---

## 6. If the app changes

`tests/test_privacy_policy.py` holds two lists covering every column on
`Worker` and `User`: `DECLARED` (personal data, with the phrase that must
appear in both language versions of the policy) and `NOT_PERSONAL` (rates,
flags, times, ids). A new column in neither list fails the suite by name.

That check earned itself on the day it was written: enumerating the columns
turned up `pan_number` — a working, validated field, stored and displayed in
full — which the first draft of the policy did not mention at all.
