# Installment Management System (IMS)

Software Requirements Specification • ICTBMC-IMS-SRS-2026-001 • Draft v1.0 • 26 December 2026

ICT BMC Enterprise Software Engineering Division • Cambodia • `/docs/SRS.md`

## 1. Executive summary

IMS supports a Cambodian retailer selling phones, appliances, furniture or serialized goods over time. It ties a verified customer, one approved price, signed terms and actual delivery to a reproducible payment schedule. Staff can explain what is due today, how prior payments were applied and how much would settle an agreement early. The merchant receives funds through its own approved account.

## 2. Document control

This is a proposed baseline for owners, branch managers, sales officers, finance teams, collectors, developers and QA. It follows ISO/IEC/IEEE 29148:2018 requirements identification and verification conventions with the IEEE 830-1998 legacy SRS outline. Each functional row contains a required behavior and an observable acceptance check. No professional opinion, regulatory clearance or executed test is claimed.

## 3. Revision history

Version 1.0 • 26 December 2026. Initial review baseline. Keep IDs stable. Record changes to calculations with revised fixtures and migration impact. Never retroactively rewrite signed terms during a software release.

## 4. Approvals

| Reviewer | Required decision | Status |
| --- | --- | --- |
| Retail owner | Branches, goods, payment channels and limits | Pending |
| Cambodian legal adviser | Permitted product structure, licensing, disclosures, enforceability, contact and retention rules | Pending |
| Finance lead | Allocation order, charge basis, accounting treatment, concessions and settlement | Pending |
| Security lead | Customer evidence, role conflicts, recovery and export controls | Pending |
| QA lead | Parallel calculations, race tests and reconciliation evidence | Pending |

## 5. Introduction and scope

FR identifies a functional obligation, BR a control, NFR a quality threshold and TS a verification scenario. Use Asia/Phnom_Penh dates and UTC timestamps. A business day is the local calendar day. Treat start times as inclusive and end times as exclusive. All names and charges in examples are fictional.

| Term | Meaning |
| --- | --- |
| Tenant | A retail organization with its own customers, branches, configuration and accounting scope. |
| Principal | Net cash selling price less deposit in the pilot model. |
| Term charge | A separately disclosed amount for the agreed period. A total-term rate is distinct from a periodic rate. |
| Due | One scheduled row with an effective date and components. |
| Allocation | An immutable application of verified funds or credit to an obligation. |
| DPD | Calendar days past the oldest unpaid effective due date, floored at zero. |
| Payoff | A time-limited calculation for settling all remaining obligations. |
| KHQR | Cambodian QR payment format used through an approved receiving bank or gateway. |

Scope assumes merchant-administered deferred sales. Exclude cash lending, deposit-taking, third-party fund custody, automatic credit scoring, credit bureau submission, autonomous enforcement, device disabling and repossession. Software terminology does not determine the legal classification. Keep live financing, fees and signed templates disabled until their use is reviewed for the actual operator.

## 6. Operating model

```mermaid
flowchart TB
 Customer --> Web[Customer portal]
 Staff --> Admin[Merchant portal]
 Web --> API[FastAPI]
 Admin --> API
 API --> DB[PostgreSQL]
 API --> Queue[Redis and ARQ]
 API --> Files[Private S3 storage]
 API <--> Bank[KHQR provider]
 Queue --> Bot[Telegram]
```

A branch cashier collects funds while an independent reviewer controls exceptions. The platform administrator operates the service without standing access to customer identity documents. One account may hold grants in several branches. Every request must resolve one tenant and permitted branch scope before loading data.

| Code | Module | Lead role |
| --- | --- | --- |
| ORG | Tenant, branch and staff administration | Owner |
| CUS | Customer and guarantor records | Sales officer |
| SKU | Products, assets and reservations | Inventory officer |
| PLN | Plan design and quotation | Finance manager |
| APP | Applications and decisions | Credit reviewer |
| CTR | Agreements, deposits and delivery | Branch manager |
| SCH | Installment schedule engine | Finance manager |
| PAY | Cash and Bakong KHQR collection | Cashier |
| ALC | Payment allocation and adjustments | Accountant |
| ARR | Overdue monitoring and charges | Collections lead |
| COL | Collections and respectful communication | Collector |
| SET | Early payoff and closure | Finance manager |
| AMD | Rescheduling, returns and loss review | Credit reviewer |
| FIN | Cash control and settlement | Accountant |
| WEB | Customer portal and Telegram | Customer |
| OPS | Reporting, audit and resilience | Administrator |

## 7. Functional requirements

Each fixture begins with an active tenant and appropriate authorization unless specified otherwise. Denied writes preserve prior balances. Capture the denial separately. Perform each example with synthetic records.

### 7.1 Tenant, branch and staff administration

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-001 | Onboarding | The system shall activate a merchant workspace only after verifying its owner and billing identity. | Replaying the invitation creates one owner membership. |
| FR-002 | Branch register | The system shall maintain bilingual names, address, contact, operating hours and unique branch code. | PP01 cannot repeat within one tenant but may exist at another. |
| FR-003 | Merchant accounts | The system shall version the approved beneficiary per branch and currency with separate approval. | Changing the beneficiary disables new intents until reviewed. |
| FR-004 | Operator scope | The system shall limit each user to assigned branches and effective role dates. | A PP01 cashier receives no SR01 portfolio data. |
| FR-005 | Duty separation | The system shall prevent an employee from approving their own application or reversal through another account. | Matching employee identities block approval. |
| FR-006 | Terminal access | The system shall pair one device to one active cash desk and require named sessions. | A transfer to another desk revokes the previous pairing. |
| FR-007 | Branch suspension | The system shall stop new sales while allowing authorized repayment, statements and dispute handling. | A suspended selling branch cannot open a new application. |
| FR-008 | Offboarding | The system shall end grants, revoke sessions and reassign unresolved cases with audit history. | The next request after revocation is denied. |

### 7.2 Customer and guarantor records

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-009 | Registration | The system shall assign a tenant-local customer number and preserve Khmer and Latin names separately. | A search by either approved spelling returns one customer. |
| FR-010 | Contact verification | The system shall verify the selected channel and record its date, purpose and consent status. | An unverified replacement number cannot receive account links. |
| FR-011 | Duplicate check | The system shall flag exact protected identifier matches for review without automatically merging profiles. | A shared family phone cannot merge two customers. |
| FR-012 | Identity evidence | The system shall accept approved document types through a private quarantine and review workflow. | An unreadable file prevents verified status. |
| FR-013 | Privacy controls | The system shall mask identifiers by default and record purpose for each authorized reveal. | The cashier view shows only the last four identifier characters. |
| FR-014 | Guarantor linkage | The system shall capture a separate verified identity and explicit agreement scope when a plan requires a guarantor. | An emergency contact is never automatically designated a guarantor. |
| FR-015 | Profile changes | The system shall preserve previous reviewed details and require renewed verification after sensitive edits. | A corrected identifier invalidates pending approval but preserves signed documents. |
| FR-016 | Customer history | The system shall display authorized agreements, payment history and unresolved disputes across permitted branches. | A closed contract remains readable without exposing another household. |

### 7.3 Products, assets and reservations

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-017 | Catalogue | The system shall maintain category, unit, warranty term and branch availability. | An inactive model cannot enter a new quote. |
| FR-018 | Serial tracking | The system shall enforce unique normalized serial numbers for tracked goods. | The same serial cannot back two active agreements. |
| FR-019 | Cash price | The system shall retain the effective cash selling price and approved discount separately. | USD 1050 less 50 yields a cash basis of 1000. |
| FR-020 | Inventory check | The system shall exclude damaged, held or delivered units from new reservations. | Of five units with two held and one damaged only two remain available. |
| FR-021 | Exclusive hold | The system shall lock the serial before reserving it for a pending agreement. | Two simultaneous requests for the last device yield one hold. |
| FR-022 | Hold expiry | The system shall release an unused quote reservation after 30 minutes unless extended by an authorized decision. | A cleanup retry never releases a contracted unit. |
| FR-023 | Substitution | The system shall require a new customer-confirmed quote after a model or price change. | Replacing the device invalidates the prior approval digest. |
| FR-024 | Handover evidence | The system shall preserve the exact serial, condition, branch and recipient acknowledgment at delivery. | The invoice and handover show the same device identifier. |

### 7.4 Plan design and quotation

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-025 | Plan lifecycle | The system shall require separate review of each plan version and effective interval before sales use. | A draft revision cannot replace an active approved version. |
| FR-026 | Currency | The system shall restrict a contract to one currency using USD cents or whole KHR. | KHR 1000.50 fails and USD 10.25 passes. |
| FR-027 | Down payment | The system shall validate configured minimum deposit against net cash price and display the shortfall. | At a 20 percent minimum on 1000 a deposit of 150 is short by 50. |
| FR-028 | Tenor | The system shall offer only approved term counts and payment frequencies. | A 13-month request against a 3, 6 or 12 month plan fails. |
| FR-029 | Calculation method | The system shall separate zero-charge, flat-term and reducing-balance plans with explicit rate units. | A total-term percentage cannot be interpreted as a monthly rate. |
| FR-030 | Disclosure | The system shall show cash price, deposit, financed amount, charge, fees, payment dates and total payable together. | The sum of all scheduled amounts plus deposit equals disclosed total. |
| FR-031 | Quote lifetime | The system shall expire an unsigned price quote after the configured deadline and require a refreshed comparison. | An expired quote cannot become a signed contract. |
| FR-032 | Comparison | The system shall compare up to three eligible plans in the same currency against a common basket. | The lowest installment is not labeled cheapest unless its total also qualifies. |

