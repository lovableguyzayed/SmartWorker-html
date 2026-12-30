"""Interface language.

Why not flask-babel: it wants .po files compiled with pybabel as a build
step, and this app deploys by pushing to Render with no build stage beyond
pip install. A plain dict keeps translations editable by anyone who can read
Hindi, with no toolchain and nothing to compile.

Anything without a translation falls back to the English string, so a missing
entry shows English rather than a blank or a key — a half-translated screen
is usable, a screen full of 'nav.workers' is not.
"""

import re

LANGUAGES = {
    'en': 'English',
    'hi': 'हिन्दी',
}

DEFAULT_LANGUAGE = 'en'

#: English source string -> translation. Keyed by the English text itself so
#: a template reads _('Mark Attendance') and stays readable to someone who
#: does not know the translation layer exists.
TRANSLATIONS = {
    'hi': {
        # Sign in / sign up (docs/audit/mockups, batch 1)
        '6-digit code': '6 अंकों का कोड',
        'Already have an account?': 'पहले से खाता है?',
        'At least 8 letters or numbers. Tap the eye to check it.': 'कम से कम 8 अक्षर या अंक। जाँचने के लिए आँख वाले बटन को दबाएँ।',
        'Attendance and wages, without the register': 'हाज़िरी और तनख़्वाह, बिना रजिस्टर के',
        'Business name': 'कारोबार का नाम',
        'Change number': 'नंबर बदलें',
        'Create a password': 'पासवर्ड बनाएँ',
        'Create account': 'खाता बनाएँ',
        'Create your account': 'अपना खाता बनाएँ',
        "Didn't get it?": 'नहीं मिला?',
        'Enter all 6 digits of the code.': 'कोड के सभी 6 अंक डालें।',
        'Enter the code': 'कोड डालें',
        'For staff accounts made by the owner, and for owners who set a password.': 'मालिक के बनाए स्टाफ़ खातों के लिए, और उन मालिकों के लिए जिन्होंने पासवर्ड रखा है।',
        'Forgot password? Sign in with OTP instead': 'पासवर्ड भूल गए? OTP से लॉगिन करें',
        'Get OTP': 'OTP भेजें',
        'Hide password': 'पासवर्ड छिपाएँ',
        'Mobile number': 'मोबाइल नंबर',
        'Mobile number, username or email': 'मोबाइल नंबर, यूज़रनेम या ईमेल',
        'Need help?': 'मदद चाहिए?',
        'New business?': 'नया कारोबार?',
        'No internet. Check your connection and try again.': 'इंटरनेट नहीं है। कनेक्शन देखें और फिर से कोशिश करें।',
        'No password needed — you sign in with an OTP. You can set a password later in Profile.': 'पासवर्ड की ज़रूरत नहीं — आप OTP से लॉगिन करेंगे। चाहें तो बाद में प्रोफ़ाइल में पासवर्ड रख सकते हैं।',
        'Please enter your name.': 'कृपया अपना नाम डालें।',
        'Resend in': 'दोबारा भेजें',
        'Send a new code': 'नया कोड भेजें',
        'Sent by SMS to': 'SMS भेजा गया',
        'Sign in': 'लॉगिन करें',
        'Sign in or create your account with your mobile number.': 'अपने मोबाइल नंबर से लॉगिन करें या नया खाता बनाएँ।',
        'Sign in to your account.': 'अपने खाते में लॉगिन करें।',
        'Sign in with password': 'पासवर्ड से लॉगिन',
        'Sign in with username & password': 'यूज़रनेम और पासवर्ड से लॉगिन',
        'Sign-in by OTP is not available yet. Please use your password.': 'OTP से लॉगिन अभी उपलब्ध नहीं है। कृपया पासवर्ड से लॉगिन करें।',
        'The code could not be sent just now. Please try again, or sign in with your password.': 'कोड अभी भेजा नहीं जा सका। कृपया फिर कोशिश करें, या पासवर्ड से लॉगिन करें।',
        'Start using SmartWorker': 'SmartWorker शुरू करें',
        'Takes a minute. You can add your workers right after.': 'एक मिनट लगेगा। उसके तुरंत बाद आप अपने मज़दूर जोड़ सकते हैं।',
        'Tell us your name and your business. You can change these later.': 'अपना नाम और कारोबार बताएँ। ये बाद में बदले जा सकते हैं।',
        'That email does not look right. Leave it empty if you have none.': 'यह ईमेल सही नहीं लग रहा। ईमेल नहीं है तो ख़ाली छोड़ दें।',
        'Verify & continue': 'जाँचें और आगे बढ़ें',
        "We'll send a 6-digit code by SMS. New here? Your account is created after the code.": 'हम SMS से 6 अंकों का कोड भेजेंगे। नए हैं? कोड डालने के बाद आपका खाता बन जाएगा।',
        'Welcome! One last step': 'स्वागत है! बस एक क़दम और',
        'WhatsApp us': 'WhatsApp करें',
        'You will sign in with this number.': 'इसी नंबर से आप लॉगिन करेंगे।',
        'Your mobile number': 'आपका मोबाइल नंबर',
        'Your name': 'आपका नाम',
        'e.g. Sharma Crusher': 'जैसे: शर्मा क्रशर',
        'optional': 'ज़रूरी नहीं',
        'optional — for password reset': 'ज़रूरी नहीं — पासवर्ड भूलने पर काम आता है',
        'optional — for reports': 'ज़रूरी नहीं — रिपोर्ट के लिए',
        'or': 'या',
        'Scan': 'स्कैन',
        'ID card ready. Tap Share again to send it.': 'आईडी कार्ड तैयार है। भेजने के लिए फिर से Share दबाएँ।',
        'DRAFT': 'अभी पक्की नहीं',
        'Draft: payroll for this month has not been generated yet, so these figures may still change.':
            'अभी पक्की नहीं: इस महीने का वेतन अभी बना नहीं है, इसलिए ये आँकड़े अभी बदल सकते हैं।',
        'Payslip actions': 'तनख़्वाह पर्ची के काम',
        'Payslip ready. Tap Share again to send it.': 'पर्ची तैयार है। भेजने के लिए फिर से Share दबाएँ।',
        'tap to change': 'बदलने के लिए दबाएँ',
        'Search name or ID': 'नाम या आईडी खोजें',
        'Name or ID': 'नाम या आईडी',
        'Show all': 'सब दिखाएँ',
        'Search all workers': 'सब मज़दूरों में खोजें',
        'Nobody here by that name.': 'इस नाम का यहाँ कोई नहीं है।',
        'Attendance locked': 'हाज़िरी बंद है',
        'Own policy': 'अपना नियम',
        'Company policy': 'कंपनी का नियम',
        'This month': 'इस महीने',
        'preview, nothing is saved until payroll is generated.': 'सिर्फ़ झलक है, वेतन बनने तक कुछ सेव नहीं होता।',
        'exact': 'सटीक',
        '%s-day basis': '%s दिन के हिसाब से',
        'of %s calendar days': 'कुल %s दिनों में से',
        'gross': 'कुल',
        'Departs from the company policy for %s only.': 'सिर्फ़ %s के लिए कंपनी के नियम से अलग।',
        'Remove override and follow company policy': 'अलग नियम हटाएँ और कंपनी का नियम मानें',
        'Unused monthly leaves (%s/month) accumulate automatically since joining.': 'बची हुई मासिक छुट्टियाँ (%s/महीना) भर्ती के दिन से अपने-आप जुड़ती जाती हैं।',
        'Extra leaves consume this balance before any salary deduction.': 'ज़्यादा छुट्टियाँ पहले इसी बैलेंस से कटती हैं, उसके बाद ही वेतन कटता है।',
        # Said where that promise used to be made unconditionally. With
        # carry-forward off, which is the default, the accrued days are a
        # record and not a balance anybody can spend.
        "Carry-forward is off in the salary rule, so only each month's own quota is paid. The total above is a record of what went unused, not days that can be taken now.":
            'तनख़्वाह के नियम में कैरी-फ़ॉरवर्ड बंद है, इसलिए हर महीने का '
            'अपना कोटा ही मिलता है। ऊपर का जोड़ इस बात का हिसाब है कि कितनी '
            'छुट्टी बिना इस्तेमाल रह गई — ये अभी ली जा सकने वाली छुट्टियाँ '
            'नहीं हैं।',
        "Carry-forward is off, so only this month's quota of %(quota)s day(s) is paid. The total since joining, %(accrued)s day(s), is only a record and cannot be taken.":
            'कैरी-फ़ॉरवर्ड बंद है, इसलिए इस महीने का अपना %(quota)s दिन का '
            'कोटा ही मिलता है। भर्ती से अब तक जुड़े %(accrued)s दिन हिसाब के '
            'लिए हैं, ली जा सकने वाली छुट्टी नहीं।',
        "Carry-forward is off, so only each month's own quota of %(quota)s day(s) is paid.":
            'कैरी-फ़ॉरवर्ड बंद है, इसलिए हर महीने का अपना %(quota)s दिन का '
            'कोटा ही मिलता है।',
        'Includes a manual adjustment of %s day(s).': 'इसमें %s दिन का हाथ से किया गया बदलाव शामिल है।',
        'Closed for': 'कितने समय बंद',
        'Full day': 'पूरा दिन',
        'Half day': 'आधा दिन',
        'Half day - no salary cut': 'आधा दिन - वेतन नहीं कटेगा',
        'Half day: attendance stays open, monthly salary is not cut for that day, and daily-wage workers who come are paid the full day.': 'आधा दिन: हाज़िरी खुली रहती है, उस दिन मासिक वेतन नहीं कटता, और जो दिहाड़ी मज़दूर आते हैं उन्हें पूरे दिन की मज़दूरी मिलती है।',
        'verified': 'सत्यापित',
        # --- navigation and chrome ---------------------------------------
        'Home': 'होम',
        'Workers': 'मज़दूर',
        'Attendance': 'हाज़िरी',
        'Scan QR': 'QR स्कैन',
        'Transactions': 'लेन-देन',
        'Profile': 'प्रोफ़ाइल',
        'ID Entry': 'आईडी डालें',
        'Settings': 'सेटिंग',
        'Dashboard': 'डैशबोर्ड',
        'Payroll': 'वेतन',
        'Reports': 'रिपोर्ट',
        'Notifications': 'सूचनाएँ',
        'Assignments': 'साइट नियुक्ति',
        'Back': 'वापस',
        'Close': 'बंद करें',
        'Cancel': 'रद्द करें',
        'Save': 'सेव करें',
        # departments.html, departments_first.html, _usual_names.html
        'Your departments': 'आपके विभाग',
        'These names are offered when you add a worker': 'मज़दूर जोड़ते समय यही नाम दिखेंगे',
        'Which names are offered when you add a worker': 'मज़दूर जोड़ते समय कौन-से नाम दिखें',
        'Nobody': 'कोई नहीं',
        'None yet. Write the first one below.': 'अभी कोई नहीं। पहला नाम नीचे लिखें।',
        'Take “%(name)s” off the list?': '“%(name)s” को सूची से हटाएँ?',
        'Taken off the list': 'सूची से हटाए हुए',
        "Show the app's usual names too": 'ऐप के आम नाम भी दिखाएँ',
        'Which departments do you have?': 'आपके यहाँ कौन-से विभाग हैं?',
        'Press the ones you have': 'जो आपके यहाँ हैं, उन पर दबाएँ',
        'Any other? Write it here': 'और कोई हो तो यहाँ लिखें',
        'Later': 'बाद में',
        'With Later, the usual names of the app are offered.': 'बाद में दबाएँ तो ऐप के आम नाम ही दिखेंगे।',
        'Write a new department': 'नया विभाग लिखें',
        'Choose from the list': 'सूची से चुनें',
        'Delete': 'मिटाएँ',
        'Edit': 'बदलें',
        'Search': 'खोजें',
        'Filter': 'छाँटें',
        'Loading…': 'लोड हो रहा है…',

        # --- names for the controls that show only an icon ----------------
        # These reach nobody's eye; they are what a screen reader announces
        # and what a long press shows. A control with no name at all is a
        # guess until you press it and find out what it did.
        'Show password': 'पासवर्ड दिखाएँ',
        'Print': 'प्रिंट करें',
        'Download PDF': 'PDF डाउनलोड करें',
        'Share': 'साझा करें',
        'Export': 'एक्सपोर्ट करें',
        'Archive': 'संग्रह में डालें',
        'Restore': 'वापस लाएँ',
        'Days we are closed': 'बंदी के दिन',
        'Previous day': 'पिछला दिन',
        'Next day': 'अगला दिन',
        'Previous month': 'पिछला महीना',
        'Next month': 'अगला महीना',
        'Calendar': 'कैलेंडर',
        'Edit Worker': 'मज़दूर में बदलाव',
        'Update Profile Information': 'प्रोफ़ाइल की जानकारी बदलें',
        'Enter the new worker’s details': 'नए मज़दूर की जानकारी भरें',
        'Change photo': 'फ़ोटो बदलें',
        'Add a transaction': 'लेन-देन जोड़ें',
        'Statistics': 'आँकड़े',
        'More actions': 'और विकल्प',
        'ID card': 'आईडी कार्ड',
        'Open this worker': 'इस मज़दूर को खोलें',
        'Mark all as read': 'सब पढ़ा हुआ चिह्नित करें',

        # --- attendance ---------------------------------------------------
        'Present': 'हाज़िर',
        'Absent': 'ग़ैरहाज़िर',
        'Late': 'देर से',
        'Leave': 'छुट्टी',
        'Half Day': 'आधा दिन',
        'Not marked': 'दर्ज नहीं',
        'Unmarked': 'दर्ज नहीं',
        # A day the company was shut. Deliberately not 'दर्ज नहीं' — the
        # whole point of the word is that nothing was missed.
        'Closed': 'बंद',
        'Nobody is expected on this date, so there is nothing to mark. '
        'These workers are not counted as missing.':
            'इस दिन किसी की ड्यूटी नहीं थी, इसलिए कुछ लगाना नहीं है। '
            'ये मज़दूर ग़ैरहाज़िर नहीं गिने जाएँगे।',
        'Somebody did work — allow marking on this day':
            'किसी ने काम किया था — इस दिन हाज़िरी लगाने दें',
        'Currently working': 'अभी काम पर',
        'Look back over the month': 'पूरे महीने का हिसाब देखें',
        'More': 'और',
        'More to do': 'और काम',
        'Already marked': 'लग चुकी',
        'Written down, close': 'लिख लिया, बंद करें',
        'Marked by': 'किसने लगाई',
        'Pick a date above to see that day in full.':
            'ऊपर कोई तारीख़ चुनें, उस दिन का पूरा ब्यौरा यहाँ दिखेगा।',
        'Paid Days': 'वेतन वाले दिन',
        'Mark Attendance': 'हाज़िरी लगाएँ',
        'The rest: present': 'बाक़ी सब हाज़िर',
        'The rest: absent': 'बाक़ी सब ग़ैरहाज़िर',
        'All gone home': 'सब घर गए',
        'Mark attendance for %(day)s': '%(day)s की हाज़िरी लगाएँ',
        'Mark the %n not marked yet as present? Whoever is marked already stays as they are.':
            'जिन %n की हाज़िरी अभी नहीं लगी, उन्हें “हाज़िर” लगाना है? जिनकी लग चुकी है, वह नहीं बदलेगी।',
        'Mark the %n not marked yet as absent? Whoever is marked already stays as they are.':
            'जिन %n की हाज़िरी अभी नहीं लगी, उन्हें “ग़ैरहाज़िर” लगाना है? जिनकी लग चुकी है, वह नहीं बदलेगी।',
        'At work now: %n. Has everybody gone home? The time now will be written.':
            '%n लोग काम पर हैं। क्या सब घर गए? अभी का समय लिखा जाएगा।',
        'Nobody is at work now.': 'अभी कोई काम पर नहीं है।',
        'At work since yesterday, %s': 'कल %s से काम पर',
        'Adjust times': 'समय बदलें',
        "Today's Attendance": 'आज की हाज़िरी',
        'Attendance Calendar': 'हाज़िरी कैलेंडर',
        'Attendance Rate': 'हाज़िरी दर',
        'Check In': 'आने का समय',
        'Check Out': 'जाने का समय',
        'Closed Day': 'छुट्टी का दिन',
        'open this date': 'यह तारीख़ खोलें',
        'Daily Attendance Management': 'रोज़ की हाज़िरी',
        'Select Date': 'तारीख़ चुनें',
        'Mark': 'लगाएँ',
        'today': 'आज',
        'These apply to': 'ये लागू होंगे',
        'Workers on this date': 'इस दिन के मज़दूर',
        'No workers were on the roll on this date.':
            'इस तारीख़ को कोई मज़दूर रजिस्टर में नहीं था।',
        'shift open': 'काम पर',
        'Transactions on this date': 'इस दिन के लेन-देन',
        'Transaction': 'लेन-देन',
        'Scan or type worker ID': 'आईडी स्कैन करें या टाइप करें',
        'When a worker leaves, press Gone home beside the name. Overtime is added then.':
            'मज़दूर जाए तो नाम के सामने “घर गया” दबाएँ। ओवरटाइम तभी जुड़ेगा।',
        'Gone home': 'घर गया',
        '%s: gone home? The time now will be written.':
            '%s: घर गया? अभी का समय लिखा जाएगा।',
        'No internet. This screen is not on this phone yet.':
            'इंटरनेट नहीं है। यह स्क्रीन अभी इस फ़ोन में नहीं है।',
        'No internet. Attendance and payments stay on this phone and go by themselves. Other changes will not be saved.':
            'इंटरनेट नहीं है। हाज़िरी और भुगतान इस फ़ोन में रहेंगे और ख़ुद चले जाएँगे। बाक़ी बदलाव सेव नहीं होंगे।',
        'No internet. Attendance, payments and new workers stay on this phone and go by themselves. Other changes will not be saved.':
            'इंटरनेट नहीं है। हाज़िरी, भुगतान और नए मज़दूर इस फ़ोन में रहेंगे और ख़ुद चले जाएँगे। बाक़ी बदलाव सेव नहीं होंगे।',
        'New worker saved on this phone': 'नया मज़दूर इस फ़ोन में सेव हो गया',
        'They will be added by themselves when the internet is back.': 'सिग्नल आते ही अपने आप जुड़ जाएगा।',
        'The photo could not be kept. Add it later in the profile.': 'फ़ोटो नहीं रखी जा सकी। बाद में प्रोफ़ाइल में लगाएँ।',
        'New worker': 'नया मज़दूर', 'new worker': 'नया मज़दूर',
        # Written down by a munshi, and the rate by the owner (new_man.html,
        # notifications.html, edit_worker.html).
        'The owner will write the pay.': 'मज़दूरी मालिक लिखेंगे।',
        'No phone? Write the number of somebody at home.': 'फ़ोन नहीं है? घर के किसी का नंबर लिख दें।',
        'Where do they work?': 'काम कहाँ करेंगे?',
        'They come first in the attendance list. Mark them there.':
            'वे हाज़िरी की सूची में सबसे ऊपर मिलेंगे। वहीं हाज़िरी लगाएँ।',
        'The owner adds the workers.': 'मज़दूर मालिक जोड़ते हैं।',
        'Can add a new worker': 'नया मज़दूर जोड़ सकते हैं', 'Add a new worker': 'नया मज़दूर जोड़ना',
        'Only the name and the mobile. You write the pay.': 'सिर्फ़ नाम और मोबाइल। रेट आप लिखेंगे।',
        'Turn off': 'बंद करें',
        'New worker: %(who)s': 'नया मज़दूर: %(who)s',
        'Write the pay rate. Until then their days add no money.':
            'उनका रेट लिखें। तब तक उनके दिनों का पैसा नहीं जुड़ेगा।',
        'New worker without a pay rate': 'नया मज़दूर, रेट लिखना बाक़ी',
        'New worker: write the pay rate': 'नया मज़दूर: रेट लिखें',
        'They are at work, and their days add no money until you write it. It counts from their first day.':
            'वे काम पर हैं, पर रेट लिखने तक उनके दिनों का पैसा नहीं जुड़ता। रेट उनके पहले दिन से गिना जाएगा।',
        'Write the pay rate': 'रेट लिखें',
        '%(who)s, on %(day)s.': '%(who)s, %(day)s को।',
        'Check the designation and the department, and write the pay rate.': 'पद और विभाग देख लें, और रेट लिखें।',
        'No pay rate has been written for this worker yet.': 'इस मज़दूर का रेट अभी लिखा नहीं गया।',
        'From which day does this rate count?': 'यह रेट किस दिन से गिना जाए?',
        'For the days before it no pay is counted.': 'उससे पहले के दिनों का पैसा नहीं जुड़ेगा।',
        'From the first day, %(day)s': 'पहले दिन से, %(day)s',
        'No pay rate has been written yet. Empty: it counts from the first day.':
            'रेट अभी लिखा नहीं गया। ख़ाली छोड़ें तो पहले दिन से गिना जाएगा।',
        'Came back': 'काम पर वापस आए', 'came back': 'काम पर वापस आए',
        'Open "Have left" in Workers and take them back': 'मज़दूर में “काम छोड़ चुके” खोलकर उन्हें वापस लें',
        'Not added. Press the bar at the top.': 'नहीं जुड़ा। ऊपर की पट्टी दबाएँ।',
        'Correct': 'ठीक करें',
        'Remove {who} from the phone? What was written for them here goes too: {n}.':
            '{who} को फ़ोन से हटाएँ? उनकी यहाँ लिखी हाज़िरी और पैसा भी हट जाएगा: {n}।',
        '{who} was saved before this change. Open the profile and change it there.':
            '{who} इस बदलाव से पहले ही जुड़ चुके थे। उनकी प्रोफ़ाइल खोलकर वहाँ बदलें।',
        'No answer from the server. Open this screen again and see what changed.':
            'सर्वर ने जवाब नहीं दिया। यह स्क्रीन फिर से खोलकर देखें कि क्या बदला।',
        'Something went wrong. Please try again.': 'कुछ गड़बड़ हुई। फिर से करें।',
        'No connection — could not look that ID up.': 'इंटरनेट नहीं है। यह आईडी नहीं देखी जा सकी।',
        'No connection — nothing was changed.': 'इंटरनेट नहीं है। कुछ नहीं बदला।',
        'No connection — nothing was saved.': 'इंटरनेट नहीं है। सेव नहीं हुआ।',
        'No connection — could not load this day.': 'इंटरनेट नहीं है। यह दिन नहीं खुला।',
        'No workers available on this date.': 'इस तारीख़ पर कोई मज़दूर नहीं है।',
        'The server did not answer in time.': 'सर्वर ने समय पर जवाब नहीं दिया।',
        'Not saved. The server answered %s.': 'सेव नहीं हुआ। सर्वर का जवाब: %s',
        'On the server now': 'सर्वर पर पहुँच गया',
        'Entries still on this phone: {n}. They are not in these figures.':
            'इस फ़ोन में {n} एंट्री भेजनी बाक़ी हैं। वे इस हिसाब में नहीं जुड़ी हैं।',
        'To mark: %(n)s': 'बाक़ी: %(n)s',
        'To mark': 'बाक़ी', 'to mark': 'बाक़ी',
        'Attendance, advances and wages in one place': 'हाज़िरी, एडवांस और मज़दूरी का हिसाब एक जगह',
        'For anybody who has workers to look after.': 'जिसके पास मज़दूर काम करते हैं, उसके लिए।',
        'Make a new account': 'नया खाता बनाएँ',
        'I already have an account': 'मेरा खाता पहले से है',
        'Archive the %n chosen? Old records keep the name.':
            'चुने हुए %n संग्रह में डालें? पुराने रिकॉर्ड में नाम बना रहेगा।',
        'Delete the %n chosen for ever? Those already used will stay.':
            'चुने हुए %n हमेशा के लिए मिटाएँ? जो इस्तेमाल हो चुके हैं वे नहीं मिटेंगे।',
        '{who}: {sum}. This is more than one month of pay ({month}). Is the sum right?':
            '{who}: {sum}। यह एक महीने की कमाई ({month}) से ज़्यादा है। रक़म सही है?',
        '{who}: {sum}. Is the sum right?': '{who}: {sum}। रक़म सही है?',
        # The same money once more (routes.already_written). {by} is
        # " (by Vikram, 10:05 AM)", or nothing on a phone with no signal.
        '{who}: {sum}, {what}. The same is already written for today{by}. Write it again?':
            '{who}: {sum}, {what}। यही आज पहले से लिखा है{by}। दोबारा लिखें?',
        '{who}: {sum}, {what}. The same is already written for {day}{by}. Write it again?':
            '{who}: {sum}, {what}। यही {day} को पहले से लिखा है{by}। दोबारा लिखें?',
        # The month's advances above the month's pay (routes.above_the_month).
        '{who}: with this, the advances of {month} come to {sum}. That is more than one month of pay ({pay}). Write it?':
            '{who}: इसे मिलाकर {month} की पेशगी {sum} हो जाएगी। यह एक महीने की कमाई ({pay}) से ज़्यादा है। फिर भी लिखें?',
        '{who}: with this, the advances of {month} come to {sum}. Is that right?':
            '{who}: इसे मिलाकर {month} की पेशगी {sum} हो जाएगी। यह सही है?',
        '{who}: with this, the advances you wrote for {month} come to {sum}. Is that right?':
            '{who}: इसे मिलाकर {month} की आपकी लिखी पेशगी {sum} हो जाएगी। यह सही है?',
        'Advances above a month of pay': 'पेशगी महीने की कमाई से ज़्यादा',
        'A supervisor wrote it, or it was written with no internet, so you were not asked.':
            'इसे मुकादम ने लिखा, या यह बिना इंटरनेट लिखा गया, इसलिए आपसे पूछा नहीं गया।',
        '%(month)s: %(sum)s in advances. A month of pay: %(pay)s.': '%(month)s: पेशगी %(sum)s। महीने की कमाई: %(pay)s।',
        '%(month)s: %(sum)s in advances. No pay rate is written.': '%(month)s: पेशगी %(sum)s। रेट नहीं लिखा है।',
        'That is right': 'यह सही है',
        'by you': 'आपने',
        'by %(name)s': '%(name)s ने',
        'The same money written twice?': 'एक ही पैसा दो बार लिखा गया?',
        'The worker, the day, the type and the sum are the same. If it is the same money, cancel one.':
            'मज़दूर, दिन, किस्म और रक़म, सब वही है। यह एक ही बार का पैसा है तो एक रद्द करें।',
        'Cancel one': 'एक रद्द करें',
        'Both are right': 'दोनों सही हैं',
        'All are right': 'सब सही हैं',
        # From before the app asked (routes.written_before, money_twice.html).
        'Written twice?': 'दो बार लिखा गया?',
        'Perhaps written twice earlier: %(n)s': 'शायद पहले दो बार लिखा गया: %(n)s',
        'The app did not ask then. Look, and say what is right.': 'ऐप तब पूछती नहीं थी। देखकर बताएँ कि सही क्या है।',
        'Each of these is written more than once: the same worker, day, type and sum. The app did not ask then, and until 23 December 2026 one entry could arrive twice on a weak line. Say for each what is right. Nothing changes until you press.':
            'ये एक से ज़्यादा बार लिखे हैं: वही मज़दूर, वही दिन, वही किस्म, उतनी ही रक़म। ऐप तब पूछती नहीं थी, और 23 दिसंबर 2026 से पहले कमज़ोर इंटरनेट पर एक ही एंट्री दो बार भी पहुँच जाती थी। '
            'हर एक पर बताएँ कि सही क्या है। जब तक आप न दबाएँ, कुछ नहीं बदलता।',
        'It is the same money: cancel one': 'एक ही पैसा है: एक रद्द करें',
        'Took %(sum)s more than they earned': 'कमाई से %(sum)s ज़्यादा ले चुके',
        'All %(n)s are right': 'सभी %(n)s सही हैं',
        'Leave all %(n)s as they are? You will not be asked about them again.':
            'सभी %(n)s जैसे हैं वैसे ही रहने दें? इनके बारे में फिर नहीं पूछा जाएगा।',
        'It is the only copy if the server is lost.': 'सर्वर ख़राब हुआ तो यही कॉपी काम आएगी।',
        'It lets you back in if you forget your password. Write it on paper.':
            'पासवर्ड भूल जाएँ तो इससे वापस आ सकेंगे। काग़ज़ पर लिख लें।',
        'Open Profile': 'प्रोफ़ाइल खोलें',
        # Reminders on the phone (reminders.py).
        'Attendance not marked': 'हाज़िरी नहीं लगी',
        'Work': 'काम',
        'Money': 'पैसा',
        'Attendance not marked: %(n)s worker(s)': '%(n)s मज़दूरों की हाज़िरी बाक़ी',
        'Press to mark it now.': 'दबाकर अभी लगाएँ।',
        'The day is nearly over. Mark it before it is forgotten.': 'दिन ख़त्म होने वाला है। भूलने से पहले लगा दें।',
        ' and %(n)s more': ' और %(n)s',
        '"Gone home" is not pressed: %(n)s': '“घर गया” नहीं दबा: %(n)s',
        'Overtime is added only then.': 'ओवरटाइम तभी जुड़ेगा।',
        'Today: %(came)s present, %(away)s absent': 'आज: %(came)s हाज़िर, %(away)s ग़ैरहाज़िर',
        '%(sum)s given. Not marked: %(left)s.': '%(sum)s दिया। हाज़िरी बाक़ी: %(left)s।',
        'This week: %(sum)s given': 'इस हफ़्ते %(sum)s दिया',
        '%(n)s day(s) of attendance in all.': 'कुल %(n)s दिन की हाज़िरी।',
        '%(month)s wages: %(sum)s to pay': '%(month)s का वेतन: %(sum)s देना बाक़ी',
        '%(n)s worker(s) are waiting.': '%(n)s मज़दूर इंतज़ार में हैं।',
        '%(sum)s owed for %(days)s days': '%(sum)s %(days)s दिन से बाक़ी',
        '%(sum)s owed for %(days)s days or more': '%(sum)s %(days)s दिन या ज़्यादा से बाक़ी',
        '%(days)s days: %(sum)s': '%(days)s दिन: %(sum)s',
        'Wages still owed: %(sum)s': 'कुल मज़दूरी बाक़ी: %(sum)s',
        'Pay for absent days': 'ग़ैरहाज़िर दिन का पैसा',
        'Workers on a monthly salary': 'महीने की तनख़्वाह वाले मज़दूर',
        'What will change': 'क्या बदलेगा',
        'From which day does this change count?': 'यह बदलाव किस दिन से गिनें?',
        'The days before it are paid as they were.': 'उससे पहले के दिनों का पैसा जैसा था वैसा ही रहेगा।',
        'Months already paid, up to %(day)s, never change.': '%(day)s तक के जिन महीनों का पैसा दे चुके हैं, वे कभी नहीं बदलते।',
        'From today': 'आज से',
        'From %(day)s': '%(day)s से',
        'Until %(day)s': '%(day)s तक',
        'From another day': 'किसी और दिन से',
        'From the beginning': 'शुरू से',
        'It was written wrong. The days not paid yet are worked out again.': 'पहले ग़लत लिखा था। जिन दिनों का पैसा अभी नहीं दिया, उनका हिसाब दोबारा होगा।',
        'A change already written begins on %(day)s. This form shows what holds from then.': 'पहले से लिखा एक बदलाव %(day)s से शुरू होगा। इस फ़ॉर्म में उसी दिन के बाद का रेट और शिफ़्ट दिख रहे हैं।',
        'A new rate counts from this day. The days before it stay as they were. Empty: from today.': 'नया रेट इसी दिन से गिना जाएगा। उससे पहले के दिन वैसे ही रहेंगे। ख़ाली छोड़ें तो आज से।',
        'Rate and shift, by date': 'किस तारीख़ को कौन सा रेट और शिफ़्ट',
        'Rates changed earlier': 'पहले बदले गए रेट',
        'Work starts': 'काम शुरू',
        'Work ends': 'काम ख़त्म',
        'Minutes late that cost nothing': 'कितने मिनट तक देर माफ़',
        'Coming this late, or going this early, is paid in full.': 'इतने मिनट देर से आने या जल्दी जाने पर पूरा पैसा मिलेगा।',
        'Empty: as until now, the first minute is already cut.': 'ख़ाली: अब तक जैसा, पहले मिनट से ही पैसा कटता है।',
        'Work hours and coming late': 'काम का समय और देर',
        'A new worker gets these by themselves. They can be changed for one worker on their own form.': 'नए मज़दूर में यह अपने आप भर जाएगा। किसी एक मज़दूर का अलग रखना हो तो उसके फ़ॉर्म में बदलें।',
        'And later than that?': 'और उससे ज़्यादा देर हो तो?',
        'Paid for the time worked': 'जितना काम, उतना पैसा',
        'A fine for each minute': 'हर मिनट का जुर्माना',
        'A fine for each hour': 'हर घंटे का जुर्माना',
        'One fine for the day': 'पूरे दिन का एक जुर्माना',
        'Fine (₹)': 'जुर्माना (₹)',
        'Coming to work on a closed day': 'छुट्टी के दिन काम पर आना',
        'The day itself is paid as always. This is on top of it, for daily and monthly workers.': 'उस दिन का पैसा हमेशा जैसा मिलेगा। यह उसके ऊपर है, दिहाड़ी और महीने वाले दोनों के लिए।',
        'Nothing extra': 'ऊपर से कुछ नहीं',
        'A percentage of the day': 'पूरे दिन पर %',
        'A percentage of the hours worked': 'जितने घंटे काम किया, उस पर %',
        'How many percent': 'कितने %',
        '50 on 600 rupees a day: 900 for that day.': '₹600 रोज़ पर 50 लिखें तो उस दिन के ₹900।',
        'Extra on a closed day': 'छुट्टी के दिन ऊपर से',
        'Extra on a closed day (%)': 'छुट्टी के दिन ऊपर से (%)',
        'Leave, overtime, fines and closed days': 'छुट्टी, ओवरटाइम, जुर्माना और छुट्टी के दिन का काम',
        'Overtime after how many minutes': 'कितने मिनट के बाद ओवरटाइम',
        'Overtime after %(n)s minute(s)': '%(n)s मिनट के बाद ओवरटाइम',
        'Staying on up to this long is not overtime. Longer, and all of it is, from the end of work.': 'इतने मिनट तक रुकना ओवरटाइम नहीं है। इससे ज़्यादा रुके तो काम ख़त्म होने से पूरा समय गिना जाएगा।',
        'Empty: as until now, every minute counts.': 'ख़ाली: अब तक जैसा, हर मिनट गिना जाता है।',
        'Fine': 'जुर्माना',
        'Counted from the start of work. Only the fine is cut, not the time as well.': 'देर काम शुरू होने के समय से गिनी जाती है। सिर्फ़ जुर्माना कटेगा, समय का पैसा अलग से नहीं।',
        'Workers who are here already': 'जो मज़दूर पहले से हैं',
        'Nothing changes for them by itself. Choose who, and from which day.': 'उनका कुछ भी अपने आप नहीं बदलता। चुनें कि किन पर और किस दिन से लगाना है।',
        'Put on workers here already': 'पुराने मज़दूरों पर भी लगाएँ',
        'Put back what these workers had before?': 'इन मज़दूरों पर पहले जैसा था, वैसा ही वापस कर दें?',
        'Last put on %(n)s worker(s), from %(day)s.': 'पिछली बार %(n)s मज़दूरों पर लगाया, %(day)s से।',
        'Put it back as it was': 'पहले जैसा वापस करें',
        'Minutes late that cost nothing: %(n)s': '%(n)s मिनट तक देर माफ़',
        '%(n)s min allowed': '%(n)s मिनट माफ़',
        'No fine: paid for the time worked': 'जुर्माना नहीं: जितना काम, उतना पैसा',
        'from %(day)s': '%(day)s से',
        'What to put on them': 'क्या लगाना है',
        'The work hours': 'काम का समय',
        'The fine for coming late': 'देर का जुर्माना',
        'Leave out whoever works other hours, at night for one.': 'जिनका समय अलग है, जैसे रात वाले, उन्हें छोड़ दें।',
        'Choose all': 'सब चुनें',
        'See what will change': 'देखें क्या बदलेगा',
        'Not written yet.': 'अभी नहीं लिखा।',
        'How many minutes late are forgiven?': 'कितने मिनट तक देर माफ़ है?',
        'Until you say, the workers here lose pay for the first minute. Write the work hours once and choose who gets them.': 'जब तक आप नहीं बताते, मज़दूर का पैसा देर के पहले मिनट से ही कटता है। काम का समय एक बार लिखें और चुनें कि किन पर लगाना है।',
        'Write it': 'लिखें',
        'When a rate was changed, the app used to pay the new rate for the old days too. Say for each worker which rate the old days had. Nothing changes until you press.': 'पहले जब रेट बदलते थे, तो ऐप पुराने दिनों का पैसा भी नए रेट से जोड़ देता था। हर मज़दूर के लिए बताएँ कि पुराने दिनों का रेट कौन सा था। जब तक आप नहीं दबाते, कुछ नहीं बदलेगा।',
        'Old rate for the old days': 'पुराने दिनों का पुराना रेट',
        'New rate for all days, as now': 'सब दिनों का नया रेट, जैसा अभी है',
        'Still owed: %(sum)s': 'देना बाक़ी: %(sum)s',
        'Nothing to answer here.': 'यहाँ अब कुछ बताना बाक़ी नहीं है।',
        'Rate changed earlier: %(n)s worker(s)': 'पहले बदला गया रेट: %(n)s मज़दूर',
        'The old days may be counted at the new rate. Look and say which is right.': 'हो सकता है पुराने दिन भी नए रेट से गिने गए हों। देखकर बताएँ कि सही क्या है।',
        'Half a day at the old rate: %(n)s worker(s)': 'आधे दिन का रेट पुराना: %(n)s मज़दूर',
        'Half a day at the old rate: %(who)s': 'आधे दिन का रेट पुराना: %(who)s',
        'Their rate was changed and half a day was not. Look and say which is right.': 'रेट बदला, पर आधे दिन का नहीं। देखकर बताएँ कि सही क्या है।',
        'Half-day rates': 'आधे दिन के रेट',
        'The rate of these workers was changed, but half a day stayed at half of the old rate. Say for each what is right. Nothing changes until you press. A month that is already paid stays as it is.': 'इन मज़दूरों का रेट बदला, पर आधे दिन का पैसा पुराने रेट का आधा ही रह गया। हर एक के लिए बताएँ कि सही क्या है। जब तक आप नहीं दबाते, कुछ नहीं बदलेगा। जिस महीने का पैसा दे चुके हैं, वह वैसा ही रहेगा।',
        'Rate %(rate)s, half a day %(half)s': 'रेट %(rate)s, आधे दिन के %(half)s',
        'That is half of the old rate, %(old)s.': 'यह पुराने रेट %(old)s का आधा है।',
        'Half days still to be paid: %(n)s': 'देने बाक़ी आधे दिन: %(n)s',
        'Half days in months already paid: %(n)s, %(sum)s less in all': 'दिए जा चुके महीनों के आधे दिन: %(n)s, कुल %(sum)s कम',
        'Half of the rate: %(sum)s': 'रेट का आधा करें: %(sum)s',
        'Keep %(sum)s': '%(sum)s ही रखें',
        'Half-day rate checked': 'आधे दिन का रेट देख लिया',
        # A job whose delay penalty is from before it had a limit (late_jobs.html).
        'On these jobs more is cut than they have been late: for days that have not come, after a worker has left, or above the price of the job. Say for each what is right. Nothing changes until you press. A month that is already paid stays as it is.':
            'इन कामों में जितनी देर हुई, उससे ज़्यादा कट रहा है: जो दिन अभी आए नहीं उनका भी, मज़दूर के जाने के बाद का भी, या ठेके की रक़म से भी ऊपर। हर काम के लिए बताएँ कि सही क्या है। जब तक आप नहीं दबाते, कुछ नहीं बदलेगा। जिस महीने का पैसा दे चुके हैं, वह वैसा ही रहेगा।',
        'Last day %(day)s, %(n)s day(s) late': 'आख़िरी दिन %(day)s, %(n)s दिन की देर',
        'Last day %(day)s, not late yet': 'आख़िरी दिन %(day)s, अभी देर नहीं हुई',
        'Cut for each day: %(sum)s': 'हर दिन की कटौती: %(sum)s',
        'Cut for each day: %(part)s of the price': 'हर दिन की कटौती: ठेके की रक़म का %(part)s',
        'Price of the job: %(sum)s': 'ठेके की रक़म: %(sum)s',
        'It is marked finished, but not on which day.': 'काम पूरा हो चुका लिखा है, पर किस दिन, यह नहीं लिखा।',
        'Write the day': 'तारीख़ लिखें',
        'Only the days it is late, up to the price of the job': 'सिर्फ़ देर के दिन, और ठेके की रक़म से ज़्यादा नहीं',
        'Leave it as it is': 'जैसा है वैसा रहने दें',
        'Delay penalty: %(n)s project(s)': 'देरी की कटौती: %(n)s प्रोजेक्ट',
        'Delay penalty: %(what)s': 'देरी की कटौती: %(what)s',
        'More is cut than the job has been late. Look, and say what is right.': 'जितनी देर हुई, उससे ज़्यादा कट रहा है। देखकर बताएँ कि सही क्या है।',
        'Look': 'देखें',
        'Promotion': 'तरक़्क़ी',
        'New rate': 'नया रेट',
        'Pay type changed': 'मज़दूरी का तरीक़ा बदला',
        'Details changed': 'जानकारी बदली',
        'Attendance corrected': 'हाज़िरी सुधारी',
        'Leave corrected': 'छुट्टी का हिसाब सुधारा',
        'Assignment': 'काम पर लगाया',
        'Designation': 'पद',
        'Account Starts': 'हिसाब शुरू',
        'Old Balance': 'पुराना बाक़ी',
        'Allowed Leaves / Month': 'महीने की मंज़ूर छुट्टियाँ',
        'Rate checked': 'रेट देख लिया',
        'check_in': 'आने का समय',
        'check_out': 'जाने का समय',
        'The old days are paid at the old rate': 'पुराने दिनों का पैसा पुराने रेट से',
        'The rate now is right for the days before it too': 'अभी वाला रेट पुराने दिनों के लिए भी सही है',
        'Salary revision with promotion': 'तरक़्क़ी के साथ नया रेट',
        'Salary increment': 'रेट बढ़ाया',
        'Manual leave balance adjustment': 'छुट्टी का हिसाब हाथ से बदला',
        'Record note': 'नोट',
        'Total': 'कुल',
        'Balance owed today, before and after. Nothing is saved yet.': 'आज का बाक़ी, पहले और बाद में। अभी कुछ सेव नहीं हुआ।',
        'Yes, save this': 'हाँ, यही सेव करें',
        'If a monthly worker does not come, is that day cut?': 'महीने वाला मज़दूर न आए तो उस दिन का पैसा कटे?',
        'Yes, cut the day': 'हाँ, दिन काटें',
        'One day costs the monthly salary divided by %(days)s. Half a day costs half.': 'एक दिन = महीने की तनख़्वाह ÷ %(days)s। आधे दिन का आधा।',
        'the days of the month': 'महीने के दिन',
        'No, pay the full salary': 'नहीं, पूरी तनख़्वाह दें',
        'However many days they are absent.': 'चाहे जितने दिन न आएँ।',
        'Free days off in a month, if days are cut': 'महीने में कितने दिन मुफ़्त, अगर कटे',
        'Days not used are not added to the next month.': 'बचे हुए दिन अगले महीने में नहीं जुड़ते।',
        'From when': 'कब से',
        'As now, from %(month)s': 'जैसा अभी है, %(month)s से',
        # Paise in the sum that is handed over (round_off.html, routes.settings_round).
        'Whole rupees (round off)': 'पूरे रुपये में (राउंड ऑफ़)',
        'Whole rupees: from when': 'पूरे रुपये में: कब से',
        'For all workers': 'सब मज़दूरों पर',
        'What shall be done with paise (.) in a sum?': 'रक़म में पैसे (.) आएँ तो क्या करें?',
        'To the nearest rupee': 'नज़दीकी रुपया',
        'Always up (round up)': 'हमेशा ऊपर (राउंड अप)',
        'Always down (round down)': 'हमेशा नीचे (राउंड डाउन)',
        'Leave it as it comes': 'जैसा है वैसा रहे',
        'It stays %(sum)s': '%(sum)s ही रहेगा',
        'Continue': 'आगे',
        '%(count)s worker(s)': '%(count)s मज़दूर',
        'A sum that shows no paise can change by a rupee or two as well: until now each line of it was rounded by itself, from now on the whole sum is, once.':
            'जिस रक़म में पैसे नहीं दिखते, वह भी एक-दो रुपये बदल सकती है: अब तक हर लाइन अलग से गोल होती थी, अब पूरा जोड़ एक ही बार गोल होगा।',
        'Last month, %(month)s': 'पिछले महीने से, %(month)s',
        'It is for what is handed over in the end: payroll, payslip and wages owed alike.':
            'देने की आख़िरी रक़म पर लगेगा: वेतन, पर्ची और बाक़ी मज़दूरी, तीनों पर।',
        'What you wrote yourself (an advance, an old balance) does not change.':
            'जो पैसा आपने लिखा है (पेशगी, पुराना बाक़ी), वह नहीं बदलता।',
        'from %(month)s': '%(month)s से',
        'Not chosen yet. There can be paise (.) in a sum.': 'अभी चुना नहीं। रक़म में पैसे (.) आ सकते हैं।',
        'Only for the daily rate of a monthly salary now. The sums go by “Whole rupees” at the top.':
            'अब सिर्फ़ महीने की तनख़्वाह से निकले रोज़ के रेट पर। बाक़ी रक़म सबसे ऊपर वाले “पूरे रुपये में” से तय होती है।',
        'There are paise (.) in the sum of %(count)s worker(s)': 'रक़म में पैसे (.) हैं: %(count)s मज़दूर',
        'Up or down, to whole rupees: choose once.': 'ऊपर या नीचे, पूरे रुपये में: एक बार चुन लें।',
        'Round off': 'राउंड ऑफ़',
        'Round off (up)': 'राउंड ऑफ़ (ऊपर)',
        'Round off (down)': 'राउंड ऑफ़ (नीचे)',
        'This month, %(month)s': 'इस महीने से, %(month)s',
        # How much of a day the fine for coming late may take (late_fine.html, routes.settings_late_fine).
        'Limit of the late fine': 'देर के जुर्माने की हद',
        'Limit of the late fine: from when': 'देर के जुर्माने की हद: कब से',
        'The fine was more than that day\'s pay': 'जुर्माना उस दिन की कमाई से ज़्यादा',
        '%(day)s: pay %(pay)s, fine %(fine)s': '%(day)s: कमाई %(pay)s, जुर्माना %(fine)s',
        'How much may the fine of one day be?': 'एक दिन का जुर्माना ज़्यादा से ज़्यादा कितना कटे?',
        'Not more than that day\'s pay': 'उस दिन की कमाई से ज़्यादा नहीं',
        'The whole fine, even above that day\'s pay': 'पूरा जुर्माना, चाहे उस दिन की कमाई से ज़्यादा हो',
        'Pay %(pay)s, fine %(fine)s: %(cut)s is cut.': 'कमाई %(pay)s, जुर्माना %(fine)s: %(cut)s कटेगा।',
        'For new workers, and those who got their hours from Settings, it is never more than one day\'s pay.':
            'नए मज़दूरों का, और जिन्हें काम का समय सेटिंग्स से मिला है उनका, जुर्माना पहले से एक दिन की कमाई से ज़्यादा नहीं कटता।',
        'Not chosen yet: the whole fine is cut.': 'अभी चुना नहीं। पूरा जुर्माना कटता है।',
        'Late fine above the day\'s pay: %(n)s worker(s)': 'देर का जुर्माना दिन की कमाई से ज़्यादा: %(n)s मज़दूर',
        'Late fine above the day\'s pay: %(who)s': 'देर का जुर्माना दिन की कमाई से ज़्यादा: %(who)s',
        'On some days the fine took more than the worker earned. Look, and say whether it may.':
            'किसी दिन जितना कमाया, जुर्माना उससे ज़्यादा कटा। देखकर बताएँ कि ऐसा हो या नहीं।',
        'Next month, %(month)s': 'अगले महीने से, %(month)s',
        'All months not yet paid': 'सारे महीने जो अभी नहीं दिए',
        'Months already marked paid do not change.': 'जो महीने “दे दिया” हैं वे नहीं बदलते।',
        'A day on which nobody marked attendance is still paid, like a weekly off.': 'जिस दिन हाज़िरी लगी ही नहीं, उस दिन का पैसा मिलता है, जैसे हफ़्ते की छुट्टी का।',
        '%(count)s worker(s) have their own rule. It stays.': '%(count)s मज़दूरों का अपना अलग नियम है। वह वैसा ही रहेगा।',
        'Until you say, they get the full salary even when absent.': 'जब तक आप नहीं बताते, न आने पर भी पूरी तनख़्वाह जुड़ती है।',
        'Choose': 'चुनें',
        'Cut after %(n)s free day(s) a month': 'महीने में %(n)s दिन मुफ़्त, फिर कटता है',
        'Cut by the rules below': 'नीचे के नियम से कटता है',
        'Not chosen yet. Full salary is paid.': 'अभी चुना नहीं। पूरी तनख़्वाह जुड़ती है।',
        'Absent days: %(n)s free in a month, then the day is cut.': 'ग़ैरहाज़िर दिन: महीने में %(n)s मुफ़्त, फिर दिन कटता है।',
        'Absent days: the full salary is paid.': 'ग़ैरहाज़िर दिन: पूरी तनख़्वाह मिलती है।',
        'Absent days are not cut until you choose it on the Payroll screen.': 'ग़ैरहाज़िर दिन अभी नहीं कटते। वेतन वाली स्क्रीन पर चुनें।',
        "Is a monthly worker's absent day cut or paid?": 'महीने वाला न आए तो दिन कटे या नहीं, यह चुनें',
        'Free days off in a month': 'महीने में मुफ़्त दिन',
        'Oldest: %(month)s.': 'सबसे पुराना: %(month)s।',
        'In 3 days: %(what)s has to be finished': '3 दिन बाद आख़िरी दिन: %(what)s',
        'Tomorrow: %(what)s has to be finished': 'कल आख़िरी दिन: %(what)s',
        'Today is the last day: %(what)s': 'आज आख़िरी दिन: %(what)s',
        'Past its last day: %(what)s': 'आख़िरी दिन निकल गया: %(what)s',
        'If it is done, write the day it was finished.': 'काम पूरा हो गया हो तो पूरा होने की तारीख़ लिख दें।',
        'In 3 days the posting ends: %(what)s': '3 दिन बाद तैनाती ख़त्म: %(what)s',
        'Tomorrow the posting ends: %(what)s': 'कल तैनाती ख़त्म: %(what)s',
        'The posting ends today: %(what)s': 'आज तैनाती ख़त्म: %(what)s',
        'The posting has ended: %(what)s': 'तैनाती ख़त्म हो चुकी: %(what)s',
        'Choose where they work next.': 'आगे कहाँ काम करेंगे, वह चुनें।',
        'Attendance is locked that day.': 'उस दिन हाज़िरी नहीं लगेगी।',
        'Whoever comes can still be marked.': 'जो आए उसकी हाज़िरी लग सकती है।',
        'Closed on %(day)s: %(why)s': '%(day)s को छुट्टी: %(why)s',
        'Closed tomorrow: %(why)s': 'कल छुट्टी: %(why)s',
        'Closed today: %(why)s': 'आज छुट्टी: %(why)s',
        '%(what)s: deposit by the 15th': '%(what)s: 15 तारीख़ तक जमा करें',
        'For %(month)s. If it is deposited, there is nothing to do.': '%(month)s का। जमा हो चुका हो तो कुछ नहीं करना।',
        'Minimum wages may have changed today': 'आज से न्यूनतम मज़दूरी बदली हो सकती है',
        'Check the new rate and write it in Settings.': 'नया रेट पता करके सेटिंग्स में लिखें।',
        'Last day not written: %(who)s': 'आख़िरी दिन नहीं लिखा: %(who)s',
        'No pay rate: %(who)s': 'रेट नहीं लिखा: %(who)s',
        'Took more than earned: %(who)s': 'कमाई से ज़्यादा लिया: %(who)s',
        'The same money written twice': 'एक ही पैसा दो बार लिखा गया',
        'Written twice? %(who)s': 'दो बार लिखा गया? %(who)s',
        'Perhaps written twice earlier: %(who)s': 'शायद पहले दो बार लिखा गया: %(who)s',
        '%(sum)s, %(what)s, %(day)s. If it is the same money, cancel one.':
            '%(sum)s, %(what)s, %(day)s। यह एक ही बार का पैसा है तो एक रद्द करें।',
        'Advances above a month of pay: %(who)s': 'पेशगी महीने की कमाई से ज़्यादा: %(who)s',
        'Look at each, and say whether it is right.': 'एक-एक देखें और बताएँ कि सही है या नहीं।',
        'Look at each. Where it is the same money, cancel one.': 'एक-एक देखें। जहाँ एक ही बार का पैसा है, वहाँ एक रद्द करें।',
        'A month may have been paid twice': 'शायद किसी महीने का पैसा दो बार गया',
        'Payments the worker has not confirmed: %(n)s': 'मज़दूर ने नहीं माने: %(n)s भुगतान',
        'No recovery code for a forgotten password': 'पासवर्ड भूलने का रिकवरी कोड नहीं बना',
        '%(n)s things are waiting for you': '%(n)s काम आपके लिए रुके हैं',
        'Press to finish it.': 'दबाकर पूरा करें।',
        'No backup for %(n)s day(s)': '%(n)s दिन से बैकअप नहीं लिया',
        'No backup has been taken yet': 'अभी तक कोई बैकअप नहीं लिया',
        'Database about to close': 'डेटाबेस बंद होने वाला है',
        'In %(n)s days the database closes': '%(n)s दिन में डेटाबेस बंद होगा',
        'Tomorrow the database closes': 'कल डेटाबेस बंद होगा',
        'Today the database closes': 'आज डेटाबेस बंद हो रहा है',
        'The database has closed': 'डेटाबेस बंद हो गया है',
        'Take a backup, and a paid plan at Render. Otherwise every record is erased on %(day)s.':
            'बैकअप लें, और Render पर पैसे वाला प्लान लें। नहीं तो %(day)s को सारा हिसाब मिट जाएगा।',
        'Take a paid plan at Render before %(day)s. After that every record is erased.':
            '%(day)s से पहले Render पर पैसे वाला प्लान लें। उसके बाद सारा हिसाब मिट जाएगा।',
        'If the database is a free one, it is shut on %(shut)s': 'डेटाबेस मुफ़्त वाला है तो %(shut)s को बंद हो जाएगा',
        'On %(erased)s everything in it is erased: workers, attendance, money.':
            '%(erased)s को उसमें रखा सब कुछ मिट जाएगा: मज़दूर, हाज़िरी, पैसा।',
        'First download a backup. Then sign in at dashboard.render.com, open the PostgreSQL database there and choose a paid plan. The records stay where they are.':
            'पहले बैकअप डाउनलोड करें। फिर dashboard.render.com पर लॉगिन करें, वहाँ PostgreSQL वाला डेटाबेस खोलें और पैसे वाला प्लान चुनें। हिसाब वहीं का वहीं रहता है।',
        'Have you taken the paid plan at Render? After this the app will not remind you.':
            'क्या आपने Render पर पैसे वाला प्लान ले लिया है? इसके बाद ऐप याद नहीं दिलाएगी।',
        'The paid plan is taken': 'पैसे वाला प्लान ले लिया',
        'No internet. It is needed to sign in.': 'इंटरनेट नहीं है। लॉगिन करने के लिए इंटरनेट चाहिए।',
        'Only the {n} names on this phone were looked through. The others can be found when the internet is back.':
            'इस फ़ोन पर रखे {n} नामों में ही ढूँढा गया। बाक़ी नाम इंटरनेट आने पर मिलेंगे।',
        'A paid plan was taken for the database': 'डेटाबेस का पैसे वाला प्लान लिया गया',
        'Where your records are kept': 'आपका हिसाब कहाँ रखा है',
        'With Render, since %(day)s.': 'Render कंपनी के सर्वर पर, %(day)s से।',
        'With %(company)s, at least since %(day)s.': '%(company)s कंपनी के सर्वर पर, कम से कम %(day)s से।',
        'In a file on this server, at least since %(day)s.': 'इसी सर्वर की एक फ़ाइल में, कम से कम %(day)s से।',
        'On another server, at least since %(day)s.': 'एक दूसरे सर्वर पर, कम से कम %(day)s से।',
        'A free one is shut after thirty days. This one still works, so it is paid for.':
            'मुफ़्त वाला 30 दिन में बंद हो जाता है। यह उसके बाद भी चल रहा है, यानी पैसे वाला है।',
        'You said that it is paid for.': 'आपने बताया है कि यह पैसे वाला है।',
        'Nothing is erased here after thirty days. But a free one keeps no backup by itself, so take one every week.':
            'यहाँ 30 दिन बाद कुछ नहीं मिटता। पर मुफ़्त वाला अपने आप बैकअप नहीं रखता, इसलिए हर हफ़्ते बैकअप लेते रहें।',
        'If it is lost, so are the records. Take a backup every week.': 'यह ख़राब हुआ तो हिसाब भी जाएगा। हर हफ़्ते बैकअप लेते रहें।',
        'If the server is lost, it is the only copy. Press and download it.': 'सर्वर ख़राब हुआ तो यही कॉपी काम आएगी। दबाकर डाउनलोड करें।',
        'Money given before joining counts now': 'भर्ती से पहले दिया पैसा अब हिसाब में है',
        'It was in no account until now. See Wages Owed.': 'पहले यह किसी हिसाब में नहीं था। “बाक़ी मज़दूरी” देखें।',
        'Signed in on a new phone': 'नए फ़ोन से लॉगिन हुआ',
        'Password changed': 'पासवर्ड बदला गया',
        'If it was not you, change your password now.': 'यह आप नहीं थे तो अभी पासवर्ड बदलें।',
        '%(sum)s written as given to you': 'आपको %(sum)s दिया गया लिखा है',
        'Open it and see that it is right.': 'खोलकर देखें कि सही है या नहीं।',
        '"Gone home" not pressed': '“घर गया” नहीं दबा',
        'Closed days': 'छुट्टी के दिन',
        'Last day of a project': 'प्रोजेक्ट का आख़िरी दिन',
        'End of a posting': 'तैनाती ख़त्म होना',
        'Work left half done': 'अधूरे काम, हर बुधवार',
        "Last month's wages": 'पिछले महीने का वेतन',
        'Wages owed for 15, 30, 45, 60 days': '15, 30, 45, 60 दिन से बाक़ी मज़दूरी',
        'All wages owed, every Monday': 'कुल बाक़ी मज़दूरी, हर सोमवार',
        "The day's account, at 9 pm": 'दिन का हिसाब, रात 9 बजे',
        "The week's account, on Sunday": 'हफ़्ते का हिसाब, रविवार को',
        'PF and ESI deposit': 'PF और ESI जमा',
        'Minimum wage changes': 'न्यूनतम मज़दूरी बदलना',
        'Money given to me': 'मुझे दिया गया पैसा',
        'Backup not taken': 'बैकअप नहीं लिया',
        'New phone, password changed': 'नया फ़ोन, पासवर्ड बदला',
        'Entries waiting on this phone': 'इस फ़ोन में रुकी एंट्री',
        'Safety and backup': 'सुरक्षा और बैकअप',
        'Entries still on this phone: %n': '%n एंट्री अभी इसी फ़ोन में हैं',
        'They go by themselves when the internet is back. Do not remove the app.': 'इंटरनेट आते ही ख़ुद जाएँगी। ऐप हटाएँ नहीं।',
        'The internet is back': 'इंटरनेट आ गया',
        'Open the app to send what is waiting: %n': 'ऐप खोलें, %n एंट्री चली जाएँगी।',
        'Something needs you. Unlock the phone to see it.': 'आपके लिए एक याद है। देखने के लिए फ़ोन खोलें।',
        'As known at %s': '%s तक की जानकारी',
        'This is how a reminder looks': 'याद दिलाने वाला संदेश ऐसा दिखेगा',
        'Press it and the reminders screen opens.': 'इसे दबाएँ, यही स्क्रीन खुलेगी।',
        'Reminders on the phone': 'फ़ोन याद दिलाए',
        'Shall the phone remind you?': 'फ़ोन आपको याद दिलाए?',
        'Attendance not marked, wages owed, backup: also when the app is closed.': 'हाज़िरी बाक़ी, मज़दूरी बाक़ी, बैकअप: ऐप बंद हो तब भी।',
        'Not now': 'अभी नहीं',
        'Turn on': 'चालू करें',
        'Turn off all': 'सब बंद करें',
        'Show one now': 'अभी एक दिखाओ',
        'Reminders are on': 'याद दिलाना चालू है',
        'Reminders are off': 'याद दिलाना बंद है',
        'The phone does not allow this app to show messages.': 'फ़ोन ने इस ऐप के संदेश रोक रखे हैं।',
        'Open the phone settings': 'फ़ोन की सेटिंग खोलें',
        'This works only in the Android app. A browser cannot remind you when it is closed.': 'यह सिर्फ़ Android ऐप में चलता है। ब्राउज़र बंद होने पर याद नहीं दिला सकता।',
        'This app is old. Install the new one, then reminders will work.': 'यह ऐप पुरानी है। नई ऐप डालें, तब याद दिलाना चलेगा।',
        "Quiet from 9 at night to 8 in the morning. Only the day's account comes at 9.": 'रात 9 से सुबह 8 तक कोई संदेश नहीं। सिर्फ़ दिन का हिसाब रात 9 बजे आता है।',
        'What to remind of': 'किस बात की याद दिलाए',
        'as of {t}': '{t} तक की जानकारी',
        'No internet. This was not saved. Do it again when the internet is back.':
            'इंटरनेट नहीं है। यह सेव नहीं हुआ। इंटरनेट आने पर फिर से करें।',
        'At work now': 'काम पर',
        'Add transaction': 'लेन-देन जोड़ें',
        'Add closed day': 'छुट्टी जोड़ें',
        'Mark %n %s absent for this date?':
            'इस तारीख़ के लिए %n %s को ग़ैरहाज़िर लगाना है?',
        'Mark %n %s on leave for this date?':
            'इस तारीख़ के लिए %n %s को छुट्टी पर लगाना है?',
        # Leave types, stored in English on the record. 'Paid' and 'Unpaid'
        # are deliberately absent: 'Paid' is already the payroll status
        # ('दे दिया') and a second entry would silently overwrite it.
        'Casual': 'आम',
        'Sick': 'बीमारी',
        'Earned': 'जमा की हुई',
        'Nothing recorded for this date.': 'इस तारीख़ का कोई रिकॉर्ड नहीं।',
        'cancelled': 'रद्द',
        'Press and hold a worker to mark several at once.':
            'एक साथ कई की हाज़िरी लगाने के लिए किसी मज़दूर को दबाकर रखें।',
        'Saved on this phone. Will upload when internet returns.':
            'इस फ़ोन में सेव हो गया। इंटरनेट आते ही अपने-आप भेज दिया जाएगा।',
        'No internet. Attendance saved on this phone and will upload automatically.':
            'इंटरनेट नहीं है। हाज़िरी इस फ़ोन में सेव हो गई और अपने-आप भेज दी जाएगी।',

        # --- workers ------------------------------------------------------
        'Add Worker': 'मज़दूर जोड़ें',
        'Total Workers': 'कुल मज़दूर',
        'Worker ID': 'मज़दूर आईडी',
        'Full Name': 'पूरा नाम',
        'Phone': 'फ़ोन',
        'Department': 'विभाग',
        'Joining Date': 'भर्ती की तारीख़',
        'Daily Wage': 'दिहाड़ी', 'Daily wage': 'दिहाड़ी',
        'Monthly Salary': 'महीने की तनख़्वाह',
        'Active': 'चालू',
        'Inactive': 'काम पर नहीं',
        'Previous': 'पिछला',
        'Next': 'अगला',

        # --- money and payroll --------------------------------------------
        'Salary': 'तनख़्वाह',
        'Daily salary': 'एक दिन की तनख़्वाह',
        'Advance': 'पेशगी',
        # The small box over the list of workers.
        'Advances this month:': 'इस महीने पेशगी:',
        'Or type the amount (₹)': 'या रक़म लिखें (₹)',
        'Save %(sum)s as an advance': '%(sum)s पेशगी लिखें',
        'Save %(sum)s as wages paid': '%(sum)s मज़दूरी लिखें',
        'Another day or type': 'दूसरी तारीख़ या किस्म',
        'Bonus': 'इनाम',
        'Deduction': 'कटौती',
        'Deductions': 'कटौतियाँ',
        'Net Payable': 'देने योग्य रक़म',
        'Gross Pay': 'कुल रक़म',
        'Total Deduction': 'कुल कटौती',
        'Paid': 'दे दिया',
        'Pending': 'बाक़ी',
        'Overtime': 'ओवरटाइम',
        'Generate Payroll': 'वेतन बनाएँ',
        'Payroll Preview': 'वेतन की झलक',
        'Payslip': 'तनख़्वाह पर्ची',
        'Salary Calculation': 'तनख़्वाह का हिसाब',
        'How this was calculated': 'यह हिसाब कैसे लगा',

        # --- payslip --------------------------------------------------------
        'PAYSLIP': 'तनख़्वाह पर्ची',
        'Building PDF…': 'PDF बन रही है…',
        'Payroll Department': 'वेतन विभाग',
        'PAID': 'दे दिया',
        'PENDING': 'बाक़ी',
        'Attendance Summary': 'हाज़िरी का ब्योरा',
        'Pay Breakdown': 'रक़म का ब्योरा',
        'Daily Rate': 'दिहाड़ी',
        '/ day': '/ दिन',
        'day': 'दिन',
        'Full Days': 'पूरे दिन',
        'Half Days': 'आधे दिन',
        'Pro-Rata Days': 'हिस्से के दिन',
        'Paid Absent Days': 'ग़ैरहाज़िरी के भुगतान वाले दिन',
        'Leave Days': 'छुट्टी के दिन',
        'extra': 'अतिरिक्त',
        'Worked Hours': 'काम के घंटे',
        'hrs': 'घंटे',
        'Hourly Rate': 'घंटे का रेट',
        '/ hr': '/ घंटा',
        'Project Rate': 'ठेके की रक़म',
        'Base Pay': 'मूल रक़म',
        'Closed Day Bonus': 'छुट्टी के दिन का इनाम',
        'min': 'मिनट',
        'Bonus / Extra Payments': 'इनाम / अतिरिक्त भुगतान',
        'Leave Deduction': 'छुट्टी की कटौती',
        '%(n)s day(s) beyond balance': '%(n)s दिन बची छुट्टी से ज़्यादा',
        'Late Deduction': 'देर से आने की कटौती',
        'Project Delay Penalty': 'प्रोजेक्ट देरी की कटौती',
        'Advances / Loans / Recoveries': 'पेशगी / क़र्ज़ / वसूली',
        'Leave Balance (since joining)': 'छुट्टी का हिसाब (भर्ती से अब तक)',
        'Quota/mo': 'महीने का हक़',
        'Carried': 'आगे बढ़ी',
        'Used': 'ली गई',
        'Remaining': 'बची',
        'Transactions This Month': 'इस महीने के लेन-देन',
        'Closed Day Bonus Breakdown': 'छुट्टी के इनाम का ब्योरा',
        # --- the salary calculation table (payslip and worker report) ------
        'Joining date': 'भर्ती की तारीख़',
        'Monthly fixed salary': 'महीने की तय तनख़्वाह',
        'Calculation basis': 'हिसाब का आधार',
        'Daily salary (exact)': 'एक दिन की तनख़्वाह (पूरी)',
        'Daily salary (rounded)': 'एक दिन की तनख़्वाह (गोल की हुई)',
        'Total calendar days': 'महीने के कुल दिन',
        'Eligible salary days': 'तनख़्वाह वाले दिन',
        'Present days': 'हाज़िर दिन',
        'Absent days': 'ग़ैरहाज़िर दिन',
        'Paid leave allowance': 'मिलने वाली छुट्टी',
        'Paid leave used': 'ली गई छुट्टी',
        'Unpaid leave': 'बिना तनख़्वाह की छुट्टी',
        'Total deduction days': 'कटौती वाले कुल दिन',
        'Deduction rate': 'कटौती का रेट',
        'Total salary deduction': 'कुल तनख़्वाह कटौती',
        'Gross eligible salary': 'कुल बनने वाली तनख़्वाह',
        'Final net payable salary': 'आख़िर में देने योग्य तनख़्वाह',
        'days': 'दिन',
        # salary.LABELS — the policy wording shown on the slip and in settings
        'Fixed days': 'तय दिन',
        'Actual calendar days': 'महीने के असली दिन',
        'No rounding': 'गोल नहीं करना',
        'Nearest rupee': 'नज़दीकी रुपए तक',
        'Always round up': 'हमेशा ऊपर',
        'Always round down': 'हमेशा नीचे',
        'Calendar days from joining date': 'भर्ती की तारीख़ से कैलेंडर के दिन',
        'Actual attendance since joining': 'भर्ती के बाद की असली हाज़िरी',
        'Monthly salary minus deductions': 'महीने की तनख़्वाह में से कटौती',
        'Daily rate x payable days': 'दिहाड़ी × देने योग्य दिन',
        # Words the Hindi screens were still showing in English. Found by
        # tools/ux/hindi_gaps.py, which reads every screen in Hindi and
        # reports the runs of Latin text left on it — 148 of them, of which
        # 19 already had a Hindi form that the template was not asking for
        # (it printed the dictionary key instead of looking it up) and the
        # rest, below, had none.
        # Half-translated sentences read worse than either language on its
        # own — "Generate payroll for नवंबर" was the month translated inside
        # an English sentence. The whole sentence is one unit now, with the
        # month substituted, so Hindi can put the month where Hindi puts it:
        # before the verb, not after it.
        'Generate payroll for %(month)s': '%(month)s की तनख़्वाह बनाएँ',
        'Record advances, loans, bonuses and deductions for '
        '%(month)s %(year)s.':
            '%(month)s %(year)s के लिए पेशगी, क़र्ज़, बोनस और कटौती दर्ज करें।',

        'Last day': 'आख़िरी दिन',
        'Back since': 'किस दिन से वापस',
        'Left. Last day: %(day)s': 'काम छोड़ दिया। आख़िरी दिन: %(day)s',
        'Left. Which was the last day?': 'काम छोड़ दिया। आख़िरी दिन कौन सा था?',
        'Until you write it, the monthly salary goes on being added.':
            'जब तक यह नहीं लिखेंगे, महीने की तनख़्वाह जुड़ती रहेगी।',
        'Their salary is still being added. Write their last day.':
            'तनख़्वाह अब भी जुड़ रही है। आख़िरी दिन लिखें।',
        'Write last day': 'आख़िरी दिन लिखें',
        'Last Day': 'आख़िरी दिन', 'Back at Work': 'काम पर वापस',
        'Reactivate Worker': 'मज़दूर काम पर वापस आया',
        'Mark as active again': 'फिर से सक्रिय कर दें',
        'End Assignment': 'तैनाती ख़त्म करें',
        'Mark Read': 'पढ़ा हुआ चिह्नित करें',
        'Mark Unread': 'अनपढ़ा चिह्नित करें',
        'Disable': 'बंद करें',
        'Generate': 'बनाएँ',
        'Rounded on': 'पूर्णांकन कहाँ लगे',
        'Add Worker - SmartWorker': 'मज़दूर जोड़ें - SmartWorker',
        'Edit Worker - SmartWorker': 'मज़दूर में बदलाव - SmartWorker',
        'Example: 2 free leaves, then ₹500 per extra leave day':
            'उदाहरण: 2 छुट्टियाँ मुफ़्त, उसके बाद हर छुट्टी पर ₹500',

        # Statutory deductions — ESI, PF, a welfare fund.
        'Statutory deductions': 'क़ानूनी कटौतियाँ',
        'ESI, PF or a welfare fund. Nothing is deducted until you add a '
        'rule and switch it on.':
            'ESI, PF या कल्याण कोष। जब तक आप नियम जोड़ कर चालू नहीं करते, '
            'कोई कटौती नहीं होती।',
        'Name on the payslip': 'पर्ची पर नाम',
        "Worker's share %": 'मज़दूर का हिस्सा %',
        "Employer's share %": 'मालिक का हिस्सा %',
        'Wage figure (₹)': 'तनख़्वाह की सीमा (₹)',
        'What that figure means': 'उस सीमा का मतलब',
        'No limit': 'कोई सीमा नहीं',
        'Above it, nothing is deducted (ESI)':
            'उससे ऊपर कुछ नहीं कटेगा (ESI)',
        'Take the % of this much only (PF)':
            '% सिर्फ़ इतनी रक़म पर लगेगा (PF)',
        'Deduct this from pay': 'यह तनख़्वाह से काटें',
        'Add a deduction': 'कटौती जोड़ें',

        # The minimum wage floor. The employer's own figures, because the
        # state notifies them by category and they change twice a year.
        # The owner's own backup. The free database it runs on is deleted
        # thirty days after it is created, with no backup of any kind.
        'Take a backup': 'बैकअप लें',
        'Your whole wage record as spreadsheets you keep yourself — '
        'workers, attendance, payments, payroll. Take one every week and '
        'keep it somewhere safe.':
            'आपकी पूरी मज़दूरी का हिसाब स्प्रेडशीट में, आपके ही पास — '
            'मज़दूर, हाज़िरी, भुगतान, तनख़्वाह। हर हफ़्ते एक लें और '
            'सुरक्षित जगह रखें।',
        "It holds your workers' names, phone numbers and bank details, so "
        'look after the file. Passwords and photographs are not in it.':
            'इसमें आपके मज़दूरों के नाम, फ़ोन नंबर और बैंक की जानकारी है, '
            'इसलिए फ़ाइल सँभाल कर रखें। पासवर्ड और फ़ोटो इसमें नहीं हैं।',
        'Download a backup': 'बैकअप डाउनलोड करें',
        'The app on this phone': 'पूरा ऐप इस फ़ोन में',
        'The main screens, and every worker\'s page, account, attendance and payslip, open from the phone with no internet too. The report and the ID card need internet the first time. What is new comes by itself.': 'मुख्य स्क्रीन, और हर मज़दूर का पेज, खाता, हाज़िरी और पर्ची फ़ोन से ही खुलते हैं, इंटरनेट न हो तब भी। रिपोर्ट और आईडी कार्ड पहली बार इंटरनेट से खुलेंगे। नया हिसाब अपने आप आता है।',
        'Not here yet. Keep the app open for a few minutes with internet.': 'अभी नहीं आया। इंटरनेट के साथ ऐप कुछ मिनट खुला रखें।',
        'Coming: {n} of {all} screens': 'आ रहा है: {all} में से {n} स्क्रीन',
        'Screens: {n}, photos: {p}. Newest: {t}': '{n} स्क्रीन और {p} फ़ोटो। सबसे नया: {t}',
        'Copies on this phone': 'इस फ़ोन में रखी कॉपी',
        'Made by itself once a day, the last three days. They go if the phone is lost, so send one away every week.': 'रोज़ एक बार अपने आप बनती है, पिछले तीन दिन की। फ़ोन खोया तो ये भी जाएँगी, इसलिए हफ़्ते में एक बार बाहर भेजें।',
        'Download': 'डाउनलोड करें',
        'Kept by the app itself. Choose the newest.': 'ऐप ने ख़ुद रखी हैं। सबसे नई चुनें।',
        'Your old records are on this phone': 'आपका पुराना हिसाब इस फ़ोन में है',
        'Copy of:': 'कॉपी इस दिन की:',
        'Bring them back first, then add workers. Do not log out before that: the copy would be erased.':
            'पहले इसे वापस लाएँ, फिर मज़दूर जोड़ें। उससे पहले लॉगआउट न करें, वरना यह कॉपी मिट जाएगी।',
        'Bring the old records back': 'पुराना हिसाब वापस लाएँ',
        'Send': 'भेजें',
        'No internet. This is the copy from {t}.': 'इंटरनेट नहीं है। यह {t} की कॉपी है।',
        'Load a backup back in': 'बैकअप वापस डालें',
        'Delete this account for good': 'खाता हमेशा के लिए मिटाएँ',
        'This cannot be undone. Nobody can bring it back, not even us.':
            'यह वापस नहीं हो सकता। इसे कोई वापस नहीं ला सकता, हम भी नहीं।',
        'What will be deleted': 'क्या-क्या मिट जाएगा',
        'Attendance entries, all': 'सारी हाज़िरी',
        'Other logins (staff and workers)': 'बाक़ी लॉगिन (मुंशी, मुकादम, मज़दूर)',
        'Your own login, all photographs and all settings go too.':
            'आपका अपना लॉगिन, सारी फ़ोटो और सारी सेटिंग्स भी मिट जाएँगी।',
        '%(money)s is still owed to %(n)s worker(s). After this there will be no record of it.':
            '%(n)s मज़दूरों का %(money)s अभी बाक़ी है। इसके बाद उसका कोई हिसाब नहीं बचेगा।',
        'First keep a copy': 'पहले एक कॉपी रख लें',
        'Indian rules make you keep attendance and wage registers for three years. With this file you can also load everything back into a new account.':
            'नियम के हिसाब से हाज़िरी और मज़दूरी का रजिस्टर तीन साल रखना आपकी ज़िम्मेदारी है। इसी फ़ाइल से आप नए खाते में हिसाब वापस भी डाल सकते हैं।',
        'Delete everything': 'सब कुछ मिटाएँ',
        'Write this number below: %(n)s': 'यह नंबर नीचे लिखें: %(n)s',
        'Number from above': 'ऊपर वाला नंबर',
        'Your password': 'आपका पासवर्ड',
        'Yes, delete it all for good': 'हाँ, सब हमेशा के लिए मिटा दें',
        'No, keep my account': 'नहीं, खाता रहने दें',
        'Account deleted': 'खाता मिट गया',
        'Your business and everything in it is gone from the app.':
            'आपका कारोबार और उसका सारा हिसाब ऐप से मिट गया है।',
        'If you kept the backup file, make a new account to load it back.':
            'बैकअप की फ़ाइल रखी है तो नया खाता बनाकर उसे वापस डाल सकते हैं।',
        'Go to sign in': 'लॉगिन पर जाएँ',
        'For when the old data is gone and this account is empty':
            'जब पुराना हिसाब चला गया हो और यह खाता ख़ाली हो',
        'Nothing can be loaded here': 'यहाँ कुछ नहीं डाला जा सकता',
        'This business already has %(n)s worker(s). A backup only goes into an empty account, so that nothing you have now is overwritten or doubled.':
            'इस खाते में पहले से %(n)s मज़दूर हैं। बैकअप सिर्फ़ ख़ाली खाते में जाता है, ताकि आपका मौजूदा हिसाब न मिटे और न दुगना हो।',
        'Your data is safe. You do not need this now.':
            'आपका हिसाब सही है। अभी इसकी ज़रूरत नहीं है।',
        'Choose the backup zip': 'बैकअप की zip फ़ाइल चुनें',
        'It is called smartworker-backup with a date, in Downloads. Do not open or change it first.':
            'इसका नाम smartworker-backup और तारीख़ है, Downloads में मिलेगी। इसे पहले खोलें या बदलें नहीं।',
        'See what is in it': 'देखें इसमें क्या है',
        'Nothing is loaded yet. You will be asked first.':
            'अभी कुछ नहीं डलेगा। पहले आपसे पूछा जाएगा।',
        'Is this the right backup?': 'क्या यही सही बैकअप है?',
        'Backup taken on': 'बैकअप कब लिया',
        'Last attendance in it': 'इसमें आख़िरी हाज़िरी',
        'Attendance entries': 'हाज़िरी के दिन',
        'Payments and advances': 'भुगतान और एडवांस',
        'Payroll months': 'वेतन के महीने',
        'Anything entered after that day is not in it.':
            'उस दिन के बाद लिखा हुआ कुछ भी इसमें नहीं है।',
        'Photographs do not come back. Staff logins come back without passwords, and you will set new ones.':
            'फ़ोटो वापस नहीं आएँगी। मुंशी और मुकादम के लॉगिन बिना पासवर्ड के आएँगे, नए पासवर्ड आप रखेंगे।',
        'Yes, load this one': 'हाँ, यही डालें',
        'No, choose another': 'नहीं, दूसरी चुनें',

        'Minimum wage': 'न्यूनतम मज़दूरी',
        'Your state notifies these, by category, and they change. Enter '
        'your own figures. A wage below the floor is flagged when you save '
        'a worker — never refused.':
            'ये आपका राज्य श्रेणी के हिसाब से तय करता है और ये बदलती रहती '
            'हैं। अपने आँकड़े भरें। इससे कम मज़दूरी पर मज़दूर सेव करते वक़्त '
            'चेतावनी मिलेगी — रोका नहीं जाएगा।',
        'Every worker': 'हर मज़दूर',
        'Per day (₹)': 'प्रति दिन (₹)',
        'Per month (₹)': 'प्रति महीना (₹)',
        'Hours in your working day': 'आपके काम के दिन में घंटे',
        'Only used to judge an hourly rate against the daily floor.':
            'सिर्फ़ घंटे की दर को दिन की न्यूनतम दर से जाँचने के लिए।',
        'Which workers': 'कौन से मज़दूर',
        'Empty: every worker': 'ख़ाली: हर मज़दूर',
        'A designation you already use, such as Helper or Operator. A floor set for a designation is used instead of the one for every worker.':
            'वही पद जो आप पहले से लिखते हैं, जैसे हेल्पर या ऑपरेटर। जिस पद '
            'के लिए दर तय है, उसके लिए हर मज़दूर वाली दर की जगह वही लगेगी।',
        'Set a minimum wage': 'न्यूनतम मज़दूरी तय करें',
        # Goes inside a warning, so it has to be Hindi before it is slotted
        # in: a flash is translated by its shape and the slots are copied
        # across as they stand.
        'every worker': 'हर मज़दूर',

        # Half-translated sentences: a Hindi month glued to an English
        # tail, which reads worse than either language on its own.
        '%(month)s %(year)s — nothing is saved yet':
            '%(month)s %(year)s — अभी कुछ सेव नहीं हुआ',

        # The change log on the settings screen. Only the names that were
        # not already in this table: 'Salary basis', 'Absence deduction',
        # 'Calculation method', 'Mid-month joining', 'Paid leave',
        # 'Leave carry-forward', 'Rounded on', 'On' and 'Off' are all here
        # already, from the policy screens that use the same words —
        # test_i18n refuses a second copy, and it is right to: two
        # spellings of one setting is how a screen ends up calling the
        # same thing two things.
        'Days in a month': 'महीने में दिन',
        'Paid leave days a month': 'महीने में पेड छुट्टी के दिन',
        'Deduction per day': 'प्रति दिन कटौती',

        # The scanner, when the camera will not open. Each cause gets the
        # advice that fits it: "allow camera access" is no use to a phone
        # with no camera, or one where another app holds it.
        'Camera permission was refused. Allow the camera in your phone '
        'settings, or type the ID below.':
            'कैमरे की इजाज़त नहीं मिली। फ़ोन की सेटिंग्स में कैमरा चालू करें, '
            'या नीचे ID टाइप करें।',
        'No camera this app can use. Type the ID below instead.':
            'इस ऐप के लिए कोई कैमरा नहीं है। नीचे ID टाइप कर दें।',
        'Another app is using the camera. Close it and try again, or type '
        'the ID below.':
            'कैमरा किसी दूसरे ऐप के पास है। उसे बंद करके फिर कोशिश करें, '
            'या नीचे ID टाइप करें।',
        'That camera could not be opened. Try the other camera, or type '
        'the ID below.':
            'यह कैमरा नहीं खुल सका। दूसरा कैमरा आज़माएँ, या नीचे ID टाइप करें।',
        'The camera only works on a secure connection. Type the ID below '
        'instead.':
            'कैमरा सिर्फ़ सुरक्षित कनेक्शन पर चलता है। नीचे ID टाइप कर दें।',
        'The camera could not be started. Type the ID below instead.':
            'कैमरा चालू नहीं हो सका। नीचे ID टाइप कर दें।',
        'Not reading? Wipe the card and hold it still — or type the ID '
        'below.':
            'पढ़ नहीं रहा? कार्ड पोंछें और सीधा पकड़ें — या नीचे ID टाइप करें।',

        # The small page that replaces Flask's white 400/404/500.
        'That screen does not exist.': 'ऐसा कोई स्क्रीन नहीं है।',
        'The address may be mistyped, or what it pointed at has been '
        'removed.':
            'पता ग़लत लिखा हो सकता है, या जो चीज़ वहाँ थी वो हटा दी गई है।',
        'That photo is too big to upload.':
            'यह तस्वीर अपलोड के लिए बहुत बड़ी है।',
        'Take it again at a lower size, or choose a smaller file.':
            'छोटे साइज़ में दोबारा लें, या कोई छोटी फ़ाइल चुनें।',
        'Something went wrong at our end.':
            'हमारी तरफ़ से कुछ गड़बड़ हो गई।',
        'Nothing was saved. Please try again in a moment.':
            'कुछ भी सेव नहीं हुआ। थोड़ी देर बाद दोबारा कोशिश करें।',
        'Back to the app': 'ऐप पर वापस',

        # The rounding option, which governs every pay type and not only
        # the monthly salary it used to be filed under.
        'Applies to every pay type — monthly, daily, hourly and project — and to overtime, deductions and closed day bonus.':
            'हर तरह की तनख़्वाह पर लागू — महीना, दिहाड़ी, घंटा और ठेका — और '
            'ओवरटाइम, कटौती व बंदी के बोनस पर भी।',

        # Whether the rounding lands on the daily rate or on the month.
        'Round the rate or the month': 'दिहाड़ी गोल करें या महीने का कुल',
        'Round the daily rate, then multiply':
            'दिहाड़ी को गोल करके दिनों से गुणा करें',
        "Round the month's total, not the daily rate":
            'दिहाड़ी पूरी रखें, महीने का कुल गोल करें',
        'A whole-rupee daily rate rarely multiplies back to the salary: '
        '₹885 × 26 is ₹23,010, not ₹23,000. Rounding the month instead keeps '
        'the days adding up.':
            'पूरे रुपये की दिहाड़ी को दिनों से गुणा करने पर तनख़्वाह वापस नहीं '
            'मिलती: ₹885 × 26 = ₹23,010, ₹23,000 नहीं। महीने का कुल गोल करने पर '
            'दिनों का जोड़ सही बैठता है।',

        # What a day with no attendance entry at all is worth.
        'Days nobody marked': 'जिन दिनों की हाज़िरी नहीं लगी',
        'Paid, like a normal working day': 'पूरा पैसा, आम काम के दिन की तरह',
        'Counted as absent': 'ग़ैरहाज़िर गिने जाएँगे',
        'A day with no attendance entry at all — neither present nor absent. '
        'Days still to come, days before joining and days the plant was shut '
        'are never counted.':
            'वो दिन जिस पर कोई एंट्री ही नहीं — न हाज़िर, न ग़ैरहाज़िर। आने वाले '
            'दिन, भर्ती से पहले के दिन, और जिन दिनों प्लांट बंद था, वो कभी नहीं '
            'गिने जाते।',

        # --- worker profile report -----------------------------------------
        'Worker Report': 'मज़दूर की रिपोर्ट',
        'Profile Report': 'प्रोफ़ाइल रिपोर्ट',
        'Personal & Employment Details': 'निजी और नौकरी की जानकारी',
        'Joined': 'भर्ती',
        'Pay Type': 'मज़दूरी का तरीक़ा',
        'Current Assignment': 'अभी कहाँ लगे हैं',
        'Project': 'प्रोजेक्ट',
        'Site': 'साइट',
        'Task': 'काम',
        'Since': 'कब से',
        'Not currently assigned.': 'अभी कहीं नहीं लगे हैं।',
        'Leave Balance': 'छुट्टी का हिसाब',
        'Monthly Quota': 'महीने का हक़',
        'Accrued (since joining)': 'जमा हुई (भर्ती से)',
        'Manual Adjustments': 'हाथ से किए बदलाव',
        'Used This Month': 'इस महीने ली गई',
        'Available Balance': 'बची हुई छुट्टी',
        'Leave policy not applicable.': 'छुट्टी का नियम लागू नहीं है।',
        'Project & Site History': 'प्रोजेक्ट और साइट का इतिहास',
        'Project / Site': 'प्रोजेक्ट / साइट',
        'From': 'से',
        'To': 'तक',
        'Days': 'दिन',
        'No project or site assignments recorded.':
            'किसी प्रोजेक्ट या साइट पर लगने का रिकॉर्ड नहीं है।',
        'Promotions & Modification History': 'तरक़्क़ी और बदलावों का इतिहास',
        'Change': 'बदलाव',
        'Details': 'ब्योरा',
        'No modifications recorded since joining.':
            'भर्ती के बाद से कोई बदलाव दर्ज नहीं है।',
        'Attendance & Pay — Last 6 Months': 'हाज़िरी और मज़दूरी — पिछले 6 महीने',
        'Month': 'महीना',
        'Net Pay': 'देने योग्य रक़म',
        'P = Present, L = Late, A = Absent, Lv = Leave. Net pay includes '
        'overtime, transactions and deductions.':
            'हा = हाज़िर, दे = देर से, ग़ै = ग़ैरहाज़िर, छु = छुट्टी। देने योग्य रक़म में '
            'ओवरटाइम, लेन-देन और कटौतियाँ शामिल हैं।',
        'No attendance history yet.': 'अभी हाज़िरी का कोई इतिहास नहीं है।',
        'OT': 'ओवरटाइम',
        'Daily': 'दिहाड़ी',
        'Monthly': 'महीनेवार',
        'Hourly': 'घंटेवार',
        # TRANSACTION_TYPE_LABELS in routes.py
        'Advance Salary': 'पेशगी तनख़्वाह',
        'Loan': 'क़र्ज़',
        'Cash Advance': 'नक़द पेशगी',
        'Recovery': 'वसूली',
        'Extra Payment': 'अतिरिक्त भुगतान',
        'Incentive': 'प्रोत्साहन राशि',
        'Refreshment Allowance': 'नाश्ते का भत्ता',
        # Wages themselves being paid, as against an advance on them. The
        # distinction is the whole point of the type, so the Hindi has to
        # carry it too: पेशगी is money taken early, this is the मज़दूरी.
        'Wages Paid': 'मज़दूरी दी गई',
        # 'Deducted from pay' and 'Added to pay', the other two optgroups,
        # are already in this table further down.
        'Settles wages owed': 'बाक़ी मज़दूरी चुकाता है',
        # PAYMENT_MODE_LABELS in routes.py
        'Cash': 'नक़द',
        'UPI': 'UPI',
        'Bank Transfer': 'बैंक ट्रांसफ़र',
        'Cheque': 'चेक',
        'Paid by': 'कैसे दिया',
        'Reference': 'संदर्भ',
        'Ref': 'संदर्भ',
        'UTR / cheque no.': 'UTR / चेक नं.',
        'UTR / cheque': 'UTR / चेक',
        'Not recorded': 'दर्ज नहीं',
        'Advances': 'पेशगी',
        'Wages Paid This Month': 'इस महीने दी गई मज़दूरी',
        'Wages paid this month': 'इस महीने दी गई मज़दूरी',
        'Wages paid': 'दी गई मज़दूरी',
        "Wages Paid does not change the month's net — it records money handed over against what is owed.":
            'मज़दूरी दी गई से महीने की रक़म नहीं बदलती — यह सिर्फ़ दर्ज करता है कि '
            'बाक़ी के बदले कितना पैसा दिया गया।',
        # Part settlement — payroll screen and the running account
        'Part Paid': 'कुछ दिया',
        'Part paid': 'कुछ दिया',
        'The other %(amount)s is paid too': 'बाक़ी %(amount)s भी दे दिया',
        'Took more than they earned': 'कमाई से ज़्यादा ले चुके',
        'Bring it back': 'फिर से चालू करें',
        'Saving…': 'सेव हो रहा है…',
        'Marking as read…': 'पढ़ा हुआ मान रहे हैं…',
        'Working it out…': 'हिसाब लग रहा है…',
        'Opening…': 'खुल रहा है…',
        'Cancel this entry': 'यह एंट्री रद्द करें',
        '%(n)s took more than they earned': '%(n)s मज़दूर कमाई से ज़्यादा ले चुके हैं',
        'To be worked off, or to come back.': 'यह पैसा काम से कटेगा, या वापस लेना है।',
        'Took more than earned': 'कमाई से ज़्यादा लिया',
        'No work': 'काम नहीं',
        'Record a payment': 'भुगतान दर्ज करें',
        'Record a part payment for': 'इनके लिए आंशिक भुगतान दर्ज करें',
        'Total paid for this month (₹)': 'इस महीने का कुल दिया गया (₹)',
        'still owed': 'अभी बाक़ी',
        # The running account and the company-wide dues screen
        'Wages Owed': 'बाक़ी मज़दूरी',
        'Total still owed': 'कुल बाक़ी',
        'workers waiting': 'मज़दूरों का बाक़ी है',
        'Unpaid since': 'इस महीने से बाक़ी',
        'months open': 'महीने बाक़ी',
        'since': 'से',
        'Open account': 'खाता खोलें',
        'Payment details on file': 'भुगतान की जानकारी दर्ज है',
        'No bank or UPI on file': 'बैंक या UPI दर्ज नहीं',
        'No bank account or UPI id is on file for %(n)s worker(s) owed money.':
            '%(n)s मज़दूरों का पैसा बाक़ी है लेकिन उनका बैंक खाता या UPI दर्ज नहीं है।',
        'Nothing is owed. Every month is settled.':
            'कुछ बाक़ी नहीं। हर महीना चुकता है।',
        'Showing the first': 'पहले',
        'workers by joining date. The totals below cover only those.':
            'मज़दूर दिखाए जा रहे हैं (भर्ती की तारीख़ से)। नीचे का जोड़ इन्हीं का है।',
        'Settled on the payroll screen': 'तनख़्वाह स्क्रीन से चुकाया गया',
        'Paid in': 'दिया गया',
        'counted against this month': 'इस महीने के बाक़ी में गिना गया',
        'part of': 'इसमें से',
        'See what is owed': 'देखें क्या बाक़ी है',
        'How payments are counted': 'भुगतान कैसे गिना जाए',
        'When a worker is owed several months and is given an amount, this decides which month it clears. It changes nothing about what anyone is owed in total — only which month shows the arrears.':
            'जब किसी मज़दूर के कई महीने बाक़ी हों और उसे कोई रक़म दी जाए, तो यह तय '
            'करता है कि वह किस महीने का हिसाब चुकाएगी। किसी का कुल बाक़ी इससे नहीं '
            'बदलता — सिर्फ़ यह बदलता है कि बाक़ी किस महीने पर दिखे।',
        'Against the month it was paid in': 'जिस महीने में दिया, उसी महीने में',
        'An amount handed over in October counts against October. Suits a business that settles one month at a time.':
            'अक्टूबर में दी गई रक़म अक्टूबर के हिसाब में जाएगी। उस कारोबार के लिए ठीक '
            'है जो एक-एक महीना चुकाता है।',
        'Against the oldest unpaid month first': 'सबसे पुराने बाक़ी महीने में पहले',
        'An amount handed over in October clears August first, then September. Suits a business that pays off arrears as cash allows.':
            'अक्टूबर में दी गई रक़म पहले अगस्त का हिसाब चुकाएगी, फिर सितम्बर का। उस '
            'कारोबार के लिए ठीक है जो पैसा आने पर पुराना बाक़ी चुकाता है।',
        # Confirming money was received
        'Confirm I received this': 'पुष्टि करें कि यह मुझे मिला',
        'Write: handed over in person': 'लिख दें: हाथ में दे दिए',
        'Confirmed received': 'मिलने की पुष्टि हुई',
        'Confirmed received by the worker': 'मज़दूर ने मिलने की पुष्टि की',
        'Handed over in person': 'सामने दिया गया',
        'Not yet confirmed': 'अभी पुष्टि नहीं हुई',
        'Worker confirms receipt': 'मज़दूर मिलने की पुष्टि करता है',
        '%t of %a recorded. Hand the phone over — does the worker confirm receiving it?':
            '%t: %a दर्ज हो गया। फ़ोन मज़दूर को दें — क्या पैसा मिल गया?',
        'Receipt confirmed by the worker.': 'मज़दूर ने पैसा मिलने की पुष्टि कर दी।',
        'Could not confirm that payment.': 'इस भुगतान की पुष्टि नहीं हो पाई।',
        'No connection — the confirmation was not saved.': 'इंटरनेट नहीं है — पुष्टि सेव नहीं हुई।',
        'Everybody is marked already. Nothing was changed.': 'सबकी हाज़िरी पहले से लगी है। कुछ नहीं बदला।',
        'Please enter a valid 10-digit mobile number.': 'कृपया 10 अंकों का सही मोबाइल नंबर डालें।',
        'Password must be at least 8 characters.': 'पासवर्ड कम से कम 8 अक्षरों का होना चाहिए।',
        'My Account': 'मेरा खाता',
        # Stored enum values shown with .title() in templates
        'Holiday': 'त्योहार/छुट्टी',
        'Weather': 'मौसम',
        'Emergency': 'आपात',
        'Maintenance': 'मरम्मत',
        'Completed': 'पूरा हुआ',
        'On_hold': 'रुका हुआ',
        'No pay rate': 'मज़दूरी तय नहीं',
        'Payment Details': 'भुगतान की जानकारी',
        'Where the money goes. Every field is optional — fill in what you have.':
            'पैसा कहाँ जाएगा। हर ख़ाना ज़रूरी नहीं — जो पता है वही भरें।',
        'Account Holder Name': 'खाताधारक का नाम',
        'Bank Account Number': 'बैंक खाता संख्या',
        'IFSC': 'IFSC',
        'UPI ID': 'UPI आईडी',
        'Aadhaar Number': 'आधार संख्या',
        'PAN': 'PAN',
        # Only the last four digits are kept, so the box on the form is
        # empty and a blank one means "leave it alone".
        'Only the last 4 digits are kept, and none are printed on a '
        'payslip.':
            'सिर्फ़ आख़िरी 4 अंक रखे जाते हैं, और तनख़्वाह पर्ची पर कोई '
            'नहीं छपता।',
        'On file:': 'दर्ज है:',
        'leave blank to keep it.': 'वही रखना है तो ख़ाली छोड़ दें।',
        'Remove the Aadhaar on file': 'दर्ज आधार हटा दें',
        'No way to pay this worker is recorded yet.':
            'इस मज़दूर को पैसा भेजने का कोई ज़रिया अभी दर्ज नहीं है।',
        'My Attendance & Pay': 'मेरी हाज़िरी और मज़दूरी',
        'Something wrong with your attendance or pay? Speak to your supervisor — this screen is read-only.':
            'हाज़िरी या मज़दूरी में कुछ ग़लत लगे तो अपने सुपरवाइज़र से कहें — यह स्क्रीन सिर्फ़ दिखाने के लिए है।',
        'This login is not linked to a worker record. Please ask the owner.':
            'यह लॉगिन किसी मज़दूर से जुड़ा नहीं है। मालिक से कहें।',
        'Worker Login': 'मज़दूर का लॉगिन',
        'Lets this worker see their own attendance and payslip, and nothing else.':
            'इससे यह मज़दूर सिर्फ़ अपनी हाज़िरी और पर्ची देख सकेगा, और कुछ नहीं।',
        'Create Login': 'लॉगिन बनाएँ',
        'Reset Password': 'पासवर्ड बदलें',
        'Remove Login': 'लॉगिन हटाएँ',
        'Remove this login?': 'यह लॉगिन हटाना है?',
        'My Team': 'मेरी टोली',
        'No workers have been assigned to you yet. Ask the owner.':
            'अभी आपको कोई मज़दूर नहीं सौंपा गया है। मालिक से कहें।',
        'You can mark present and late. Absences, leave and any correction are for the owner to make.':
            'आप हाज़िर और देर से लगा सकते हैं। ग़ैरहाज़िरी, छुट्टी और कोई भी सुधार मालिक का काम है।',
        'Team': 'टोली',
        'Assign Workers': 'मज़दूर सौंपें',
        'Can mark attendance': 'हाज़िरी लगा सकता है',
        'Can record transactions': 'लेन-देन दर्ज कर सकता है',
        'A supervisor can never mark their own attendance.':
            'मुकादम अपनी ख़ुद की हाज़िरी कभी नहीं लगा सकता।',
        'Present and late only, for the workers chosen below.':
            'सिर्फ़ हाज़िर और देर से, और सिर्फ़ नीचे चुने गए मज़दूरों के लिए।',
        'Can add an advance or payment, but never cancel or change one.':
            'पेशगी या भुगतान जोड़ सकता है, पर रद्द या बदल नहीं सकता।',
        'Only these workers appear on their list.':
            'उसकी सूची में सिर्फ़ यही मज़दूर दिखेंगे।',
        'Powers and team': 'अधिकार और टोली',
        'Read-only': 'सिर्फ़ देखने के लिए',
        'Policy in force': 'लागू नियम',
        # salary.describe() labels and its plain values
        'Salary basis': 'तनख़्वाह का आधार',
        'Daily rate rounding': 'दिहाड़ी का पूर्णांकन',
        'Mid-month joining': 'महीने के बीच भर्ती',
        'Paid leave': 'तनख़्वाह वाली छुट्टी',
        'Leave carry-forward': 'बची छुट्टी आगे बढ़ाना',
        'Absence deduction': 'ग़ैरहाज़िरी पर कटौती',
        'Calculation method': 'हिसाब का तरीक़ा',
        'On': 'चालू',
        'Off': 'बंद',
        'Disabled': 'बंद',
        'Ongoing': 'जारी',
        'Today': 'आज',
        # Day separators in the notifications feed, and the noun the folded
        # line counts ("3 workers — present").
        'Yesterday': 'कल',
        'workers': 'मज़दूर',
        'and %n more': 'और %n',
        'Checked Out': 'छुट्टी दर्ज',
        'Saved Payroll Records': 'सेव किए गए वेतन रिकॉर्ड',
        'Period': 'अवधि',
        'Net': 'देने योग्य',
        'Transaction History': 'लेन-देन का इतिहास',
        'Amount': 'रक़म',
        'No transactions recorded.': 'कोई लेन-देन दर्ज नहीं है।',
        'Worker Management System': 'मज़दूर प्रबंधन प्रणाली',

        # --- ID card --------------------------------------------------------
        'Worker ID Card': 'मज़दूर का आईडी कार्ड',
        'Digital Identity': 'डिजिटल पहचान',
        'Preparing ID card…': 'आईडी कार्ड तैयार हो रहा है…',
        'Phone Number': 'फ़ोन नंबर',
        'Joined Date': 'भर्ती की तारीख़',
        'QR Code for Attendance': 'हाज़िरी के लिए QR कोड',
        'Valid for attendance marking': 'हाज़िरी लगाने के लिए मान्य',
        'Generated': 'बनाया गया',
        'Download ID': 'आईडी कार्ड डाउनलोड करें',
        'Generate New QR': 'नया QR बनाएँ',
        'ID Card Information': 'आईडी कार्ड की जानकारी',
        'Card Type': 'कार्ड की किस्म',
        'Digital Worker ID': 'डिजिटल मज़दूर पहचान',
        'QR Code Status': 'QR कोड की हालत',
        'Last Generated': 'पिछली बार बना',
        'Download Options': 'डाउनलोड के विकल्प',
        'Choose your preferred format': 'अपनी पसंद का रूप चुनें',
        'PNG Image': 'PNG तस्वीर',
        'High quality image format': 'बढ़िया क्वालिटी की तस्वीर',
        'PDF Document': 'PDF दस्तावेज़',
        'Printable format': 'छापने लायक़ रूप',
        'QR Code': 'QR कोड',

        'Employer Signature': 'मालिक के हस्ताक्षर',
        'Worker Signature': 'मज़दूर के हस्ताक्षर',
        'Generated by': 'बनाया गया',
        'Print Slip': 'पर्ची छापें',
        'Save PDF': 'PDF सेव करें',
        'PDF generation failed. Use Print instead.':
            'PDF नहीं बन सकी। छापने वाला विकल्प इस्तेमाल करें।',
        'Back to Payroll': 'वेतन पर वापस',
        'Page %n of %t': 'पृष्ठ %n / %t',

        # --- common actions and messages ------------------------------------
        'Sign In': 'लॉगिन करें',
        'Professional Attendance Management': 'हाज़िरी का पूरा इंतज़ाम',
        'Welcome Back': 'वापसी पर स्वागत',
        'Access your attendance dashboard': 'अपना हाज़िरी डैशबोर्ड खोलें',
        'Username or Email': 'यूज़रनेम या ईमेल',
        'Remember me': 'मुझे याद रखें',
        'Forgot Password?': 'पासवर्ड भूल गए?',
        'With the recovery code you wrote down': 'काग़ज़ पर लिखे रिकवरी कोड से',
        'Recovery code': 'रिकवरी कोड',
        'Set new password': 'नया पासवर्ड रखें',
        'Or get a link by email': 'या ईमेल पर लिंक मँगाएँ',
        'Send link': 'लिंक भेजें',
        'Staff and workers: ask the owner, who can give you a new password from the app.':
            'मुंशी, मुकादम और मज़दूर: मालिक से कहें, वे ऐप से नया पासवर्ड दे सकते हैं।',
        'Back to sign in': 'लॉगिन पर वापस',
        'Your recovery code': 'आपका रिकवरी कोड',
        'Write it on paper and keep it at home. It is shown only once. If you forget your password, this code lets you set a new one.':
            'इसे काग़ज़ पर लिखकर घर में रखें। यह सिर्फ़ एक बार दिखता है। पासवर्ड भूलने पर इसी कोड से नया पासवर्ड रख सकेंगे।',
        'Do not give it to anybody. Whoever has it can open your business.':
            'यह किसी को न दें। जिसके पास यह कोड है, वह आपका पूरा हिसाब खोल सकता है।',
        'Make a recovery code': 'रिकवरी कोड बनाएँ',
        'Last made': 'पिछली बार बनाया',
        'Not made yet. Without it a forgotten password locks you out.':
            'अभी नहीं बनाया। इसके बिना पासवर्ड भूलने पर आप बाहर रह जाएँगे।',
        'Keep paper and pen ready: the code is shown only once. An older code stops working.':
            'काग़ज़ और पेन तैयार रखें: कोड सिर्फ़ एक बार दिखेगा। पुराना कोड बंद हो जाएगा।',
        'Show the code': 'कोड दिखाएँ',
        'Password changed with the recovery code': 'रिकवरी कोड से पासवर्ड बदला गया',
        'Sign In to Dashboard': 'डैशबोर्ड में लॉगिन करें',
        'OR': 'या',
        'Mobile Number for OTP Login': 'OTP से लॉगिन के लिए मोबाइल नंबर',
        'Send OTP': 'OTP भेजें',
        'Verify & Login': 'जाँचें और लॉगिन करें',
        'Enter mobile number and use OTP to login.':
            'मोबाइल नंबर डालें और OTP से लॉगिन करें।',
        "Don't have an account?": 'खाता नहीं है?',
        'Create Account': 'खाता बनाएँ',
        'Enter username or email': 'यूज़रनेम या ईमेल डालें',
        'Enter your password': 'अपना पासवर्ड डालें',
        'Enter registered mobile number': 'रजिस्टर्ड मोबाइल नंबर डालें',
        'Enter 6-digit OTP': '6 अंकों का OTP डालें',
        'Sign Out': 'लॉगआउट',
        'Username': 'यूज़रनेम',
        'Password': 'पासवर्ड',
        'Saved': 'सेव हो गया',
        'Could not save': 'सेव नहीं हो सका',
        'No internet connection': 'इंटरनेट नहीं है',
        'Are you sure?': 'क्या आप निश्चित हैं?',
        'Yes': 'हाँ',
        'No': 'नहीं',
        'Language': 'भाषा',
        'Saved for this phone only, so a site phone can be in Hindi while '
        'the office stays in English.':
            'यह सिर्फ़ इस फ़ोन के लिए सेव होता है — साइट का फ़ोन हिन्दी में '
            'और दफ़्तर का अंग्रेज़ी में रह सकता है।',

        # --- month names, for the month pickers and report headings -------
        # Also reachable as MONTHS['hi'], but the pickers hand _() the English
        # name rather than a month number.
        'January': 'जनवरी', 'February': 'फ़रवरी', 'March': 'मार्च',
        'April': 'अप्रैल', 'May': 'मई', 'June': 'जून', 'July': 'जुलाई',
        'August': 'अगस्त', 'September': 'सितंबर', 'October': 'अक्टूबर',
        'November': 'नवंबर', 'December': 'दिसंबर',

        # --- dashboard ----------------------------------------------------
        'Dashboard Overview': 'एक नज़र में',
        'Welcome back': 'स्वागत है',
        'Present Today': 'आज हाज़िर',
        'Absent Today': 'आज ग़ैरहाज़िर',
        'Attendance not marked yet: %(n)s': 'हाज़िरी लगानी बाक़ी: %(n)s',
        'Mark now': 'अभी लगाएँ',
        'On leave: %(n)s': 'छुट्टी पर: %(n)s',
        'Calculate & track monthly wages': 'महीने की मज़दूरी का हिसाब रखें',
        'Quick Actions': 'तुरंत काम',
        'QR Scanner': 'QR स्कैनर',
        'Upcoming Closed Days': 'आगे की छुट्टियाँ',
        'View All': 'सब देखें',
        'Worker': 'मज़दूर',
        'In': 'आए',
        'Out': 'गए',
        'Status': 'हालत',
        'shift': 'शिफ़्ट',

        # --- workers list ---------------------------------------------------
        'Worker records': 'मज़दूरों का रिकॉर्ड',
        'All Departments': 'सभी विभाग',
        'Press and hold a worker to select several at once.':
            'एक साथ कई चुनने के लिए किसी मज़दूर को दबाकर रखें।',
        'No Workers Found': 'कोई मज़दूर नहीं मिला',
        'No workers match your search criteria. Try adjusting your filters.':
            'आपकी खोज से कोई मज़दूर नहीं मिला। छाँटने का तरीक़ा बदलकर देखें।',
        'Start by adding your first worker to the system.':
            'शुरू करने के लिए पहला मज़दूर जोड़ें।',
        'Add First Worker': 'पहला मज़दूर जोड़ें',
        'Name, ID or phone': 'नाम, आईडी या फ़ोन',
        'Worker list pages': 'मज़दूरों की सूची के पन्ने',

        # --- payroll --------------------------------------------------------
        'Gross Payroll': 'कुल वेतन',
        'Total Deductions': 'कुल कटौती',
        'paid': 'दे दिया',
        'pending': 'बाक़ी',
        'Generate / Refresh Payroll': 'वेतन बनाएँ / ताज़ा करें',
        # The saved record has fallen behind what the month is now worth.
        'Saved figures are behind for %n worker(s).':
            '%n मज़दूर के सेव किए हुए आँकड़े पीछे रह गए हैं।',
        'The amounts below are up to date. Generate payroll again so the '
        'saved records and payslips match them.':
            'नीचे दिखाई दे रही रक़में सही हैं। वेतन दोबारा बनाइए ताकि सेव किया '
            'हुआ रिकॉर्ड और पर्ची भी इन्हीं से मिल जाएँ।',
        '%n worker(s) already have money paid against this month.':
            'इस महीने का भुगतान %n मज़दूर को हो चुका है।',
        "Generating payroll leaves their saved records alone. Anything "
        "recorded since is in the worker's account.":
            'वेतन बनाने से उनका सेव किया हुआ रिकॉर्ड नहीं बदलता। उसके बाद का '
            'हिसाब मज़दूर के खाते में दर्ज है।',
        'See what would change': 'क्या बदलेगा, देखिए',
        'Saves the latest calculation for every active worker this month. '
        'Months already marked Paid are left untouched.':
            'इस महीने के हर चालू मज़दूर का ताज़ा हिसाब सेव करता है। '
            'जिन महीनों पर “दे दिया” लगा है, उन्हें नहीं छेड़ा जाता।',
        'Preview before generating': 'बनाने से पहले देखें',
        'No active workers found.': 'कोई चालू मज़दूर नहीं है।',
        'Not Saved': 'सेव नहीं',
        'Gross': 'कुल',
        'Export CSV': 'CSV निकालें',
        'Download Excel': 'एक्सेल डाउनलोड करें',
        'Deduct.': 'कटौती',
        'Mark Pending': 'बाक़ी लगाएँ',
        'Mark Paid': 'दे दिया लगाएँ',
        'Generate to enable': 'पहले वेतन बनाएँ',
        'Press and hold a worker to run payroll for several at once.':
            'एक साथ कई का वेतन बनाने के लिए किसी मज़दूर को दबाकर रखें।',

        # --- transactions ---------------------------------------------------
        'Advances, Loans, Bonuses & Deductions': 'पेशगी, क़र्ज़, इनाम और कटौती',
        'All workers': 'सभी मज़दूर',
        'Extra Payments': 'अतिरिक्त भुगतान',
        'Advances / Deductions': 'पेशगी / कटौती',
        'Cancelled': 'रद्द',
        'Press and hold a transaction to select several at once.':
            'एक साथ कई चुनने के लिए किसी लेन-देन को दबाकर रखें।',
        'No Transactions': 'कोई लेन-देन नहीं',
        'Add Transaction': 'लेन-देन जोड़ें',
        'Edit Transaction': 'लेन-देन बदलें',
        'Payroll updates automatically': 'वेतन अपने-आप बदल जाएगा',
        'All transactions automatically update': 'सभी लेन-देन अपने-आप',
        'payroll — extra payments are added, advances and deductions are '
        'recovered from net pay.':
            'के वेतन में जुड़ जाते हैं — अतिरिक्त भुगतान जोड़ा जाता है, और '
            'पेशगी तथा कटौती देने योग्य रक़म से काट ली जाती है।',
        'Select worker…': 'मज़दूर चुनें…',
        'Type': 'किस्म',
        'Date': 'तारीख़',
        'Notes': 'टिप्पणी',
        '(optional)': '(ज़रूरी नहीं)',
        'Cancel / Restore': 'रद्द करें / वापस लाएँ',

        # --- profile --------------------------------------------------------
        'Account Settings': 'खाते की सेटिंग',
        'Account': 'खाता',
        'Remove photo': 'फ़ोटो हटाएँ',
        'Account Information': 'खाते की जानकारी',
        'Email': 'ईमेल',
        'Role': 'भूमिका',
        'Mobile': 'मोबाइल',
        'Member Since': 'कब से',
        'Permissions': 'अनुमतियाँ',
        'Edit Profile': 'प्रोफ़ाइल बदलें',
        'Change Password': 'पासवर्ड बदलें',
        'Manage Workers': 'मज़दूर देखें',
        'Export Data': 'डेटा निकालें',
        'System Information': 'सिस्टम की जानकारी',
        'Application': 'ऐप',
        'Database Status': 'डेटाबेस',
        'Connected': 'जुड़ा हुआ',
        'Last Backup': 'पिछला बैकअप',
        'No record': 'कोई रिकॉर्ड नहीं',
        'The last backup is %(n)s day(s) old.': 'पिछला बैकअप %(n)s दिन पुराना है।',
        'The app has no record of a backup.': 'ऐप के पास किसी बैकअप का रिकॉर्ड नहीं है।',
        'Update your account information': 'अपने खाते की जानकारी बदलें',
        'Save Changes': 'बदलाव सेव करें',
        'Update your account password': 'अपने खाते का पासवर्ड बदलें',
        'Current Password': 'मौजूदा पासवर्ड',
        'New Password': 'नया पासवर्ड',
        'Confirm New Password': 'नया पासवर्ड दोबारा',
        'Update Password': 'पासवर्ड बदलें',

        # --- QR scanner -----------------------------------------------------
        "Scan a worker's ID card to mark attendance":
            'हाज़िरी लगाने के लिए मज़दूर का आईडी कार्ड स्कैन करें',
        'Open': 'खोलें',
        'Starting camera…': 'कैमरा चालू हो रहा है…',
        'Point the camera at the QR code on the ID card.':
            'कैमरे को आईडी कार्ड के QR कोड पर रखें।',
        'Flip camera': 'कैमरा बदलें',
        'Pause': 'रोकें',
        'Enter Worker ID': 'मज़दूर की आईडी डालें',
        'Check in': 'हाज़िरी लगाएँ',
        'Open full profile': 'पूरी प्रोफ़ाइल खोलें',
        'Camera unavailable': 'कैमरा उपलब्ध नहीं',

        # The scanner's own notices. These are raised in JavaScript, so they
        # never pass through the flash filter or the JSON translator — the
        # template hands them over already translated, via _()|tojson.
        'Scanner unavailable': 'स्कैनर उपलब्ध नहीं',
        # The scanned card: the line under the worker's name, and the label
        # on the green button.
        'Today: %s': 'आज: %s',
        'in %s': 'आए %s',
        'out %s': 'गए %s',
        # 'shift open' is already in the table further up, for the same
        # meaning on another screen — one wording, not two.
        'Not marked today yet': 'आज अभी हाज़िरी नहीं लगी',
        'Closed day: %s — attendance is locked.':
            'छुट्टी का दिन: %s — हाज़िरी बंद है।',
        # Mirrors 'Check in' ('हाज़िरी लगाएँ') and uses the same word for a
        # departure the rest of the app does: जाने का समय.
        'Check out': 'जाने का समय लगाएँ',
        'Shift closed': 'शिफ़्ट पूरी हुई',
        'Site: %s': 'साइट: %s',
        'Project: %s': 'प्रोजेक्ट: %s',
        "Couldn't load the scanner. Check your connection, or enter the worker ID below.":
            'स्कैनर चालू नहीं हो सका। कनेक्शन देखें, या नीचे मज़दूर की आईडी डालें।',
        'Scanner paused': 'स्कैनर रुका हुआ है',
        'Scanner paused — tap Resume to scan again.':
            'स्कैनर रुका हुआ है — दोबारा स्कैन करने के लिए “चालू करें” दबाएँ।',
        'Resume': 'चालू करें',
        'Looking up %s…': '%s देख रहे हैं…',
        'No matching worker.': 'इस आईडी का कोई मज़दूर नहीं मिला।',
        'Enter or scan a worker ID.': 'मज़दूर की आईडी डालें या स्कैन करें।',
        # The running account: what a worker has earned, what they have
        # drawn, and what is still theirs.
        'Still owed': 'अभी बाक़ी है',
        'Still owed, all months': 'सारे महीनों का बाक़ी',
        # The itemised money on a payslip.
        'Recorded by': 'दर्ज किया',
        'Total taken this month': 'इस महीने कुल लिया',
        'Total added this month': 'इस महीने कुल जुड़ा',
        'Taken': 'लिया',
        'Settled': 'चुका दिया',
        'Not paid': 'अभी नहीं दिया',
        'Brought forward': 'पिछला बाक़ी',
        'Old balance': 'पुराना बाक़ी',
        '%(count)s month(s) may have one payment counted twice.':
            '%(count)s महीने में एक ही भुगतान शायद दो बार गिना गया है।',
        'Marked paid, and the payment entered on the account as well. Press to look at each one.':
            'महीना चुकाया हुआ भी दर्ज है और भुगतान खाते में भी। एक-एक देखने के लिए दबाएँ।',
        'Counted twice?': 'दो बार गिना?',
        'Was this money handed over once, or two separate times?':
            'यह पैसा एक बार दिया था, या दो अलग बार?',
        'Nothing here. No payment is counted twice.':
            'यहाँ कुछ नहीं है। कोई भुगतान दो बार नहीं गिना गया।',
        'The month was worth': 'महीने की मज़दूरी',
        'Marked paid on payroll': 'वेतन वाली स्क्रीन पर चुकाया',
        'On the account': 'खाते में',
        'Same money: count it once': 'एक ही पैसा है: एक बार गिनो',
        'Two payments: leave it as it is': 'दो अलग भुगतान हैं: ऐसे ही रहने दो',
        'Counted from': 'हिसाब शुरू',
        'Count money from': 'हिसाब किस दिन से',
        'Work and advances from before this day are not counted. Empty: from the join date.':
            'इस दिन से पहले का काम और एडवांस नहीं गिना जाएगा। ख़ाली छोड़ें तो भर्ती की तारीख़ से।',
        'For the whole job, counted once. What the worker has already taken of it goes in the old balance under More details, as already taken.':
            'पूरे काम की रक़म, एक ही बार जुड़ेगी। इसमें से जो पहले दे चुके हैं, उसे नीचे “और जानकारी” के पुराने बाक़ी में लिखें और मज़दूर ले चुका है चुनें।',
        'More details': 'और जानकारी',
        # Said by a script, in a question box, or by a word the application
        # stored: found by reading every screen for Latin letters
        # (tests/test_no_english.py).
        '{n} {what} selected': 'चुना गया: {n} {what}',
        'Clear all': 'सब हटाएँ',
        'Press back again to exit': 'बाहर जाने के लिए फिर से पीछे दबाएँ',
        'This device cannot print directly from the app. Save the PDF and print it from there.':
            'इस फ़ोन पर ऐप से सीधे नहीं छपता। PDF सेव करें और वहाँ से छापें।',
        'OK': 'ठीक है',
        'Allow Attendance': 'हाज़िरी खोलें', 'Lock Attendance': 'हाज़िरी बंद करें',
        'End the current assignment for %n %s?': '%n %s को मौजूदा साइट से हटाएँ?',
        'Lock attendance on %n %s? Nobody can be marked on those dates.':
            '%n %s की हाज़िरी बंद करें? उन तारीख़ों पर किसी की हाज़िरी नहीं लगेगी।',
        'Delete %n %s?': '%n %s मिटाएँ?',
        'Generate payroll for %n %s for this month? Existing figures will be recalculated.':
            'इस महीने का %n %s का वेतन बनाएँ? पहले के आँकड़े दोबारा निकलेंगे।',
        'Mark payroll for %n %s as paid?': '%n %s का वेतन “दे दिया” लगाएँ?',
        'Disable %n %s? They will not be able to sign in.': '%n %s बंद करें? वे लॉगिन नहीं कर पाएँगे।',
        'Permanently delete %n %s?': '%n %s हमेशा के लिए मिटाएँ?',
        'Cancel %n %s? They stop counting towards payroll but are kept on record.':
            '%n %s रद्द करें? वेतन में नहीं गिने जाएँगे, पर रिकॉर्ड में रहेंगे।',
        'Permanently delete %n %s? This cannot be undone.':
            '%n %s हमेशा के लिए मिटाएँ? यह वापस नहीं होगा।',
        'No workers match these filters.': 'इस खोज में कोई मज़दूर नहीं मिला।',
        '%(shown)s of %(all)s': '%(all)s में से %(shown)s',
        '{h} h {m} min worked': '{h} घंटे {m} मिनट काम',
        '+{m} min overtime': '{m} मिनट ओवरटाइम',
        '{m} min late': '{m} मिनट देर से',
        'Remove this closed day?': 'यह छुट्टी हटाएँ?',
        'Allow attendance to be marked on this closed day?': 'छुट्टी के इस दिन हाज़िरी लगने दें?',
        'Could not load this day.': 'यह दिन नहीं खुला। फिर कोशिश करें।',
        '%(n)s worker(s) are already marked paid for this month. Their figures stay as they are.':
            'इस महीने %(n)s मज़दूरों पर “दे दिया” लगा है। उनके आँकड़े वैसे ही रहेंगे।',
        'Saved before:': 'पहले सेव था:',
        'No active workers in %(month)s.': '%(month)s में कोई चालू मज़दूर नहीं।',
        'This link does not work any more. Ask for a new one.': 'यह लिंक अब नहीं चलेगा। नया लिंक माँगें।',
        'Password updated. You can now log in.': 'पासवर्ड बदल गया। अब लॉगिन कर सकते हैं।',
        'Closed day': 'छुट्टी',
        '%(n)s day(s)': '%(n)s दिन',
        'Mark Assignment Completed': 'यहाँ का काम पूरा हुआ',
        'Assignment history': 'पहले कहाँ-कहाँ लगे थे',
        'Transferred': 'दूसरी जगह गए',
        'e.g. 2 or -1': 'जैसे 2 या -1', 'e.g.': 'जैसे',
        'As at %(day)s': '%(day)s तक',
        '%(n)s of %(all)s worker(s) waiting': '%(all)s में से %(n)s मज़दूरों का बाक़ी है',
        'Could not make the picture of the card. Please try again.': 'कार्ड की तस्वीर नहीं बनी। फिर कोशिश करें।',
        'Draw the QR code again? Cards already printed keep working.':
            'QR कोड फिर से बनाएँ? पहले छपे कार्ड भी चलते रहेंगे।',
        'Access Restricted': 'अनुमति नहीं है',
        'Are you sure you want to sign out?': 'क्या लॉगआउट करना है?',
        'Attendance Account': 'हाज़िरी लगाने वाला खाता', 'Attendance User': 'हाज़िरी लगाने वाले',
        'Mark attendance': 'हाज़िरी लगाना', 'Scan QR codes': 'QR स्कैन करना',
        'View workers on assigned sites': 'अपनी साइट के मज़दूर देखना',
        'Edit attendance': 'लगी हाज़िरी बदलना', 'Modify payroll': 'वेतन बदलना',
        'Change worker records': 'मज़दूर की जानकारी बदलना', 'Owner settings': 'मालिक की सेटिंग',
        'P': 'हा', 'L': 'दे', 'A': 'ग़ै', 'Lv': 'छु',
        # The kind of worker, as it is stored.
        'daily wage': 'दिहाड़ी', 'full time': 'पूरा समय', 'part time': 'आधा समय',
        'Bank, UPI, Aadhaar, address, old balance, leave and overtime. Can be filled in later too.':
            'बैंक, UPI, आधार, पता, पुराना बाक़ी, छुट्टी और ओवरटाइम। बाद में भी भर सकते हैं।',
        'Pay starts from this day. Already working here? Put the real day.':
            'पैसा इसी दिन से जुड़ेगा। पहले से काम कर रहे हैं तो असली तारीख़ डालें।',
        'Old balance up to that day': 'उस दिन तक का पुराना बाक़ी',
        'To be paid to the worker': 'मज़दूर को देना है',
        'Already taken by the worker': 'मज़दूर ले चुका है',
        'Carried forward': 'आगे बाक़ी',
        'Taken during the month': 'इस महीने लिया',
        'Wages paid out': 'मज़दूरी दी गई',
        'Open payslip': 'पर्ची खोलें',
        'Account & dues': 'हिसाब और बाक़ी',
        'Earned, taken and still owed, month by month':
            'हर महीने का कमाया, लिया और बाक़ी',
        'Nothing to show yet — this worker has no completed month.':
            'अभी कुछ नहीं है — इस मज़दूर का कोई पूरा महीना नहीं हुआ।',
        # Whether uploaded photos will still be there tomorrow.
        'Uploaded photos are not being kept':
            'अपलोड की गई तस्वीरें सेव नहीं हो रही हैं',
        "Worker photos and the company logo are being written to this "
        "server's temporary disk. They show now, and disappear the next "
        'time the app restarts or is updated. To keep them, set '
        'SUPABASE_URL and SUPABASE_SERVICE_KEY in the hosting '
        'environment and upload the photos again.':
            'मज़दूरों की तस्वीरें और कंपनी का लोगो इस सर्वर की अस्थायी डिस्क पर '
            'लिखे जा रहे हैं। अभी दिखते हैं, पर ऐप के दोबारा चालू होते ही या '
            'अपडेट होते ही मिट जाएँगे। इन्हें बनाए रखने के लिए होस्टिंग में '
            'SUPABASE_URL और SUPABASE_SERVICE_KEY सेट करें और तस्वीरें दोबारा '
            'अपलोड करें।',
        'Photos are stored permanently.':
            'तस्वीरें हमेशा के लिए सेव हो रही हैं।',
        # The attendance day view paints its own markup too; these two were
        # the last English left in it.
        'Close day detail': 'दिन की जानकारी बंद करें',
        'Select a date to see its detail.':
            'जानकारी देखने के लिए कोई तारीख़ चुनें।',
        'No matching worker on your site. Check the ID or ask the owner.':
            'आपकी साइट पर इस आईडी का कोई मज़दूर नहीं है। आईडी देखें या मालिक '
            'से कहें।',
        'No connection — check your internet and try again, or mark '
        'attendance from the Attendance screen.':
            'कनेक्शन नहीं है — इंटरनेट देखकर दोबारा कोशिश करें, या हाज़िरी '
            'वाली स्क्रीन से हाज़िरी लगाएँ।',
        'The server returned an unexpected response. Please try again.':
            'सर्वर से अनपेक्षित जवाब आया। दोबारा कोशिश करें।',
        'Attendance updated.': 'हाज़िरी दर्ज हो गई।',
        'Done.': 'हो गया।',
        'Could not update attendance.': 'हाज़िरी दर्ज नहीं हो सकी।',
        'Could not save attendance. Please try again.':
            'हाज़िरी सेव नहीं हुई। दोबारा कोशिश करें।',
        'No connection — attendance was not saved.':
            'कनेक्शन नहीं है — हाज़िरी सेव नहीं हुई।',
        'Amount must be greater than zero.': 'रक़म शून्य से ज़्यादा होनी चाहिए।',
        'of this came from a payment on their account':
            'इसमें से इतना उनके खाते पर दर्ज भुगतान से आया है',
        'Paid on their account': 'उनके खाते पर चुकाया गया',
        'Could not record the payment. Please try again.':
            'रक़म दर्ज नहीं हो सकी। दोबारा कोशिश करें।',
        'Attendance saved on this phone': 'हाज़िरी इस फ़ोन में सेव हो गई',
        'Payment saved on this phone': 'रक़म इस फ़ोन में सेव हो गई',
        'It will upload by itself.': 'सिग्नल आते ही अपने आप चली जाएगी।',
        'On this phone, waiting to upload': 'फ़ोन में सेव है, भेजना बाक़ी',
        'Not saved. Press the bar at the top.': 'नहीं लगी। ऊपर की पट्टी दबाएँ।',
        'No internet': 'इंटरनेट नहीं है',
        'Waiting to upload: {n}': 'भेजना बाक़ी: {n}',
        'Not saved: {n}. Press here.': 'नहीं लगी: {n}। यहाँ दबाकर देखें।',
        'Log in again to upload: {n}. Press here.':
            'भेजना बाक़ी: {n}। दोबारा लॉगिन करें, यहाँ दबाएँ।',
        'Not uploaded yet: {n}. They will go only after you log in again on this phone. Sign out?':
            'अभी भेजनी बाक़ी: {n}। ये तभी जाएँगी जब आप इसी फ़ोन पर दोबारा लॉगिन करेंगे। लॉग आउट करें?',
        'Not uploaded yet: {n}. They will go after you log in.':
            'अभी भेजनी बाक़ी: {n}। लॉगिन करते ही चली जाएँगी।',
        'Waiting for another login: {n}': 'दूसरे लॉगिन की बाक़ी: {n}',
        'Uploaded: {n}': 'पहुँच गई: {n}',
        'The server did not accept this.': 'सर्वर ने इसे नहीं माना।',
        'Send again': 'फिर भेजें',
        'Saved in Downloads: {n}': 'Downloads में सेव हो गई: {n}',
        'This app is old: {n} was opened but is not in Downloads. Install the new app.':
            'यह ऐप पुरानी है: {n} खुली, पर Downloads में नहीं गई। नई ऐप इंस्टॉल करें।',
        'This app is old and cannot save files. Install the new app, or open the site in Chrome.':
            'यह ऐप पुरानी है, फ़ाइल सेव नहीं कर सकती। नई ऐप इंस्टॉल करें, या Chrome में साइट खोलें।',
        'Could not save the file. Please try again.': 'फ़ाइल सेव नहीं हुई। दोबारा कोशिश करें।',
        'Remove': 'हटाएँ',
        'Remove this entry from the phone? It will not be saved.':
            'यह एंट्री फ़ोन से हटाएँ? यह सेव नहीं होगी।',
        'Entries on this phone': 'इस फ़ोन की एंट्री',
        'No answer from the server. Press the button again — it will not be recorded twice.':
            'सर्वर से जवाब नहीं आया। बटन दोबारा दबाएँ — रक़म दो बार दर्ज नहीं होगी।',

        # --- closure days ---------------------------------------------------
        'Closed Days': 'छुट्टी के दिन',
        'Holidays & Other Closed Days': 'त्योहार और तय छुट्टियाँ',
        'Add Closed Day': 'छुट्टी की तारीख़ जोड़ें',
        'Reason for closing': 'छुट्टी की वजह',
        'Applies To': 'किन पर लागू',
        'Allow attendance if worker present':
            'मज़दूर आ जाए तो हाज़िरी लगने दें',
        'Planned Closed Days': 'तय छुट्टियाँ',
        'No closed days added yet.': 'अभी कोई छुट्टी का दिन तय नहीं है।',
        'upcoming': 'आगे',

        # --- assignments ----------------------------------------------------
        'Assign & transfer workers to sites, projects, tasks':
            'मज़दूरों को साइट, प्रोजेक्ट और काम पर लगाएँ या बदलें',
        'All': 'सभी',
        'Assigned': 'लगे हुए',
        'Unassigned': 'कहीं नहीं लगे',
        'Not assigned': 'कहीं नहीं लगे',
        'Assign': 'साइट पर लगाएँ',
        'Transfer': 'बदलें',
        'End': 'हटाएँ',
        'All sites': 'सभी साइट',
        'All projects': 'सभी प्रोजेक्ट',
        'Assign selected workers': 'चुने हुए मज़दूरों को लगाएँ',
        'Press and hold a worker to assign or end several at once.':
            'एक साथ कई को लगाने या हटाने के लिए किसी मज़दूर को दबाकर रखें।',

        # --- profile roles and permissions ----------------------------------
        'Owner Account': 'मालिक का खाता',
        'Owner': 'मालिक',
        'Manage workers & payroll': 'मज़दूर और वेतन देखें',
        'Mark and edit attendance': 'हाज़िरी लगाएँ और बदलें',
        'Company settings & closed days': 'कंपनी सेटिंग और छुट्टियाँ',
        'Transactions & reports': 'लेन-देन और रिपोर्ट',
        'Manage attendance users': 'हाज़िरी वाले यूज़र देखें',

        # --- settings -------------------------------------------------------
        'Company, Sites, Projects & Users': 'कंपनी, साइट, प्रोजेक्ट और यूज़र',
        'Depts': 'विभाग',
        'Users': 'यूज़र',
        'Company Logo': 'कंपनी का लोगो',
        'Company Name': 'कंपनी का नाम',
        'Website': 'वेबसाइट',
        'Save Company Settings': 'कंपनी सेटिंग सेव करें',
        'Shown automatically on worker PDFs, payslips, salary reports and attendance reports.':
            'मज़दूर की PDF, तनख़्वाह पर्ची, वेतन रिपोर्ट और हाज़िरी रिपोर्ट '
            'पर अपने-आप छपता है।',
        'Press and hold any item above to select several at once.':
            'ऊपर किसी भी चीज़ को दबाकर रखें और एक साथ कई चुनें।',
        'Company Details': 'कंपनी की जानकारी',
        'Company': 'कंपनी',
        'Address': 'पता',
        'Departments': 'विभाग',
        'Sites': 'साइट',
        'Projects': 'प्रोजेक्ट',
        'Tasks': 'काम',
        'Add': 'जोड़ें',
        'Salary & Attendance Rules': 'तनख़्वाह और हाज़िरी के नियम',
        'Working days in a month': 'महीने में काम के दिन',
        'Rounding': 'पूर्णांकन',
        'Paid leave per month': 'महीने की मिलने वाली छुट्टी',
        'Deduct for absence': 'ग़ैरहाज़िरी पर कटौती',

        # --- the rest of the interface -----------------------------------
        # The screens a mukadam uses every day were translated first and
        # the deep administrative ones were not, which left a Hindi
        # settings screen reading mostly in English. These are those.
        '% of project rate / day': 'प्रोजेक्ट रेट का % / दिन',
        'Absence Policy': 'ग़ैरहाज़िरी का नियम',
        'Absent Days': 'ग़ैरहाज़िर दिन',
        'Accrued': 'जमा',
        'Actual Hours Worked + %': 'असल में किए घंटे + %',
        'Actual Minutes Worked + %': 'असल में किए मिनट + %',
        'Actual calendar days (28/29/30/31)': 'असली कैलेंडर दिन (28/29/30/31)',
        'Add / Edit Project': 'प्रोजेक्ट जोड़ें / बदलें',
        'Add / Edit Site': 'साइट जोड़ें / बदलें',
        'Add / Edit Task': 'काम जोड़ें / बदलें',
        'Add Department': 'विभाग जोड़ें',
        'Add workers to start marking attendance.':
            'हाज़िरी लगाना शुरू करने के लिए मज़दूर जोड़ें।',
        'Additional Percentage (%)': 'अतिरिक्त प्रतिशत (%)',
        'Address (optional)': 'पता (ज़रूरी नहीं)',
        'Adjust': 'बदलें',
        'Adjust Attendance': 'हाज़िरी बदलें',
        'Adjust Leave Balance': 'छुट्टी का हिसाब बदलें',
        'Administration': 'प्रशासन',
        'All changes are recorded permanently': 'हर बदलाव हमेशा के लिए दर्ज होता है',
        'All markers': 'सभी दर्ज करने वाले',
        'Allowed Leaves per Month': 'महीने में मिलने वाली छुट्टी',
        'Allowed Leaves/Month': 'महीने में मिलने वाली छुट्टी',
        'Amount deducted for each extra leave day':
            'हर अतिरिक्त छुट्टी के दिन पर कटने वाली रक़म',
        'Any active assignment they already have is closed and replaced.':
            'उनकी कोई भी चालू नियुक्ति बंद करके नई लगा दी जाएगी।',
        'Applies to all three methods above': 'ऊपर के तीनों तरीक़ों पर लागू',
        'Apply Late Fine': 'देर से आने पर जुर्माना लगाएँ',
        'Apply Leave Policy': 'छुट्टी का नियम लागू करें',
        'Apply Overtime': 'ओवरटाइम लागू करें',
        'Off: hours after the shift are not counted and not paid.':
            'बंद हो तो शिफ़्ट के बाद के घंटे न गिने जाते हैं, न उनका पैसा जुड़ता है।',
        'Your rate': 'अपना रेट',
        'Archive/Restore': 'संग्रह / वापस लाएँ',
        'Archived': 'संग्रह में',
        'Assign Worker': 'मज़दूर को साइट पर लगाएँ',
        'Assigned Projects': 'दिए गए प्रोजेक्ट',
        'Assigned Sites': 'दी गई साइटें',
        'At least 8 characters': 'कम से कम 8 अक्षर',
        'Attendance activity from all sites': 'सभी साइटों की हाज़िरी गतिविधि',
        'Attendance allowed if present': 'आने पर हाज़िरी लग सकती है',
        'Attendance list pages': 'हाज़िरी सूची के पन्ने',
        'Selected':
            'चुना गया',
        'Tap the camera to add one. The worker ID and QR code are made when you save.':
            'जोड़ने के लिए कैमरा दबाएँ। मज़दूर आईडी और QR कोड सेव करने पर बनते हैं।',
        'Tap the camera to replace the photo':
            'फ़ोटो बदलने के लिए कैमरा दबाएँ',
        'Login': 'लॉगिन',
        'Register': 'खाता बनाएँ',
        'Set New Password': 'नया पासवर्ड सेट करें',
        'Welcome': 'स्वागत है',
        '0 selected':
            '0 चुने गए',
        '7 days free, then ₹29/month or ₹319/year':
            '7 दिन मुफ़्त, फिर ₹29 महीना या ₹319 साल',
        'Activate':
            'चालू करें',
        'Amount (₹)':
            'रक़म (₹)',
        # The scanner's payment section: an advance booked at the gate, on
        # the same card that marks the worker present.
        'Payment':
            'भुगतान',
        'Record payment':
            'भुगतान दर्ज करें',
        'Note (optional)':
            'टिप्पणी (ज़रूरी नहीं)',
        'Deducted from pay':
            'तनख़्वाह से कटेगा',
        'Added to pay':
            'तनख़्वाह में जुड़ेगा',
        'Assign / Transfer':
            'नियुक्त करें / तबादला',
        'Auto-Generated':
            'अपने आप बनेगा',
        # On the dues screen: he is listed because he is still owed, not
        # because he still turns up.
        'Has left · still owed': 'जा चुका · पैसा बाक़ी',
        'Deactivate':
            'काम छोड़ दिया',
        'Deactivate Worker':
            'मज़दूर ने काम छोड़ दिया',
        'Half Day on a Closed Day':
            'बंदी के दिन आधा दिन',
        'Half-day rate remains active for this many minutes after half-shift time.':
            'आधी शिफ़्ट के बाद इतने मिनट तक आधे दिन का रेट चलता है।',
        'If the worker already has an active assignment, it is closed automatically as a transfer the day before the new start date.':
            'अगर मज़दूर की कोई नियुक्ति पहले से चालू है, तो वह नई तारीख़ से एक दिन पहले तबादले के तौर पर अपने आप बंद हो जाती है।',
        "Late minutes and overtime are recalculated automatically from the worker's shift settings.":
            'देर के मिनट और ओवरटाइम मज़दूर की शिफ़्ट सेटिंग से अपने आप दोबारा गिने जाते हैं।',
        'Mark as inactive — keeps all records':
            'हाज़िरी की सूची से हटेगा, सारा रिकॉर्ड रहेगा',
        'No modifications yet. Promotions, salary changes and category changes are logged here permanently.':
            'अभी कोई बदलाव नहीं। पद, तनख़्वाह और श्रेणी के बदलाव यहाँ हमेशा के लिए दर्ज होते हैं।',
        'These users log in with their mobile number. They can mark attendance, scan QR codes and view workers on their assigned sites. They never see pay.':
            'ये उपयोगकर्ता अपने मोबाइल नंबर से लॉगिन करते हैं। ये हाज़िरी लगा सकते हैं, QR स्कैन कर सकते हैं और अपनी दी गई साइटों के मज़दूर देख सकते हैं। मज़दूरी इन्हें कभी नहीं दिखती।',
        # Keywords the application stored itself — a pay type, a status, an
        # employee category — printed through the lterm filter. They were
        # appearing raw in the middle of Hindi on the worker screens.
        'permanent':
            'पक्का',
        'contract': 'ठेके पर',
        'temporary': 'अस्थायी',
        'active': 'चालू',
        'inactive': 'काम पर नहीं',
        'daily': 'दिहाड़ी',
        'monthly': 'महीने की',
        'hourly': 'घंटे की',
        'project': 'ठेके की',
        'present': 'हाज़िर',
        'absent': 'ग़ैरहाज़िर',
        'late': 'देर से',
        'half day': 'आधा दिन',
        # The status words a notification title ends in. 'present', 'absent',
        # 'late' and 'half day' were already here; these three were the ones
        # a bulk mark or a check-out writes and nothing could translate.
        'on leave': 'छुट्टी पर',
        'checked out': 'छुट्टी हो गई',
        'worker': 'मज़दूर',
        'leave': 'छुट्टी',
        'not marked': 'नहीं लगी',
        'disabled': 'बंद',

        # Composites: a figure and a word side by side. Each needed the word
        # pulled out of the markup, because a dictionary cannot translate
        # "₹800/day" as one lump.
        'month': 'महीना',
        'hour': 'घंटा',
        '%(sum)s/project': '%(sum)s/ठेका',
        'New %(type)s rate (₹)': 'नई %(type)s दर (₹)',
        # The one label on the selection bar that had no Hindi. Its
        # neighbours — Disable, Activate, Restore, Delete — all did, which
        # is why it sat there alone in English.
        'Enable': 'चालू करें',
        # A month whose wage was already taken as peshgi. Nothing is
        # payable, and saying "pending" would promise a wage that is not
        # coming.
        # He is off the roster but this month was his, so the payroll
        # screen still has to pay him.
        'Has left': 'काम छोड़ चुका',
        'Already drawn': 'पहले ले लिया',

        # The dialogs that destroy things. Ten of the eleven were raw
        # English, so on a Hindi phone the last thing between a man's whole
        # wage record and oblivion was a sentence its owner could not read.
        # The gap tool never saw them: it reads the text between tags, and
        # an attribute is not text between tags.
        'Open the profile of %(name)s': '%(name)s की प्रोफ़ाइल खोलें',
        'Download as Excel': 'एक्सेल में डाउनलोड करें',
        'Delete this closed day?': 'यह बंदी की तारीख़ मिटाएँ?',
        'Remove your profile photo?': 'अपनी फ़ोटो हटाएँ?',
        'Delete this site permanently?':
            'यह साइट हमेशा के लिए मिटाएँ?',
        'Delete this project permanently?':
            'यह प्रोजेक्ट हमेशा के लिए मिटाएँ?',
        'Delete this task permanently?':
            'यह काम हमेशा के लिए मिटाएँ?',
        'Delete this department?': 'यह विभाग मिटाएँ?',
        'Delete this attendance user?': 'यह हाज़िरी वाला लॉगिन मिटाएँ?',
        'Delete this transaction permanently?':
            'यह लेनदेन हमेशा के लिए मिटाएँ?',
        'End the current assignment for %(name)s?':
            '%(name)s की मौजूदा तैनाती ख़त्म करें?',
        'Permanently delete %(name)s? No attendance or money is on record yet. It cannot be undone.':
            '%(name)s को हमेशा के लिए मिटाएँ? अभी कोई हाज़िरी या पैसा दर्ज नहीं है। यह वापस नहीं आएगा।',
        'Added by mistake. Nothing is on record yet.':
            'ग़लती से जुड़ा था। अभी कुछ दर्ज नहीं है।',
        'This worker cannot be deleted': 'यह मज़दूर मिटाया नहीं जा सकता',
        'On record: %(att)s day(s) of attendance, %(pay)s month(s) of wages, %(txn)s money entry(s).':
            'दर्ज है: %(att)s दिन की हाज़िरी, %(pay)s महीने की तनख़्वाह, %(txn)s पैसे की एंट्री।',
        'Working here: %(n)s': 'काम पर: %(n)s',
        'Have left: %(n)s': 'काम छोड़ चुके: %(n)s',
        'Nobody has left yet.': 'अभी किसी ने काम नहीं छोड़ा।',
        'Deactivate %n %s? They will stop appearing in attendance. Every record stays.':
            '%n मज़दूरों ने काम छोड़ दिया? वे हाज़िरी में नहीं दिखेंगे। सारा रिकॉर्ड रहेगा।',
        'Delete %n %s? Only names added by mistake are deleted. Anyone with attendance or money on record stays.':
            '%n मज़दूर मिटाएँ? सिर्फ़ ग़लती से जुड़े नाम मिटेंगे। जिनकी हाज़िरी या पैसा दर्ज है, वे रहेंगे।',
        # The rule those counts are about. A settled man's delete really
        # does destroy the register: measured, 92 days of muster roll and
        # three paid wage months, kept nowhere afterwards. Rule 26(5) of
        # the Minimum Wages (Central) Rules asks for three years.
        'Indian rules require wage and attendance registers to be kept for three years after the last entry.':
            'भारतीय नियमों के मुताबिक़ मज़दूरी और हाज़िरी का रजिस्टर आख़िरी '
            'एंट्री के बाद तीन साल तक रखना ज़रूरी है।',
        # Paid without a single attendance mark. The figure looks like any
        # other month, which is exactly why it has to be said.
        'Attendance never marked': 'हाज़िरी कभी नहीं लगी',
        # A man who has left is never going to be marked absent by anybody,
        # so the rest of his month pays itself. The figure is exact: days
        # times the rate the month was actually priced at.
        '%(count)s worker(s) have left, but %(days)s unmarked day(s) are still being paid.':
            '%(count)s मज़दूर, जो काम छोड़ चुके हैं, उन %(days)s दिनों का पैसा '
            'पा रहे हैं जिन पर किसी ने हाज़िरी नहीं लगाई।',
        'Nobody will mark them absent now, so those days pay themselves. Mark the days they did not work, or pay a part amount when you hand the money over.':
            'अब उन्हें कोई गैरहाज़िर नहीं लगाएगा, इसलिए वे दिन अपने आप जुड़ '
            'जाते हैं। जिन दिनों वे नहीं आए उन पर गैरहाज़िर लगा दें, या पैसा '
            'देते वक़्त उतना ही दें जितना बनता है।',
        '%(days)s unmarked day(s) being paid':
            'बिना हाज़िरी के %(days)s दिन का पैसा',
        # Overtime recorded with no rate to price it. The hours are real and
        # on the payslip; the money is zero and nothing used to say so.
        '%(hours)s overtime hour(s) are recorded this month with no overtime rate set, for %(count)s worker(s).':
            'इस महीने %(count)s मज़दूरों के %(hours)s घंटे ओवरटाइम दर्ज हैं, '
            'पर ओवरटाइम का रेट तय नहीं है।',
        'Nothing is being paid for those hours. Set an overtime rate on the worker, or switch overtime off if it is not paid here.':
            'उन घंटों का कोई पैसा नहीं दिया जा रहा। मज़दूर पर ओवरटाइम का रेट '
            'भर दें, या अगर यहाँ ओवरटाइम का पैसा नहीं मिलता तो ओवरटाइम बंद '
            'कर दें।',
        '%(hours)s overtime hour(s) unpaid: no rate':
            '%(hours)s घंटे ओवरटाइम बिना पैसे: रेट नहीं है',
        # A settled month is frozen at what it was paid at. If the attendance
        # was corrected afterwards, the account carries the difference and
        # this row used to say nothing about it.
        'Worth %(amount)s more since it was paid':
            'पैसा देने के बाद से %(amount)s ज़्यादा बनता है',
        'Worth %(amount)s less since it was paid':
            'पैसा देने के बाद से %(amount)s कम बनता है',
        # On the payslip itself, which is the sheet the worker keeps. The
        # figure beside "Net Payable" is what the month is worth now; this
        # says what was actually handed over, and the gap.
        '%(paid)s was handed over for this month. %(owed)s is still owed.':
            'इस महीने के लिए %(paid)s दिए गए। %(owed)s अभी बाक़ी है।',
        '%(paid)s was handed over for this month. %(owed)s is still owed, because the attendance changed after payment.':
            'इस महीने के लिए %(paid)s दिए गए थे। %(owed)s अभी बाक़ी है, '
            'क्योंकि पैसा देने के बाद हाज़िरी बदली।',
        '%(paid)s was handed over for this month, which is %(extra)s more than it now comes to, because the attendance changed after payment.':
            'इस महीने के लिए %(paid)s दिए गए थे, जो अब बनने वाली रक़म से '
            '%(extra)s ज़्यादा है, क्योंकि पैसा देने के बाद हाज़िरी बदली।',
        '%(count)s worker(s) are being paid with no attendance marked at '
        'all this month.':
            'इस महीने %(count)s मज़दूरों को तनख़्वाह मिल रही है जबकि उनकी '
            'हाज़िरी एक बार भी नहीं लगी।',
        'Days nobody marked count as paid, which is your setting. Mark the '
        'month or change that setting if this is not right.':
            'जिन दिनों किसी ने हाज़िरी नहीं लगाई वे मिले हुए माने जाते हैं '
            '— यह आपकी ही सेटिंग है। अगर यह ठीक नहीं है तो महीने की '
            'हाज़िरी लगाएँ या वह सेटिंग बदलें।',
        # How a mark got made, written into a notification's second line.
        'qr scan': 'QR स्कैन',
        'scanner': 'स्कैनर',
        'bulk': 'एक साथ कई',
        'manual': 'हाथ से',
        '%(count)sm late': '%(count)s मिनट देर',
        'Enabled': 'चालू',
        'deadline': 'आख़िरी तारीख़',
        'worker override': 'मज़दूर का अलग नियम',
        'company-wide': 'पूरी कंपनी के लिए',
        'deductions': 'कटौती',
        'Save Assignment': 'तैनाती सेव करें',
        'Save Salary Policy': 'तनख़्वाह का नियम सेव करें',
        '%(count)s day(s) delayed': '%(count)s दिन की देरी',
        'How a fixed monthly salary becomes a payable amount. It applies '
        'to the %(count)s worker(s) on a monthly salary.':
            'तय महीने की तनख़्वाह देने लायक़ रक़म कैसे बनती है। यह महीने की '
            'तनख़्वाह वाले %(count)s मज़दूरों पर लागू होता है।',
        'A month already marked Paid keeps the figures it was paid with — '
        'changing a rule here never rewrites it.':
            'जो महीना दे दिया गया लग चुका है, उसमें वही आँकड़े रहेंगे जिन '
            'पर पैसा दिया गया था — यहाँ नियम बदलने से वे कभी नहीं बदलते।',
        '%(count)s worker(s) have their own rule. These settings do not apply to them.':
            '%(count)s मज़दूरों के अपने अलग नियम हैं, वे इन सेटिंग्स को '
            'नहीं मानते।',
        'No company policy is saved yet. Each worker is calculated from the leave quota and deduction rate already on their own record, exactly as before. Saving here switches everyone to these rules.':
            'अभी कंपनी का कोई नियम सेव नहीं है। हर मज़दूर का हिसाब उसके ही '
            'रिकॉर्ड में पहले से दर्ज छुट्टी के कोटे और कटौती की दर से हो '
            'रहा है, बिल्कुल पहले जैसा। यहाँ सेव करने पर सब इन नियमों पर '
            'आ जाएँगे।',
        'With the Fixed % method the bonus applies to the half-day base '
        'amount. With the Hours or Minutes methods only the time actually '
        'logged is used.':
            'तय % वाले तरीक़े में बोनस आधे दिन की मूल रक़म पर लगता है। '
            'घंटे या मिनट वाले तरीक़ों में सिर्फ़ दर्ज हुआ असली समय गिना '
            'जाता है।',
        'Attendance marked by site users will appear here.':
            'साइट के उपयोगकर्ताओं की लगाई हाज़िरी यहाँ दिखेगी।',
        'Authorized Attendance Users': 'हाज़िरी के अधिकार वाले उपयोगकर्ता',
        'Available': 'बाक़ी',
        'Base Wage': 'मूल मज़दूरी',
        'Basic Details': 'बुनियादी जानकारी',
        'Blank = deduct at the rounded daily salary.':
            'ख़ाली = पूर्णांकित दिहाड़ी के हिसाब से कटौती।',
        'Built For Daily Operations': 'रोज़ के काम के लिए बना',
        'Business Name': 'कंपनी का नाम',
        'Carry unused leave forward': 'बची छुट्टी आगे ले जाएँ',
        'Category (optional)': 'श्रेणी (ज़रूरी नहीं)',
        'Changed': 'बदला',
        'Check-in': 'आना',
        'Check-out': 'जाना',
        'Choose a strong password for your account':
            'अपने खाते के लिए मज़बूत पासवर्ड चुनें',
        'Cleaning': 'सफ़ाई',
        'Closed day bonus': 'बंदी का इनाम',
        'Closed Day Calculation Basis': 'बंदी के दिन के हिसाब का आधार',
        'Closed Day Payment': 'बंदी के दिन का भुगतान',
        'Closed Days Worked': 'बंदी के दिन जिनमें काम हुआ',
        'Cloud Sync': 'क्लाउड सिंक',
        'Company-wide': 'पूरी कंपनी में',
        'Completion date': 'पूरा होने की तारीख़',
        'Confirm Password': 'पासवर्ड दोबारा',
        'Confirm your password': 'अपना पासवर्ड दोबारा डालें',
        'Construction': 'निर्माण',
        'Contact person': 'संपर्क व्यक्ति',
        'Contact phone': 'संपर्क फ़ोन',
        'Contract': 'ठेके पर',
        'Covers approved leave first, then absences.':
            'पहले मंज़ूर छुट्टी, फिर ग़ैरहाज़िरी में गिनी जाती है।',
        'Create Your Account': 'अपना खाता बनाएँ',
        'Create a strong password': 'मज़बूत पासवर्ड बनाएँ',
        'Credit or debit accumulated leave days': 'जमा छुट्टी के दिन जोड़ें या घटाएँ',
        'Current assignment will be closed as a transfer':
            'मौजूदा नियुक्ति तबादले के तौर पर बंद होगी',
        'Daily progress and trend visibility': 'रोज़ की प्रगति और रुझान दिखते हैं',
        'Daily salary rounding': 'दिहाड़ी का पूर्णांकन',
        'Days (+ credit / − debit)': 'दिन (+ जोड़ें / − घटाएँ)',
        'Days Marked': 'दर्ज किए दिन',
        'Days Present': 'हाज़िर दिन',
        'Days before the joining date are never paid or deducted.':
            'भर्ती से पहले के दिनों का न पैसा मिलता है न कटौती होती है।',
        'Days worked while closed — bonus earned': 'बंदी में किए गए दिन — कमाया हुआ इनाम',
        'Deadline': 'आख़िरी तारीख़',
        'Deduct for unpaid absences': 'बिना तनख़्वाह ग़ैरहाज़िरी पर कटौती',
        'Deduction rate per day': 'रोज़ की कटौती का रेट',
        'Delay Penalty (project-based workers)': 'देरी का जुर्माना (प्रोजेक्ट वाले मज़दूर)',
        'Delete Worker': 'मज़दूर हटाएँ',
        'Department name': 'विभाग का नाम',
        'Description (optional)': 'ब्योरा (ज़रूरी नहीं)',
        'Detailed Statistics': 'विस्तृत आँकड़े',
        'Effective Date': 'लागू होने की तारीख़',
        'Eligible days': 'गिने जाने वाले दिन',
        'Email (Optional)': 'ईमेल (ज़रूरी नहीं)',
        'Email Address': 'ईमेल पता',
        'Emergency closing': 'आपात बंदी',
        'Worker Information': 'मज़दूर की जानकारी',
        'Worker Type': 'मज़दूर का प्रकार',
        'Enable extra pay when a worker is present on a closed day':
            'बंदी या छुट्टी के दिन काम करने पर अतिरिक्त रक़म चालू करें',
        'Enable/Disable': 'चालू / बंद',
        'End Time': 'ख़त्म होने का समय',
        'End date': 'ख़त्म होने की तारीख़',
        'Enter mobile number': 'मोबाइल नंबर डालें',
        'Enter your account email': 'अपने खाते का ईमेल डालें',
        'Enter your business name': 'अपनी कंपनी का नाम डालें',
        'Enter your email': 'अपना ईमेल डालें',
        'Enter your full name': 'अपना पूरा नाम डालें',
        'Entire company': 'पूरी कंपनी',
        'Estimated Net Pay': 'अनुमानित मिलने वाली रक़म',
        'Extra Leave / Leave Adjustment': 'अतिरिक्त छुट्टी / छुट्टी में बदलाव',
        'Extra Leave Days': 'अतिरिक्त छुट्टी के दिन',
        'Factory': 'कारख़ाना',
        'Fast Setup': 'तेज़ सेटअप',
        'Fixed % on Daily Rate': 'दिहाड़ी पर तय %',
        'Fixed amount for the project cycle.': 'प्रोजेक्ट के पूरे चक्र की तय रक़म।',
        'Fixed number of days': 'तय संख्या में दिन',
        'Fixed ₹ / delayed day': 'तय ₹ / देरी के दिन',
        'Flat bonus on top of full-day salary': 'पूरे दिन की तनख़्वाह के ऊपर सीधा इनाम',
        'Forgot Password': 'पासवर्ड भूल गए',
        'Full time': 'पूरा समय',
        'Full name': 'पूरा नाम',
        'GST No.': 'जीएसटी नं.',
        'Half Day Grace Window (Minutes)': 'आधे दिन की छूट (मिनट)',
        'Half Day Rate': 'आधे दिन का रेट',
        'Half-Day Grace': 'आधे दिन की छूट',
        'Half-day rate remains active for this many minutes after half-shift time':
            'आधी शिफ़्ट के बाद इतने मिनट तक आधे दिन का रेट चलता है',
        'Hourly Wage': 'घंटे की मज़दूरी',
        'Hours logged × hourly rate × (1 + %)': 'दर्ज घंटे × घंटे का रेट × (1 + %)',
        'ID Card': 'आईडी कार्ड',
        'Individual project': 'एक प्रोजेक्ट',
        'Individual site': 'एक साइट',
        'Join Date': 'भर्ती की तारीख़',
        'Join the smart way to manage attendance':
            'हाज़िरी संभालने का समझदार तरीक़ा अपनाएँ',
        'Late Days': 'देर वाले दिन',
        'Late Deduction/Day': 'देर पर रोज़ की कटौती',
        'Late Fine Rate': 'देर के जुर्माने का रेट',
        'Late Policy': 'देर से आने का नियम',
        'Late Policy Deductions': 'देर से आने पर कटौती',
        'Late minutes and overtime are recalculated automatically from the worker’s shift.':
            'देर के मिनट और ओवरटाइम मज़दूर की शिफ़्ट से अपने आप दोबारा गिने जाते हैं।',
        'Leave Days (+ credit / − debit)': 'छुट्टी के दिन (+ जोड़ें / − घटाएँ)',
        'Leave Deduction per Day': 'छुट्टी पर रोज़ की कटौती',
        'Leave Deduction/Day': 'छुट्टी पर रोज़ की कटौती',
        'Leave Policy': 'छुट्टी का नियम',
        'Leave Policy Deductions': 'छुट्टी के नियम से कटौती',
        'Leave Type': 'छुट्टी का प्रकार',
        'Leave allowance (days per month)': 'महीने में मिलने वाली छुट्टी (दिन)',
        'Empty: daily salary': 'ख़ाली: दिहाड़ी के बराबर',
        'Leave days per month': 'महीने में छुट्टी के दिन',
        'Live Insights': 'लाइव जानकारी',
        'Live Reports': 'लाइव रिपोर्ट',
        'Loading day…': 'दिन लोड हो रहा है…',
        'Try again': 'फिर से करें',
        'Locked': 'बंद',
        'Logo': 'लोगो',
        'Made For Every Worksite': 'हर साइट के लिए बना',
        'Manage': 'संभालें',
        'Manage sites & projects': 'साइट और प्रोजेक्ट संभालें',
        'Mark all read': 'सब पढ़ा हुआ चिह्नित करें',
        'Minutes logged × minute rate × (1 + %)': 'दर्ज मिनट × मिनट का रेट × (1 + %)',
        'Mobile Number': 'मोबाइल नंबर',
        'Mobile number (login ID)': 'मोबाइल नंबर (लॉगिन आईडी)',
        'Mobile number verification is required before signup.':
            'खाता बनाने से पहले मोबाइल नंबर की पुष्टि ज़रूरी है।',
        'Modification History': 'बदलाव का इतिहास',
        'Modification Type': 'बदलाव का प्रकार',
        'Modify Worker': 'मज़दूर में बदलाव',
        'Monthly Summary': 'महीने का सारांश',
        'Monthly Working Days': 'महीने में काम के दिन',
        'Monthly salary basis': 'महीने की तनख़्वाह का आधार',
        'National': 'राष्ट्रीय',
        'Net payable': 'देने योग्य रक़म',
        'New': 'नया',
        'New Designation': 'नया पद',
        'No Notifications': 'कोई सूचना नहीं',
        'No Work, No Pay': 'काम नहीं तो पैसा नहीं',
        # Said where the toggle used to sit in the monthly section, because
        # the toggle did nothing there and the employer had no way to know.
        'For a monthly salary, absences follow the salary rule: the paid leaves allowed each month and the cut for each extra day. No Work, No Pay applies to daily wages only.':
            'महीने की तनख़्वाह में गैरहाज़िरी तनख़्वाह के नियम से चलती है — '
            'महीने में कितनी छुट्टी पैसे के साथ मिलती है, और उससे ज़्यादा हर '
            'दिन पर कितना कटेगा। “काम नहीं तो पैसा नहीं” सिर्फ़ दिहाड़ी पर '
            'लागू होता है।',
        'No attendance allowed': 'हाज़िरी नहीं लग सकती',
        'No attendance users yet.': 'अभी कोई हाज़िरी वाला उपयोगकर्ता नहीं।',
        'No change': 'कोई बदलाव नहीं',
        'No departments of your own yet.': 'अभी आपका अपना कोई विभाग नहीं।',
        'No modifications yet. Promotions, salary changes and category changes are recorded here.':
            'अभी कोई बदलाव नहीं। पद, तनख़्वाह और श्रेणी के बदलाव यहाँ दर्ज होते हैं।',
        'No penalty': 'कोई जुर्माना नहीं',
        'No projects available — add projects in Settings':
            'कोई प्रोजेक्ट नहीं — सेटिंग में प्रोजेक्ट जोड़ें',
        'No projects yet. Add your first project above.':
            'अभी कोई प्रोजेक्ट नहीं। ऊपर अपना पहला प्रोजेक्ट जोड़ें।',
        'No projects yet. Empty = all projects.':
            'अभी कोई प्रोजेक्ट नहीं। ख़ाली = सभी प्रोजेक्ट।',
        'No sites available — add sites first. Empty = all sites.':
            'कोई साइट नहीं — पहले साइट जोड़ें। ख़ाली = सभी साइटें।',
        'No sites available — add sites in Settings':
            'कोई साइट नहीं — सेटिंग में साइट जोड़ें',
        'No sites yet. Add your first site above.':
            'अभी कोई साइट नहीं। ऊपर अपनी पहली साइट जोड़ें।',
        'No tasks yet. Add your first task above.':
            'अभी कोई काम नहीं। ऊपर अपना पहला काम जोड़ें।',
        'No transactions yet. Advances, loans and bonuses will appear here.':
            'अभी कोई लेन-देन नहीं। पेशगी, क़र्ज़ और इनाम यहाँ दिखेंगे।',
        'Not assigned to any project or site.': 'किसी प्रोजेक्ट या साइट पर नहीं लगे हैं।',
        'Note': 'नोट',
        'Number of leaves without salary deduction': 'बिना कटौती वाली छुट्टी की संख्या',
        'Office': 'दफ़्तर',
        'One-time Bonus': 'एकमुश्त इनाम',
        'Optional': 'ज़रूरी नहीं',
        'Other': 'अन्य',
        'Other Note': 'दूसरा नोट',
        'Override for this worker': 'इस मज़दूर के लिए अलग नियम',
        'Overtime Pay': 'ओवरटाइम की रक़म',
        'Overtime Rate': 'ओवरटाइम का रेट',
        'Overtime and late deductions included': 'ओवरटाइम और देर की कटौती शामिल',
        'Owner Name': 'मालिक का नाम',
        'PDF Report': 'PDF रिपोर्ट',
        'Paid monthly leave': 'महीने की तनख़्वाह वाली छुट्टी',
        'Part time': 'आधा समय',
        'Leave it empty to keep the old one.': 'पुराना ही रखना है तो ख़ाली छोड़ दें।',
        'Payment Information': 'भुगतान की जानकारी',
        'Payment Settings': 'भुगतान की सेटिंग',
        'Payroll Policies': 'वेतन के नियम',
        'Payroll Ready': 'वेतन के लिए तैयार',
        'Per Day': 'प्रतिदिन',
        'Per Hour': 'प्रति घंटा',
        'Per Minute': 'प्रति मिनट',
        'Permanent': 'पक्का',
        'Permanently remove — cannot be undone': 'हमेशा के लिए हटाएँ — वापस नहीं आएगा',
        'Personal Information': 'निजी जानकारी',
        'Designation (the work they do)': 'पद / काम',
        'Present + Late': 'हाज़िर + देर से',
        'Present Days': 'हाज़िर दिन',
        'Press and hold a closed day to select several at once.':
            'एक साथ कई चुनने के लिए किसी बंदी के दिन को दबाकर रखें।',
        'Press and hold a notification to select several at once.':
            'एक साथ कई चुनने के लिए किसी सूचना को दबाकर रखें।',
        'Privacy Policy': 'निजता नीति',
        'Profiles, roles, and contract details': 'प्रोफ़ाइल, पद और ठेके की जानकारी',
        'Project Amount': 'ठेके की रक़म',
        'Project Based': 'ठेका',
        'Project Deadline': 'प्रोजेक्ट की आख़िरी तारीख़',
        'Project name': 'प्रोजेक्ट का नाम',
        'Promote': 'रेट / पद बदलें',
        'Promotion (designation + salary)': 'पद और तनख़्वाह बदलें',
        'QR Attendance': 'QR से हाज़िरी',
        'Quick and secure daily check-ins': 'तेज़ और सुरक्षित रोज़ाना हाज़िरी',
        'Re-enter password': 'पासवर्ड दोबारा डालें',
        'Reason': 'वजह',
        'Reason / details': 'वजह / ब्योरा',
        'Reason for adjustment': 'बदलाव की वजह',
        'Recent Attendance': 'हाल की हाज़िरी',
        'Recent Records': 'हाल के रिकॉर्ड',
        'Recent policy changes': 'हाल के नियम बदलाव',
        'Reg. No.': 'रजिस्ट्रेशन नं.',
        'Reset Your Password': 'अपना पासवर्ड बदलें',
        'Retail': 'दुकान',
        'Salary Calculation Policy': 'तनख़्वाह के हिसाब का नियम',
        'Salary Increment': 'तनख़्वाह में बढ़ोतरी',
        'Salary calculation method': 'तनख़्वाह का हिसाब लगाने का तरीक़ा',
        'Salary is divided by this to get a daily rate.':
            'तनख़्वाह को इससे भाग देकर दिहाड़ी निकलती है।',
        'Salary rules decide what people are paid, so every change is recorded.':
            'तनख़्वाह के नियम तय करते हैं कि किसे कितना मिलेगा, इसलिए हर बदलाव दर्ज होता है।',
        'Save Attendance User': 'हाज़िरी वाला उपयोगकर्ता सेव करें',
        'Save Project': 'प्रोजेक्ट सेव करें',
        'Save Site': 'साइट सेव करें',
        'Save Task': 'काम सेव करें',
        'Save override': 'अलग नियम सेव करें',
        'Search name or worker ID…': 'नाम या मज़दूर आईडी खोजें…',
        'Security': 'सुरक्षा',
        'Select Department': 'विभाग चुनें',
        'Select Pay Type': 'मज़दूरी का प्रकार चुनें',
        'Select Type': 'प्रकार चुनें',
        'Select all': 'सब चुनें',
        'Set a New Password': 'नया पासवर्ड सेट करें',
        'Site name': 'साइट का नाम',
        'Special Incentive': 'ख़ास प्रोत्साहन',
        'Standard Hours / Day': 'रोज़ के तय घंटे',
        'Start Date': 'शुरू होने की तारीख़',
        'Start Time': 'शुरू होने का समय',
        'Start Your Free Trial': 'मुफ़्त आज़माना शुरू करें',
        'Start date': 'शुरू होने की तारीख़',
        'Start managing attendance efficiently': 'हाज़िरी को बेहतर तरीक़े से संभालें',
        'Task name': 'काम का नाम',
        'Temporary': 'कच्चा',
        'Terms of Service': 'सेवा की शर्तें',
        'These users log in with their mobile number. They can only mark attendance.':
            'ये उपयोगकर्ता अपने मोबाइल नंबर से लॉगिन करते हैं। ये सिर्फ़ हाज़िरी लगा सकते हैं।',
        'This Month\'s Summary': 'इस महीने का सारांश',
        'Total Closed Day Bonus': 'बंदी का कुल इनाम',
        'Total Records': 'कुल रिकॉर्ड',
        'Total Working Days': 'कुल काम के दिन',
        'Total net payable': 'कुल देने योग्य रक़म',
        'Unlimited Workers': 'असीमित मज़दूर',
        'Unpaid': 'बिना भुगतान',
        'Unspecified': 'तय नहीं',
        'Update profile details': 'प्रोफ़ाइल की जानकारी बदलें',
        'Used to derive daily rate': 'दिहाड़ी निकालने के लिए',
        'Shift counting only. The salary basis is in Settings.':
            'सिर्फ़ शिफ़्ट गिनने के लिए। तनख़्वाह का हिसाब सेटिंग्स में है।',
        'Used to derive hourly rate': 'घंटे का रेट निकालने के लिए',
        'Used when worked time is up to 50% of shift hours.':
            'जब काम का समय शिफ़्ट के 50% तक हो तब लगता है।',
        'Value': 'रक़म',
        'View Details': 'ब्योरा देखें',
        'We\'ll email you a reset link': 'हम आपको ईमेल पर लिंक भेजेंगे',
        'Work Details': 'काम की जानकारी',
        'Work Information': 'काम की जानकारी',
        'Worker Photo': 'मज़दूर की फ़ोटो',
        'Worker Profile': 'मज़दूर की प्रोफ़ाइल',
        'Worker Records': 'मज़दूर के रिकॉर्ड',
        'Working Hours': 'काम के घंटे',
        'You are offline': 'आप ऑफ़लाइन हैं',
        'deducted': 'काटी गई',
        'e.g. 10 for 10%': 'जैसे 10% के लिए 10',
        'e.g. Approved extra leave': 'जैसे मंज़ूर की गई अतिरिक्त छुट्टी',
        'e.g. Senior Supervisor': 'जैसे वरिष्ठ सुपरवाइज़र',
        'e.g. finishing work': 'जैसे फ़िनिशिंग का काम',
        'e.g. Diwali, repair work': 'जैसे दिवाली, मरम्मत',
        'eligible days': 'गिने जाने वाले दिन',
        'per day': 'प्रतिदिन',
        '— No project —': '— कोई प्रोजेक्ट नहीं —',
        '— No site —': '— कोई साइट नहीं —',
        '— No task —': '— कोई काम नहीं —',
        '— None —': '— कोई नहीं —',
    },
}


