# Changelog

## v0.7.4 — The place of the database (2026-12-29)

### English

- **Choose where the database is kept.** On the first start the window that creates the administrator account shows the place of the database, with a button to choose another folder. If that folder already has a database, the program offers to open it.
- **Change the place later:** Administration > Settings > Database. The file is copied, checked and then used from its new place. The old file is kept under another name. If a step fails, nothing changes.
- **Uninstalling** says that the database was not deleted, shows where it really is, and has a button that opens that place. Before, it named a fixed folder.
- If the database is not in its place at the start, the program asks what to do. Before, it offered to create a new, empty one without saying why.
- The database stays at version 6. The risk calculation does not change.

### العربية

- **اختر مكان قاعدة البيانات.** في أول تشغيل تعرض نافذة إنشاء حساب المدير مكان القاعدة، ومعه زر لاختيار مجلد آخر. إذا كان في المجلد قاعدة بيانات يعرض البرنامج فتحها.
- **غيّر المكان لاحقاً:** الإدارة ← الإعدادات ← قاعدة البيانات. يُنسخ الملف ويُفحص ثم يُستخدم من مكانه الجديد. يبقى الملف القديم باسم آخر. وإذا فشلت خطوة لا يتغيّر شيء.
- **إلغاء التثبيت** يبيّن أن قاعدة البيانات لم تُحذف، ويعرض مكانها الفعلي، وفيه زر يفتح هذا المكان. كان يذكر مجلداً ثابتاً.
- إذا لم تكن القاعدة في مكانها عند التشغيل يسألك البرنامج ماذا تفعل. كان يعرض إنشاء قاعدة جديدة فارغة دون أن يذكر السبب.
- تبقى قاعدة البيانات على الإصدار 6. ولا يتغيّر حساب الخطر.

## v0.7.3 — Saving when another computer takes over the database (2026-12-29)

### English

- **Nothing typed is lost without a word when another computer takes over the database.** A form that was open at that moment closed and said "saved", but the file did not have it. Now the program says that nothing was saved, and the form stays open with what you typed. This holds for facilities, incidents, inspections, places of sources, imports, layers, settings, notes and backups.
- A backup is not restored over a database that someone else is editing now.
- An incident or an inspection is no longer called recorded when its save failed.
- A place picked on the map outside Libya is refused in the incident report. Before, it was moved to the edge of the area.
- **RAIS+:** a later row that gives only the name of a facility keeps its number. Before, two facilities of one name became three.
- **RAIS+:** when the dates of one file can be read in two ways, the program asks. Before, it took the order of the other file without asking. It still suggests that order.
- The audit log says "Log out cancelled" when a log-out could not be saved and the user stayed.
- The database stays at version 6. The risk calculation is unchanged.

### العربية

- **لا يضيع ما كتبته دون علمك عندما يأخذ جهاز آخر حجز القاعدة.** كانت النافذة المفتوحة في تلك اللحظة تُغلق وتقول إنها حفظت، والملف لا يحتوي شيئاً. الآن يخبرك البرنامج أنه لم يُحفظ شيء، وتبقى النافذة مفتوحة وفيها ما كتبته. يشمل ذلك المنشآت والحوادث والتفتيش وأماكن المصادر والاستيراد والطبقات والإعدادات والملاحظات والنسخ الاحتياطي.
- لا تُستعاد نسخة احتياطية فوق قاعدة يعدّل فيها شخص آخر الآن.
- لا يقول البرنامج إن الحادثة أو التفتيش سُجّل إذا فشل حفظه.
- يُرفض في بلاغ الحادثة موقع خارج ليبيا اختير من الخريطة. كان يُنقل إلى حافة النطاق.
- **RAIS+:** الصف اللاحق الذي يذكر اسم المنشأة فقط يحتفظ برقمها. كانت منشأتان باسم واحد تصبحان ثلاثاً.
- **RAIS+:** إذا كانت تواريخ أحد الملفات تُقرأ بطريقتين يسألك البرنامج. كان يأخذ ترتيب الملف الآخر دون سؤال، وهو الآن يقترحه فقط.
- يكتب سجل التدقيق «إلغاء تسجيل الخروج» إذا تعذّر حفظ الخروج وبقي المستخدم.
- تبقى قاعدة البيانات في الإصدار 6، وحساب الخطر لم يتغير.

## v0.7.2 — Records of deleted facilities, passwords and exports (2026-12-29)

### English

- **A new facility no longer takes over the records of a deleted one.** When the last facility was deleted, the next new one got its number, and with it its inspections, actions and history. A number is now never given twice. The same holds for sources and their incidents. Records mixed before this version are not separated.
- A restored backup is compared with the original before it replaces the database.
- Exports (CSV, GeoJSON, KML, Excel, RAIS+ and PDF) are written completely before they replace an old file. A full disk leaves the old file as it was.
- The source history and the improvements table explain when the file is open in Excel.
- **Passwords:** a common word with a year or signs (libya2026, Admin@1234) and short numbers are refused. The answer to the recovery question needs 12 characters and not only digits. Present passwords and answers keep working.
- A database in use on another computer is no longer taken for abandoned when the clocks of the two computers differ.
- A file that another user saved while this program was saving is not overwritten.
- **Import:** two facilities with one name at one place but two RAIS+ numbers stay two, and a number given only in a later row is kept. A text such as "amount to be measured" is no longer read as Am-241/Be.
- Lost and stolen sources no longer count as sources with an old reference date.
- **Installer:** the Welcome page shows that the program supports RAIS, and a new page after the licence explains how RadRiskMap and RAIS+ work together.
- The database stays at version 6. The risk calculation is unchanged.

### العربية

- **لا ترث المنشأة الجديدة سجلات منشأة محذوفة.** عند حذف آخر منشأة كانت المنشأة التالية تأخذ رقمها، ومعه تفتيشاتها وإجراءاتها وتاريخها. الآن لا يُعطى الرقم مرتين أبداً، وكذلك المصادر وحوادثها. السجلات التي اختلطت قبل هذا الإصدار لا تُفصل.
- تُقارن النسخة الاحتياطية المستعادة بالأصل قبل أن تحل محل قاعدة البيانات.
- تُكتب ملفات التصدير (CSV وGeoJSON وKML وExcel وRAIS+ وPDF) كاملة قبل أن تحل محل الملف القديم. وعند امتلاء القرص يبقى الملف القديم كما كان.
- يوضح سجل المصادر وجدول التحسينات أن الملف مفتوح في Excel.
- **كلمات المرور:** تُرفض الكلمة الشائعة مع سنة أو رموز (libya2026 وAdmin@1234) والأرقام القصيرة. وتحتاج إجابة سؤال الاسترجاع إلى 12 حرفاً، وليست أرقاماً فقط. كلمات المرور والإجابات الحالية تبقى صالحة.
- لا تُعد القاعدة المفتوحة على جهاز آخر متروكة بسبب اختلاف ساعتي الجهازين.
- لا يُكتب فوق ملف حفظه مستخدم آخر أثناء الحفظ.
- **الاستيراد:** منشأتان باسم واحد ومكان واحد ورقمين مختلفين في RAIS+ تبقيان اثنتين، ويُحفظ الرقم المكتوب في صف لاحق فقط. ولا يُقرأ نص مثل "amount to be measured" على أنه Am-241/Be.
- لا تُحسب المصادر المفقودة والمسروقة ضمن المصادر ذات التاريخ المرجعي القديم.
- **برنامج التثبيت:** تبيّن صفحة الترحيب أن البرنامج يدعم منظومة RAIS، وتشرح صفحة جديدة بعد الترخيص كيف يعمل RadRiskMap مع RAIS+.
- تبقى قاعدة البيانات في الإصدار 6، وحساب الخطر لم يتغير.

## v0.7.1 — Lock screen and saving (2026-12-29)

### English

- **Lock screen:** "Log Out" followed by "Cancel" at the question about unsaved changes showed the data without a password. The password is now asked for again.
- **Lock screen:** when the disk was full or the network folder was gone, the data stayed in view until the message was answered. The screen is now locked first, and the message comes after the unlock.
- A form that was open when the program locked saves again after the unlock. Before, its OK button did nothing.
- After a user was disabled and the change could not be saved, the lock screen refused the right password of everybody.
- "Your password has been changed." and the message about the recovery question appear only when the file was really saved.
- The users window changes nothing once the program has become read-only.
- Choosing the database that is open already says so. Before, it was called open elsewhere, and was offered as read-only.
- The preview of a report chosen right before the lock is drawn after the unlock.
- **Map:** facilities that were asked for, those of the inspection plan for example, stay in view when the window or a panel changes its size, and a single facility stays in the middle, until you move the map. On a slow computer one of them could be outside the view.
- A file or folder that cannot be read or written, a damaged old database, and a table that is open in Excel are explained in a message.
- Both manuals say what the lock does with an open form, and explain the new message.
- The database stays at version 6. The risk calculation is unchanged.

### العربية

