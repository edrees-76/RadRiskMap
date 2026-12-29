"""Build the user manuals: docs/manual_{ar,en}.html and docs/RadRiskMap_User_Manual_{AR,EN}.pdf.

    python docs/tools/make_screenshots.py      # once, or after UI changes
    python docs/tools/build_manual.py [ar|en ...] [--html-only]

Sources: docs/tools/src/manual_{ar,en}.html (body only, with {{PLACEHOLDERS}}).  The shortcut
table, version and library size come from the code.

PDF: printed by headless Chrome (correct Arabic shaping, bidi and RTL tables, and @page margin
boxes for page numbers).  Two passes: the first finds the page of every chapter (invisible
markers), the second fills the table-of-contents page numbers.  PDF bookmarks and metadata are
added with PyMuPDF.
"""
from __future__ import annotations

import argparse
import base64
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
TOOLS = DOCS / "tools"
sys.path.insert(0, str(ROOT))

from radriskmap import __version__  # noqa: E402
from radriskmap.core.nuclides import NUCLIDES  # noqa: E402

PDF_NAMES = {"ar": "RadRiskMap_User_Manual_AR.pdf", "en": "RadRiskMap_User_Manual_EN.pdf"}
CHROME = [os.environ.get("RRM_CHROME", ""),
          r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
          r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
          # per-user installs
          os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
          os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "Application", "msedge.exe")]

T = {
    "en": {"title": "RadRiskMap — User Manual", "sub": "National Radiological Risk Map — Libya",
           "toc": "Contents", "by": "Designed & developed by", "page": "Page", "of": "of",
           "footer": "RadRiskMap {v} — User Manual", "ver": "Version {v}", "date": "Edition {d}",
           "org": "Prepared for the Nuclear Security Support Office — Atomic Energy Establishment"},
    "ar": {"title": "RadRiskMap — دليل المستخدم", "sub": "الخريطة الوطنية للمخاطر الإشعاعية — ليبيا",
           "toc": "المحتويات", "by": "تصميم وتطوير", "page": "صفحة", "of": "من",
           "footer": "RadRiskMap {v} — دليل المستخدم", "ver": "الإصدار {v}", "date": "طبعة {d}",
           "org": "أُعدّ لمكتب دعم الأمن النووي — مؤسسة الطاقة الذرية"},
}

