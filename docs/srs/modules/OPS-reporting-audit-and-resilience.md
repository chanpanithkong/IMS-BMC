# OPS Reporting, audit and resilience

Lead role: Administrator. Phase 1.

## Requirements
- **FR-121 Portfolio reporting** - The system shall filter signed, delivered, overdue and settled contracts by branch, period and currency. _Check: Draft applications contribute zero outstanding principal._
- **FR-122 Collector results** - The system shall separate promised amounts, actual collections, reversals and disputed balances. _Check: A promise without verified payment contributes zero collected cash._
- **FR-123 Export controls** - The system shall generate scoped CSV and XLSX with reporting cutoff and literal text protection. _Check: A revoked requester cannot fetch an earlier export._
- **FR-124 Audit trail** - The system shall append protected access, financial events, authorization changes and denied attempts to immutable history. _Check: Direct editing of a recorded approval is denied._
- **FR-125 Outage behavior** - The system shall block digital acceptance, settlement and delivery while authoritative state is unavailable. _Check: An offline draft cannot produce a receipt or activate an agreement._
- **FR-126 Continuity reconciliation** - The system shall record approved manual receipts with separate event and posting times and duplicate checks. _Check: A repeated branch and paper number cannot credit an account twice._
- **FR-127 Recovery** - The system shall reconcile provider activity and ledger movements after restoration before enabling affected writes. _Check: A missing bank payment remains flagged until investigated._
- **FR-128 Retention and exit** - The system shall apply approved retention by record class and honor preservation holds before tenant archival. _Check: An unresolved customer credit prevents final closure._

## Business rules
- BR-OPS-01 - Generate scoped csv and xlsx with reporting cutoff and literal text protection - A revoked requester cannot fetch an earlier export
- BR-OPS-02 - Reconcile provider activity and ledger movements after restoration before enabling affected writes - A missing bank payment remains flagged until investigated

## API
- API-OPS-01 - /report-jobs - generate - requester_id, scope
- API-OPS-02 - /audit-events - inspect - actor_id, action
- API-OPS-03 - /outbox - replay - business_key, state
- API-OPS-04 - /recovery-cases - assign - incident_id, owner_id

## Screens
- UI-OPS-01 - /ops/list - Reporting, audit and resilience • Portfolio reporting
- UI-OPS-02 - /ops/detail/{id} - Reporting, audit and resilience • Audit trail
- UI-OPS-03 - /ops/review - Reporting, audit and resilience • Recovery

## Entities
- report_jobs - requester_id, scope
- audit_events - actor_id, action
- outbox - business_key, state
- recovery_cases - incident_id, owner_id