- **شاشة القفل:** كان الضغط على «تسجيل الخروج» ثم «إلغاء» عند سؤال التعديلات غير المحفوظة يُظهر البيانات دون كلمة مرور. الآن تُطلب كلمة المرور من جديد.
- **شاشة القفل:** عند امتلاء القرص أو انقطاع مجلد الشبكة كانت البيانات تبقى ظاهرة حتى يُجاب عن الرسالة. الآن تُقفل الشاشة أولاً، وتظهر الرسالة بعد فتح القفل.
- النموذج المفتوح وقت القفل يُحفظ بعد فتحه. كان زر «موافق» فيه لا يفعل شيئاً.
- بعد تعطيل مستخدم وتعذّر الحفظ، كانت شاشة القفل ترفض كلمة المرور الصحيحة من الجميع.
- لا تظهر رسالة «تم تغيير كلمة المرور» ولا رسالة سؤال الاستعادة إلا بعد حفظ الملف فعلاً.
- نافذة المستخدمين لا تغيّر شيئاً بعد أن يصبح البرنامج للقراءة فقط.
- عند اختيار قاعدة البيانات المفتوحة نفسها يقول البرنامج إنها مفتوحة. كان يقول إنها مفتوحة لدى مستخدم آخر ويعرضها للقراءة فقط.
- تُرسم معاينة التقرير المختار قبل القفل مباشرة بعد فتحه.
- **الخريطة:** المنشآت المطلوبة، مثل منشآت خطة التفتيش، تبقى ظاهرة عند تغيّر حجم النافذة أو لوحة فيها، والمنشأة الواحدة تبقى في الوسط، إلى أن تحرّك الخريطة بنفسك. كان بعضها قد يقع خارج المشهد على جهاز بطيء.
- تظهر رسالة واضحة عند تعذّر قراءة ملف أو مجلد أو الكتابة فيه، وعند تلف قاعدة قديمة، وعندما يكون الجدول مفتوحاً في Excel.
- يذكر الدليلان ما يحدث للنموذج المفتوح عند القفل، ويشرحان الرسالة الجديدة.
- تبقى قاعدة البيانات في الإصدار 6، وحساب الخطر لم يتغير.

## v0.7.0 — Five reports (2026-12-29)

### English

- **The Reports page holds five reports**, with a preview that follows every choice: the national report, the source inventory, inspections and actions, the period report, and the facility file. Each can be saved as PDF or printed.
- **Source inventory:** every source with its activity and category today, by city and facility, and the totals by status, radionuclide and category.
- **Inspections and actions:** what was inspected in a period and what was found, the actions done and those overdue, and the facilities not inspected.
- **Period report:** what changed in the facilities, sources, inspections, actions and incidents, beside the period before it, the same period last year, or two dates of your own.
- **Facility file:** everything recorded about a facility, with the reason for its risk level and a small map. For several facilities, a PDF of its own is saved for each.
- **A part of the register:** by city, facility type, operator, risk level, source category, radionuclide, source status and facilities by name, in any combination. The report says which part it covers.
- **Sensitive items can be left out:** serial numbers, exact location, risk level, threat level, security measures, names of persons, notes, incidents. All are shown at first, and the last line of the report names what was left out.
- The language of a report is chosen on the page, whatever the language of the program.
- **The figures of every month are kept** for the comparison, from this version on and for the months in which the program is opened. For earlier dates the quarterly reviews are used where they fit. What is not known is written as “unknown”.
- Saving and printing a report are in the audit log with the part, the period and the items left out.
- Chapter 16 of both manuals, on the reports, is written anew, and there are three more questions.
- **The database stays at version 6.** Version 0.6.0 opens a file that 0.7.0 has saved, but does not keep the monthly figures up to date. The risk calculation is unchanged.

### العربية

- **في صفحة «التقارير» خمسة تقارير**، ومعاينة تتغير مع كل اختيار: التقرير الوطني، وجرد المصادر، والتفتيش والإجراءات، وتقرير الفترة، وملف المنشأة. يمكن حفظ كل منها PDF أو طباعته.
- **جرد المصادر:** كل مصدر ونشاطه وفئته اليوم حسب المدينة والمنشأة، مع المجاميع حسب الحالة والنظير والفئة.
- **التفتيش والإجراءات:** ما فُتّش في فترة وما وُجد، والإجراءات المنجزة والمتأخرة، والمنشآت التي لم تُفتَّش.
- **تقرير الفترة:** ما تغيّر في المنشآت والمصادر والتفتيش والإجراءات والحوادث، بالمقارنة مع الفترة السابقة، أو الفترة نفسها من العام الماضي، أو تاريخين تختارهما.
- **ملف المنشأة:** كل ما هو مسجّل عن المنشأة، مع سبب مستوى خطرها وخريطة صغيرة. ولعدة منشآت يُحفظ لكل منها ملف PDF مستقل.
- **جزء من السجل:** حسب المدينة، ونوع المنشأة، والجهة المشغلة، ومستوى الخطر، وفئة المصدر، والنظير، وحالة المصدر، ومنشآت بالاسم، ويمكن الجمع بينها. يكتب التقرير أي جزء يشمل.
- **يمكن إخفاء البنود الحساسة:** الأرقام التسلسلية، والموقع الدقيق، ومستوى الخطر، ومستوى التهديد، وإجراءات الأمن، وأسماء الأشخاص، والملاحظات، والحوادث. كلها ظاهرة في البداية، ويذكر آخر سطر في التقرير ما أُخفي.
- تُختار لغة التقرير في الصفحة، مهما كانت لغة البرنامج.
- **تُحفظ أرقام كل شهر** للمقارنة، من هذا الإصدار فصاعداً وللأشهر التي يُفتح فيها البرنامج. ولما قبل ذلك تُستخدم المراجعات الربعية حيث تصلح. وما لا يُعرف يُكتب «غير معروف».
- يُسجَّل حفظ التقرير وطباعته في سجل التدقيق مع الجزء والفترة والبنود المخفية.
- أُعيدت كتابة الفصل 16 عن التقارير في الدليلين، وأُضيفت ثلاثة أسئلة.
- **تبقى قاعدة البيانات في الإصدار 6.** يفتح الإصدار 0.6.0 ملفاً حفظه 0.7.0، لكنه لا يحدّث الأرقام الشهرية. حساب الخطر لم يتغيّر.

## v0.6.0 — Exchange with RAIS+ (2026-12-28)

### English

- **RadRiskMap supports RAIS+**, the register program of the IAEA (Regulatory Authority Information System). Facilities and sealed sources can be entered in RAIS+, in RadRiskMap or in both, and a new page makes the two registers equal. The sign of RAIS is at the top of the window, on the sign-in screen and in About.
- **From RAIS+:** the page opens the three lists to download (facilities, sealed sources, history of the sources). The import compares them with the register: new facilities and sources, changes, and the rows that were left out with the reason. Nothing is saved before you agree, and a facility whose town is not known waits until you choose it.
- **To RAIS+:** the page saves the files that the import page of RAIS+ takes, first the facilities, then the sources with their state and place. A third list says what has to be entered there by hand: changed values, sources that are not sealed, and radionuclides that RAIS+ does not have.
- The program remembers what RAIS+ said last, so it knows on which side a value was changed. When it was changed on both, you choose.
- New fields for the number in RAIS+ of a facility and of a source, also in the Excel template. An import from RAIS+ fills them in.
- A file of RAIS+ that is chosen in another import opens the right window. The import of an external register is for all other tables. It now also reads kBq, Bq, kCi and µCi, takes a source with several radionuclides as the most dangerous one (with a remark), and does not take the present activity for the one on the date of the certificate.
- The tables of the import windows share their width among the columns, and long texts go on in a second line.
- Both manuals have a new chapter 8, Working with RAIS+, and questions with the exact messages. The samples folder has three fictional files for practising.
- **The database goes to version 6**, which version 0.5.2 and earlier cannot open: install the new version on all computers that share a database. The risk calculation is unchanged.
- Before a new version changes the database, the program keeps a copy of the file as it was in the same folder (its name ends with `_preupgrade.rrm`) and says where. Without this copy it does not open the file. The manuals explain how to install a newer version.
- Tried with RAIS+ itself, in both directions, with fictional records.

### العربية

- **يدعم RadRiskMap منظومة RAIS+‎** من الوكالة الدولية للطاقة الذرية (منظومة معلومات الجهة الرقابية). يمكن إدخال المنشآت والمصادر المختومة في RAIS+‎ أو في RadRiskMap أو في البرنامجين معاً، وصفحة جديدة تجعل السجلين متطابقين. يظهر شعار RAIS أعلى النافذة، وفي شاشة الدخول، وفي «حول البرنامج».
- **من RAIS+‎‏:** تفتح الصفحة القوائم الثلاث لتنزيلها (المرافق، والمصادر المختومة، وتاريخ المصدر المختوم). ثم يقارنها الاستيراد بالسجل: المنشآت والمصادر الجديدة، والتغييرات، والصفوف التي لم تُؤخذ مع السبب. لا يُحفظ شيء قبل موافقتك، والمنشأة التي لا تُعرف مدينتها تنتظر حتى تختارها.
- **إلى RAIS+‎‏:** تحفظ الصفحة الملفات التي تقبلها صفحة الاستيراد في RAIS+‎، المنشآت أولاً ثم المصادر بحالاتها وأماكنها. وقائمة ثالثة تذكر ما يُدخَل هناك باليد: القيم التي تغيّرت، والمصادر غير المختومة، والنظائر التي ليست في RAIS+‎.
- يتذكّر البرنامج ما كان في RAIS+‎ في آخر مرة، فيعرف في أي سجل تغيّرت القيمة. وإذا تغيّرت في السجلين فالاختيار لك.
- خانتان جديدتان لرقم المنشأة ورقم المصدر في RAIS+‎، وهما في نموذج Excel أيضاً. يملؤهما الاستيراد من RAIS+‎.
- إذا اخترت ملفاً من RAIS+‎ في استيراد آخر فُتحت النافذة الصحيحة. واستيراد السجل الخارجي لكل الجداول الأخرى، ويقرأ الآن kBq وBq وkCi وµCi أيضاً، ويأخذ المصدر الذي فيه أكثر من نظير على أنه أخطرها (مع ملاحظة)، ولا يعدّ النشاط الحالي نشاطاً في تاريخ الشهادة.
- جداول نوافذ الاستيراد توزّع عرضها على الأعمدة، والنص الطويل يكمل في سطر ثانٍ.
- في الدليلين فصل جديد، الفصل 8 «العمل مع منظومة RAIS+‎»، وأسئلة بنص الرسائل نفسها. وفي مجلد النماذج ثلاثة ملفات وهمية للتدريب.
- **قاعدة البيانات تنتقل إلى الإصدار 6**، ولا يفتحها الإصدار 0.5.2 وما قبله: ثبّت الإصدار الجديد على كل الأجهزة التي تشترك في قاعدة بيانات واحدة. حساب الخطر لم يتغيّر.
- قبل أن يغيّر إصدار جديد قاعدة البيانات يحفظ البرنامج نسخة من الملف كما كان في المجلد نفسه (ينتهي اسمها بـ `_preupgrade.rrm`) ويخبرك بمكانها. وإذا تعذّر حفظها لا يفتح الملف. ويشرح الدليلان كيف تثبّت إصداراً أحدث.
- جُرّب التبادل مع RAIS+‎ نفسها في الاتجاهين، بسجلات وهمية.

