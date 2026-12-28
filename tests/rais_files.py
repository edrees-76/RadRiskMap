"""Fictional files in the exact shape in which RAIS+ exports its lists: one sheet with the internal names as
headings, every cell a text without an address, look-ups by their names, an empty value as an empty text.
Where a cell may hold several values, RAIS+ begins with a space and writes "&" as "&amp;".  A value with a
unit is "3.7E+03 MBq"; without its number a space and the unit are left, and without both the space."""
import zipfile
from xml.sax.saxutils import escape

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006"
_PARTS = {
    "[Content_Types].xml": f'<Types xmlns="{_PKG}/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
    'spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.'
    'spreadsheetml.worksheet+xml"/></Types>',
    "_rels/.rels": f'<Relationships xmlns="{_PKG}/relationships"><Relationship Id="R1" Type="{_REL}/officeDocument"'
    ' Target="/xl/workbook.xml"/></Relationships>',
    "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{_PKG}/relationships"><Relationship Id="R2"'
    f' Type="{_REL}/worksheet" Target="/xl/worksheets/sheet1.xml"/></Relationships>',
}
FACILITY = ("Address", "District", "Name", "FacilityStatus", "Fax", "LegalPerson", "Phone", "Practices", "Region",
            "RAN", "ServiceProvider", "Id")
SOURCE = ("Activity", "CurrentRadioActivity", "SealedCategory", "SecurityGroup", "ISOCompliance", "Manufacturer",
          "ActivityDate", "Name", "Nuclide", "RecommendedWorkingLife", "RAN", "SealedCategoryManual", "SealedModel",
          "SecurityLevelManual", "SerialNumber", "Id")
SEVERAL = ("Practices", "Nuclide")
WITH_UNIT = ("Activity", "CurrentRadioActivity", "RecommendedWorkingLife")
HISTORY = ("Comments", "Department", "Facility", "FacilityAuditDate", "Name", "PhysicalBarrier", "SourceStatus",
           "SealedSource", "SecurityPlan", "StatusDate", "Id")


def rid(n: int) -> str:
    """A made-up identifier, as RAIS+ writes them."""
    return f"00000000-0000-4000-8000-{n:012x}"


def amount(value: float, unit: str) -> str:
    """A value with its unit, as RAIS+ writes it: up to twelve digits, and an exponent."""
    number, _, power = f"{value:.11E}".partition("E")
    return f"{number.rstrip('0').rstrip('.')}E{power} {unit}"


def export(path, sheet: str, headings, rows):
    """``rows``: dictionaries by heading; what is missing is an empty value."""
    def line(cells):
        inner = "".join(f'<x:c t="str"><x:v>{escape(str(c))}</x:v></x:c>' for c in cells)
        return f"<x:row>{inner}</x:row>"

    def value(row, h):
        if h in WITH_UNIT and not row.get(h):  # the present activity has at least the unit of the other one
            return " " + (str(row.get("Activity", "")).partition(" ")[2] if h == "CurrentRadioActivity" else "")
        return f" {escape(str(row[h]))}" if h in SEVERAL and row.get(h) else row.get(h, "")

    body = "".join([line(headings), *(line([value(row, h) for h in headings]) for row in rows)])
    unknown = {k for row in rows for k in row} - set(headings)
    assert not unknown, unknown
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in _PARTS.items():
            z.writestr(name, '<?xml version="1.0" encoding="utf-8"?>' + text)
        z.writestr("xl/workbook.xml", f'<?xml version="1.0" encoding="utf-8"?><x:workbook xmlns:x="{_MAIN}">'
                   f'<x:sheets><x:sheet name="{escape(sheet)}" sheetId="1" r:id="R2" xmlns:r="{_REL}"/></x:sheets>'
                   "</x:workbook>")
        z.writestr("xl/worksheets/sheet1.xml", f'<?xml version="1.0" encoding="utf-8"?><x:worksheet xmlns:x="{_MAIN}">'
                   f"<x:sheetData>{body}</x:sheetData></x:worksheet>")
    return path


def facilities(path, *rows):
    return export(path, "Facility", FACILITY, rows)


def sources(path, *rows):
    return export(path, "SealedSource", SOURCE, rows)


def history(path, *rows):
    return export(path, "SealedSourceStatusHistory", HISTORY, rows)
