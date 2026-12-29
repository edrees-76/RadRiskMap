"""Take out of libya_sites.json what is no hospital, fire station or police station, going by its own name.

OpenStreetMap files much else there: checkpoints, barracks, prisons, militias, traffic lights and passport
offices as "police"; oil-field pumping stations and even a minefield as "fire station"; pharmacies and health
centres as "hospital".  A response plan must not send anybody there.  Such "hospitals", and those that take no
injured people (eyes, teeth, skin, kidneys, maternity ...), become clinics, so the number of sensitive sites
around a facility does not change; such "police" and "fire stations" are left out.
Places without a name stay: the program shows them apart, as places to be checked.

This is a stopgap: an official list from the authorities should replace these entries.

    python clean_sites.py            # rewrites libya_sites.json (running it again changes nothing)
"""

import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

DATA = Path(__file__).with_name("libya_sites.json")
NOTE = "; hospitals, fire and police stations checked by name (clean_sites.py)"
LETTERS = str.maketrans("أإآةىئیک", "اااهيييك", "ـًٌٍَُِّْ")  # one spelling, no vowel marks
# what the name must say, and what it must not say (the Arabic name when there is one)
NAMES = {
    "hospital": (
        r"مستش[فغق]|مشف[يا]|مركز (طرابلس|بنغازي|مصراته|سبها|طبرق|الخمس|يفرن) الطبي|الكويفيه الصدريه|hospital|hopital",
        r"صحي|مستوصف|عياد|تحت الانشا|قديم\b|بيطر|اسنان|طبيعي|تاهيل|احتياجات|معاق|عيون|جلدي|سكر|الكلي\b"
        r"|عقلي|نفسي|درن|نساء|كبريتي",
    ),
    "fire_station": (r"اطفا(?!ل)|مطافي|الدفاع المدني|السلام|fire", r"foam"),
    "police": (
        r"مر?كز (ال)?شرطه|مدي?ريه (ال)?امن|^شرطه|شرطه النجده|قسم النجده|مكتب (شرطه|امن)|نقطه الامن الوطني"
        r"|^مركز (السبيعه|الحي الصناعي|حي الزهور)|police station|commissariat",
        r"مرور|بواب",
    ),
}


def plain(name: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", name).translate(LETTERS).lower().split())


def says(kind: str, name: str) -> bool:
    must, must_not = NAMES[kind]
    return bool(re.search(must, name)) and not re.search(must_not, name)


def kind_of(kind: str, name: str) -> str | None:
    """What the place counts as; None: leave it out."""
    if kind not in NAMES or not name or says(kind, name):
        return kind
    if kind == "police" and says("fire_station", name):
        return "fire_station"  # Nalut and Tamina
    return "clinic" if kind == "hospital" else None


def main() -> None:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    types, rows = data["types"], []
    moves: Counter[tuple[str, str | None]] = Counter()
    for code, lat, lon, ar, en in data["sites"]:
        old, new = types[code], kind_of(types[code], plain(ar or en))
        moves[old, new] += 1
        if new:
            rows.append([types.index(new), lat, lon, ar, en])
    data["sites"] = rows
    data["source"] = data["source"].removesuffix(NOTE) + NOTE
    DATA.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for (old, new), n in sorted(moves.items(), key=str):
        if old in NAMES:
            print(f"{old:13} -> {new or 'left out':13} {n}")


if __name__ == "__main__":
    main()
