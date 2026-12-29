<p align="center"><img src="radriskmap/gui/assets/logo_full.png" width="360" alt="RadRiskMap"></p>

# RadRiskMap

**National radiological risk map for Libya**: a register of radioactive sources and the facilities
that hold them, automatic IAEA categorization, a Farmer-curve risk assessment, and an offline map.

> **الخريطة الوطنية للمخاطر الإشعاعية في ليبيا**: سجل للمصادر المشعة والمنشآت، مع تصنيف تلقائي وفق
> الوكالة الدولية للطاقة الذرية، وتقييم للمخاطر على أساس منحنى Farmer، وخريطة تعمل دون إنترنت.
> الواجهة بالعربية والإنجليزية.

Methodology and roadmap: [`docs/DESIGN_ar.md`](docs/DESIGN_ar.md).

## Features (v0.4)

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
- Offline vector map of Libya (national outline, 114 cities and towns) with risk-coloured
  facilities, a legend, a scale bar, a latitude/longitude grid and a cursor read-out
  (coordinates and nearest city).
- Cordon circles from IAEA EPR-First Responders: 30 / 100 / 300 / 400 m.
- Farmer chart with every facility plotted.
- Export of the ranked list to CSV, GeoJSON (ArcGIS Pro / QGIS) and KML (Google Earth).
- Excel import / export of the register, with a bilingual template and drop-down lists. Before anything is
  saved, the import lists new facilities, new sources of registered facilities and repeated rows.
- **Exchange with RAIS+**, the register program of the IAEA (Regulatory Authority Information System): facilities
  and sealed sources can be entered in either program. The lists that RAIS+ exports are compared with the register
  and imported after a check; files for the import page of RAIS+, and a list of what has to be entered there by
  hand, go the other way.
- Import of external registers (any Excel / CSV) by automatic column matching, with flexible radionuclide
  spellings and approximate city locations for rows without coordinates.
- **Five reports** (PDF or printer, in Arabic or English whatever the language of the program), with a preview:
  the national report (a summary for the leadership without coordinates or serial numbers, or the full report),
  the source inventory, inspections and actions, what changed in a period compared with another one, and the file
  of a facility. Each can cover a part of the register and leave out sensitive items, and says so; page numbers
  and marking on every page.
- Population estimates within each cordon radius and 1 / 5 km (WorldPop 2025, 100 m), a
  population-density map layer, and a suggested "surroundings" class.
- Import of HotSpot dose / deposition contours (KML) and any KML / KMZ / GeoJSON layer, with the
  people, sensitive sites and facilities inside each contour; layers are kept in the encrypted database.
- Arabic (RTL, default) and English UI, light / dark mode, with user manuals in both languages (Help menu, F1).
- Code signing hook for the builds (`build_exe/sign.sh`, see `docs/CODE_SIGNING_ar.md`).

## Running

```bash
pip install -r requirements-dev.txt
python -m radriskmap
python -m pytest tests -q
```

The database is stored at `%APPDATA%\RadRiskMap\radriskmap.rrm` by default; on first start the
program asks for an administrator account. An old unencrypted `.db` is converted on opening. Use
*File › New/Open Database* to work with another file. Use *Data › Load Demo Data* to load fictional
training facilities.

## Building

Use a dedicated Windows Python 3.13 build environment and install
`python -m pip install -r requirements-lock.txt`. Both executable build scripts
check installed versions against that fully pinned lock before packaging.
To refresh the lock intentionally, use `pip-tools` and the command recorded at
its top, then run the packaging tests. Runtime ranges in `requirements.txt`
and development ranges in `requirements-dev.txt` match `pyproject.toml`.
`pip install .` installs the `radriskmap` command; the project version comes from
`radriskmap.__version__`. The existing executable builds also include the manuals.

```bash
bash build_exe/build.sh               # portable one-file exe -> build_exe/dist/RadRiskMap.exe
python docs/tools/make_screenshots.py # manual screenshots (demo data, temporary database)
python docs/tools/make_screenshots.py --samples  # docs/samples: reports, Excel templates, training files for RAIS+
python docs/tools/build_manual.py     # docs/RadRiskMap_User_Manual_{AR,EN}.pdf (needs Chrome)
bash build_exe/build_installer.sh     # installer -> installer/Output/RadRiskMap_Setup_0.7.0.exe
```

