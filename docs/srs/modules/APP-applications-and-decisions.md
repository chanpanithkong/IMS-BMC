# APP Applications and decisions

Lead role: Credit reviewer. Phase 1.

## Requirements
- **FR-033 Submission** - The system shall require a verified customer, current quote, mandatory documents and applicable guarantor evidence. _Check: Missing evidence returns a precise task list without submission._
- **FR-034 Affordability worksheet** - The system shall display declared income, commitments and proposed installment separately with source dates. _Check: Income 500 less commitments 150 and proposed 100 leaves 250 before other expenses._
- **FR-035 Exposure** - The system shall aggregate open principal and pending approved commitments within the authorized tenant scope. _Check: Existing 300 plus proposed 800 shows 1100 in one currency._
- **FR-036 Manual review** - The system shall route decisions to authorized human reviewers and record their stated reasons. _Check: A missing field produces a review task rather than automatic rejection._
- **FR-037 Approval authority** - The system shall escalate requests exceeding the active reviewer limit. _Check: At a limit of 1000 a request for 1001 needs a higher authority._
- **FR-038 Request changes** - The system shall return incomplete applications with private notes separated from customer-facing corrections. _Check: The portal never exposes internal case notes._
- **FR-039 Revision binding** - The system shall invalidate authorization if principal, rate, tenor, deposit, asset or signatory changes. _Check: Changing six periods to twelve requires renewed approval._
- **FR-040 Decision history** - The system shall retain prior outcomes, evidence references and reviewer identity when a case is appealed. _Check: An appeal creates a linked decision without editing the original._

## Business rules
- BR-APP-01 - Aggregate open principal and pending approved commitments within the authorized tenant scope - Existing 300 plus proposed 800 shows 1100 in one currency
- BR-APP-02 - Invalidate authorization if principal, rate, tenor, deposit, asset or signatory changes - Changing six periods to twelve requires renewed approval

## API
- API-APP-01 - /applications - submit - quote_id, status
- API-APP-02 - /evidence - verify - application_id, kind
- API-APP-03 - /reviews - assign - application_id, reviewer_id
- API-APP-04 - /decisions - decide - review_id, outcome

## Screens
- UI-APP-01 - /app/list - Applications and decisions • Submission
- UI-APP-02 - /app/detail/{id} - Applications and decisions • Manual review
- UI-APP-03 - /app/review - Applications and decisions • Revision binding

## Entities
- applications - quote_id, status
- evidence - application_id, kind
- reviews - application_id, reviewer_id
- decisions - review_id, outcome
