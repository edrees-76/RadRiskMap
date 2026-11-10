# RadRiskMap v0.3 P1 hardening report

Date: 10 November 2026. Scope: P1 items 1–7 only.

The required pull completed successfully on `main` (already up to date). All implementation commits are on `v0.3-hardening`. `main` remains at `d40318b`. Nothing was pushed, no PR was opened, and repository visibility was not changed.

## Work completed

| Item | Result | Commit | Full-suite result at this commit |
| --- | --- | --- | --- |
| 1 | Added store-level dirty state, a clickable unsaved status indicator, retry after an I/O failure, and encrypted recovery to a new `.rrm` path. Existing destinations are refused. Close, logout, and database switching require recovery while dirty; the exit-confirmation environment override does not bypass this guard. | `7a7e8b6` | 112 passed |
| 2 | Heartbeat writes use a same-directory temporary file, flush/fsync, and atomic replacement. Initial creation remains exclusive. Missing locks are distinct from malformed/unreadable locks, which are retried three times with 20 ms delays. Unreadable locks are never force-acquired or removed; a session opens read-only if its lock cannot be verified. | `b11e180` | 114 passed |
| 3 | Sources update in place by existing row ID, with serial matching when an incoming source has no ID. Only new sources are inserted and removed sources deleted. Serial-less change comparison uses the row ID; the facility dialog preserves IDs through editing. Serial-based move events continue working. | `2875685` | 115 passed |
| 4 | Bulk imports use nested SQLite SAVEPOINT transactions, including source events and the single import audit entry. Failure rolls back all rows and restores assigned facility/source IDs on the supplied objects. The encrypted write runs once after a successful transaction. | `ab87422` | 116 passed |
| 5 | Added `core/validate.py`, used by database saves, the facility dialog, and the shared converter behind Excel and external-register imports. Rejects non-finite/non-positive activity, future or invalid reference dates, unknown enum values/nuclides/units, and invalid coordinates. Replaced the broad “contains seal” import heuristic with explicit sealed-source aliases. | `d524392` | 137 passed |
| 6 | Import results retain per-row assumed dates, units, enum/boolean defaults, and city-derived coordinates. Both preview routes display them; accepted rows append localized notes to their facility, including later rows grouped into the same facility. Notes survive workbook round trips. Empty optional free-text fields remain empty. | `d546b4a` | 138 passed |
| 7 | File and encrypted-database configuration loading share a tolerant loader. Missing top-level and nested keys get existing defaults; unknown keys produce logged warnings. Integer types/ranges and three strictly ascending thresholds are checked. Invalid JSON or invalid configuration falls back to the unchanged defaults with a logged warning. | `5e62ff7` | 153 passed |

Coordinate interpretation for item 5: the pre-existing accepted envelope, 19–34°N and 9–26°E, remains the hard limit. Within that wider envelope, coordinates outside the tighter rectangle 19.5–33.2°N and 9.3–25.2°E produce a review warning rather than rejection. Rectangles do not establish whether a point is inside Libya's actual boundary polygon.

Configuration ranges match the existing settings controls: consequence/security scores 1–5, modifiers −3 through 5, and thresholds 2–10. Defaults and scoring formulas were not changed. Invalid configuration is not automatically rewritten to storage.

## Verification

Final command, using a local Python 3.13 virtual environment installed from `requirements-dev.txt`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Final result: **153 passed**, including all 106 original tests and 47 added cases. Each implementation commit was independently checked with the complete suite. `git diff --check main..HEAD` passed.

Regression coverage includes failed-save retry/copy recovery and cleanup, refusal to overwrite a newer encrypted file, dirty-close guards, corrupt/transient lock reads, atomic heartbeat replacement, persistent source IDs and serial-based moves, bulk-import rollback, invalid input through both import routes, per-row assumption notes, and malformed/partial/unknown risk settings. Existing encryption, legacy-account upgrade, D-value, risk, backup, import, and map-support tests remain green.

Tests simulated I/O and lock failures locally. Live multi-machine network-share failure testing and interactive GUI testing were not performed. The map renderer and its cached painting path were not modified.

## Compatibility and remaining limits

- The `.rrm` header version remains 2. AES-256-GCM, key sealing, scrypt parameters, and SQLite table definitions are unchanged. No schema migration or file-format conversion is required for these fixes. Existing v0.1 account-upgrade and encrypted reopening tests pass. No opening incompatibility is expected from this patch; no real register files were used for verification.
- Existing records are not revalidated during database loading. Older invalid records can still open, but must satisfy the new validation before being saved through an edit/import.
- Existing source history is retained as recorded. Previous removed/added events cannot be retroactively reconstructed into activity events. No new source-history schema is introduced.
- Recovery copies retain the current account/key information and pending database contents. The original database and its concurrency nonce remain unchanged. A successful copy counts as recovery; it does not merge edits into the original file.
- Pending edits still live in memory until a save or recovery copy succeeds. A process crash cannot preserve those pending edits. Locking remains advisory, with the encrypted store's nonce check retained as the save guard.

## Skipped scope and methodology

No P1 item was skipped. P2 items 8–12, P3 items 13–18, and P4 items 19–21 were intentionally not undertaken. This includes audit hash chains, scrypt/password/lockout changes, migrations, packaging, lint/type/coverage tooling, broad GUI smoke tests, refactoring, and new features.

No new `TODO(methodology)` items were needed. Risk methodology, D-values, category boundaries, default weights, and zero-source ranking behavior were left unchanged.

## Manual updates for the owner

The manuals, PDFs, and image directories were not edited. Their next update should describe:

1. The unsaved status button, retry, encrypted copy recovery, destination overwrite refusal, and guards before leaving a dirty session.
2. Read-only opening when a shared lock cannot be verified.
3. Stable source identities and activity/status history for sources without serial numbers; all-or-nothing bulk imports.
4. Strict positive/finite activity, future-date rejection, shared enum validation, and coordinate rejection/review ranges.
5. Per-row import assumptions in previews and persistent facility notes, including dates and units inferred from defaults/header mappings.
6. Configuration compatibility handling, logged unknown-key warnings, and fallback to defaults for invalid settings.

`CHANGELOG.md` contains the requested English and Arabic v0.3.0 entry. The pre-existing untracked `docs/RadRiskMap_Presentation_AR.pdf` was left untouched and was not committed. No databases, lock files, credentials, certificates, or real register data were added.
