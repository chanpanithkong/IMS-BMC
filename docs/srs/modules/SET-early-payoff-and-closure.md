# SET Early payoff and closure

Lead role: Finance manager. Phase 2.

## Requirements
- **FR-089 Payoff preview** - The system shall show outstanding principal, earned unpaid charges, approved adjustments and available credits separately. _Check: A quote displays every component contributing to its total._
- **FR-090 Unearned charges** - The system shall apply the approved early-settlement treatment without double subtraction. _Check: An 848 future obligation with 48 fully rebated leaves 800 before other adjustments._
- **FR-091 Quote expiry** - The system shall bind the quote to an as-of date, contract revision and ledger watermark. _Check: An intervening payment invalidates the old quote._
- **FR-092 Payoff settlement** - The system shall require verified funds and zero unexplained residual before closing all remaining dues. _Check: A short payment of one cent leaves the agreement open._
- **FR-093 Pending review** - The system shall prevent closure while a financial dispute, unconfirmed transfer or unresolved credit remains. _Check: An unused 14 credit requires disposition before clearance._
- **FR-094 Clearance letter** - The system shall issue an immutable certificate with paid date, agreement number and verified balance. _Check: A reprint retains its original issue reference._
- **FR-095 Release tracking** - The system shall record any required document release and recipient acknowledgment as a separate controlled action. _Check: Financial closure does not fabricate a transfer of ownership._
- **FR-096 Reopening** - The system shall route a later confirmed reversal against a closed agreement to reviewed correction. _Check: An unauthorized user cannot reopen a paid contract._

## Business rules
- BR-SET-01 - Bind the quote to an as-of date, contract revision and ledger watermark - An intervening payment invalidates the old quote
- BR-SET-02 - Record any required document release and recipient acknowledgment as a separate controlled action - Financial closure does not fabricate a transfer of ownership

## API
- API-SET-01 - /payoff-quotes - settle - contract_id, as_of
- API-SET-02 - /rebates - approve - quote_id, amount
- API-SET-03 - /closures - confirm - contract_id, status
- API-SET-04 - /clearances - issue - closure_id, document_id

## Screens
- UI-SET-01 - /set/list - Early payoff and closure • Payoff preview
- UI-SET-02 - /set/detail/{id} - Early payoff and closure • Payoff settlement
- UI-SET-03 - /set/review - Early payoff and closure • Release tracking

## Entities
- payoff_quotes - contract_id, as_of
- rebates - quote_id, amount
- closures - contract_id, status
- clearances - closure_id, document_id
