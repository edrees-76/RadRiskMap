"""The audit log in words: when an entry was made and what it was about, in the current language.

A stored entry is never changed (each one is part of the hash chain), so its time and details are
put into words only when the log is shown or exported."""

from __future__ import annotations

import json
import re
from datetime import datetime

from .i18n import LANGUAGES, counted, enum, is_rtl, isolated, language, level, tr

_T = {
    "en": {
        "failure": "failed attempt no. {n} in a row",
        "exact": "exact coordinates",
        "rounded": "coordinates rounded to {n}",
        "left_out": "not mentioned: {what}",
        "changed": "{what}: from “{a}” to “{b}”",
        "status": "from “{a}” to “{b}”",
        "nothing": "empty",
        "action_no": "action no. {n}",
        "view": "list: {what}",
        "city": "city: {what}",
        "inspector": "inspector: {what}",
        "manual": "by the user",
        "auto": "after a time without use",
        "created": "new",
        "updated": "changed",
        "kept": "folder: {folder} · copies kept: {n}",
        "rows": "rows {n}",
        "auto_lock": "Automatic lock",
        "inspection_plan": "Inspection intervals",
        "emergency_contacts": "Emergency telephone numbers",
        "risk_weights": "Risk weights",
        "method_approval": "Approval of the methodology",
        "category_consequence": "consequence by category",
        "setting_modifier": "surroundings",
        "dispersible_modifier": "dispersible material",
        "security_base": "security measures",
        "threat_modifier": "threat level",
        "mobile_modifier": "mobile source",
        "incident_modifier": "previous incidents",
        "thresholds": "limits of the risk levels",
    },
    "ar": {
        "failure": "المحاولة الفاشلة رقم {n} على التوالي",
        "exact": "الإحداثيات الدقيقة",
        "rounded": "إحداثيات مقرّبة إلى {n}",
        "left_out": "غير مذكور: {what}",
        "changed": "{what}: من «{a}» إلى «{b}»",
        "status": "من «{a}» إلى «{b}»",
        "nothing": "فارغ",
        "action_no": "الإجراء رقم {n}",
        "view": "القائمة: {what}",
        "city": "المدينة: {what}",
        "inspector": "المفتش: {what}",
        "manual": "بطلب المستخدم",
        "auto": "بعد مدة دون استخدام",
        "created": "جديدة",
        "updated": "معدّلة",
        "kept": "المجلد: {folder} · عدد النسخ المحفوظة: {n}",
        "rows": "الصفوف {n}",
        "auto_lock": "القفل التلقائي",
        "inspection_plan": "مدد التفتيش",
        "emergency_contacts": "أرقام الاتصال في الطوارئ",
        "risk_weights": "أوزان الخطر",
        "method_approval": "اعتماد المنهجية",
        "category_consequence": "العواقب حسب الفئة",
        "setting_modifier": "البيئة المحيطة",
        "dispersible_modifier": "مادة قابلة للانتشار",
        "security_base": "إجراءات الأمن",
        "threat_modifier": "مستوى التهديد",
        "mobile_modifier": "مصدر متنقل",
        "incident_modifier": "حوادث سابقة",
        "thresholds": "حدود مستويات الخطر",
    },
}

_FACILITIES = ("report_pdf", "export_xlsx", "export_csv", "export_geojson", "export_kml")
_ROWS = ("history_export", "whatif_export")
_ADDED = ("import_excel", "import_register", "import_rais", "demo_load")


def t(key: str, **kw) -> str:
    text = _T.get(language(), _T["en"]).get(key, _T["en"].get(key, key))
    return text.format(**kw) if kw else text


def action_name(action: str) -> str:
    key = f"audit_{action}"
    text = tr(key)
    return action if text == key else text


def local_time(ts: str) -> str:
    """The time on this computer's clock (failed log-ins were stored in universal time)."""
    try:
        when = datetime.fromisoformat(ts)
    except ValueError:
        return ts
    if when.tzinfo is not None:
        when = when.astimezone().replace(tzinfo=None)
    return when.isoformat(" ", "seconds")


