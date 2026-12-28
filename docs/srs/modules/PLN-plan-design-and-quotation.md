# PLN Plan design and quotation

Lead role: Finance manager. Phase 1.

## Requirements
- **FR-025 Plan lifecycle** - The system shall require separate review of each plan version and effective interval before sales use. _Check: A draft revision cannot replace an active approved version._
- **FR-026 Currency** - The system shall restrict a contract to one currency using USD cents or whole KHR. _Check: KHR 1000.50 fails and USD 10.25 passes._
- **FR-027 Down payment** - The system shall validate configured minimum deposit against net cash price and display the shortfall. _Check: At a 20 percent minimum on 1000 a deposit of 150 is short by 50._
- **FR-028 Tenor** - The system shall offer only approved term counts and payment frequencies. _Check: A 13-month request against a 3, 6 or 12 month plan fails._
- **FR-029 Calculation method** - The system shall separate zero-charge, flat-term and reducing-balance plans with explicit rate units. _Check: A total-term percentage cannot be interpreted as a monthly rate._
- **FR-030 Disclosure** - The system shall show cash price, deposit, financed amount, charge, fees, payment dates and total payable together. _Check: The sum of all scheduled amounts plus deposit equals disclosed total._
- **FR-031 Quote lifetime** - The system shall expire an unsigned price quote after the configured deadline and require a refreshed comparison. _Check: An expired quote cannot become a signed contract._
- **FR-032 Comparison** - The system shall compare up to three eligible plans in the same currency against a common basket. _Check: The lowest installment is not labeled cheapest unless its total also qualifies._

## Business rules
- BR-PLN-01 - Validate configured minimum deposit against net cash price and display the shortfall - At a 20 percent minimum on 1000 a deposit of 150 is short by 50
- BR-PLN-02 - Expire an unsigned price quote after the configured deadline and require a refreshed comparison - An expired quote cannot become a signed contract

## API
- API-PLN-01 - /plans - publish - code, currency
- API-PLN-02 - /plan-versions - approve - plan_id, effective_at
- API-PLN-03 - /quotes - price - version_id, total
- API-PLN-04 - /quote-lines - validate - quote_id, qty

## Screens
- UI-PLN-01 - /pln/list - Plan design and quotation • Plan lifecycle
- UI-PLN-02 - /pln/detail/{id} - Plan design and quotation • Tenor
- UI-PLN-03 - /pln/review - Plan design and quotation • Quote lifetime

## Entities
- plans - code, currency
- plan_versions - plan_id, effective_at
- quotes - version_id, total
- quote_lines - quote_id, qty