CAPTIONS = {
    "create_admin": ("Creating the administrator account on first start", "إنشاء حساب المدير عند التشغيل الأول"),
    "login": ("Log-in: list of users and “Remember me”", "تسجيل الدخول: قائمة المستخدمين و«تذكّرني»"),
    "main": ("Main window with the demo facilities", "النافذة الرئيسية بالمنشآت التجريبية"),
    "palette": ("Quick search: facilities and commands in one box (Ctrl+F)",
                "البحث السريع: المنشآت والأوامر في مربع واحد (Ctrl+F)"),
    "facility_dialog": ("Facility and its radioactive sources", "بيانات المنشأة ومصادرها المشعة"),
    "map_cursor": ("Grid, city names and the cursor read-out", "الشبكة وأسماء المدن وبيانات المؤشر"),
    "map_population": ("Population density layer", "طبقة الكثافة السكانية"),
    "sites": ("Sensitive sites and nearest response facilities around a facility",
              "المرافق الحساسة وأقرب جهات الاستجابة حول منشأة"),
    "overlay_map": ("Imported dose contours on the map (synthetic sample)",
                    "منحنيات جرعة مستوردة على الخريطة (عيّنة تدريبية)"),
    "overlay_dialog": ("Imported layers: people, sensitive sites and facilities inside each contour",
                       "الطبقات المستوردة: السكان والمرافق الحساسة والمنشآت داخل كل منحنى"),
    "cordon": ("Suspected RDD cordon (400 m) around a facility", "طوق اشتباه بقنبلة قذرة (400 م) حول منشأة"),
    "farmer": ("Farmer curve with every facility", "منحنى Farmer وعليه جميع المنشآت"),
    "register_import": ("Importing an external register: column matching and preview",
                        "استيراد سجل خارجي: مطابقة الأعمدة والمعاينة"),
    "import_review": ("Checking a file before anything is imported", "مراجعة الملف قبل استيراد أي شيء"),
    "rais_page": ("The RAIS+ page: from RAIS+ to your register, and from your register to RAIS+",
                  "صفحة RAIS+: من RAIS+ إلى سجلك، ومن سجلك إلى RAIS+"),
    "rais_import": ("Import from RAIS+: the third facility waits for its town (fictional data)",
                    "الاستيراد من RAIS+: المنشأة الثالثة تنتظر اختيار مدينتها (بيانات وهمية)"),
    "rais_town": ("Choosing the town of a facility", "اختيار مدينة المنشأة"),
    "rais_changes": ("An import some weeks later: changes in RAIS+, one of them also here (fictional data)",
                     "استيراد بعد عدة أسابيع: تغييرات في RAIS+، أحدها تغيّر عندك أيضاً (بيانات وهمية)"),
    "rais_by_hand": ("“Not in RAIS+ yet”: what is entered by hand", "«ليس في RAIS+ بعد»: ما يُدخَل باليد"),
    "backup": ("Backup settings and backups in the folder", "إعدادات النسخ الاحتياطي والنسخ الموجودة"),
    "users": ("User management", "إدارة المستخدمين"),
    "main_dark": ("Dark mode", "الوضع الداكن"),
    "dashboard": ("Dashboard: summary and alerts", "لوحة المتابعة: الملخص والتنبيهات"),
    "inspections": ("Inspection log of a facility", "سجل التفتيش لمنشأة"),
    "history": ("Source history and field locations of a mobile source", "تاريخ المصادر ومواقع مصدر متنقل"),
    "whatif": ("What-if analysis of one facility", "تحليل ماذا لو لمنشأة واحدة"),
    "whatif_ranking": ("Facilities ranked by the gain of each improvement", "ترتيب المنشآت حسب فائدة كل تحسين"),
    "settings_weights": ("Assessment weights and the committee approval", "أوزان التقييم واعتماد اللجنة"),
    "settings_place": ("Settings: the place of the database", "الإعدادات: مكان قاعدة البيانات"),
    "settings_security": ("Security settings: automatic lock", "إعدادات الأمان: القفل التلقائي"),
    "settings_calls": ("Telephone numbers for the incident sheet (fictional numbers)",
                       "أرقام الاتصال التي تُطبع في ورقة الحادث (أرقام وهمية)"),
    "map_roads": ("Main roads layer", "طبقة الطرق الرئيسية"),
    "response_dialog": ("Response plan: responders by road and staging points", "خطة الاستجابة: جهات الاستجابة بالطريق ونقاط التمركز"),
    "response_map": ("Response plan on the map (wind from the west)", "خطة الاستجابة على الخريطة (رياح من الغرب)"),
    "audit": ("Audit log", "سجل التدقيق"),
    "details": ("Facility details window", "نافذة تفاصيل المنشأة"),
    "why": ("“Why this level?”: the score step by step", "«لماذا هذا المستوى؟»: الدرجة خطوة بخطوة"),
    "export_options": ("Choosing coordinate precision before printing or exporting",
                       "اختيار دقة الإحداثيات قبل الطباعة أو التصدير"),
    "help_method": ("Help: how the risk score is calculated", "المساعدة: كيف تُحسب درجة الخطر"),
    "help_categories": ("Help: how sources are categorized", "المساعدة: كيف تُصنَّف المصادر"),
    "help_calculator": ("Category calculator", "حاسبة الفئة"),
    "references": ("IAEA references", "مراجع الوكالة الدولية"),
    "actions": ("Corrective actions tracker", "متابعة الإجراءات التصحيحية"),
    "plan": ("Suggested inspection plan", "خطة التفتيش المقترحة"),
    "plan_map": ("Facilities of the plan ringed on the map", "منشآت الخطة محددة بدوائر على الخريطة"),
    "settings_plan": ("Inspection intervals in the settings", "مدد التفتيش في الإعدادات"),
    "note_send": ("Sending a note or suggestion", "إرسال ملاحظة أو اقتراح"),
    "note_register": ("Notes and suggestions: the administrator's answers", "الملاحظات والاقتراحات: ردود المدير"),
    "review": ("Quarterly OODA review", "المراجعة الربعية (OODA)"),
    "report_page": ("The Reports page: the reports on top, the choices at the side, the preview (fictional data)",
                    "صفحة التقارير: التقارير في الأعلى، والاختيارات في الجانب، والمعاينة (بيانات وهمية)"),
    "report_inventory": ("Inventory of the sources in medical facilities (fictional data)",
                         "جرد المصادر في المنشآت الطبية (بيانات وهمية)"),
    "report_inspections": ("Inspections and actions of this year (fictional data)",
                           "التفتيش والإجراءات في السنة الحالية (بيانات وهمية)"),
    "report_changes": ("Period report: this quarter and the period before it (fictional data)",
                       "تقرير الفترة: الربع الحالي والفترة السابقة (بيانات وهمية)"),
    "report_facility": ("The file of one facility (fictional data)", "ملف منشأة واحدة (بيانات وهمية)"),
    "report_options": ("Ctrl+P: choosing what the national report holds", "Ctrl+P: اختيار محتوى التقرير الوطني"),
    "incident_report": ("Reporting a lost or stolen source", "الإبلاغ عن مصدر مفقود أو مسروق"),
    "emergency": ("Emergency mode: red banner and pulsing marker", "وضع الطوارئ: الشريط الأحمر والعلامة النابضة"),
    "incidents": ("Incidents register", "سجل الحوادث"),
    "dashboard_v3": ("Dashboard with an emergency and follow-up alerts", "لوحة المتابعة مع حالة طوارئ وتنبيهات المتابعة"),
}
SMALL = {"create_admin", "login", "users", "note_send", "palette", "rais_town"}
TINY = {"export_options", "report_options"}

