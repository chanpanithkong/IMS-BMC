# ARR Overdue monitoring and charges

Lead role: Collections lead. Phase 1.

## Requirements
- **FR-073 Overdue detection** - The system shall mark a positive outstanding due overdue at local midnight following its effective due date. _Check: An unpaid 10 January due is one day past due on 11 January._
- **FR-074 Aging** - The system shall assign a contract to one bucket using its oldest unpaid effective due. _Check: At 31 days it moves from 1–30 to 31–60 without counting the contract twice._
- **FR-075 Grace interval** - The system shall keep overdue aging distinct from the permitted fee start date. _Check: A three-day grace covers days one to three without a fee._
- **FR-076 Fee controls** - The system shall disable late charges unless an authorized reviewed contract rule is enabled. _Check: An unconfigured branch generates zero penalty entries._
- **FR-077 Assessment** - The system shall apply an authorized noncompounding assessment once per due and eligible period subject to caps. _Check: Running the same job twice produces one assessment and no fee on fee._
- **FR-078 Waiver** - The system shall require a reason and different approver for a fee waiver. _Check: Waiving a charge does not alter principal or historical due dates._
- **FR-079 Recalculation** - The system shall recompute delinquency on confirmed payments, corrections and schedule changes. _Check: Settling the oldest row moves aging to the next unpaid row._
- **FR-080 Pause** - The system shall suspend automated charge processing on disputed amounts pending case review. _Check: A frozen component accrues no automatic charge during pause._

## Business rules
- BR-ARR-01 - Keep overdue aging distinct from the permitted fee start date - A three-day grace covers days one to three without a fee
- BR-ARR-02 - Recompute delinquency on confirmed payments, corrections and schedule changes - Settling the oldest row moves aging to the next unpaid row

## API
- API-ARR-01 - /arrears - recompute - contract_id, days_past_due
- API-ARR-02 - /charge-rules - publish - plan_id, version
- API-ARR-03 - /assessments - assess - due_id, amount
- API-ARR-04 - /waivers - approve - assessment_id, reason

## Screens
- UI-ARR-01 - /arr/list - Overdue monitoring and charges • Overdue detection
- UI-ARR-02 - /arr/detail/{id} - Overdue monitoring and charges • Fee controls
- UI-ARR-03 - /arr/review - Overdue monitoring and charges • Recalculation

## Entities
- arrears - contract_id, days_past_due
- charge_rules - plan_id, version
- assessments - due_id, amount
- waivers - assessment_id, reason