def without_marks(text: str) -> str:
    """The text without the invisible direction marks (for files read by other programs)."""
    return re.sub("[\u2066-\u2069]", "", text)


def target_text(action: str, target: str) -> str:
    if action in _ADDED and target.isdigit():
        return counted(int(target), "facility")
    if action == "settings_change":
        return t(target)
    if action == "rais_numbers":
        return ""  # counts new facilities, and there are none: the file is in the details
    if action in ("backup_auto", "backup_settings") and target:
        name = tr(f"freq_{target}")
        return target if name == f"freq_{target}" else name
    return target


def details_text(action: str, target: str, details: str) -> str:
    """The details column in words; an entry this version does not know stays as it was stored."""
    try:
        data = json.loads(details)
    except ValueError:
        data = details
    try:
        parts = _words(action, target, data)
    except (KeyError, TypeError, ValueError):  # written by another version
        parts = None
    if parts is None:
        if not isinstance(data, dict):
            return details
        parts = [f"{k}: {v}" for k, v in data.items()]
    return " · ".join(p for p in parts if p)


def _words(action: str, target: str, data) -> list[str] | None:
    if isinstance(data, dict):
        words = _DICTS.get(action)
        if words is not None:
            return words(data)
        if "report" in data:  # saved or printed on the reports page
            return _report(data)
        if "coordinates" in data or "part" in data:  # printed and exported files
            return [
                {"summary": tr("report_short"), "full": tr("report_full")}.get(data.get("part"), ""),
                counted(data["facilities"], "facility") if "facilities" in data else "",
                isolated(str(data.get("facility", ""))),
                isolated(str(data.get("incident", ""))),
                _coordinates(data) if "coordinates" in data else "",
            ]
        if action == "settings_change" and target == "inspection_plan":
            months = {level(k): v for k, v in reversed(data["months"].items())}
            months[tr("plan_unranked")] = data["unranked_months"]
            months |= {tr(f"plan_cap_{k}"): v for k, v in data["max_months"].items()}
            return [f"{k}: {counted(v, 'month')}" for k, v in months.items()]
        return None
    if action == "rais_changes" and isinstance(data, list):
        return [_rais_change(c) for c in data]
    text = str(data)
    if action in _FACILITIES and text.isdigit():
        return [counted(int(text), "facility")]
    if action in _ROWS and text.isdigit():
        return [counted(int(text), "row")]
    if action == "import_repeats":
        return [t("rows", n=isolated(text))]
    if action in ("user_role", "user_add") and text:
        name = tr(f"role_{text}")
        return [text if name == f"role_{text}" else name]
    if action in ("screen_lock", "quarterly_review") and text:
        return [t(text)]
    if action == "feedback_status":
        from .feedback_dialogs import t as note

        return [note(f"st_{text}")]
    if action == "backup_settings" and (m := re.fullmatch(r"(.*) · keep (\d+)", text)):
        return [t("kept", folder=isolated(m[1]), n=m[2])]
    if action == "settings_change" and target == "auto_lock":
        return [counted(int(text.split()[0]), "minute")]
    if action == "settings_change" and target == "risk_weights":
        return [("، " if is_rtl() else ", ").join(t(k) for k in text.split(", "))]
    return None


def _report(d: dict) -> list[str]:
    """What was given out: which report, about which part of the register, and what it did not mention."""
    from ..core.selection import Selection
    from .report_choice import hidden_names, part_text
    from .report_choice import t as word
    from .report_page import kind_name

    chosen = Selection(**{k: frozenset(v) for k, v in d["selection"].items()})
    return [
        kind_name(d["report"]),
        {"summary": tr("report_short"), "full": tr("report_full")}.get(d.get("part"), ""),
        LANGUAGES.get(d["language"], ""),
        word("period", a=d["period"][0], b=d["period"][1]) if "period" in d else "",
        word("compared", a=d["compared"][0], b=d["compared"][1]) if "compared" in d else "",
        isolated(d["facility"]) if "facility" in d else counted(d["facilities"], "facility"),
        part_text(chosen) if chosen.used else "",
        _coordinates(d) if d.get("coordinates") in ("exact", "rounded") else "",
        t("left_out", what=hidden_names(d["hidden"])) if d["hidden"] else "",
    ]