SHORTCUTS = [
    ("Ctrl + F", "Quick search for a facility or a command", "البحث السريع عن منشأة أو أمر"),
    ("Ctrl + N", "Add facility", "إضافة منشأة"),
    ("Ctrl + M", "Add a facility by clicking on the map (Esc cancels)", "إضافة منشأة بالنقر على الخريطة (Esc للإلغاء)"),
    ("Ctrl + E / double-click", "Edit the selected facility", "تعديل المنشأة المختارة"),
    ("Delete", "Delete the selected facility", "حذف المنشأة المختارة"),
    ("Ctrl + D", "Details of the selected facility", "تفاصيل المنشأة المختارة"),
    ("Ctrl + Shift + F", "Zoom the map to the selected facility", "تقريب الخريطة إلى المنشأة المختارة"),
    ("Ctrl + 0", "Show all of Libya on the map", "عرض ليبيا كاملة على الخريطة"),
    ("Ctrl + I", "Import from Excel", "استيراد من Excel"),
    ("Ctrl + R", "Import an external register (Excel / CSV)", "استيراد سجل خارجي (Excel / CSV)"),
    ("Ctrl + Shift + R", "Import from RAIS+", "استيراد من RAIS+"),
    ("Ctrl + H", "Import a layer (HotSpot / KML / GeoJSON)", "استيراد طبقة (HotSpot / KML / GeoJSON)"),
    ("Ctrl + Shift + H", "Imported layers", "الطبقات المستوردة"),
    ("Ctrl + J", "Inspections of the selected facility", "سجل التفتيش للمنشأة المختارة"),
    ("Ctrl + Shift + J", "Corrective actions tracker", "متابعة الإجراءات التصحيحية"),
    ("Ctrl + Shift + I", "Suggested inspection plan", "خطة التفتيش المقترحة"),
    ("Ctrl + Y", "Source history", "تاريخ المصادر"),
    ("Ctrl + W", "What-if analysis", "تحليل ماذا لو"),
    ("Ctrl + G", "Response plan (roads, staging points)", "خطة الاستجابة (الطرق ونقاط التمركز)"),
    ("Ctrl + P", "Save the national report as PDF", "حفظ التقرير الوطني PDF"),
    ("Ctrl + O", "Open database", "فتح قاعدة بيانات"),
    ("Ctrl + L", "Log out", "تسجيل الخروج"),
    ("Ctrl + Shift + L", "Lock now (the password is asked again)", "قفل الآن (تُطلب كلمة المرور مجدداً)"),
    ("Ctrl + Q", "Exit", "خروج"),
    ("Ctrl + K", "Category calculator", "حاسبة الفئة"),
    ("F1", "User manual in the interface language", "دليل المستخدم بلغة الواجهة"),
    ("F8", "Send a note or suggestion", "إرسال ملاحظة أو اقتراح"),
    ("Mouse wheel / drag", "Zoom / pan the map", "تكبير وتصغير / تحريك الخريطة"),
]