## v0.5.2 — Town names in the register import, and the backup window (2026-12-28)

### English

- **Register import: a row without coordinates finds its town by the usual spellings.** Sebha, Khoms, Misurata, El Beida, Zawia, Surt and about 240 others are known, in English and Arabic, alone or with other words (“Benghazi Medical Centre”). Before, most spellings other than the program's own were refused.
- 17 towns were missing, among them Al Marj and Zuwara. They are now on the map, in the city list of the facility window and in the import. A place picked on the map in Al Marj used to be named Toukra, and in Zuwara Aljmail.
- **A row is no longer placed in a town that it does not name.** “NA” (not available) was placed in Derna, the district of Zuwara (An Nuqat al Khams, in Arabic) in Al Khums, 207 km away, and “Tripoli Street Misrata” in Tripoli. Such a row now goes to its own town, or is refused with the name that was not understood. Check the facilities imported earlier without coordinates: their notes say “Approximate location”, and the home page counts them.
- Arrhaibat and Alharaba were shown about 12 km from the town. Facilities already saved there keep their coordinates.
- **Two files opened one after the other in the import window:** when the second did not name its unit of activity, it took the unit of the first without a message. It now takes the unit chosen in the window.
- The import window says why when no row of the file can be taken.
- **The audit log records only backups that were made.** When the backup disk was not connected, every attempt, also the automatic one at each log-in and every hour, left the entry of a backup that did not exist. A copy or a restore that fails after it began is recorded as “Backup or restore failed”.
- Backup window: it says when the folder cannot be reached (before: no backups), opens also when the network is away, asks for the full path of the folder, and “Open Folder” gives a message when it cannot open it. A failed copy leaves no piece behind, and an old copy in use no longer makes the new one fail.
- A disk that is not connected, a full disk, a file open in another program and a damaged file are told in words, in Arabic too: in the import, the exports, the PDF files, the backups and when saving.
- Both manuals explain the import of a register without coordinates, a backup disk that is not connected and the new messages. The credits say that the town list of OCHA has additions and corrections.
- No change to the risk calculation or to the database, which stays at version 5.

### العربية

- **استيراد السجل الخارجي: الصف الذي بلا إحداثيات تُعرف مدينته بكتاباتها الشائعة.** مثل Sebha وKhoms وMisurata وEl Beida وZawia وSurt، ونحو 240 كتابة أخرى بالعربية والإنجليزية، وحدها أو مع كلمات أخرى («مدينة سرت»، «Benghazi Medical Centre»). كان معظم ما يخالف كتابة البرنامج يُرفض.
- كانت 17 بلدة ناقصة، منها المرج وزوارة. وهي الآن على الخريطة، وفي قائمة المدن بنافذة المنشأة، وفي الاستيراد. وكان الموقع الذي تختاره من الخريطة في المرج يُسمّى توكرة، وفي زوارة يُسمّى الجميل.
- **لا يوضع صف في مدينة لم يذكرها.** كانت كلمة NA (أي غير متوفر) توضع في درنة، ومنطقة «النقاط الخمس» في مدينة الخمس على بُعد 207 كم من مركزها زوارة، و«شارع طرابلس مصراتة» في طرابلس. الآن يوضع الصف في مدينته، أو يُرفض برسالة تذكر الاسم الذي لم يُفهم. راجع المنشآت التي استوردتها من قبل بلا إحداثيات: في ملاحظاتها عبارة «Approximate location»، وتذكر الصفحة الرئيسية عددها.
- كانت الرحيبات والحرابة تظهران على بُعد نحو 12 كم من البلدة. والمنشآت المحفوظة هناك تبقى بإحداثياتها.
- **ملفان يُفتحان واحداً بعد الآخر في نافذة الاستيراد:** إذا لم يذكر الثاني وحدة النشاط كان يأخذ وحدة الأول دون رسالة. الآن يأخذ الوحدة المختارة في النافذة.
- نافذة الاستيراد تذكر السبب إذا لم يُقبل أي صف من الملف.
- **سجل التدقيق لا يذكر إلا النسخ الاحتياطية التي أُنشئت فعلاً.** عندما كان قرص النسخ غير موصول، كانت كل محاولة تترك في السجل نسخة لا وجود لها، ومنها المحاولة التلقائية عند كل دخول وكل ساعة. والنسخ أو الاستعادة إذا فشلت بعد أن بدأت تُسجَّل «فشل النسخ الاحتياطي أو الاستعادة».
- نافذة النسخ الاحتياطي: تنبّه إذا تعذّر الوصول إلى المجلد (كانت تقول إنه لا توجد نسخ)، وتُفتح ولو كانت الشبكة مقطوعة، وتطلب المسار الكامل للمجلد، وزر «فتح المجلد» يعطي رسالة إذا تعذّر فتحه. والنسخة التي فشلت لا تترك جزءاً منها، والنسخة القديمة المستعملة في برنامج آخر لم تعد تُفشل النسخة الجديدة.
- القرص غير الموصول، والقرص الممتلئ، والملف المفتوح في برنامج آخر، والملف التالف: يذكرها البرنامج بكلمات واضحة وبالعربية أيضاً، في الاستيراد والتصدير وملفات PDF والنسخ الاحتياطي وعند الحفظ.
- يشرح الدليلان استيراد سجل بلا إحداثيات، وقرص النسخ غير الموصول، والرسائل الجديدة. وتذكر المراجع أن قائمة مدن OCHA فيها إضافات وتصحيحات.
- لا تغيير في حساب الخطر ولا في قاعدة البيانات: تبقى بالإصدار 5.

## v0.5.1 — Corrections after the ten simulation scenarios (2026-12-28)

### English

- **Dates and decimals typed by hand are saved as typed.** A date typed with dashes (2026-03-08) could be saved as another date, and 3,5 as 35, both without a message. Every date field now reads the date as it is written (2026-03-08, 8/3/2026, in the digits 123 or ١٢٣) and says so when it cannot; the comma and the point both mark the decimals, and 1,250, which may mean 1250 or 1.25, is refused with a message, as in an Excel file. The fault was there since 0.2.0: compare dates and decimals that were typed by hand with the certificates.
- The first click into a number, a date or the list of radionuclides selects what is in it, so what you type replaces it. Before, 3.7 typed into 1.0000 became 371 or was refused without a message. A second click places the cursor.
- Excel import shows what it will do before anything is saved: new facilities, new sources for facilities already in the register, repeated rows with their row numbers, and values that differ from the register. A repeated row is imported only if you tick it. Before, a repeated source was counted twice, and new sources of a registered facility were skipped.
- Audit log: a corrective action is removed only after a question, and its text and status are recorded. Status changes made inside an inspection are recorded too. The log is written in words, in this computer's time.
- National report: a summary for the leadership (no coordinates, no serial numbers) or the full report with a choice of coordinate precision. Every page has its number and “For official use only”. The weights are a table, lost and stolen sources are not counted as held (nor on the home page, in the facility panel or in the exports), and the Farmer chart shows how many facilities share a point.
- A viewer, and anyone in read-only mode, reads the report page but can no longer save the report. Only an administrator marks an action as verified.
- The false message “Another user has taken over the editing lock…” no longer appears after logging out.
- Reporting a lost or stolen source: the source and what happened start empty, and so does the facility unless one is selected in the list (the only source of a facility is chosen for you); the window steps aside while you pick the place on the map. A place you typed or picked stays when you choose another source or facility.
- Inspections: a new one starts with the name of the current user, and closing the window asks before typed text is lost.
- Quarterly review: facilities imported from Excel are counted, a quarter that has not begun is not offered, saving an empty record asks first, and each decision has a responsible person and a due date.
- Incident sheet: a small map, telephone numbers (Administration › Settings › Emergency) and room for signatures.
- Hospitals, fire and police stations from OpenStreetMap were checked by name. Checkpoints, military sites, prisons and armed groups are no longer shown as police stations, nor pharmacies as hospitals; a place without a name is shown apart as “unnamed (check it first)”. The nearest responder of a facility may therefore differ from earlier reports. This is still not an official list.
- Saving the report and long exports show their progress and can be cancelled; the window no longer freezes.
- The two filter lists change the map as well as the list, with a strip that says so and a “Show All” button. Changing the look, the language or the text size keeps the selected facility, the filters and the map view. “Show on Map” in the plan zooms to the facilities listed. The cordon list names the cordon that is drawn, with its distance.
- The size chosen in View › Text size reaches tables, lists and menus from the start. After each start they were shown at 9 points, smaller than the rest, whatever size was chosen; their text is therefore a little larger than in 0.5.0. With large text the serial number of a source keeps a readable width.
- The main window opens inside the screen. On a laptop with an enlarged display (1920 × 1080 at 125 %) its status line lay under the task bar until the window was maximized. The red “Report a lost source” button no longer cuts the lower edge of its text while it has the focus.
- Printed tables repeat their headings on every page, and a row is no longer split between two pages. A message follows every saved PDF.
- Disabled buttons say why. A number outside the limits is explained. An empty password is not counted as a failed attempt.
- A new facility no longer starts in Tripoli: it needs its own coordinates, and saving it without a city asks first.
- Arabic counts are written correctly (for example “حادثتان” and “3 ثوانٍ”). Names in the other script no longer turn a line around.
- Manual and samples renewed. No change to the risk calculation or to the database, which stays at version 5.

