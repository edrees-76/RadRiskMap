from datetime import date, timedelta

import pytest

from radriskmap.core.model import Facility, Source
from radriskmap.core.validate import ValidationError, validate_facility
from radriskmap.db import Database
from radriskmap.excel_io import build_facilities
from radriskmap.register_import import Table, convert, guess_mapping


@pytest.mark.parametrize("activity", [-1, 0, float("nan"), float("inf"), True])
def test_core_rejects_invalid_activity(activity, tmp_path):
    f = Facility("A", 32, 13, sources=[Source("Co-60", activity)])
    with pytest.raises(ValidationError, match="activity"):
        validate_facility(f)
    db = Database(tmp_path / "v.db")
    with pytest.raises(ValidationError):
        db.save(f)
    assert not db.facilities() and not db.audit()


@pytest.mark.parametrize("field,value", [("lat", 45), ("lon", float("nan")),
                                          ("setting", "unknown"), ("security", "bad"),
                                          ("threat", "bad"), ("type", "bad")])
def test_facility_fields(field, value):
    f = Facility("A", 32, 13)
    setattr(f, field, value)
    with pytest.raises(ValidationError):
        validate_facility(f)


@pytest.mark.parametrize("field,value", [("ref_date", date.today() + timedelta(days=1)),
                                          ("status", "bad"), ("form", "bad"), ("unit", "kg")])
def test_source_fields(field, value):
    s = Source("Co-60", 1)
    setattr(s, field, value)
    with pytest.raises(ValidationError):
        validate_facility(Facility("A", 32, 13, sources=[s]))


def test_boundary_coordinates_warn_without_rejecting():
    assert validate_facility(Facility("Border", 19.2, 13)) == ["coords_review"]
    assert validate_facility(Facility("A", 32, 13)) == []


@pytest.mark.parametrize("field,value", [("activity", 0), ("activity", "nan"),
                                          ("ref_date", "2999-01-01"), ("security", "bad"),
                                          ("lat", 80)])
def test_both_import_routes_reject_invalid_data(field, value):
    rec = dict(name="A", lat=32, lon=13, nuclide="Co-60", activity=1)
    rec[field] = value
    direct = build_facilities([(2, rec)])
    table = Table(list(rec), [list(rec.values())])
    external = convert(table, guess_mapping(table.headers))
    assert direct.errors and external.errors
    assert not direct.facilities and not external.facilities