def _img_uri(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def figure(lang: str, name: str) -> str:
    p = DOCS / "images" / lang / f"{name}.png"
    cap = CAPTIONS.get(name, ("", ""))[0 if lang == "en" else 1]
    cls = " class='small'" if name in SMALL else " class='tiny'" if name in TINY else ""
    return f"<figure{cls}><img src='{_img_uri(p)}' alt='{name}'><figcaption>{cap}</figcaption></figure>"


def shortcuts(lang: str) -> str:
    return "\n".join(f"<tr><td class='keys ltr'>{k}</td><td>{en if lang == 'en' else ar}</td></tr>"
                     for k, en, ar in SHORTCUTS)


def build_html(lang: str, pages: dict[str, int] | None = None) -> str:
    t = T[lang]
    body = (TOOLS / "src" / f"manual_{lang}.html").read_text(encoding="utf-8")
    body = re.sub(r"\{\{IMG:(\w+)\}\}", lambda m: figure(lang, m.group(1)), body)
    body = body.replace("{{VERSION}}", __version__).replace("{{NUCLIDES}}", str(len(NUCLIDES)))
    body = body.replace("{{SHORTCUTS}}", shortcuts(lang))
    if lang == "ar":  # the plus sign stays behind the name inside an Arabic text
        body = body.replace("RAIS+", "<bdi>RAIS+</bdi>")
    # numeric cells (≥ 1000, 5 – 6, 30 m ...) read left to right even in the Arabic manual
    # (cells with Arabic words, like "6 months", keep the direction of the page)
    body = re.sub(r'<td class="c">(?=[^<\u0600-\u06FF]*<)', '<td class="c" dir="ltr">', body)
    # invisible page markers + table of contents from the chapters
    heads = re.findall(r'<h2 id="(\w+)">(.*?)</h2>', body)
    body = re.sub(r'<h2 id="(\w+)">', lambda m: f'<h2 id="{m.group(1)}"><span class="mk">@@{m.group(1)}@@</span>', body)
    toc = "".join(
        f"<li class='toc2'><a href='#{i}'><span>{h}</span><span class='dots'></span>"
        f"<span class='pg'>{(pages or {}).get(i, '')}</span></a></li>" for i, h in heads)
    css = (TOOLS / "manual.css").read_text(encoding="utf-8")
    css = css.replace("--navy: #1f4e79", "--navy: #0B3D63")
    css = css.replace("{{FOOTER}}", t["footer"].format(v=__version__)).replace("{{PAGE}}", t["page"]) \
             .replace("{{OF}}", t["of"])
    logo = _img_uri(ROOT / "radriskmap" / "gui" / "assets" / "logo_full.png")
    mark = _img_uri(ROOT / "radriskmap" / "gui" / "assets" / "designer_logo.png")
    cover = (f"<section class='cover'><img class='logo' src='{logo}' alt='RadRiskMap'>"
             f"<h1>{t['title']}</h1><p class='sub'>{t['sub']}</p>"
             f"<span class='ver'>{t['ver'].format(v=__version__)}</span>"
             f"<div class='designer'><span class='by'>{t['by']}</span><img src='{mark}' alt='EFH'>"
             f"<span class='name'>Edrees F. Hery</span></div>"
             f"<p class='meta'>{t['org']}<br>{t['date'].format(d=date.today().strftime('%Y-%m'))}</p></section>")
    direction = "rtl" if lang == "ar" else "ltr"
    return (f"<!doctype html><html lang='{lang}' dir='{direction}'><head><meta charset='utf-8'>"
            f"<title>{t['title']}</title><style>{css}</style></head><body class='{lang}'>{cover}"
            f"<nav class='toc'><h2 class='toc-title'>{t['toc']}</h2><ol>{toc}</ol></nav>{body}</body></html>")


def chrome() -> str:
    for c in CHROME:
        if c and Path(c).is_file():
            return c
    raise SystemExit("Chrome or Edge is needed to print the PDF (set RRM_CHROME).")


def print_pdf(html_path: Path, pdf_path: Path) -> None:
    # a stale PDF must never pass for a fresh one
    pdf_path.unlink(missing_ok=True)
    # Edge may hand the job to a detached process and return at once, and may still hold its
    # profile files for a moment after printing: wait for a complete, stable file
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
        subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={prof}", f"--print-to-pdf={pdf_path}", html_path.as_uri()],
                       check=True, capture_output=True, timeout=180)
        last, deadline = -1, time.monotonic() + 180
        while time.monotonic() < deadline:
            size = pdf_path.stat().st_size if pdf_path.exists() else -1
            if size > 0 and size == last:
                return
            last = size
            time.sleep(2)
    raise SystemExit(f"The browser did not write {pdf_path.name}.")


