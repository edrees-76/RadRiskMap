# RadRiskMap v0.3 P3 quality report

Date: 10 November 2026. Scope: P3 items 13–18 only.

The pull on `main` completed successfully (already up to date). Work is on
`v0.3-p3-quality`, based on `026c3c37fb6f8085aa5ee6e87dee71f0bbdf6109`.
`main` was not changed. Nothing was pushed, no PR was opened, and repository
visibility was not changed.

## Completed items

| Item | Result | Commit |
| --- | --- | --- |
| 13 — Packaging | Added `pyproject.toml` with Python >=3.12, project metadata, the existing runtime ranges, synchronized development extras, and the `radriskmap` entry point. Package version is read from the existing `radriskmap.__version__` rather than duplicated. Added a fully pinned Windows/Python 3.13 executable-build lock, including transitive dependencies and PyInstaller. Both executable build scripts verify their environment against it. Added dependency/pin synchronization tests and verified a wheel containing the entry point and offline assets. | `a6c2262` |
| 14 — Static checks | Added repository-local Ruff lint/format configuration and mypy checks for exactly `radriskmap/core`, `secure.py`, `db.py`, `lock.py`, and `backup.py` (10 source files). Added function annotations, narrowed optional values, retained the public authentication-error re-export, and applied formatting/import cleanup. Added explicit errors for missing accounts/data keys and a valid default in-memory Database connection, with regression tests. Risk formulas and defaults remain unchanged. | `36e83ad` |
| 15 — CI | Preserved the Windows runner, Python 3.14, events, permissions, install step, GUI import check, and pytest step. Added scoped Ruff lint/format and mypy steps, extended pytest to produce coverage, and uploaded XML/JSON/HTML coverage artifacts even when a prior step fails. | `ef824ba` |
| 16 — GUI smoke tests | Added pytest-qt and five offscreen tests covering main-window startup with an encrypted temporary database, the real modal login flow, the real add-facility dialog followed by ranked-list/map/encrypted-file checks, read-only action restrictions, and idle-lock hiding/restoring the main window and another open dialog. | `f30f0a4` |
| 17 — Window split | Reduced `gui/app.py` from 1,006 to 522 lines. Moved menu/toolbar construction into `window_actions.py`, session/save-recovery/lifecycle commands into `session_commands.py`, and imports/exports/report commands into `data_commands.py`. The moved method ASTs matched their originals before formatting. Existing MainWindow methods remain accessible through mixins. Added regressions for zoom action dispatch, GeoJSON export dispatch, and steady-state map-cache reuse. Updated tests to patch the modules that now own moved dependencies. | `bca1d10` |
| 18 — Coverage | Added pytest-cov with branch measurement and terminal, XML, HTML, and JSON outputs. Generated the reports and listed every measured module below 60% below. Generated artifacts are ignored by Git. Older tests' raw SQLite connections are now retained until teardown and closed explicitly; the final coverage run has no resource warnings. | `d207f1e` |

Implementation order was 13, 14, 16, 17, 18, 15 so the new CI commands already
had their dependencies and local validation. A final documentation commit adds
this report and the English/Arabic v0.3.0 changelog entry.

## Verification

