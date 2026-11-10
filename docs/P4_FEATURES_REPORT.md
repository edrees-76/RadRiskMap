# RadRiskMap v0.3 P4 features report

Date: 10 November 2026. Authorized scope: P4 items 19–21 only.

The required pull on `main` succeeded (already up to date). All work is on
`v0.3-p4-features`, created from `main` at
`ef2d253e527044d6e3ccc17fe8ccd203585d687b`. `main` was not changed. Nothing was
pushed, no PR was opened, and repository visibility was not changed.

## Results per item

| Item | Completed behavior | Commit |
| --- | --- | --- |
| 19 — Export guard | CSV, GeoJSON and KML exports now present a bilingual precision dialog, defaulting to 0.01° rounding. Exact coordinates require selecting the other option. The chosen mode, decimal places and exported facility count are recorded in the encrypted audit log. Every coordinate representation uses the selected precision; population and responder/site statistics are recalculated at the exported point. Original register coordinates are not mutated. Cancelling writes nothing. | `1a8298b` |
| 20 — Empty facilities | Facilities with zero source rows remain visible, selectable and editable at the end of the register, with no priority number or displayed likelihood/consequence score and a “No sources” label. Map markers/tooltips/legend and editor previews use a neutral presentation. They are excluded from risk-level counts, the Farmer chart, what-if facility/improvement rankings, ranked CSV/GeoJSON/KML exports, and PDF ranked tables. PDF details retain them explicitly as unranked facilities. Approved numerical scoring is unchanged; the remaining numerical policy question is deferred below. | `9b9ca02` |
| 21 — Data quality | Added a bilingual dashboard card counting facilities with approximate locations, facilities with assumed import values, facilities needing inspection-date attention after twelve calendar months, and sources with reference dates older than twenty half-lives. Counts include empty register facilities, recognize existing English and Arabic assumption-note provenance, and update when the dashboard refreshes after edits/inspections. | `26ae17b` |

Each feature has its own implementation commit and regression tests. A final
documentation commit adds this report, the short English/Arabic v0.3.0 changelog
entry, and README behavior notes.

## Export precision and limits

- The implemented item 19 option is coordinate rounding. An encrypted ZIP was
  not added because the prompt permits rounding **or** encrypted ZIP delivery.
  Both available export modes remain unencrypted and the dialog says so.
- Rounded GeoJSON coordinates match its latitude/longitude properties. CSV and
  KML use the same precision policy. Spatial derivatives use that same rounded
  position, avoiding retention of exact-position statistics alongside a rounded
  marker. Risk scores and the stored register are unchanged.
- Names, operator/city information and other identifying fields remain. Rounding
  is reduced precision, not anonymization. The physical distance represented by
  0.01° depends on latitude and direction.
- GUI export actions always request the choice and record it. Low-level serializer
  APIs retain their exact-coordinate default for compatibility; programmatic callers
  can pass `coordinate_decimals=2` explicitly. Excel/PDF and other export workflows
  were outside item 19's specified CSV/GeoJSON/KML scope and were not generalized
  into a new encrypted-export system.

## Methodology TODO and deferred work

The required `TODO(methodology)` is in `radriskmap/core/risk.py` beside the existing
empty-list fallback. It asks the committee to approve any replacement of the
legacy numerical result for empty or hypothetical source lists.

The item 20 presentation/ranking behavior is implemented. The low-level `assess()`
and `what_if()` calculations retain their approved behavior, including the existing
numeric fallback when the source list is empty. No new consequence/likelihood
values, category thresholds, D-values or default weights were selected. In
particular, changing the numerical result of a hypothetical removal of the last
source remains deferred for committee direction.

“No sources” means the facility has no source rows. A facility holding disused
sources, or a source whose decay calculation has reached zero numerically, remains
in the operational ranking. Regression tests pin this distinction.

## Data-quality definitions

- Approximate-location count: facilities containing the existing approximate-location
  provenance marker in their notes.
- Assumed-value count: facilities with at least one existing localized assumption
  note line. Both stored languages are recognized independently of the active UI
  language; multiple assumed rows count the facility once.
