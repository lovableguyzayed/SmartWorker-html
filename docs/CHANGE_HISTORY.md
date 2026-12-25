# SmartWorker — बदलावों का पूरा रिकॉर्ड

यह फ़ाइल इसलिए है कि **ऐप में अब तक जो कुछ बदला, वह सब एक जगह लिखा रहे** — चाहे वह किसी भी
खाते से, किसी भी branch से आया हो। आगे का काम एक ही खाते से होगा, इसलिए यहीं से जुड़ता रहेगा।

मापा गया: 15 दिसंबर 2026. सारे आँकड़े `git` और GitHub से सीधे लिए गए हैं, अंदाज़े से नहीं।

---

## अभी की हालत

| | |
|---|---|
| `main` | `8fc0d6b` |
| काम वाली branch `claude/worker-management-app-e8mkqg` | `8fc0d6b` — वही जगह |
| `main` पर कुल commits | **205** |
| पहला commit | 8 जुलाई 2026 |
| आख़िरी commit | 7 दिसंबर 2026 |
| कुल Pull Requests | **25 — पच्चीसों merge हो चुके** |
| खुले (बिना merge वाले) PR | **शून्य** |
| टेस्ट | 91 फ़ाइलें, सब पास |

commits किसने किए:

| | commits |
|---|---|
| Claude | 191 |
| lovableguyzayed (आप) | 14 |

---

## किस खाते / किस branch से क्या आया

रिपॉज़िटरी में चार branches हैं। **दोनों पुरानी branches का काम `main` में समा चुका है** —
कुछ भी बाहर नहीं छूटा।

| branch | आख़िरी commit | हाल |
|---|---|---|
| `main` | `8fc0d6b` · 7 दिस. 2026 | सबका संगम |
| `claude/worker-management-app-e8mkqg` | `8fc0d6b` · 7 दिस. 2026 | **अभी का काम यहीं होता है** |
| `claude/keen-curie-wr54kr` | `612888e` · 11 नव. 2026 | ✅ `main` में पूरा — `main` से 0 आगे, 46 पीछे |
| `codex/check-clouded-latest-commit-status` | `ca58145` · 7 जुल. 2026 | ✅ सामग्री `main` में मौजूद (नीचे देखें) |

### `claude/keen-curie-wr54kr` — दूसरे खाते वाला काम

10–11 नवंबर 2026. तीन PR, तीनों merge:

- **#23** (10 नव.) — App audit: sign-in security, Android app fixes, approved redesign, PDF corrections
- **#24** (11 नव.) — Attendance header fix, half-day closing, and audit round 2 fixes
- **#25** (11 नव.) — Handover: the app's PDFs and every screen before and after

जाँच: `git merge-base --is-ancestor 612888e origin/main` → **हाँ**, यानी इस branch का आख़िरी
commit `main` का ही हिस्सा है।

### `codex/check-clouded-latest-commit-status` — पुराना इतिहास

7 जुलाई 2026, आपके अपने नाम से। यह `main` से **अलग जड़** (`10a9f24`) से निकली है, इसलिए git
इन दोनों के बीच कोई साझा पूर्वज नहीं पाता ("no merge base")। इसका आख़िरी commit
"Disable accidental text selection" चार फ़ाइलें बदलता था; चारों `main` में जाँची गईं:

| बदलाव | `main` में |
|---|---|
| `static/css/custom.css` में `user-select: none` | ✅ लाइन 46–48, 52–54 |
| `templates/base.html` का viewport meta | ✅ लाइन 9, हूबहू |
| `render.yaml` | ✅ मौजूद |
| `SUPABASE_SETUP.md` | ✅ मौजूद |

### फ़ाइल-दर-फ़ाइल जाँच (15 दिसंबर 2026)

इतिहास से नहीं, **ऐप की असली फ़ाइलों से** जाँचा गया।

**दूसरे खाते की 11 चीज़ें — ग्यारहों मिलीं:** मोबाइल-नंबर वाली सुरक्षा · SMS बिना sign-up ·
Android API 36 · cordova-android 15 · remote-bridge plugin का `package.json` · WhatsApp पर
payslip · आधे दिन वाला closure · payslip/ID-card PDF · Android में Save as PDF · लंबे नाम का
wrap · भारतीय तारीख़ का क्रम।

**पुराने खाते की 8 चीज़ें — आठों मिलीं:** `user-select: none` · viewport meta ·
`render.yaml` · `SUPABASE_SETUP.md` · Supabase Storage में फ़ोटो · RLS अपने-आप ·
SPA navigation · bottom-nav के पीछे content न छुपना।

**`codex/…` की हर फ़ाइल गिनी गई — कुल 98:**

| | |
|---|---|
| `main` में मौजूद | **84** |
| `main` में नहीं | **14** — चौदहों जान-बूझकर हटाई गईं |

| क्या | कितनी | किस commit ने, क्यों |
|---|---|---|
| `cookies.txt`, पुराना `instance/smartworker.db`, `zipFile.zip` | 3 | `1e2941e` — login cookies, पुराना डेटाबेस और demo पासवर्ड सार्वजनिक repo से निकाले गए (`instance/` अब `.gitignore` में) |
| मज़दूरों की अपलोड तस्वीरें | 6 | `7a500e6` — तस्वीरें repo से हटाई गईं (एक बच्चे की भी) |
| FontAwesome के `fa-brands` / `fa-regular` (ttf + woff2) | 4 | `1ece84e` — 107 आइकन के लिए 2,400 glyph भेजे जा रहे थे; अब सिर्फ़ `fa-solid-900` (~32 KB) |
| `templates/edit_daily_worker.html` (445 लाइन) | 1 | `c621173` (19 अग.) — `edit_worker.html` में मिला दी गई |

आख़िरी वाली अलग से जाँची: `edit_worker.html` 780 लाइन की है और **दिहाड़ी, महीना, घंटा —
तीनों** सँभालती है (pay type लाइन 234–236, दिहाड़ी rate लाइन 246, daily policy लाइन 408)।
`edit_daily_worker` का कोई reference कहीं नहीं बचा। काम खोया नहीं, एक स्क्रीन में आ गया।

### `main` की तीन जड़ें

`main` पर तीन root commits हैं, यानी इतिहास बीच में दोबारा जोड़ा गया है:

| commit | तारीख़ | किसने |
|---|---|---|
| `4d89f0d` | 8 जुल. 2026 | lovableguyzayed — Fix QR scanner camera permission and broken image handling (#12) |
| `f1ac7d6` | 11 जुल. 2026 | Claude — Migrate to Supabase Auth and multi-tenant data isolation |
| `54db831` | 23 अक्तू. 2026 | Claude — Javed's salary is ₹23,000, not ₹22,000 |

इसीलिए जुलाई वाली `codex/…` branch से "no merge base" आता है। कोड के लिहाज़ से कुछ खोया नहीं।

---

## दौर-दर-दौर

महीनेवार commits: जुलाई **7** · अगस्त **15** · अक्तूबर **52** · नवंबर **86** · दिसंबर **45**
(सितंबर में कोई काम नहीं हुआ।)

### 1. जुलाई 2026 — नींव · PR #1–#13

पूरा worker-management सुइट बना: हाज़िरी, payroll, QR, offline support, Android APK।

- **#1** Add complete worker management suite with offline support
- **#2** Fix bottom nav, QR center button, assignments UI, PDF layouts, offline polish
- **#3** Fix content hidden behind the fixed bottom navigation bar
- **#4** Native Android experience: SPA navigation, compression, preloading, WebView tuning
- **#5** Add Render deployment config and mobile UX improvements ← `codex/…` branch से
- **#6** Fix Adjust Time, harden image uploads, add admin profile picture
- **#7** Fix persistent slow loading: service worker root scope
- **#8** Add GitHub Actions workflow to build the Android APK
- **#9** Fix APK build: use cordova-android 12 to avoid appcompat aapt2 bug
- **#10–#13** QR scanner की camera permission, टूटी तस्वीरें, SPA में झूठा "offline",
  launcher icon और splash screen

इसी दौर में Supabase Auth और multi-tenant अलगाव आया (`f1ac7d6`, 11 जुलाई)।

### 2. जुलाई मध्य – अगस्त 2026 — स्क्रीनें ठीक करना · PR #14–#22

- **#15** Fix invisible uploaded photos and QR scanner death on repeat visits
- **#16** IST timezone for all times + polished Today's Attendance ledger
- **#17** Rebuild the QR scanner screen to match the design
- **#18** Consolidated entry panel + Close shifts, and fix **cross-tenant ID collision**
- **#19** Interactive day view on the attendance calendar + consolidate the duplicated calendar
- **#20** Fix wrong-date writes and duplicated popstate fetch in the day view
- **#21** Fix design inconsistencies measured across 18 screens

### 3. अक्तूबर 2026 — होस्टिंग, APK और पैसे का हिसाब · 52 commits

इस दौर से PR बनना बंद और सीधे `main` में merge होना शुरू हुआ।

पैसे का हिसाब:
- `54db831` Javed's salary is ₹23,000, not ₹22,000
- `4ea44e2` Salary basis is 26 days, not 30
- `7051cb0` An unpaid month has to still be visible months later
- `700a286` Wages paid is not an advance, and arrears can clear the oldest month
- `ec49dce` Set this crusher to clear the oldest unpaid month first
- `abcfe99` Itemise the money on a payslip, not just total it

होस्टिंग और APK:
- `9823807` Send the startup migrations in the dialect that receives them
- `92199b5` Install the Postgres driver the URL actually resolves to
- `adeed07` Build the APK on its own, instead of when somebody remembers
- `942f950` Publish the APK at one permanent link instead of inside a zip
- `20b3962` Make /healthz say which commit is answering

रफ़्तार और स्क्रीन:
- `3158567` The icon font shipped 2,400 glyphs to draw 107
- `40e11d2` Serve Inter ourselves and stop waiting on Google
- `61c9fa3` / `e7c5187` टैबलेट की पूरी स्क्रीन इस्तेमाल करना
- `15857db` Let the camera stream through the Content-Security-Policy

### 4. 4–5 नवंबर 2026 — भारत के लिए तैयारी, पहला दौर

- `c016997` A mobile number written the way Indians write it (+91)
- `c102ae4` Send the OTP, count the guesses, and stop publishing passwords
- `27da5d7` / `ea61ae6` हिंदी स्क्रीनों से अंग्रेज़ी हटाना — पूरी तरह
- `7a500e6` Take the uploaded photographs out of the repository
- `dde66fe` Four digits of an Aadhaar, and a backup the owner takes himself
- `6b295ad` ESI exempts, PF caps: statutory deductions an employer switches on
- `148b3f8` A minimum wage the employer sets, and the app says rather than refuses
- `4d4064b` A month is a month: divide a monthly salary by 30
- `d8b25ab` / `eaf5ba4` Whole rupees — चारों pay structures में
- `51eba81` A debt does not disappear because the man stopped coming in
- `60419f6` Say when two workers are being given the same phone number
- `7729ad4` Drain the offline queue when somebody comes back to the app
- `438ea97` A peshgi bigger than the month no longer swallows the debt
- `94bb478` Ask the database 43 questions for the dues screen, not 494

### 5. 10–11 नवंबर 2026 — **दूसरे खाते का दौर** · PR #23–#25

सुरक्षा:
- `e80909e` Stop anyone signing in as somebody else with only their mobile number
- `1e2941e` Take login cookies, an old database and demo passwords out of the public repo
- `c78cb24` Sign out only on a real button press

Android:
- `68c4bd9` Android shell: native plugins on the site's pages, API 36, fewer prompts
- `562b895` Build the APK with cordova-android 15 for API 36
- `6db4c6d` Give the remote-bridge plugin the package.json Cordova 13 requires

PDF:
- `e6f3888` PDFs: draw text where it is, not a few pixels below
- `da5563f` Correct the payslip and ID card PDFs
- `c4427e3` Print works inside the Android app, with Save as PDF
- `6a7b71d` Share a payslip on WhatsApp (S1)

स्क्रीन और डिज़ाइन:
- `5c00d17` One sign-in screen, and a sign-up that works without SMS
- `a5594a5` Five tabs, a shorter attendance header, and dates in Indian order
- `16fe2f6` Every screen fits at the largest text size (S2)
- `248f9f3` / `7aa8dd8` Attendance: mark first, calendar after (S5, owner's choice)
- `9c0e3b2` Closure days can be a half day, with no pay cut for it
- `90a341a` Let long emails and names wrap instead of widening the screen
- `ab13bf4` Number pad and SMS autofill for OTP

### 6. 5–7 दिसंबर 2026 — India-readiness जाँच · 45 commits

ऐप को असली आदमी की तरह चलाकर कीड़े ढूँढ़े गए। पैसे से जुड़े:

- `232473c` Money dated in the future fell through every screen that recovers it
- `ea0ceba` The man who left mid-month vanished from the screen that pays him
- `5086c16` A man who left draws a full month for days nobody marked
- `340c454` ESI was charged to a man it does not cover, because he joined late
- `d1a8621` The account said a man was owed more than his own payslip did
- `b3c1c14` Overtime was recorded, shown, and paid at nothing, in silence
- `0361e63` The payslip printed a leave balance it then refused to honour
- `342baee` The worker's own payslip told him he was paid more than he got
- `e148c38` A man who starts next month was on the gate list, and got paid
- `05f5409` The attendance screen walked past today, and took the money box with it
- `5e2201c` Payroll for a month that had not happened, generated and marked paid
- `855b506` One wage, handed over once, recorded two ways, counted twice

रिकॉर्ड और सुरक्षा:
- `01bb95f` Deleting a worker erased money nobody could then prove
- `a81689a` A settled worker's delete destroys a register the law asks you to keep
- `96b85bb` Nothing tested whether one customer can read another's wage register
  (39 हमले के रास्ते जाँचे गए — सब सुरक्षित)
- `1fde360` The privacy policy Play Store requires, and a guard against it going stale
- `59a13d8` The dialogs that destroy things were speaking English

एक वापसी, ईमानदारी से दर्ज:
- `2ca64ab` **Back out my own fix: subtracting from paid_amount rewrote paid history**
  — मेरी अपनी फ़िक्स चुकी हुई तनख़्वाह का रिकॉर्ड दोबारा लिख रही थी (₹6,000 → ₹9,000),
  इसलिए पूरी वापस ली गई। सबक़ `docs/working-on-this.md` में लिखे हैं।

---

## 23 दिसंबर 2026 — जाँच के बाद, क़दम 1: एक फ़ोन, दो लोग

logout के बाद भी पुराने मज़दूर और पेमेंट की स्क्रीन फ़ोन में रह जाती थीं। उसी फ़ोन पर
दूसरा कारोबार register करे तो उसे पहले वाले के मज़दूर दिखते थे।

- `static/sw.js` — login, register या logout होते ही रखी हुई स्क्रीनें और फ़ोटो मिटती हैं
- `app.py` — browser अपनी अलग कॉपी नहीं रखता (Back दबाने से पुरानी स्क्रीन लौट आती थी);
  और देर से आया जवाब logout किए आदमी को वापस login नहीं करता
- `static/js/app.js` — अगले login पर स्क्रीनें फिर से पहले से भरी जाती हैं
- `tests/test_logout_cache.py` — असली browser में हर रास्ता; पुराने कोड पर fail होता है

## 23 दिसंबर 2026 — क़दम 2: एक भुगतान, एक ही बार

सर्वर भुगतान सेव कर लेता था पर जवाब फ़ोन तक नहीं पहुँचता था (सिग्नल गया, या ऐप उसी
पल दोबारा खुला)। फ़ोन उसे फिर भेजता था और वही रक़म दो बार चढ़ जाती थी।

- `static/js/offline-sync.js` — हर एंट्री को फ़ोन पर अपना नंबर; दोबारा भेजने पर वही नंबर
- `routes.py` — जो नंबर लिखा जा चुका, वह दोबारा नहीं लिखा जाता; हाज़िरी पर भी यही लागू
- `models.py` — नई table `sent_once`; किसी पुरानी table में कोई बदलाव नहीं
- `app.py` — 90 दिन से पुराने नंबर हटते हैं
- `tests/test_send_once.py` — पुराने कोड पर fail होता है

पहले दो बार चढ़ चुकी रक़म यह अपने आप नहीं हटाता; उन्हें खाते में देखकर cancel करना होगा।

## 23 दिसंबर 2026 — क़दम 3: कमज़ोर सिग्नल पर हाज़िरी नहीं खोती

हाज़िरी फ़ोन में तभी सेव होती थी जब फ़ोन ख़ुद को offline बताए। सिग्नल की डंडी दिखे पर
कुछ चले नहीं, या सर्वर सोया हो, तो हाज़िरी खो जाती थी।

- `static/js/offline-sync.js` — 10 सेकंड में जवाब न आए तो हाज़िरी और भुगतान फ़ोन में सेव;
  15 सेकंड से 5 मिनट के बीच अपने आप दोबारा कोशिश; एक आदमी की दो एंट्री का क्रम बना रहता है
- `static/js/app.js` — Transactions और मुकादम वाले फ़ॉर्म पर भी यही
- `routes.py` — देर से पहुँची हाज़िरी पर बटन दबाने का समय लिखा जाता है, पहुँचने का नहीं
- `templates/scan.html`, `attendance.html`, `base.html`, `i18n.py` — सही message, हिंदी में
- `tests/test_weak_signal.py` — पुराने कोड पर fail होता है

## 23 दिसंबर 2026 — क़दम 4: "पहुँच गई" तभी, जब सच में पहुँची

फ़ोन सर्वर के किसी भी जवाब को "synced" मानकर एंट्री मिटा देता था — बंद दिन की हाज़िरी,
नामंज़ूर भुगतान, ख़त्म हो चुका login, सब।

- `static/js/offline-sync.js` — साफ़ "हाँ" पर ही एंट्री फ़ोन से हटती है; "नहीं" पर वजह के साथ
  रुकी रहती है; ऊपर की पट्टी दबाने पर सूची, "फिर भेजें" और "हटाएँ"
- एक login की एंट्री दूसरे login को दिखती नहीं और उसके नाम से जाती नहीं
- `routes.py` — फ़ॉर्म से आई एंट्री पर भी सर्वर साफ़ हाँ/नहीं बताता है
- `templates/base.html`, `supervisor_team.html`, `i18n.py` — सूची और पट्टी हिंदी में
- `tests/test_refused_entries.py` — पुराने कोड पर fail होता है

## 23 दिसंबर 2026 — क़दम 5: login ख़त्म हो तो एंट्री अटकती नहीं

login या session ख़त्म होने पर फ़ोन में रखी एंट्री हर बार लौटा दी जाती थी, और कोई नहीं
बताता था कि बस दोबारा login करना है।

- `routes.py` — `/api/session`: अभी कौन login है, और चालू form token
- `static/js/offline-sync.js` — भेजने से पहले यही पूछता है; पुरानी स्क्रीन ख़ुद ठीक हो जाती है;
  login सच में ख़त्म हो तो पट्टी पर "दोबारा लॉगिन करें", और login करते ही एंट्री चली जाती है
- sign out से पहले बताता है कि कितनी एंट्री बाक़ी हैं
- `static/sw.js` — login स्क्रीन हमेशा ताज़ी; पुरानी कॉपी सही password को भी लौटा देती थी
- `tests/test_signed_out_entries.py` — पुराने कोड पर fail होता है

## 23 दिसंबर 2026 — क़दम 6: पुराना बाक़ी, और हिसाब किस दिन से

2022 में भर्ती मज़दूर को आज जोड़ो तो ऐप उसी पल ₹9,00,000 बाक़ी दिखाता था, और यह बताने की
कोई जगह नहीं थी कि पुराना हिसाब साफ़ है।

- `models.py`, `app.py` — `workers` में दो नए ख़ाने: `account_from`, `opening_balance` (दोनों ख़ाली रह सकते हैं)
- `ledger.py`, `salary.py`, `routes.py` — उस दिन से पहले का काम, एडवांस और भुगतान नहीं गिना जाता;
  payroll और खाता एक ही रक़म बताते हैं; उस दिन से पहले की रक़म दर्ज करने पर वजह के साथ मना
- `templates/edit_worker.html`, `worker_account.html`, `dues.html`, `i18n.py`
- `tests/test_opening_balance.py` — हर रक़म हाथ से निकाली हुई

दोनों ख़ाने ख़ाली हों तो किसी का हिसाब नहीं बदलता (test वाले सारे मज़दूरों पर, हर महीना मिलाकर देखा)।

## 23 दिसंबर 2026 — क़दम 7: ठेका एक ही बार जुड़ता है

मालिक ने बताया: ठेका पूरे काम की एक रक़म है। ऐप उसे हर महीने पूरा जोड़ता था —
सितंबर का ₹50,000 दिसंबर तक ₹2,00,000।

- `routes.py` — ठेके की रक़म एक ही बार, उस महीने में जिससे मज़दूर का हिसाब शुरू है
- पर्ची और फ़ॉर्म पर यही लिखा आता है; हिंदी में "प्रोजेक्ट" की जगह "ठेका"
- `tests/test_contract_once.py` — हर रक़म हाथ से निकाली हुई

**यह पुराने ठेके वाले मज़दूरों का बाक़ी बदलता है** (घटाता है)। जिनका महीना payroll पर
हर बार "Paid" किया गया था, उनका खाता अब उतना ज़्यादा लिया हुआ दिखा सकता है।

## 23 दिसंबर 2026 — "+ लगाएँ" दबाने पर फ़ॉर्म नहीं दिखता था

मालिक ने बताया। फ़ॉर्म खुलता था, पर list के सबसे नीचे, स्क्रीन के बाहर।

- `static/css/custom.css` — स्क्रीन बदलने का animation ख़त्म होकर भी असर छोड़ता था, इसलिए
  हर popup पूरे page से नापकर बैठता था; और popup अब नीचे की पट्टी के ऊपर रहता है
- `tests/test_popups_on_screen.py` — हर स्क्रीन का हर popup खोलकर उसका हर बटन छूता है

## 23 दिसंबर 2026 — फ़ाइलें सच में फ़ोन में आती हैं

मालिक ने बताया कि PDF और ID card फ़ोन में नहीं आते। जाँच में इससे बड़ी बात निकली:
**"बैकअप डाउनलोड करें" कभी फ़ाइल देता ही नहीं था** — zip अक्षरों की तरह स्क्रीन पर छप जाती थी।

- `templates/settings.html`, `static/js/app.js` — बैकअप, और link से खुलने वाली हर फ़ाइल सेव होती है
- `cordova-plugins/…/RemoteBridge.java`, `static/js/filesave.js` — ऐप में फ़ाइल सीधे Downloads में
  (पहले `Android/data` में जाती थी, जो Android 11 से छिपा रहता है)। **इसके लिए नई APK चाहिए (1.2.0)**
- पुरानी ऐप अब झूठा "Downloaded" नहीं बोलती
- `templates/id_card.html` — "नया QR" बटन काम करता है
- `static/sw.js` — फ़ाइल को स्क्रीन की तरह फ़ोन में नहीं रखा जाता
- `tests/test_downloads.py` — हर download बटन दबाकर देखता है

## 23 दिसंबर 2026 — क़दम 8: एक मज़दूरी, एक ही बार

₹18,000 का भुगतान खाते में डालो और फिर payroll पर महीना "Paid" करो, तो ऐप ₹36,000 चुका
हुआ मानता था।

- `models.py`, `app.py` — `payroll_records` में एक नया ख़ाना `paid_on_account`: "Paid" में से
  कितना पैसा खाते में पहले से था
- `ledger.py`, `routes.py`, `bulk.py` — खाता सिर्फ़ बाक़ी रक़म जोड़ता है; महीना "Paid" होने के
  बाद वही भुगतान डालो तो रोककर पूछता है; पुराने महीने का बाक़ी चुकाना चलता है
- रद्द किया भुगतान payroll पर अब "चुकाया" नहीं गिना जाता
- `templates/payroll_twice.html` — पहले से दो बार गिने महीनों की सूची; फ़ैसला मालिक का
- `tests/test_one_wage_once.py`, `tests/test_double_settlement.py`

**पुराने महीनों का हिसाब अपने आप नहीं बदलता।** payroll पर लाल सूचना दबाकर एक-एक देखना है।

## 23 दिसंबर 2026 — क़दम 9: पासवर्ड भूलने पर वापस आना

ज़्यादातर मालिक सिर्फ़ मोबाइल नंबर से जुड़े हैं। "पासवर्ड भूल गए" ईमेल माँगता था, कहता था
"लिंक भेज दिया", और भेजता कुछ नहीं था।

- Profile में **रिकवरी कोड**: एक बार दिखता है, काग़ज़ पर लिखना है, एक ही बार चलता है
- login स्क्रीन से नंबर + कोड + नया पासवर्ड; पाँच ग़लत कोशिश पर एक घंटे की रोक
- server पर कोड का सिर्फ़ hash; कोड न cookie में, न बैकअप में
- `models.py`, `app.py` — `users` में दो नए ख़ाने: `recovery_hash`, `recovery_made_at`
- मुंशी/मुकादम का पासवर्ड मालिक पहले से बदल सकता है, उन्हें यह कोड नहीं मिलता
- `tests/test_recovery_code.py`

## 24 दिसंबर 2026 — क़दम 10: "आज हाज़िर" में देर से आने वाले भी

देर से आया मज़दूर भी काम पर आया है। Home और Profile उसे "आज हाज़िर" में नहीं गिनते थे, और
Home उसे "आज ग़ैरहाज़िर" में गिन देता था। शाम को रजिस्टर भरने पर सब "देर से" होते हैं, तो
Home पर "आज हाज़िर: 0" आता था।

- `routes.py` — `present_today_count`: गिनती एक ही जगह; Home और Profile दोनों यही पूछते हैं
- जिस मज़दूर को बंद कर दिया गया, वह इस गिनती में भी नहीं, जैसे वह "कुल मज़दूर" में नहीं
- सिर्फ़ दिखने वाली गिनती बदली; किसी की मज़दूरी या हाज़िरी का record नहीं
- `tests/test_present_today.py`

## 24 दिसंबर 2026 — क़दम 11: बैकअप वापस डालना

बैकअप की zip निकलती थी, पर ऐप में वापस डालने का कोई रास्ता नहीं था। डेटाबेस चला जाता तो सब
हाथ से लिखना पड़ता।

- `restore.py` — zip पढ़ना और डालना; `routes.py` — `/settings/restore`; `templates/restore.html`
- सिर्फ़ उस खाते में जाता है जिसमें कोई मज़दूर नहीं है, इसलिए मौजूदा हिसाब पर कभी नहीं लिखता
- पहले दिखाता है कि बैकअप किस दिन का है और उसमें क्या है, फिर पूछता है
- पूरा जाता है या बिल्कुल नहीं; ख़राब या बदली हुई फ़ाइल से कुछ नहीं लिखा जाता
- पासवर्ड और फ़ोटो बैकअप में नहीं होते, इसलिए वापस नहीं आते
- जाँच: 200 मज़दूर, 1,46,000 हाज़िरी, Postgres पर 19 सेकंड; हिसाब एक-सा
- डेटाबेस का ढाँचा नहीं बदला
- `tests/test_restore.py`

## 25 दिसंबर 2026 — क़दम 12: खाता मिटाना, और निजता नीति की ख़ाली जगहें

Google Play के नियम से, जो ऐप में खाता बना सकता है वह वहीं उसे मिटा भी सके। यह रास्ता नहीं था।

- Profile में सबसे नीचे: **निजता नीति** और **खाता हमेशा के लिए मिटाएँ** (सिर्फ़ मालिक को)
- मिटाने से पहले: क्या-क्या मिटेगा, कितना पैसा बाक़ी है, बैकअप का बटन, फिर नंबर और पासवर्ड
- `account_delete.py` — पूरा मिटता है या बिल्कुल नहीं; तस्वीरें और Supabase के लॉगिन भी
- फ़ोन पर बचे पन्ने और न भेजी गई चीज़ें भी हटती हैं
- `/privacy` का नाम, ईमेल और पता अब server की setting से आता है: `PUBLISHER_NAME`,
  `PUBLISHER_EMAIL`, `PUBLISHER_ADDRESS`
- डेटाबेस का ढाँचा नहीं बदला
- `tests/test_account_delete.py`

## 25 दिसंबर 2026 — क़दम 13: ओवरटाइम अपने आप चालू नहीं

नया मज़दूर जोड़ने पर ओवरटाइम पहले से चालू रहता था और ₹100 घंटा भरा होता था। जिसने ध्यान नहीं
दिया, उसके यहाँ हर देर तक रुके मज़दूर का पैसा चुपके से बढ़ता था।

- `templates/edit_worker.html` — नए मज़दूर पर ओवरटाइम बंद; चालू करें तो रेट ख़ुद लिखना है
- पुराने मज़दूर का फ़ॉर्म भी अब ₹100 अपने आप नहीं भरता
- जो मज़दूर पहले से जुड़े हैं, उनकी setting जैसी थी वैसी है
- `tests/test_overtime_off.py`

## 25 दिसंबर 2026 — क़दम 14: "घर गया" का अलग बटन

"हाज़िर" दोबारा दबाने से जाने का समय लग जाता था। सुबह ग़लती से दबा तो आधे दिन की मज़दूरी।

- नाम के नीचे **घर गया** बटन: हाज़िरी, मुकादम और स्कैनर तीनों पर; दबाने पर पूछता है
- "हाज़िर" या वही ID दोबारा: कुछ नहीं बदलता, और ऐप यही बताती है
- "सब हाज़िर" अब पहले से आए लोगों का आने का समय नहीं बदलता
- मालिक "देर से" दबाए तो सच में देर से लगता है; पहले शिफ़्ट बंद हो जाती थी
- मुकादम के "घर गया" पर ओवरटाइम भी जुड़ता है; पहले छूट जाता था
- बिना इंटरनेट भी चलता है: सुबह की हाज़िरी फ़ोन में हो तो भी शाम को बटन दिखता है
- जिस फ़ॉर्म में पासवर्ड या फ़ाइल है वह फ़ोन में नहीं रखा जाता, और "नहीं" कहने पर कुछ नहीं रखा जाता
- `routes.py`, `bulk.py`, `static/js/offline-sync.js`; डेटाबेस नहीं बदला
- `tests/test_gone_home.py`

## 25 दिसंबर 2026 — क़दम 15: "हाज़िरी बाक़ी" और "ग़ैरहाज़िर" अलग

जिसकी हाज़िरी लगी ही नहीं, Home उसे ग़ैरहाज़िर गिनता था, और payroll महीने वाले को उसी दिन का
पैसा देता था। दो स्क्रीन, दो बातें।

- Home: ऊपर "हाज़िरी लगानी बाक़ी: 7" और "अभी लगाएँ"; "आज ग़ैरहाज़िर" में सिर्फ़ वही जिसे
  ग़ैरहाज़िर लगाया गया; छुट्टी वाले अलग लिखे हैं
- Payroll: महीने वाले के नाम के नीचे "बिना हाज़िरी के N दिन का पैसा"; पहले सिर्फ़ छोड़कर गए
  मज़दूर पर आता था
- मज़दूरी का हिसाब और डेटाबेस नहीं बदला
- `routes.py`, `templates/dashboard.html`, `templates/payroll.html`, `tests/test_present_today.py`

## 25 दिसंबर 2026 — क़दम 16: शाम को रजिस्टर भरने पर सब "देर से" नहीं

बटन दबाने का समय ही आने का समय मान लिया जाता था। शाम छह बजे भरा तो सब छह बजे आए।

- शिफ़्ट शुरू होने के एक घंटे तक: पहले जैसा, असली समय, और देर अपने आप
- उसके बाद सूची से ✓: आने का समय = शिफ़्ट की शुरुआत; शिफ़्ट ख़त्म हो चुकी हो तो पूरी शिफ़्ट
- शिफ़्ट के बीच "देर से" दबाएँ तो अभी का समय; बाद में दबाएँ तो ऐप सही समय लिखने को कहती है
- बीते दिन की हाज़िरी पर भी यही; "सब हाज़िर", चुनकर लगाने और मुकादम की सूची पर भी
- स्कैनर और गेट पर ID लिखना: हमेशा असली समय
- जिसकी शिफ़्ट का समय नहीं लिखा, या जो रात की शिफ़्ट पर चल रहा है: पहले जैसा
- `routes.py` (`arrival`), `bulk.py`, `tests/test_register_in_the_evening.py`; डेटाबेस नहीं बदला

## 25 दिसंबर 2026 — क़दम 17: एक मज़दूर के लिए "आधा दिन"

आधा दिन सिर्फ़ नाम दबाकर रखने और नीचे से चुनने पर लगता था, और दो तरह के मज़दूरों पर काम ही नहीं
करता था: महीने वाले का कुछ नहीं कटता था, और जिसकी शिफ़्ट नहीं लिखी उसे पूरे दिन का पैसा मिलता था।

- हाज़िरी: हर नाम के नीचे पाँच बटन, **नाम के साथ**: हाज़िर, ग़ैरहाज़िर, देर से, छुट्टी, आधा दिन
  (आधा दिन सिर्फ़ मालिक को)
- रोज़ वाला: आधे दिन का रेट, शिफ़्ट लिखी हो या नहीं
- महीने वाला: आधे दिन की ग़ैरहाज़िरी, उसी नियम से जो सेटिंग्स में ग़ैरहाज़िरी का है; कटौती बंद हो तो
  ऐप साफ़ कहती है कि पैसा नहीं कटा
- पहले से लगे दिन और उनका पैसा नहीं बदला; डेटाबेस का ढाँचा भी नहीं
- `models.py` (`is_half_day`), `salary.py`, `routes.py`, `bulk.py`, `templates/attendance.html`,
  `tests/test_half_day_button.py`

## 25 दिसंबर 2026 — क़दम 18: "पिछला बैकअप" की असली तारीख़

प्रोफ़ाइल पर यह लाइन हमेशा आज की तारीख़ दिखाती थी, चाहे बैकअप कभी लिया ही न हो।

- तारीख़ तभी लिखी जाती है जब फ़ोन बता दे कि फ़ाइल सेव हो गई। बटन दबाने से, या बीच में सिग्नल
  जाने से नहीं; पुरानी APK, जो फ़ाइल Downloads में नहीं रख पाती, उससे भी नहीं
- पहले लिए बैकअप का रिकॉर्ड नहीं था, इसलिए शुरू में "कोई रिकॉर्ड नहीं"
- होम: सात दिन हो जाएँ तो "पिछला बैकअप N दिन पुराना है" और वहीं "बैकअप लें" बटन; सिर्फ़ मालिक
  और मैनेजर को, और तभी जब ऐप में मज़दूर हों
- सेटिंग्स → कंपनी में भी तारीख़; सलाह अब "हर हफ़्ते" की, पहले "हर महीने" थी
- डेटाबेस: `accounts` में एक ख़ाली कॉलम `last_backup_at` जुड़ता है, बाक़ी कुछ नहीं बदलता।
  पुराने Postgres डेटाबेस पर जाँचा
- `models.py`, `app.py`, `routes.py`, `backup.py`, `i18n.py`, `static/js/filesave.js`,
  `templates/` (dashboard, profile, settings, account_delete), `tests/test_backup_date.py`

## 25 दिसंबर 2026 — क़दम 19: मज़दूर के फ़ॉर्म में आपके अपने विभाग

फ़ॉर्म में छह नाम पक्के लिखे थे। सेटिंग्स में जोड़ा विभाग वहाँ आता ही नहीं था, और दूसरे विभाग वाले
मज़दूर को खोलने पर ख़ाना ख़ाली दिखता था।

- फ़ॉर्म में: सेटिंग्स वाले विभाग, और जिनमें मज़दूर पहले से हैं। अपना कोई न हो तो वही छह नाम
- संग्रह में डाला विभाग नए मज़दूर को नहीं दिखता; जो उसमें है, उसका बना रहता है
- एक ही नाम दोबारा जोड़ने पर एरर पेज (500) आता था; अब ऐप कहती है "पहले से है"
- हिंदी नाम वाले विभाग से ID "GN001" बनती है, "नि001" नहीं, ताकि गेट पर लिखी जा सके।
  पहले से बनी कोई ID नहीं बदली
- मज़दूर का फ़ॉर्म अब हर बार सर्वर से ताज़ा खुलता है। पहले फ़ोन पिछली बार वाला फ़ॉर्म दिखा देता था, और
  उसे सेव करने पर दूसरे फ़ोन से बदली मज़दूरी वापस पुरानी हो सकती थी। सिग्नल न हो तो पुरानी कॉपी
- डेटाबेस नहीं बदला
- `routes.py` (`department_choices`), `templates/edit_worker.html`, `templates/settings.html`,
  `i18n.py`, `static/sw.js`, `tests/test_departments.py`

## 25 दिसंबर 2026 — क़दम 20: मज़दूर मिटाने पर उसका रिकॉर्ड अब नहीं मिटता

हिसाब चुकता हो तो मज़दूर मिटाते ही उसकी सारी हाज़िरी, तनख़्वाह और भुगतान हमेशा के लिए चले जाते थे।

- जिसकी एक भी दिन की हाज़िरी, कोई भुगतान या तनख़्वाह दर्ज है, वह मिटाया नहीं जा सकता: न उसकी
  स्क्रीन से, न कई एक साथ चुनकर। ऐप बताती है कि क्या-क्या दर्ज है
- ग़लती से जुड़ा नाम, जिसका कुछ दर्ज नहीं, पहले की तरह मिट जाता है
- मज़दूर की सूची में "काम पर: N" और "काम छोड़ चुके: N"। पहले बंद किया मज़दूर किसी सूची में नहीं
  मिलता था; अब मिलता है, और वहीं से वापस काम पर लिया जा सकता है
- बटन का नाम अब "मज़दूर ने काम छोड़ दिया", पहले "मज़दूर को बंद करें"
- जिसका अपना लॉगिन था उसे मिटाने पर Postgres में एरर (500) आता था; और जिसका अलग सैलरी नियम था,
  उसका नियम मिटने के बाद पूरी कंपनी का नियम बन जाता था। दोनों ठीक
- डेटाबेस का ढाँचा नहीं बदला
- **अभी बाक़ी:** महीने वाला मज़दूर काम छोड़ दे तो भी उसकी तनख़्वाह हर महीने जुड़ती रहती है
- `routes.py` (`worker_history`, `erase_worker`), `bulk.py`, `i18n.py`, `templates/worker_profile.html`,
  `templates/workers.html`, `tests/test_history_kept.py`

## 25 दिसंबर 2026 — क़दम 21: ऐप बिना इंटरनेट खुले (ऑफ़लाइन योजना 1/6)

बिना इंटरनेट ऐप खोलने पर लॉगिन स्क्रीन आती थी, और APK "Cannot connect" पर ही रुक जाती थी।

- ऐप सीधे होम पर खुलती है, फ़ोन की कॉपी से; सर्वर से पीछे पूछा जाता है और नई जानकारी आते ही
  स्क्रीन अपने आप बदलती है (कोई लिख रहा हो तो उसके बाद)
- सेव करने के बाद धीमे इंटरनेट पर ज़्यादा से ज़्यादा 4 सेकंड का इंतज़ार, फिर फ़ोन की कॉपी
- **कल की कॉपी से आज की हाज़िरी:** फ़ोन में रखी स्क्रीन पर कल की तारीख़ थी, और उस पर लगाई हाज़िरी कल
  के दिन में जाती। अब दिन बदलते ही हाज़िरी, स्कैन और भुगतान की तारीख़ आज की हो जाती है
- बिना इंटरनेट ऊपर की पट्टी बताती है कि जानकारी कब तक की है
- जो स्क्रीन फ़ोन में नहीं है, वहाँ लॉगिन नहीं, साफ़ संदेश
- API के जवाब service worker में नहीं रहते; जो गेट पर चाहिए (मज़दूर की ID, एक दिन की हाज़िरी) वे
  IndexedDB "smartworker-keep" में हैं और लॉगआउट पर मिट जाते हैं
- स्कैन और बाक़ी पैसा भी पहले से फ़ोन में रहते हैं
- **नई APK चाहिए (1.3.0)**; डेटाबेस नहीं बदला
- `static/sw.js`, `static/js/onphone.js` (नई), `app.js`, `offline-sync.js`, `templates/base.html`,
  `supervisor_team.html`, `routes.py`, `i18n.py`, `www/index.html`, `config.xml`, `package.json`,
  `tests/test_opens_offline.py`

## 25 दिसंबर 2026 — क़दम 22: जो सेव नहीं हुआ, वहाँ साफ़ "सेव नहीं हुआ" (ऑफ़लाइन योजना 2/6)

बिना इंटरनेट हर फ़ॉर्म "Saved locally" कहता था, और बदली हुई मज़दूरी या मिटाया भुगतान घंटों बाद चुपचाप चला
जाता था, बीच में हुए बदलाव के ऊपर।

- फ़ोन में सिर्फ़ हाज़िरी और नया भुगतान रुकते हैं। बाक़ी हर बदलाव: "यह सेव नहीं हुआ", और फ़ॉर्म भरा रहता है
- इंटरनेट जाते ही ऐप बताती है कि क्या रहेगा और क्या नहीं; सब हिंदी में
- सर्वर 12 सेकंड में जवाब न दे तो फ़ोन में सेव; बाक़ी एंट्री हर 15 सेकंड में फिर भेजी जाती है
- दो टैब खुले हों तो एक ही भेजता है (`navigator.locks`)
- एक एंट्री पर सर्वर अटके तो बाक़ी जाती हैं; उसी मज़दूर की अगली हाज़िरी उसके पीछे रुकती है
- देर से पहुँचे भुगतान पर बनने का असली समय (`created_at`)
- सूची में हर एंट्री पर "फिर भेजें" और "हटाएँ"
- पुराने वर्ज़न में फ़ोन में रुके फ़ॉर्म पहले जैसे भेजे जाएँगे। डेटाबेस नहीं बदला, नई APK नहीं चाहिए
- `static/js/offline-sync.js`, `multiselect.js`, `templates/base.html`, `attendance.html`, `routes.py`,
  `i18n.py`, `tests/test_not_saved.py`

## 25 दिसंबर 2026 — क़दम 23: फ़ोन में रुकी एंट्री हर जगह दिखे (ऑफ़लाइन योजना 3/6)

बिना इंटरनेट दी पेशगी सिर्फ़ ऊपर की पट्टी में दिखती थी। लेन-देन में नहीं थी, और खाते में पूरा पैसा
बाक़ी दिखता था, इसलिए वही पैसा दोबारा दिया या लिखा जा सकता था।

- लेन-देन: रुकी एंट्री सूची में सबसे ऊपर, "फ़ोन में है, भेजनी बाक़ी" के साथ, और जोड़ में शामिल
- मज़दूर का खाता और बाक़ी पैसा: रक़म उतनी घटी या बढ़ी हुई, नीचे वजह के साथ
- हाज़िरी, स्कैन और होम: बटन दबा रहता है और गिनती बदलती है
- वेतन और मज़दूर की प्रोफ़ाइल: "इस फ़ोन में N एंट्री बाक़ी हैं, वे इस हिसाब में नहीं जुड़ीं"
- सर्वर जिसे न माने वह वजह के साथ दिखती है, पर जोड़ में नहीं
- सर्वर पर पहुँचते ही स्क्रीन सर्वर वाली हो जाती है; कुछ दो बार नहीं गिना जाता
- डेटाबेस नहीं बदला, नई APK नहीं चाहिए
- `static/js/waiting.js` (नई), `offline-sync.js`, `onphone.js`, `routes.py`, `i18n.py`, `templates/`
  (base, transactions, worker_account, dues, attendance, scan, dashboard, supervisor_team),
  `tests/test_waiting_shown.py`

## 25 दिसंबर 2026 — क़दम 24: होम साफ़ किया

मालिक ने बताया कि होम समझ नहीं आ रहा। तीन अलग क़दमों में तीन सूचनाएँ जुड़ गई थीं (रिकवरी कोड,
हाज़िरी बाक़ी, बैकअप), और आज की हाज़िरी उनके नीचे दब गई थी।

- तीनों सूचनाएँ होम से हटीं। बाक़ी होम वैसा ही है जैसा पहले था, मालिक को वही पसंद है
- "बाक़ी: N" अब "आज हाज़िर" वाले डिब्बे के अंदर, छोटी लाइन में; सबकी लग जाए तो नहीं दिखती
- बैकअप और रिकवरी कोड की याद घंटी के अंदर; घंटी पर गिनती
- `templates/dashboard.html`, `notifications.html`, `routes.py`, `static/js/filesave.js`, `static/css/custom.css`,
  `i18n.py`; डेटाबेस नहीं बदला

## 25 दिसंबर 2026 — क़दम 25: काम छोड़ने वाले की तनख़्वाह आख़िरी दिन पर रुके

महीने वाला मज़दूर सितंबर में गया, और दिसंबर तक ₹60,000 बाक़ी दिखते रहे: तनख़्वाह हर महीने जुड़ती रहती थी।

- "मज़दूर ने काम छोड़ दिया" के साथ अब आख़िरी दिन; भरा हुआ आता है (आख़िरी हाज़िरी का दिन)
- उस महीने का पैसा उतने ही दिन का, बाद का कुछ नहीं। नियम वही जो बीच महीने में आने वाले का है, पर
  पूरे महीने की तनख़्वाह से ज़्यादा कभी नहीं
- जो पहले से छोड़ चुके हैं, उनका हिसाब **अपने आप नहीं बदला**। उनकी स्क्रीन, सूची और बाक़ी पैसा कहते हैं
  "आख़िरी दिन लिखें"; लिखते ही पहले और अब की रक़म दिखती है
- वापस आने पर "किस दिन से वापस": बीच के दिनों का पैसा नहीं जुड़ता, पुराना बाक़ी साथ चलता है
- जिस महीने वाले की हाज़िरी कभी लगी ही नहीं, वह भी अपने आख़िरी महीने की तनख़्वाह वाली स्क्रीन पर दिखता है
- डेटाबेस: `workers` में एक ख़ाली कॉलम `left_on`। पुराने Postgres पर जाँचा: किसी की रक़म नहीं बदली
- **अलग से मिली, अभी ठीक नहीं:** सेटिंग में महीना 26 दिन का हो और मज़दूर 2 तारीख़ को आए, तो ₹15,000 की
  जगह ₹17,310 बनते हैं
- `app.py`, `models.py`, `salary.py`, `ledger.py`, `routes.py`, `bulk.py`, `i18n.py`, `templates/`
  (worker_profile, workers, dues), `tests/test_last_day.py`

## 25 दिसंबर 2026 — क़दम 26: आधे-अधूरे महीने का पैसा पूरे महीने से ज़्यादा नहीं

सेटिंग में महीना 26 दिन का हो तो 2 तारीख़ को आए मज़दूर को ₹15,000 की जगह ₹17,310 मिलते थे: 30 दिन गिने
जाते थे (छुट्टी वाले भी), और हर दिन का पैसा 26वाँ हिस्सा।

- महीना 28 दिन से कम का रखा हो: जितने दिन महीने के, उतना हिस्सा तनख़्वाह का
  (16 तारीख़ को आया: 31 में से 16 दिन = ₹7,742; पहले ₹9,232)
- बीच में आने वाला, छोड़ने वाला, और जिसका हिसाब बीच से शुरू हो: तीनों पर एक ही नियम
- 30 दिन या कैलेंडर वाले महीने का हिसाब वही; बस पूरे महीने से ऊपर कभी नहीं
- जो महीने "दे दिया" हो चुके हैं वे नहीं बदलते; जो बाक़ी हैं उनकी रक़म नई गिनती से दिखेगी
- डेटाबेस नहीं बदला। `salary.py`, `i18n.py`, `tests/test_part_month.py`

## 25 दिसंबर 2026 — क़दम 27: फ़ोन की याद, ऐप बंद हो तब भी

- ऐप खुलने पर आने वाले 7 दिन का प्लान सर्वर से फ़ोन में जाता है (`/api/reminders`); याद फ़ोन का अपना अलार्म दिलाता है
- सारी सूचनाएँ एक ही सूची में: `reminders.py` का `KINDS`। हर टेबल, तारीख़, रक़म और स्थिति का फ़ैसला वहीं `DECIDED` में
- नई चीज़ का फ़ैसला न हो तो `tests/test_reminders.py` फ़ेल होता है; नियम `CLAUDE.md` में
- होम पर कार्ड "फ़ोन आपको याद दिलाए?"; Android अपनी इजाज़त "चालू करें" के बाद ही माँगता है
- `/reminders`: हर तरह का अलग बटन, "अभी एक दिखाओ", और मना हो तो फ़ोन की सेटिंग
- रात 9 से सुबह 8 तक चुप, सिर्फ़ रात 9 का हिसाब छोड़कर; लॉक स्क्रीन पर नाम और रक़म छुपी
- लॉगआउट पर सारे संदेश और अलार्म हटते हैं; हर लॉगिन को सिर्फ़ उसका अपना
- असली Android (emulator) पर जाँच: `.github/workflows/reminders.yml`, तस्वीरें `docs/reminders/` में
- असली Android पर जाँच से मिला, और ठीक किया:
  - `cordova build` अलार्म सुनने वाला हिस्सा APK से चुपचाप हटा देता था; अब वह `config.xml` में है, और हर build जाँचता है
  - फ़ोन में रखी स्क्रीन पर सर्वर ऐप को पहचानता नहीं था (फ़ाइल सेव और याद दोनों बंद); अब `sw_app` cookie से पहचानता है
  - ऐप तुरंत बंद हो तो लॉगिन फ़ोन में लिखा नहीं जाता था, और याद मिट जाती थी
  - अलार्म एक घंटे तक देर कर सकता था; अब 10 मिनट के अंदर (घंटों से पड़े फ़ोन में एक घंटे तक)
  - महीने भर ऐप न खोलें तो भाषा अंग्रेज़ी हो जाती थी; अब भाषा लॉगिन जितनी चलती है (`sw_lang`)
  - "Connection restored" वाला अंग्रेज़ी संदेश हटाया; लाल पट्टी वही बात कहती है
- डेटाबेस नहीं बदला। ऐप 1.4.0 की नई APK चाहिए; पुरानी APK और ब्राउज़र में याद नहीं आती
- `reminders.py`, `routes.py`, `i18n.py`, `static/js/reminders.js`, `templates/reminders.html`,
  `cordova-plugins/smartworker-remote-bridge/`, `www/index.html`, `config.xml`

## 26 दिसंबर 2026 — क़दम 28: महीने वाला न आए तो दिन कटे या नहीं, मालिक से पूछा जाए

₹15,000 महीने वाला पूरे नवंबर ग़ैरहाज़िर रहा, फिर भी ₹15,000 जुड़े। फ़ॉर्म पर "₹500 हर दिन" लिखा दिखता था, पर कटता नहीं था।

- नई स्क्रीन "ग़ैरहाज़िर दिन का पैसा": काटें या पूरी तनख़्वाह, महीने में कितने दिन मुफ़्त, और किस महीने से
- सेव से पहले दिखता है किसका बाक़ी कितने से कितना होगा
- जब तक मालिक जवाब नहीं देता, **किसी की रक़म नहीं बदलती**; वेतन स्क्रीन और घंटी पूछती हैं, होम नहीं
- चुने हुए महीने से पहले के महीने, अलग नियम वाले मज़दूर और दिहाड़ी वाले नहीं बदलते
- सूचना: बुधवार वाली "अधूरे काम" में
- **क़दम 26 की ग़लती भी ठीक:** जो आधा महीना पुरानी गिनती से "दे दिया" हो चुका था, वह खाते में "ज़्यादा दिया" दिखने लगा था
  (नमूने में ₹2,233)। अब दे चुके महीने उसी समय के नियम से गिने जाते हैं; बाद में सुधारी हाज़िरी फिर भी जुड़ती है
- डेटाबेस: `company_settings` में तीन ख़ाली कॉलम (`absence_rule`, `absence_from`, `absence_free_days`)। पुराने Postgres पर जाँचा
- `models.py`, `app.py`, `salary.py`, `routes.py`, `reminders.py`, `i18n.py`, `templates/` (absence, payroll, settings,
  notifications, edit_worker), `tests/test_absence_pay.py`

## 26 दिसंबर 2026 — क़दम 29: मुंशी को किसी का पैसा नहीं दिखता

सेटिंग कहती है कि मुंशी सिर्फ़ हाज़िरी लगा सकता है, पर उसे मज़दूरों की सूची में सबका रेट, प्रोफ़ाइल पर तनख़्वाह, पूरा खाता
और दिन वाले पैनल में एडवांस दिखता था। मुकद्दम अपनी टीम का पूरा खाता खोल सकता था।

- अब पैसा सिर्फ़ मालिक को दिखता है, और मज़दूर को अपना (`may_see_pay()`); एडवांस सर्वर से मुंशी के फ़ोन तक जाता ही नहीं
- "घर गया" पर मुंशी को ओवरटाइम के मिनट दिखते हैं, रुपए नहीं; यह संदेश अब हिंदी में है
- हाज़िरी के ऊपर "लेन-देन" और "मज़दूर" टैब मुंशी को नहीं दिखते: वे उसे वापस लौटा देते थे
- फ़ोन में पहले से रखी स्क्रीनें एक बार मिटती हैं (`sw.js` v52), ताकि पुराना पैसा न दिखे
- `tests/test_who_sees_pay.py` ऐप का हर पता मुंशी, मुकद्दम और मज़दूर बनकर खोलता है; नई स्क्रीन भूले तो फ़ेल होगा
- सूचना: नई नहीं चाहिए; मुंशी की याद में पैसा पहले से नहीं था
- डेटाबेस नहीं बदला। `routes.py`, `i18n.py`, `static/sw.js`, `templates/` (workers, worker_profile, attendance)

## 26 दिसंबर 2026 — क़दम 30: हाज़िरी, स्कैन और होम एक ही गिनती बोलें

सुबह किसी की हाज़िरी लगने से पहले हाज़िरी स्क्रीन "ग़ैरहाज़िर 14" कहती थी और होम "0"। स्कैन स्क्रीन पर भी वही ग़लती थी।

- जिनकी हाज़िरी नहीं लगी वे अब अलग डिब्बे "बाक़ी" में; "ग़ैरहाज़िर" में सिर्फ़ वे जिन्हें ग़ैरहाज़िर लगाया गया
- किसी को छुट्टी लगाते ही "छुट्टी" का डिब्बा दिखता है; पहले वे किसी गिनती में नहीं थे
- जिनकी साइट उस दिन बंद है वे किसी में नहीं, जैसे होम पर
- इंटरनेट बंद हो तो फ़ोन में रुकी हाज़िरी भी इसी तरह गिनी जाती है
- स्कैन स्क्रीन का आख़िरी डिब्बा "खोलें" कहता था; अब "शिफ़्ट खुली"
- पैसे के हिसाब और डेटाबेस में कुछ नहीं बदला। सूचना नई नहीं: "हाज़िरी बाक़ी" पहले से यही गिनती बोलती है
- `routes.py`, `i18n.py`, `static/js/waiting.js`, `templates/` (attendance, scan), `tests/test_same_counts.py`

## 26 दिसंबर 2026 — क़दम 31: बड़ी रक़म पर ऐप पूछती है

₹5,000 की जगह ₹50,000 बिना पूछे सेव हो जाता था, और ₹9,999 करोड़ भी।

- रक़म मज़दूर की एक महीने की कमाई से ज़्यादा हो तो पूछती है: "रक़म सही है?" हाँ पर ही सेव; रोज़ के छोटे एडवांस पर कोई सवाल नहीं
- पाँचों जगह: लेन-देन, स्कैन, हाज़िरी का दिन वाला पैनल, मज़दूर की प्रोफ़ाइल, मुकद्दम की स्क्रीन; इंटरनेट बंद हो तब भी
- महीने की कमाई: तनख़्वाह; दिहाड़ी × 30; घंटे का रेट × घंटे × 30; ठेके की रक़म; रेट न हो तो ₹10,000
- मुकद्दम से ₹10,000 से ऊपर पूछती है, और मज़दूर की कमाई नहीं बताती
- ₹1 करोड़ से ज़्यादा सेव ही नहीं होता
- लेन-देन के फ़ॉर्म का शीर्षक अंग्रेज़ी में था, अब हिंदी में
- सूचना नई नहीं: यह लिखते समय का सवाल है, बाद की याद नहीं। डेटाबेस नहीं बदला
- `routes.py`, `i18n.py`, `static/js/actions.js`, `templates/` (base, transactions, scan, attendance, worker_profile,
  supervisor_team), `tests/test_big_sums.py`

## 26 दिसंबर 2026 — क़दम 32: इस्तेमाल हुई साइट या प्रोजेक्ट मिटती नहीं

सूची के 🗑 बटन पर रोक पहले से थी। पर दबाकर कई चुनें और एक साथ मिटाएँ, तो कोई जाँच नहीं होती थी: साइट मिट जाती, और
हर पुरानी तैनाती से उसका नाम भी।

- अब दोनों रास्ते एक ही सवाल पूछते हैं: साइट, प्रोजेक्ट, काम और विभाग, चारों में
- कई चुने हों तो जो कभी इस्तेमाल नहीं हुए वे मिटते हैं, बाक़ी रहते हैं और नाम लेकर बताया जाता है कि क्यों
- जिस साइट या प्रोजेक्ट तक किसी मुंशी का लॉगिन सीमित है वह भी नहीं मिटती; वरना उसे कोई मज़दूर नहीं दिखता
- सेटिंग की इन सूचियों में मिटाने और संग्रह का सवाल, और मना करने की वजह, अब पूरी हिंदी में
- जो नाम पहले मिट चुके हैं वे वापस नहीं आ सकते। सूचना नई नहीं: बटन दबाते ही जवाब मिलता है। डेटाबेस नहीं बदला
- `bulk.py`, `routes.py`, `i18n.py`, `templates/settings.html`, `tests/test_used_places_stay.py`

## 26 दिसंबर 2026 — क़दम 33: नए व्यक्ति के पहले मिनट

पहली स्क्रीन डेढ़ पन्ने की अंग्रेज़ी थी, बटन सबसे नीचे। खाता बनाने के बाद होम पर सिर्फ़ शून्य थे और यह नहीं लिखा था कि करना क्या है।

- पहली स्क्रीन पहली बार सिर्फ़ भाषा पूछती है, दोनों भाषाओं में; फिर "नया खाता बनाएँ" और "मेरा खाता पहले से है"
- भाषा याद रहती है, और ऊपर से कभी भी बदल सकती है
- जिस कारोबार में एक भी मज़दूर नहीं, उसके होम पर ऊपर "पहला मज़दूर जोड़ें"; पहला जुड़ते ही हट जाता है
- **जिनके मज़दूर हैं उनका होम वैसा ही**। मुंशी को यह बटन नहीं दिखता; फ़ोन की याद वाला कार्ड भी पहले मज़दूर के बाद आता है
- सूचना नई नहीं: जिसने कुछ जोड़ा ही नहीं उसे रोज़ याद दिलाना परेशान करना है। डेटाबेस नहीं बदला
- `templates/splash.html`, `templates/dashboard.html`, `routes.py`, `i18n.py`, `tests/test_first_minutes.py`

## आगे का नियम

1. **सारा काम एक ही branch से:** `claude/worker-management-app-e8mkqg`
2. वहाँ से `main` में merge — Render `main` से ही deploy करता है
3. हर नया दौर इसी फ़ाइल में नीचे जुड़ेगा, तारीख़ और commit के साथ
4. दो पुरानी branches (`claude/keen-curie-wr54kr`, `codex/…`) का काम अंदर आ चुका है;
   वे सिर्फ़ निशान के तौर पर पड़ी हैं। हटाने की ज़रूरत नहीं, नुक़सान भी नहीं।

## यह रिकॉर्ड ख़ुद कैसे जाँचें

```bash
git fetch --all --prune
git log --oneline origin/main | wc -l            # 205
git branch -r -v --sort=-committerdate            # सारी branches एक नज़र में
git rev-list --count origin/main..origin/<branch> # 0 हो तो उसका काम main में है
```

## अभी भी आपके फ़ैसले का इंतज़ार

(विस्तार `INDIA_READINESS.md` में)

- **सर्वर और बैकअप** — मुफ़्त Render सोता है; मुफ़्त Postgres का कोई बैकअप नहीं
- **subscription / पैसा लेने का तरीक़ा** — अभी ऐप में एक भी line कोड नहीं है
- **`/privacy` की तीन ख़ाली जगहें** — Render → Environment में `PUBLISHER_NAME`,
  `PUBLISHER_EMAIL`, `PUBLISHER_ADDRESS` भरें
- **रिपॉज़िटरी निजी करना** और पुराने पासवर्ड बदलना — git इतिहास में अब भी मौजूद हैं
- **"सच कौन"** — टिक या खाता: किस रिकॉर्ड को सही माना जाए, जब तक यह तय नहीं,
  दोहरी गिनती पूरी तरह ठीक नहीं हो सकती