### 7.5 Applications and decisions

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-033 | Submission | The system shall require a verified customer, current quote, mandatory documents and applicable guarantor evidence. | Missing evidence returns a precise task list without submission. |
| FR-034 | Affordability worksheet | The system shall display declared income, commitments and proposed installment separately with source dates. | Income 500 less commitments 150 and proposed 100 leaves 250 before other expenses. |
| FR-035 | Exposure | The system shall aggregate open principal and pending approved commitments within the authorized tenant scope. | Existing 300 plus proposed 800 shows 1100 in one currency. |
| FR-036 | Manual review | The system shall route decisions to authorized human reviewers and record their stated reasons. | A missing field produces a review task rather than automatic rejection. |
| FR-037 | Approval authority | The system shall escalate requests exceeding the active reviewer limit. | At a limit of 1000 a request for 1001 needs a higher authority. |
| FR-038 | Request changes | The system shall return incomplete applications with private notes separated from customer-facing corrections. | The portal never exposes internal case notes. |
| FR-039 | Revision binding | The system shall invalidate authorization if principal, rate, tenor, deposit, asset or signatory changes. | Changing six periods to twelve requires renewed approval. |
| FR-040 | Decision history | The system shall retain prior outcomes, evidence references and reviewer identity when a case is appealed. | An appeal creates a linked decision without editing the original. |

### 7.6 Agreements, deposits and delivery

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-041 | Contract issue | The system shall generate one immutable agreement number from an approved current application. | Two simultaneous issue attempts return one reference. |
| FR-042 | Document preview | The system shall render the approved bilingual template with fee schedule and asset references. | A required blank field blocks signing. |
| FR-043 | Acceptance | The system shall bind the reviewed document digest and signatory evidence to the approved version. | Changing the rendered amount invalidates acceptance. |
| FR-044 | Deposit receipt | The system shall collect verified deposit funds once and classify them separately from installment repayments. | A USD 200 deposit against 1000 leaves financed principal 800. |
| FR-045 | Activation gate | The system shall require signed terms, required deposits, valid approval and an assigned asset before delivery. | A pending KHQR never authorizes handover. |
| FR-046 | Delivery | The system shall atomically record receipt of goods, consume the reservation and activate the schedule. | Replaying delivery creates no second receivable or stock issue. |
| FR-047 | Pre-delivery cancellation | The system shall release the asset and open a deposit resolution case under the accepted terms. | A cancelled agreement with paid deposit cannot close without documented disposition. |
| FR-048 | Customer copy | The system shall provide a private agreement PDF, schedule and deposit receipt to the verified customer. | A different customer cannot retrieve any of the files. |

### 7.7 Installment schedule engine

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-049 | Principal | The system shall derive financed principal from approved net cash price less applied deposit. | 1000 less 200 yields 800 without adding the deposit to future dues. |
| FR-050 | Zero-charge split | The system shall allocate equal rounded principal across the term and settle residual units on the last row. | USD 100 across three dates gives 33.33, 33.33 and 33.34. |
| FR-051 | Flat term | The system shall compute the approved one-time term charge on original principal and allocate it over the term. | 800 at an illustrative total-term 6 percent yields 48 and eight dues of 106. |
| FR-052 | Reducing balance | The system shall calculate each period charge from opening principal using the selected periodic rate. | Opening 800 at a sample monthly 1 percent gives first charge 8. |
| FR-053 | Date anchoring | The system shall derive every date from the original anchor and clamp short months without drift. | 31 January 2027 continues on 28 February then 31 March. |
| FR-054 | Holiday rules | The system shall apply an approved business-day shift without changing the original date or adding hidden charges. | A moved due date shows both dates and uses the effective date for arrears. |
| FR-055 | Integrity | The system shall reject a schedule unless opening principal equals summed principal components and closing principal is zero. | A one-cent unexplained difference prevents activation. |
| FR-056 | Version history | The system shall freeze activated rows and supersede future unpaid amounts through a signed amendment only. | A revised schedule preserves every prior payment and original due reference. |

### 7.8 Cash and Bakong KHQR collection

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-057 | Cash posting | The system shall record tender, applied amount, change, currency and named drawer. | Tendering 110 against 106 produces change 4 and increases cash by 106. |
| FR-058 | Dynamic KHQR | The system shall reserve an indicated amount and issue an expiring five-minute payment request for the approved payee. | Two refreshes return one active reference. |
| FR-059 | Authentication | The system shall validate contracted gateway authentication before treating an event as trusted. | An altered signed amount produces no allocation. |
| FR-060 | Payment matching | The system shall match payee, transaction reference, final status, amount, currency and contract reference. | A KHR confirmation cannot credit a USD intent. |
| FR-061 | Replay control | The system shall deduplicate provider events and financial transaction IDs across webhook and polling paths. | One hundred callbacks and one status poll yield one posted transfer. |
| FR-062 | Late settlement | The system shall separate delayed notification from a genuinely late transfer using authenticated settlement time. | A second real payment enters review instead of producing negative dues. |
| FR-063 | Receipt issuance | The system shall generate a unique bilingual receipt only after posting confirmed funds. | A printer retry produces a COPY with the same number. |
| FR-064 | Recovery | The system shall query unresolved intents before replacement and show an unknown status during timeouts. | A screenshot never marks the contract paid. |

### 7.9 Payment allocation and adjustments

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-065 | Waterfall | The system shall apply confirmed funds to the oldest eligible due using the agreement’s approved component order. | Under principal-first pilot terms a 60 payment on 100 principal plus 6 charge leaves 46. |
| FR-066 | Partial payments | The system shall preserve each installment component’s original, paid and open amounts independently. | Paying the remaining 46 closes the row exactly. |
| FR-067 | Multiple dues | The system shall continue across payable rows in effective-date order without duplicate allocation. | A payment of 150 against two due rows of 106 leaves 62 on the second. |
| FR-068 | Unapplied funds | The system shall record excess as customer credit pending explicit disposition when advance allocation is disabled. | A payment of 120 against one payable 106 creates credit 14. |
| FR-069 | Advance payment | The system shall distinguish payment toward future dues from a request to reduce principal early. | Allocating 106 to next month does not silently recalculate the agreement. |
| FR-070 | Payment correction | The system shall reverse linked allocations in one controlled transaction with reason and independent authorization. | Reversing a posted 60 restores the original 106 due once. |
| FR-071 | Credit refund | The system shall limit an approved repayment of unapplied funds to the remaining unreserved credit. | Two concurrent refunds against credit 14 cannot total more than 14. |
| FR-072 | Control totals | The system shall reconcile confirmed funds to allocations, unused credit and returned amounts by currency. | 120 received equals 106 applied plus 14 unapplied. |

### 7.10 Overdue monitoring and charges

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-073 | Overdue detection | The system shall mark a positive outstanding due overdue at local midnight following its effective due date. | An unpaid 10 January due is one day past due on 11 January. |
| FR-074 | Aging | The system shall assign a contract to one bucket using its oldest unpaid effective due. | At 31 days it moves from 1–30 to 31–60 without counting the contract twice. |
| FR-075 | Grace interval | The system shall keep overdue aging distinct from the permitted fee start date. | A three-day grace covers days one to three without a fee. |
| FR-076 | Fee controls | The system shall disable late charges unless an authorized reviewed contract rule is enabled. | An unconfigured branch generates zero penalty entries. |
| FR-077 | Assessment | The system shall apply an authorized noncompounding assessment once per due and eligible period subject to caps. | Running the same job twice produces one assessment and no fee on fee. |
| FR-078 | Waiver | The system shall require a reason and different approver for a fee waiver. | Waiving a charge does not alter principal or historical due dates. |
| FR-079 | Recalculation | The system shall recompute delinquency on confirmed payments, corrections and schedule changes. | Settling the oldest row moves aging to the next unpaid row. |
| FR-080 | Pause | The system shall suspend automated charge processing on disputed amounts pending case review. | A frozen component accrues no automatic charge during pause. |

### 7.11 Collections and respectful communication

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-081 | Work queue | The system shall assign cases to authorized collectors by branch, payable status and next action. | A collector cannot open another branch’s restricted cases. |
| FR-082 | Reminder cadence | The system shall schedule configurable notices three days before due, on due date and after missed payment. | A newly activated agreement skips already elapsed reminders. |
| FR-083 | Contact boundaries | The system shall send through verified, permitted channels within approved local hours and daily frequency limits. | Two scheduled jobs for one recipient respect the one-per-day pilot rule. |
| FR-084 | Privacy | The system shall exclude debt details and guarantor information from device notifications and group messages. | A Telegram lock screen shows a generic private account notice. |
| FR-085 | Promises | The system shall record amount, expected date, supporting note and outcome without changing the contract schedule. | An unfulfilled promise creates review work without moving the original due date. |
| FR-086 | Disputes | The system shall route contested amounts to an independent reviewer and suppress related automated outreach. | A queued message is cancelled before sending when a dispute opens. |
| FR-087 | Hardship requests | The system shall record a voluntary assistance request and assign review without automatic adverse action. | A proposed accommodation does not edit existing dues until approved. |
| FR-088 | Closure | The system shall stop outstanding collection tasks after verified resolution and preserve contact history. | A settled account receives no next-day overdue reminder. |

### 7.12 Early payoff and closure

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-089 | Payoff preview | The system shall show outstanding principal, earned unpaid charges, approved adjustments and available credits separately. | A quote displays every component contributing to its total. |
| FR-090 | Unearned charges | The system shall apply the approved early-settlement treatment without double subtraction. | An 848 future obligation with 48 fully rebated leaves 800 before other adjustments. |
| FR-091 | Quote expiry | The system shall bind the quote to an as-of date, contract revision and ledger watermark. | An intervening payment invalidates the old quote. |
| FR-092 | Payoff settlement | The system shall require verified funds and zero unexplained residual before closing all remaining dues. | A short payment of one cent leaves the agreement open. |
| FR-093 | Pending review | The system shall prevent closure while a financial dispute, unconfirmed transfer or unresolved credit remains. | An unused 14 credit requires disposition before clearance. |
| FR-094 | Clearance letter | The system shall issue an immutable certificate with paid date, agreement number and verified balance. | A reprint retains its original issue reference. |
| FR-095 | Release tracking | The system shall record any required document release and recipient acknowledgment as a separate controlled action. | Financial closure does not fabricate a transfer of ownership. |
| FR-096 | Reopening | The system shall route a later confirmed reversal against a closed agreement to reviewed correction. | An unauthorized user cannot reopen a paid contract. |