The merged-main baseline passed **196 tests**. The final suite passed **211 tests**,
including 15 new cases. Final coverage execution completed without warnings:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --cov --cov-report=term --cov-report=xml --cov-report=html --cov-report=json
```

The following checks also passed:

```powershell
.\.venv\Scripts\python.exe -m ruff check radriskmap/core radriskmap/secure.py radriskmap/db.py radriskmap/lock.py radriskmap/backup.py
.\.venv\Scripts\python.exe -m ruff format --check radriskmap/core radriskmap/secure.py radriskmap/db.py radriskmap/lock.py radriskmap/backup.py
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -c "import radriskmap.gui.app"
.\.venv\Scripts\python.exe scripts/check_build_lock.py
```

- Ruff lint: all checks passed. Formatting: all 10 scoped files formatted.
- Mypy: no issues in 10 source files. Function bodies and function annotations are
  checked; imported modules outside the requested scope use `follow_imports = silent`.
- Packaging: built `radriskmap-0.2.0-py3-none-any.whl` using `python -m build --wheel --no-isolation`.
  Inspected its entry-point metadata and verified the nuclide JSON, map boundary,
  population/road assets, icon, and the newly extracted window modules. The project
  version remains 0.2.0, as in the existing source; the changelog describes the
  unreleased v0.3.0 work without silently changing release/version resources.
- Runtime/development requirement ranges match `pyproject.toml`; every executable
  lock requirement is an exact pin and satisfies the declared runtime/build ranges.
- Existing screenshot and executable entry points still import MainWindow/main
  from `gui.app`.
- `git diff --check main..HEAD` passed. The local autosquash retained the tested tree.

Local validation used **Windows 10, Python 3.13.13**, PySide6 6.12.0, pytest 9.2.0,
pytest-qt 4.5.0, pytest-cov 7.1.0, Ruff 0.17.4, and mypy 1.20.2. CI remains on
Windows/Python 3.14. No remote Actions run was triggered because nothing was pushed.
The actual PyInstaller executable and Inno Setup installer were not built in this
run; their dependency environment checks and the wheel build were verified locally.
The wheel packages runtime assets; the existing executable scripts also bundle
the external PDF manuals.

## Coverage results

Overall combined statement/branch coverage: **57.7%**.

- Statements: **59.2%**, 3,706 of 6,257 statements covered.
- Branches: **51.3%**, 752 of 1,466 branches covered.
- Representative combined results: `core/risk.py` 97.8%, `core/validate.py` 96.3%,
  `db.py` 98.5%, `backup.py` 96.2%, `secure.py` 89.5%, `lock.py` 85.7%, and
  `gui/map_view.py` 65.5%.

Generated inspectable outputs are `coverage_html/index.html`, `coverage.xml`, and
`coverage.json` in the repository workspace. They are not committed. Percentages
below use coverage.py's combined statement/branch measure; no arbitrary failure
threshold was added.

| Measured module below 60% | Coverage |
| --- | ---: |
| `radriskmap/__main__.py` | 0.0% |
| `radriskmap/demo.py` | 44.4% |
| `radriskmap/gui/about.py` | 14.7% |
| `radriskmap/gui/app.py` | 55.7% |
| `radriskmap/gui/auth_dialogs.py` | 28.7% |
| `radriskmap/gui/backup_dialog.py` | 13.5% |
| `radriskmap/gui/data_commands.py` | 22.4% |
| `radriskmap/gui/farmer_chart.py` | 23.3% |
| `radriskmap/gui/history_dialogs.py` | 0.0% |
| `radriskmap/gui/idle_lock.py` | 59.6% |
| `radriskmap/gui/manual.py` | 34.4% |
| `radriskmap/gui/overlay_dialog.py` | 0.0% |
| `radriskmap/gui/qt_ar.py` | 30.0% |
| `radriskmap/gui/register_dialog.py` | 0.0% |
| `radriskmap/gui/report.py` | 0.0% |
| `radriskmap/gui/response_dialog.py` | 0.0% |
| `radriskmap/gui/session_commands.py` | 52.4% |
| `radriskmap/gui/settings_dialog.py` | 13.2% |
| `radriskmap/gui/theme.py` | 44.1% |
| `radriskmap/gui/whatif_dialog.py` | 0.0% |

Two empty modules were skipped in the displayed table. Offline data-generation
scripts in non-package data directories are not included in coverage.py's discovered
runtime-package totals. The GUI smoke tests are not exhaustive dialog, visual,
localization, PDF-rendering, or application-bootstrap coverage; the zero/low results
above remain visible rather than being excluded to inflate the total.

## Compatibility, scope, and manual follow-up

- No P3 item was skipped. P1/P2 were preserved; P4 items 19–21 were intentionally
  not undertaken. No new `TODO(methodology)` item was required.
- Risk methodology, D-values, thresholds, default weights, source categorization,
  and zero-source ranking behavior were not changed. The map renderer was not
  modified; the regression verifies cache reuse after the initial Qt layout settles.
- No encrypted format/header version, key wrapping, KDF policy, schema migration,
  or database identity change was introduced. Existing encrypted round-trip,
  legacy-account, v0.2-fixture, audit, retry-delay, history, and P1 recovery tests pass.
  No new risk to opening existing `.rrm` files is expected from these changes.
- The new boundary checks explicitly reject unknown account mutations and attempts
  to create account keys without an authenticated data key. The default Database()
  constructor now creates the in-memory database implied by its optional path.
- No intentional GUI workflow change needs a manual rewrite. The owner may document
  the installable `radriskmap` command and updated developer/build prerequisites.
  User manuals, PDFs, and `docs/images/` were not edited.
- The pre-existing untracked `docs/RadRiskMap_Presentation_AR.pdf` remains untouched.
  No real register data, database, lock file, certificate, or secret was committed.

`CHANGELOG.md` contains the requested short English and Arabic v0.3.0 P3 entry.
