# Changelog

## 1.1.0 (2026-12-24)

A full review of the code. Every suspicion was first written as a failing test. The 22 findings are listed in
[VERIFICATION.md](VERIFICATION.md#robustness-review-2026-12-24).

### Fixed
- Deadlock between approving a reservation and issuing a loan: every path now locks the asset first.
- An import and its result are saved in one transaction, so a crashed worker cannot report a finished import as failed.
- One failing mail no longer loses its reminder or stops the ones after it.
- Two people editing different fields of one asset no longer undo each other.
- Sorted lists have a fixed order, so pages do not repeat or skip rows.
- Unusual input is answered with a clear 4xx instead of a server error.

### Changed
- Tables become cards on phones, and the accessibility scan covers 14 screens.
- The CSV import accepts semicolon files, and the export opens correctly in Excel.
- Django's own admin site was removed. It was not used.

## 1.0.0 (2026-12-24)

First public version: inventory, reservations, loans, maintenance, CSV import and export, audit trail, and roles per department.
