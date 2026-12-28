"""The fictional RAIS+ files of docs/samples, with which the manual lets the user practise the import."""
from pathlib import Path

import pytest

from radriskmap.rais.compare import compare
from radriskmap.rais.reader import is_rais_file, read
from radriskmap.register_import import read_table

SAMPLES = Path(__file__).resolve().parents[1] / "docs" / "samples"


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_the_training_files_import_as_the_manual_shows(lang):
    files = sorted(SAMPLES.glob(f"RAIS_SAMPLE_*_{lang}.xlsx"))
    assert [f.name.split("_")[3] for f in files] == ["facilities", "sources", "history"]
    assert all(map(is_rais_file, files))
    data = read(files)
    assert not data.problems and not data.order_unclear
    plan = compare(data, [], {})
    assert [n.facility.city != "" for n in plan.facilities] == [True, True, False, True]
    assert [n.rais.no for n in plan.facilities if not n.how] == ["FAC/0003"]  # its town is to be chosen
    assert len(plan.sources) == 5 and not plan.changes and not plan.problems


def test_the_table_of_another_program_is_not_taken_for_a_file_of_rais():
    path = SAMPLES / "Register_SAMPLE.csv"
    assert not is_rais_file(path)
    assert len(read_table(path).rows) > 3