### العربية

- **التواريخ والكسور المكتوبة باليد تُحفظ كما كُتبت.** كان التاريخ المكتوب بالشرطات (2026-03-08) قد يُحفظ تاريخاً آخر، و3,5 تُحفظ 35، دون رسالة. الآن تقرأ كل خانة تاريخ ما كُتب كما هو (2026-03-08 أو 8/3/2026، بالأرقام 123 أو ١٢٣)، وتنبّه إذا لم تفهمه؛ والفاصلة والنقطة تعنيان الشيء نفسه، و1,250 التي قد تعني 1250 أو 1.25 تُرفض برسالة كما في ملف Excel. هذا الخطأ موجود منذ الإصدار 0.2.0: قارن ما كُتب باليد من تواريخ وكسور بالشهادات.
- النقرة الأولى في خانة رقم أو تاريخ أو في قائمة النظائر تحدّد ما فيها، فيحلّ ما تكتبه محلّه. كانت 3.7 المكتوبة داخل 1.0000 تصير 371 أو تُرفض دون رسالة. والنقرة الثانية تضع المؤشر في المكان الذي تريده.
- استيراد Excel يعرض ما سيفعله قبل الحفظ: المنشآت الجديدة، والمصادر الجديدة لمنشآت مسجّلة، والصفوف المكررة بأرقامها، والقيم التي تختلف عن السجل. لا يُستورد الصف المكرر إلا إذا وضعت علامة عليه. كان المصدر المكرر يُحسب مرتين، وكانت المصادر الجديدة لمنشأة مسجّلة تُتخطّى.
- سجل التدقيق: لا يُزال إجراء تصحيحي إلا بعد سؤال، ويُسجَّل نصه وحالته. ويُسجَّل كذلك تغيير الحالة من داخل نافذة التفتيش. السجل مكتوب بالكلمات وبتوقيت الجهاز.
- التقرير الوطني: ملخص للقيادة (بلا إحداثيات ولا أرقام تسلسلية) أو تقرير كامل مع اختيار دقة الإحداثيات. على كل صفحة رقمها وعبارة «للاستخدام الرسمي فقط». الأوزان في جدول، والمصادر المفقودة والمسروقة لا تُعدّ ضمن الموجود (ولا في الصفحة الرئيسية ولوحة المنشأة والتصدير)، ومنحنى Farmer يبيّن عدد المنشآت عند كل نقطة.
- المشاهد، ومن فتح القاعدة للقراءة فقط، يقرأ صفحة التقرير ولم يعد يستطيع حفظه. والمدير وحده يسجّل أن الإجراء تُحقّق منه.
- لم تعد الرسالة الكاذبة «تولّى مستخدم آخر قفل التعديل…» تظهر بعد تسجيل الخروج.
- الإبلاغ عن مصدر مفقود أو مسروق: تبدأ خانتا المصدر وما حدث فارغتين، وكذلك المنشأة إن لم تكن محددة في القائمة (وإن كان في المنشأة مصدر واحد اختير وحده)، وتختفي النافذة أثناء اختيار المكان من الخريطة. والمكان الذي كتبته أو اخترته يبقى إذا غيّرت المصدر أو المنشأة.
- التفتيش: يبدأ التفتيش الجديد باسم المستخدم الحالي، ويسأل البرنامج عند إغلاق النافذة قبل أن يضيع ما كُتب.
- المراجعة الربعية: تُحسب المنشآت المستوردة من Excel، ولا يُعرض ربع لم يبدأ، ويسأل البرنامج قبل حفظ محضر فارغ، ولكل قرار مسؤول وموعد.
- ورقة الحادث: خريطة صغيرة، وأرقام اتصال (الإدارة ← الإعدادات ← الطوارئ)، ومكان للتوقيعات.
- فُحصت أسماء المستشفيات ومراكز الإطفاء والشرطة المأخوذة من OpenStreetMap. لم تعد البوابات والمواقع العسكرية والسجون والمجموعات المسلحة تظهر مراكز شرطة، ولا الصيدليات مستشفيات؛ والمكان الذي لا اسم له يُذكر وحده بعبارة «بدون اسم (تحقّق منه أولاً)». لذلك قد تختلف أقرب جهة استجابة لمنشأة عمّا في التقارير السابقة. وهذه ليست قائمة رسمية بعد.
- حفظ التقرير والتصدير الطويل يعرضان التقدّم ويمكن إلغاؤهما، ولم تعد النافذة تتجمّد.
- قائمتا التصفية تغيّران الخريطة مع القائمة، ويظهر شريط يذكّر بذلك وفيه زر «عرض الكل». وتغيير المظهر أو اللغة أو حجم الخط يُبقي المنشأة المختارة والتصفية وموضع الخريطة. وزر «عرض على الخريطة» في الخطة يقرّب الخريطة إلى منشآت القائمة. وقائمة الطوق تذكر الطوق المرسوم ومسافته.
- الحجم المختار من «عرض ← حجم الخط» يصل إلى الجداول والقوائم من أول التشغيل. كانت كتابتها بعد كل تشغيل 9 نقاط، أصغر من غيرها، مهما كان الحجم المختار، فتظهر الآن أكبر قليلاً مما كانت في 0.5.0. ومع الخط الكبير يبقى الرقم التسلسلي للمصدر مقروءاً.
- النافذة الرئيسية تُفتح داخل حدود الشاشة. كان سطر الحالة في أسفلها يقع تحت شريط المهام على حاسوب محمول مكبَّر العرض (1920 × 1080 بتكبير 125 %) إلى أن تُكبَّر النافذة. ونص الزر الأحمر «إبلاغ عن مصدر مفقود» لم يعد يُقصّ من أسفله حين يكون التركيز عليه.
- الجداول المطبوعة تعيد عناوين الأعمدة في كل صفحة، ولا ينقسم صف بين صفحتين. وتظهر رسالة بعد حفظ كل ملف PDF.
- الأزرار المعطّلة تقول السبب. والرقم الخارج عن الحدود تظهر معه رسالة. وكلمة المرور الفارغة لا تُحسب محاولة فاشلة.
- المنشأة الجديدة لم تعد تبدأ بموقع طرابلس: يجب كتابة إحداثياتها، ويسأل البرنامج قبل حفظها بلا مدينة.
- صياغة الأعداد بالعربية صحيحة (مثل «حادثتان» و«3 ثوانٍ»). والاسم المكتوب بحروف لغة أخرى لم يعد يقلب السطر.
- جُدّد الدليل والنماذج. لا تغيير في حساب الخطر ولا في قاعدة البيانات: تبقى بالإصدار 5.

## v0.5.0 — New look for the whole program (2026-12-26)

### English

- New colours, fonts and controls in light and dark, with a navy side bar; the counts sit beside the icons instead of covering them.
- The risk level is a four-step gauge with its name, in the tables, the cards and the printed facility sheet, so it no longer depends on colour alone.
- Home page: facilities by risk level, a follow-up table with one row per facility (reasons, due date, risk), a small map and the register figures. A figure opens the map with those facilities listed.
- Map: list, map and details side by side; the details panel can be hidden. Two filters that work together replace the filter buttons. Edit, Delete and Zoom moved to the details panel.
- The map follows the wheel and the mouse at once: about 10 ms per step instead of 0.5–2.7 s around Tripoli, measured with 600 facilities. The roads are drawn only where they are in view, with less detail when zoomed out, and the sharp picture follows when the movement pauses. Distances and routes still use the full road network. New + and − buttons (and keys), and smooth zooming on touch pads.
- Actions, inspection plan, incidents, quarterly review and report are pages opened from the side bar. The new report page previews the report and holds the PDF and data export buttons; Ctrl+P still saves the PDF directly.
- Unsaved quarterly review text survives a change of theme, language or text size, and the program asks before it would be lost. The automatic lock is the exception: logging out from the lock screen drops it.
- Log-in screen, forms, settings, administration and all the other windows share the same cards and labelled fields. The facility form shows the risk level while you type.
- The main window fits a 1366 × 768 screen.
- Manual: new pictures and steps in both languages. It wrongly said the PDF report asks for coordinate precision; the report always holds exact locations and serial numbers, and the manual now warns about it.
- No change to the calculations, permissions or the database: the database stays at version 5.

### العربية

- ألوان وخطوط وعناصر تحكم جديدة في المظهرين الفاتح والداكن، وشريط جانبي كحلي، والأعداد بجانب الأيقونات بدل أن تغطيها.
- مستوى الخطر مؤشر من أربع درجات مع اسمه في الجداول والبطاقات وورقة المنشأة المطبوعة، فلم يعد يعتمد على اللون وحده.
- الصفحة الرئيسية: المنشآت حسب مستوى الخطر، وجدول متابعة بصف واحد لكل منشأة (الأسباب، والموعد، والخطر)، وخريطة صغيرة، وأرقام السجل. والنقر على رقم يفتح الخريطة وفيها قائمة تلك المنشآت.
- الخريطة: القائمة والخريطة والتفاصيل جنباً إلى جنب، ويمكن إخفاء لوحة التفاصيل. وحلّت قائمتا تصفية تعملان معاً محل أزرار التصفية. وانتقلت أوامر التعديل والحذف والتكبير إلى لوحة التفاصيل.
- الخريطة تتبع عجلة الفأرة والسحب فوراً: نحو 10 أجزاء من الألف من الثانية للخطوة بدل نصف ثانية إلى 2.7 ثانية حول طرابلس، بقياس مع 600 منشأة. تُرسم الطرق في الجزء الظاهر فقط وبتفاصيل أقل عند الابتعاد، ثم تظهر الصورة الدقيقة عند توقف الحركة. وتبقى المسافات والمسارات محسوبة من شبكة الطرق الكاملة. وزران جديدان + و − (ومفتاحاهما)، وتكبير متدرج بلوحة اللمس.
- الإجراءات وخطة التفتيش والحوادث والمراجعة الربعية والتقرير صفحات تُفتح من الشريط الجانبي. وصفحة التقرير الجديدة تعرض التقرير وفيها أزرار PDF وتصدير البيانات، ويبقى Ctrl+P لحفظ PDF مباشرة.
- نص المراجعة الربعية غير المحفوظ يبقى عند تغيير المظهر أو اللغة أو حجم الخط، ويسأل البرنامج قبل أن يضيع. ويُستثنى القفل التلقائي: تسجيل الخروج من شاشة القفل يُسقطه.
- شاشة الدخول والنماذج والإعدادات والإدارة وبقية النوافذ بالبطاقات والحقول نفسها. ونموذج المنشأة يعرض مستوى الخطر أثناء الكتابة.
- النافذة الرئيسية تناسب شاشة 1366 × 768.
- الدليل: صور وخطوات جديدة باللغتين. وكان يقول خطأً إن تقرير PDF يسأل عن دقة الإحداثيات؛ والتقرير يحوي دائماً المواقع الدقيقة والأرقام التسلسلية، وصار الدليل ينبّه إلى ذلك.
- لا تغيير في الحسابات ولا الصلاحيات ولا قاعدة البيانات: تبقى بالإصدار 5.

