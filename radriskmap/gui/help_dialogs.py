"""Help: how the risk score is calculated, why a facility has its level, and the IAEA references.

The tables are built from the RiskConfig in use, so they always show the weights the
program is really applying (including any change approved by the technical committee).
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QWidget)

from ..core.model import Facility, Source
from ..core.risk import LEVELS, RiskConfig, explain, what_if
from .forms import close_button, form_card, form_layout
from .i18n import enum, fmt_ad, language, level, rtl_html
from .pages import plain_table, scaled
from .risk_gauge import gauge_html
from .widgets import ResizableDialog

# ------------------------------------------------------------------ text
_T = {
    "en": {
        "m_title": "How is the risk score calculated?",
        "m_intro": "Every facility gets a score from 2 to 10:<br><b>Score = Consequence (1–5) + Likelihood (1–5)</b>"
                   "<br><b>Consequence</b> answers “how bad would it be if the source got out of control?”; "
                   "<b>Likelihood</b> answers “how likely is it to get out of control?”. "
                   "The score then gives the risk level.",
        "m_s1": "Step 1 — How much radioactive material? (A/D and category)",
        "m_s1_text": "For each source: activity today ÷ its <b>D-value</b> (the quantity the IAEA considers "
                     "dangerous). The results of all sources at the facility are added: this is <b>A/D</b>. "
                     "Example: A/D = 2 means twice a dangerous quantity. The activity is corrected for decay "
                     "to today's date. A/D gives the IAEA category (RS-G-1.9):",
        "m_cat": "Category", "m_ad": "A/D", "m_meaning": "Meaning",
        "m_cat_ranges": ["1000 or more", "10 to 1000", "1 to 10", "0.01 to 1", "less than 0.01"],
        "m_cat_desc": ["Extremely dangerous", "Very dangerous", "Dangerous", "Unlikely to be dangerous",
                       "Most unlikely to be dangerous"],
        "m_s2": "Step 2 — Consequence C",
        "m_s2_text": "Points for the category, plus or minus points for the surroundings and for dispersible "
                     "material. The total is kept between 1 and 5.",
        "m_s3": "Step 3 — Likelihood L",
        "m_s3_text": "Points for the security measures, plus points for the threat in the area, a mobile source "
                     "and previous incidents. The total is kept between 1 and 5.",
        "m_s4": "Step 4 — Risk level",
        "m_item": "Item", "m_points": "Points", "m_score": "Score C + L", "m_level": "Level",
        "m_dispersible": "At least one dispersible source", "m_mobile": "At least one mobile source",
        "m_incidents": "Previous incidents / loss of control",
        "m_security": "Security measures: {v}", "m_threat": "Threat in the area: {v}",
        "m_setting": "Surroundings: {v}", "m_catp": "Category {v}",
        "m_examples": "Worked examples (fictional facilities)",
        "m_farmer": "On the Farmer chart the same two numbers are drawn as:",
        "plus": "+{n}", "minus": "−{n}", "m_example": "Example {n}:",
        "m_approved": "These weights were approved by: <b>{by}</b> — decision <b>{ref}</b> of <b>{date}</b>.",
        "m_proposed": "These weights are the <b>proposed</b> values; they have not yet been approved by a "
                      "technical committee (Administration › Settings).",
        "m_changed": "The weights in use differ from the proposed defaults.",
        "m_refs": "Sources of the method: RS-G-1.9 (categories), EPR-D-Values (D-values), NSS 11-G Rev.1 "
                  "(security measures), NSS 24-G (risk-informed approach), GSR Part 7 and EPR-First "
                  "Responders (emergency response, cordons). See Help › IAEA references.",
        "ex_a": "A hospital radiotherapy unit in a city",
        "ex_b": "An industrial radiography company with a mobile source",
        "ex_c": "A density gauge at a remote oil field",
        "w_title": "Why is this facility “{level}”?",
        "w_none": "This facility has no sources, so it is not ranked. Add its sources to assess it.",
        "w_ad": "A/D today = <b>{ad}</b> → IAEA category <b>{cat}</b>",
        "w_total": "Total", "w_kept": "kept between 1 and 5 → <b>{v}</b>",
        "w_result": "Score = C <b>{c}</b> + L <b>{l}</b> = <b>{s}</b> → <b>{level}</b> ({range})",
        "w_range_low": "score below {a}", "w_range": "score {a} to {b}", "w_range_top": "score {a} or more",
        "w_lower": "What would lower it?",
        "w_secure": "Making the security measures adequate: score {s} → <b>{n}</b> ({level}).",
        "w_disused": "Sending the disused sources to central storage: score {s} → <b>{n}</b> ({level}).",
        "w_nothing": "No simple change in this program lowers the score: the consequence comes from the "
                     "quantity of material.",
        "yes": "yes", "no": "no",
        "r_title": "IAEA references",
        "r_intro": "Libya is an IAEA Member State; these publications are free. The program looks for each "
                   "file in this order: the program's References folder, then a References folder next to "
                   "the database. If it is not found, the IAEA page opens instead.",
        "r_code": "Reference", "r_name": "Title", "r_use": "Used in the program for", "r_status": "On this computer",
        "r_found": "Yes", "r_missing": "No — opens the IAEA page", "r_open": "Open",
        "r_folders": "Folders searched:",
    },
    "ar": {
        "m_title": "كيف تُحسب درجة الخطر؟",
        "m_intro": "تحصل كل منشأة على درجة من 2 إلى 10:<br><b>الدرجة = العواقب (1–5) + الاحتمالية (1–5)</b>"
                   "<br><b>العواقب</b> تجيب عن سؤال: «ما حجم الضرر لو خرج المصدر عن السيطرة؟»، "
                   "و<b>الاحتمالية</b> تجيب عن سؤال: «ما فرصة أن يخرج عن السيطرة؟». "
                   "ثم تحدد الدرجةُ مستوى الخطر.",
        "m_s1": "الخطوة 1 — كم كمية المادة المشعة؟ (A/D والفئة)",
        "m_s1_text": "لكل مصدر: النشاط اليوم ÷ <b>قيمة D</b> الخاصة به (الكمية التي تعدّها الوكالة خطرة). "
                     "تُجمع نتائج كل مصادر المنشأة فيكون الناتج <b>A/D</b>. "
                     "مثال: A/D = 2 تعني ضعف الكمية الخطرة. يُصحَّح النشاط للتحلل حتى تاريخ اليوم. "
                     "ومن A/D تُعرف فئة الوكالة (RS-G-1.9):",
        "m_cat": "الفئة", "m_ad": "A/D", "m_meaning": "المعنى",
        "m_cat_ranges": ["1000 فأكثر", "من 10 إلى 1000", "من 1 إلى 10", "من 0.01 إلى 1", "أقل من 0.01"],
        "m_cat_desc": ["خطرة للغاية", "خطرة جداً", "خطرة", "يُستبعد أن تكون خطرة", "يُستبعد جداً أن تكون خطرة"],
        "m_s2": "الخطوة 2 — العواقب C",
        "m_s2_text": "نقاط حسب الفئة، تُزاد أو تُنقص حسب البيئة المحيطة ووجود مادة قابلة للانتشار. "
                     "يُحصر المجموع بين 1 و5.",
        "m_s3": "الخطوة 3 — الاحتمالية L",
        "m_s3_text": "نقاط حسب إجراءات الأمن، تُزاد حسب التهديد في المنطقة ووجود مصدر متنقل والحوادث السابقة. "
                     "يُحصر المجموع بين 1 و5.",
        "m_s4": "الخطوة 4 — مستوى الخطر",
        "m_item": "البند", "m_points": "النقاط", "m_score": "الدرجة C + L", "m_level": "المستوى",
        "m_dispersible": "مصدر واحد على الأقل قابل للانتشار", "m_mobile": "مصدر واحد على الأقل متنقل",
        "m_incidents": "حوادث سابقة / فقدان سيطرة",
        "m_security": "إجراءات الأمن: {v}", "m_threat": "التهديد في المنطقة: {v}",
        "m_setting": "البيئة المحيطة: {v}", "m_catp": "الفئة {v}",
        "m_examples": "أمثلة محلولة (منشآت وهمية)",
        "m_farmer": "على منحنى Farmer يُرسم الرقمان نفسهما هكذا (التكرار في السنة، والشدة):",
        "plus": "يضيف {n}", "minus": "يطرح {n}", "m_example": "مثال {n}:",
        "m_approved": "اعتمد هذه الأوزانَ: <b>{by}</b> — القرار <b>{ref}</b> بتاريخ <b>{date}</b>.",
        "m_proposed": "هذه الأوزان هي القيم <b>المقترحة</b> ولم تعتمدها لجنة فنية بعد "
                      "(الإدارة ← الإعدادات).",
        "m_changed": "الأوزان المستخدمة حالياً تختلف عن القيم المقترحة.",
        "m_refs": "مصادر الطريقة: RS-G-1.9 (الفئات)، وEPR-D-Values (قيم D)، وNSS 11-G Rev.1 (إجراءات الأمن)، "
                  "وNSS 24-G (النهج المبني على المخاطر)، وGSR Part 7 وEPR-First Responders "
                  "(الاستجابة للطوارئ ومسافات الطوق). انظر: المساعدة ← مراجع الوكالة الدولية.",
        "ex_a": "وحدة علاج إشعاعي في مستشفى داخل مدينة",
        "ex_b": "شركة تصوير صناعي بمصدر متنقل",
        "ex_c": "مقياس كثافة في حقل نفط نائٍ",
        "w_title": "لماذا مستوى هذه المنشأة «{level}»؟",
        "w_none": "لا توجد مصادر في هذه المنشأة، لذلك لا تدخل في الترتيب. أضف مصادرها ليتم تقييمها.",
        "w_ad": "A/D اليوم = <b>{ad}</b> ← فئة الوكالة <b>{cat}</b>",
        "w_total": "المجموع", "w_kept": "يُحصر بين 1 و5 ← <b>{v}</b>",
        "w_result": "الدرجة = العواقب <b>{c}</b> + الاحتمالية <b>{l}</b> = <b>{s}</b> ← <b>{level}</b> ({range})",
        "w_range_low": "الدرجة أقل من {a}", "w_range": "الدرجة من {a} إلى {b}", "w_range_top": "الدرجة {a} فأكثر",
        "w_lower": "ما الذي يخفض الدرجة؟",
        "w_secure": "جعل إجراءات الأمن كافية: الدرجة {s} ← <b>{n}</b> ({level}).",
        "w_disused": "نقل المصادر المهملة إلى التخزين المركزي: الدرجة {s} ← <b>{n}</b> ({level}).",
        "w_nothing": "لا يوجد تغيير بسيط في البرنامج يخفض الدرجة: العواقب ناتجة عن كمية المادة نفسها.",
        "yes": "نعم", "no": "لا",
        "r_title": "مراجع الوكالة الدولية للطاقة الذرية",
        "r_intro": "ليبيا دولة عضو في الوكالة، وهذه المنشورات مجانية. يبحث البرنامج عن كل ملف بهذا الترتيب: "
                   "مجلد References في مجلد البرنامج، ثم مجلد References بجانب قاعدة البيانات. "
                   "وإن لم يجده تُفتح صفحة الوكالة على الإنترنت.",
        "r_code": "المرجع", "r_name": "العنوان", "r_use": "يُستخدم في البرنامج لـ", "r_status": "موجود على هذا الجهاز",
        "r_found": "نعم", "r_missing": "لا — تُفتح صفحة الوكالة", "r_open": "فتح",
        "r_folders": "المجلدات التي يُبحث فيها:",
    },
}


def t(key: str, **kw):
    v = _T.get(language(), _T["en"]).get(key, _T["en"][key])
    return v.format(**kw) if kw and isinstance(v, str) else v


def _wrap(body: str) -> str:
    return rtl_html(body)


TABLE = "<table width='100%' border='1' cellspacing='0' cellpadding='4' style='border-collapse:collapse'>"


def _rows(head: tuple[str, str], rows: list[tuple[str, str]], table: str = TABLE) -> str:
    body = "".join(f"<tr><td>{a}</td><td align='center'><b>{b}</b></td></tr>" for a, b in rows)
    return f"{table}<tr><th>{head[0]}</th><th>{head[1]}</th></tr>{body}</table>"


def _signed(v: int) -> str:
    """+1 / −1; in Arabic as words ("يضيف 1"), which also avoids reversed signs."""
    if not v:
        return "0"
    return t("plus" if v > 0 else "minus", n=abs(v))


def _level_range(i: int, th: tuple[int, int, int]) -> str:
    if i == 0:
        return t("w_range_low", a=th[0])
    if i == len(LEVELS) - 1:
        return t("w_range_top", a=th[-1])
    return t("w_range", a=th[i - 1], b=th[i] - 1)


# ------------------------------------------------------------------ "why this level?"
def breakdown_html(fac: Facility, cfg: RiskConfig, on: date | None = None, tips: bool = True) -> str:
    return _wrap(breakdown_body(fac, cfg, on, tips))


def breakdown_body(
    fac: Facility, cfg: RiskConfig, on: date | None = None, tips: bool = True, table: str = TABLE
) -> str:
    """How the risk was calculated, as a part of a longer document."""
    b = explain(fac, cfg, on)
    if not fac.sources:
        return f"<p>{t('w_none')}</p>"
    head = (t("m_item"), t("m_points"))
    c_rows = [(t("m_catp", v=b.category), str(b.category_points)),
              (t("m_setting", v=enum(b.setting)), _signed(b.setting_points)),
              (f"{t('m_dispersible')}: {t('yes') if b.dispersible else t('no')}", _signed(b.dispersible_points)),
              (t("w_total"), str(b.consequence_sum))]
    l_rows = [(t("m_security", v=enum(b.security)), str(b.security_points)),
              (t("m_threat", v=enum(b.threat)), _signed(b.threat_points)),
              (f"{t('m_mobile')}: {t('yes') if b.mobile else t('no')}", _signed(b.mobile_points)),
              (f"{t('m_incidents')}: {t('yes') if b.incidents else t('no')}", _signed(b.incident_points)),
              (t("w_total"), str(b.likelihood_sum))]
    i = LEVELS.index(b.level)
    badge = gauge_html(b.level)
    out = (f"<h3>{t('w_title', level=level(b.level))}</h3>"
           f"<p><b>{t('m_s1')}</b></p><p>{t('w_ad', ad=fmt_ad(b.ad), cat=b.category)}</p>"
           f"<p><b>{t('m_s2')}</b></p>{_rows(head, c_rows, table)}<p>{t('w_kept', v=b.consequence)}</p>"
           f"<p><b>{t('m_s3')}</b></p>{_rows(head, l_rows, table)}<p>{t('w_kept', v=b.likelihood)}</p>"
           f"<p><b>{t('m_s4')}</b></p>"
           f"<p>{t('w_result', c=b.consequence, l=b.likelihood, s=b.score, level=badge, range=_level_range(i, b.thresholds))}</p>")
    if tips:
        lines = []
        if fac.security != "adequate":
            r = what_if(fac, cfg, on, security="adequate")
            if r.score < b.score:
                lines.append(t("w_secure", s=b.score, n=r.score, level=level(r.level)))
        disused = tuple(k for k, s in enumerate(fac.sources) if s.status == "disused")
        if disused and len(disused) < len(fac.sources):
            r = what_if(fac, cfg, on, remove=disused)
            if r.score < b.score:
                lines.append(t("w_disused", s=b.score, n=r.score, level=level(r.level)))
        out += f"<p><b>{t('w_lower')}</b><br>" + ("<br>".join(lines) or t("w_nothing")) + "</p>"
    return out


# ------------------------------------------------------------------ methodology
def _examples(on: date) -> list[tuple[str, Facility]]:
    return [
        (t("ex_a"), Facility("A", 32.9, 13.2, type="medical", setting="urban", security="partial", threat="low",
                             sources=[Source("Co-60", 150, ref_date=on - timedelta(days=365 * 6))])),
        (t("ex_b"), Facility("B", 32.1, 20.1, type="industrial", setting="suburban", security="adequate",
                             threat="medium", sources=[Source("Ir-192", 1.5, ref_date=on - timedelta(days=30),
                                                              mobile=True)])),
        (t("ex_c"), Facility("C", 28.0, 19.0, type="oil_gas", setting="remote", security="adequate", threat="low",
                             sources=[Source("Cs-137", 0.0037, ref_date=on - timedelta(days=365 * 10))])),
    ]


def method_steps(cfg: RiskConfig, table: str = TABLE) -> str:
    """The calculation in four steps, with the points in use; not yet through ``rtl_html``."""
    head = (t("m_item"), t("m_points"))
    cats = "".join(f"<tr><td align='center'><b>{n}</b></td><td>{r}</td><td>{d}</td></tr>"
                   for n, r, d in zip(range(1, 6), t("m_cat_ranges"), t("m_cat_desc"), strict=True))
    cat_table = f"{table}<tr><th>{t('m_cat')}</th><th>{t('m_ad')}</th><th>{t('m_meaning')}</th></tr>{cats}</table>"
    c_rows = [(t("m_catp", v=k), str(v)) for k, v in sorted(cfg.category_consequence.items())]
    c_rows += [(t("m_setting", v=enum(k)), _signed(v)) for k, v in cfg.setting_modifier.items()]
    c_rows.append((t("m_dispersible"), _signed(cfg.dispersible_modifier)))
    l_rows = [(t("m_security", v=enum(k)), str(v)) for k, v in cfg.security_base.items()]
    l_rows += [(t("m_threat", v=enum(k)), _signed(v)) for k, v in cfg.threat_modifier.items()]
    l_rows += [(t("m_mobile"), _signed(cfg.mobile_modifier)), (t("m_incidents"), _signed(cfg.incident_modifier))]
    th = (cfg.thresholds[0], cfg.thresholds[1], cfg.thresholds[2])
    lv = "".join(f"<tr><td>{_level_range(i, th)}</td><td>{gauge_html(name)}</td></tr>"
                 for i, name in enumerate(LEVELS))
    lv_table = f"{table}<tr><th>{t('m_score')}</th><th>{t('m_level')}</th></tr>{lv}</table>"
    return (f"<p>{t('m_intro')}</p><h3>{t('m_s1')}</h3><p>{t('m_s1_text')}</p>{cat_table}"
            f"<h3>{t('m_s2')}</h3><p>{t('m_s2_text')}</p>{_rows(head, c_rows, table)}"
            f"<h3>{t('m_s3')}</h3><p>{t('m_s3_text')}</p>{_rows(head, l_rows, table)}"
            f"<h3>{t('m_s4')}</h3>{lv_table}<p>{t('m_farmer')}</p>"
            "<p dir='ltr' align='center'>frequency = 10<sup>(L − 6)</sup> / year &nbsp; · &nbsp; "
            "severity = 10<sup>(C − 1)</sup></p>")


def methodology_html(cfg: RiskConfig, approval: dict | None = None, on: date | None = None) -> str:
    on = on or date.today()
    if approval and approval.get("ref"):
        status = t("m_approved", by=escape(approval.get("by", "")), ref=escape(approval["ref"]),
                   date=escape(approval.get("date", "")))
    else:
        status = t("m_proposed")
    if cfg != RiskConfig():
        status += "<br>" + t("m_changed")
    examples = "".join(f"<h3>{t('m_example', n=i + 1)} {title}</h3>"
                       + breakdown_html(fac, cfg, on, tips=False).replace("<h3>", "<h4>").replace("</h3>", "</h4>")
                       for i, (title, fac) in enumerate(_examples(on)))
    body = (f"<h2>{t('m_title')}</h2><p style='background:#fff4d6;color:#222;'>{status}</p>{method_steps(cfg)}"
            f"<h2>{t('m_examples')}</h2>{examples}<hr><p>{t('m_refs')}</p>")
    return _wrap(body)


class MethodologyDialog(ResizableDialog):
    """Tabs: how the score is calculated, how sources are categorised, category calculator."""

    METHOD, CATEGORIES, CALCULATOR = range(3)

    def __init__(self, cfg: RiskConfig, approval: dict | None = None, parent=None,
                 nuclides: list[str] | tuple[str, ...] = (), tab: int = 0):
        from .help_categories import CategoryCalculator, c, categories_html
        super().__init__(parent)
        self.setWindowTitle(t("m_title"))
        self.resize(scaled(920), scaled(700))
        lay = form_layout(self)
        self.view = QTextBrowser()
        self.view.setHtml(methodology_html(cfg, approval))
        self.categories = QTextBrowser()
        self.categories.setHtml(categories_html(nuclides))
        self.calculator = CategoryCalculator()
        self.tabs = QTabWidget()
        self.tabs.setObjectName("FormTabs")
        self.tabs.addTab(self.view, t("m_title"))
        self.tabs.addTab(self.categories, c("c_tab"))
        self.tabs.addTab(self.calculator, c("k_tab"))
        self.tabs.currentChanged.connect(lambda i: self.setWindowTitle(self.tabs.tabText(i)))
        self.tabs.setCurrentIndex(tab)
        self.setWindowTitle(self.tabs.tabText(tab))
        lay.addWidget(self.tabs, 1)
        lay.addWidget(close_button(self), 0, Qt.AlignTrailing)


# ------------------------------------------------------------------ references
@dataclass(frozen=True)
class Reference:
    code: str
    file: str
    title: str
    use_en: str
    use_ar: str
    url: str

    @property
    def use(self) -> str:
        return self.use_ar if language() == "ar" else self.use_en


PUB = "https://www-pub.iaea.org/MTCD/Publications/PDF/"
REFERENCES = (
    Reference("RS-G-1.9 (2005)", "RS-G-1.9.pdf", "Categorization of Radioactive Sources",
              "Categories 1 to 5 from A/D", "الفئات من 1 إلى 5 حسب A/D", PUB + "Pub1227_web.pdf"),
    Reference("EPR-D-Values (2006)", "EPR-D-Values.pdf", "Dangerous Quantities of Radioactive Material (D-Values)",
              "The D-value of each radionuclide", "قيمة D لكل نظير مشع", PUB + "EPR_D_web.pdf"),
    Reference("NSS 11-G (Rev.1) (2019)", "NSS-11-G-Rev1.pdf",
              "Security of Radioactive Material in Use and Storage and of Associated Facilities",
              "Security measures (likelihood)", "إجراءات الأمن (الاحتمالية)", PUB + "PUB1840_web.pdf"),
    Reference("EPR-First Responders (2006)", "EPR-First-Responders.pdf",
              "Manual for First Responders to a Radiological Emergency",
              "Cordon distances and the response plan", "مسافات الطوق الأمني وخطة الاستجابة",
              "https://www-pub.iaea.org/MTCD/publications/PDF/EPR_FirstResponder_web.pdf"),
    Reference("NSS 24-G (2015)", "NSS-24-G.pdf",
              "Risk Informed Approach for Nuclear Security Measures for Nuclear and Other Radioactive Material "
              "out of Regulatory Control", "The risk-informed approach (L + C)", "النهج المبني على المخاطر (L + C)",
              PUB + "Pub1678_web.pdf"),
    Reference("GSR Part 7 (2015)", "GSR-Part-7.pdf", "Preparedness and Response for a Nuclear or Radiological Emergency",
              "Emergency preparedness requirements", "متطلبات الاستعداد والاستجابة للطوارئ", PUB + "P_1708_web.pdf"),
)


def program_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def reference_dirs(db_path: Path | None = None) -> list[Path]:
    """Where the PDFs are looked for: the program's folder, then next to the database."""
    dirs = [program_dir() / "References"]
    if db_path is not None:
        dirs.append(Path(db_path).resolve().parent / "References")
    return dirs


