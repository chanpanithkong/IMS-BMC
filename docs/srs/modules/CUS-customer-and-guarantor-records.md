# CUS Customer and guarantor records

Lead role: Sales officer. Phase 1.

## Requirements
- **FR-009 Registration** - The system shall assign a tenant-local customer number and preserve Khmer and Latin names separately. _Check: A search by either approved spelling returns one customer._
- **FR-010 Contact verification** - The system shall verify the selected channel and record its date, purpose and consent status. _Check: An unverified replacement number cannot receive account links._
- **FR-011 Duplicate check** - The system shall flag exact protected identifier matches for review without automatically merging profiles. _Check: A shared family phone cannot merge two customers._
- **FR-012 Identity evidence** - The system shall accept approved document types through a private quarantine and review workflow. _Check: An unreadable file prevents verified status._
- **FR-013 Privacy controls** - The system shall mask identifiers by default and record purpose for each authorized reveal. _Check: The cashier view shows only the last four identifier characters._
- **FR-014 Guarantor linkage** - The system shall capture a separate verified identity and explicit agreement scope when a plan requires a guarantor. _Check: An emergency contact is never automatically designated a guarantor._
- **FR-015 Profile changes** - The system shall preserve previous reviewed details and require renewed verification after sensitive edits. _Check: A corrected identifier invalidates pending approval but preserves signed documents._
- **FR-016 Customer history** - The system shall display authorized agreements, payment history and unresolved disputes across permitted branches. _Check: A closed contract remains readable without exposing another household._

## Business rules
- BR-CUS-01 - Flag exact protected identifier matches for review without automatically merging profiles - A shared family phone cannot merge two customers
- BR-CUS-02 - Preserve previous reviewed details and require renewed verification after sensitive edits - A corrected identifier invalidates pending approval but preserves signed documents

## API
- API-CUS-01 - /customers - verify - customer_no, name_km
- API-CUS-02 - /contacts - confirm - customer_id, verified_at
- API-CUS-03 - /documents - review - customer_id, object_key
- API-CUS-04 - /guarantors - link - application_id, person_id

## Screens
- UI-CUS-01 - /cus/list - Customer and guarantor records • Registration
- UI-CUS-02 - /cus/detail/{id} - Customer and guarantor records • Identity evidence
- UI-CUS-03 - /cus/review - Customer and guarantor records • Profile changes

## Entities
- customers - customer_no, name_km
- contacts - customer_id, verified_at
- documents - customer_id, object_key
- guarantors - application_id, person_id