## v0.4.0 — Modern look (2026-12-26)

### English

- Forgotten password: each user can set a recovery question (File › Recovery Question, or the user's menu). “Forgot password?” on the log-in screen then asks it, and the right answer opens the database and sets a new password. It is optional; the answer has a minimum strength, is never stored, shares the failed-attempt limit with the password, and every use is in the audit log. The Users window shows who has a question, and resetting a user's password there removes it. A file saved by an earlier build loses the questions but nothing else.
- Speed with a national-size register (found in the simulation with 606 facilities and 2,320 sources): the window no longer freezes for minutes after each save or refresh (0.5 s now); the full PDF report takes about 30 s instead of 3½ minutes, with the same road distances and population figures. The large tables (actions, plan, history, incidents) fill at once too.
- Excel and register import refuse an activity such as “1,500” written as text: it means 1500 in some registers and 1.5 in others (decimal comma), a thousand-fold difference. The message asks for it without the thousands separator. “2,5” and “0,250” still read as 2.5 and 0.25, and coordinates with a decimal comma are unchanged. A ticked box is no longer read as the number 1 (found in a review).
- A facility whose only sources are lost or stolen is no longer ranked, drawn on the Farmer curve or written to the ranked CSV / GeoJSON / KML exports with no category; like a facility with no sources it shows “No sources on site”. Its open incident covers those sources (found in a review).
- The Excel export keeps facilities that have no sources yet (one row without source columns), and the import reads such a row back as a facility with no sources; before, they disappeared from the exported file (found in a review).
- Imported map layers: holes inside KML and GeoJSON polygons (a ring-shaped dose contour) are now left out when counting people, sensitive sites and facilities, and drawn as holes. A GeoJSON shape with empty coordinates is skipped instead of stopping the import, and a KML or KMZ larger than 50 MB unpacked is refused (found in a review).
- Inspection plan: when several reasons have the same shortest interval (for example partial security, a disused source and a mobile source, all 12 months), all of them are shown, not only the first (found in a review).
- An imported Excel file is closed right after reading, so it can be edited or moved while the program is open.
- Saving the database, making a backup and restoring one wait out a brief Windows sharing violation (antivirus, another computer reading the file) instead of failing at once, as the shared-folder lock already did.
- Change password is refused while the database is open read-only: the new password used to stay in memory only, the file kept the old one, yet the program said it had been changed (found in a review).
- Automatic lock: logging out from the lock screen no longer leaves the lock timer running against the closed database, and after a cancelled log-out the lock again waits for real inactivity instead of locking while you work (found in the simulation).
- New window layout: a navigation bar on the side (Home, Map, Farmer, Actions, Plan, Incidents, Review, Report, Admin, Help) with the system's logo on top, and a top bar with the title, a quick search, a red “Report a lost source” button, the light / dark switch, all the menus (⋯) and the user's menu (change password, lock, log out, exit).
- The side bar folds to icons only and back with the ☰ button under the logo; the program remembers the choice.
- Quick search (Ctrl+F or the search box): type part of a facility name or city, or of any command, then Enter. Ctrl+K stays the category calculator.
- New colours: a light look in the Windows 11 style and a dark “operations centre” look; the classic menu bar is hidden, but every menu is still under ⋯ and every keyboard shortcut works as before.
- The facility list and the assessment below it share the height (drag the handle); the assessment scrolls. The dashboard figures are rounded cards.
- Menus grouped by task: File, Facilities, Follow-up (inspections, actions, plan, quarterly review), Analysis (what-if, response plan), Emergency, Import / Export (imports, PDF report, CSV / GeoJSON / KML, Excel), View (layers, theme, text size, language), Administration, Help. Shortcuts are unchanged.
- Demo data moved to Administration and loads only into an empty database, so fictional facilities never mix with the real register.
- Quick filters above the facility list (All, each risk level, No sources, Inspection due, Category 1–2, Disused, Mobile) with their counts; a click on a dashboard card applies the same filter.
- Red counts on the side bar: overdue corrective actions, inspections due under the plan, open incidents.
- Buttons for the selected facility next to Facility Details: Why?, Inspections, Response, Report lost; they wait for a selection and follow the permissions.
- View › Text size: normal, large (115%) or larger (130%), remembered on the computer.
- The program, installer, Windows file details, release notes and manual now all say 0.4.0 (they still said 0.2.0).
- No change to the data, the method or the database: the database stays at version 5.

### العربية

- نسيان كلمة المرور: يستطيع كل مستخدم ضبط سؤال استرجاع (ملف ← سؤال استرجاع كلمة المرور، أو من قائمة المستخدم). وزر «نسيت كلمة المرور؟» في شاشة الدخول يطرح السؤال، والإجابة الصحيحة تفتح قاعدة البيانات وتعيّن كلمة مرور جديدة. السؤال اختياري، ولإجابته حد أدنى من القوة، ولا تُخزَّن أبداً، وتخضع لحد المحاولات الفاشلة نفسه، ويُسجَّل كل استخدام في سجل التدقيق. وتبيّن نافذة المستخدمين من ضبط سؤالاً، وإعادة تعيين كلمة مرور المستخدم منها تزيل سؤاله. وإذا حُفظ الملف بنسخة أقدم من البرنامج تُفقد الأسئلة فقط دون غيرها.
- السرعة مع سجل بحجم وطني (ظهرت في المحاكاة بـ 606 منشأة و2,320 مصدراً): لم تعد النافذة تتجمد دقائق بعد كل حفظ أو تحديث (نصف ثانية الآن)، والتقرير PDF الكامل يستغرق نحو 30 ثانية بدل 3 دقائق ونصف، بالمسافات على الطرق وأعداد السكان نفسها. وتمتلئ الجداول الكبيرة (الإجراءات، والخطة، والتاريخ، والحوادث) فوراً أيضاً.
- الاستيراد من Excel ومن سجلات الجهات يرفض نشاطاً مكتوباً كنص مثل «1,500»: هو 1500 في بعض السجلات و1.5 في غيرها (فاصلة عشرية)، أي فرق ألف ضعف. وتطلب الرسالة كتابته دون فاصلة الآلاف. ويبقى «2,5» و«0,250» يُقرآن 2.5 و0.25، ولم يتغير شيء في الإحداثيات ذات الفاصلة العشرية. ولم تعد خانة الاختيار المعلَّمة تُقرأ رقماً 1 (ظهر في مراجعة).
- المنشأة التي كل مصادرها مفقودة أو مسروقة لم تعد تدخل ترتيب المخاطر، ولا تُرسم على منحنى Farmer، ولا تُكتب في ملفات CSV وGeoJSON وKML المرتبة دون فئة؛ وتظهر مثل المنشأة التي لا مصادر لها بعبارة «لا توجد مصادر في الموقع»، والحادث المفتوح يغطي تلك المصادر (ظهر في مراجعة).
- التصدير إلى Excel يحتفظ بالمنشآت التي لا مصادر لها بعد (صف واحد دون أعمدة المصادر)، والاستيراد يقرأ هذا الصف منشأةً دون مصادر؛ وكانت تختفي من الملف المصدَّر (ظهر في مراجعة).
- طبقات الخريطة المستوردة: الثقوب داخل مضلعات KML وGeoJSON (منحنى جرعة على شكل حلقة) صارت تُستثنى عند عدّ السكان والمواقع الحساسة والمنشآت، وتُرسم ثقوباً. والشكل الذي إحداثياته فارغة في GeoJSON يُتجاوز بدل أن يوقف الاستيراد، ويُرفض ملف KML أو KMZ يزيد بعد فك ضغطه على 50 ميغابايت (ظهر في مراجعة).
- خطة التفتيش: حين يكون لعدة أسباب أقصر مدة نفسها (مثل الأمن الجزئي ومصدر غير مستخدم ومصدر متنقل، وكلها 12 شهراً) تظهر كلها، لا الأول فقط (ظهر في مراجعة).
- يُغلق ملف Excel المستورد بعد قراءته مباشرة، فيمكن تعديله أو نقله والبرنامج مفتوح.
- حفظ قاعدة البيانات وعمل النسخة الاحتياطية واستعادتها تنتظر قليلاً إذا منع Windows استبدال الملف مؤقتاً (برنامج مكافحة الفيروسات أو جهاز آخر يقرأ الملف) بدل أن تفشل فوراً، كما يفعل قفل المجلد المشترك.
- تغيير كلمة المرور يُرفض حين تكون قاعدة البيانات مفتوحة للعرض فقط: كانت كلمة المرور الجديدة تبقى في الذاكرة فقط ويحتفظ الملف بالقديمة، ومع ذلك يقول البرنامج إنها تغيّرت (ظهر في مراجعة).
- القفل التلقائي: تسجيل الخروج من شاشة القفل لم يعد يترك مؤقت القفل يعمل على قاعدة بيانات مغلقة، وبعد إلغاء تسجيل الخروج يعود القفل لانتظار عدم النشاط الفعلي بدل أن يقفل الشاشة أثناء العمل (ظهر في المحاكاة).
- تخطيط جديد للنافذة: شريط تنقّل جانبي (الرئيسية، الخريطة، المنحنى، الإجراءات، خطة التفتيش، الطوارئ، المراجعة، التقرير، الإدارة، المساعدة) وفي أعلاه شعار المنظومة، وشريط علوي فيه العنوان، والبحث السريع، وزر أحمر «إبلاغ عن مصدر مفقود»، والتبديل بين المظهر الفاتح والداكن، وكل القوائم (⋯)، وقائمة المستخدم (تغيير كلمة المرور، والقفل، وتسجيل الخروج، والخروج).
- يُطوى الشريط الجانبي إلى أيقونات فقط ويُعاد بزر ☰ تحت الشعار، ويتذكر البرنامج الاختيار.
- البحث السريع (Ctrl+F أو خانة البحث): اكتب جزءاً من اسم منشأة أو مدينة أو أي أمر ثم Enter. ويبقى Ctrl+K لحاسبة الفئة.
- ألوان جديدة: مظهر فاتح بأسلوب Windows 11، ومظهر داكن بأسلوب «مركز العمليات». شريط القوائم التقليدي مخفي، لكن كل القوائم موجودة تحت ⋯، وكل اختصارات لوحة المفاتيح تعمل كما كانت.
- قائمة المنشآت ولوحة التقييم أسفلها تتقاسمان الارتفاع (اسحب الفاصل)، ولوحة التقييم قابلة للتمرير. وأرقام لوحة المتابعة صارت بطاقات بزوايا دائرية.
- القوائم مرتبة حسب المهمة: ملف، المنشآت، المتابعة (التفتيش، والإجراءات، والخطة، والمراجعة الربعية)، التحليل (ماذا لو، وخطة الاستجابة)، الطوارئ، الاستيراد والتصدير (الاستيراد، وتقرير PDF، وCSV / GeoJSON / KML، وExcel)، عرض (الطبقات، والمظهر، وحجم الخط، واللغة)، الإدارة، المساعدة. الاختصارات لم تتغير.
- انتقل أمر البيانات التجريبية إلى الإدارة، ولا يعمل إلا في قاعدة بيانات فارغة، حتى لا تختلط منشآت وهمية بالسجل الحقيقي.
- أزرار تصفية سريعة فوق قائمة المنشآت (الكل، وكل مستوى خطر، وبلا مصادر، وتفتيش مستحق، والفئتان 1–2، ومهملة، ومتنقلة) مع عددها، والنقر على بطاقة في لوحة المتابعة يطبّق التصفية نفسها.
- أرقام حمراء على الشريط الجانبي: الإجراءات التصحيحية المتأخرة، والتفتيش المستحق حسب الخطة، والحوادث المفتوحة.
- أزرار للمنشأة المحددة بجانب «تفاصيل المنشأة»: لماذا؟، والتفتيش، والاستجابة، وإبلاغ فقد؛ تعمل بعد تحديد منشأة وتتبع الصلاحيات.
- عرض ← حجم الخط: عادي، أو كبير (115%)، أو أكبر (130%)، ويُحفظ على الجهاز.
- البرنامج والمثبّت وبيانات الملف في Windows وملاحظات الإصدار والدليل كلها الآن بالإصدار 0.4.0 (كانت ما زالت 0.2.0).
- لا تغيير في البيانات ولا في المنهجية ولا في قاعدة البيانات: تبقى بالإصدار 5.

## v0.3.0 — Users' notes and the quarterly OODA review (unreleased)

### English

- Send a note or suggestion from anywhere: the "✉ Note / suggestion" button in the status bar, Help › Send a Note or Suggestion (F8). Choose the type (problem, suggestion, data correction, question) and where it is about, mark it important, and optionally attach the selected facility's name. Notes stay in the database (no network) and are audited.
- Help › My Notes shows each user their notes, their status (new, under review, done, not adopted) and the administrator's answer. Administration › Notes and Suggestions lists everyone's notes for the administrator to answer, and prints or saves them as PDF for the development team (export permission, audited).
- Data › Quarterly Review (OODA) prepares the quarter's review from the register. Observe shows what changed during the quarter. Orient shows the situation now: risk levels, the very high and high facilities, and whether the method is approved. Decide lists the inspections due, the overdue actions and proposals for decision. Act shows what was done, and the previous review's decisions.
- The committee records its attendees, observations, decisions, follow-up and the next review date. The review is saved once per quarter, with its figures frozen as they were when it was saved. It can be printed or saved as PDF with a signature line (export permission, audited).
- Arabic printouts and help windows: tables now read from the right in every printout and help window, and ISO dates keep their order inside Arabic sentences.
- Database schema version 5: older versions of the program refuse the file, so upgrade every computer that shares a database together.

### العربية

- إرسال ملاحظة أو اقتراح من أي مكان، بالزر «✉ ملاحظة / اقتراح» في شريط الحالة، أو من مساعدة ← إرسال ملاحظة أو اقتراح (F8). تختار النوع (مشكلة، أو اقتراح، أو تصحيح بيانات، أو سؤال) والمكان المقصود، ويمكن تمييز الملاحظة بأنها مهمة، وإرفاق اسم المنشأة المحددة إن شئت. تُحفظ الملاحظات في قاعدة البيانات دون اتصال بالشبكة، وتُسجَّل في سجل التدقيق.
- مساعدة ← ملاحظاتي: يرى فيها كل مستخدم ملاحظاته وحالتها (جديدة، أو قيد الدراسة، أو نُفّذت، أو لم تُعتمد) ورد المدير عليها. والإدارة ← الملاحظات والاقتراحات: يرد منها المدير على ملاحظات الجميع، ويطبعها أو يحفظها PDF لفريق التطوير (بصلاحية التصدير، وتُسجَّل).
- بيانات ← المراجعة الربعية (OODA): تُعِدّ مراجعة الربع من السجل. «رصد» يعرض ما تغيّر خلال الربع. و«توجيه» يعرض الوضع الآن: مستويات الخطر، والمنشآت ذات الخطر المرتفع جداً والمرتفع، وحالة اعتماد المنهجية. و«قرار» يعرض التفتيش المستحق، والإجراءات المتأخرة، ومقترحات للقرار. و«تنفيذ» يعرض ما نُفّذ، وقرارات المراجعة السابقة.
- تسجّل اللجنة الحضور، وأهم الملاحظات، والقرارات، والمتابعة، وموعد المراجعة القادمة. تُحفظ مراجعة واحدة لكل ربع، وتبقى أرقامها كما كانت عند الحفظ. ويمكن طباعتها أو حفظها PDF مع سطر توقيع (بصلاحية التصدير، وتُسجَّل).
- المطبوعات ونوافذ المساعدة بالعربية: صارت الجداول تُقرأ من اليمين إلى اليسار في كل المطبوعات ونوافذ المساعدة، وتبقى التواريخ بترتيبها الصحيح داخل الجمل العربية.
- قاعدة البيانات بالإصدار 5: النسخ الأقدم من البرنامج ترفض فتح الملف، فحدّث كل الأجهزة التي تتشارك قاعدة البيانات معاً.

## v0.3.0 — Suggested inspection plan (unreleased)

### English

- Add Data › Suggested Inspection Plan (Ctrl+Shift+I): every facility with its last inspection, how often it should be inspected, the due date, how late or how soon, and why. Views: due now and overdue, within 30 / 90 days, within a year, or all; a city filter and grouping by city for planning trips; ring the listed facilities on the map; open a facility's inspections; print or save the plan as PDF (export permission, audited).
- Intervals follow the risk level (proposed: very high 6 months, high 12, medium 24, low 36, no sources 36) and are only ever shortened: inadequate security at most 6 months, partial security, disused sources or mobile sources in use at most 12. A facility never inspected, with overdue corrective actions or an open lost / stolen source incident is due at once.
- The intervals are set in Administration › Settings › Inspection Plan; changing them clears the method approval, like the weights.
- The dashboard alert “Not inspected for more than 12 months” becomes “Inspection due under the plan”.

### العربية

- إضافة بيانات ← خطة التفتيش المقترحة (Ctrl+Shift+I): كل منشأة مع آخر تفتيش لها، وكل كم شهراً يجب تفتيشها، والموعد المستحق، وكم تأخرت أو كم بقي، والسبب. العروض: المستحقة الآن والمتأخرة، أو خلال 30 / 90 يوماً، أو خلال سنة، أو الكل؛ مع تصفية بالمدينة وتجميع حسب المدينة لتخطيط الرحلات؛ وتحديد المنشآت المعروضة بدوائر على الخريطة؛ وفتح سجل تفتيش المنشأة؛ وطباعة الخطة أو حفظها PDF (بصلاحية التصدير، وتُسجَّل).
- المدد حسب مستوى الخطر (مقترحة: مرتفع جداً 6 أشهر، مرتفع 12، متوسط 24، منخفض 36، بلا مصادر 36) ولا تُقصَّر إلا عند الحاجة: التأمين غير الكافي بحد أقصى 6 أشهر، والتأمين الجزئي أو المصادر المهملة أو المتنقلة قيد الاستخدام بحد أقصى 12. والمنشأة التي لم تُفتَّش أبداً، أو لديها إجراءات تصحيحية متأخرة، أو حادثة مصدر مفقود / مسروق مفتوحة، مستحقة فوراً.
- تُضبط المدد من الإدارة ← الإعدادات ← خطة التفتيش، وتغييرها يلغي اعتماد المنهجية كما في الأوزان.
- تنبيه «لم تُفتَّش منذ أكثر من 12 شهراً» في لوحة المتابعة يصبح «تفتيش مستحق حسب الخطة».

## v0.3.0 — Corrective actions: follow-up and verification (unreleased)

### English

- Each inspection now has its own list of required actions instead of one text: the action, the responsible party, the due date, the status (open → in progress → done → verified by an inspector) and a note or evidence. The inspection list shows a summary such as “3 (2 open, 1 overdue)”.
- Add Data › Actions Tracker (Ctrl+Shift+J): every action across the register, most overdue first, with the days late; views for open and in progress, overdue only, done awaiting verification, or all; a filter by facility or city; quick status buttons (edit permission, audited); open the inspection; print or save the list as PDF (export permission, audited).
- Dashboard alerts count overdue actions per facility and add “Actions done, awaiting verification” for the next inspection.
- Database schema version 4: each old inspection's action text becomes one action (“actions completed” → done). Older versions of the program refuse a version-4 database.

### العربية

- لكل تفتيش الآن قائمة إجراءات مطلوبة بدل نص واحد: الإجراء، والجهة المسؤولة، والموعد، والحالة (مفتوح ← قيد التنفيذ ← أُنجز ← تحقّق منه المفتش)، وملاحظة أو دليل. وتعرض قائمة التفتيشات ملخصاً مثل «3 (2 مفتوح، 1 متأخر)».
- إضافة بيانات ← متابعة الإجراءات (Ctrl+Shift+J): كل الإجراءات في السجل، الأكثر تأخراً أولاً مع أيام التأخير؛ وعروض: المفتوحة وقيد التنفيذ، أو المتأخرة فقط، أو المنجزة بانتظار التحقق، أو الكل؛ وتصفية بالمنشأة أو المدينة؛ وأزرار سريعة لتغيير الحالة (بصلاحية التعديل، وتُسجَّل في سجل التدقيق)؛ وفتح التفتيش؛ وطباعة القائمة أو حفظها PDF (بصلاحية التصدير، وتُسجَّل).
- تعدّ تنبيهات لوحة المتابعة الإجراءات المتأخرة لكل منشأة، وتضيف «إجراءات أُنجزت بانتظار التحقق» للتفتيش القادم.
- إصدار مخطط قاعدة البيانات 4: نص الإجراءات القديم في كل تفتيش يصبح إجراءً واحداً («أُنجزت الإجراءات» ← أُنجز). ترفض الإصدارات الأقدم من البرنامج فتح قاعدة بيانات بالإصدار 4.

## v0.3.0 — Emergency: lost and stolen sources (unreleased)

### English

- Add an Emergency menu. “Report a Lost or Stolen Source” (analysts and administrators) records the source, lost or stolen, when it was discovered, its last known location (the facility, the last field location of a mobile source, typed coordinates or a point picked on the map), the circumstances and who was informed.
- While any incident is open the program is in emergency mode: a red banner across the main window (source, category today, time since discovery), a pulsing red marker at the last known location on the map (hover card, right-click menu), and an “EMERGENCY” group at the top of the dashboard alerts.
- A lost or stolen source no longer counts in its facility's assessment (it is not there any more); the report can also record that the facility has had security incidents, which raises its likelihood. Its status is locked in the facility window and changes only by closing the incident.
- Incidents register: every incident with its state, the response plan from the last known location, and the incident sheet. Only an administrator closes an incident: the source was found (where, and its status after recovery) or it is written off; a note is required.
- Incident sheet (print or PDF, export permission, coordinate precision choice, “for official use only” header, audited): the source and its category today, the last known location, instructions for the police and first responders, the safety cordons, and what the source may look like.
- Database schema version 3 (incidents table). Older versions of the program refuse a version-3 database instead of mishandling lost or stolen sources: upgrade every computer sharing a database together.

### العربية

- إضافة قائمة «طوارئ». يسجّل أمر «الإبلاغ عن فقد أو سرقة مصدر» (للمحلل والمدير): المصدر، وهل فُقد أم سُرق، ووقت الاكتشاف، وآخر موقع معروف (موقع المنشأة، أو آخر موقع ميداني للمصدر المتنقل، أو إحداثيات تُكتب، أو نقطة تُختار من الخريطة)، والظروف، والجهات التي أُبلغت.
- ما دامت هناك حادثة مفتوحة يبقى البرنامج في وضع الطوارئ: شريط أحمر أعلى النافذة (المصدر، وفئته اليوم، والوقت منذ الاكتشاف)، وعلامة حمراء نابضة عند آخر موقع معروف على الخريطة (بطاقة عند المرور وقائمة بالزر الأيمن)، ومجموعة «طوارئ» في أعلى تنبيهات لوحة المتابعة.
- المصدر المفقود أو المسروق لا يُحسب في تقييم منشأته (لم يعد فيها)، ويمكن أن يسجّل البلاغ أن المنشأة تعرّضت لحوادث أمنية فترتفع درجة الاحتمال. وتُقفل حالته في نافذة المنشأة ولا تتغير إلا بإغلاق الحادثة.
- سجل الحوادث: كل الحوادث بحالتها، وخطة الاستجابة من آخر موقع معروف، وورقة الحادث. لا يُغلق الحادثة إلا المدير: عُثر على المصدر (أين، وحالته بعد استرجاعه) أو شُطب نهائياً، مع ملاحظة إلزامية.
- ورقة الحادث (طباعة أو PDF، بصلاحية التصدير، مع اختيار دقة الإحداثيات وترويسة «للاستخدام الرسمي فقط»، وتُسجَّل في سجل التدقيق): المصدر وفئته اليوم، وآخر موقع معروف، وتعليمات للشرطة والمستجيبين الأوائل، وأطواق السلامة، وكيف قد يبدو المصدر.
- إصدار مخطط قاعدة البيانات 3 (جدول الحوادث). ترفض الإصدارات الأقدم من البرنامج فتح قاعدة بيانات بالإصدار 3 بدل أن تسيء التعامل مع المصادر المفقودة أو المسروقة: حدّث كل الأجهزة التي تشترك في قاعدة بيانات واحدة معاً.

## v0.3.0 — Help: risk method and IAEA references (unreleased)

### English

- Replace the short Methodology note with a “How is the risk score calculated?” window (Help menu): the four steps in plain words, tables built from the weights in use, three worked examples on fictional facilities, and whether the weights are approved by the technical committee or still proposed.
- Add “Why this level?” for every facility (right-click on the map or list, or the tab in the Facility Details window): each point of the consequence and likelihood, the clamping to 1–5, the level range, and which simple change would lower the score. It is also printed with the facility card. A new core function explains the calculation term by term, and a test checks it against the scoring for every combination of settings.
- Add Help › How are sources categorized?: what the categories are for, the D-value, the A/D ratio, the category table with meanings and typical devices, the activity limits of every category for common radionuclides and those in the register (TBq and Ci), and the points to remember (decay, facility sum, disused sources).
- Add Help › Category calculator (Ctrl+K): enter a source as written on its certificate (radionuclide, activity and unit, reference date) to see its activity today, A/D, category, and the date on which decay takes it to the next lower category.
- Add Help › IAEA references: the six publications behind the method, opened from the program's References folder, then from a References folder next to the database, or else from the IAEA website.
- The installer offers the references as an optional component (selected by default). The build copies them from a local folder; they are never stored in the repository.

### العربية

- استبدال ملاحظة «المنهجية» القصيرة بنافذة «كيف تُحسب درجة الخطر؟» (قائمة المساعدة): الخطوات الأربع بكلمات بسيطة، وجداول مبنية من الأوزان المستخدمة فعلاً، وثلاثة أمثلة محلولة على منشآت وهمية، وبيان هل اعتمدت اللجنة الفنية الأوزان أم ما زالت مقترحة.
- إضافة «لماذا هذا المستوى؟» لكل منشأة (زر الفأرة الأيمن على الخريطة أو الجدول، أو تبويب في نافذة تفاصيل المنشأة): كل نقطة من العواقب والاحتمالية، والحصر بين 1 و5، ونطاق المستوى، وأي تغيير بسيط يخفض الدرجة. ويُطبع أيضاً مع بطاقة المنشأة. دالة جديدة تشرح الحساب بنداً بنداً، ويتحقق اختبار من مطابقتها للتقييم في كل تركيبات الإعدادات.
- إضافة المساعدة ← كيف تُقسَّم المصادر إلى فئات؟: فائدة الفئات، وقيمة D، ونسبة A/D، وجدول الفئات بمعانيها وأمثلة الأجهزة، وحدود النشاط لكل فئة للنظائر الشائعة والموجودة في السجل (بوحدة TBq والكوري)، ونقاط مهمة (التحلل، والجمع على مستوى المنشأة، والمصادر المهملة).
- إضافة المساعدة ← حاسبة الفئة (Ctrl+K): أدخل المصدر كما في شهادته (النظير والنشاط ووحدته وتاريخ المرجع) لترى نشاطه اليوم ونسبة A/D وفئته، والتاريخ الذي ينزل فيه بالتحلل إلى الفئة الأدنى.
- إضافة المساعدة ← مراجع الوكالة الدولية للطاقة الذرية: المنشورات الست التي بُنيت عليها الطريقة، تُفتح من مجلد References في مجلد البرنامج، ثم من مجلد References بجانب قاعدة البيانات، وإلا فمن موقع الوكالة.
- يعرض المثبّت المراجعَ كمكوّن اختياري (مختار افتراضياً). يُنسخها البناء من مجلد محلي، ولا تُحفظ أبداً في المستودع.

## v0.3.0 — Interface polish (unreleased)

### English

- Add a show/hide eye to every password field (login, new account, change password, admin reset, unlock). The password is hidden again when the field is cleared or the window closes.
- Add a maximize button to the large dialogs (users, audit log, facility, history, register, settings, backup, response, what-if, overlays).
- Give the login window minimize and maximize buttons; when maximized it shows a softly blurred map of Libya (public geography only, no facilities or sources) behind a centred login card.
- Show a short facility card when the mouse rests on a facility on the map (level, category, sources, last inspection); the coordinate read-out is hidden over a facility so the two do not overlap. The mouse now catches a facility within a wider circle around its dot, and the card appears at once.
- Add a Facility Details window (right-click a facility on the map or in the list, the Details button under the assessment, or Ctrl+D) with everything about the facility, a maximize button, Print and Save as PDF. Printing is guarded like an export: export permission, a coordinate precision choice (rounded by default, surroundings recalculated at the printed position), an official-use marking with the user and time, and an audit entry for every print or PDF.
- Add a map button (and View menu item, Ctrl+0) that returns the map to the whole of Libya after zooming.
- Escape facility names and cities shown in the details panel.

### العربية

- إضافة زر العين لإظهار أو إخفاء كلمة المرور في كل حقولها (الدخول، الحساب الجديد، تغيير كلمة المرور، إعادة تعيين المدير، فك القفل). تعود كلمة المرور مخفية عند مسح الحقل أو إغلاق النافذة.
- إضافة زر التكبير إلى النوافذ الكبيرة (المستخدمون، سجل التدقيق، المنشأة، السجل التاريخي، السجل الوطني، الإعدادات، النسخ الاحتياطي، الاستجابة، ماذا لو، الطبقات).
- إضافة زري التصغير والتكبير لنافذة الدخول؛ عند التكبير تظهر خريطة ليبيا مموهة قليلاً (جغرافيا عامة فقط دون منشآت أو مصادر) خلف بطاقة الدخول في الوسط.
- عرض بطاقة مختصرة للمنشأة عند وقوف المؤشر عليها في الخريطة (المستوى، والفئة، والمصادر، وآخر تفتيش)، مع إخفاء مربع الإحداثيات فوق المنشأة حتى لا يتداخلا. صار المؤشر يلتقط المنشأة ضمن دائرة أوسع حول النقطة، وتظهر البطاقة فوراً.
- إضافة نافذة «تفاصيل المنشأة» (زر الفأرة الأيمن على المنشأة في الخريطة أو الجدول، أو زر التفاصيل تحت التقييم، أو Ctrl+D) فيها كل بيانات المنشأة وزر تكبير وطباعة وحفظ PDF. تُعامل الطباعة كالتصدير: تحتاج صلاحية التصدير، ويُختار قبلها مستوى دقة الإحداثيات (مقرّبة افتراضياً مع إعادة حساب المحيط عند الموقع المطبوع)، وتحمل الورقة عبارة «للاستخدام الرسمي فقط» واسم المستخدم والوقت، وتُسجَّل كل طباعة أو ملف PDF في سجل التدقيق.
- إضافة زر على الخريطة (وأمر في قائمة العرض، Ctrl+0) يعيد الخريطة لعرض ليبيا كاملة بعد التكبير أو التصغير.
- معالجة أسماء المنشآت والمدن قبل عرضها في لوحة التفاصيل حتى لا تُفسَّر كتنسيق.

## v0.3.0 — P4 features (unreleased)

### English

- Add a spatial-export precision choice, defaulting to 0.01° rounding, with exact/rounded policy recorded in the audit log and spatial statistics calculated at the exported coordinates.
- Retain facilities with no sources as neutral, editable register entries while excluding them from operational risk rankings, charts and ranked exports. Keep approved numerical scoring unchanged pending the recorded methodology TODO.
- Add a bilingual data-quality dashboard card for approximate locations, assumed import values, missing/old inspections, and reference dates older than 20 half-lives.

### العربية

- إضافة اختيار دقة التصدير المكاني مع التقريب الافتراضي إلى 0.01° وتسجيل اختيار الدقة في سجل التدقيق وحساب الإحصاءات المكانية عند الإحداثيات المصدرة.
- إبقاء المنشآت دون مصادر كسجلات محايدة قابلة للتحرير مع استبعادها من ترتيب المخاطر والمخططات والتصدير المرتب، والإبقاء على الحسابات المعتمدة دون تغيير حتى حسم ملاحظة المنهجية المسجلة.
- إضافة بطاقة ثنائية اللغة لجودة البيانات تعرض المواقع التقريبية وقيم الاستيراد المفترضة والتفتيش الغائب أو القديم وتواريخ المرجع الأقدم من 20 عمر نصف.

## v0.3.0 — P3 engineering quality (unreleased)

### English

- Add synchronized package metadata, a command-line entry point, and pinned Windows executable-build dependencies with environment checks.
- Add scoped Ruff lint/format checks and mypy validation; extend the existing Windows CI with those checks and coverage artifacts.
- Add offscreen Qt smoke tests for login, facility editing, list/map updates, read-only permissions, and idle lock.
- Split menus, session handling, and import/export commands out of the main window while preserving behavior and cached map painting.
- Report line and branch coverage in terminal, HTML, XML, and JSON formats; close test-owned database connections explicitly.

### العربية

- إضافة بيانات الحزمة المتزامنة وأمر تشغيل وتثبيت إصدارات اعتماديات بناء البرنامج التنفيذي على Windows مع فحص بيئة البناء.
- إضافة فحص Ruff للتنسيق والأخطاء وفحص mypy للأنواع ضمن الوحدات المحددة، وتوسيع اختبارات Windows الآلية وتقارير التغطية.
- إضافة اختبارات Qt دون شاشة لتسجيل الدخول وتحرير المنشآت وتحديث القائمة والخريطة وصلاحيات القراءة فقط والقفل عند الخمول.
- فصل القوائم وإدارة الجلسات وأوامر الاستيراد والتصدير عن النافذة الرئيسية مع الحفاظ على السلوك والرسم المؤقت للخريطة.
- توفير تغطية الأسطر والفروع بصيغ الطرفية وHTML وXML وJSON وإغلاق اتصالات قواعد بيانات الاختبار صراحةً.

## v0.3.0 — P2 security hardening (unreleased)

### English

- Add a SHA-256 audit chain, one-time legacy backfill, and an administrator verification action.
- Raise new-account scrypt cost to N=2^17; upgrade older credentials on successful writable login without changing existing passwords.
- Reject common passwords and passwords matching the username when creating or changing credentials.
- Persist per-account retry delays across restarts and transfer queued failures into the encrypted audit log after writable authentication.
- Add ordered, transactional schema migrations while preserving existing source IDs and support for older encrypted files. Read-only sessions defer persistent changes.
- The audit-chain trigger is kept per connection, never saved in the file, so a computer still on an older version can open an upgraded database; entries it writes are reported by the verification as unhashed. Upgrade every computer that shares a database together.

### العربية

- إضافة سلسلة تجزئة SHA-256 لسجل التدقيق، وتهيئة السجلات القديمة مرة واحدة، وأمر تحقق للمدير.
- رفع تكلفة scrypt للحسابات الجديدة إلى N=2^17 وترقية بيانات الاعتماد القديمة عند الدخول الناجح القابل للكتابة دون تغيير كلمات المرور الحالية.
- رفض كلمات المرور الشائعة أو المطابقة لاسم المستخدم عند إنشاء بيانات الاعتماد أو تغييرها.
- حفظ فترات تأخير محاولات الدخول لكل حساب عبر إعادة التشغيل ونقل المحاولات الفاشلة إلى سجل التدقيق المشفر بعد المصادقة القابلة للكتابة.
- إضافة ترحيلات مرتبة وذرية للمخطط مع الحفاظ على معرّفات المصادر وفتح الملفات المشفرة القديمة؛ تؤجل جلسات القراءة فقط التغييرات الدائمة.
- يبقى مُطلِق سلسلة التدقيق داخل الاتصال ولا يُحفظ في الملف، فيستطيع جهاز ما زال على نسخة أقدم فتح قاعدة بيانات مُرقّاة، وتظهر السجلات التي يكتبها في أمر التحقق كسجلات بلا تجزئة. حدّث كل الأجهزة التي تتشارك قاعدة بيانات واحدة معاً.

## v0.3.0 — P1 hardening (unreleased)

### English

- Preserve unsaved edits after failed saves, with a status indicator, retry, encrypted copy recovery, and close/logout guards.
- When leaving (close or log out) with unsaved edits, they can also be discarded after a confirmation.
- Refresh shared-file locks atomically (retrying while Windows holds the file open) and refuse to take over unreadable locks.
- Preserve source row IDs and serial-less edit history; make bulk imports transactional.
- Share input validation across editing and imports; show assumed import values per row and retain them in facility notes.
- Load older risk configurations with defaults, warn about unknown keys, and validate integer ranges and ascending thresholds.
- Keep the encrypted file format, risk methodology, D-values, and default weights unchanged.

### العربية

- الاحتفاظ بالتعديلات غير المحفوظة عند فشل الحفظ، مع مؤشر للحالة وإعادة المحاولة وحفظ نسخة مشفرة والحماية عند الإغلاق وتسجيل الخروج.
- عند الخروج (الإغلاق أو تسجيل الخروج) مع وجود تعديلات غير محفوظة، يمكن أيضاً تجاهلها بعد التأكيد.
- تحديث قفل الملف المشترك بصورة ذرّية (مع إعادة المحاولة حين يكون الملف مفتوحاً في Windows) ومنع الاستيلاء على الأقفال التي تتعذر قراءتها.
- تثبيت معرّفات المصادر وتاريخ تعديل المصادر دون أرقام تسلسلية، وتنفيذ الاستيراد الجماعي ضمن معاملة واحدة.
- توحيد التحقق من المدخلات بين التحرير والاستيراد، وعرض القيم المفترضة لكل صف وتوثيقها في ملاحظات المنشأة.
- تحميل إعدادات المخاطر القديمة بالقيم الافتراضية، وتسجيل تحذير للمفاتيح غير المعروفة، والتحقق من نطاقات الأعداد الصحيحة وترتيب الحدود.
- الإبقاء على صيغة الملف المشفر ومنهجية المخاطر وقيم D والأوزان الافتراضية دون تغيير.