The installer (Inno Setup 6) installs for all users, offers a desktop shortcut and the `.rrm`
file association, installs the third-party license texts, and never removes the user's
databases or backups on uninstall.

## Quality checks

Install `requirements-dev.txt`, then run the same checks used by Windows CI:

```bash
python -m ruff check radriskmap/core radriskmap/rais radriskmap/secure.py radriskmap/db.py radriskmap/lock.py radriskmap/backup.py
python -m ruff format --check radriskmap/core radriskmap/rais radriskmap/secure.py radriskmap/db.py radriskmap/lock.py radriskmap/backup.py
python -m mypy
python -m pytest tests -q --cov --cov-report=term-missing --cov-report=xml --cov-report=html --cov-report=json
```

The Qt smoke tests use the offscreen platform and temporary fictional databases.
Coverage includes branches and produces `coverage.xml`, `coverage.json`, and
`coverage_html/index.html`; generated reports are ignored by Git. CI uploads them
as a coverage artifact. The P3 quality report lists modules below 60%; coverage is
reported without imposing a new arbitrary failure threshold.

## Data and credits

- Base map: national boundary and most populated places from OCHA COD-AB Libya (CC BY-IGO), with 17
  more towns, other spellings and two corrected positions.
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

## P4 register features (v0.3)

CSV, GeoJSON and KML exports ask for coordinate precision. The default rounds to
0.01°; exact coordinates remain an explicit choice. Both choices produce
unencrypted files and are recorded in the encrypted audit log. Rounded exports
also recalculate population and response-distance statistics at the rounded point.
Names and other identifying fields remain; rounding is not anonymization. The
stored register coordinates are unchanged.

Facilities with no sources remain editable in the register, with neutral map
markers and a “No sources on site” label. They have no operational risk rank and are omitted
from risk charts and ranked exports. A facility whose only sources are lost or stolen is
treated the same way (an open incident covers those sources). The Excel export writes
such a facility as one row without source columns, and the import reads it back. The approved numerical risk functions are
unchanged; the remaining empty/hypothetical-source scoring question is recorded as
`TODO(methodology)` for committee direction.

The dashboard's Data quality card counts approximate locations and assumed import
values from their recorded notes, facilities without a valid inspection in the last
twelve calendar months (including never inspected), and sources whose reference
dates are older than twenty half-lives. Assumption notes in either stored UI language
are recognized. These indicators do not change risk scores.

## P2 security behavior (v0.3 hardening)

New accounts use scrypt N=2^17, r=8, p=1. Older accounts retain their stored cost for
authentication; a successful login prepares an upgrade saved at the next authorized write.
New or changed passwords need at least eight characters, must differ from the username,
and must not match the built-in common-password list. Existing passwords remain usable.

A user may set an optional recovery question. Its answer opens the database exactly as the
password does, so it is as sensitive as one: it needs at least eight characters, is never
stored, and shares the failed-attempt limit. The question itself is readable by anyone who
has the file, and offline guessing of a weak answer is possible as for a weak password.

Failed password attempts are recorded locally before the encrypted database can be opened.
The fifth consecutive failure imposes a two-second delay; further failures double it up to
five minutes. Successful authentication resets that account's delay. The local SQLite ledger
is under `%APPDATA%\RadRiskMap\auth` on Windows and is scoped to the OS account and resolved
database path. It contains usernames, timestamps and counters, never passwords, keys or
register contents. Pending failures transfer to the encrypted audit log at a writable login
or reauthentication; read-only sessions defer that transfer. Protection-state errors stop
authentication. Keep the app-data directory protected with the operating system's permissions.

This local throttle persists across restarts but is not shared across computers or OS accounts.
Moving/copying the database or deleting/editing local state can bypass it. An offline attacker
who possesses the encrypted file can derive password guesses directly and is slowed only by
scrypt, not by the application's retry delay.

Administration > Verify audit log checks all audit rows, including beyond the displayed limit.
The SHA-256 chain detects altered rows and broken links; its stored head also detects tail
deletion, with a retained marker if logging continues afterward. It is not a digital signature:
someone able to rewrite the complete decrypted log and its metadata can recompute the chain.
The first migration establishes an integrity baseline for pre-existing audit rows; it cannot
prove their earlier history. Schema migrations run transactionally in memory and persist in
the encrypted file at the next authorized save. Read-only opening does not modify that file.
Before a migration the log-in keeps a copy of the older file next to it (`*_preupgrade.rrm`) and does
not open the database when that copy cannot be made.
