# SCH Installment schedule engine

Lead role: Finance manager. Phase 1.

## Requirements
- **FR-049 Principal** - The system shall derive financed principal from approved net cash price less applied deposit. _Check: 1000 less 200 yields 800 without adding the deposit to future dues._
- **FR-050 Zero-charge split** - The system shall allocate equal rounded principal across the term and settle residual units on the last row. _Check: USD 100 across three dates gives 33.33, 33.33 and 33.34._
- **FR-051 Flat term** - The system shall compute the approved one-time term charge on original principal and allocate it over the term. _Check: 800 at an illustrative total-term 6 percent yields 48 and eight dues of 106._
- **FR-052 Reducing balance** - The system shall calculate each period charge from opening principal using the selected periodic rate. _Check: Opening 800 at a sample monthly 1 percent gives first charge 8._
- **FR-053 Date anchoring** - The system shall derive every date from the original anchor and clamp short months without drift. _Check: 31 January 2027 continues on 28 February then 31 March._
- **FR-054 Holiday rules** - The system shall apply an approved business-day shift without changing the original date or adding hidden charges. _Check: A moved due date shows both dates and uses the effective date for arrears._
- **FR-055 Integrity** - The system shall reject a schedule unless opening principal equals summed principal components and closing principal is zero. _Check: A one-cent unexplained difference prevents activation._
- **FR-056 Version history** - The system shall freeze activated rows and supersede future unpaid amounts through a signed amendment only. _Check: A revised schedule preserves every prior payment and original due reference._

## Business rules
- BR-SCH-01 - Compute the approved one-time term charge on original principal and allocate it over the term - 800 at an illustrative total-term 6 percent yields 48 and eight dues of 106
- BR-SCH-02 - Reject a schedule unless opening principal equals summed principal components and closing principal is zero - A one-cent unexplained difference prevents activation

## API
- API-SCH-01 - /schedules - activate - contract_id, version
- API-SCH-02 - /dues - inspect - schedule_id, due_date
- API-SCH-03 - /components - allocate - due_id, kind
- API-SCH-04 - /calendar-days - publish - local_date, policy

## Screens
- UI-SCH-01 - /sch/list - Installment schedule engine • Principal
- UI-SCH-02 - /sch/detail/{id} - Installment schedule engine • Reducing balance
- UI-SCH-03 - /sch/review - Installment schedule engine • Integrity

## Entities
- schedules - contract_id, version
- dues - schedule_id, due_date
- components - due_id, kind
- calendar_days - local_date, policy