### 7.13 Rescheduling, returns and loss review

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-097 | Reschedule request | The system shall capture the requested change, effective date, reasons and supporting documents. | A request alone changes no posted obligation. |
| FR-098 | Balance snapshot | The system shall exclude previously settled principal from the proposed replacement schedule. | Principal 800 after 300 principal paid leaves 500 to reschedule. |
| FR-099 | Comparison | The system shall display old and new dates, remaining totals, fees and customer impact before approval. | Any added charge appears separately and cannot be silently capitalized. |
| FR-100 | Consent | The system shall require independent authorization and a recorded acceptance of the exact revised document. | Changing a due date after signing invalidates approval. |
| FR-101 | Atomic replacement | The system shall supersede open future rows and activate replacements in the same transaction. | A simulated failure leaves the original schedule intact. |
| FR-102 | Returned assets | The system shall record voluntary return condition, custody and review without automatically clearing debt. | A returned device remains unavailable for resale until reviewed. |
| FR-103 | Settlement adjustment | The system shall apply approved return value through a linked adjustment with customer-visible calculation. | A 200 approved credit against 500 eligible principal leaves 300. |
| FR-104 | Loss recognition | The system shall separate an approved accounting write-off from contractual forgiveness and prohibit automatic enforcement. | Writing off 300 for reporting never issues a paid certificate. |

### 7.14 Cash control and settlement

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-105 | Opening drawer | The system shall assign one active cashier and counted float per drawer and currency. | Another user cannot open an already assigned cash drawer. |
| FR-106 | Cash custody | The system shall record confirmed drops, paid-outs and transfers with independent evidence. | A safe transfer decreases drawer balance without affecting customer debt. |
| FR-107 | Blind close | The system shall hide expected cash until denomination counts are submitted. | Opening 50 plus net receipts 106 less a drop of 40 yields 116 expected. |
| FR-108 | Discrepancy | The system shall require an explanation and approval for every nonzero drawer variance. | A count of 115 against 116 produces minus 1. |
| FR-109 | Bank match | The system shall compare gross confirmed payments less provider fees and refunds to deposits by currency. | Gross 106 less 1 fee expects 105 and a 104 deposit flags a shortage of 1. |
| FR-110 | Posting integrity | The system shall require balanced debit and credit amounts for exported journals and unique source references. | A journal out of balance by 0.01 cannot post. |
| FR-111 | Period close | The system shall lock reconciled business dates and record subsequent corrections by linked entry. | Yesterday’s signed closing report remains reproducible. |
| FR-112 | Portfolio tie-out | The system shall compare opening principal plus originations minus principal reductions to closing principal. | Opening 1000 plus 800 new less 300 principal collected leaves 1500. |

### 7.15 Customer portal and Telegram

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-113 | Activation | The system shall link a verified adult to a customer record through a single-use enrollment challenge. | A contract number alone cannot activate an account. |
| FR-114 | Dashboard | The system shall display next payment, outstanding principal, contractual balance and unapplied credit separately. | An amount due today cannot be mistaken for a full settlement quote. |
| FR-115 | Schedule view | The system shall show original due, effective date, paid amount, status and remaining amount for each installment. | A partially paid row displays both amount received and remaining. |
| FR-116 | Self-service payment | The system shall open a server-calculated KHQR intent for a selected authorized amount. | Changing the client-side contract ID cannot open another customer’s intent. |
| FR-117 | Statements | The system shall download signed contract copies and receipts through short-lived authorized links. | A copied link fails in a different household’s session. |
| FR-118 | Telegram binding | The system shall validate Mini App launch data server-side and require prior verified identity linkage. | Modified launch parameters cannot create a portal session. |
| FR-119 | Preferences | The system shall maintain English or Khmer preferences, optional message choices and unlink controls. | Unlinking before job execution prevents Telegram delivery. |
| FR-120 | Support | The system shall submit a payment inquiry, correction or payoff request with a trackable case ID. | A customer cannot directly edit the posted ledger. |

### 7.16 Reporting, audit and resilience

| ID | Function | Required behavior | Acceptance check |
| --- | --- | --- | --- |
| FR-121 | Portfolio reporting | The system shall filter signed, delivered, overdue and settled contracts by branch, period and currency. | Draft applications contribute zero outstanding principal. |
| FR-122 | Collector results | The system shall separate promised amounts, actual collections, reversals and disputed balances. | A promise without verified payment contributes zero collected cash. |
| FR-123 | Export controls | The system shall generate scoped CSV and XLSX with reporting cutoff and literal text protection. | A revoked requester cannot fetch an earlier export. |
| FR-124 | Audit trail | The system shall append protected access, financial events, authorization changes and denied attempts to immutable history. | Direct editing of a recorded approval is denied. |
| FR-125 | Outage behavior | The system shall block digital acceptance, settlement and delivery while authoritative state is unavailable. | An offline draft cannot produce a receipt or activate an agreement. |
| FR-126 | Continuity reconciliation | The system shall record approved manual receipts with separate event and posting times and duplicate checks. | A repeated branch and paper number cannot credit an account twice. |
| FR-127 | Recovery | The system shall reconcile provider activity and ledger movements after restoration before enabling affected writes. | A missing bank payment remains flagged until investigated. |
| FR-128 | Retention and exit | The system shall apply approved retention by record class and honor preservation holds before tenant archival. | An unresolved customer credit prevents final closure. |

## 8. Business and calculation rules

| Rule | Control | Verification |
| --- | --- | --- |
| BR-ORG-01 | Version the approved beneficiary per branch and currency with separate approval | Changing the beneficiary disables new intents until reviewed |
| BR-ORG-02 | Stop new sales while allowing authorized repayment, statements and dispute handling | A suspended selling branch cannot open a new application |
| BR-CUS-01 | Flag exact protected identifier matches for review without automatically merging profiles | A shared family phone cannot merge two customers |
| BR-CUS-02 | Preserve previous reviewed details and require renewed verification after sensitive edits | A corrected identifier invalidates pending approval but preserves signed documents |
| BR-SKU-01 | Retain the effective cash selling price and approved discount separately | USD 1050 less 50 yields a cash basis of 1000 |
| BR-SKU-02 | Require a new customer-confirmed quote after a model or price change | Replacing the device invalidates the prior approval digest |
| BR-PLN-01 | Validate configured minimum deposit against net cash price and display the shortfall | At a 20 percent minimum on 1000 a deposit of 150 is short by 50 |
| BR-PLN-02 | Expire an unsigned price quote after the configured deadline and require a refreshed comparison | An expired quote cannot become a signed contract |
| BR-APP-01 | Aggregate open principal and pending approved commitments within the authorized tenant scope | Existing 300 plus proposed 800 shows 1100 in one currency |
| BR-APP-02 | Invalidate authorization if principal, rate, tenor, deposit, asset or signatory changes | Changing six periods to twelve requires renewed approval |
| BR-CTR-01 | Bind the reviewed document digest and signatory evidence to the approved version | Changing the rendered amount invalidates acceptance |
| BR-CTR-02 | Release the asset and open a deposit resolution case under the accepted terms | A cancelled agreement with paid deposit cannot close without documented disposition |
| BR-SCH-01 | Compute the approved one-time term charge on original principal and allocate it over the term | 800 at an illustrative total-term 6 percent yields 48 and eight dues of 106 |
| BR-SCH-02 | Reject a schedule unless opening principal equals summed principal components and closing principal is zero | A one-cent unexplained difference prevents activation |
| BR-PAY-01 | Validate contracted gateway authentication before treating an event as trusted | An altered signed amount produces no allocation |
| BR-PAY-02 | Generate a unique bilingual receipt only after posting confirmed funds | A printer retry produces a COPY with the same number |
| BR-ALC-01 | Continue across payable rows in effective-date order without duplicate allocation | A payment of 150 against two due rows of 106 leaves 62 on the second |
| BR-ALC-02 | Limit an approved repayment of unapplied funds to the remaining unreserved credit | Two concurrent refunds against credit 14 cannot total more than 14 |
| BR-ARR-01 | Keep overdue aging distinct from the permitted fee start date | A three-day grace covers days one to three without a fee |
| BR-ARR-02 | Recompute delinquency on confirmed payments, corrections and schedule changes | Settling the oldest row moves aging to the next unpaid row |
| BR-COL-01 | Send through verified, permitted channels within approved local hours and daily frequency limits | Two scheduled jobs for one recipient respect the one-per-day pilot rule |
| BR-COL-02 | Record a voluntary assistance request and assign review without automatic adverse action | A proposed accommodation does not edit existing dues until approved |
| BR-SET-01 | Bind the quote to an as-of date, contract revision and ledger watermark | An intervening payment invalidates the old quote |
| BR-SET-02 | Record any required document release and recipient acknowledgment as a separate controlled action | Financial closure does not fabricate a transfer of ownership |
| BR-AMD-01 | Display old and new dates, remaining totals, fees and customer impact before approval | Any added charge appears separately and cannot be silently capitalized |
| BR-AMD-02 | Apply approved return value through a linked adjustment with customer-visible calculation | A 200 approved credit against 500 eligible principal leaves 300 |
| BR-FIN-01 | Hide expected cash until denomination counts are submitted | Opening 50 plus net receipts 106 less a drop of 40 yields 116 expected |
| BR-FIN-02 | Lock reconciled business dates and record subsequent corrections by linked entry | Yesterday’s signed closing report remains reproducible |
| BR-WEB-01 | Show original due, effective date, paid amount, status and remaining amount for each installment | A partially paid row displays both amount received and remaining |
| BR-WEB-02 | Maintain english or khmer preferences, optional message choices and unlink controls | Unlinking before job execution prevents Telegram delivery |
| BR-OPS-01 | Generate scoped csv and xlsx with reporting cutoff and literal text protection | A revoked requester cannot fetch an earlier export |
| BR-OPS-02 | Reconcile provider activity and ledger movements after restoration before enabling affected writes | A missing bank payment remains flagged until investigated |

### 8.1 Authoritative calculation model

Use decimal arithmetic with at least 28 significant digits internally. Let P equal net cash price minus confirmed deposit. Let n be the number of periods. For zero-charge plans the periodic charge is zero. For a flat plan the total charge is round(P × approved total-term rate). Divide principal and charge separately into rounded shares and adjust the last row for the exact remainder. Reject any result with negative rows. Never add fees to principal without a separately approved product change.

For a fixed periodic reducing-balance plan with rate r greater than zero, compute the regular payment as round(P × r / (1 − (1 + r)^(-n))). For each row, round its opening balance multiplied by r to calculate the charge. Reduce principal by payment less charge. On the final row collect all remaining principal plus that period’s charge. Reject non-amortizing rows. Use the zero-charge rule at r = 0. Do not derive a periodic rate from an annual figure without a reviewed convention.

