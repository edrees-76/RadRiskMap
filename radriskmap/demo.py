"""Fictional demo facilities for training and testing — NOT real source locations."""

from __future__ import annotations

from datetime import date

from .core.model import Facility, Source


def demo_facilities(suffix: str, arabic: bool) -> list[Facility]:
    def n(en: str, ar: str) -> str:
        return (ar if arabic else en) + suffix

    def c(en: str, ar: str) -> str:
        return ar if arabic else en

    return [
        Facility(
            n("Radiotherapy Centre A", "مركز علاج بالأشعة أ"),
            32.872,
            13.170,
            "medical",
            city=c("Tripoli", "طرابلس"),
            setting="urban",
            security="partial",
            threat="medium",
            sources=[Source("Co-60", 220, "TBq", date(2021, 3, 1))],
        ),
        Facility(
            n("Blood Irradiator Unit B", "وحدة تشعيع الدم ب"),
            32.105,
            20.090,
            "medical",
            city=c("Benghazi", "بنغازي"),
            setting="urban",
            security="adequate",
            sources=[Source("Cs-137", 1500, "Ci", date(2015, 6, 1))],
        ),
        Facility(
            n("Industrial Radiography Co. C", "شركة تصوير صناعي ج"),
            30.430,
            19.600,
            "industrial",
            city=c("Brega", "البريقة"),
            setting="remote",
            security="inadequate",
            threat="high",
            incidents=True,
            sources=[
                Source("Ir-192", 2.5, "TBq", date(2026, 7, 1), mobile=True),
                Source("Se-75", 1.0, "TBq", date(2026, 8, 1), mobile=True),
            ],
        ),
        Facility(
            n("Well Logging Base D", "قاعدة تسجيل آبار د"),
            30.520,
            18.560,
            "oil_gas",
            city=c("Ras Lanuf", "راس لانوف"),
            setting="rural",
            security="partial",
            threat="medium",
            sources=[
                Source("Am-241/Be", 0.74, "TBq", date(2012, 1, 1), mobile=True),
                Source("Cs-137", 0.07, "TBq", date(2012, 1, 1), mobile=True),
            ],
        ),
        Facility(
            n("Nuclear Medicine Dept. E", "قسم الطب النووي هـ"),
            32.380,
            15.080,
            "medical",
            city=c("Misrata", "مصراتة"),
            setting="urban",
            security="adequate",
            sources=[
                Source("Mo-99", 20, "GBq", date(2026, 10, 1), form="dispersible"),
                Source("I-131", 10, "GBq", date(2026, 10, 1), form="dispersible"),
            ],
        ),
        Facility(
            n("Disused Source Store F", "مخزن مصادر مهملة و"),
            32.760,
            12.740,
            "storage",
            city=c("Zawiya", "الزاوية"),
            setting="suburban",
            security="inadequate",
            threat="medium",
            sources=[
                Source("Co-60", 15, "TBq", date(2008, 1, 1), status="disused"),
                Source("Cs-137", 0.5, "TBq", date(2000, 1, 1), status="disused"),
                Source("Ra-226", 0.002, "TBq", date(1985, 1, 1), status="disused"),
            ],
        ),
        Facility(
            n("University Lab G", "مختبر جامعي ز"),
            27.050,
            14.440,
            "research",
            city=c("Sabha", "سبها"),
            setting="urban",
            security="partial",
            sources=[
                Source("Cs-137", 370, "MBq", date(2018, 1, 1)),
                Source("Co-60", 37, "MBq", date(2018, 1, 1)),
            ],
        ),
        Facility(
            n("Level Gauge Plant H", "مصنع مقاييس مستوى ح"),
            32.070,
            23.950,
            "industrial",
            city=c("Tobruk", "طبرق"),
            setting="suburban",
            security="partial",
            sources=[Source("Cs-137", 1.85, "GBq", date(2016, 1, 1)) for _ in range(4)],
        ),
    ]
