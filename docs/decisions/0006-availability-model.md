# 0006 Operational status vs availability

**Decision.** `Asset.status` (in_service, in_maintenance, lost, retired, disposed) is the operational state. Availability is derived: `in_service AND is_loanable AND no active loan`. Opening a maintenance ticket that takes the asset out of service moves it to `in_maintenance`; closing the last such ticket returns it to `in_service`. Manual lifecycle transitions are a manager-only explicit state machine; assets are never hard-deleted, and child records use `PROTECT`.