- Inspection count: latest recorded inspection date older than twelve calendar
  months, or a missing/unparseable/future latest date needing review. Exactly twelve
  months is not flagged. Leap-day boundaries use calendar-year arithmetic rather
  than a fixed 365-day approximation. Never-inspected facilities are included.
- Old-reference count: source rows for which elapsed days are strictly greater than
  twenty times the nuclide library's half-life in days. Exactly twenty half-lives
  is not flagged. The calculation does not change activity or risk results.

These are completeness/review indicators, not new risk modifiers. Provenance counts
depend on the notes actually retained in the register; deleted or historically
unrecorded assumptions cannot be reconstructed automatically.

## Validation

Merged-main baseline: **211 tests passed**. Final branch: **248 tests passed**,
including 37 new cases. The final complete run with coverage finished without
warnings:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --cov --cov-report=xml --cov-report=html --cov-report=json --cov-report=term
```

Coverage: **62.1% overall**, **63.8% statements**, **55.1% branches**. The new
data-quality helper, export serializers and export-options dialog each have 100%
measured coverage. Existing reports were refreshed at `coverage_html/index.html`,
`coverage.xml`, and `coverage.json`; generated coverage artifacts are ignored by Git.

The following existing quality gates passed:

```powershell
.\.venv\Scripts\python.exe -m ruff check radriskmap/core radriskmap/secure.py radriskmap/db.py radriskmap/lock.py radriskmap/backup.py
.\.venv\Scripts\python.exe -m ruff format --check radriskmap/core radriskmap/secure.py radriskmap/db.py radriskmap/lock.py radriskmap/backup.py
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -c "import radriskmap.gui.app"
```

Ruff lint/format and mypy pass for all 10 configured source files. `git diff --check`
also passes. Local validation used Windows/Python 3.13.13; the existing remote
Windows/Python 3.14 workflow was unchanged and was not triggered by a push.

Focused tests cover both precisions in all three formats, consistent GeoJSON
properties/geometry, spatial-statistic inputs, invalid precision before output
mutation, GUI exact/rounded audit entries, cancellation, empty/nonempty rankings,
disused/decayed sources, neutral GUI markers and previews, PDF HTML in both
languages, calendar/leap-day inspection cutoffs, half-life boundaries and dashboard
refresh after a new inspection. The existing cached-map mouse-move regression
continues passing; no facility scan or scene rebuild was added to mouse movement.

English and Arabic dashboard/export previews were rendered and visually inspected
using fictional temporary data, explicit Windows fonts and Qt Fusion style for the
headless renderer. The new card and precision choices fit in both layouts. This
does not replace an interactive native-Windows walkthrough or a printed PDF visual
review; PDF content changes were checked through the HTML builder.

## Compatibility and manual follow-up

No `.rrm` format/header version, encryption, KDF, account state or schema migration
was changed. No new dependency, runtime network call or telemetry was introduced.
Existing legacy-account, v0.2 fixture, encrypted round-trip, audit, lockout, backup,
history and dirty-save tests remain green. No new risk to opening existing `.rrm`
files is expected. P1–P3 were preserved rather than redone.

No P4 feature was skipped as inapplicable. The encrypted-ZIP alternative was not
chosen, and the numerical empty-list policy was explicitly deferred rather than
decided without committee approval.

The owner should update manuals later to describe:

1. The export precision dialog, rounded default, exact option, unencrypted output,
   recalculated spatial statistics and audited choice.
2. Empty facilities' neutral register/map display and exclusion from operational
   rankings/charts/exports, including the remaining methodology qualification.
3. The four data-quality counts, their note-based provenance, calendar-month cutoff,
   inclusion of never/invalid-date inspections, and strict twenty-half-life threshold.

Manual HTML files, PDFs and `docs/images/` were not edited. The pre-existing untracked
`docs/RadRiskMap_Presentation_AR.pdf` was left untouched and was not committed.
No real register data, database, lock file, certificate or secret was added.
