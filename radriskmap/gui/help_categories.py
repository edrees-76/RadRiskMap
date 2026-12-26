"""Help: how sources are put into IAEA categories 1-5, and a category calculator.

Everything is computed from the radionuclide library of the program (D-values from
RS-G-1.9 / EPR-D-Values 2006, half-lives from SandiaDecay), so the tables match the
assessment exactly.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QComboBox, QCompleter, QDateEdit, QHBoxLayout,
                               QLabel, QVBoxLayout, QWidget)

from ..core.nuclides import NUCLIDES, UNITS, decay_corrected, get_nuclide, to_tbq
from ..core.risk import category_for
from . import theme
from .forms import Field, field_grid, form_card
from .i18n import is_rtl, language, rtl_html
from .pages import muted_label
from .widgets import DoubleSpinBox, set_date_format

CI_TBQ = UNITS["Ci"]
# lower A/D bound of categories 1-4 (RS-G-1.9); category 5 is below 0.01
BOUNDS = {1: 1000.0, 2: 10.0, 3: 1.0, 4: 0.01}
COMMON = ("Co-60", "Cs-137", "Ir-192", "Se-75", "Am-241/Be", "Am-241", "Cf-252", "Ra-226", "Sr-90",
          "Kr-85", "I-131", "Tc-99m")

_C = {
    "en": {
        "c_title": "How are sources put into categories?",
        "c_what": "1. What are the categories for?",
        "c_what_text": "The IAEA ranks radioactive sources in five categories by how much harm they could do to "
                       "people if they got out of control (RS-G-1.9). Category 1 is the most dangerous, "
                       "category 5 the least. The category decides how strong the security must be "
                       "(NSS 11-G Rev.1: security level A for category 1, B for category 2, C for category 3; "
                       "prudent management for categories 4 and 5), and in this program it gives the "
                       "consequence points.",
        "c_d": "2. The D-value: the “dangerous quantity”",
        "c_d_text": "For every radionuclide the IAEA calculated a <b>D-value</b>: the activity that, out of "
                    "control, could cause severe injury to people (EPR-D-Values 2006). It differs from one "
                    "radionuclide to another because their radiation differs. A <b>smaller</b> D-value means a "
                    "<b>more dangerous</b> radionuclide: a small activity is already dangerous. Examples: "
                    "Co-60 0.03 TBq, Ir-192 0.08 TBq, Cs-137 0.1 TBq, Sr-90 1 TBq.",
        "c_ad": "3. The A/D ratio",
        "c_ad_text": "<b>A/D = activity today ÷ D-value</b> (both in TBq). It says how many times a dangerous "
                     "quantity the source holds: A/D = 1 is exactly one dangerous quantity, A/D = 100 is a "
                     "hundred, A/D = 0.01 is one hundredth.",
        "c_table": "4. From A/D to the category",
        "c_examples": "Typical devices",
        "c_devices": [
            "Radioisotope thermoelectric generators, irradiators (sterilization, food), teletherapy units, "
            "multi-beam teletherapy (gamma knife)",
            "Industrial gamma radiography, high and medium dose-rate brachytherapy",
            "Fixed industrial gauges with high activity (level, dredger, conveyor gauges), well-logging gauges",
            "Low dose-rate brachytherapy, thickness and fill-level gauges, portable moisture/density gauges, "
            "bone densitometers, static eliminators",
            "Eye plaques and permanent implants, X-ray fluorescence analysers, electron capture detectors, "
            "Mössbauer and PET check sources",
        ],
        "c_meaning": [
            "Extremely dangerous: could kill within minutes to hours of close exposure",
            "Very dangerous: could kill within hours to days",
            "Dangerous: could cause permanent injury within hours",
            "Unlikely to be dangerous: at most a temporary injury",
            "Most unlikely to be dangerous",
        ],
        "c_act": "5. The same limits as activity, for each radionuclide",
        "c_act_text": "Activity limit = D-value × (1000 for category 1, 10 for category 2, 1 for category 3, "
                      "0.01 for category 4). Below the category 4 limit the source is category 5. "
                      "Each cell gives the lowest activity of the category, in TBq and in curies "
                      "(1 Ci = 0.037 TBq). The table lists common radionuclides and those in your register.",
        "c_nuc": "Radionuclide", "c_half": "Half-life", "c_cat_from": "Category {n} from",
        "c_points": "6. Points to remember",
        "c_point_list": [
            "The activity that counts is the activity <b>today</b>, not the one on the certificate: the program "
            "corrects for decay from the reference date. Ir-192 (half-life 74 days) drops quickly; Cs-137 "
            "(30 years) stays in its category for decades.",
            "For a facility the program <b>adds the A/D of all its sources</b> and then finds the category, as "
            "the IAEA recommends for sources kept together: several category 3 sources can make a category 2 "
            "facility, because whoever takes them takes them all.",
            "Disused and stored sources stay in the sum: they are still radioactive and are more easily "
            "forgotten or lost.",
            "The category is only the first step: the risk level also depends on the likelihood (security, "
            "threat, mobile sources, incidents). See “Why this level?” for each facility.",
        ],
        "c_tab": "Source categories", "k_tab": "Category calculator",
        "k_intro": "Enter one source as written on its certificate to see its category today.",
        "k_nuclide": "Radionuclide:", "k_activity": "Activity:", "k_ref": "Reference date (certificate):",
        "k_on": "Assess on:",
        "k_act_on": "Activity on {on}", "k_dval": "D-value of {nuc}",
        "k_cat": "<span style='font-size:14pt'>Category <b>{cat}</b></span> — {meaning}",
        "k_drop": "Because of decay it becomes category {next} on <b>{when}</b>.",
        "k_never": "Its half-life is so long that it stays in this category in practice.",
        "k_lowest": "Category 5 is the lowest category.",
        "k_note": "A facility with several sources is categorised on the sum of their A/D values.",
        "days": "{n} days", "years": "{n} years",
    },
    "ar": {
        "c_title": "كيف تُقسَّم المصادر إلى فئات؟",
        "c_what": "1. ما فائدة الفئات؟",
        "c_what_text": "ترتّب الوكالة الدولية للطاقة الذرية المصادر المشعة في خمس فئات حسب حجم الضرر الذي يمكن "
                       "أن تسببه للناس لو خرجت عن السيطرة (RS-G-1.9). الفئة 1 هي الأخطر والفئة 5 هي الأقل خطراً. "
                       "والفئة تحدد قوة إجراءات الأمن المطلوبة (NSS 11-G Rev.1: مستوى الأمن A للفئة 1، "
                       "وB للفئة 2، وC للفئة 3، وإدارة حصيفة للفئتين 4 و5)، وفي هذا البرنامج تعطي نقاط العواقب.",
        "c_d": "2. قيمة D: «الكمية الخطرة»",
        "c_d_text": "حسبت الوكالة لكل نظير مشع <b>قيمة D</b>: وهي النشاط الذي لو خرج عن السيطرة قد يسبب إصابة "
                    "خطيرة للناس (EPR-D-Values 2006). وتختلف من نظير لآخر لأن إشعاعها مختلف. "
                    "وكلما <b>صغرت</b> قيمة D كان النظير <b>أخطر</b>، لأن نشاطاً صغيراً منه يكفي ليكون خطراً. "
                    "أمثلة: Co-60 قيمتها 0.03 TBq، وIr-192 قيمتها 0.08 TBq، وCs-137 قيمتها 0.1 TBq، "
                    "وSr-90 قيمتها 1 TBq.",
        "c_ad": "3. نسبة A/D",
        "c_ad_text": "<b>A/D = النشاط اليوم ÷ قيمة D</b> (كلاهما بوحدة TBq). وهي تقول كم مرة يحتوي المصدر "
                     "على الكمية الخطرة: A/D = 1 تعني كمية خطرة واحدة بالضبط، وA/D = 100 تعني مئة ضعفها، "
                     "وA/D = 0.01 تعني جزءاً من مئة منها.",
        "c_table": "4. من A/D إلى الفئة",
        "c_examples": "أمثلة على الأجهزة",
        "c_devices": [
            "مولدات الطاقة الكهروحرارية بالنظائر، ومشعّعات التعقيم وحفظ الأغذية، وأجهزة العلاج الإشعاعي عن بعد، "
            "وأجهزة العلاج متعدد الحزم (سكين جاما)",
            "التصوير الإشعاعي الصناعي بأشعة جاما، والعلاج الإشعاعي الموضعي عالي ومتوسط معدل الجرعة",
            "المقاييس الصناعية الثابتة عالية النشاط (مقاييس المستوى والكراكات والسيور الناقلة)، "
            "ومقاييس سبر الآبار",
            "العلاج الموضعي منخفض معدل الجرعة، ومقاييس السُّمك والامتلاء، ومقاييس الرطوبة والكثافة المحمولة، "
            "وأجهزة قياس كثافة العظام، ومزيلات الكهرباء الساكنة",
            "لويحات العين والزرعات الدائمة، وأجهزة التحليل بالأشعة السينية الفلورية، وكواشف التقاط الإلكترون، "
            "ومصادر فحص موسباور وPET",
        ],
        "c_meaning": [
            "خطرة للغاية: قد تقتل خلال دقائق إلى ساعات من التعرض القريب",
            "خطرة جداً: قد تقتل خلال ساعات إلى أيام",
            "خطرة: قد تسبب إصابة دائمة خلال ساعات",
            "يُستبعد أن تكون خطرة: إصابة مؤقتة على الأكثر",
            "يُستبعد جداً أن تكون خطرة",
        ],
        "c_act": "5. الحدود نفسها بالنشاط، لكل نظير",
        "c_act_text": "حد النشاط = قيمة D × (1000 للفئة 1، و10 للفئة 2، و1 للفئة 3، و0.01 للفئة 4). "
                      "وما دون حد الفئة 4 هو الفئة 5. كل خانة تعطي أقل نشاط يدخل الفئة، بوحدة TBq وبالكوري "
                      "(1 Ci = 0.037 TBq). يعرض الجدول النظائر الشائعة والنظائر الموجودة في سجلكم.",
        "c_nuc": "النظير", "c_half": "عمر النصف", "c_cat_from": "الفئة {n} من",
        "c_points": "6. نقاط مهمة",
        "c_point_list": [
            "النشاط المقصود هو نشاط <b>اليوم</b> لا المكتوب في الشهادة: البرنامج يصحح التحلل من تاريخ المرجع. "
            "Ir-192 (عمر نصفه 74 يوماً) ينزل بسرعة، وCs-137 (30 سنة) يبقى في فئته عشرات السنين.",
            "في المنشأة <b>تُجمع نسب A/D لكل مصادرها</b> ثم تُحدد الفئة، كما توصي الوكالة للمصادر الموجودة معاً: "
            "عدة مصادر من الفئة 3 قد تجعل المنشأة من الفئة 2، لأن من يأخذها يأخذها كلها.",
            "المصادر المهملة والمخزّنة تبقى في المجموع: فهي ما زالت مشعة، وهي أكثر عرضة للنسيان والفقد.",
            "الفئة هي الخطوة الأولى فقط: مستوى الخطر يعتمد أيضاً على الاحتمالية (الأمن والتهديد والمصادر "
            "المتنقلة والحوادث). انظر «لماذا هذا المستوى؟» لكل منشأة.",
        ],
        "c_tab": "تقسيم الفئات", "k_tab": "حاسبة الفئة",
        "k_intro": "أدخل مصدراً واحداً كما هو مكتوب في شهادته لترى فئته اليوم.",
        "k_nuclide": "النظير:", "k_activity": "النشاط:", "k_ref": "تاريخ المرجع (الشهادة):",
        "k_on": "التقييم بتاريخ:",
        "k_act_on": "النشاط بتاريخ {on}", "k_dval": "قيمة D للنظير {nuc}",
        "k_cat": "<span style='font-size:14pt'>الفئة <b>{cat}</b></span> — {meaning}",
        "k_drop": "بسبب التحلل يصبح من الفئة {next} بتاريخ <b>{when}</b>.",
        "k_never": "عمر نصفه طويل جداً، فيبقى في هذه الفئة عملياً.",
        "k_lowest": "الفئة 5 هي أدنى فئة.",
        "k_note": "المنشأة التي فيها عدة مصادر تُصنَّف حسب مجموع نسب A/D لمصادرها.",
        "days": "{n} يوماً", "years": "{n} سنة",
    },
}


def c(key: str, **kw):
    v = _C.get(language(), _C["en"]).get(key, _C["en"][key])
    return v.format(**kw) if kw and isinstance(v, str) else v


def _num(v: float) -> str:
    """Readable number without scientific notation for the usual range."""
    if v == 0:
        return "0"
    if v >= 1000:
        return f"{v:,.0f}"
    if v >= 1:
        return f"{v:.3g}" if v < 100 else f"{v:.0f}"
    digits = max(2, -math.floor(math.log10(v)) + 2)
    return f"{v:.{digits}f}".rstrip("0").rstrip(".")


def _ltr(text: str, align: str = "center") -> str:
    """Numbers with units keep their order inside Arabic text (Qt honours dir on paragraphs)."""
    return f"<p dir='ltr' align='{align}' style='margin:0'>{text}</p>"


def _half_life(days: float) -> str:
    if days < 365.25:
        return c("days", n=_num(days))
    return c("years", n=_num(days / 365.25))


# ------------------------------------------------------------------ calculation
@dataclass(frozen=True)
class CategoryResult:
    nuclide: str
    tbq_today: float
    ad: float
    category: int
    drop_date: date | None  # when decay takes it to the next lower category (None: never / already 5)


def category_of(nuclide: str, activity: float, unit: str, ref: date, on: date) -> CategoryResult:
    nuc = get_nuclide(nuclide)
    tbq = decay_corrected(to_tbq(activity, unit), nuc, ref, on)
    ad = tbq / nuc.d_value_tbq
    cat = category_for(ad)
    drop = None
    if cat < 5 and ad > 0:
        days = nuc.half_life_days * math.log2(ad / BOUNDS[cat])
        if days < 365.25 * 1000:  # beyond a thousand years it never matters
            drop = on + timedelta(days=math.floor(days) + 1)
    return CategoryResult(nuclide, tbq, ad, cat, drop)


# ------------------------------------------------------------------ explanation
TABLE = "<table width='100%' border='1' cellspacing='0' cellpadding='4' style='border-collapse:collapse'>"


def categories_html(extra_nuclides: list[str] | tuple[str, ...] = ()) -> str:
    ranges = (("1000 فأكثر", "من 10 إلى أقل من 1000", "من 1 إلى أقل من 10", "من 0.01 إلى أقل من 1", "أقل من 0.01")
              if language() == "ar" else
              ("1000 or more", "10 to less than 1000", "1 to less than 10", "0.01 to less than 1", "less than 0.01"))
    rows = "".join(
        f"<tr><td align='center'><b>{n}</b></td><td>{r}</td><td>{m}</td><td>{dv}</td></tr>"
        for n, r, m, dv in zip(range(1, 6), ranges, c("c_meaning"), c("c_devices"), strict=True))
    cat_head = ("الفئة", "A/D", "المعنى") if language() == "ar" else ("Category", "A/D", "Meaning")
    cat_table = (f"{TABLE}<tr><th>{cat_head[0]}</th><th>{cat_head[1]}</th><th>{cat_head[2]}</th>"
                 f"<th>{c('c_examples')}</th></tr>{rows}</table>")
    names = list(COMMON) + sorted(n for n in set(extra_nuclides) - set(COMMON) if n in NUCLIDES)
    head = (f"<tr><th>{c('c_nuc')}</th><th>{c('c_half')}</th><th>D (TBq)</th>"
            + "".join(f"<th>{c('c_cat_from', n=k)}</th>" for k in BOUNDS) + "</tr>")
    body = ""
    for name in names:
        nuc = NUCLIDES[name]
        cells = "".join("<td>" + _ltr(f"{_num(nuc.d_value_tbq * b)} TBq<br><span style='color:#666'>"
                                      f"{_num(nuc.d_value_tbq * b / CI_TBQ)} Ci</span>") + "</td>"
                        for b in BOUNDS.values())
        body += (f"<tr><td>{_ltr('<b>' + name + '</b>')}</td><td>{_half_life(nuc.half_life_days)}</td>"
                 f"<td>{_ltr(_num(nuc.d_value_tbq))}</td>{cells}</tr>")
    points = "".join(f"<li>{p}</li>" for p in c("c_point_list"))
    out = (f"<h2>{c('c_title')}</h2>"
           f"<h3>{c('c_what')}</h3><p>{c('c_what_text')}</p>"
           f"<h3>{c('c_d')}</h3><p>{c('c_d_text')}</p>"
           f"<h3>{c('c_ad')}</h3><p>{c('c_ad_text')}</p>"
           f"<h3>{c('c_table')}</h3>{cat_table}"
           f"<h3>{c('c_act')}</h3><p>{c('c_act_text')}</p>{TABLE}{head}{body}</table>"
           f"<h3>{c('c_points')}</h3><ul>{points}</ul>")
    return rtl_html(out)


# ------------------------------------------------------------------ calculator
class CategoryCalculator(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 12, 0, 0)
        card, lay = form_card()
        page.addWidget(card)
        lay.addWidget(muted_label(c("k_intro")))
        self.nuclide = QComboBox()
        self.nuclide.setEditable(True)
        self.nuclide.addItems(list(COMMON) + sorted(set(NUCLIDES) - set(COMMON)))
        self.nuclide.setInsertPolicy(QComboBox.NoInsert)
        self.nuclide.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.nuclide.completer().setFilterMode(Qt.MatchContains)
        self.activity = DoubleSpinBox()
        self.activity.setLayoutDirection(Qt.LeftToRight)
        self.activity.setDecimals(6)
        self.activity.setRange(0, 1e9)
        self.activity.setValue(100)
        self.unit = QComboBox()
        self.unit.addItems(list(UNITS))
        self.unit.setCurrentText("Ci")
        row = QHBoxLayout()
        row.addWidget(self.activity, 1)
        row.addWidget(self.unit)
        self.ref = QDateEdit(QDate.currentDate())
        self.on = QDateEdit(QDate.currentDate())
        for d in (self.ref, self.on):
            d.setCalendarPopup(True)
            set_date_format(d)
        activity = Field(c("k_activity"), row)
        activity.label.setBuddy(self.activity)
        lay.addLayout(field_grid([[(Field(c("k_nuclide"), self.nuclide), 1), (activity, 1)],
                                  [(Field(c("k_ref"), self.ref), 1), (Field(c("k_on"), self.on), 1)]], 2))
        self.result = QLabel()
        self.result.setTextFormat(Qt.RichText)
        self.result.setWordWrap(True)
        self.result.setAlignment(Qt.AlignTop)
        self.result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.result, 1)
        for sig in (self.nuclide.currentTextChanged, self.unit.currentTextChanged):
            sig.connect(self.update_result)
        self.activity.valueChanged.connect(self.update_result)
        self.ref.dateChanged.connect(self.update_result)
        self.on.dateChanged.connect(self.update_result)
        self.update_result()

    def update_result(self, *_):
        name = self.nuclide.currentText().strip()
        if name not in NUCLIDES:
            self.result.setText("")
            return
        on = self.on.date().toPython()
        r = category_of(name, self.activity.value(), self.unit.currentText(), self.ref.date().toPython(), on)
        d = NUCLIDES[name].d_value_tbq
        side = "right" if is_rtl() else "left"
        rows = ((c("k_act_on", on=on.isoformat()), f"<b>{_num(r.tbq_today)}</b> TBq = <b>{_num(r.tbq_today / CI_TBQ)}</b> Ci"),
                (c("k_dval", nuc=name), f"{_num(d)} TBq"),
                ("A/D", f"{_num(r.tbq_today)} ÷ {_num(d)} = <b>{_num(r.ad)}</b>"))
        table = "".join(f"<tr><td>{k}</td><td width='20'></td><td>{_ltr(v, side)}</td></tr>" for k, v in rows)
        text = (f"<table cellpadding='3'>{table}</table><br>"
                + c("k_cat", cat=r.category, meaning=c("c_meaning")[r.category - 1]))
        if r.category == 5:
            text += "<br><br>" + c("k_lowest")
        elif r.drop_date is None:
            text += "<br><br>" + c("k_never")
        else:
            text += "<br><br>" + c("k_drop", next=r.category + 1, when=r.drop_date.isoformat())
        text += f"<br><br><span style='color:{theme.css('muted')}'>{c('k_note')}</span>"
        self.result.setText(rtl_html(text))