#: Weekday and month names, because strftime only knows the server's C locale
#: and a date header reading "Tuesday, October 20" on an otherwise Hindi
#: screen is the single most visible place the translation gives up.
#: Weekdays are indexed by date.weekday() — Monday first.
WEEKDAYS = {
    'hi': ['सोमवार', 'मंगलवार', 'बुधवार', 'गुरुवार', 'शुक्रवार', 'शनिवार', 'रविवार'],
}
WEEKDAYS_SHORT = {
    'hi': ['सोम', 'मंगल', 'बुध', 'गुरु', 'शुक्र', 'शनि', 'रवि'],
}
MONTHS = {
    'hi': ['जनवरी', 'फ़रवरी', 'मार्च', 'अप्रैल', 'मई', 'जून', 'जुलाई',
           'अगस्त', 'सितंबर', 'अक्टूबर', 'नवंबर', 'दिसंबर'],
}
MONTHS_SHORT = {
    'hi': ['जन', 'फ़र', 'मार्च', 'अप्रै', 'मई', 'जून', 'जुल',
           'अग', 'सित', 'अक्तू', 'नव', 'दिस'],
}


def month_name(number, lang, short=False):
    """Month 1-12 in the interface language, English when there is none."""
    table = (MONTHS_SHORT if short else MONTHS).get(lang)
    if table and 1 <= number <= 12:
        return table[number - 1]
    return _ENGLISH_MONTHS[number - 1] if 1 <= number <= 12 else ''


