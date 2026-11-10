"""Build nuclides.json: D-values (IAEA) and half-lives (SandiaDecay) for the radionuclide library.

    python radriskmap/core/data/build_nuclides.py EPR_D_TEXT SANDIA_DECAY_XML

EPR_D_TEXT        text extracted from IAEA EPR-D-VALUES 2006 (Appendix table "D-value (TBq)")
SANDIA_DECAY_XML  sandia.decay(.nocoinc.min).xml from SandiaDecay (Sandia National Laboratories, LGPL-2.1)

D-values of RS-G-1.9 Annex II Table II-2 take precedence (they are the values the categorization
uses); EPR-D-VALUES adds the other radionuclides that have a finite D-value ("UL" = unlimited
are left out).  "+" in EPR-D-VALUES means the D-value includes the progeny; the name is kept
without the "+".
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).with_name("nuclides.json")
DAY_S = 86400.0

# RS-G-1.9 Annex II Table II-2 (TBq) - pinned by tests/test_nuclides.py
RSG19 = {
    "Am-241": 0.06,
    "Am-241/Be": 0.06,
    "Au-198": 0.2,
    "Cd-109": 20,
    "Cf-252": 0.02,
    "Cm-244": 0.05,
    "Co-57": 0.7,
    "Co-60": 0.03,
    "Cs-137": 0.1,
    "Fe-55": 800,
    "Gd-153": 1,
    "Ge-68": 0.07,
    "H-3": 2000,
    "I-125": 0.2,
    "I-131": 0.2,
    "Ir-192": 0.08,
    "Kr-85": 30,
    "Mo-99": 0.3,
    "Ni-63": 60,
    "P-32": 10,
    "Pd-103": 90,
    "Pm-147": 40,
    "Po-210": 0.06,
    "Pu-238": 0.06,
    "Pu-239/Be": 0.06,
    "Ra-226": 0.04,
    "Ru-106": 0.3,
    "Se-75": 0.2,
    "Sr-90": 1,
    "Tc-99m": 0.7,
    "Tl-204": 20,
    "Tm-170": 20,
    "Yb-169": 0.3,
}
# neutron sources: the half-life is the alpha emitter's
COMPOUND = {"Am-241/Be": "Am-241", "Pu-239/Be": "Pu-239"}


def parse_epr(text: str) -> dict[str, float]:
    pat = re.compile(r"^\s*([A-Z][a-z]?-\d+m?)\+?\s+(\d\.E[+-]\d{2})\b", re.M)
    out: dict[str, float] = {}
    for name, d in pat.findall(text):
        out.setdefault(name, float(d))
    return out


def parse_sandia(xml: str) -> dict[str, float]:
    """symbol -> half-life (days) for every nuclide with a finite half-life."""
    out: dict[str, float] = {}
    for m in re.finditer(r"<n\b([^>]*)/?>", xml):
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        s, hl = attrs.get("s"), attrs.get("hl")
        if not s or not hl or hl == "INF":
            continue
        mm = re.fullmatch(r"([A-Z][a-z]?)(\d+)(m\d?)?", s)
        if not mm:
            continue
        name = f"{mm.group(1)}-{mm.group(2)}{'m' if mm.group(3) else ''}"
        out.setdefault(name, float(hl) / DAY_S)
    return out


def build(epr_text: str, sandia_xml: str) -> list[list]:
    d_values = parse_epr(epr_text)
    halflife = parse_sandia(sandia_xml)
    d_values.update(RSG19)
    rows, missing = [], []
    for name, d in sorted(d_values.items(), key=lambda kv: _sort_key(kv[0])):
        hl = halflife.get(COMPOUND.get(name, name))
        if hl is None:
            missing.append(name)
            continue
        rows.append([name, d, round(hl, 9) if hl < 1 else round(hl, 6)])
    if missing:
        print("no half-life (left out):", ", ".join(missing))
    return rows


def _sort_key(name: str) -> tuple[str, int, str]:
    m = re.match(r"([A-Z][a-z]?)-(\d+)", name)
    return (m.group(1), int(m.group(2)), name) if m else (name, 0, name)


if __name__ == "__main__":
    epr = Path(sys.argv[1]).read_text(encoding="utf-8")
    xml = Path(sys.argv[2]).read_text(encoding="utf-8", errors="replace")
    rows = build(epr, xml)
    OUT.write_text(
        json.dumps(
            {
                "sources": {
                    "d_values": "IAEA RS-G-1.9 (2005) Annex II Table II-2; IAEA EPR-D-VALUES 2006",
                    "half_lives": "SandiaDecay (Sandia National Laboratories), LGPL-2.1",
                },
                "fields": ["name", "d_value_tbq", "half_life_days"],
                "nuclides": rows,
            },
            ensure_ascii=False,
            indent=0,
        ),
        encoding="utf-8",
    )
    print(f"{len(rows)} radionuclides -> {OUT}")
