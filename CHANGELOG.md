# Changelog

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