def weekday_names(lang, short=False):
    """Monday-first weekday names, English if the language has none."""
    table = (WEEKDAYS_SHORT if short else WEEKDAYS).get(lang)
    if table:
        return list(table)
    if short:
        return ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    return ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday',
            'Saturday', 'Sunday']


#: Word order differs, not just the words: "Tuesday, October 20, 2026" reads
#: as "20 अक्टूबर 2026, मंगलवार" in Hindi. Patterns not listed here keep the
#: English ordering with translated names, which is still readable.
DATE_PATTERNS = {
    'hi': {
        '%A, %B %d, %Y': '%d %B %Y, %A',
        '%B %d, %Y': '%d %B %Y',
    },
}


#: Languages whose dates always spell the month out.
FULL_MONTH_ONLY = frozenset({'hi'})


def format_date(value, fmt, lang):
    """strftime with localised day and month names.

    Only %A/%a/%B/%b are substituted; everything else is left to strftime, so
    an existing format string keeps working unchanged and an untranslated
    language comes out exactly as it does today.
    """
    if value is None:
        return ''
    if lang == DEFAULT_LANGUAGE or lang not in WEEKDAYS:
        return value.strftime(fmt)
    fmt = DATE_PATTERNS.get(lang, {}).get(fmt, fmt)
    repl = {
        '%A': WEEKDAYS[lang][value.weekday()],
        '%a': WEEKDAYS_SHORT[lang][value.weekday()],
        '%B': MONTHS[lang][value.month - 1],
        # Hindi has no short month forms in everyday use: "अग" and "नव"
        # printed on ID cards read as typos, and the full names (अगस्त,
        # नवंबर) are short anyway. Only the date formatter changes; any
        # other use of MONTHS_SHORT keeps its own forms.
        '%b': (MONTHS if lang in FULL_MONTH_ONLY else MONTHS_SHORT)[lang][value.month - 1],
    }
    # Walk the format so a literal %% is never mistaken for a directive.
    out, i = [], 0
    while i < len(fmt):
        token = fmt[i:i + 2]
        if token in repl:
            out.append(repl[token])
            i += 2
        elif token == '%%':
            out.append('%%')
            i += 2
        else:
            out.append(fmt[i])
            i += 1
    return value.strftime(''.join(out))


