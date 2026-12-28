"""The audit log says in words what happened; what is stored never changes."""
import csv
import json
from datetime import UTC, datetime

import pytest
from test_gui_smoke import window  # noqa: F401  (fixture)

from radriskmap.core.model import Facility, Source
from radriskmap.db import Database
from radriskmap.gui import i18n
from radriskmap.gui.audit_text import details_text, local_time, target_text, without_marks


@pytest.fixture(params=["en", "ar"])
def lang(request):
    before = i18n.language()
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language(before)


def words(action, details, target=""):
    return without_marks(details_text(action, target, json.dumps(details) if isinstance(details, dict) else details))


def test_every_stored_form_is_put_into_words(lang):
    ar = lang == "ar"
    cases = [
        ("login_failed", {"event_id": "a1", "failures": 3}, "", "المحاولة الفاشلة رقم 3 على التوالي", "failed attempt no. 3 in a row"),
        ("incident_report", {"incident": 4, "kind": "stolen", "nuclide": "Ir-192", "serial": "S-1"}, "",
         "INC-0004 · مسروق · Ir-192 S-1", "INC-0004 · Stolen · Ir-192 S-1"),
        ("action_status", {"action": 7, "from": "open", "to": "done"}, "",
         "الإجراء رقم 7 · من «مفتوح» إلى «أُنجز — بانتظار التحقق»", "action no. 7 · from “Open” to “Done — awaiting verification”"),
        ("action_update", {"action": 7, "text": "Fence", "due": ["2026-01-01", "2026-02-01"], "note": ["", "seen"]}, "",
         "Fence · الموعد: من «2026-01-01» إلى «2026-02-01» · ملاحظة / دليل: من «فارغ» إلى «seen»",
         "Fence · Due: from “2026-01-01” to “2026-02-01” · Note / evidence: from “empty” to “seen”"),
        ("export_csv", {"facilities": 3, "coordinates": "rounded", "decimal_places": 2}, "",
         "3 منشآت · إحداثيات مقرّبة إلى منزلتين عشريتين", "3 facilities · coordinates rounded to 2 decimal places"),
        ("facility_pdf", {"facility": "Lab", "coordinates": "exact", "decimal_places": None}, "",
         "Lab · الإحداثيات الدقيقة", "Lab · exact coordinates"),
        ("actions_pdf", {"view": "t_overdue", "rows": 1}, "", "القائمة: المتأخرة فقط · صف واحد", "list: Overdue only · 1 row"),
        ("plan_pdf", {"period": None, "city": "", "rows": 632}, "", "القائمة: كل المنشآت · 632 صفاً", "list: All facilities · 632 rows"),
        ("feedback_pdf", {"view": "", "rows": 2}, "", "القائمة: الكل · صفان", "list: All · 2 rows"),
        ("report_pdf", "632", "", "632 منشأة", "632 facilities"),
        ("report_pdf", {"facilities": 3, "part": "summary"}, "", "ملخص للقيادة · 3 منشآت",
         "Summary for the leadership · 3 facilities"),
        ("report_pdf", {"facilities": 3, "part": "full", "coordinates": "exact", "decimal_places": None}, "",
         "التقرير الكامل · 3 منشآت · الإحداثيات الدقيقة", "Full report · 3 facilities · exact coordinates"),
        ("user_role", "viewer", "", "مشاهد", "Viewer"),
        ("screen_lock", "manual", "", "بطلب المستخدم", "by the user"),
        ("settings_change", "5 min", "auto_lock", "5 دقائق", "5 min"),
        ("settings_change", "thresholds, security_base", "risk_weights", "حدود مستويات الخطر، إجراءات الأمن",
         "limits of the risk levels, security measures"),
    ]
    for action, details, target, arabic, english in cases:
        assert words(action, details, target) == (arabic if ar else english), action


def test_an_unknown_entry_is_shown_as_it_was_stored(lang):
    assert words("facility_create", "Cs-137 5 GBq") == "Cs-137 5 GBq"
    assert words("something_new", {"a": 1, "b": "x"}) == "a: 1 · b: x"
    assert words("action_status", {"nothing": "known"}) == "nothing: known"  # not a crash
    assert words("screen_lock", "") == ""