def chapter_pages(pdf_path: Path) -> dict[str, int]:
    import pymupdf
    pages = {}
    with pymupdf.open(pdf_path) as doc:
        for i, page in enumerate(doc, start=1):
            for m in re.findall(r"@@(\w+)@@", page.get_text()):
                pages.setdefault(m, i)
    return pages


def finish_pdf(pdf_path: Path, lang: str, html: str, pages: dict[str, int]) -> None:
    import pymupdf
    heads = re.findall(r'<h2 id="(\w+)"><span class="mk">@@\w+@@</span>(.*?)</h2>', html)
    tmp = pdf_path.with_suffix(".tmp.pdf")
    with pymupdf.open(pdf_path) as doc:
        doc.set_toc([[1, re.sub(r"<[^>]+>", "", h), pages[i]] for i, h in heads if i in pages])
        doc.set_metadata({"title": T[lang]["title"], "author": "Edrees F. Hery",
                          "subject": T[lang]["sub"], "creator": f"RadRiskMap {__version__}"})
        doc.save(tmp, garbage=3, deflate=True)
    os.replace(tmp, pdf_path)


def build(lang: str, html_only: bool) -> None:
    html_path = DOCS / f"manual_{lang}.html"
    pdf_path = DOCS / PDF_NAMES[lang]
    html_path.write_text(build_html(lang), encoding="utf-8")
    if html_only:
        print(html_path.relative_to(ROOT))
        return
    print_pdf(html_path, pdf_path)                      # pass 1: where does each chapter start?
    pages = chapter_pages(pdf_path)
    html = build_html(lang, pages)
    html_path.write_text(html, encoding="utf-8")
    print_pdf(html_path, pdf_path)                      # pass 2: with page numbers in the contents
    finish_pdf(pdf_path, lang, html, pages)
    import pymupdf
    with pymupdf.open(pdf_path) as doc:
        print(f"{pdf_path.relative_to(ROOT)}: {doc.page_count} pages, chapters {pages}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("langs", nargs="*", default=["ar", "en"])
    ap.add_argument("--html-only", action="store_true")
    a = ap.parse_args()
    for lang in a.langs:
        build(lang, a.html_only)
