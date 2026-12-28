"""A stand-in for RAIS+ in the tests: it takes files by the rules of its import page, and exports its lists.

The rules: only the headings of the first sheet are fields, spelled as inside RAIS+, and a heading that is no
field refuses the whole file; the values of its lists are given by their identifiers; a mandatory field may
not be empty; numbers and names of facilities are unique; an activity has an exponent, and none of the signs
that depend on the language of the user; a date is a date cell, or a text with the month first; records are
only added, never changed."""
import re
from datetime import datetime
from decimal import Decimal

import rais_files as files
from openpyxl import load_workbook

from radriskmap.rais.lists import built_in

FIELDS = {
    "Facility": {"Name", "FacilityStatus", "RAN", "Address", "District", "Region", "Practices", "LegalPerson",
                 "Phone", "Fax", "ServiceProvider"},
    "SealedSource": {"RAN", "Activity", "ActivityDate", "Nuclide", "SerialNumber", "Manufacturer", "SealedModel",
                     "Name"},
    "History": {"Facility", "SourceStatus", "StatusDate", "Comments", "Department"},
}
MANDATORY = {"Facility": ("Name", "FacilityStatus", "RAN"), "SealedSource": ("RAN",),
             "History": ("Facility", "SourceStatus", "StatusDate")}
LOOK_UP = {"FacilityStatus": "FacilityStatus", "District": "District", "Region": "Region", "Practices": "Practice",
           "Nuclide": "Nuclide", "SourceStatus": "SourceStatus", "Facility": "Facility"}
SEVERAL = {"Practices", "Nuclide"}  # look-ups that take more than one identifier
WITH_HISTORY = {"SealedSource"}  # only here has the file a SourceId, which its second sheet points to
UNIQUE = {"Facility": ("Name", "RAN"), "SealedSource": ("RAN",), "History": ()}


class Refused(Exception):
    pass


class FakeRais:
    def __init__(self, folder, day_first=True):
        self.folder = folder
        self.day = "%d/%m/%Y" if day_first else "%m/%d/%Y"
        self.lists = {k: dict(v) for k, v in built_in().items()}
        self.lists["District"] = {"Tripoli": files.rid(901), "Brega": files.rid(902)}
        self.records = {"Facility": [], "SealedSource": [], "History": []}
        self.failed = []  # "sheet row: reason" of the last import
        self.made = 0

    # ---- what the user does in RAIS+
    def _new(self, kind, values):
        self.made += 1
        self.records[kind].append({**values, "Id": files.rid(1000 + self.made)})
        return self.records[kind][-1]

    def add_facility(self, name, **values):
        no = f"FAC/{1 + sum(r['RAN'].startswith('FAC') for r in self.records['Facility']):04d}"
        return self._new("Facility", {"RAN": no, "Name": name, "FacilityStatus": "In Operation", **values})

    def add_source(self, facility, status="In Use", day=datetime(2024, 5, 6), **values):
        no = f"SS/{1 + sum(r['RAN'].startswith('SS') for r in self.records['SealedSource']):04d}"
        source = self._new("SealedSource", {"RAN": no, **values})
        self.set_state(source, facility, status, day)
        return source

    def set_state(self, source, facility, status, day):
        self._new("History", {"SealedSource": source["RAN"], "Facility": facility["Name"], "SourceStatus": status,
                              "StatusDate": day})

    def find(self, kind, number):
        [record] = [r for r in self.records[kind] if r["RAN"] == number]
        return record

    # ---- its import page
    def take(self, kind, path):
        """Import a file; the number of new records of the main sheet (the refused rows are in ``failed``)."""
        self.failed = []
        book = load_workbook(path)
        first, *others = book.worksheets
        head, *rows = list(first.iter_rows(values_only=True))
        unknown = [h for h in head if h not in FIELDS[kind] and (h != "SourceId" or kind not in WITH_HISTORY)]
        assert not unknown, f"Column Attribute Mapping should be valid: {unknown}"  # and nothing is imported
        assert not set(MANDATORY[kind]) - set(head), "a mandatory field has no column"
        parents = {}
        for i, row in enumerate(rows, start=2):
            values = dict(zip(head, row, strict=True))
            try:
                parents[values.pop("SourceId", i)] = self._new(kind, self._checked(kind, values))
            except Refused as why:
                self.failed.append(f"{first.title} {i}: {why}")
        for sheet in others:
            assert sheet.title == "HistoryRecords", sheet.title
            head, *rows = list(sheet.iter_rows(values_only=True))
            for i, row in enumerate(rows, start=2):
                values = dict(zip(head, row, strict=True))
                linked = "SealedSourceId" in values  # the column that takes the new source
                values.pop("SealedSourceId", None)
                parent = parents.get(values.pop("ParentSourceId"))
                try:
                    if parent is None:
                        raise Refused("its source was not imported")
                    self._new("History", {**self._checked("History", values), "SealedSource": parent["RAN"] if linked else ""})
                except Refused as why:
                    self.failed.append(f"{sheet.title} {i}: {why}")
        return len(parents)

    def _checked(self, kind, values):
        out = {}
        for name, value in values.items():
            if value is None or value == "":
                if name in MANDATORY[kind]:
                    raise Refused(f"{name} is mandatory")
                continue
            if name in LOOK_UP:
                parts = str(value).split(",") if name in SEVERAL else [str(value)]
                value = ", ".join(self._named(LOOK_UP[name], p.strip()) for p in parts)
            elif name == "Activity":
                number, _, unit = str(value).partition(",")
                if not re.fullmatch(r"[0-9]+E[0-9]+", number):
                    raise Refused(f"{name} is not valid")
                value = (int(Decimal(number)), self._named("ActivityUnit", unit.strip()))
            elif name.endswith("Date") and not isinstance(value, datetime):
                value = datetime.strptime(str(value), "%m/%d/%Y %H:%M:%S")
            out[name] = value
        for name in UNIQUE[kind]:
            if any(r.get(name) == out[name] for r in self.records[kind]):
                raise Refused(f"{name} is there already: {out[name]}")
        return out

    def _named(self, name, rid):
        values = {r["Name"]: r["Id"] for r in self.records["Facility"]} if name == "Facility" else self.lists[name]
        found = [k for k, v in values.items() if v == rid]
        if not found:
            raise Refused(f"{name}: no such identifier: {rid}")
        return found[0]

    # ---- "Export" of its lists
    def _text(self, value):
        if isinstance(value, datetime):
            return value.strftime(self.day)
        return files.amount(*value) if isinstance(value, tuple) else value

    def _export(self, kind, name, headings, rows):
        rows = [{k: self._text(v) for k, v in r.items() if k in headings} for r in rows]
        return files.export(self.folder / f"{name}.xlsx", kind, headings, rows)

    def facilities(self, name="Facilities"):
        return self._export("Facility", name, files.FACILITY, self.records["Facility"])

    def sources(self, name="Sealed Sources"):
        """Its list shows a source with its status: one that has none is not in it."""
        placed = {h["SealedSource"] for h in self.records["History"]}
        return self._export("SealedSource", name, files.SOURCE, [r for r in self.records["SealedSource"] if r["RAN"] in placed])

    def history(self, name="Sealed Source History"):
        return self._export("SealedSourceStatusHistory", name, files.HISTORY, self.records["History"])

    def values(self, name):
        rows = [{"Name": k, "Id": v} for k, v in self.lists[name].items()]
        return files.export(self.folder / f"{name}.xlsx", name, ("Name", "Id"), rows)

    def export(self):
        """The three lists that RadRiskMap asks for."""
        return [self.facilities(), self.sources(), self.history()]