#: A count and what is counted: "3 worker(s)", "2 unmarked day(s)", "1 of 30
#: day(s)", and the verb after it when that has to agree.
_COUNT = re.compile(r'(?<![\w.,])(?:(\d+) of )?([+\-−]?\d[\d,]*(?:\.\d+)?)((?: [a-z-]+){0,2}) ([a-z]+)\(s\)'
                    r'((?: already| still)?)(?: (are|were|have)\b)?')
_ONE = {'are': 'is', 'were': 'was', 'have': 'has'}


def counted(text):
    """English as it is said: "1 worker is", "3 workers are", never "worker(s)".

    A sentence is written once, with (s) on what is counted: that is the form
    its Hindi hangs on, and the form a stored salary note keeps. This is the
    last thing done to it before somebody reads it.
    """
    def said(match):
        first, number, between, noun, still, verb = match.groups()
        one = lambda figure: abs(float(figure.replace(',', '').replace('−', '-'))) == 1
        if not one(number):
            noun = noun[:-1] + 'ies' if re.search('[^aeiou]y$', noun) else noun + 's'
        if verb and one(first or number):
            verb = _ONE[verb]
        return '%s%s%s %s%s%s' % (first + ' of ' if first else '', number, between, noun, still,
                                  ' ' + verb if verb else '')
    return _COUNT.sub(said, text) if text and '(s)' in text else text