def test_times_are_those_of_this_computer():
    stored = "2026-12-27T10:15:00+00:00"
    here = datetime(2026, 12, 27, 10, 15, tzinfo=UTC).astimezone()
    assert local_time(stored) == here.strftime("%Y-%m-%d %H:%M:%S")
    assert local_time("2026-12-27T10:15:00") == "2026-12-27 10:15:00"
    assert local_time("not a time") == "not a time"


def test_imports_say_how_many_facilities(lang):
    assert target_text("import_excel", "25") == ("25 منشأة" if lang == "ar" else "25 facilities")
    assert target_text("facility_update", "5: Lab") == "5: Lab"


def test_every_entry_of_a_used_database_has_words(window, tmp_path, monkeypatch):  # noqa: F811
    """The window and its CSV file: words first, then exactly what is stored."""
    from radriskmap.gui import auth_dialogs
    db = window.session.db
    fac = db.save(Facility("Fictional lab", 32.1, 20.1, sources=[Source("Cs-137", 1, serial="S-1")]))
    iid = db.save_inspection({"facility_id": fac.id, "facility": fac.name, "date": "2026-10-01"},
                             [{"description": "Fence", "due": "2026-11-01"}])
    db.save_inspection({"id": iid, "facility_id": fac.id, "facility": fac.name, "date": "2026-10-01"}, [])
    dlg = auth_dialogs.AuditDialog(window.session)
    assert not any("{" in dlg.table.item(r, 4).text() for r in range(dlg.table.rowCount()))
    out = tmp_path / "audit.csv"
    monkeypatch.setattr(auth_dialogs.QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    dlg._export()
    rows = list(csv.reader(out.open(encoding="utf-8-sig")))
    gone = next(r for r in rows if r[6] == "action_delete")
    assert "Fence" in gone[4] and json.loads(gone[8])["text"] == "Fence" and "{" not in gone[4]
    dlg.table.selectRow(next(r for r, x in enumerate(dlg.rows) if x["action"] == "action_delete"))
    assert "Fence" in dlg.whole.text() and not dlg.whole.isHidden()
    dlg.deleteLater()


# ---------------------------------------------------------------- corrective actions leave a trace
@pytest.fixture
def saved():
    db = Database(user="analyst1")
    fac = db.save(Facility("Fictional lab", 32.1, 20.1, sources=[Source("Cs-137", 1)]))
    rec = {"facility_id": fac.id, "facility": fac.name, "date": "2026-10-01"}
    rec["id"] = db.save_inspection(rec, [
        {"description": "Fence", "responsible": "RPO", "due": "2026-11-01"},
        {"description": "Alarm", "due": "2026-12-01"}])
    return db, rec


def entries(db, action):
    return [json.loads(e["details"]) for e in db.audit() if e["action"] == action]


def test_an_action_left_out_when_saving_is_logged_with_its_text(saved):
    db, rec = saved
    keep = [dict(a) for a in db.actions() if a["description"] == "Alarm"]
    db.save_inspection(rec, keep)
    [gone] = entries(db, "action_delete")
    assert (gone["text"], gone["status"], gone["responsible"], gone["due"]) == ("Fence", "open", "RPO", "2026-11-01")
    assert [a["description"] for a in db.actions()] == ["Alarm"]


def test_changes_made_in_the_inspection_window_are_logged(saved):
    db, rec = saved
    rows = [dict(a) for a in db.actions()]
    rows[0].update(status="done", due="2026-11-20")
    db.save_inspection(rec, rows)
    [status], [change] = entries(db, "action_status"), entries(db, "action_update")
    assert (status["from"], status["to"], status["text"]) == ("open", "done", "Fence")
    assert change["due"] == ["2026-11-01", "2026-11-20"] and "responsible" not in change
    db.save_inspection(rec, [dict(a) for a in db.actions()])  # nothing changed: nothing logged
    assert len(entries(db, "action_status")) == len(entries(db, "action_update")) == 1


def test_a_deleted_inspection_leaves_its_text_and_actions(saved):
    db, rec = saved
    db.delete_inspection(rec["id"], rec["facility"])
    assert db.actions() == [] and db.inspections() == []
    assert {e["text"] for e in entries(db, "action_delete")} == {"Fence", "Alarm"}
    assert entries(db, "inspection_delete")[0]["date"] == "2026-10-01"
    db.delete_inspection(rec["id"], rec["facility"])  # already gone: no second entry
    assert len(entries(db, "inspection_delete")) == 1 and db.verify_audit() is None