Round half up to cents for USD and whole riel for KHR. Generate dates independently from the original anchor. Weekly plans advance seven calendar days. Monthly plans clamp the anchor in short months. Save all shifts under a dated calendar policy. A date change alone produces no incremental charge in the pilot.

### 8.2 Worked flat-term schedule

Synthetic phone sale with net cash price USD 1000, verified deposit 200 and financed principal 800. The illustrative 6 percent charge applies once to the full term. Charge 48, total scheduled 848 and total contracted payments including deposit 1048. These are test fixtures, not offered rates.

| Due date | Opening | Principal | Charge | Payment | Closing |
| --- | --- | --- | --- | --- | --- |
| 2027-01-31 | 800 | 100 | 6 | 106 | 700 |
| 2027-02-28 | 700 | 100 | 6 | 106 | 600 |
| 2027-03-31 | 600 | 100 | 6 | 106 | 500 |
| 2027-04-30 | 500 | 100 | 6 | 106 | 400 |
| 2027-05-31 | 400 | 100 | 6 | 106 | 300 |
| 2027-06-30 | 300 | 100 | 6 | 106 | 200 |
| 2027-07-31 | 200 | 100 | 6 | 106 | 100 |
| 2027-08-31 | 100 | 100 | 6 | 106 | 0 |

### 8.3 Reducing-balance verification

Independent fixture with USD 800 principal, eight monthly periods and a test periodic rate of 1 percent. Use the table to verify the server, signed document and exported schedule agree to the cent.

| Period | Opening | Principal | Charge | Payment | Closing |
| --- | --- | --- | --- | --- | --- |
| 1 | 800 | 96.55 | 8.00 | 104.55 | 703.45 |
| 2 | 703.45 | 97.52 | 7.03 | 104.55 | 605.93 |
| 3 | 605.93 | 98.49 | 6.06 | 104.55 | 507.44 |
| 4 | 507.44 | 99.48 | 5.07 | 104.55 | 407.96 |
| 5 | 407.96 | 100.47 | 4.08 | 104.55 | 307.49 |
| 6 | 307.49 | 101.48 | 3.07 | 104.55 | 206.01 |
| 7 | 206.01 | 102.49 | 2.06 | 104.55 | 103.52 |
| 8 | 103.52 | 103.52 | 1.04 | 104.56 | 0.00 |

Total charge USD 36.41. Total scheduled USD 836.41. The last payment absorbs rounding. Neither schedule includes a late fee or tax assumption.

## 9. Non-functional requirements

Use 20 branches, 100000 agreements, two million dues and 100 simultaneous staff sessions for a 30-minute load test. Measure API latency separately from bank response time.

| ID | Release threshold |
| --- | --- |
| NFR-001 | Customer lookup p95 under 400 ms at 100 reads per second. |
| NFR-002 | Generate a 60-row quote in under 500 ms at p95. |
| NFR-003 | Post confirmed funds in under one second at p95 at 30 writes per second. |
| NFR-004 | Recompute 100000 contract aging records within 15 minutes. |
| NFR-005 | Export 50000 ledger lines asynchronously in under two minutes. |
| NFR-006 | Zero duplicate allocations across 100 simultaneous callback replays. |
| NFR-007 | One successful reservation per exclusive asset in a 100-client race. |
| NFR-008 | Monthly availability at least 99.9 percent including maintenance. |
| NFR-009 | Restore service within two hours during a quarterly recovery exercise. |
| NFR-010 | Limit database recovery point to five minutes and reconcile provider records before reopening. |
| NFR-011 | Encrypted daily backups retained for 35 days under the proposed schedule. |
| NFR-012 | No lost confirmed allocations after simulated Redis loss. |
| NFR-013 | Zero foreign tenant records in API, export, media and worker isolation tests. |
| NFR-014 | Staff MFA for approvals, beneficiary changes and refunds. |
| NFR-015 | JWT lifetime ten minutes with Secure HttpOnly SameSite=Lax rotating refresh cookies. |
| NFR-016 | Lock shared cashier terminals after two minutes of inactivity. |
| NFR-017 | Expire signed identity document links within 60 seconds and recheck user grants. |
| NFR-018 | Use TLS 1.2 or newer in production and encryption at rest. |
| NFR-019 | Throttle after five failed account sign-ins in 15 minutes. |
| NFR-020 | No raw personal identifiers or credentials in 200 sampled log events. |
| NFR-021 | Protected audit copies reach retention-locked storage within five minutes. |
| NFR-022 | No unresolved high or critical security finding at production launch. |
| NFR-023 | Exact decimal arithmetic across API, database and statement exports. |
| NFR-024 | No unexplained minor-unit difference between active dues and schedule totals. |
| NFR-025 | English and Khmer translation coverage for all interface keys. |
| NFR-026 | No clipped Khmer marks at 200 percent zoom or on the pilot receipt printer. |
| NFR-027 | Complete repayment using keyboard navigation and visible focus. |
| NFR-028 | Primary controls at least 44 by 44 CSS pixels on mobile. |
| NFR-029 | Support two latest stable versions of Chrome, Edge and Safari at release freeze. |
| NFR-030 | Trace identifier on every request and linked worker action. |
| NFR-031 | Alert operations on pending payment jobs older than two minutes. |
| NFR-032 | Readiness checks database, migration level, Redis and worker heartbeat. |
| NFR-033 | Expose liveness independently of gateway availability. |
| NFR-034 | Rehearse each schema migration and recovery path on synthetic tenant data. |
| NFR-035 | Disable electronic confirmation when authoritative database state is unavailable. |

Use next-intl with en and km and Noto Sans Khmer. Render all monetary labels with currency and preserve Khmer names across CSV, Excel, screen and paper. Index dates by local business date and retain original UTC events.

## 10. Data dictionary

Use UUID primary keys, tenant_id, branch_id for branch-owned records, UTC created_at and version for editable rows. Use composite tenant foreign keys and enforce row-level security. Monetary values are NUMERIC(18,4) validated to currency precision. Rate inputs use NUMERIC(18,10). Store dates as DATE and immutable document versions by object key and digest.

### 10.1 ORG, CUS, SKU, PLN

| Core entity | Key attributes | Domain |
| --- | --- | --- |
| branches | code, timezone | Tenant, branch and staff administration |
| members | user_id, branch_id | Tenant, branch and staff administration |
| grants | member_id, role | Tenant, branch and staff administration |
| terminals | branch_id, device_ref | Tenant, branch and staff administration |
| customers | customer_no, name_km | Customer and guarantor records |
| contacts | customer_id, verified_at | Customer and guarantor records |
| documents | customer_id, object_key | Customer and guarantor records |
| guarantors | application_id, person_id | Customer and guarantor records |
| products | sku, name | Products, assets and reservations |
| assets | product_id, serial | Products, assets and reservations |
| price_versions | product_id, amount | Products, assets and reservations |
| asset_holds | asset_id, expires_at | Products, assets and reservations |
| plans | code, currency | Plan design and quotation |
| plan_versions | plan_id, effective_at | Plan design and quotation |
| quotes | version_id, total | Plan design and quotation |
| quote_lines | quote_id, qty | Plan design and quotation |

### 10.2 APP, CTR, SCH, PAY

| Core entity | Key attributes | Domain |
| --- | --- | --- |
| applications | quote_id, status | Applications and decisions |
| evidence | application_id, kind | Applications and decisions |
| reviews | application_id, reviewer_id | Applications and decisions |
| decisions | review_id, outcome | Applications and decisions |
| contracts | application_id, number | Agreements, deposits and delivery |
| signatures | contract_id, digest | Agreements, deposits and delivery |
| deposits | contract_id, payment_id | Agreements, deposits and delivery |
| deliveries | contract_id, asset_id | Agreements, deposits and delivery |
| schedules | contract_id, version | Installment schedule engine |
| dues | schedule_id, due_date | Installment schedule engine |
| components | due_id, kind | Installment schedule engine |
| calendar_days | local_date, policy | Installment schedule engine |
| payments | reference, amount | Cash and Bakong KHQR collection |
| intents | contract_id, expires_at | Cash and Bakong KHQR collection |
| gateway_events | provider, event_id | Cash and Bakong KHQR collection |
| receipts | payment_id, receipt_no | Cash and Bakong KHQR collection |

### 10.3 ALC, ARR, COL, SET

| Core entity | Key attributes | Domain |
| --- | --- | --- |
| allocations | payment_id, component_id | Payment allocation and adjustments |
| credits | contract_id, remaining | Payment allocation and adjustments |
| reversals | payment_id, reason | Payment allocation and adjustments |
| adjustments | contract_id, approval_id | Payment allocation and adjustments |
| arrears | contract_id, days_past_due | Overdue monitoring and charges |
| charge_rules | plan_id, version | Overdue monitoring and charges |
| assessments | due_id, amount | Overdue monitoring and charges |
| waivers | assessment_id, reason | Overdue monitoring and charges |
| cases | contract_id, assignee_id | Collections and respectful communication |
| contacts_log | case_id, outcome | Collections and respectful communication |
| promises | case_id, promised_on | Collections and respectful communication |
| messages | recipient_id, due_at | Collections and respectful communication |
| payoff_quotes | contract_id, as_of | Early payoff and closure |
| rebates | quote_id, amount | Early payoff and closure |
| closures | contract_id, status | Early payoff and closure |
| clearances | closure_id, document_id | Early payoff and closure |

### 10.4 AMD, FIN, WEB, OPS

| Core entity | Key attributes | Domain |
| --- | --- | --- |
| amendments | contract_id, reason | Rescheduling, returns and loss review |
| replacement_dues | amendment_id, amount | Rescheduling, returns and loss review |
| returns | asset_id, condition | Rescheduling, returns and loss review |
| loss_cases | contract_id, decision | Rescheduling, returns and loss review |
| shifts | cashier_id, terminal_id | Cash control and settlement |
| cash_moves | shift_id, amount | Cash control and settlement |
| bank_batches | account_id, batch_no | Cash control and settlement |
| ledger_entries | journal_id, amount | Cash control and settlement |
| portal_links | user_id, customer_id | Customer portal and Telegram |
| bot_links | user_id, chat_ref | Customer portal and Telegram |
| downloads | customer_id, expires_at | Customer portal and Telegram |
| requests | customer_id, type | Customer portal and Telegram |
| report_jobs | requester_id, scope | Reporting, audit and resilience |
| audit_events | actor_id, action | Reporting, audit and resilience |
| outbox | business_key, state | Reporting, audit and resilience |
| recovery_cases | incident_id, owner_id | Reporting, audit and resilience |