def _coordinates(d: dict) -> str:
    if d["coordinates"] == "exact":
        return t("exact")
    return t("rounded", n=counted(d["decimal_places"], "place"))


def _rais_change(c: dict) -> str:
    """One change that was taken over from RAIS+: "SS/0004 Status: from “In use” to “Stored”"."""
    from .rais_dialog import t as rais

    old, new = (enum(c[k]) if c["what"] == "status" else isolated(c[k]) or t("nothing") for k in ("from", "to"))
    return f"\u2066{c['no']}\u2069 " + t("changed", what=rais(f"what_{c['what']}"), a=old, b=new)


def _rais_export(d: dict) -> list[str]:
    noun = {"facilities": "facility", "sources": "source"}.get(d["kind"], "row")
    return [counted(d["rows"], noun)]


def _incident(d: dict) -> list[str]:
    from .incident_dialogs import t as inc

    what = enum(d["kind"]) if "kind" in d else inc(f"st_{d['outcome']}")
    return [f"INC-{d['incident']:04d}", what, isolated(f"{d['nuclide']} {d['serial']}".strip())]


def _status(d: dict) -> list[str]:
    from .actions_dialogs import status_text

    text = isolated(d["text"]) if d.get("text") else t("action_no", n=d["action"])
    return [text, t("status", a=status_text(d["from"]), b=status_text(d["to"]))]


def _update(d: dict) -> list[str]:
    from .actions_dialogs import t as act

    names = {"description": "a_desc", "responsible": "a_resp", "due": "a_due", "note": "a_note"}
    return [isolated(d["text"])] + [
        t("changed", what=act(name), a=isolated(d[k][0]) or t("nothing"), b=isolated(d[k][1]) or t("nothing"))
        for k, name in names.items()
        if k in d
    ]


def _delete(d: dict) -> list[str]:
    from .actions_dialogs import status_text
    from .actions_dialogs import t as act

    names = {"responsible": "a_resp", "due": "a_due", "note": "a_note"}
    return [isolated(d["text"]), f"{act('a_status')}: {status_text(d['status'])}"] + [
        f"{act(name)}: {isolated(d[k])}" for k, name in names.items() if d.get(k)
    ]


def _inspection(d: dict) -> list[str]:
    who = t("inspector", what=isolated(d["inspector"])) if d.get("inspector") else ""
    return [d.get("date", ""), who, isolated(d.get("findings", "").replace("\n", " "))]


def _note_sent(d: dict) -> list[str]:
    from .feedback_dialogs import area_text
    from .feedback_dialogs import t as note

    return [note(f"k_{d['kind']}"), area_text(d["area"])]


def _actions_list(d: dict) -> list[str]:
    from .actions_dialogs import t as act

    return [t("view", what=act(d["view"])), counted(d["rows"], "row")]


def _notes_list(d: dict) -> list[str]:
    from .feedback_dialogs import t as note

    view = {"open": "s_open", "": "s_all"}.get(d["view"], f"st_{d['view']}")
    return [t("view", what=note(view)), counted(d["rows"], "row")]


def _plan_list(d: dict) -> list[str]:
    from .plan_dialog import PlanPage
    from .plan_dialog import t as plan

    key = next(k for k, days in PlanPage.PERIODS if days == d["period"])
    city = t("city", what=isolated(d["city"])) if d.get("city") else ""
    return [t("view", what=plan(key)), city, counted(d["rows"], "row")]


_DICTS = {
    "login_failed": lambda d: [t("failure", n=d["failures"])],
    "incident_report": _incident,
    "incident_close": _incident,
    "action_status": _status,
    "action_update": _update,
    "action_delete": _delete,
    "inspection_delete": _inspection,
    "feedback_add": _note_sent,
    "actions_print": _actions_list,
    "actions_pdf": _actions_list,
    "feedback_print": _notes_list,
    "feedback_pdf": _notes_list,
    "export_rais": _rais_export,
    "plan_print": _plan_list,
    "plan_pdf": _plan_list,
}
