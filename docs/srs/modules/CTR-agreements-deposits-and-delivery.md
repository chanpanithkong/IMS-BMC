# CTR Agreements, deposits and delivery

Lead role: Branch manager. Phase 1.

## Requirements
- **FR-041 Contract issue** - The system shall generate one immutable agreement number from an approved current application. _Check: Two simultaneous issue attempts return one reference._
- **FR-042 Document preview** - The system shall render the approved bilingual template with fee schedule and asset references. _Check: A required blank field blocks signing._
- **FR-043 Acceptance** - The system shall bind the reviewed document digest and signatory evidence to the approved version. _Check: Changing the rendered amount invalidates acceptance._
- **FR-044 Deposit receipt** - The system shall collect verified deposit funds once and classify them separately from installment repayments. _Check: A USD 200 deposit against 1000 leaves financed principal 800._
- **FR-045 Activation gate** - The system shall require signed terms, required deposits, valid approval and an assigned asset before delivery. _Check: A pending KHQR never authorizes handover._
- **FR-046 Delivery** - The system shall atomically record receipt of goods, consume the reservation and activate the schedule. _Check: Replaying delivery creates no second receivable or stock issue._
- **FR-047 Pre-delivery cancellation** - The system shall release the asset and open a deposit resolution case under the accepted terms. _Check: A cancelled agreement with paid deposit cannot close without documented disposition._
- **FR-048 Customer copy** - The system shall provide a private agreement PDF, schedule and deposit receipt to the verified customer. _Check: A different customer cannot retrieve any of the files._

## Business rules
- BR-CTR-01 - Bind the reviewed document digest and signatory evidence to the approved version - Changing the rendered amount invalidates acceptance
- BR-CTR-02 - Release the asset and open a deposit resolution case under the accepted terms - A cancelled agreement with paid deposit cannot close without documented disposition

## API
- API-CTR-01 - /contracts - issue - application_id, number
- API-CTR-02 - /signatures - accept - contract_id, digest
- API-CTR-03 - /deposits - apply - contract_id, payment_id
- API-CTR-04 - /deliveries - confirm - contract_id, asset_id

## Screens
- UI-CTR-01 - /ctr/list - Agreements, deposits and delivery • Contract issue
- UI-CTR-02 - /ctr/detail/{id} - Agreements, deposits and delivery • Deposit receipt
- UI-CTR-03 - /ctr/review - Agreements, deposits and delivery • Pre-delivery cancellation

## Entities
- contracts - application_id, number
- signatures - contract_id, digest
- deposits - contract_id, payment_id
- deliveries - contract_id, asset_id