### 10.5 Constraints and support records

Add tenants, users, approval_limits, price_snapshots, journal_headers, consent_history, dispute_items, request_keys and statement_imports. On payments retain receiving_account_id, provider_tx, event time, status and currency. On dues retain ordinal, effective date, principal, charge and schedule version. On contract retain quote digest, approved currency and active schedule reference. Index branch and customer, open due date, contract posting sequence, active case owner and pending outbox time.

```sql
CREATE UNIQUE INDEX one_active_schedule ON schedules (tenant_id,contract_id)
 WHERE status = 'ACTIVE';
CREATE UNIQUE INDEX one_provider_transfer ON payments
 (tenant_id,receiving_account_id,provider_tx) WHERE provider_tx IS NOT NULL;
CREATE UNIQUE INDEX one_original_receipt ON receipts (tenant_id,payment_id);
CREATE UNIQUE INDEX one_due ON dues (tenant_id,schedule_id,ordinal);
CREATE UNIQUE INDEX one_gateway_event ON gateway_events (provider,event_id);
```

Namespace provider event IDs by receiving account when the provider guarantees only account-level uniqueness. Never infer transfer uniqueness solely from amount and time. Place a unique index on active asset reservations by asset and on charge assessments by rule, due and charge period.

## 11. Entity relationships

```mermaid
erDiagram
 customers ||--o{ applications : links
 applications ||--o{ decisions : links
 applications ||--o{ guarantors : links
 applications ||--o{ contracts : links
 contracts ||--o{ signatures : links
 contracts ||--o{ deliveries : links
 assets ||--o{ deliveries : links
 products ||--o{ assets : links
```

```mermaid
erDiagram
 contracts ||--o{ schedules : links
 schedules ||--o{ dues : links
 dues ||--o{ components : links
 components ||--o{ allocations : links
 payments ||--o{ allocations : links
 payments ||--o{ receipts : links
 contracts ||--o{ intents : links
 contracts ||--o{ payments : links
```

```mermaid
erDiagram
 contracts ||--o{ cases : links
 cases ||--o{ contacts_log : links
 cases ||--o{ promises : links
 contracts ||--o{ amendments : links
 amendments ||--o{ replacement_dues : links
 contracts ||--o{ payoff_quotes : links
 payoff_quotes ||--o{ rebates : links
 contracts ||--o{ closures : links
```

```mermaid
erDiagram
 branches ||--o{ terminals : links
 terminals ||--o{ shifts : links
 shifts ||--o{ cash_moves : links
 shifts ||--o{ payments : links
 payments ||--o{ reversals : links
 payments ||--o{ ledger_entries : links
```

Diagrams show the main navigation paths. An approved application has at most one executed original contract. A payment has one original receipt. Reprints are events. Electronic payments need no cash shift. A contract can have historical schedules but only one current version.

## 12. Architecture

| Path | Responsibility |
| --- | --- |
| /docs | SRS.md, policy decisions, Mermaid diagrams, OpenAPI snapshot and release evidence. |
| /backend | Python, FastAPI, SQLAlchemy 2, Pydantic v2, Alembic migrations and ARQ workers. |
| /frontend-admin | Next.js App Router, TypeScript, shadcn/ui and Tailwind CSS for owner, reviewer, sales, cashier, collector and finance screens. |
| /frontend-web | Next.js mobile account portal, Telegram Mini App, private statements and KHQR checkout. |

Run TLS proxy, both clients, API, worker, PostgreSQL, Redis and MinIO in Docker Compose. Support managed cloud and single-operator on-premises deployment. Keep Redis for throttling, non-sensitive cache and queue transport. PostgreSQL owns signed terms, outstanding amounts and decisions. Isolate private S3-compatible buckets by tenant and purpose. Execute Alembic before admitting writes.

Within one transaction lock the contract first, then active schedule, dues by date and ID, then payment. Verify the ledger watermark before allocating. Update remaining balances, append journal and audit records and create the receipt and outbox job together. A confirmed transfer remains discoverable by reference if the client disconnects. Workers claim due rows under leases and revalidate the business key before a retry.

```mermaid
sequenceDiagram
 participant C as Customer
 participant A as API
 participant G as Gateway
 participant D as Database
 C->>A: Select repayment
 A->>G: Create KHQR reference
 A-->>C: Show payee, amount and expiry
 G->>A: Verified callback
 A->>D: Lock contract and find transfer
 alt First matched payment
 D->>D: Allocate, journal and issue receipt
 A-->>C: Posted and remaining balance
 else Already recorded
 A-->>G: Acknowledge original outcome
 else Amount or payee mismatch
 D->>D: Hold for review
 end
```

## 13. Operational workflows

| Flow | Expected sequence | Recovery |
| --- | --- | --- |
| WF-01 | Verify customer → quote → application → independent review → sign → deposit → deliver → activate. | Stop on changed terms, disputed asset or unconfirmed funds. |
| WF-02 | Resolve plan → generate dates → validate totals → disclose → sign snapshot. | Regenerate and review expired quotes. |
| WF-03 | Open drawer → select due → verify tender → allocate → receipt. | Return change and exclude it from collected revenue. |
| WF-04 | Issue KHQR → confirm provider → post once → notify. | Reconcile ambiguous bank responses before another payment. |
| WF-05 | Post partial receipt → retain due residual → continue aging. | Do not restart aging after partial payment. |
| WF-06 | Age open balance → check consent → alert → record response. | Stop on dispute, payment or expired contact permission. |
| WF-07 | Receive hardship request → compare schedules → approve → accept → replace. | Keep old schedule active until replacement commits. |
| WF-08 | Quote payoff → verify snapshot → collect → reconcile → issue clearance. | Recalculate after intervening activity. |
| WF-09 | Identify error → request reversal → approve → compensate allocations → re-age. | Never delete the original receipt. |
| WF-10 | Inspect returned asset → approve valuation → adjust agreement → reconcile residual. | No automatic debt cancellation. |
| WF-11 | Close drawer → count → compare → review variance → sign period. | Document unresolved items before cutoff. |
| WF-12 | Restore data → reconcile provider → validate principal → enable writes. | Hold unresolved cases separately. |

```mermaid
sequenceDiagram
 participant C as Customer
 participant R as Reviewer
 participant A as API
 participant D as Ledger
 C->>R: Request alternative schedule
 R->>A: Snapshot current obligations
 A-->>C: Compare original and revised terms
 C->>A: Accept exact revision
 A->>D: Lock and check watermark
 alt No intervening payment
 D->>D: Replace open rows and preserve history
 A-->>C: Updated plan
 else New transaction
 A-->>R: Refresh and obtain new acceptance
 end
```

## 14. Screen inventory

Show branch, operator, connectivity, currency and document version in staff workspaces. Queue screens support search and date filters. Detail views show the selected record. Review views disclose deltas and approval reasons. Use /me/contracts, /me/dues, /me/payments and /me/requests as the private customer navigation shell.

| Screen | Route | Focus |
| --- | --- | --- |
| UI-ORG-01 | /org/list | Tenant, branch and staff administration • Onboarding |
| UI-ORG-02 | /org/detail/{id} | Tenant, branch and staff administration • Operator scope |
| UI-ORG-03 | /org/review | Tenant, branch and staff administration • Branch suspension |
| UI-CUS-01 | /cus/list | Customer and guarantor records • Registration |
| UI-CUS-02 | /cus/detail/{id} | Customer and guarantor records • Identity evidence |
| UI-CUS-03 | /cus/review | Customer and guarantor records • Profile changes |
| UI-SKU-01 | /sku/list | Products, assets and reservations • Catalogue |
| UI-SKU-02 | /sku/detail/{id} | Products, assets and reservations • Inventory check |
| UI-SKU-03 | /sku/review | Products, assets and reservations • Substitution |
| UI-PLN-01 | /pln/list | Plan design and quotation • Plan lifecycle |
| UI-PLN-02 | /pln/detail/{id} | Plan design and quotation • Tenor |
| UI-PLN-03 | /pln/review | Plan design and quotation • Quote lifetime |
| UI-APP-01 | /app/list | Applications and decisions • Submission |
| UI-APP-02 | /app/detail/{id} | Applications and decisions • Manual review |
| UI-APP-03 | /app/review | Applications and decisions • Revision binding |
| UI-CTR-01 | /ctr/list | Agreements, deposits and delivery • Contract issue |
| UI-CTR-02 | /ctr/detail/{id} | Agreements, deposits and delivery • Deposit receipt |
| UI-CTR-03 | /ctr/review | Agreements, deposits and delivery • Pre-delivery cancellation |
| UI-SCH-01 | /sch/list | Installment schedule engine • Principal |
| UI-SCH-02 | /sch/detail/{id} | Installment schedule engine • Reducing balance |
| UI-SCH-03 | /sch/review | Installment schedule engine • Integrity |
| UI-PAY-01 | /pay/list | Cash and Bakong KHQR collection • Cash posting |
| UI-PAY-02 | /pay/detail/{id} | Cash and Bakong KHQR collection • Payment matching |
| UI-PAY-03 | /pay/review | Cash and Bakong KHQR collection • Receipt issuance |
| UI-ALC-01 | /alc/list | Payment allocation and adjustments • Waterfall |
| UI-ALC-02 | /alc/detail/{id} | Payment allocation and adjustments • Unapplied funds |
| UI-ALC-03 | /alc/review | Payment allocation and adjustments • Credit refund |
| UI-ARR-01 | /arr/list | Overdue monitoring and charges • Overdue detection |
| UI-ARR-02 | /arr/detail/{id} | Overdue monitoring and charges • Fee controls |
| UI-ARR-03 | /arr/review | Overdue monitoring and charges • Recalculation |
| UI-COL-01 | /col/list | Collections and respectful communication • Work queue |
| UI-COL-02 | /col/detail/{id} | Collections and respectful communication • Privacy |
| UI-COL-03 | /col/review | Collections and respectful communication • Hardship requests |
| UI-SET-01 | /set/list | Early payoff and closure • Payoff preview |
| UI-SET-02 | /set/detail/{id} | Early payoff and closure • Payoff settlement |
| UI-SET-03 | /set/review | Early payoff and closure • Release tracking |
| UI-AMD-01 | /amd/list | Rescheduling, returns and loss review • Reschedule request |
| UI-AMD-02 | /amd/detail/{id} | Rescheduling, returns and loss review • Consent |
| UI-AMD-03 | /amd/review | Rescheduling, returns and loss review • Settlement adjustment |
| UI-FIN-01 | /fin/list | Cash control and settlement • Opening drawer |
| UI-FIN-02 | /fin/detail/{id} | Cash control and settlement • Discrepancy |
| UI-FIN-03 | /fin/review | Cash control and settlement • Period close |
| UI-WEB-01 | /web/list | Customer portal and Telegram • Activation |
| UI-WEB-02 | /web/detail/{id} | Customer portal and Telegram • Self-service payment |
| UI-WEB-03 | /web/review | Customer portal and Telegram • Preferences |
| UI-OPS-01 | /ops/list | Reporting, audit and resilience • Portfolio reporting |
| UI-OPS-02 | /ops/detail/{id} | Reporting, audit and resilience • Audit trail |
| UI-OPS-03 | /ops/review | Reporting, audit and resilience • Recovery |