class Unsaid(str):
    """An English sentence that is still to be given its count. A screen writes
    _('%(n)s worker(s)') % {'n': n}, or |replace('%n', n), and gets "1 worker"."""
    __slots__ = ()

    def __mod__(self, words):
        return counted(str.__mod__(self, words))

    def replace(self, *what):
        return Unsaid(counted(str.replace(self, *what)))


#: The salary engine writes its working out as English prose and stores it in
#: the payroll snapshot, where it is the audit record — so it must not be
#: translated at the point it is generated, or a payslip would say different
#: things depending on who happened to open it. These patterns translate it on
#: the way to the screen instead, which also covers snapshots already saved.
#: Each entry is (compiled pattern, Hindi template using \1, \2…).
# These replacements put a ₹ in front of each amount, which is right for a
# note stored before salary.py wrote its own — and gives ₹₹38,000 for one
# written after. translate_note collapses the double, so both read properly
# and the stored audit records are left exactly as they were written.
_NOTE_PATTERNS_SOURCE = {
    # For English only what is said differently now. What a month was saved with
    # stays in the database as it was written, and reads like the others.
    'en': [
        (r'^Closure day extra pay \((\S+?)% via .+\) applied\.$', r'Closed day bonus (\1%) added.'),
        (r'^(\S+) day\(s\) of this month were never marked and are charged as absences\.$',
         r'\1 day(s) of this month never marked, counted as absent.'),
        (r'^(\d+) half day\(s\) count as (\S+) day\(s\) absent\.$', r'\1 half day(s), counted as \2 day(s) absent.'),
        (r'^(\d+) attendance record\(s\) before the joining date were ignored\.$',
         r'\1 attendance record(s) from before the joining date not counted.'),
        (r'^Daily rate (\S+) x (\d+) day\(s\) basis = (\S+)\.$', r'Daily rate \1 x \2 day(s) = \3.'),
        (r'^Paid leave allowance (\S+) day\(s\) covered (.+)$', r'Paid leave allowance of \1 day(s) covered \2'),
        (r'^Up to (\d+) minutes late or early: (.+)$', r'Up to \1 minute(s) late or early: \2'),
    ],
    'hi': [
        (r'^Pro-rata minute-based daily wage applied for (\d+) day\(s\) after grace window\.$',
         r'\1 दिन का पैसा मिनट के हिसाब से जुड़ा, क्योंकि उन दिनों शिफ़्ट पूरी नहीं हुई।'),
        (r'^Half-day rate applied for (\d+) day\(s\) \(half-shift \+ (\d+) min grace window\)\.$',
         r'\1 दिन आधे दिन का रेट लगा (आधी शिफ़्ट और \2 मिनट की छूट तक)।'),
        (r'^(\S+) day\(s\) of this month were never marked and are charged as absences\.$',
         r'इस महीने \1 दिन हाज़िरी नहीं लगी। वे ग़ैरहाज़िर गिने गए।'),
        (r'^Late policy deduction applied per (\S+)\.$', lambda m: 'देर से आने की कटौती %s के हिसाब से लगी।'
         % {'day': 'दिन', 'hour': 'घंटे', 'minute': 'मिनट'}.get(m.group(1), m.group(1))),
        (r'^The delay penalty has reached the price of the job \((\S+)\), so no more is cut\.$',
         r'देरी की कटौती ठेके की पूरी रक़म (\1) तक पहुँच गई, इसलिए अब और नहीं कटती।'),
        (r'^The penalty is for the days it is late, up to the price of the job\.$', r'कटौती सिर्फ़ देर के दिनों की, और ठेके की रक़म से ज़्यादा नहीं।'),
        (r'^The penalty stays as it was\.$', r'कटौती जैसी थी वैसी रहेगी।'),
        (r"^On (\d+) day\(s\) the late fine was more than the day's pay, so only the day's pay was cut\.$",
         r'\1 दिन जुर्माना उस दिन की कमाई से ज़्यादा था, इसलिए उतना ही कटा जितनी कमाई थी।'),
        (r'^Closure day extra pay \((\S+?)% via .+\) applied\.$', r'बंदी के दिन काम करने का ज़्यादा पैसा जुड़ा (\1%)।'),
        # A notification written before notifications were reworked into
        # grouped rows. The application no longer writes this shape, but a
        # database seeded before the change still holds them, and they are
        # the only English left on an otherwise Hindi screen. The names,
        # the id, the date and the site are the employer's own data and
        # pass through untouched.
        (r'^(.+?) marked (.+?) \((\S+?)\) as (\S+) on (.+?) at (.+)$',
         r'\1 ने \2 (\3) की \5 को \6 पर हाज़िरी लगाई: \4'),
        (r'^Left on (.+?), so no salary is payable for this period\.$',
         r'\1 को काम छोड़ा, इसलिए इस महीने की तनख़्वाह नहीं बनती।'),
        (r'^Left on (.+?)\. Paid for (\S+) attended day\(s\) until then at (\S+)/day\.$',
         r'\1 को काम छोड़ा। तब तक \2 दिन की हाज़िरी का पैसा, ₹\3 रोज़ के हिसाब से।'),
        (r'^Left on (.+?), so (\d+) of (\d+) day\(s\) are eligible: (\S+) x (\d+) / (\d+) = (\S+)\.$',
         r'\1 को काम छोड़ा, इसलिए \3 में से \2 दिन गिने गए: ₹\4 × \5 / \6 = ₹\7।'),
        (r'^The account starts on (.+?), so (\d+) of (\d+) day\(s\) are counted: (\S+) x (\d+) / (\d+) = (\S+)\.$',
         r'हिसाब \1 से शुरू, इसलिए \3 में से \2 दिन गिने गए: ₹\4 × \5 / \6 = ₹\7।'),
        (r'^On a monthly salary until (.+?), so (\d+) of (\d+) day\(s\) are counted: (\S+) x (\d+) / (\d+) = (\S+)\.$',
         r'\1 तक महीने की तनख़्वाह पर, इसलिए \3 में से \2 दिन गिने गए: ₹\4 × \5 / \6 = ₹\7।'),
        (r'^On a monthly salary from (.+?), so (\d+) of (\d+) day\(s\) are counted: (\S+) x (\d+) / (\d+) = (\S+)\.$',
         r'\1 से महीने की तनख़्वाह पर, इसलिए \3 में से \2 दिन गिने गए: ₹\4 × \5 / \6 = ₹\7।'),
        (r'^On a monthly salary until (.+?), so (\d+) of (\d+) day\(s\) are counted: (\d+) x (\S+) = (\S+)\.$',
         r'\1 तक महीने की तनख़्वाह पर, इसलिए \3 में से \2 दिन गिने गए: \4 × ₹\5 = ₹\6।'),
        (r'^On a monthly salary from (.+?), so (\d+) of (\d+) day\(s\) are counted: (\d+) x (\S+) = (\S+)\.$',
         r'\1 से महीने की तनख़्वाह पर, इसलिए \3 में से \2 दिन गिने गए: \4 × ₹\5 = ₹\6।'),
        (r'^Up to (\d+) minutes late or early: not cut on (\d+) day\(s\)\.$', r'\1 मिनट तक की देर माफ़: \2 दिन पैसा नहीं कटा।'),
        (r'^Until (.+?): (\S+) a day\.$', r'\1 तक: \2 रोज़।'),
        (r'^Until (.+?): (\S+) a month\.$', r'\1 तक: \2 महीना।'),
        (r'^Until (.+?): (\S+) an hour\.$', r'\1 तक: \2 घंटा।'),
        (r'^Until (.+?): (\S+) for the job\.$', r'\1 तक: पूरे ठेके के \2।'),
        (r'^From (.+?): (\S+) a day\.$', r'\1 से: \2 रोज़।'),
        (r'^From (.+?): (\S+) a month\.$', r'\1 से: \2 महीना।'),
        (r'^From (.+?): (\S+) an hour\.$', r'\1 से: \2 घंटा।'),
        (r'^From (.+?): (\S+) for the job\.$', r'\1 से: पूरे ठेके के \2।'),
        (r'^The shift or the rules changed from (.+?)\.$', r'शिफ़्ट या नियम \1 से बदले।'),
        (r'^Half a day: (\S+) until (.+?), (\S+) from (.+?)\.$', r'आधे दिन के: \2 तक \1, \4 से \3।'),
        (r'^Half a day stays (\S+)$', r'आधे दिन के \1 ही रहेंगे'),
        (r'^([+-][\d.]+) day\(s\)$', r'\1 दिन'),
        (r'^Joined (.+?), so (\d+) of (\d+) day\(s\) are eligible: (\S+) x (\d+) / (\d+) = (\S+)\.$',
         r'\1 को भर्ती, इसलिए \3 में से \2 दिन गिने गए: ₹\4 × \5 / \6 = ₹\7।'),
        (r'^Left on (.+?), so (\d+) of (\d+) day\(s\) are eligible: (\d+) x (\S+) = (\S+)\.$',
         r'\1 को काम छोड़ा, इसलिए \3 में से \2 दिन गिने गए: \4 × ₹\5 = ₹\6।'),
        (r'^Joining date (.+?) falls after this period, so no salary is payable\.$',
         r'भर्ती की तारीख़ \1 इस अवधि के बाद है, इसलिए कोई तनख़्वाह नहीं बनती।'),
        (r'^The account starts on (.+?), after this period, so no salary is payable\.$',
         r'हिसाब \1 से शुरू है, जो इस अवधि के बाद है, इसलिए कोई तनख़्वाह नहीं बनती।'),
        (r'^The account starts on (.+?)\. Paid for (\S+) attended day\(s\) from then at (\S+)/day\.$',
         r'हिसाब \1 से शुरू। तब से \2 दिन की हाज़िरी पर ₹\3 प्रतिदिन के हिसाब से भुगतान।'),
        (r'^The account starts on (.+?), so (\d+) of (\d+) day\(s\) are counted: (\d+) x (\S+) = (\S+)\.$',
         r'हिसाब \1 से शुरू, इसलिए \3 में से \2 दिन गिने गए: \4 × ₹\5 = ₹\6।'),
        (r'^Joined (.+?)\. Paid for (\S+) attended day\(s\) from the joining date at (\S+)/day\.$',
         r'\1 को भर्ती। भर्ती की तारीख़ से \2 दिन की हाज़िरी पर ₹\3 प्रतिदिन के हिसाब से भुगतान।'),
        (r'^Joined (.+?), so (\d+) of (\d+) day\(s\) are eligible: (\d+) x (\S+) = (\S+)\.$',
         r'\1 को भर्ती, इसलिए \3 में से \2 दिन गिने गए: \4 × ₹\5 = ₹\6।'),
        (r'^Daily rate (\S+) x (\d+) day\(s\) basis = (\S+)\.$',
         r'दिहाड़ी ₹\1 × \2 दिन = ₹\3।'),
        (r'^Full monthly salary (\S+) applies\.$',
         r'पूरी महीने की तनख़्वाह ₹\1 लागू है।'),
        (r'^Deduction: (\S+) day\(s\) x (\S+) = (\S+)\.$',
         r'कटौती: \1 दिन × ₹\2 = ₹\3।'),
        (r'^Paid leave allowance (\S+) day\(s\) covered (\S+) absence\(s\) and (\S+) leave\(s\)\.$',
         r'\1 दिन की मिलने वाली छुट्टी से \2 ग़ैरहाज़िरी और \3 छुट्टी भर गई।'),
        (r'^(\d+) half day\(s\) count as (\S+) day\(s\) absent\.$',
         r'\1 आधे दिन, यानी \2 दिन की ग़ैरहाज़िरी।'),
        (r'^Absence deduction is switched off, so (\d+) half day\(s\) were not charged\.$',
         r'ग़ैरहाज़िरी पर कटौती बंद है, इसलिए \1 आधे दिन की कटौती नहीं हुई।'),
        (r'^Absence deduction is switched off, so (\d+) absent day\(s\) were not charged\.$',
         r'ग़ैरहाज़िरी पर कटौती बंद है, इसलिए \1 ग़ैरहाज़िर दिन की कटौती नहीं हुई।'),
        (r'^(\d+) attendance record\(s\) before the joining date were ignored\.$',
         r'भर्ती से पहले की \1 हाज़िरी नहीं गिनी गई।'),
        (r'^Deductions exceeded the eligible salary; net floored at 0\.$',
         r'कटौती तनख़्वाह से ज़्यादा हो गई; देने योग्य रक़म 0 रखी गई।'),
        (r'^Final payable: (\S+) - (\S+) = (\S+)\.$',
         r'देने योग्य रक़म: ₹\1 − ₹\2 = ₹\3।'),
        # Notes added by the payroll route rather than the engine.
        (r'^No-work-no-pay applied for absent days\.$',
         r'ग़ैरहाज़िर दिनों की मज़दूरी नहीं जोड़ी गई।'),
        (r'^No salary cut for (\d+) absent day\(s\) when the office closed at half day\.$',
         r'जिन \1 दिन दफ़्तर आधे दिन बंद रहा, उन ग़ैरहाज़िर दिनों का वेतन नहीं काटा गया।'),
        (r'^Hourly wage is based on check-in/check-out duration\.$',
         r'मज़दूरी आने-जाने के समय के हिसाब से लगी है।'),
        (r'^Overtime policy added extra pay\.$',
         r'ओवरटाइम के नियम से अतिरिक्त रक़म जुड़ी।'),
        (r'^Statutory deductions applied\.$',
         r'क़ानूनी कटौतियाँ लगाई गईं।'),
        (r'^Bonus/extra payment transactions added to pay\.$',
         r'इनाम और अतिरिक्त भुगतान रक़म में जोड़े गए।'),
        (r'^Advance/loan/deduction transactions recovered from pay\.$',
         r'पेशगी, क़र्ज़ और कटौती रक़म से वसूल की गई।'),
        (r'^Absent days are paid because no-work-no-pay is disabled\.$',
         r'“काम नहीं तो पैसा नहीं” बंद है, इसलिए ग़ैरहाज़िर दिनों का भी पैसा मिला।'),
        (r'^Project delay penalty applied\.$',
         r'प्रोजेक्ट देर से होने की कटौती लगी।'),
        (r'^Added by (.+)$', r'\1 ने जोड़ा'),
        (r'^The contract is one amount for the whole job, counted once, in this month\.$',
         r'ठेका पूरे काम की एक रक़म है। यह एक ही बार, इसी महीने में जुड़ी है।'),
        (r'^The contract is one amount for the whole job, counted once, in (.+? \d{4})\.$',
         r'ठेका पूरे काम की एक रक़म है। यह \1 में जुड़ चुकी है।'),
    ],
}

