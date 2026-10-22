# 0007 CSV import is atomic

**Decision.** Validate every row first (required fields, lengths, dates, cost, booleans, known category, duplicate tag/serial within the file and against the database). Any error → nothing imported, job `failed` with `{row, column, message}` list. Limits: 2 MB, 5 000 rows, UTF-8 only, header allow-list. Files above 500 rows run in a Celery task (idempotent; finished jobs are not re-run). Exports prefix `= + - @ \t \r` cells with `'` to defuse spreadsheet formulas.
**Consequences.** Users fix the file and re-upload; no half-imported batches to clean up.