def find_reference(ref: Reference, db_path: Path | None = None) -> Path | None:
    for d in reference_dirs(db_path):
        if (d / ref.file).is_file():
            return d / ref.file
    return None


def open_reference(ref: Reference, db_path: Path | None = None) -> bool:
    local = find_reference(ref, db_path)
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(local)) if local else QUrl(ref.url))


class ReferencesDialog(ResizableDialog):
    def __init__(self, db_path: Path | None = None, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.setWindowTitle(t("r_title"))
        self.resize(scaled(1120), scaled(560))
        lay = form_layout(self, self.windowTitle(), t("r_intro"))
        card, box = form_card()
        self.table = plain_table([t("r_code"), t("r_name"), t("r_use"), t("r_status"), ""], stretch=1)
        self.table.setRowCount(len(REFERENCES))
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.buttons: list[QPushButton] = []
        for r, ref in enumerate(REFERENCES):
            found = find_reference(ref, db_path) is not None
            for c, text in enumerate((ref.code, ref.title, ref.use, t("r_found") if found else t("r_missing"))):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.table.setItem(r, c, item)
            b = QPushButton(t("r_open"))
            b.setObjectName("LinkButton")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, ref=ref: open_reference(ref, self.db_path))
            self.buttons.append(b)
            cell = QWidget()
            h = QHBoxLayout(cell)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(b)
            self.table.setCellWidget(r, 4, cell)
        # Qt does not measure a cell that holds a button
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.table.setColumnWidth(4, max(b.sizeHint().width() for b in self.buttons) + 28)
        box.addWidget(self.table, 1)
        lay.addWidget(card, 1)
        folders = QLabel(t("r_folders") + "<br>" + "<br>".join(f"⁦{escape(str(d))}⁩"
                                                                for d in reference_dirs(db_path)))
        folders.setObjectName("CardTitle")
        folders.setTextInteractionFlags(Qt.TextSelectableByMouse)
        folders.setWordWrap(True)
        lay.addWidget(folders)
        lay.addWidget(close_button(self), 0, Qt.AlignTrailing)
