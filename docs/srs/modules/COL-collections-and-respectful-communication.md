# COL Collections and respectful communication

Lead role: Collector. Phase 2.

## Requirements
- **FR-081 Work queue** - The system shall assign cases to authorized collectors by branch, payable status and next action. _Check: A collector cannot open another branch’s restricted cases._
- **FR-082 Reminder cadence** - The system shall schedule configurable notices three days before due, on due date and after missed payment. _Check: A newly activated agreement skips already elapsed reminders._
- **FR-083 Contact boundaries** - The system shall send through verified, permitted channels within approved local hours and daily frequency limits. _Check: Two scheduled jobs for one recipient respect the one-per-day pilot rule._
- **FR-084 Privacy** - The system shall exclude debt details and guarantor information from device notifications and group messages. _Check: A Telegram lock screen shows a generic private account notice._
- **FR-085 Promises** - The system shall record amount, expected date, supporting note and outcome without changing the contract schedule. _Check: An unfulfilled promise creates review work without moving the original due date._
- **FR-086 Disputes** - The system shall route contested amounts to an independent reviewer and suppress related automated outreach. _Check: A queued message is cancelled before sending when a dispute opens._
- **FR-087 Hardship requests** - The system shall record a voluntary assistance request and assign review without automatic adverse action. _Check: A proposed accommodation does not edit existing dues until approved._
- **FR-088 Closure** - The system shall stop outstanding collection tasks after verified resolution and preserve contact history. _Check: A settled account receives no next-day overdue reminder._

## Business rules
- BR-COL-01 - Send through verified, permitted channels within approved local hours and daily frequency limits - Two scheduled jobs for one recipient respect the one-per-day pilot rule
- BR-COL-02 - Record a voluntary assistance request and assign review without automatic adverse action - A proposed accommodation does not edit existing dues until approved

## API
- API-COL-01 - /cases - assign - contract_id, assignee_id
- API-COL-02 - /contacts-log - record - case_id, outcome
- API-COL-03 - /promises - complete - case_id, promised_on
- API-COL-04 - /messages - suppress - recipient_id, due_at

## Screens
- UI-COL-01 - /col/list - Collections and respectful communication • Work queue
- UI-COL-02 - /col/detail/{id} - Collections and respectful communication • Privacy
- UI-COL-03 - /col/review - Collections and respectful communication • Hardship requests

## Entities
- cases - contract_id, assignee_id
- contacts_log - case_id, outcome
- promises - case_id, promised_on
- messages - recipient_id, due_at