### 14.1 Cashier example

| Panel | Example content | Allowed action |
| --- | --- | --- |
| Header | PP01 • Contract IMS-2027-00001 • USD | Verify the customer and reference. |
| Due row | 106.00 due, 60.00 paid and 46.00 remaining | Accept at most the intended amount. |
| Allocation preview | 40.00 principal and 6.00 term charge for this row | Inspect breakdown before posting. |
| Result | This row settled, seven later rows remain | Print receipt and view next due date. |

## 15. API contracts

All routes use /api/v1. Each resource row describes GET collection, GET /{id}, GET /{id}/history and POST /{id}/{action}. Use the action in column three. Context fields identify record attributes and do not authorize client editing of server-calculated data. Internal ledger operations are service-only. List pages accept a cursor and limit 1–100. Use UUIDs, RFC 3339 instants and decimal strings.

### 15.1 Resource commands

| Key | Collection | Action | Context |
| --- | --- | --- | --- |
| API-ORG-01 | /branches | activate | code, timezone |
| API-ORG-02 | /members | assign | user_id, branch_id |
| API-ORG-03 | /grants | revoke | member_id, role |
| API-ORG-04 | /terminals | pair | branch_id, device_ref |
| API-CUS-01 | /customers | verify | customer_no, name_km |
| API-CUS-02 | /contacts | confirm | customer_id, verified_at |
| API-CUS-03 | /documents | review | customer_id, object_key |
| API-CUS-04 | /guarantors | link | application_id, person_id |
| API-SKU-01 | /products | publish | sku, name |
| API-SKU-02 | /assets | reserve | product_id, serial |
| API-SKU-03 | /price-versions | approve | product_id, amount |
| API-SKU-04 | /asset-holds | release | asset_id, expires_at |
| API-PLN-01 | /plans | publish | code, currency |
| API-PLN-02 | /plan-versions | approve | plan_id, effective_at |
| API-PLN-03 | /quotes | price | version_id, total |
| API-PLN-04 | /quote-lines | validate | quote_id, qty |

### 15.2 Resource commands

| Key | Collection | Action | Context |
| --- | --- | --- | --- |
| API-APP-01 | /applications | submit | quote_id, status |
| API-APP-02 | /evidence | verify | application_id, kind |
| API-APP-03 | /reviews | assign | application_id, reviewer_id |
| API-APP-04 | /decisions | decide | review_id, outcome |
| API-CTR-01 | /contracts | issue | application_id, number |
| API-CTR-02 | /signatures | accept | contract_id, digest |
| API-CTR-03 | /deposits | apply | contract_id, payment_id |
| API-CTR-04 | /deliveries | confirm | contract_id, asset_id |
| API-SCH-01 | /schedules | activate | contract_id, version |
| API-SCH-02 | /dues | inspect | schedule_id, due_date |
| API-SCH-03 | /components | allocate | due_id, kind |
| API-SCH-04 | /calendar-days | publish | local_date, policy |
| API-PAY-01 | /payments | post | reference, amount |
| API-PAY-02 | /intents | refresh | contract_id, expires_at |
| API-PAY-03 | /gateway-events | reconcile | provider, event_id |
| API-PAY-04 | /receipts | reprint | payment_id, receipt_no |

### 15.3 Resource commands

| Key | Collection | Action | Context |
| --- | --- | --- | --- |
| API-ALC-01 | /allocations | reverse | payment_id, component_id |
| API-ALC-02 | /credits | apply | contract_id, remaining |
| API-ALC-03 | /reversals | approve | payment_id, reason |
| API-ALC-04 | /adjustments | authorize | contract_id, approval_id |
| API-ARR-01 | /arrears | recompute | contract_id, days_past_due |
| API-ARR-02 | /charge-rules | publish | plan_id, version |
| API-ARR-03 | /assessments | assess | due_id, amount |
| API-ARR-04 | /waivers | approve | assessment_id, reason |
| API-COL-01 | /cases | assign | contract_id, assignee_id |
| API-COL-02 | /contacts-log | record | case_id, outcome |
| API-COL-03 | /promises | complete | case_id, promised_on |
| API-COL-04 | /messages | suppress | recipient_id, due_at |
| API-SET-01 | /payoff-quotes | settle | contract_id, as_of |
| API-SET-02 | /rebates | approve | quote_id, amount |
| API-SET-03 | /closures | confirm | contract_id, status |
| API-SET-04 | /clearances | issue | closure_id, document_id |

### 15.4 Resource commands

| Key | Collection | Action | Context |
| --- | --- | --- | --- |
| API-AMD-01 | /amendments | approve | contract_id, reason |
| API-AMD-02 | /replacement-dues | activate | amendment_id, amount |
| API-AMD-03 | /returns | value | asset_id, condition |
| API-AMD-04 | /loss-cases | record | contract_id, decision |
| API-FIN-01 | /shifts | close | cashier_id, terminal_id |
| API-FIN-02 | /cash-moves | confirm | shift_id, amount |
| API-FIN-03 | /bank-batches | reconcile | account_id, batch_no |
| API-FIN-04 | /ledger-entries | post | journal_id, amount |
| API-WEB-01 | /portal-links | verify | user_id, customer_id |
| API-WEB-02 | /bot-links | unlink | user_id, chat_ref |
| API-WEB-03 | /downloads | issue | customer_id, expires_at |
| API-WEB-04 | /requests | resolve | customer_id, type |
| API-OPS-01 | /report-jobs | generate | requester_id, scope |
| API-OPS-02 | /audit-events | inspect | actor_id, action |
| API-OPS-03 | /outbox | replay | business_key, state |
| API-OPS-04 | /recovery-cases | assign | incident_id, owner_id |

### 15.5 Business entry points

| Method | Path | Role | Result |
| --- | --- | --- | --- |
| POST | /sessions | Staff or customer | Authenticated session |
| POST | /customers | Sales | Profile and duplicate indicators |
| POST | /quotes | Sales | Server-calculated quote |
| POST | /applications | Sales | Submitted request |
| POST | /contracts | Manager | Draft agreement from approval |
| POST | /contracts/{id}/cash | Cashier | Allocation and change |
| POST | /contracts/{id}/khqr | Payer or cashier | Current dynamic reference |
| POST | /callbacks/payments | Gateway | Durable confirmation |
| POST | /contracts/{id}/payoff | Customer or finance | As-of projection |
| POST | /contracts/{id}/amendments | Reviewer | Proposed terms |
| POST | /callbacks/telegram | Bot | Authenticated update |
| GET | /health/ready | Internal | Dependency checks |

Example cash payment for the first USD 106 row. Submit the contract ID in the path and a unique Idempotency-Key header. The two objects below show request and response.

```json
{
  "currency": "USD",
  "tendered": "60.00",
  "intended_amount": "60.00",
  "schedule_version": 1
}
```

```json
{
  "status": "POSTED",
  "principal_applied": "60.00",
  "charge_applied": "0.00",
  "row_remaining": "46.00",
  "principal_remaining": "740.00",
  "scheduled_remaining": "788.00"
}
```

Store key, principal, target, operation and body digest for at least 24 hours. Return the prior authorized response for exact replay. Reject changed content. Enforce transfer uniqueness after key expiry. Use 201 on creation, 202 for background work and 200 for read and replay.

## 16. Access matrix

| Role | Grant | Boundary |
| --- | --- | --- |
| Platform administrator | Tenant lifecycle and technical recovery | No standing customer document access |
| Owner | Product settings and authorized reports | No self-approval |
| Sales officer | Customer and application drafts | No final credit decisions |
| Inventory officer | Reservation and handover evidence | No alteration of finance terms |
| Credit reviewer | Review and amendment proposals | Cannot approve own requests |
| Branch manager | Contract issue and delivery authorization | No unverified payment override |
| Cashier | Assigned drawer and receipts | No charge policy changes |
| Collector | Assigned contacts and promises | No payment reversal or debt rewrite |
| Finance manager | Plan review, approvals and payoff rules | No independent approval of own proposal |
| Accountant | Reconcile transfers, adjustments and statements | No source deletion |
| Customer | Own agreements, requests and receipts | No other customer records |

Use PostgreSQL row-level security with transaction-local tenant context from validated membership. Deny absent tenant scope. Recheck active resource grants on job execution, export retrieval and signed document access. Keep platform maintenance separate from finance approval authority.

## 17. Validation

Recompute every financial value on the backend. Reject unknown fields, negative pricing components, an unsupported currency, a deposit above cash price, a nonpositive term count or an impossible calendar anchor. A zero principal sale uses the ordinary sale path. Changing a signed financial term requires an amendment. Require version preconditions on updates and reject stale schedules.

## 18. Error and recovery contracts

