# ORG Tenant, branch and staff administration

Lead role: Owner. Phase 1.

## Requirements
- **FR-001 Onboarding** - The system shall activate a merchant workspace only after verifying its owner and billing identity. _Check: Replaying the invitation creates one owner membership._
- **FR-002 Branch register** - The system shall maintain bilingual names, address, contact, operating hours and unique branch code. _Check: PP01 cannot repeat within one tenant but may exist at another._
- **FR-003 Merchant accounts** - The system shall version the approved beneficiary per branch and currency with separate approval. _Check: Changing the beneficiary disables new intents until reviewed._
- **FR-004 Operator scope** - The system shall limit each user to assigned branches and effective role dates. _Check: A PP01 cashier receives no SR01 portfolio data._
- **FR-005 Duty separation** - The system shall prevent an employee from approving their own application or reversal through another account. _Check: Matching employee identities block approval._
- **FR-006 Terminal access** - The system shall pair one device to one active cash desk and require named sessions. _Check: A transfer to another desk revokes the previous pairing._
- **FR-007 Branch suspension** - The system shall stop new sales while allowing authorized repayment, statements and dispute handling. _Check: A suspended selling branch cannot open a new application._
- **FR-008 Offboarding** - The system shall end grants, revoke sessions and reassign unresolved cases with audit history. _Check: The next request after revocation is denied._

## Business rules
- BR-ORG-01 - Version the approved beneficiary per branch and currency with separate approval - Changing the beneficiary disables new intents until reviewed
- BR-ORG-02 - Stop new sales while allowing authorized repayment, statements and dispute handling - A suspended selling branch cannot open a new application

## API
- API-ORG-01 - /branches - activate - code, timezone
- API-ORG-02 - /members - assign - user_id, branch_id
- API-ORG-03 - /grants - revoke - member_id, role
- API-ORG-04 - /terminals - pair - branch_id, device_ref

## Screens
- UI-ORG-01 - /org/list - Tenant, branch and staff administration • Onboarding
- UI-ORG-02 - /org/detail/{id} - Tenant, branch and staff administration • Operator scope
- UI-ORG-03 - /org/review - Tenant, branch and staff administration • Branch suspension

## Entities
- branches - code, timezone
- members - user_id, branch_id
- grants - member_id, role
- terminals - branch_id, device_ref
