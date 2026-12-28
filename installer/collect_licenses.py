"""Collect the license texts of every third-party component bundled with RadRiskMap.

python installer/collect_licenses.py [DIST]      (run from the project root)

Writes installer/licenses/ (installed to {app}\\licenses) from the curated texts in
installer/license_texts/ (the Qt wheels ship only a commercial-license reference, so the LGPL
text is kept there), plus THIRD_PARTY_NOTICES.txt and DATA_NOTICES.txt.  With DIST (the
PyInstaller one-folder output) it also checks that every package in the bundle is listed, so
the notices stay complete when dependencies change.
"""
from __future__ import annotations

import shutil
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "installer" / "license_texts"
OUT = ROOT / "installer" / "licenses"

# distribution (for the version), component, license, text files in license_texts/
COMPONENTS = [
    (None, "Python runtime", "PSF License 2.0", ["Python_PSF-2.0.txt"]),
    ("PySide6_Essentials", "Qt 6 / Qt for Python (PySide6, Shiboken6)", "GNU LGPL 3.0",
     ["Qt6_PySide6_Shiboken6_LGPL-3.0.txt", "GPL-3.0.txt"]),
    ("numpy", "NumPy (with OpenBLAS / LAPACK)", "BSD 3-Clause", ["numpy_BSD-3-Clause.txt"]),
    ("cryptography", "cryptography (with OpenSSL 3)", "Apache 2.0 / BSD 3-Clause",
     ["cryptography_LICENSE.txt", "cryptography_LICENSE_APACHE.txt", "cryptography_LICENSE_BSD.txt"]),
    ("cffi", "cffi", "MIT", ["cffi_LICENSE.txt"]),
    ("pycparser", "pycparser", "BSD 3-Clause", ["pycparser_LICENSE.txt"]),
    ("openpyxl", "openpyxl", "MIT", ["openpyxl_MIT.txt"]),
    ("et_xmlfile", "et_xmlfile", "MIT", ["et_xmlfile_MIT.txt"]),
    ("pywin32", "pywin32", "PSF License", ["pywin32_PSF.txt"]),
    (None, "Cairo font (headings)", "SIL Open Font License 1.1", ["Cairo_OFL-1.1.txt"]),
    (None, "SandiaDecay nuclear data (half-lives, extract)", "GNU LGPL 2.1", ["SandiaDecay_data_LGPL-2.1.txt"]),
    ("pyinstaller", "PyInstaller bootloader", "GPL 2.0 with bootloader exception",
     ["PyInstaller_bootloader_GPL-2.0-with-exception.txt"]),
]
# top-level folders in _internal that belong to the components above
KNOWN = {"PySide6", "shiboken6", "numpy", "numpy.libs", "cryptography", "pywin32_system32", "win32",
         "radriskmap", "openpyxl", "et_xmlfile"}

DATA_NOTICE = """\
Bundled data
============

National boundary and populated places of Libya
  OCHA Common Operational Dataset - Administrative Boundaries (COD-AB), Libya
  https://data.humdata.org/dataset/cod-ab-lby
  License: Creative Commons Attribution for Intergovernmental Organisations (CC BY-IGO 3.0)
  Changed by RadRiskMap: 17 more towns, other spellings of the names, the positions of Arrhaibat and Alharaba.

Population (2025, 100 m, constrained; WorldPop Global2 release R2025A)
  WorldPop (www.worldpop.org - School of Geography and Environmental Science, University of
  Southampton). Only the populated cells are kept, unchanged.
  License: Creative Commons Attribution 4.0 International (CC BY 4.0)

Main roads of Libya
  (c) OpenStreetMap contributors, extracted from the Humanitarian OpenStreetMap Team export
  hotosm_lby_roads (HDX, 2026-10); motorway to tertiary and unclassified roads, split at
  junctions and simplified to 15 m.
  License: Open Database License (ODbL 1.0) - https://www.openstreetmap.org/copyright

Hospitals, clinics, schools, universities, police and fire stations
  (c) OpenStreetMap contributors, extracted from the Humanitarian OpenStreetMap Team export
  hotosm_lby_points_of_interest (HDX, 2026-09-09); polygons reduced to their centre; places whose
  name shows that they are no hospital, fire station or police station were moved or left out
  (radriskmap/geo/data/clean_sites.py).
  License: Open Database License (ODbL 1.0) - https://www.openstreetmap.org/copyright
  The extracted file (radriskmap/geo/data/libya_sites.json) is itself available under the ODbL.

Radionuclide D-values and half-lives
  IAEA Safety Standards Series No. RS-G-1.9 (2005), Annex II, Table II-2, and
  EPR-D-VALUES 2006 (International Atomic Energy Agency), quoted for reference.
  Half-lives: SandiaDecay (Sandia National Laboratories), GNU LGPL 2.1 - see
  SandiaDecay_data_LGPL-2.1.txt.

RAIS / RAIS+ and the emblem of the IAEA
  RAIS (Regulatory Authority Information System) is a program of the International Atomic Energy
  Agency (IAEA). Its name and the emblem of the IAEA are shown only to say which program
  RadRiskMap exchanges data with. They belong to the IAEA and are not part of RadRiskMap;
  RadRiskMap is not a product of the IAEA, and the IAEA has not endorsed it. The use of the
  emblem needs the permission of the IAEA: https://www.iaea.org/about/logo-usage-guidelines
"""


def main(dist_dir: Path | None) -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    lines = ["RadRiskMap - third-party components", "=" * 36, "",
             "Each component keeps its own license; the full texts are in this folder.", ""]
    for dist, comp, lic, files in COMPONENTS:
        try:
            ver = (sys.version.split()[0] if comp.startswith("Python") else "") if dist is None else metadata.version(dist)
        except metadata.PackageNotFoundError:
            if dist != "pywin32":
                raise
            continue  # optional: bundled only when the build environment has it
        for f in files:
            shutil.copy(SRC / f, OUT / f)
        lines.append(f"- {comp} {ver}: {lic}  ({', '.join(files)})")
    lines += ["- Microsoft Visual C++ runtime: Microsoft Distributable Code", "",
              "LGPL notice: Qt / PySide6 are installed as separate, unmodified library files in the",
              "program's _internal folder; you may replace them with modified or newer compatible",
              "versions. Their source code is available from download.qt.io or on request from the",
              "publisher.", "", "Bundled data: see DATA_NOTICES.txt.", ""]
    (OUT / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(lines), encoding="utf-8")
    (OUT / "DATA_NOTICES.txt").write_text(DATA_NOTICE, encoding="utf-8")

    if dist_dir is not None:
        internal = Path(dist_dir) / "_internal"
        unknown = sorted(p.name for p in internal.iterdir()
                         if p.is_dir() and not p.name.endswith(".dist-info") and p.name not in KNOWN)
        if unknown:
            raise SystemExit(f"bundle contains unlisted packages: {unknown}")
    print(f"{len(list(OUT.iterdir()))} files -> {OUT}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
