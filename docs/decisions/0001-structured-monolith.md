# 0001 Structured monolith with service layer

**Context.** One team, one database, strongly related workflows (an asset's loans, reservations and maintenance interact).
**Decision.** Single Django project split into domain apps. Business rules live in `services.py` modules; views and serializers only translate HTTP ⇄ service calls.
**Consequences.** Rules are testable without HTTP and reused by Celery tasks, CSV import and the seed command. Cross-app imports are explicit (e.g. loans → reservations).
