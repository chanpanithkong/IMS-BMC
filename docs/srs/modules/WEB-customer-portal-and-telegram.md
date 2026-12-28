# WEB Customer portal and Telegram

Lead role: Customer. Phase 2.

## Requirements
- **FR-113 Activation** - The system shall link a verified adult to a customer record through a single-use enrollment challenge. _Check: A contract number alone cannot activate an account._
- **FR-114 Dashboard** - The system shall display next payment, outstanding principal, contractual balance and unapplied credit separately. _Check: An amount due today cannot be mistaken for a full settlement quote._
- **FR-115 Schedule view** - The system shall show original due, effective date, paid amount, status and remaining amount for each installment. _Check: A partially paid row displays both amount received and remaining._
- **FR-116 Self-service payment** - The system shall open a server-calculated KHQR intent for a selected authorized amount. _Check: Changing the client-side contract ID cannot open another customer’s intent._
- **FR-117 Statements** - The system shall download signed contract copies and receipts through short-lived authorized links. _Check: A copied link fails in a different household’s session._
- **FR-118 Telegram binding** - The system shall validate Mini App launch data server-side and require prior verified identity linkage. _Check: Modified launch parameters cannot create a portal session._
- **FR-119 Preferences** - The system shall maintain English or Khmer preferences, optional message choices and unlink controls. _Check: Unlinking before job execution prevents Telegram delivery._
- **FR-120 Support** - The system shall submit a payment inquiry, correction or payoff request with a trackable case ID. _Check: A customer cannot directly edit the posted ledger._

## Business rules
- BR-WEB-01 - Show original due, effective date, paid amount, status and remaining amount for each installment - A partially paid row displays both amount received and remaining
- BR-WEB-02 - Maintain english or khmer preferences, optional message choices and unlink controls - Unlinking before job execution prevents Telegram delivery

## API
- API-WEB-01 - /portal-links - verify - user_id, customer_id
- API-WEB-02 - /bot-links - unlink - user_id, chat_ref
- API-WEB-03 - /downloads - issue - customer_id, expires_at
- API-WEB-04 - /requests - resolve - customer_id, type

## Screens
- UI-WEB-01 - /web/list - Customer portal and Telegram • Activation
- UI-WEB-02 - /web/detail/{id} - Customer portal and Telegram • Self-service payment
- UI-WEB-03 - /web/review - Customer portal and Telegram • Preferences

## Entities
- portal_links - user_id, customer_id
- bot_links - user_id, chat_ref
- downloads - customer_id, expires_at
- requests - customer_id, type
