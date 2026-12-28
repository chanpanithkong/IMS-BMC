# ALC Payment allocation and adjustments

Lead role: Accountant. Phase 1.

## Requirements
- **FR-065 Waterfall** - The system shall apply confirmed funds to the oldest eligible due using the agreement’s approved component order. _Check: Under principal-first pilot terms a 60 payment on 100 principal plus 6 charge leaves 46._
- **FR-066 Partial payments** - The system shall preserve each installment component’s original, paid and open amounts independently. _Check: Paying the remaining 46 closes the row exactly._
- **FR-067 Multiple dues** - The system shall continue across payable rows in effective-date order without duplicate allocation. _Check: A payment of 150 against two due rows of 106 leaves 62 on the second._
- **FR-068 Unapplied funds** - The system shall record excess as customer credit pending explicit disposition when advance allocation is disabled. _Check: A payment of 120 against one payable 106 creates credit 14._
- **FR-069 Advance payment** - The system shall distinguish payment toward future dues from a request to reduce principal early. _Check: Allocating 106 to next month does not silently recalculate the agreement._
- **FR-070 Payment correction** - The system shall reverse linked allocations in one controlled transaction with reason and independent authorization. _Check: Reversing a posted 60 restores the original 106 due once._
- **FR-071 Credit refund** - The system shall limit an approved repayment of unapplied funds to the remaining unreserved credit. _Check: Two concurrent refunds against credit 14 cannot total more than 14._
- **FR-072 Control totals** - The system shall reconcile confirmed funds to allocations, unused credit and returned amounts by currency. _Check: 120 received equals 106 applied plus 14 unapplied._

## Business rules
- BR-ALC-01 - Continue across payable rows in effective-date order without duplicate allocation - A payment of 150 against two due rows of 106 leaves 62 on the second
- BR-ALC-02 - Limit an approved repayment of unapplied funds to the remaining unreserved credit - Two concurrent refunds against credit 14 cannot total more than 14

## API
- API-ALC-01 - /allocations - reverse - payment_id, component_id
- API-ALC-02 - /credits - apply - contract_id, remaining
- API-ALC-03 - /reversals - approve - payment_id, reason
- API-ALC-04 - /adjustments - authorize - contract_id, approval_id

## Screens
- UI-ALC-01 - /alc/list - Payment allocation and adjustments • Waterfall
- UI-ALC-02 - /alc/detail/{id} - Payment allocation and adjustments • Unapplied funds
- UI-ALC-03 - /alc/review - Payment allocation and adjustments • Credit refund

## Entities
- allocations - payment_id, component_id
- credits - contract_id, remaining
- reversals - payment_id, reason
- adjustments - contract_id, approval_id