| HTTP | Condition | Expected response |
| --- | --- | --- |
| 401 | Expired session | Authenticate and recover the original reference. |
| 403 | Role denied | Suppress controlled action and record the denial. |
| 404 | Foreign or absent resource | Return the same generic response. |
| 409 | Payment pending or duplicate asset | Reload the authoritative state. |
| 412 | Version mismatch | Compare revisions before repeating acceptance. |
| 422 | Invalid amount or schedule | Show the exact field and correction. |
| 429 | Excessive requests | Honor Retry-After and preserve the original key. |
| 503 | Unavailable provider or ledger | Show unknown status and reconcile before retry. |

## 19. Information security

Apply least privilege, secure session rotation, origin checks and CSRF controls. Store financial evidence in private object storage with quarantine and validation. Encrypt sensitive identifiers separately and use a protected matching index. Mask customer identifiers in search, support and reporting. Avoid disclosing any record to a guarantor outside a verified contractual grant.

Audit protected reads, changed grants, terms, signing, overrides, receipts, reminders, payouts and exports. Preserve actor, branch, reason, result, request ID and redacted revision references. Use a separate immutable audit destination. On suspected disclosure disable affected access, preserve evidence and initiate authorized incident response.

## 20. Reports and management metrics

| Report | Measure | Grouping |
| --- | --- | --- |
| RPT-01 Application funnel | Submitted, pending and decided applications | Branch and submission month |
| RPT-02 Originations | Principal on delivered agreements | Plan and currency |
| RPT-03 Deposit journal | Confirmed customer deposits and disposition | Contract and cashier |
| RPT-04 Due calendar | Open components by effective date | Daily and weekly |
| RPT-05 Aging | Overdue scheduled amount and oldest DPD | Bucket and branch |
| RPT-06 Portfolio at risk | Whole outstanding principal on agreements over threshold divided by active outstanding principal | Currency and cutoff |
| RPT-07 Receipts | Net posted cash and electronic collections | Method and desk |
| RPT-08 Allocation | Principal, charges and remaining credit | Contract and payment |
| RPT-09 Commitments | Promised amount versus actual settlement | Case owner and date |
| RPT-10 Exceptions | Unmatched transfers and unknown outcomes | Provider and age |
| RPT-11 Adjustments | Waived, reversed and credited amounts | Reason and approver |
| RPT-12 Payoffs | Settlements and approved rebates | Plan and period |
| RPT-13 Amendments | Prior and replacement principal totals | Version and branch |
| RPT-14 Bank deposits | Expected versus actual and variance | Account and currency |
| RPT-15 Drawer | Float, receipts, safe transfers and count | Shift and cashier |
| RPT-16 Audit | Protected events by purpose and actor | Authorized scope only |

Show cutoff, timezone, currency, date basis and applied filters. Separate overdue amount from whole contract exposure. For a 30-day threshold, 31 days qualifies and 30 does not. For USD 200 principal at risk against USD 1000 active principal report 20 percent. Display unavailable for a zero denominator. Do not equate cash collections with recognized income.

## 21. External integrations

The bank adapter supports intent creation, final status lookup, settlement evidence and approved refund confirmation. For a gateway with signed callbacks verify HMAC over its specified signed bytes and enforce provider replay controls. An unsigned notification can only trigger authenticated server lookup. Do not accept QR images as settlement evidence. Activate only after institution-specific testing.

For Telegram verify Mini App initData server-side using the documented HMAC procedure and a five-minute freshness limit. Verify the Bot API webhook secret header and deduplicate update IDs. Use only verified private chats and language-specific templates. Never include an open balance or identifier in a public URL. Receipt printers require approved Khmer output tests.

## 22. Acceptance criteria

For each requirement run its acceptance example, denied-role case and duplicate-write case when relevant. Capture initial records, authenticated scope, trace ID, expected result, observed result and database evidence. Reject a release with an unexplained monetary variance, unauthorized disclosure, duplicated payment, invalid delivery or an unapproved schedule replacement.

## 23. Test specification

Each TS row groups two independent checks against the actions in section 7. Reset the corresponding fixture between checks. Add the integrated scenarios below before launch.

| Test | FR pair | Expected results |
| --- | --- | --- |
| TS-001 | FR-001 and FR-002 | Replaying the invitation creates one owner membership. PP01 cannot repeat within one tenant but may exist at another. |
| TS-002 | FR-003 and FR-004 | Changing the beneficiary disables new intents until reviewed. A PP01 cashier receives no SR01 portfolio data. |
| TS-003 | FR-005 and FR-006 | Matching employee identities block approval. A transfer to another desk revokes the previous pairing. |
| TS-004 | FR-007 and FR-008 | A suspended selling branch cannot open a new application. The next request after revocation is denied. |
| TS-005 | FR-009 and FR-010 | A search by either approved spelling returns one customer. An unverified replacement number cannot receive account links. |
| TS-006 | FR-011 and FR-012 | A shared family phone cannot merge two customers. An unreadable file prevents verified status. |
| TS-007 | FR-013 and FR-014 | The cashier view shows only the last four identifier characters. An emergency contact is never automatically designated a guarantor. |
| TS-008 | FR-015 and FR-016 | A corrected identifier invalidates pending approval but preserves signed documents. A closed contract remains readable without exposing another household. |
| TS-009 | FR-017 and FR-018 | An inactive model cannot enter a new quote. The same serial cannot back two active agreements. |
| TS-010 | FR-019 and FR-020 | USD 1050 less 50 yields a cash basis of 1000. Of five units with two held and one damaged only two remain available. |
| TS-011 | FR-021 and FR-022 | Two simultaneous requests for the last device yield one hold. A cleanup retry never releases a contracted unit. |
| TS-012 | FR-023 and FR-024 | Replacing the device invalidates the prior approval digest. The invoice and handover show the same device identifier. |
| TS-013 | FR-025 and FR-026 | A draft revision cannot replace an active approved version. KHR 1000.50 fails and USD 10.25 passes. |
| TS-014 | FR-027 and FR-028 | At a 20 percent minimum on 1000 a deposit of 150 is short by 50. A 13-month request against a 3, 6 or 12 month plan fails. |
| TS-015 | FR-029 and FR-030 | A total-term percentage cannot be interpreted as a monthly rate. The sum of all scheduled amounts plus deposit equals disclosed total. |
| TS-016 | FR-031 and FR-032 | An expired quote cannot become a signed contract. The lowest installment is not labeled cheapest unless its total also qualifies. |
| TS-017 | FR-033 and FR-034 | Missing evidence returns a precise task list without submission. Income 500 less commitments 150 and proposed 100 leaves 250 before other expenses. |
| TS-018 | FR-035 and FR-036 | Existing 300 plus proposed 800 shows 1100 in one currency. A missing field produces a review task rather than automatic rejection. |
| TS-019 | FR-037 and FR-038 | At a limit of 1000 a request for 1001 needs a higher authority. The portal never exposes internal case notes. |
| TS-020 | FR-039 and FR-040 | Changing six periods to twelve requires renewed approval. An appeal creates a linked decision without editing the original. |
| TS-021 | FR-041 and FR-042 | Two simultaneous issue attempts return one reference. A required blank field blocks signing. |
| TS-022 | FR-043 and FR-044 | Changing the rendered amount invalidates acceptance. A USD 200 deposit against 1000 leaves financed principal 800. |
| TS-023 | FR-045 and FR-046 | A pending KHQR never authorizes handover. Replaying delivery creates no second receivable or stock issue. |
| TS-024 | FR-047 and FR-048 | A cancelled agreement with paid deposit cannot close without documented disposition. A different customer cannot retrieve any of the files. |
| TS-025 | FR-049 and FR-050 | 1000 less 200 yields 800 without adding the deposit to future dues. USD 100 across three dates gives 33.33, 33.33 and 33.34. |
| TS-026 | FR-051 and FR-052 | 800 at an illustrative total-term 6 percent yields 48 and eight dues of 106. Opening 800 at a sample monthly 1 percent gives first charge 8. |
| TS-027 | FR-053 and FR-054 | 31 January 2027 continues on 28 February then 31 March. A moved due date shows both dates and uses the effective date for arrears. |
| TS-028 | FR-055 and FR-056 | A one-cent unexplained difference prevents activation. A revised schedule preserves every prior payment and original due reference. |
| TS-029 | FR-057 and FR-058 | Tendering 110 against 106 produces change 4 and increases cash by 106. Two refreshes return one active reference. |
| TS-030 | FR-059 and FR-060 | An altered signed amount produces no allocation. A KHR confirmation cannot credit a USD intent. |
| TS-031 | FR-061 and FR-062 | One hundred callbacks and one status poll yield one posted transfer. A second real payment enters review instead of producing negative dues. |
| TS-032 | FR-063 and FR-064 | A printer retry produces a COPY with the same number. A screenshot never marks the contract paid. |
| TS-033 | FR-065 and FR-066 | Under principal-first pilot terms a 60 payment on 100 principal plus 6 charge leaves 46. Paying the remaining 46 closes the row exactly. |
| TS-034 | FR-067 and FR-068 | A payment of 150 against two due rows of 106 leaves 62 on the second. A payment of 120 against one payable 106 creates credit 14. |
| TS-035 | FR-069 and FR-070 | Allocating 106 to next month does not silently recalculate the agreement. Reversing a posted 60 restores the original 106 due once. |
| TS-036 | FR-071 and FR-072 | Two concurrent refunds against credit 14 cannot total more than 14. 120 received equals 106 applied plus 14 unapplied. |
| TS-037 | FR-073 and FR-074 | An unpaid 10 January due is one day past due on 11 January. At 31 days it moves from 1–30 to 31–60 without counting the contract twice. |
| TS-038 | FR-075 and FR-076 | A three-day grace covers days one to three without a fee. An unconfigured branch generates zero penalty entries. |
| TS-039 | FR-077 and FR-078 | Running the same job twice produces one assessment and no fee on fee. Waiving a charge does not alter principal or historical due dates. |
| TS-040 | FR-079 and FR-080 | Settling the oldest row moves aging to the next unpaid row. A frozen component accrues no automatic charge during pause. |
| TS-041 | FR-081 and FR-082 | A collector cannot open another branch’s restricted cases. A newly activated agreement skips already elapsed reminders. |
| TS-042 | FR-083 and FR-084 | Two scheduled jobs for one recipient respect the one-per-day pilot rule. A Telegram lock screen shows a generic private account notice. |
| TS-043 | FR-085 and FR-086 | An unfulfilled promise creates review work without moving the original due date. A queued message is cancelled before sending when a dispute opens. |
| TS-044 | FR-087 and FR-088 | A proposed accommodation does not edit existing dues until approved. A settled account receives no next-day overdue reminder. |
| TS-045 | FR-089 and FR-090 | A quote displays every component contributing to its total. An 848 future obligation with 48 fully rebated leaves 800 before other adjustments. |
| TS-046 | FR-091 and FR-092 | An intervening payment invalidates the old quote. A short payment of one cent leaves the agreement open. |
| TS-047 | FR-093 and FR-094 | An unused 14 credit requires disposition before clearance. A reprint retains its original issue reference. |
| TS-048 | FR-095 and FR-096 | Financial closure does not fabricate a transfer of ownership. An unauthorized user cannot reopen a paid contract. |
| TS-049 | FR-097 and FR-098 | A request alone changes no posted obligation. Principal 800 after 300 principal paid leaves 500 to reschedule. |
| TS-050 | FR-099 and FR-100 | Any added charge appears separately and cannot be silently capitalized. Changing a due date after signing invalidates approval. |
| TS-051 | FR-101 and FR-102 | A simulated failure leaves the original schedule intact. A returned device remains unavailable for resale until reviewed. |
| TS-052 | FR-103 and FR-104 | A 200 approved credit against 500 eligible principal leaves 300. Writing off 300 for reporting never issues a paid certificate. |
| TS-053 | FR-105 and FR-106 | Another user cannot open an already assigned cash drawer. A safe transfer decreases drawer balance without affecting customer debt. |
| TS-054 | FR-107 and FR-108 | Opening 50 plus net receipts 106 less a drop of 40 yields 116 expected. A count of 115 against 116 produces minus 1. |
| TS-055 | FR-109 and FR-110 | Gross 106 less 1 fee expects 105 and a 104 deposit flags a shortage of 1. A journal out of balance by 0.01 cannot post. |
| TS-056 | FR-111 and FR-112 | Yesterday’s signed closing report remains reproducible. Opening 1000 plus 800 new less 300 principal collected leaves 1500. |
| TS-057 | FR-113 and FR-114 | A contract number alone cannot activate an account. An amount due today cannot be mistaken for a full settlement quote. |
| TS-058 | FR-115 and FR-116 | A partially paid row displays both amount received and remaining. Changing the client-side contract ID cannot open another customer’s intent. |
| TS-059 | FR-117 and FR-118 | A copied link fails in a different household’s session. Modified launch parameters cannot create a portal session. |
| TS-060 | FR-119 and FR-120 | Unlinking before job execution prevents Telegram delivery. A customer cannot directly edit the posted ledger. |
| TS-061 | FR-121 and FR-122 | Draft applications contribute zero outstanding principal. A promise without verified payment contributes zero collected cash. |
| TS-062 | FR-123 and FR-124 | A revoked requester cannot fetch an earlier export. Direct editing of a recorded approval is denied. |
| TS-063 | FR-125 and FR-126 | An offline draft cannot produce a receipt or activate an agreement. A repeated branch and paper number cannot credit an account twice. |
| TS-064 | FR-127 and FR-128 | A missing bank payment remains flagged until investigated. An unresolved customer credit prevents final closure. |

