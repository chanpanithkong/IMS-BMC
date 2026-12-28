# AMD Rescheduling, returns and loss review

Lead role: Credit reviewer. Phase 2.

## Requirements
- **FR-097 Reschedule request** - The system shall capture the requested change, effective date, reasons and supporting documents. _Check: A request alone changes no posted obligation._
- **FR-098 Balance snapshot** - The system shall exclude previously settled principal from the proposed replacement schedule. _Check: Principal 800 after 300 principal paid leaves 500 to reschedule._
- **FR-099 Comparison** - The system shall display old and new dates, remaining totals, fees and customer impact before approval. _Check: Any added charge appears separately and cannot be silently capitalized._
- **FR-100 Consent** - The system shall require independent authorization and a recorded acceptance of the exact revised document. _Check: Changing a due date after signing invalidates approval._
- **FR-101 Atomic replacement** - The system shall supersede open future rows and activate replacements in the same transaction. _Check: A simulated failure leaves the original schedule intact._
- **FR-102 Returned assets** - The system shall record voluntary return condition, custody and review without automatically clearing debt. _Check: A returned device remains unavailable for resale until reviewed._
- **FR-103 Settlement adjustment** - The system shall apply approved return value through a linked adjustment with customer-visible calculation. _Check: A 200 approved credit against 500 eligible principal leaves 300._
- **FR-104 Loss recognition** - The system shall separate an approved accounting write-off from contractual forgiveness and prohibit automatic enforcement. _Check: Writing off 300 for reporting never issues a paid certificate._

## Business rules
- BR-AMD-01 - Display old and new dates, remaining totals, fees and customer impact before approval - Any added charge appears separately and cannot be silently capitalized
- BR-AMD-02 - Apply approved return value through a linked adjustment with customer-visible calculation - A 200 approved credit against 500 eligible principal leaves 300

## API
- API-AMD-01 - /amendments - approve - contract_id, reason
- API-AMD-02 - /replacement-dues - activate - amendment_id, amount
- API-AMD-03 - /returns - value - asset_id, condition
- API-AMD-04 - /loss-cases - record - contract_id, decision

## Screens
- UI-AMD-01 - /amd/list - Rescheduling, returns and loss review • Reschedule request
- UI-AMD-02 - /amd/detail/{id} - Rescheduling, returns and loss review • Consent
- UI-AMD-03 - /amd/review - Rescheduling, returns and loss review • Settlement adjustment

## Entities
- amendments - contract_id, reason
- replacement_dues - amendment_id, amount
- returns - asset_id, condition
- loss_cases - contract_id, decision
