# PAY Cash and Bakong KHQR collection

Lead role: Cashier. Phase 1.

## Requirements
- **FR-057 Cash posting** - The system shall record tender, applied amount, change, currency and named drawer. _Check: Tendering 110 against 106 produces change 4 and increases cash by 106._
- **FR-058 Dynamic KHQR** - The system shall reserve an indicated amount and issue an expiring five-minute payment request for the approved payee. _Check: Two refreshes return one active reference._
- **FR-059 Authentication** - The system shall validate contracted gateway authentication before treating an event as trusted. _Check: An altered signed amount produces no allocation._
- **FR-060 Payment matching** - The system shall match payee, transaction reference, final status, amount, currency and contract reference. _Check: A KHR confirmation cannot credit a USD intent._
- **FR-061 Replay control** - The system shall deduplicate provider events and financial transaction IDs across webhook and polling paths. _Check: One hundred callbacks and one status poll yield one posted transfer._
- **FR-062 Late settlement** - The system shall separate delayed notification from a genuinely late transfer using authenticated settlement time. _Check: A second real payment enters review instead of producing negative dues._
- **FR-063 Receipt issuance** - The system shall generate a unique bilingual receipt only after posting confirmed funds. _Check: A printer retry produces a COPY with the same number._
- **FR-064 Recovery** - The system shall query unresolved intents before replacement and show an unknown status during timeouts. _Check: A screenshot never marks the contract paid._

## Business rules
- BR-PAY-01 - Validate contracted gateway authentication before treating an event as trusted - An altered signed amount produces no allocation
- BR-PAY-02 - Generate a unique bilingual receipt only after posting confirmed funds - A printer retry produces a COPY with the same number

## API
- API-PAY-01 - /payments - post - reference, amount
- API-PAY-02 - /intents - refresh - contract_id, expires_at
- API-PAY-03 - /gateway-events - reconcile - provider, event_id
- API-PAY-04 - /receipts - reprint - payment_id, receipt_no

## Screens
- UI-PAY-01 - /pay/list - Cash and Bakong KHQR collection • Cash posting
- UI-PAY-02 - /pay/detail/{id} - Cash and Bakong KHQR collection • Payment matching
- UI-PAY-03 - /pay/review - Cash and Bakong KHQR collection • Receipt issuance

## Entities
- payments - reference, amount
- intents - contract_id, expires_at
- gateway_events - provider, event_id
- receipts - payment_id, receipt_no