### 23.1 Integrated acceptance gates

| ID | Given and when | Then |
| --- | --- | --- |
| AT-01 | Use the USD 1000 fixture and run both example schedules. | Each sums to exactly 800 principal and zero remaining principal. |
| AT-02 | Apply payments of 60 and 46 to the first 106 obligation. | First row closes, principal falls to 700 and seven rows remain. |
| AT-03 | Deliver the same payment by signed callback and simultaneous status polling. | One allocation, one receipt and one journal source. |
| AT-04 | Pay after the proposed amendment was calculated but before it is signed. | Regenerate the proposal and obtain new acceptance. |
| AT-05 | Submit a valid agreement ID from tenant B while logged into A. | No record, attachment, export or balance is exposed. |
| AT-06 | Pay before a queued reminder dispatches. | The worker rechecks the balance and suppresses the stale notice. |
| AT-07 | Replay a refund approval after an ambiguous provider timeout. | No second refund until the original outcome is verified. |
| AT-08 | Restore the database after a provider transfer was confirmed externally. | Find and reconcile the transfer before allowing a second collection. |

## 24. Delivery roadmap

Phase 1 covers a private two-branch simulation, product and plan approval, contracts, deposit, delivery, zero-charge schedule, cash and KHQR sandbox, manual reviews, arrears and reconciliation. Enable live operation only after the approval register and critical tests pass.

Phase 2 introduces approved charge-bearing plans, amendments, automated notices, portal self-service and expanded financial reports. Keep fee automation disabled until reviewed. Phase 3 evaluates external accounting connectors and additional providers with separate data-sharing approval. Staff-assisted statements and dispute access remain available in every phase.

## 25. Risk management

| Risk | Owner | Response |
| --- | --- | --- |
| Unsupported financing arrangement | Owner | Disable the plan until reviewed against the actual merchant arrangement. |
| Schedule error | Finance lead | Freeze affected issuance and independently regenerate test totals. |
| Duplicate transfer | Accountant | Keep unmatched money separate and reconcile external references. |
| Customer disclosure | Security lead | Withdraw access and preserve audit evidence. |
| Excessive contact | Collections lead | Suspend messages and investigate the delivery history. |
| Unauthorized amendment | Reviewer | Preserve the signed version and require independent acceptance. |
| Recovery gap | Operations | Disable affected writes until bank and ledger totals agree. |

## 26. Appendices

### A. Environment

Start PostgreSQL, Redis and MinIO, migrate, verify backups, start API and worker, then activate the portals. Keep credentials outside source control.

### B. References

ISO/IEC/IEEE 29148:2018 and IEEE 830-1998 guide the structure. Regulatory review should use current official materials from https://www.nbc.gov.kh/ and the relevant Cambodian consumer protection authorities. Technical references include https://bakong.nbc.gov.kh/ and https://core.telegram.org/bots/webapps. No example establishes a permissible charge.

### C. Contract states

Approval authorizes documentation. Activation requires delivery. Overdue is a derived payment condition and does not replace the current agreement version. A write-off is an accounting event.

```mermaid
stateDiagram-v2
 Draft --> Submitted
 Submitted --> Approved
 Submitted --> Rejected
 Approved --> Signed
 Signed --> Active: Delivery and deposit
 Signed --> Cancelled
 Active --> Amended
 Amended --> Active
 Active --> Settled
 Settled --> Closed
```

### D. Allocation example

On a principal-first USD 106 row, the first 60 reduces principal. The next 46 allocates 40 to principal and 6 to the term charge. Current row remaining is zero.

### E. Early settlement example

After three complete 106 payments, principal remaining is 500 and future scheduled payments total 530. With a separately approved full waiver of 30 unearned charges and no other balance the payoff is 500.

### F. Posting illustration

For the 106 installment, debit cash 106 and credit principal receivable 100 and charge receivable 6 when both are already recognized. Do not recognize charge income a second time. Controller approval determines the actual chart and timing.

### G. Numbering

Use PP01-CTR-2027-000001 and PP01-RCT-2027-000001. Allocate sequentially at issue and never recycle cancelled or voided numbers.

### H. Currency fixture

Independent KHR cash price 4000000 less deposit 800000 gives principal 3200000. A zero-charge eight-period plan produces eight whole-riel rows of 400000. Do not combine it with the USD fixture.

### I. Synthetic data

Create tenants Lotus Retail and River Retail. Use branches PP01 and SR01, fictional customer C001, one uniquely serialized test phone and a cashier without approval rights.

### J. Configuration

Set DEFAULT_LOCALE=km and APP_TIMEZONE=Asia/Phnom_Penh. Inject database, Redis, object storage, bot, signing and provider credentials through the deployment secret manager.

### K. Templates

Provide a quotation, agreement, guarantor attachment when authorized, repayment calendar, deposit receipt, installment receipt, account statement, amendment comparison and clearance letter. All issued copies preserve their template version.

### L. Data migration

Import branches and customer identities before agreements. Load outstanding principal, charges, unapplied credit and historical allocations separately. Reconcile totals by currency and age bucket. Do not invent payment dates when legacy evidence is absent.

### M. Business decisions

ICT BMC proposes a Cambodian retail installment product, English and Khmer, USD and KHR, monthly or weekly schedules, both SaaS and on-premises deployment. Confirm legal classification, fee limits, taxes, disclosures, signatures, retention, contact hours, allocation priority, refund handling and write-off policy before launch.

### N. Traceability

The following ranges map all 128 functions to 64 paired tests. Integrated tests supplement this coverage.

| Code | Requirements | Scenarios |
| --- | --- | --- |
| ORG | FR-001 to FR-008 | TS-001 to TS-004 |
| CUS | FR-009 to FR-016 | TS-005 to TS-008 |
| SKU | FR-017 to FR-024 | TS-009 to TS-012 |
| PLN | FR-025 to FR-032 | TS-013 to TS-016 |
| APP | FR-033 to FR-040 | TS-017 to TS-020 |
| CTR | FR-041 to FR-048 | TS-021 to TS-024 |
| SCH | FR-049 to FR-056 | TS-025 to TS-028 |
| PAY | FR-057 to FR-064 | TS-029 to TS-032 |
| ALC | FR-065 to FR-072 | TS-033 to TS-036 |
| ARR | FR-073 to FR-080 | TS-037 to TS-040 |
| COL | FR-081 to FR-088 | TS-041 to TS-044 |
| SET | FR-089 to FR-096 | TS-045 to TS-048 |
| AMD | FR-097 to FR-104 | TS-049 to TS-052 |
| FIN | FR-105 to FR-112 | TS-053 to TS-056 |
| WEB | FR-113 to FR-120 | TS-057 to TS-060 |
| OPS | FR-121 to FR-128 | TS-061 to TS-064 |

### O. Release evidence

Archive approvals, configuration, signed template digests, arithmetic comparisons, user acceptance outcomes, provider sandbox results and recovery logs. Status remains draft.

