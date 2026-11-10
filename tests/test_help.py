import subprocess
from datetime import date
from pathlib import Path

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.core.risk import RiskConfig
from radriskmap.gui import help_dialogs, i18n
from radriskmap.gui.help_dialogs import (REFERENCES, ReferencesDialog, breakdown_html, find_reference,
                                         methodology_html, reference_dirs)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def english():
    before = i18n.language()
    i18n.set_language("en")
    yield
    i18n.set_language(before)


def test_methodology_shows_the_weights_in_use_and_approval():
    text = methodology_html(RiskConfig())
    assert "proposed" in text and "differ" not in text
    tuned = RiskConfig(threat_modifier={"low": 0, "medium": 1, "high": 3}, thresholds=[4, 6, 8])
    text = methodology_html(tuned, {"ref": "LAEE-7/2026", "by": "Fictional committee", "date": "2026-11-01"})
    assert "LAEE-7/2026" in text and "Fictional committee" in text and "differ" in text
    assert "+3" in text and "score 4 to 5" in text and "score 8 or more" in text
    assert "less than 0.01" in text  # never swallowed as an HTML tag


def test_methodology_examples_are_live_and_arabic_uses_words_for_signs():
    i18n.set_language("ar")
    text = methodology_html(RiskConfig(), on=date(2026, 1, 1))
    assert "يضيف 1" in text and "يطرح 1" in text and "مثال 3:" in text


def test_breakdown_explains_and_only_suggests_real_improvements():
    fac = Facility("Fictional", 32, 13, setting="urban", security="partial", threat="medium",
                   sources=[Source("Co-60", 150, ref_date=date(2020, 1, 1)), Source("Cs-137", 1, status="disused")])
    text = breakdown_html(fac, RiskConfig(), date(2026, 1, 1))
    assert "Very High" in text and "score 9 → <b>7</b>" in text
    assert "central storage" not in text  # removing the small disused source changes nothing
    assert "not ranked" in breakdown_html(Facility("Empty", 32, 13), RiskConfig())
    secured = Facility("Fictional", 32, 13, security="adequate", sources=[Source("Co-60", 150)])
    assert "No simple change" in breakdown_html(secured, RiskConfig())


def test_references_are_found_in_program_folder_first(tmp_path, monkeypatch):
    prog, data = tmp_path / "prog", tmp_path / "data"
    monkeypatch.setattr(help_dialogs, "program_dir", lambda: prog)
    ref = REFERENCES[0]
    assert find_reference(ref, data / "x.rrm") is None
    (data / "References").mkdir(parents=True)
    (data / "References" / ref.file).write_bytes(b"%PDF")
    assert find_reference(ref, data / "x.rrm") == data / "References" / ref.file
    (prog / "References").mkdir(parents=True)
    (prog / "References" / ref.file).write_bytes(b"%PDF")
    assert find_reference(ref, data / "x.rrm") == prog / "References" / ref.file
    assert reference_dirs(data / "x.rrm") == [prog / "References", data / "References"]


def test_references_dialog_lists_all_six_with_iaea_links(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(help_dialogs, "program_dir", lambda: tmp_path)
    dialog = ReferencesDialog(tmp_path / "x.rrm")
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == len(REFERENCES) == 6 and len(dialog.buttons) == 6
    assert all(r.url.startswith("https://www-pub.iaea.org/") for r in REFERENCES)
    assert dialog.table.item(0, 3).text().startswith("No")


def test_reference_pdfs_never_enter_the_repository():
    for ref in REFERENCES:
        for place in (f"References/{ref.file}", f"build_exe/references/{ref.file}"):
            result = subprocess.run(["git", "check-ignore", "-q", place], cwd=ROOT)
            assert result.returncode == 0, place