_NOTE_PATTERNS = {
    lang: [(re.compile(pattern), repl) for pattern, repl in entries]
    for lang, entries in _NOTE_PATTERNS_SOURCE.items()
}


#: salary.describe() composes its values ("Fixed days (26)", "2 day(s) per
#: month"), so they cannot be looked up as whole strings. Same approach as
#: the notes above: match the shape, keep the numbers.
_POLICY_PATTERNS_SOURCE = {
    'hi': [
        (r'^Fixed days \((\d+)\)$', r'तय दिन (\1)'),
        (r'^(\S+) day\(s\) per month$', r'हर महीने \1 दिन'),
    ],
}

_POLICY_PATTERNS = {
    lang: [(re.compile(p), r) for p, r in entries]
    for lang, entries in _POLICY_PATTERNS_SOURCE.items()
}


def translate_policy(text, lang):
    """One value out of salary.describe(), translated for display.

    Falls back to translate(), so the plain values ('On', 'Off', 'Nearest
    rupee') come from the ordinary table and only the composed ones need a
    pattern. Anything unrecognised stays English rather than being mangled.
    """
    if text is None:
        return text
    if lang == DEFAULT_LANGUAGE:
        return counted(str(text))
    text = str(text).strip()
    for pattern, repl in _POLICY_PATTERNS.get(lang, ()):
        new, count = pattern.subn(repl, text)
        if count:
            return new
    return translate(text, lang)


#: Where a worker was put to work, as the list of changes keeps it: "project
#: Sadak / site Khadaan" and "Assigned to project Sadak and site Khadaan".
_PLACES = {'hi': [(re.compile(pattern), said) for pattern, said in (
    (r'^project (.+?) / site (.+)$', r'प्रोजेक्ट \1 / साइट \2'),
    (r'^project (.+)$', r'प्रोजेक्ट \1'),
    (r'^site (.+)$', r'साइट \1'),
    (r'^Assigned to project (.+?) and site (.+)$', r'प्रोजेक्ट \1 और साइट \2 पर लगाया'),
    (r'^Assigned to project (.+)$', r'प्रोजेक्ट \1 पर लगाया'),
    (r'^Assigned to site (.+)$', r'साइट \1 पर लगाया'),
)]}


def say_place(text, lang):
    """One of those two in the reader's language. The names in it are the
    owner's and stay as they were typed, so this is asked only of what the app
    wrote: "site supervisor" is a job, and nobody's place."""
    for pattern, said in _PLACES.get(lang, ()):
        if text and pattern.match(text):
            return pattern.sub(said, text)
    return text


def _known_note(text, lang):
    """One generated note in this language, or None for a shape not known."""
    for pattern, repl in _NOTE_PATTERNS.get(lang, ()):
        new, count = pattern.subn(repl, text.strip())
        if count and lang == DEFAULT_LANGUAGE:
            return counted(new)
        if count:
            # The replacement supplies a ₹ because a note stored before the
            # engine wrote its own has none. One written since arrives with
            # it already, so the two meet as ₹₹ — collapse it.
            #
            # A date inside the stored text is copied across by the pattern
            # as it stands, so its month is still English: "20 Oct 2026" in
            # the middle of a Hindi sentence.
            return _localise_keywords(
                _localise_months(new.replace('₹₹', '₹'), lang), lang)
    return None


def translate_note(text, lang):
    """Translate one generated salary note, or return it unchanged.

    A note whose shape is not recognised — because the engine grew a new one —
    comes back in English rather than being dropped or mangled.
    """
    if not text:
        return text
    said = _known_note(text, lang)
    if said is not None:
        return said
    return counted(text) if lang == DEFAULT_LANGUAGE else text


def translate_notes(text, lang):
    """Translate a run of notes that were joined into one paragraph."""
    if not text:
        return text
    # Sentences end in '.' and the numbers inside them contain '.' too, so
    # split only where a full stop is followed by a space and a capital or a
    # digit — the shape every generated note starts with.
    parts = re.split(r'(?<=\.)\s+(?=[A-Z0-9])', text.strip())
    said = []
    while parts:
        note, used = _known_note(parts[0], lang), 1
        # A note can be two sentences: "Joined 10 Dec 2026. Paid for 4 attended
        # day(s) from the joining date at ₹500/day." Cut in two there, neither
        # half was a note any more, and a Hindi Payroll said both in English.
        if note is None:
            note, used = _known_note(' '.join(parts[:2]), lang), 2
        if note is None:
            note, used = translate_note(parts[0], lang), 1
        said.append(note)
        parts = parts[used:]
    return ' '.join(said)



