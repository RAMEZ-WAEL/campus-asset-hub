# 0004 Reservation overlap prevention in PostgreSQL

**Context.** Application-level overlap checks race under concurrency.
**Decision.** GiST exclusion constraint on `(asset_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&)` filtered to active statuses (`pending`, `approved`). Requires `btree_gist`. Half-open intervals so back-to-back bookings are allowed. Pending requests hold the slot (first come, first reviewed); rejection/cancellation/expiry frees it. The service translates SQLSTATE 23P01 into HTTP 409 `overlap`.
**Consequences.** Verified by multi-thread tests. Requires PostgreSQL; SQLite is not supported.
