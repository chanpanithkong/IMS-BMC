# FIN Cash control and settlement

Lead role: Accountant. Phase 1.

## Requirements
- **FR-105 Opening drawer** - The system shall assign one active cashier and counted float per drawer and currency. _Check: Another user cannot open an already assigned cash drawer._
- **FR-106 Cash custody** - The system shall record confirmed drops, paid-outs and transfers with independent evidence. _Check: A safe transfer decreases drawer balance without affecting customer debt._
- **FR-107 Blind close** - The system shall hide expected cash until denomination counts are submitted. _Check: Opening 50 plus net receipts 106 less a drop of 40 yields 116 expected._
- **FR-108 Discrepancy** - The system shall require an explanation and approval for every nonzero drawer variance. _Check: A count of 115 against 116 produces minus 1._
- **FR-109 Bank match** - The system shall compare gross confirmed payments less provider fees and refunds to deposits by currency. _Check: Gross 106 less 1 fee expects 105 and a 104 deposit flags a shortage of 1._
- **FR-110 Posting integrity** - The system shall require balanced debit and credit amounts for exported journals and unique source references. _Check: A journal out of balance by 0.01 cannot post._
- **FR-111 Period close** - The system shall lock reconciled business dates and record subsequent corrections by linked entry. _Check: Yesterday’s signed closing report remains reproducible._
- **FR-112 Portfolio tie-out** - The system shall compare opening principal plus originations minus principal reductions to closing principal. _Check: Opening 1000 plus 800 new less 300 principal collected leaves 1500._

## Business rules
- BR-FIN-01 - Hide expected cash until denomination counts are submitted - Opening 50 plus net receipts 106 less a drop of 40 yields 116 expected
- BR-FIN-02 - Lock reconciled business dates and record subsequent corrections by linked entry - Yesterday’s signed closing report remains reproducible

## API
- API-FIN-01 - /shifts - close - cashier_id, terminal_id
- API-FIN-02 - /cash-moves - confirm - shift_id, amount
- API-FIN-03 - /bank-batches - reconcile - account_id, batch_no
- API-FIN-04 - /ledger-entries - post - journal_id, amount

## Screens
- UI-FIN-01 - /fin/list - Cash control and settlement • Opening drawer
- UI-FIN-02 - /fin/detail/{id} - Cash control and settlement • Discrepancy
- UI-FIN-03 - /fin/review - Cash control and settlement • Period close

## Entities
- shifts - cashier_id, terminal_id
- cash_moves - shift_id, amount
- bank_batches - account_id, batch_no
- ledger_entries - journal_id, amount