#: Flash messages. Translated where they are shown rather than where they are
#: raised, so none of the 105 flash() call sites had to change and a message
#: already in flight still comes out in the reader's language.
FLASH_MESSAGES = {
    'hi': {
        'Marked as read.': 'सब पढ़ा हुआ मान लिया।',
        "The app's usual names are on the worker form too now.": 'अब ऐप के आम नाम भी मज़दूर के फ़ॉर्म में दिखेंगे।',
        'Only your own departments are on the worker form now.': 'अब मज़दूर के फ़ॉर्म में सिर्फ़ आपके विभाग दिखेंगे।',
        'Press at least one, or Later.': 'कम से कम एक पर दबाएँ, या “बाद में” दबाएँ।',
        'Departments saved.': 'विभाग सेव हो गए।',
        'Department name is required.': 'विभाग का नाम ज़रूरी है।',
        'Department saved successfully.': 'विभाग: सेव हो गया।',
        'Choose one of the four.': 'चार में से एक चुनें।',
        'Saved: what is handed over is rounded up to whole rupees.': 'सेव हो गया: देने की रक़म ऊपर की तरफ़, पूरे रुपये में होगी।',
        'Saved: what is handed over is rounded down to whole rupees.': 'सेव हो गया: देने की रक़म नीचे की तरफ़, पूरे रुपये में होगी।',
        'Saved: what is handed over is rounded to the nearest rupee.': 'सेव हो गया: देने की रक़म नज़दीकी रुपये में होगी।',
        'Saved: sums stay as they come, paise and all.': 'सेव हो गया: रक़म जैसी है वैसी रहेगी, पैसे समेत।',
        'Choose one of the two.': 'दो में से एक चुनें।',
        'Saved: the fine of a day is not more than that day\'s pay.': 'सेव हो गया: एक दिन का जुर्माना उस दिन की कमाई से ज़्यादा नहीं कटेगा।',
        'Saved: the whole fine is cut, even above that day\'s pay.': 'सेव हो गया: पूरा जुर्माना कटेगा, चाहे उस दिन की कमाई से ज़्यादा हो।',
        # To a munshi who is adding somebody.
        'This person worked here before and has left. Please ask the owner to take them back.':
            'ये पहले यहाँ काम करके छोड़ चुके हैं। मालिक से कहें कि इन्हें वापस ले लें।',
        'This person is in the app already, at another site. Please ask the owner.':
            'ये पहले से ऐप में हैं, किसी और साइट पर। मालिक से पूछें।',
        'Attendance marked successfully.': 'हाज़िरी लग गई।',
        'Attendance status updated successfully.': 'हाज़िरी बदल दी गई।',
        'Check-in captured successfully.': 'आने का समय लिख दिया।',
        'Payments are now counted against the oldest unpaid month first.':
            'अब दिया हुआ पैसा सबसे पुराने बाक़ी महीने में पहले गिना जाएगा।',
        'Payments are now counted against the month it was paid in.':
            'अब दिया हुआ पैसा उसी महीने में गिना जाएगा जिसमें दिया गया।',
        'Bank account number should be 9 to 18 digits.': 'बैंक खाता नंबर 9 से 18 अंकों का होता है।',
        'IFSC should look like HDFC0001234.': 'IFSC ऐसा होता है: HDFC0001234।',
        'UPI id should look like name@bank.': 'UPI आईडी ऐसी होती है: name@bank।',
        'PAN should look like ABCDE1234F.': 'PAN ऐसा होता है: ABCDE1234F।',
        'Please upload a valid image (JPG, JPEG, PNG, GIF, or WEBP).': 'यह फ़ोटो नहीं है। JPG या PNG फ़ोटो चुनें।',
        'Could not upload the image right now. Please try again.': 'फ़ोटो अभी नहीं चढ़ी। थोड़ी देर बाद फिर कोशिश करें।',
        'Could not upload the photo right now. Please try again.': 'फ़ोटो अभी नहीं चढ़ी। थोड़ी देर बाद फिर कोशिश करें।',
        'Could not complete registration. Please try again.': 'खाता नहीं बन पाया। फिर कोशिश करें।',
        'Could not reset password. The link may have expired.': 'पासवर्ड नहीं बदला। लिंक शायद पुराना हो गया है।',
        'Could not reach the authentication service. Please try again.':
            'लॉगिन सेवा से जवाब नहीं आया। थोड़ी देर बाद फिर कोशिश करें।',
        'Invalid email or password.': 'ईमेल या पासवर्ड ग़लत है।',
        # As Supabase words them.
        'Invalid login credentials': 'ईमेल या पासवर्ड ग़लत है।',
        'User already registered': 'यह ईमेल पहले से दर्ज है।',
        'Email not confirmed': 'ईमेल की पुष्टि अभी बाक़ी है। अपना ईमेल खोलकर उसमें आया लिंक दबाएँ।',
        'Everybody is marked already. Nothing was changed.': 'सबकी हाज़िरी पहले से लगी है। कुछ नहीं बदला।',
        'It was so already. Nothing was changed.': 'यह पहले से ऐसा ही था। कुछ नहीं बदला।',
        'Choose how this worker is paid.': 'मज़दूरी का तरीक़ा चुनें।',
        'That file is not a picture the app can open. Choose another one.':
            'यह फ़ाइल फ़ोटो नहीं है, या ऐप इसे खोल नहीं सकता। दूसरी चुनें।',
        'Not saved: the same thing was being saved from another phone just now. Look, and press again if it is still needed.':
            'सेव नहीं हुआ: यही चीज़ अभी दूसरे फ़ोन से सेव हो रही थी। देख लें, ज़रूरत हो तो फिर दबाएँ।',
        'Not saved: something it is about is no longer there. Open the screen again.':
            'सेव नहीं हुआ: जिस चीज़ के बारे में यह था, वह अब नहीं है। स्क्रीन दोबारा खोलें।',
        'It was for a day gone by, so the end of each shift was written, not the time now.':
            'यह बीते दिन की हाज़िरी है, इसलिए हर शिफ़्ट के ख़त्म होने का समय लिखा गया, अभी का नहीं।',
        'The password was changed, or this login was switched off. Sign in again.':
            'पासवर्ड बदला गया है, या यह लॉगिन बंद किया गया है। दोबारा लॉगिन करें।',
        'Password changed. Every other phone has been signed out.': 'पासवर्ड बदल गया। बाक़ी सब फ़ोन से लॉगआउट हो गया।',
        'Attendance unlocked for this closed day.': 'छुट्टी के इस दिन की हाज़िरी खोल दी।',
        'Enter a valid last day.': 'सही आख़िरी दिन लिखें।',
        'That sum is too large. Check it and type it again.': 'रक़म बहुत बड़ी है। देखकर दोबारा लिखें।',
        'Choose one: cut the day, or pay the full salary.': 'एक चुनें: दिन काटें, या पूरी तनख़्वाह दें।',
        'Saved: a day absent is cut from the monthly salary.':
            'सेव हो गया: न आने वाले दिन का पैसा महीने की तनख़्वाह से कटेगा।',
        'Saved: monthly workers get the full salary even when absent.':
            'सेव हो गया: महीने वाले को न आने पर भी पूरी तनख़्वाह मिलेगी।',
        'The last day cannot be in the future.': 'आख़िरी दिन आगे की तारीख़ का नहीं हो सकता।',
        'Written down. The app will not remind you of the database again.': 'लिख लिया। अब ऐप डेटाबेस की याद नहीं दिलाएगी।',
        'It stays as it is. You will not be asked about it again.': 'जैसा है वैसा ही रहेगा। इसके बारे में फिर नहीं पूछा जाएगा।',
        'It was changed meanwhile. Look again.': 'इस बीच यह बदल गया। फिर से देखें।',
        'Noted. If more is given in that month, you will be told again.':
            'ठीक है। उस महीने में और पेशगी दी गई तो फिर बताया जाएगा।',
        'Last day saved.': 'आख़िरी दिन सेव हो गया।',
        'Write their last day first, or their salary will be paid for the time they were away.':
            'पहले आख़िरी दिन लिखें, वरना जितने दिन वे नहीं थे उनकी भी तनख़्वाह जुड़ेगी।',
        'Enter the day they came back. It must not be before their last day, nor in the future.':
            'वापस आने का दिन लिखें। वह आख़िरी दिन से पहले का या आगे की तारीख़ का न हो।',
        'Only the owner can delete the account.': 'खाता सिर्फ़ मालिक मिटा सकता है।',
        'The number did not match. Nothing was deleted.':
            'नंबर नहीं मिला। कुछ नहीं मिटाया गया।',
        'The password is wrong. Nothing was deleted.':
            'पासवर्ड ग़लत है। कुछ नहीं मिटाया गया।',
        'It could not be deleted just now. Nothing was deleted. Please try again later.':
            'अभी नहीं मिट सका। कुछ नहीं मिटाया गया। थोड़ी देर बाद फिर करें।',
        'It is long after the shift began, so the hours of each shift were written, not the time now.':
            'शिफ़्ट शुरू हुए देर हो चुकी है, इसलिए अभी का समय नहीं, हर एक की शिफ़्ट का समय लिखा गया।',
        # Loading a backup back in.
        'This is not a SmartWorker backup. Choose the zip file just as the app gave it.':
            'यह SmartWorker का बैकअप नहीं है। वही zip फ़ाइल चुनें जो ऐप ने दी थी।',
        'This backup is damaged, or was changed after it was taken. Nothing was loaded. Choose another one.':
            'यह बैकअप ख़राब है, या लेने के बाद बदला गया है। कुछ नहीं डाला गया। दूसरा बैकअप चुनें।',
        'There are no workers in this backup, so there is nothing to load.':
            'इस बैकअप में कोई मज़दूर नहीं है, इसलिए डालने को कुछ नहीं है।',
        'This business already has workers, so nothing was loaded.':
            'इस खाते में पहले से मज़दूर हैं, इसलिए कुछ नहीं डाला गया।',
        'Choose the backup file first.': 'पहले बैकअप की फ़ाइल चुनें।',
        'That took too long. Choose the backup file again.':
            'बहुत देर हो गई। बैकअप की फ़ाइल फिर से चुनें।',

        # Statutory deductions, from the settings screen.
        'That deduction no longer exists.': 'वह कटौती अब मौजूद नहीं है।',
        'Give the deduction a name, as it should read on the payslip.':
            'कटौती को नाम दें, जैसा पर्ची पर छपना चाहिए।',

        # Payment-detail errors. These reach the screen through a variable
        # rather than a literal, so the parser that checks flashes cannot
        # see them; they are listed here so they are not left in English.
        'Aadhaar number should be 12 digits, or just the last 4.':
            'आधार संख्या 12 अंकों की हो, या सिर्फ़ आख़िरी 4 अंक।',

        # What the app says when something goes wrong, instead of Flask's
        # own white English page. The first pair is the common one: a
        # WebView killed for memory while the app sat in a pocket, coming
        # back with a CSRF token signed against a session that is gone.
        'The app was asleep too long and that did not save. '
        'Please try it once more.':
            'ऐप बहुत देर बंद रहा, इसलिए वो सेव नहीं हुआ। एक बार फिर कोशिश करें।',
        'Please log in to access this page.': 'पहले लॉगिन करें।',
        'It was already on their account, so nothing was added twice.':
            'यह पैसा उनके खाते में पहले से था, इसलिए दोबारा कुछ नहीं जोड़ा गया।',
        'That number and recovery code do not match.':
            'यह नंबर और रिकवरी कोड आपस में नहीं मिलते।',
        'Password changed. Sign in with it, then make a new recovery code in Profile: the old one is used up.':
            'पासवर्ड बदल गया। इसी से लॉगिन करें, फिर प्रोफ़ाइल में नया रिकवरी कोड बनाएँ: पुराना अब ख़त्म है।',
        'Password reset by email is not switched on in this app.':
            'इस ऐप में ईमेल से पासवर्ड बदलना चालू नहीं है।',
        'That month has already been looked at.': 'यह महीना पहले ही देखा जा चुका है।',
        'Enter a valid date for when the account starts.':
            'हिसाब शुरू होने की सही तारीख़ भरें।',
        'The account cannot start on a day that has not come yet.':
            'हिसाब आने वाले दिन से शुरू नहीं हो सकता।',
        'Enter the old balance as a number.': 'पुराना बाक़ी सिर्फ़ अंकों में भरें।',
        'Enter the day the old balance is up to. Without it the app counts from the joining date and that money is counted twice.':
            'पुराना बाक़ी किस दिन तक का है, वह तारीख़ भरें। वरना ऐप भर्ती के दिन से गिनेगा और वही पैसा दो बार जुड़ जाएगा।',
        'This day is before the account starts, so it adds no pay.':
            'यह दिन हिसाब शुरू होने से पहले का है, इसलिए इसका पैसा नहीं जुड़ेगा।',
        # The answer to a first save was lost and the person pressed again.
        'This was already saved. It was not recorded twice.':
            'यह पहले ही सेव हो चुका है। दो बार दर्ज नहीं हुआ।',
        'The app was asleep too long. Please try that once more.':
            'ऐप बहुत देर बंद रहा। एक बार फिर कोशिश करें।',
        'That screen does not exist.': 'ऐसा कोई स्क्रीन नहीं है।',
        'That is not something this app has.':
            'यह चीज़ इस ऐप में है ही नहीं।',
        'That photo is too big to upload. Try taking it again at a '
        'lower size.':
            'यह तस्वीर अपलोड के लिए बहुत बड़ी है। छोटे साइज़ में दोबारा लें।',
        'That file is too big to upload.':
            'यह फ़ाइल अपलोड के लिए बहुत बड़ी है।',
        'Something went wrong at our end. Nothing was saved. '
        'Please try again.':
            'हमारी तरफ़ से कुछ गड़बड़ हो गई। कुछ भी सेव नहीं हुआ। '
            'दोबारा कोशिश करें।',
        'Something went wrong at our end. Please try again.':
            'हमारी तरफ़ से कुछ गड़बड़ हो गई। दोबारा कोशिश करें।',

        'Assignment does not belong to this worker.':
            'यह नियुक्ति इस मज़दूर की नहीं है।',
        'Assignment marked as completed.': 'नियुक्ति पूरी हुई के रूप में दर्ज।',
        'Attendance user deleted.': 'हाज़िरी वाला यूज़र हटा दिया गया।',
        'Choose a project and/or a site for the assignment.':
            'नियुक्ति के लिए प्रोजेक्ट और/या साइट चुनें।',
        'Closed day added successfully': 'छुट्टी का दिन जुड़ गया',
        'Closed day deleted successfully': 'छुट्टी का दिन हटा दिया गया',
        'Closed day updated successfully': 'छुट्टी का दिन बदल दिया गया',
        'Company settings saved. They will appear on all PDFs and reports.':
            'कंपनी सेटिंग सेव हो गई। ये सभी PDF और रिपोर्ट पर दिखेंगी।',
        'Could not upload the logo right now. Other settings were saved.':
            'लोगो अभी अपलोड नहीं हो सका। बाक़ी सेटिंग सेव हो गईं।',
        'Current password is incorrect': 'मौजूदा पासवर्ड ग़लत है',
        'Email already registered': 'यह ईमेल पहले से रजिस्टर्ड है',
        'Enter a valid date for the closed day.': 'छुट्टी की सही तारीख़ डालें।',
        'Enter a valid joining date.': 'भर्ती की सही तारीख़ डालें।',
        'Full name is required for an attendance user.':
            'हाज़िरी वाले यूज़र का पूरा नाम ज़रूरी है।',
        'If an account exists for that email, a password reset link has been sent.':
            'अगर उस ईमेल पर खाता है, तो पासवर्ड बदलने का लिंक भेज दिया गया है।',
        'Invalid attendance date.': 'हाज़िरी की तारीख़ ग़लत है।',
        'Invalid attendance status.': 'हाज़िरी की हालत ग़लत है।',
        'Invalid username or password': 'यूज़रनेम या पासवर्ड ग़लत है',
        'Please enter a valid 10-digit mobile number.':
            'कृपया 10 अंकों का सही मोबाइल नंबर डालें।',
        'OTP has been sent to your mobile number.':
            'आपके मोबाइल नंबर पर OTP भेज दिया गया है।',
        'OTP expired. Please request a new OTP.':
            'OTP की समय-सीमा ख़त्म हो गई। नया OTP मँगाएँ।',
        'Please verify OTP for the same mobile number.':
            'उसी मोबाइल नंबर का OTP डालें जिस पर भेजा गया था।',
        'Invalid OTP. Please try again.': 'OTP ग़लत है। फिर से कोशिश करें।',
        'No account found with this mobile number.':
            'इस मोबाइल नंबर से कोई खाता नहीं मिला।',
        'Account not found for this OTP.': 'इस OTP के लिए खाता नहीं मिला।',
        'OTP verified. Login successful.': 'OTP सही है। लॉगिन हो गया।',
        'Mobile number verified successfully.': 'मोबाइल नंबर की पुष्टि हो गई।',
        'Could not change password. Please try again.': 'पासवर्ड नहीं बदला। फिर से कोशिश करें।',
        'Enter a valid number for the pay rate.': 'रेट सही नंबर में लिखें।',
        'Pay rate cannot be negative.': 'रेट शून्य से कम नहीं हो सकता।',
        'This date is in the future — attendance cannot be marked yet.': 'यह तारीख़ अभी आई नहीं है, इसलिए हाज़िरी नहीं लग सकती।',
        'Mobile number already registered': 'यह मोबाइल नंबर पहले से रजिस्टर्ड है',
        'Modification note recorded.': 'बदलाव की टिप्पणी दर्ज हो गई।',
        'New QR code generated successfully': 'नया QR कोड बन गया',
        'New passwords do not match': 'नए पासवर्ड आपस में नहीं मिलते',
        'Nothing to update — enter a new designation and/or salary.':
            'बदलने को कुछ नहीं — नया पद और/या तनख़्वाह डालें।',
        'Only attendance users can be deleted here.':
            'यहाँ सिर्फ़ हाज़िरी वाले यूज़र हटाए जा सकते हैं।',
        'Only attendance users can be edited here.':
            'यहाँ सिर्फ़ हाज़िरी वाले यूज़र बदले जा सकते हैं।',
        'Only attendance users can be managed here.':
            'यहाँ सिर्फ़ हाज़िरी वाले यूज़र संभाले जा सकते हैं।',
        'Password changed successfully': 'पासवर्ड बदल गया',
        'Password must be at least 6 characters long.':
            'पासवर्ड कम से कम 6 अक्षरों का होना चाहिए।',
        'Password must be at least 8 characters':
            'पासवर्ड कम से कम 8 अक्षरों का होना चाहिए',
        'Password must be at least 8 characters long':
            'पासवर्ड कम से कम 8 अक्षरों का होना चाहिए',
        'Passwords do not match': 'पासवर्ड आपस में नहीं मिलते',
        'Please choose a valid transaction type.': 'लेन-देन की सही किस्म चुनें।',
        'Please choose an image to upload.': 'अपलोड करने के लिए तस्वीर चुनें।',
        'Please ask the owner to make changes.':
            'बदलाव के लिए मालिक से कहें।',
        'Please ask the owner to mark absences or leaves.':
            'ग़ैरहाज़िरी या छुट्टी लगाने के लिए मालिक से कहें।',
        'Please enter a valid mobile number': 'सही मोबाइल नंबर डालें',
        'Please enter a valid mobile number for the attendance user.':
            'हाज़िरी वाले यूज़र का सही मोबाइल नंबर डालें।',
        'Please enter the number of leave days to credit or debit.':
            'कितने दिन की छुट्टी जोड़नी या घटानी है, वह डालें।',
        'Please enter the payment amount.': 'भुगतान की रक़म डालें।',
        'Please enter your full name': 'अपना पूरा नाम डालें',
        'Please enter the new salary amount.': 'नई तनख़्वाह की रक़म डालें।',
        'Please upload a valid logo image (JPG, JPEG, PNG, GIF, or WEBP).':
            'सही लोगो तस्वीर अपलोड करें (JPG, JPEG, PNG, GIF या WEBP)।',
        'Please verify your mobile number with OTP before registering':
            'रजिस्टर करने से पहले OTP से मोबाइल नंबर जाँच लें',
        'Profile photo removed.': 'प्रोफ़ाइल फ़ोटो हटा दी गई।',
        'Profile photo updated.': 'प्रोफ़ाइल फ़ोटो बदल दी गई।',
        'Profile updated successfully': 'प्रोफ़ाइल बदल गई',
        'Registration successful! Check your email to confirm your account, then log in.':
            'रजिस्ट्रेशन हो गया! ईमेल देखकर खाता पक्का करें, फिर लॉगिन करें।',
        'Registration successful! Please login using your email.':
            'रजिस्ट्रेशन हो गया! अपने ईमेल से लॉगिन करें।',
        'Salary calculation policy saved. Payroll already marked paid is not affected.':
            'तनख़्वाह के हिसाब का नियम सेव हो गया। जिस वेतन पर “दे दिया” लगा है, उस पर असर नहीं पड़ेगा।',
        'That date is in the future — attendance cannot be marked yet.':
            'यह तारीख़ आगे की है — अभी हाज़िरी नहीं लग सकती।',
        'That date is in the future. Record the money on the day it actually changed hands.':
            'यह तारीख़ आगे की है। पैसा जिस दिन असल में दिया या लिया गया, उसी दिन का लिखें।',
        # A month that has not begun pays every monthly worker his
        # whole salary, because nobody has marked an absence in it.
        # One sentence for the screen's flash and for bulk's JSON.
        'That month has not started yet. Payroll can only be generated once a month has begun.':
            'यह महीना अभी शुरू ही नहीं हुआ है। तनख़्वाह उसी महीने की बन सकती है जो शुरू हो चुका हो।',
        # A rate cannot be dated ahead either, for the opposite reason:
        # it is applied the moment it is saved and re-rates every month
        # still open, so the effective date on the form was a note the
        # pay code never read.
        'Write when work starts and when it ends.': 'लिखें कि काम कब शुरू और कब ख़त्म होता है।',
        'Write how much the fine is, or choose no fine.': 'जुर्माना कितना है लिखें, या जुर्माना न चुनें।',
        'Saved. A new worker gets these hours by themselves.': 'सेव हो गया। नए मज़दूर में यही समय अपने आप भर जाएगा।',
        'Write how much the extra is, or choose nothing extra.': 'ऊपर से कितने % देना है लिखें, या "ऊपर से कुछ नहीं" चुनें।',
        'Write the hours of the place first.': 'पहले काम का समय लिखें।',
        'Choose at least one worker.': 'कम से कम एक मज़दूर चुनें।',
        'Choose what to put on them.': 'चुनें कि क्या लगाना है।',
        'They have these already. Nothing to change.': 'उन पर यही लगा हुआ है। कुछ बदलना नहीं है।',
        'Choose the day the change begins.': 'चुनें कि बदलाव किस दिन से शुरू हो।',
        'That day is too far ahead.': 'यह तारीख़ बहुत आगे की है।',
        'This has been answered already.': 'इसका जवाब पहले दिया जा चुका है।',
        'The rate was changed meanwhile. Look again.': 'इस बीच रेट बदल गया। फिर से देखें।',
        'The sums have changed meanwhile. Look again.': 'इस बीच रक़म बदल गई। फिर से देखें।',
        'No day is written for when the work was finished, so the delay is counted up to today. Write the day if it was another one.':
            'काम किस दिन पूरा हुआ, यह नहीं लिखा है, इसलिए देर आज तक गिनी गई है। कोई और दिन था तो वह तारीख़ लिख दें।',
        'This account has been disabled. Please ask the owner.':
            'यह खाता बंद कर दिया गया है। मालिक से कहें।',
        'This mobile number is already registered to another account.':
            'यह मोबाइल नंबर किसी और खाते पर पहले से है।',
        'Transaction amount must be greater than zero.':
            'लेन-देन की रक़म शून्य से ज़्यादा होनी चाहिए।',
        'Transaction deleted permanently.': 'लेन-देन हमेशा के लिए हटा दिया गया।',
        # Confirming a payment, and part-settling a month
        'Receipt confirmed.': 'मिलने की पुष्टि दर्ज हो गई।',
        'That payment was already confirmed.':
            'उस भुगतान की पुष्टि पहले ही हो चुकी है।',
        'That entry was cancelled, so there is nothing to confirm.':
            'वह लेन-देन रद्द कर दिया गया था, पुष्टि करने के लिए कुछ नहीं है।',
        'Enter how much has been paid for this month.':
            'इस महीने का कितना दिया गया है, वह लिखें।',
        'A reference should be 3 to 60 letters, digits, - or / — the UTR or cheque number from the bank.':
            'संदर्भ 3 से 60 अक्षर, अंक, - या / का होना चाहिए — बैंक से मिला UTR '
            'या चेक नंबर।',
        'Choose how payments should be counted.':
            'चुनें कि भुगतान कैसे गिना जाए।',
        'A check-out needs a check-in time as well.':
            'जाने का समय दर्ज करने के लिए आने का समय भी चाहिए।',
        'Check-out must be later than check-in.':
            'जाने का समय आने के समय के बाद होना चाहिए।',
        'Choose a valid transaction type.': 'लेन-देन की सही किस्म चुनें।',
        # 'Amount must be greater than zero.' is in TRANSLATIONS instead: the
        # scanner raises it in JavaScript as well as receiving it from the
        # endpoint, and only that table is readable from a template's _().
        # translate_flash falls back to it, so the JSON path is unaffected.
        'That date is in the future.': 'यह तारीख़ आने वाले दिन की है।',
        'No closed day was found for this date.': 'इस तारीख़ की कोई छुट्टी नहीं मिली।',
        'Closed day removed.': 'छुट्टी हटा दी गई।',
        'A closed day needs a reason.': 'छुट्टी की वजह लिखना ज़रूरी है।',
        'No open shifts to close.': 'बंद करने के लिए कोई खुली शिफ़्ट नहीं है।',
        'Unknown action.': 'यह काम पहचाना नहीं गया।',
        'Add a mobile number for this worker before creating a login.':
            'लॉगिन बनाने से पहले इस मज़दूर का मोबाइल नंबर डालें।',
        'That mobile number is already used by another login.':
            'यह मोबाइल नंबर किसी और लॉगिन पर पहले से है।',
        'Login removed.': 'लॉगिन हटा दिया गया।',
        'This worker had no login.': 'इस मज़दूर का कोई लॉगिन नहीं था।',
        'This login is not linked to a worker record. Please ask the owner.':
            'यह लॉगिन किसी मज़दूर से जुड़ा नहीं है। मालिक से कहें।',
        'That worker is not on your list.': 'यह मज़दूर आपकी सूची में नहीं है।',
        'Powers saved.': 'अधिकार सेव हो गए।',
        'Create a login for this worker first.':
            'पहले इस मज़दूर का लॉगिन बनाएँ।',
        'Access Restricted': 'अनुमति नहीं है',

        # Bulk actions — the tick-the-boxes toolbar on every list. These
        # answer in JSON and are toasted by multiselect.js, so they were in
        # English whatever the language was set to; bulk._msg now sends them
        # through here. Terse on purpose: they land in a small toast.
        'No records needed updating.': 'कुछ भी बदलने की ज़रूरत नहीं थी।',
        'Invalid date.': 'तारीख़ ठीक नहीं है।',
        'Nothing to update — those workers are not available on this date.':
            'कुछ नहीं बदला — इस तारीख़ को वे मज़दूर उपलब्ध नहीं हैं।',
        'No workers selected.': 'कोई मज़दूर नहीं चुना गया।',
        'No records selected.': 'कोई रिकॉर्ड नहीं चुना गया।',
        'No transactions selected.': 'कोई लेन-देन नहीं चुना गया।',
        'No notifications selected.': 'कोई सूचना नहीं चुनी गई।',
        'No closed days selected.': 'छुट्टी का कोई दिन नहीं चुना गया।',
        'No attendance users selected.': 'हाज़िरी का कोई लॉगिन नहीं चुना गया।',
        'No action given.': 'कौन सा काम करना है, यह नहीं बताया गया।',
        'Missing payroll period.': 'कौन सा महीना है, यह नहीं बताया गया।',
        'Choose a site or project first.': 'पहले साइट या प्रोजेक्ट चुनें।',
        'Those workers have no saved payroll for this month — generate it first.':
            'इस महीने का वेतन उन मज़दूरों के लिए सेव नहीं है — पहले बनाएँ।',
        'None of those workers has an active assignment.':
            'उनमें से किसी मज़दूर की कोई चालू तैनाती नहीं है।',
        'Unknown list.': 'यह सूची पहचानी नहीं गई।',
        'That action could not be completed. Nothing was changed.':
            'यह काम पूरा नहीं हो सका। कुछ भी नहीं बदला।',
        'No change — already in that state.':
            'कुछ नहीं बदला — वे पहले से ही ऐसे ही हैं।',
        'Those are already cancelled.': 'वे पहले से ही रद्द हैं।',

        # Notices that reach a screen only through a JSON reply, translated
        # on the way out by _translate_json_messages. Found by scanning
        # every jsonify() in routes.py for human-readable text: 17 such
        # strings, and these four were the only ones with nothing to look
        # up. The password-reset page paints its own status line, and the
        # scanner prints the last one under the camera.
        'Invalid link or password too short (min 8 characters).':
            'लिंक ठीक नहीं है, या पासवर्ड बहुत छोटा है (कम से कम 8 अक्षर)।',
        'Password recovery is not available.':
            'पासवर्ड वापस पाने की सुविधा चालू नहीं है।',
        'Password updated. You can now log in.':
            'पासवर्ड बदल गया। अब लॉग इन कर सकते हैं।',
        'That entry was cancelled.': 'वह लाइन रद्द कर दी गई थी।',
    },
}


def _hi_money(shape):
    """A money message whose first captured group is itself translatable.

    These messages begin with a transaction type — 'Advance Salary',
    'Refreshment Allowance' — which already has a Hindi name, the one the
    dropdown on the same screen shows. A plain replacement string would
    leave the English word sitting in the middle of a Hindi sentence, so the
    replacement is a function and the label is looked up. re.subn takes
    either. `shape` numbers its slots from the captured groups, so {0} is
    the translated label.
    """
    def repl(match):
        parts = list(match.groups())
        parts[0] = TRANSLATIONS['hi'].get(parts[0], parts[0])
        return shape.format(*parts)
    return repl


#: Words the application itself puts into a slot of a sentence.
_SLOT_WORDS = {
    'present': 'हाज़िर', 'late': 'देर से', 'absent': 'ग़ैरहाज़िर', 'leave': 'छुट्टी',
    'Site': 'साइट', 'Project': 'प्रोजेक्ट', 'Department': 'विभाग', 'Task': 'काम',
    'archived': 'संग्रह में डाल दिया', 'restored': 'वापस ले आए', 'cancelled': 'रद्द कर दिया',
    'on leave': 'छुट्टी', 'half day': 'आधा दिन',
}


def _hi_words(shape):
    """A sentence whose slots hold the app's own words, or a name. The words are
    said in Hindi there as well; "3 मज़दूरों पर “present” लगा दिया" was half a
    sentence to somebody who reads only Hindi."""
    def repl(match):
        return shape.format(*(_SLOT_WORDS.get(part, part) for part in match.groups()))
    return repl


def _hi_gone_home(match):
    """One shift closed: the overtime it earned, or what a short day comes to."""
    minutes, rupees, short = match.groups()
    said = '“घर गया” लिख दिया।'
    if minutes:
        said += ' ओवरटाइम: %s मिनट%s।' % (minutes, ' (%s)' % rupees if rupees else '')
    if short:
        said += ' आधे दिन का पैसा लगेगा।' if short.startswith('Half') else ' जितना काम किया, उतने का पैसा लगेगा।'
    return said


#: The nouns a bulk action counts. A flash pattern cannot look a captured
#: group up in a dictionary — whatever sits in a slot is copied across
#: untouched — so "Deleted 3 workers." has to have its noun translated
#: before it is interpolated, not after. bulk._plural() is the single place
#: every one of those nouns passes through, which is why this table can be
#: small and why it is read from there.
#:
#: Hindi does not inflect most of these for number the way English does, so
#: the singular and the plural map to the same word, and the ones that do
#: differ are spelled out rather than derived.
#:
#: Deliberately separate from TRANSLATIONS: 'project' there is the pay-type
#: fragment 'ठेके की', which would read as nonsense counted ("3 ठेके की"),
#: and 'day' there is a salary word. A count needs the plain noun.
BULK_NOUNS = {
    'hi': {
        'worker': 'मज़दूर', 'workers': 'मज़दूर',
        'record': 'रिकॉर्ड', 'records': 'रिकॉर्ड',
        'transaction': 'लेन-देन', 'transactions': 'लेन-देन',
        'assignment': 'तैनाती', 'assignments': 'तैनातियाँ',
        'notification': 'सूचना', 'notifications': 'सूचनाएँ',
        'day': 'दिन', 'days': 'दिन',
        'closed day': 'छुट्टी का दिन', 'closed days': 'छुट्टी के दिन',
        'user': 'लॉगिन', 'users': 'लॉगिन',
        'site': 'साइट', 'sites': 'साइटें',
        'project': 'प्रोजेक्ट', 'projects': 'प्रोजेक्ट',
        'task': 'काम', 'tasks': 'काम',
        'department': 'विभाग', 'departments': 'विभाग',
    },
}


def bulk_noun(word, lang):
    """One counted noun, for a bulk message, before it goes into a slot.

    Returns the English unchanged when there is no entry, so a noun added
    to bulk.py later reads oddly rather than not at all.
    """
    return BULK_NOUNS.get(lang, {}).get(word, word)


