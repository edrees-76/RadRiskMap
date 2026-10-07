<p align="center"><img src="radriskmap/gui/assets/logo_full.png" width="360" alt="RadRiskMap"></p>

# RadRiskMap

**National radiological risk map for Libya**: a register of radioactive sources and the facilities
that hold them, automatic IAEA categorization, a Farmer-curve risk assessment, and an offline map.

> **الخريطة الوطنية للمخاطر الإشعاعية في ليبيا**: سجل للمصادر المشعة والمنشآت، مع تصنيف تلقائي وفق
> الوكالة الدولية للطاقة الذرية، وتقييم للمخاطر على أساس منحنى Farmer، وخريطة تعمل دون إنترنت.
> الواجهة بالعربية والإنجليزية.

Methodology and roadmap: [`docs/DESIGN_ar.md`](docs/DESIGN_ar.md).

## Features (v0.2)

- Facilities and sources register, held in an encrypted `.rrm` file (AES-256-GCM, per-user
  key wrapping with scrypt); users with administrator / analyst / viewer roles; an audit log.
  No network access. A database on a shared folder is edited by one person at a time (lock file;
  others open it read-only) and a save never overwrites someone else's; automatic screen lock.
- Library of 349 radionuclides (IAEA RS-G-1.9 / EPR-D-VALUES D-values, SandiaDecay half-lives);
  decay correction to today.
- A/D and aggregate A/D per facility; IAEA category 1–5 (RS-G-1.9).
- Consequence (C) and likelihood (L) scores and a four-level risk classification. Weights are edited on
  screen (Administration > Settings) with a preview, kept in the encrypted database, and the committee
  approval is recorded and printed in the report.
- What-if analysis, and facilities ranked by the gain of better security / removing disused sources.
- Dashboard with follow-up alerts; inspection log; source history with field locations of mobile sources.
- Main roads (OpenStreetMap), road distance to the nearest hospital / fire / police station, and a
  response plan with candidate staging points outside the cordon (wind-aware).
- Offline vector map of Libya (national outline, 97 cities and towns) with risk-coloured
  facilities, a legend, a scale bar, a latitude/longitude grid and a cursor read-out
  (coordinates and nearest city).
- Cordon circles from IAEA EPR-First Responders: 30 / 100 / 300 / 400 m.
- Farmer chart with every facility plotted.
- Export of the ranked list to CSV, GeoJSON (ArcGIS Pro / QGIS) and KML (Google Earth).
- Excel import / export of the register, with a bilingual template and drop-down lists.
- Import of external registers (RAIS+ exports or any Excel / CSV) by automatic column matching, with
  flexible radionuclide spellings and approximate city locations for rows without coordinates.
- PDF report (Arabic or English): summary, ranked list, map, Farmer chart, facility details.
- Population estimates within each cordon radius and 1 / 5 km (WorldPop 2025, 100 m), a
  population-density map layer, and a suggested "surroundings" class.
- Import of HotSpot dose / deposition contours (KML) and any KML / KMZ / GeoJSON layer, with the
  people, sensitive sites and facilities inside each contour; layers are kept in the encrypted database.
- Arabic (RTL, default) and English UI, light / dark mode, with user manuals in both languages (Help menu, F1).
- Code signing hook for the builds (`build_exe/sign.sh`, see `docs/CODE_SIGNING_ar.md`).

## Running

```bash
pip install PySide6 numpy openpyxl cryptography
python -m radriskmap
python -m pytest tests -q
```

The database is stored at `%APPDATA%\RadRiskMap\radriskmap.rrm` by default; on first start the
program asks for an administrator account. An old unencrypted `.db` is converted on opening. Use
*File › New/Open Database* to work with another file. Use *Data › Load Demo Data* to load fictional
training facilities.

## Building

```bash
bash build_exe/build.sh               # portable one-file exe -> build_exe/dist/RadRiskMap.exe
python docs/tools/make_screenshots.py # manual screenshots (demo data, temporary database)
python docs/tools/build_manual.py     # docs/RadRiskMap_User_Manual_{AR,EN}.pdf (needs Chrome)
bash build_exe/build_installer.sh     # installer -> installer/Output/RadRiskMap_Setup_0.2.0.exe
```

The installer (Inno Setup 6) installs for all users, offers a desktop shortcut and the `.rrm`
file association, installs the third-party license texts, and never removes the user's
databases or backups on uninstall.

## Data and credits

- Base map: national boundary and populated places from OCHA COD-AB Libya (CC BY-IGO).
  Libya's former districts (sha'biyat) are no longer an administrative level, so the map shows
  cities instead; official municipality (baladiya) boundaries can be added once available.
- Hospitals, clinics, schools, universities, police and fire stations: © OpenStreetMap
  contributors (ODbL 1.0), HOT export `hotosm_lby_points_of_interest` (HDX, 2026-09-09).
- Population: WorldPop 2025 constrained, 100 m, Global2 release R2025A (www.worldpop.org, CC BY 4.0).
- Main roads: © OpenStreetMap contributors (ODbL 1.0), HOT export on HDX.
- D-values: IAEA RS-G-1.9 Annex II, Table II-2 (Ba-133, C-14: EPR-D-VALUES 2006), checked
  value by value against the IAEA documents and pinned by `tests/test_nuclides.py`.
- Qt / PySide6 (LGPL-3.0).

Designed & developed by **Edrees F. Hery** (2026).

Source locations are security-sensitive. Keep databases on controlled, offline machines. Results
support expert judgement; they do not replace it.