#: Flash messages that carry a value. Same approach as the salary notes:
#: match the shape, keep what was interpolated.
_FLASH_PATTERNS_SOURCE = {
    'hi': [
        (r'^(.+): The penalty is for the days it is late, up to the price of the job\.$', r'\1: कटौती सिर्फ़ देर के दिनों की, और ठेके की रक़म से ज़्यादा नहीं।'),
        (r'^(.+): The penalty stays as it was\.$', r'\1: कटौती जैसी थी वैसी रहेगी।'),
        (r'^Please fill in the (.+)\.$', lambda m: 'ये भरें: %s।' % ', '.join(
            {'name': 'नाम', 'phone': 'फ़ोन', 'designation': 'पद / काम', 'department': 'विभाग', 'site': 'साइट'}.get(x, x)
            for x in m.group(1).split(', '))),
        # With the rupees for the owner, without them for a munshi, and the
        # note that sometimes follows.
        (r'^Shift closed(?: successfully|\. Overtime: (\S+) minute\(s\)(?: \((₹\S+)\))?)\.'
         r'(?: (Half-day rate|Minute-based pro-rata daily wage) will apply \(.+\)\.)?$', _hi_gone_home),
        (r'^(?:Checked out|Closed) (\S+) \S+\.(?: Overtime banked: (\S+) minute\(s\)\.)?$',
         lambda m: '%s मज़दूर घर गए।%s' % (m.group(1), ' ओवरटाइम: %s मिनट।' % m.group(2) if m.group(2) else '')),
        (r'^Check-in captured — (\S+) min late\.$', r'आने का समय लिख दिया, \1 मिनट देर से।'),
        (r'^Marked (\S+) \S+ (present|late|absent|on leave|half day)\.$', _hi_words('{0} मज़दूरों पर “{1}” लगा दिया।')),
        (r'^Payroll generated for (\S+) worker\(s\) — (.+?)\.'
         r'(?: (\S+) record\(s\) already had money paid, so nothing was changed there\.)?$',
         lambda m: '%s: %s मज़दूरों का वेतन बन गया।%s' % (m.group(2), m.group(1), ' %s को पैसा दिया जा चुका है, उनका हिसाब नहीं बदला।'
                                                      % m.group(3) if m.group(3) else '')),
        (r'^Authentication service error \((.+)\)\.$', r'लॉगिन सेवा में गड़बड़ है (\1)। थोड़ी देर बाद फिर कोशिश करें।'),
        (r'^The new rate or shift counts from (.+?)\. The days before it stay as they were\.$',
         r'नया रेट या शिफ़्ट \1 से गिना जाएगा। उससे पहले के दिन वैसे ही रहेंगे।'),
        (r'^(\S+ \d{4}) is paid and does not change\. Choose (.+) or later\.$',
         r'\1 का पैसा दिया जा चुका है, वह नहीं बदलता। \2 या उसके बाद की तारीख़ चुनें।'),
        (r'^(.+): the old rate is on the old days again\. Still owed: (.+)\.$',
         r'\1: पुराने दिनों पर फिर पुराना रेट लग गया। देना बाक़ी: \2।'),
        (r'^Put on (\S+) worker\(s\)\.$', r'\1 मज़दूरों पर लग गया।'),
        (r'^Put back on (\S+) worker\(s\)\.$', r'\1 मज़दूरों पर पहले जैसा कर दिया।'),
        (r'^(.+): nothing was changed\.$', r'\1: कुछ नहीं बदला।'),
        (r'^(.+): half a day is half of the rate from (.+?): (.+)\. Still owed: (.+)\.$',
         r'\1: \2 से आधा दिन रेट का आधा: \3। देना बाक़ी: \4।'),
        (r'^(.+): half a day stays (.+)\.$', r'\1: आधे दिन के \2 ही रहेंगे।'),
        (r'^(.+): one entry of (.+?) is cancelled\. Still owed: (.+)\.$',
         r'\1: \2 की एक एंट्री रद्द हुई। देना बाक़ी: \3।'),
        (r'^(.+): one entry of (.+?) is cancelled\. Took (.+) more than they earned\.$',
         r'\1: \2 की एक एंट्री रद्द हुई। कमाई से \3 ज़्यादा ले चुके।'),
        (r'^(.+): half day written, (₹\S+)\.$', r'\1: आधा दिन लिखा गया, \2।'),
        (r'^(.+): half day written\. It counts as half a day absent\.$',
         r'\1: आधा दिन लिखा गया। यह आधे दिन की ग़ैरहाज़िरी गिना जाएगा।'),
        (r'^(.+): half day written, but no pay is cut\. The cut for absence is switched off in Settings\.$',
         r'\1: आधा दिन लिखा गया, पर पैसा नहीं कटेगा। सेटिंग्स में ग़ैरहाज़िरी की कटौती बंद है।'),
        (r'^(.+): half day written\. The contract amount does not change\.$',
         r'\1: आधा दिन लिखा गया। ठेके की रक़म नहीं बदलती।'),
        (r'^(.+): half day written\.$', r'\1: आधा दिन लिखा गया।'),
        (r'^(.+): the whole shift was written, (.+) to (.+)\. If that is not right, use Adjust times\.$',
         r'\1: पूरी शिफ़्ट लिखी गई, \2 से \3। ग़लत हो तो “समय बदलें” दबाएँ।'),
        (r'^(.+): the whole shift was written, (.+) to (.+)\. If that is not right, tell the owner\.$',
         r'\1: पूरी शिफ़्ट लिखी गई, \2 से \3। ग़लत हो तो मालिक को बताएँ।'),
        (r'^(.+): the whole shift was written, (.+) to (.+)\. Write the time they came in Adjust times\.$',
         r'\1: देर से, पूरी शिफ़्ट लिखी गई, \2 से \3। आने का सही समय “समय बदलें” में लिखें।'),
        (r'^(.+): the start of the shift was written, (.+)\. If they came just now, press Late\.$',
         r'\1: आने का समय \2 लिखा गया, यानी शिफ़्ट की शुरुआत। अभी आए हैं तो “देर से” दबाएँ।'),
        (r'^(.+): the start of the shift was written, (.+)\. If that is not right, tell the owner\.$',
         r'\1: आने का समय \2 लिखा गया, यानी शिफ़्ट की शुरुआत। ग़लत हो तो मालिक को बताएँ।'),
        (r'^(.+): the start of the shift was written, (.+)\. Write the time they came in Adjust times\.$',
         r'\1: देर से, पर समय \2 लिखा गया। आने का सही समय “समय बदलें” में लिखें।'),
        (r'^(.+) is already marked\. Nothing was changed\.$',
         r'\1 की हाज़िरी पहले से लगी है। कुछ नहीं बदला।'),
        (r'^(.+) has already gone home\. Nothing was changed\.$',
         r'\1 पहले ही घर जा चुके हैं। कुछ नहीं बदला।'),
        (r'^(.+) is not marked present that day, so gone home was not saved\.$',
         r'\1 की उस दिन हाज़िरी नहीं लगी है, इसलिए "घर गया" नहीं लिखा गया।'),
        (r'^Backup loaded: (\d+) worker\(s\), (\d+) attendance entry\(s\), (\d+) payment\(s\)\.$',
         r'बैकअप वापस आ गया: \1 मज़दूर, हाज़िरी के \2 दिन, \3 भुगतान।'),
        (r'^These logins have no password now\. Set a new one for each: (.+)\.$',
         r'इन लॉगिन का अब कोई पासवर्ड नहीं है। हर एक का नया पासवर्ड रखें: \1।'),
        (r'^These logins were not made, because the number or name is already in use: (.+)\.$',
         r'ये लॉगिन नहीं बने, क्योंकि नंबर या नाम पहले से इस्तेमाल में है: \1।'),
        (r'^(\d+) entry\(s\) were left out, because their worker is not in the backup\.$',
         r'\1 चीज़ें छोड़ दी गईं, क्योंकि उनका मज़दूर बैकअप में नहीं है।'),
        (r'^(.+) will no longer be deducted\.$',
         r'\1 अब नहीं काटा जाएगा।'),
        # Bulk actions. The noun in \2 arrives already in Hindi from
        # bulk._plural(); these only have to put the sentence in the right
        # order, which in Hindi means the verb goes last. The specific
        # shapes come before the general ones — 'Deleted 3 workers and
        # their records.' must not be eaten by 'Deleted 3 workers.'
        (r'^(\S+) (.+) not deleted: their attendance or money is on record\. '
         r'If they have left, mark them inactive\.$',
         r'\1 \2 नहीं मिटाए: उनकी हाज़िरी या पैसा दर्ज है। काम छोड़ा हो तो '
         r'“काम छोड़ दिया” लगाएँ।'),
        (r'^(.+?) cannot be deleted\. On record: (\d+) day\(s\) of attendance, (\d+) month\(s\) of '
         r'wages, (\d+) money entry\(s\)\. If they have left, press '
         r'"Deactivate Worker"\. Every record stays\.$',
         r'\1 को मिटाया नहीं जा सकता: \2 दिन की हाज़िरी, \3 महीने की तनख़्वाह और '
         r'\4 पैसे की एंट्री दर्ज हैं। काम छोड़ा हो तो “मज़दूर ने काम छोड़ दिया” '
         r'दबाएँ। सारा रिकॉर्ड रहेगा।'),
        (r'^(\S+) (.+) kept: money is still on their account\. Settle it, '
         r'or mark them inactive to keep the records\.$',
         r'\1 \2 नहीं मिटाए: उनके खाते में अभी पैसा बाक़ी है। हिसाब चुका '
         r'दें, या उन पर “काम छोड़ दिया” लगा दें ताकि रिकॉर्ड बना रहे।'),
        (r'^Deleted (\S+) closed (.+)\.$',
         r'छुट्टी के \1 \2 मिटा दिए।'),
        (r'^Locked attendance on (\S+) closed (.+)\.$',
         r'छुट्टी के \1 \2 पर हाज़िरी बंद कर दी।'),
        (r'^Unlocked attendance on (\S+) closed (.+)\.$',
         r'छुट्टी के \1 \2 पर हाज़िरी खोल दी।'),
        # One shape here serves लेन-देन, सूचनाएँ, साइटें, लॉगिन and the
        # rest, and Hindi has no verb form that agrees with all of them.
        # The masculine plural is the usual default in an interface and is
        # what this takes; को + singular was tried and is worse, because it
        # needs the oblique noun ('सूचनाओं को', not 'सूचनाएँ को') and the
        # table cannot hold a different case per sentence shape.
        (r'^Deleted (\S+) (.+)\.$', r'\1 \2 मिटा दिए गए।'),
        (r'^Activated (\S+) (.+)\.$', r'\1 \2 चालू कर दिए।'),
        (r'^Deactivated (\S+) (.+)\.$', r'\1 \2 पर “काम छोड़ दिया” लगा दिया।'),
        (r'^Enabled (\S+) (.+)\.$', r'\1 \2 चालू कर दिए।'),
        (r'^Disabled (\S+) (.+)\.$', r'\1 \2 बंद कर दिए।'),
        (r'^Archived (\S+) (.+)\.$', r'\1 \2 पुराने में डाल दिए गए।'),
        (r'^Restored (\S+) (.+)\.$', r'\1 \2 वापस चालू कर दिए गए।'),
        (r'^Cancelled (\S+) (.+)\.$', r'\1 \2 रद्द कर दिए।'),
        (r'^Ended (\S+) (.+)\.$', r'\1 \2 ख़त्म कर दीं।'),
        (r'^Assigned (\S+) (.+)\.$', r'\1 \2 तैनात कर दिए।'),
        (r'^Generated payroll for (\S+) (.+)\.$',
         r'\1 \2 का वेतन बना दिया।'),
        (r'^Marked (\S+) (.+) paid\.$', r'\1 \2 पर “दे दिया” लगा दिया।'),
        (r'^Marked (\S+) (.+) pending\.$', r'\1 \2 पर “बाक़ी” लगा दिया।'),
        (r'^Marked (\S+) (.+) read\.$', r'\1 \2 पढ़ी हुई मान लीं।'),
        (r'^Marked (\S+) (.+) unread\.$', r'\1 \2 अनपढ़ी मान लीं।'),
        (r'^No (.+) selected\.$', r'कुछ भी नहीं चुना गया।'),
        (r'^(\S+) skipped — that day is closed\.$',
         r'\1 छोड़ दिए — उस दिन छुट्टी है।'),
        # Deleting a worker whose account still has money in it. Two
        # sentences, not one with the direction in a slot: owed to him and
        # drawn by him are opposite facts and the Hindi verb differs.
        (r'^(.+?) cannot be deleted while (\S+) is still owed\. Settle the '
         r'account or mark the worker inactive instead — inactive keeps '
         r'every record\.$',
         r'\1 को मिटाया नहीं जा सकता, क्योंकि \2 अभी देने बाक़ी हैं। हिसाब '
         r'चुका दें, या मज़दूर पर “काम छोड़ दिया” लगा दें — ऐसा करने पर सारा '
         r'रिकॉर्ड बना रहता है।'),
        (r'^(.+?) cannot be deleted while (\S+) drawn in advance has not '
         r'been earned back\. Recover it or mark the worker inactive '
         r'instead — inactive keeps every record\.$',
         r'\1 को मिटाया नहीं जा सकता, क्योंकि पेशगी के \2 अभी कमाई से पूरे '
         r'नहीं हुए हैं। वह वसूल कर लें, या मज़दूर पर “काम छोड़ दिया” लगा दें — '
         r'ऐसा करने पर सारा रिकॉर्ड बना रहता है।'),
        # Marking a day before somebody started. The joining date sits in
        # \2 as "07 January 2027"; the English month word inside it is
        # swapped afterwards by _localise_months, which is why the date can
        # travel through a slot at all.
        # One wage recorded two ways. The tick now tops up instead of
        # adding, and says what was already on record -- two sentences,
        # because "nothing further" and "only the rest" are different facts
        # and a slot cannot carry that difference into Hindi.
        # The same fact in bulk: a count and a Hindi noun from
        # bulk._plural() in the slots, the verb last.
        (r'^(\S+) (.+) already had wages recorded on their account\. Only '
         r'the rest was added\.$',
         r'\1 \2 के खाते पर कुछ मज़दूरी पहले से दर्ज थी। सिर्फ़ बाक़ी रक़म जोड़ी गई।'),
        (r'^(\S+) of it was already on their account, so only (\S+) was added\.$',
         r'इसमें से \1 उनके खाते में पहले से था, इसलिए सिर्फ़ \2 जोड़ा गया।'),
        (r'^(\S+) is already on their account for this month\. To make it less, '
         r'cancel that payment\.$',
         r'इस महीने के \1 उनके खाते में पहले से दर्ज हैं। कम करना हो तो वह भुगतान रद्द करें।'),
        (r'^(.+?) (\d{4}) is already marked paid for (.+?), who is owed (\S+) now\. '
         r'If this is that same money, it is already counted\. If it is extra, '
         r'record it as an advance\.$',
         r'\3 का \1 \2 पहले ही चुकाया हुआ दर्ज है, अब बाक़ी \4 है। अगर यह वही पैसा है '
         r'तो वह पहले से गिना हुआ है। अलग से दिया है तो एडवांस में लिखें।'),
        # And the other order: a wage payment entered against a month that
        # was already ticked paid. The old sentence said "the amount is
        # recorded in their account", which was reassuring and wrong.
        (r'^(.+?) (\d{4}) is already recorded as paid in full for (.+?)\. '
         r'Recording this payment as well counts the same wage twice in '
         r'their account\. If this is the payment that month was ticked '
         r'for, untick the month instead\.$',
         r'\3 के लिए \1 \2 पहले ही पूरा चुकाया हुआ दर्ज है। यह भुगतान भी '
         r'दर्ज करने पर उनके खाते में वही मज़दूरी दो बार गिनी जाएगी। अगर यह '
         r'वही भुगतान है जिसके लिए महीने पर निशान लगाया था, तो महीने का '
         r'निशान हटा दें।'),
        (r'^(.+?) joins on (.+?)\. Attendance cannot be marked before '
         r'someone starts\.$',
         r'\1 \2 को काम पर आएँगे। जिस दिन वह शुरू ही नहीं हुए, उस दिन की '
         r'हाज़िरी नहीं लग सकती।'),
        # Nothing to hand over, because the peshgi already exceeded the
        # month. The shortfall is a debt, not a wage.
        (r'^(.+?) has already drawn (\S+) for (.+?) (\d{4}), so there is '
         r'nothing to hand over\. What is left stands against them in their '
         r'account and comes off next month\.$',
         r'\1 ने \3 \4 के लिए पहले ही \2 ले लिए हैं, इसलिए अब कुछ देना '
         r'नहीं है। जो बचा है वह उनके खाते में उनके नाम चढ़ा है और अगले '
         r'महीने से कटेगा।'),
        # Was written against 'worker(s)', which bulk.py never emitted --
        # it says 'workers'. The pattern therefore never fired, and because
        # _msg did not translate at all, nobody could have noticed.
        (r'^(\S+) (.+) had already drawn more than the month was '
         r'worth, so nothing was handed over for them\. It stands in '
         r'their account\.$',
         r'\1 मज़दूरों ने महीने की कमाई से ज़्यादा पहले ही ले लिया था, '
         r'इसलिए उन्हें कुछ नहीं दिया गया। वह उनके खाते में चढ़ा है।'),
        # The minimum wage floor. Every one of these is a warning or a
        # receipt, never a refusal to save.
        (r'^The minimum wage for (.+?) is no longer set\.$',
         r'\1 के लिए न्यूनतम मज़दूरी अब तय नहीं है।'),
        (r'^Enter a daily or a monthly figure, or the floor for (.+?) is '
         r'not set at all\.$',
         r'दिन या महीने का आँकड़ा भरें, वरना \1 के लिए न्यूनतम मज़दूरी तय '
         r'ही नहीं होगी।'),
        (r'^Minimum wage saved for (.+?)\. A wage below it is flagged when '
         r'you save a worker, never refused\.$',
         r'\1 के लिए न्यूनतम मज़दूरी सेव हो गई। इससे कम मज़दूरी पर मज़दूर '
         r'सेव करते वक़्त चेतावनी मिलेगी, रोका नहीं जाएगा।'),
        (r'^(.+?) is on (.+?) an hour, which is (.+?) for a day of (.+?) '
         r'hours, below the (.+?) a day minimum wage you have set for '
         r'(.+?)\. Saved as entered; change it if that is not what you '
         r'meant\.$',
         r'\1 को घंटे के \2 मिलते हैं, यानी \4 घंटे के दिन के \3 — जो \6 के '
         r'लिए आपकी तय की हुई \5 प्रति दिन की न्यूनतम मज़दूरी से कम है। जैसा '
         r'भरा था वैसा सेव हो गया; अगर मतलब यह नहीं था तो बदल दें।'),
        (r'^(.+?) is on (.+?) a month, below the (.+?) a month minimum '
         r'wage you have set for (.+?)\. Saved as entered; change it if '
         r'that is not what you meant\.$',
         r'\1 को महीने के \2 मिलते हैं, जो \4 के लिए आपकी तय की हुई \3 '
         r'प्रति महीना की न्यूनतम मज़दूरी से कम है। जैसा भरा था वैसा सेव हो '
         r'गया; अगर मतलब यह नहीं था तो बदल दें।'),
        (r'^(.+?) is on (.+?) a day, below the (.+?) a day minimum wage '
         r'you have set for (.+?)\. Saved as entered; change it if that '
         r'is not what you meant\.$',
         r'\1 को दिन के \2 मिलते हैं, जो \4 के लिए आपकी तय की हुई \3 प्रति '
         r'दिन की न्यूनतम मज़दूरी से कम है। जैसा भरा था वैसा सेव हो गया; '
         r'अगर मतलब यह नहीं था तो बदल दें।'),
        (r'^(.+) saved\. It will be deducted from the next payroll run\.$',
         r'\1 सेव हो गया। अगली तनख़्वाह से काटा जाएगा।'),
        (r'^(.+) saved, switched off\. Nothing is being deducted for it\.$',
         r'\1 सेव हो गया, बंद है। इसके लिए कुछ नहीं कट रहा।'),
        # One number on two men. Said as a warning, not a refusal — a
        # family shares a phone and the app should not make somebody
        # invent a number to get past it.
        (r'^This number is already saved for (.+?) \((.+?)\)\. Two workers '
         r'can share a phone, but only one of them can have a login\.$',
         r'यह नंबर पहले से \1 (\2) के नाम पर है। दो मज़दूर एक ही फ़ोन रख '
         r'सकते हैं, पर लॉगिन सिर्फ़ एक का बन सकता है।'),
        # Notes the day view paints from JSON rather than raising as a flash.
        #
        # The first of these is dead wording kept on purpose: it was the
        # message a Hindi screen showed in English, which is why this whole
        # file's flash layer exists. routes.py no longer raises it — a
        # generated month that nobody has been paid for needs no warning,
        # because the figure follows the money by itself — but a phone that
        # has the old page cached still can.
        (r'^Payroll for (.+?) has already been generated\. '
         r'Re-generate it so this change is reflected in pay\.$',
         r'\1 का वेतन पहले ही बन चुका है। यह बदलाव पे में दिखे, '
         r'इसके लिए वेतन दोबारा बनाएँ।'),
        # What replaced it: said only once money has gone out, because that
        # is the only case where the pay does not follow by itself.
        (r'^(.+?) has already been paid in full for (.+?), so that '
         r"month's payroll figure stays as it is\. "
         r'The amount is recorded in their account\.$',
         r'\2 को \1 का पूरा भुगतान हो चुका है, इसलिए उस महीने का वेतन वैसा ही '
         r'रहेगा। यह रक़म उनके खाते में दर्ज है।'),
        (r'^(.+?) already has money paid against it for (.+?), so generating '
         r"payroll leaves that month's saved record alone\. "
         r'The amount is recorded in their account\.$',
         r'\2 को \1 का कुछ भुगतान हो चुका है, इसलिए वेतन बनाने से उस महीने का '
         r'सेव किया हुआ रिकॉर्ड नहीं बदलेगा। यह रक़म उनके खाते में दर्ज है।'),
        (r'^(\d+) worker\(s\) already have money paid against (.+?)\. '
         r'Their payroll figures stay as they are; '
         r'everyone else recalculates on sight\.$',
         r'\2 का भुगतान \1 मज़दूर को हो चुका है। उनके आँकड़े वैसे ही रहेंगे; '
         r'बाक़ी सबका हिसाब अपने आप ताज़ा होता रहता है।'),
        (r'^The account of (.+?) starts on (.+?)\. Money from before that day '
         r'belongs in the old balance\.$',
         r'\1 का हिसाब \2 से शुरू है। उससे पहले का पैसा पुराने बाक़ी में जोड़ें।'),
        (r'^(.+?): (\S+) owed as of today\.$', r'\1: आज तक बाक़ी \2।'),
        (r'^(.+?) had not joined on this date\.$',
         r'\1 इस तारीख़ को भर्ती नहीं हुए थे।'),
        (r'^Attendance is locked for (.+?) on this closed day\.$',
         r'इस छुट्टी के दिन \1 की हाज़िरी बंद है।'),
        (r'^Times updated for (.+?)\.$', r'\1 का समय बदल दिया गया।'),
        (r'^Too many attempts\. Please try again in (\d+) minute\(s\)\.$',
         r'बहुत ज़्यादा कोशिशें हो गईं। \1 मिनट बाद फिर से कोशिश करें।'),
        (r'^That code is not right\. Check the SMS and try again - (\d+) try\(s\) left\.$',
         r'यह कोड सही नहीं है। SMS देखकर फिर से डालें — \1 कोशिशें बाक़ी हैं।'),
        (r'^Please wait (\d+) second\(s\) before asking for a new OTP\.$',
         r'नया OTP मँगाने से पहले \1 सेकंड रुकें।'),
        (r'^Closed day added for (.+?)\.$', r'\1 के लिए छुट्टी जोड़ी गई।'),
        (r'^Login ready for (.+?)\.\s+Username: (\S+)\s+Password: (\S+)\s+Write it down — it cannot be shown again\.$',
         r'\1 का लॉगिन तैयार है।\nयूज़रनेम: \2\nपासवर्ड: \3\nअभी लिख लें, यह दोबारा नहीं दिखेगा।'),
        (r'^Attendance adjusted for (.+?)\.$', r'\1 की हाज़िरी बदल दी गई।'),
        (r'^Attendance is locked for (.+?) on this closed day \((.+?)\)\.$',
         r'इस छुट्टी के दिन (\2) \1 की हाज़िरी बंद है।'),
        (r'^Attendance is locked on this closed day \((.+?)\)\.$',
         r'इस छुट्टी के दिन (\1) हाज़िरी बंद है।'),
        (r'^Attendance user (.+?) saved\. They can log in with their mobile number\.$',
         r'हाज़िरी वाला यूज़र \1 सेव हो गया। वे अपने मोबाइल नंबर से लॉगिन कर सकते हैं।'),
        (r'^(\S+) worker\(s\) marked as (.+?)\.$', _hi_words('{0} मज़दूरों पर “{1}” लगा दिया।')),
        (r'^Pay rate looks wrong — it cannot exceed (\S+)\.$', r'यह रेट सही नहीं लगता। \1 से ज़्यादा नहीं हो सकता।'),
        (r'^Not saved: one of the boxes is too long\. At most (\d+) letters fit in it\.$',
         r'सेव नहीं हुआ: एक ख़ाने में बहुत ज़्यादा लिखा है। उसमें \1 अक्षर तक आते हैं।'),
        (r'^(.+?): the end of the shift was written, (.+?)\. If that is not right, use Adjust times\.$',
         r'\1: शिफ़्ट ख़त्म होने का समय लिखा गया, \2। सही न हो तो “समय बदलें” दबाएँ।'),
        (r'^(.+?): the end of the shift was written, (.+?)\. If that is not right, tell the owner\.$',
         r'\1: शिफ़्ट ख़त्म होने का समय लिखा गया, \2। सही न हो तो मालिक को बताएँ।'),
        (r'^(\S+) worker\(s\) not closed: nobody knows any more when they left\. Write the time in Adjust times\.$',
         r'\1 मज़दूर कब गए, यह अब पता नहीं चल सकता। “समय बदलें” में उनका समय लिखें।'),
        (r'^(.+?): nobody knows any more when they left\. Write the time in Adjust times\.$',
         r'\1 कब गए, यह अब पता नहीं चल सकता। “समय बदलें” में समय लिखें।'),
        (r'^From (.+?) to (.+?) is (\d+) hours of work\. Check the times\.$',
         r'\1 से \2 तक \3 घंटे होते हैं। समय दोबारा देखें।'),
        (r'^(.+?) was marked present on (\S+) day\(s\) before (.+?)\. No pay is added for that now\. '
         r'If that is not right, put the old joining date back\.$',
         r'\1 की \3 से पहले \2 दिन की हाज़िरी लगी है। उन दिनों का पैसा अब नहीं जुड़ेगा। अगर यह सही नहीं, तो भर्ती की पुरानी तारीख़ वापस डालें।'),
        (r'^(\S+) worker\(s\) were marked already\. Nothing was changed for them\.$',
         r'\1 मज़दूरों की हाज़िरी पहले से लगी थी, वह नहीं बदली।'),
        (r'^(.+?) is already marked paid for (.+?)\. Nothing was changed\.$',
         r'\1 का \2 पहले से “दे दिया” है। कुछ नहीं बदला।'),
        (r'^(\S+) had been given before, so (\S+) was added now\.$',
         r'\1 पहले दिए जा चुके थे, इसलिए अब \2 जोड़े गए।'),
        (r'^(.+?) joined on (.+?), so this is counted in (.+?)\.$',
         r'\1 \2 को काम पर आए, इसलिए यह \3 के हिसाब में गिना जाएगा।'),
        (r'^Not deleted, because it has been used: (.+)\. Archive it: old records keep the name\.$',
         r'नहीं मिटाया, क्योंकि इस्तेमाल हो चुका है: \1। इसे “संग्रह में डालें”, पुराने रिकॉर्ड में नाम बना रहेगा।'),
        (r'^Leave balance adjusted by (\S+) day\(s\) for (.+?)\.$',
         r'\2 की छुट्टी में \1 दिन का बदलाव किया गया।'),
        (r'^Promotion recorded for (.+?): (.+)$', lambda m: '%s: बदल दिया। %s' % (
            m.group(1), m.group(2).replace('Designation: ', 'पद: ').replace('Salary: ', 'रेट: '))),
        (r'^Salary policy saved for (.+?)\.$', r'\1 के लिए तनख़्वाह का नियम सेव हो गया।'),
        (r'^Salary updated for (.+?)\. Payroll recalculates automatically\.$',
         r'\1 की तनख़्वाह बदल दी गई। वेतन अपने-आप दोबारा जुड़ जाएगा।'),
        (r'^Transaction (.+?)\. Payroll updates automatically\.$',
         _hi_words('लेन-देन {0}। वेतन अपने-आप बदल जाएगा।')),
        # Without the promise, for a month that already has money paid
        # against it: the warning that follows says why, so repeating
        # "the pay updates by itself" here would contradict it.
        (r'^Transaction (.+?)\.$', _hi_words('लेन-देन {0}।')),
        (r'^Worker (.+?) added successfully with ID: (.+)$',
         r'मज़दूर \1 जुड़ गया, आईडी: \2'),
        (r'^Worker (.+?) updated successfully$', r'मज़दूर \1 की जानकारी बदल गई'),
        # To a munshi who is adding one.
        (r'^(.+) is on the list already, with ID (.+)\.$', r'\1 पहले से सूची में हैं, आईडी: \2'),
        (r'^This number is also saved for (.+) \((.+)\)\. If it is the same person, tell the owner\.$',
         r'यह नंबर \1 (\2) का भी है। वही हों तो मालिक को बताएँ।'),
        # To the owner, about the munshi and about the first rate.
        (r'^(.+) can add new workers now\.$', r'\1 अब नए मज़दूर जोड़ सकते हैं।'),
        (r'^(.+) can no longer add workers\.$', r'\1 अब नए मज़दूर नहीं जोड़ सकते।'),
        (r'^The rate counts from (.+), the first day\.$', r'रेट पहले दिन से गिना जाएगा: \1'),
        # The scanner's two lookup failures, which carry a value.
        (r'^No worker found for ID (.+?)\.$',
         r'आईडी \1 का कोई मज़दूर नहीं मिला।'),
        # Only a worker is ever described this way today; the Hindi says so
        # ("no longer at work"), so a site or project worded the same later
        # wants its own shape rather than this one.
        (r'^(.+?) is inactive\.$', r'\1 अब काम पर नहीं है।'),
        # These three all start with a transaction type; see _hi_money.
        (r'^(.+?) of (\S+) added for (.+?)\.$',
         _hi_money('{2} के लिए {0} {1} जोड़ा गया।')),
        (r'^(.+?) (₹\S+) recorded for (.+?)\.$',
         _hi_money('{2} के लिए {0} {1} दर्ज कर लिया गया।')),
        (r'^(.+?) of (\S+) saved for (.+?)\. Payroll updates automatically\.$',
         _hi_money('{2} के लिए {0} {1} सेव हुआ। वेतन अपने-आप बदल जाएगा।')),
        # Same message on a month that has money paid against it. The
        # sentence about the pay is left off, because the warning raised
        # beside it says what actually happens.
        (r'^(.+?) of (\S+) saved for (.+?)\.$',
         _hi_money('{2} के लिए {0} {1} सेव हुआ।')),
        (r'^(.+?) deleted successfully\.$', _hi_words('{0}: हटा दिया गया।')),
        (r'^(.+?) name is required\.$', _hi_words('{0} का नाम ज़रूरी है।')),
        (r'^(.+?) is already here\.$', r'\1 पहले से है।'),
        (r'^(.+?) is already here, but archived\. Restore it below\.$',
         r'\1 पहले से है, पर संग्रह में है। नीचे से वापस लाएँ।'),
        (r'^Department (.+) added\.$', r'विभाग \1 जुड़ गया।'),
        (r'^Department (.+) removed\.$', r'विभाग \1 हटा दिया।'),
        (r'^(.+) is on the worker form again\.$', r'\1 फिर से मज़दूर के फ़ॉर्म में दिखेगा।'),
        (r'^(.+) is not on the form of a new worker any more\.$', r'\1 अब नए मज़दूर के फ़ॉर्म में नहीं दिखेगा।'),
        (r'^(.+) is not on the form of a new worker any more\. Whoever is in it stays in it\.$',
         r'\1 अब नए मज़दूर के फ़ॉर्म में नहीं दिखेगा। जो मज़दूर इसमें हैं, वे इसी में रहेंगे।'),
        (r'^(.+?) saved successfully\.$', _hi_words('{0}: सेव हो गया।')),
        (r'^(.+?) (\S+) successfully\.$', _hi_words('{0}: {1}।')),
        (r'^The last day cannot be before (.+)\.$', r'आख़िरी दिन \1 से पहले का नहीं हो सकता।'),
        (r'^(.+?) is marked present on (.+), so the last day cannot be before it\.$',
         r'\1 की \2 को हाज़िरी लगी है, इसलिए आख़िरी दिन उससे पहले का नहीं हो सकता।'),
        (r'^Last day saved\. Still owed: (\S+), it was (\S+)\.$',
         r'आख़िरी दिन सेव हो गया। अब बाक़ी: \1, पहले \2 था।'),
        (r'^(\S+) (.+) not activated: write their last day first, on their own screen\.$',
         r'\1 \2 वापस नहीं लिए: पहले उनकी स्क्रीन पर आख़िरी दिन लिखें।'),
        (r'^(.+?) has been deactivated\.$', r'\1: काम छोड़ दिया। सारा रिकॉर्ड रखा है।'),
        (r'^(.+?) has been reactivated\.$', r'\1 फिर से काम पर।'),
        (r'^(.+?) has been permanently deleted\.$', r'\1 हमेशा के लिए हटा दिया गया।'),
        (r'^(.+?) marked as Paid — (.+?)\.$', r'\1: \2 का पैसा “दे दिया” लिख दिया।'),
        (r'^(.+?) marked as Pending — (.+?)\.$', r'\1: \2 फिर से “बाक़ी” हो गया।'),
        (r'^(.+?) is now active\.$', r'\1 का लॉगिन चालू कर दिया।'),
        (r'^(.+?) is now disabled\.$', r'\1 का लॉगिन बंद कर दिया। उनके फ़ोन में भी अब नहीं खुलेगा।'),
        (r'^(.+?) is now (.+)\.$', _hi_words('{0}: {1}।')),
        (r'^(.+?) assigned to project (.+?) and site (.+)\.$', r'\1 को प्रोजेक्ट \2 और साइट \3 पर लगा दिया।'),
        (r'^(.+?) assigned to project (.+)\.$', r'\1 को प्रोजेक्ट \2 पर लगा दिया।'),
        (r'^(.+?) assigned to site (.+)\.$', r'\1 को साइट \2 पर लगा दिया।'),
        (r'^(.+?) has no pay rate yet, so payroll will show ₹0 for them '
         r'until one is set\.$',
         r'\1 की मज़दूरी अभी तय नहीं है, इसलिए नियत होने तक वेतन में ₹0 दिखेगा।'),
        (r'^(.+?) now follows the company salary policy\.$',
         r'\1 अब कंपनी के तनख़्वाह नियम पर है।'),
        # Part-settling a month. Three shapes rather than one with a clause
        # plugged in, because a message whose middle can be any of three
        # things has no shape to match on.
        (r'^(.+?): settled in full\.$', r'\1: पूरा चुकता हो गया।'),
        # Loose captures for the amounts: these have to match a real message
        # ("₹10,000 paid") and the placeholder shape the flash test feeds in.
        (r'^(.+?): (.+?) paid, (.+?) still owed\.$',
         r'\1: \2 दिया गया, \3 अभी बाक़ी।'),
        (r'^(.+?): reopened, nothing recorded as paid\.$',
         r'\1: फिर से खोल दिया गया, कुछ भी दिया हुआ दर्ज नहीं।'),
        (r'^That is more than the month is worth \((.+?)\)\. '
         r'Record the extra as an advance instead\.$',
         r'यह महीने की रक़म (\1) से ज़्यादा है। बाक़ी को पेशगी के रूप में दर्ज करें।'),
        # Confirming in person, which is the employer's word and not the
        # worker's — the Hindi keeps that distinction.
        (r'^Marked as handed over to (.+?) in person\.$',
         r'\1 को सामने दिया गया, यह दर्ज हो गया।'),
        (r'^Payments are now counted (.+?)\.$',
         r'भुगतान अब \1 गिना जाएगा।'),
    ],
}

_FLASH_PATTERNS = {
    lang: [(re.compile(p), r) for p, r in entries]
    for lang, entries in _FLASH_PATTERNS_SOURCE.items()
}


_ENGLISH_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June',
                   'July', 'August', 'September', 'October', 'November',
                   'December']


def _localise_months(text, lang):
    """Swap English month names inside an already-translated message.

    A message carrying a period ("Payroll for October 2026 ...") keeps the
    month verbatim through the pattern substitution, which would leave one
    English word stranded in a Hindi sentence.
    """
    months = MONTHS.get(lang)
    if not months:
        return text
    # Whole words only. A plain substring swap turned a worker called
    # Augustine into "अगस्तine" — his own name, half rewritten, on a
    # screen his employer reads out to him.
    for idx, english in enumerate(_ENGLISH_MONTHS):
        text = re.sub(r'\b%s\b' % english, months[idx], text)
    # And the three-letter forms, which a stored date uses ("20 Oct 2026").
    # Full names are swapped first, above, so by here "March" can no
    # longer be mistaken for "Mar".
    short = MONTHS_SHORT.get(lang)
    if short:
        for idx, english in enumerate(_ENGLISH_MONTHS):
            text = re.sub(r'\b%s\b' % english[:3], short[idx], text)
    return text

#: Words a stored sentence carries that a pattern copies across verbatim,
#: because they sit inside a captured group. Months have their own swap
#: above; these are the attendance keywords.
_STRANDED = ('present', 'absent', 'late', 'half_day', 'leave', 'holiday')


def say_months(text, lang):
    """A line the application wrote with an English date in it."""
    return _localise_months(text, lang) if lang != DEFAULT_LANGUAGE else text


def _localise_keywords(text, lang):
    """Swap a stranded status word inside an already-translated message.

    A pattern can reorder a sentence but it cannot look a captured group
    up in the dictionary, so "...हाज़िरी लगाई: present" came out with the
    one word that actually says what happened still in English.
    """
    table = TRANSLATIONS.get(lang)
    if not table:
        return text
    for word in _STRANDED:
        said = table.get(word)
        if said:
            text = re.sub(r'\b%s\b' % word, said, text)
    return text


def translate_flash(text, lang):
    """One flash message, translated on its way to the screen.

    Tries the plain table first, then the shapes that carry a value, then
    the interface table, and otherwise returns the English unchanged — a new
    message added to routes.py shows in English rather than disappearing.

    The interface table is consulted last because a few notices are worded
    exactly like the control that raises them: 'Amount must be greater than
    zero.' is both a message the scanner raises in JavaScript and one the
    endpoint returns in JSON, and one Hindi sentence for it beats two that
    drift apart.
    """
    if not text:
        return text
    if lang == DEFAULT_LANGUAGE:
        return counted(str(text))
    text = str(text).strip()
    hit = FLASH_MESSAGES.get(lang, {}).get(text)
    if hit:
        return hit
    for pattern, repl in _FLASH_PATTERNS.get(lang, ()):
        new, count = pattern.subn(repl, text)
        if count:
            return _localise_months(new, lang)
    return TRANSLATIONS.get(lang, {}).get(text, text)


def translate(text, lang):
    """English source string -> the chosen language, or English unchanged."""
    if not text:
        return text
    if lang == DEFAULT_LANGUAGE:
        return Unsaid(text) if '(s)' in text else text
    return TRANSLATIONS.get(lang, {}).get(text, text)


def coverage(lang):
    """How many of the known strings this language actually has.

    Used by the settings screen to be honest about a partial translation
    rather than implying the whole app is translated.
    """
    table = TRANSLATIONS.get(lang)
    if not table:
        return 0, 0
    return len(table), len(TRANSLATIONS.get('hi', {})) or len(table)
