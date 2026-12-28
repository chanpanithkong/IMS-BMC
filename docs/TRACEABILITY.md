# Traceability - ICTBMC-IMS-SRS-2026-001

Phase 1 of the SRS roadmap (section 24), one company with many branches. `done` = API, screen and passing test. `deferred` = not built, with the reason.
Tests are in `backend/tests`. `test_races` (NFR-006, NFR-007, AT-03) runs only on PostgreSQL.

| Req ID | Prio | Module | Title | API | UI | AC / Tests | Status | Notes |
|---|---|---|---|---|---|---|---|---|
| FR-001 | P2 | ORG | Onboarding | - | - | TS-001 | deferred | One company per installation (decided 2026-12-28): the first administrator is made with `app.set_password`, there is no tenant to activate |
| FR-002 | P1 | ORG | Branch register | /branches, /receiving-accounts, /terminals, /members, /grants, /approval-limits, /policy | /org/list, /users | TS-001: test_ts001_branch_code_is_unique | done |  |
| FR-003 | P1 | ORG | Merchant accounts | /branches, /receiving-accounts, /terminals, /members, /grants, /approval-limits, /policy | /org/list, /users | TS-002: test_ts002_new_beneficiary_stops_khqr_until_reviewed, test_ts002_a_cashier_sees_only_the_own_branch | done |  |
| FR-004 | P1 | ORG | Operator scope | /branches, /receiving-accounts, /terminals, /members, /grants, /approval-limits, /policy | /org/list, /users | TS-002: test_ts002_new_beneficiary_stops_khqr_until_reviewed, test_ts002_a_cashier_sees_only_the_own_branch | done | One role per account, several branches per account with first and last day |
| FR-005 | P1 | ORG | Duty separation | /branches, /receiving-accounts, /terminals, /members, /grants, /approval-limits, /policy | /org/list, /users | TS-003: test_ts003_two_accounts_of_one_person_cannot_approve_each_other, test_ts003_a_device_belongs_to_one_desk | done |  |
| FR-006 | P1 | ORG | Terminal access | /branches, /receiving-accounts, /terminals, /members, /grants, /approval-limits, /policy | /org/list, /users | TS-003: test_ts003_two_accounts_of_one_person_cannot_approve_each_other, test_ts003_a_device_belongs_to_one_desk | done | The device keeps a random key, the server its hash |
| FR-007 | P1 | ORG | Branch suspension | /branches, /receiving-accounts, /terminals, /members, /grants, /approval-limits, /policy | /org/list, /users | TS-004: test_ts004_suspended_branch_still_collects, test_ts004_offboarding_ends_access_and_moves_cases | done |  |
| FR-008 | P1 | ORG | Offboarding | /branches, /receiving-accounts, /terminals, /members, /grants, /approval-limits, /policy | /org/list, /users | TS-004: test_ts004_suspended_branch_still_collects, test_ts004_offboarding_ends_access_and_moves_cases | done |  |
| FR-009 | P1 | CUS | Registration | /customers, /contacts, /documents, /guarantors | /cus/list, /cus/detail, /cus/review | TS-005: test_ts005_both_spellings_and_new_numbers | done |  |
| FR-010 | P1 | CUS | Contact verification | /customers, /contacts, /documents, /guarantors | /cus/list, /cus/detail, /cus/review | TS-005: test_ts005_both_spellings_and_new_numbers | done |  |
| FR-011 | P1 | CUS | Duplicate check | /customers, /contacts, /documents, /guarantors | /cus/list, /cus/detail, /cus/review | TS-006: test_ts006_duplicates_are_flagged_and_never_merged, test_ts006_an_unreadable_file_prevents_verification | done |  |
| FR-012 | P1 | CUS | Identity evidence | /customers, /contacts, /documents, /guarantors | /cus/list, /cus/detail, /cus/review | TS-006: test_ts006_duplicates_are_flagged_and_never_merged, test_ts006_an_unreadable_file_prevents_verification | done |  |
| FR-013 | P1 | CUS | Privacy controls | /customers, /contacts, /documents, /guarantors | /cus/list, /cus/detail, /cus/review | TS-007: test_ts007_masked_identifier_and_recorded_reveal, test_ts007_an_emergency_contact_is_no_guarantor | done | Platform administrators have no access to customer records |
| FR-014 | P1 | CUS | Guarantor linkage | /customers, /contacts, /documents, /guarantors | /cus/list, /cus/detail, /cus/review | TS-007: test_ts007_masked_identifier_and_recorded_reveal, test_ts007_an_emergency_contact_is_no_guarantor | done |  |
| FR-015 | P1 | CUS | Profile changes | /customers, /contacts, /documents, /guarantors | /cus/list, /cus/detail, /cus/review | TS-008: test_ts008_a_corrected_identifier_stops_the_approval_but_not_the_agreement | done |  |
| FR-016 | P1 | CUS | Customer history | /customers, /contacts, /documents, /guarantors | /cus/list, /cus/detail, /cus/review | TS-008: test_ts008_a_corrected_identifier_stops_the_approval_but_not_the_agreement | done |  |
| FR-017 | P1 | SKU | Catalogue | /products, /price-versions, /assets, /asset-holds | /sku/list | TS-009: test_ts009_inactive_products_and_equal_serials | done |  |
| FR-018 | P1 | SKU | Serial tracking | /products, /price-versions, /assets, /asset-holds | /sku/list | TS-009: test_ts009_inactive_products_and_equal_serials | done |  |
| FR-019 | P1 | SKU | Cash price | /products, /price-versions, /assets, /asset-holds | /sku/list | TS-010: test_ts010_price_basis_and_availability | done | One discount per price version |
| FR-020 | P1 | SKU | Inventory check | /products, /price-versions, /assets, /asset-holds | /sku/list | TS-010: test_ts010_price_basis_and_availability | done |  |
| FR-021 | P1 | SKU | Exclusive hold | /products, /price-versions, /assets, /asset-holds | /sku/list | TS-011: test_ts011_one_hold_and_expiry | done |  |
| FR-022 | P1 | SKU | Hold expiry | /products, /price-versions, /assets, /asset-holds | /sku/list | TS-011: test_ts011_one_hold_and_expiry | done | 30 minutes, changed in Organisation > Policy; an approval keeps the unit for its own validity |
| FR-023 | P1 | SKU | Substitution | /products, /price-versions, /assets, /asset-holds | /sku/list | TS-012: test_ts012_substitution_and_the_same_serial | done |  |
| FR-024 | P1 | SKU | Handover evidence | /products, /price-versions, /assets, /asset-holds | /sku/list | TS-012: test_ts012_substitution_and_the_same_serial | done |  |
| FR-025 | P1 | PLN | Plan lifecycle | /plans, /plan-versions, /quotes | /pln/list, /pln/quotes | TS-013: test_ts013_a_draft_does_not_replace_the_active_version | done |  |
| FR-026 | P1 | PLN | Currency | /plans, /plan-versions, /quotes | /pln/list, /pln/quotes | TS-013: test_ts013_a_draft_does_not_replace_the_active_version | done |  |
| FR-027 | P1 | PLN | Down payment | /plans, /plan-versions, /quotes | /pln/list, /pln/quotes | TS-014: test_ts014_deposit_shortfall_and_terms | done |  |
| FR-028 | P1 | PLN | Tenor | /plans, /plan-versions, /quotes | /pln/list, /pln/quotes | TS-014: test_ts014_deposit_shortfall_and_terms | done |  |
| FR-029 | P1 | PLN | Calculation method | /plans, /plan-versions, /quotes | /pln/list, /pln/quotes | TS-015: test_ts015_rate_units_disclosure_and_the_switch | done | Flat and reducing plans are built and tested, but cannot be approved until the policy switch is on with a review reference |
| FR-030 | P1 | PLN | Disclosure | /plans, /plan-versions, /quotes | /pln/list, /pln/quotes | TS-015: test_ts015_rate_units_disclosure_and_the_switch | done |  |
| FR-031 | P1 | PLN | Quote lifetime | /plans, /plan-versions, /quotes | /pln/list, /pln/quotes | TS-016: test_ts016_expiry_and_honest_comparison | done |  |
| FR-032 | P1 | PLN | Comparison | /plans, /plan-versions, /quotes | /pln/list, /pln/quotes | TS-016: test_ts016_expiry_and_honest_comparison | done |  |
| FR-033 | P1 | APP | Submission | /applications | /app/list, /app/detail | TS-017: test_ts017_precise_tasks_and_the_worksheet | done |  |
| FR-034 | P1 | APP | Affordability worksheet | /applications | /app/list, /app/detail | TS-017: test_ts017_precise_tasks_and_the_worksheet | done |  |
| FR-035 | P1 | APP | Exposure | /applications | /app/list, /app/detail | TS-018: test_ts018_exposure_and_review_tasks | done |  |
| FR-036 | P1 | APP | Manual review | /applications | /app/list, /app/detail | TS-018: test_ts018_exposure_and_review_tasks | done |  |
| FR-037 | P1 | APP | Approval authority | /applications | /app/list, /app/detail | TS-019: test_ts019_limits_and_private_notes | done |  |
| FR-038 | P1 | APP | Request changes | /applications | /app/list, /app/detail | TS-019: test_ts019_limits_and_private_notes | done |  |
| FR-039 | P1 | APP | Revision binding | /applications | /app/list, /app/detail | TS-020: test_ts020_changed_terms_and_appeals | done |  |
| FR-040 | P1 | APP | Decision history | /applications | /app/list, /app/detail | TS-020: test_ts020_changed_terms_and_appeals | done |  |
| FR-041 | P1 | CTR | Contract issue | /contracts, /deliveries, /deposits | /ctr/list, /ctr/detail, /ctr/review | TS-021: test_ts021_one_agreement_and_no_blanks | done |  |
| FR-042 | P1 | CTR | Document preview | /contracts, /deliveries, /deposits | /ctr/list, /ctr/detail, /ctr/review | TS-021: test_ts021_one_agreement_and_no_blanks | done | The PDF is marked as a sample until the template is approved in Policy |
| FR-043 | P1 | CTR | Acceptance | /contracts, /deliveries, /deposits | /ctr/list, /ctr/detail, /ctr/review | TS-022: test_ts022_changed_amount_and_deposit | done |  |
| FR-044 | P1 | CTR | Deposit receipt | /contracts, /deliveries, /deposits | /ctr/list, /ctr/detail, /ctr/review | TS-022: test_ts022_changed_amount_and_deposit | done |  |
| FR-045 | P1 | CTR | Activation gate | /contracts, /deliveries, /deposits | /ctr/list, /ctr/detail, /ctr/review | TS-023: test_ts023_no_delivery_on_a_waiting_payment_and_no_double_delivery | done |  |
| FR-046 | P1 | CTR | Delivery | /contracts, /deliveries, /deposits | /ctr/list, /ctr/detail, /ctr/review | TS-023: test_ts023_no_delivery_on_a_waiting_payment_and_no_double_delivery | done |  |
| FR-047 | P1 | CTR | Pre-delivery cancellation | /contracts, /deliveries, /deposits | /ctr/list, /ctr/detail, /ctr/review | TS-024: test_ts024_cancellation_opens_a_deposit_case | done |  |
| FR-048 | P1 | CTR | Customer copy | /contracts, /deliveries, /deposits | /ctr/list, /ctr/detail, /ctr/review | TS-024: test_ts024_cancellation_opens_a_deposit_case | done | Staff print the copy; self-service download comes with the portal (phase 2) |
| FR-049 | P1 | SCH | Principal | /dues, /calendar-days | /sch/list, /ctr/detail | TS-025: test_ts025_zero_charge_puts_the_remainder_on_the_last_row | done |  |
| FR-050 | P1 | SCH | Zero-charge split | /dues, /calendar-days | /sch/list, /ctr/detail | TS-025: test_ts025_zero_charge_puts_the_remainder_on_the_last_row | done |  |
| FR-051 | P1 | SCH | Flat term | /dues, /calendar-days | /sch/list, /ctr/detail | TS-026: test_ts026_flat_fixture_8_2, test_ts026_reducing_fixture_8_3 | done |  |
| FR-052 | P1 | SCH | Reducing balance | /dues, /calendar-days | /sch/list, /ctr/detail | TS-026: test_ts026_flat_fixture_8_2, test_ts026_reducing_fixture_8_3 | done |  |
| FR-053 | P1 | SCH | Date anchoring | /dues, /calendar-days | /sch/list, /ctr/detail | TS-027: test_ts027_dates_do_not_drift_and_holidays_show_both | done |  |
| FR-054 | P1 | SCH | Holiday rules | /dues, /calendar-days | /sch/list, /ctr/detail | TS-027: test_ts027_dates_do_not_drift_and_holidays_show_both | done |  |
| FR-055 | P1 | SCH | Integrity | /dues, /calendar-days | /sch/list, /ctr/detail | TS-028: test_ts028_one_cent_stops_the_schedule | done |  |
| FR-056 | P1 | SCH | Version history | /dues, /calendar-days | /sch/list, /ctr/detail | TS-028: test_ts028_one_cent_stops_the_schedule | done | Rows are frozen and versioned; amendments themselves are phase 2 (AMD) |
| FR-057 | P1 | PAY | Cash posting | /contracts/{id}/cash, /khqr, /intents, /callbacks/payments, /gateway-events, /receipts, /manual-receipts | /pay/desk, /pay/list, /pay/review | TS-029: test_ts029_change_and_one_qr | done |  |
| FR-058 | P1 | PAY | Dynamic KHQR | /contracts/{id}/cash, /khqr, /intents, /callbacks/payments, /gateway-events, /receipts, /manual-receipts | /pay/desk, /pay/list, /pay/review | TS-029: test_ts029_change_and_one_qr | done | Sandbox provider. A real bank needs its own adapter and testing (SRS 21) |
| FR-059 | P1 | PAY | Authentication | /contracts/{id}/cash, /khqr, /intents, /callbacks/payments, /gateway-events, /receipts, /manual-receipts | /pay/desk, /pay/list, /pay/review | TS-030: test_ts030_signature_currency_and_payee | done | HMAC over timestamp and exact bytes, five minutes |
| FR-060 | P1 | PAY | Payment matching | /contracts/{id}/cash, /khqr, /intents, /callbacks/payments, /gateway-events, /receipts, /manual-receipts | /pay/desk, /pay/list, /pay/review | TS-030: test_ts030_signature_currency_and_payee | done |  |
| FR-061 | P1 | PAY | Replay control | /contracts/{id}/cash, /khqr, /intents, /callbacks/payments, /gateway-events, /receipts, /manual-receipts | /pay/desk, /pay/list, /pay/review | TS-031: test_ts031_a_hundred_callbacks_and_a_poll_are_one_payment, test_ts031_late_message_is_not_a_late_transfer | done |  |
| FR-062 | P1 | PAY | Late settlement | /contracts/{id}/cash, /khqr, /intents, /callbacks/payments, /gateway-events, /receipts, /manual-receipts | /pay/desk, /pay/list, /pay/review | TS-031: test_ts031_a_hundred_callbacks_and_a_poll_are_one_payment, test_ts031_late_message_is_not_a_late_transfer | done |  |
| FR-063 | P1 | PAY | Receipt issuance | /contracts/{id}/cash, /khqr, /intents, /callbacks/payments, /gateway-events, /receipts, /manual-receipts | /pay/desk, /pay/list, /pay/review | TS-032: test_ts032_copies_and_unknown_outcomes | done |  |
| FR-064 | P1 | PAY | Recovery | /contracts/{id}/cash, /khqr, /intents, /callbacks/payments, /gateway-events, /receipts, /manual-receipts | /pay/desk, /pay/list, /pay/review | TS-032: test_ts032_copies_and_unknown_outcomes | done |  |
| FR-065 | P1 | ALC | Waterfall | /credits, /refunds, /reversals, /contracts/{id}/allocations | /alc/list, /pay/desk | TS-033: test_ts033_at02_partial_payments_principal_first | done |  |
| FR-066 | P1 | ALC | Partial payments | /credits, /refunds, /reversals, /contracts/{id}/allocations | /alc/list, /pay/desk | TS-033: test_ts033_at02_partial_payments_principal_first | done |  |
| FR-067 | P1 | ALC | Multiple dues | /credits, /refunds, /reversals, /contracts/{id}/allocations | /alc/list, /pay/desk | TS-034: test_ts034_two_rows_and_credit | done |  |
| FR-068 | P1 | ALC | Unapplied funds | /credits, /refunds, /reversals, /contracts/{id}/allocations | /alc/list, /pay/desk | TS-034: test_ts034_two_rows_and_credit | done |  |
| FR-069 | P1 | ALC | Advance payment | /credits, /refunds, /reversals, /contracts/{id}/allocations | /alc/list, /pay/desk | TS-035: test_ts035_advance_and_reversal | done |  |
| FR-070 | P1 | ALC | Payment correction | /credits, /refunds, /reversals, /contracts/{id}/allocations | /alc/list, /pay/desk | TS-035: test_ts035_advance_and_reversal | done |  |
| FR-071 | P1 | ALC | Credit refund | /credits, /refunds, /reversals, /contracts/{id}/allocations | /alc/list, /pay/desk | TS-036: test_ts036_refunds_never_exceed_the_credit | done |  |
| FR-072 | P1 | ALC | Control totals | /credits, /refunds, /reversals, /contracts/{id}/allocations | /alc/list, /pay/desk | TS-036: test_ts036_refunds_never_exceed_the_credit | done |  |
| FR-073 | P1 | ARR | Overdue detection | /arrears | /arr/list | TS-037: test_ts037_to_ts040_overdue, test_ts037_buckets | done |  |
| FR-074 | P1 | ARR | Aging | /arrears | /arr/list | TS-037: test_ts037_to_ts040_overdue, test_ts037_buckets | done | Buckets: current, 1-30, 31-60, 61-90, 90+ |
| FR-075 | P1 | ARR | Grace interval | /arrears | /arr/list | TS-038: test_ts037_to_ts040_overdue | done | Shown as "Grace"; there is no fee |
| FR-076 | P1 | ARR | Fee controls | /arrears | /arr/list | TS-038: test_ts037_to_ts040_overdue | done | No charge rule exists, so no entry can exist |
| FR-077 | P2 | ARR | Assessment | /charge-rules, /assessments, /assessments/run | /arr/list | TS-039: test_ts039_ts040_late_charges_waiver_and_dispute_pause | done | Idempotent non-compounding fee job respecting grace and caps |
| FR-078 | P2 | ARR | Waiver | /waivers, /waivers/{id}/decide | /arr/list | TS-039: test_ts039_ts040_late_charges_waiver_and_dispute_pause | done | Independent approver and mandatory reason |
| FR-079 | P1 | ARR | Recalculation | /arrears | /arr/list | TS-040: test_ts037_to_ts040_overdue | done |  |
| FR-080 | P2 | ARR | Pause | /disputes, /assessments/run | /arr/list, /col/list | TS-040: test_ts039_ts040_late_charges_waiver_and_dispute_pause | done | Active dispute creates ChargePause |
| FR-081 | P2 | COL | Work queue | /cases, /cases/{id}/assign | /col/list | TS-041: test_ts041_ts044_at06_collections_promises_disputes_hardship_reminders | done | Branch-scoped |
| FR-082 | P2 | COL | Reminder cadence | /messages, /messages/schedule | /col/list | TS-041: test_ts041_ts044_at06_collections_promises_disputes_hardship_reminders | done | Pre-due 3d, due day, overdue |
| FR-083 | P2 | COL | Contact boundaries | /messages/schedule, /messages/dispatch | /col/list | TS-042: test_ts041_ts044_at06_collections_promises_disputes_hardship_reminders | done | Local hours 08:00-19:00 and 1/day cap (AT-06) |
| FR-084 | P2 | COL | Privacy | /messages | /col/list | TS-042: test_ts041_ts044_at06_collections_promises_disputes_hardship_reminders | done | Generic private account notice |
| FR-085 | P2 | COL | Promises | /promises, /promises/{id}/complete | /col/list | TS-043: test_ts041_ts044_at06_collections_promises_disputes_hardship_reminders | done | Does not alter contract due dates |
| FR-086 | P2 | COL | Disputes | /disputes, /disputes/{id}/resolve | /col/list | TS-043: test_ts041_ts044_at06_collections_promises_disputes_hardship_reminders | done | Cancels queued reminders and pauses fees |
| FR-087 | P2 | COL | Hardship requests | /hardship-requests, /hardship-requests/{id}/decide | /col/list | TS-044: test_ts041_ts044_at06_collections_promises_disputes_hardship_reminders | done | Voluntary request without editing dues |
| FR-088 | P2 | COL | Closure | /cases/{id}/close | /col/list | TS-044: test_ts041_ts044_at06_collections_promises_disputes_hardship_reminders | done | Preserves immutable contact log |
| FR-089 | P2 | SET | Payoff preview | /payoff-quotes | /set/list | TS-045: test_ts045_ts048_early_payoff_rebate_watermark_closure_clearance_release | done | Separate component breakdown |
| FR-090 | P2 | SET | Unearned charges | /rebates, /rebates/{id}/decide | /set/list | TS-045: test_ts045_ts048_early_payoff_rebate_watermark_closure_clearance_release | done | No double subtraction |
| FR-091 | P2 | SET | Quote expiry | /payoff-quotes/{id} | /set/list | TS-046: test_ts045_ts048_early_payoff_rebate_watermark_closure_clearance_release | done | Bound to as_of, schedule version, ledger_seq |
| FR-092 | P2 | SET | Payoff settlement | /payoff-quotes/{id}/settle | /set/list | TS-046: test_ts045_ts048_early_payoff_rebate_watermark_closure_clearance_release | done | Exact verified funds required |
| FR-093 | P2 | SET | Pending review | /closures, /closures/{id}/confirm | /set/list | TS-047: test_ts045_ts048_early_payoff_rebate_watermark_closure_clearance_release | done | Blocks on open disputes, intents, or unused credits |
| FR-094 | P2 | SET | Clearance letter | /clearances, /clearances/{id}/pdf | /set/list | TS-047: test_ts045_ts048_early_payoff_rebate_watermark_closure_clearance_release | done | Immutable certificate & bilingual A4 PDF |
| FR-095 | P2 | SET | Release tracking | /releases, /releases/{id}/acknowledge | /set/list | TS-048: test_ts045_ts048_early_payoff_rebate_watermark_closure_clearance_release | done | Separate controlled action |
| FR-096 | P2 | SET | Reopening | /closures/{id}/reopen | /set/list | TS-048: test_ts045_ts048_early_payoff_rebate_watermark_closure_clearance_release | done | Approver-only controlled reopening |
| FR-097 | P2 | AMD | Reschedule request | /amendments | /amd/list | TS-049: test_ts049_ts052_at04_amendments_consent_atomic_returns_and_loss_review | done | Draft changes no posted obligation |
| FR-098 | P2 | AMD | Balance snapshot | /amendments | /amd/list | TS-049: test_ts049_ts052_at04_amendments_consent_atomic_returns_and_loss_review | done | Excludes previously settled principal |
| FR-099 | P2 | AMD | Comparison | /amendments | /amd/list | TS-050: test_ts049_ts052_at04_amendments_consent_atomic_returns_and_loss_review | done | Added fee shown separately, never capitalized |
| FR-100 | P2 | AMD | Consent | /amendments/{id}/approve, /consent | /amd/list | TS-050: test_ts049_ts052_at04_amendments_consent_atomic_returns_and_loss_review | done | Digest-bound; edits invalidate approval |
| FR-101 | P2 | AMD | Atomic replacement | /amendments/{id}/activate | /amd/list | TS-051: test_ts049_ts052_at04_amendments_consent_atomic_returns_and_loss_review | done | Atomic rollback on failure (AT-04) |
| FR-102 | P2 | AMD | Returned assets | /returns, /returns/{id}/release-resale | /amd/list | TS-051: test_ts049_ts052_at04_amendments_consent_atomic_returns_and_loss_review | done | Held in RETURNED_REVIEW until reviewed |
| FR-103 | P2 | AMD | Settlement adjustment | /returns/{id}/value, /apply | /amd/list | TS-052: test_ts049_ts052_at04_amendments_consent_atomic_returns_and_loss_review | done | Customer-visible calculation |
| FR-104 | P2 | AMD | Loss recognition | /loss-cases, /decide, /record | /amd/list | TS-052: test_ts049_ts052_at04_amendments_consent_atomic_returns_and_loss_review | done | Accounting write-off never issues paid certificate |
| FR-105 | P1 | FIN | Opening drawer | /shifts, /cash-moves, /bank-batches, /ledger-entries, /portfolio-tie-out, /period-closes | /fin/list, /fin/review | TS-053: test_ts053_ts054_blind_close | done |  |
| FR-106 | P1 | FIN | Cash custody | /shifts, /cash-moves, /bank-batches, /ledger-entries, /portfolio-tie-out, /period-closes | /fin/list, /fin/review | TS-053: test_ts053_ts054_blind_close | done |  |
| FR-107 | P1 | FIN | Blind close | /shifts, /cash-moves, /bank-batches, /ledger-entries, /portfolio-tie-out, /period-closes | /fin/list, /fin/review | TS-054: test_ts053_ts054_blind_close | done | The API hides the expected cash too |
| FR-108 | P1 | FIN | Discrepancy | /shifts, /cash-moves, /bank-batches, /ledger-entries, /portfolio-tie-out, /period-closes | /fin/list, /fin/review | TS-054: test_ts053_ts054_blind_close | done |  |
| FR-109 | P1 | FIN | Bank match | /shifts, /cash-moves, /bank-batches, /ledger-entries, /portfolio-tie-out, /period-closes | /fin/list, /fin/review | TS-055: test_ts055_bank_shortage_and_balanced_journals | done |  |
| FR-110 | P1 | FIN | Posting integrity | /shifts, /cash-moves, /bank-batches, /ledger-entries, /portfolio-tie-out, /period-closes | /fin/list, /fin/review | TS-055: test_ts055_bank_shortage_and_balanced_journals | done |  |
| FR-111 | P1 | FIN | Period close | /shifts, /cash-moves, /bank-batches, /ledger-entries, /portfolio-tie-out, /period-closes | /fin/list, /fin/review | TS-056: test_ts056_tie_out_and_the_signed_day | done | Later corrections are entries on the next open day |
| FR-112 | P1 | FIN | Portfolio tie-out | /shifts, /cash-moves, /bank-batches, /ledger-entries, /portfolio-tie-out, /period-closes | /fin/list, /fin/review | TS-056: test_ts056_tie_out_and_the_signed_day | done |  |
| FR-113 | P2 | WEB | Activation | /portal-links/challenge, /portal/activate | /web/list, /portal | TS-057: test_ts057_ts060_customer_portal_and_telegram | done | Single-use enrollment challenge |
| FR-114 | P2 | WEB | Dashboard | /portal/dashboard | /portal | TS-057: test_ts057_ts060_customer_portal_and_telegram | done | Separate balances, distinct from payoff quote |
| FR-115 | P2 | WEB | Schedule view | /portal/contracts/{id}/schedule | /portal | TS-058: test_ts057_ts060_customer_portal_and_telegram | done | Original due, effective date, paid, remaining |
| FR-116 | P2 | WEB | Self-service payment | /portal/contracts/{id}/pay | /portal | TS-058: test_ts057_ts060_customer_portal_and_telegram | done | Strict customer contract isolation |
| FR-117 | P2 | WEB | Statements | /portal/downloads, /portal/downloads/{token} | /portal | TS-059: test_ts057_ts060_customer_portal_and_telegram | done | Short-lived session-bound PDF download |
| FR-118 | P2 | WEB | Telegram binding | /portal/telegram/verify | /portal | TS-059: test_ts057_ts060_customer_portal_and_telegram | done | Server-side HMAC-SHA256 initData validation |
| FR-119 | P2 | WEB | Preferences | /portal/preferences, /portal/telegram/unlink | /portal | TS-060: test_ts057_ts060_customer_portal_and_telegram | done | EN/KM preferences and unlink |
| FR-120 | P2 | WEB | Support | /portal/requests, /requests/{id}/resolve | /portal, /web/list | TS-060: test_ts057_ts060_customer_portal_and_telegram | done | Trackable ticket ID, read-only ledger |
| FR-121 | P1 | OPS | Portfolio reporting | /reports, /report-jobs, /audit-logs | /ops/list, /audit-logs | TS-061: test_ts061_reports_run_and_drafts_count_nothing | done |  |
| FR-122 | P2 | OPS | Collector results | /reports/rpt-17 | /ops/list | TS-061: test_ts061_ts064_at08_collector_results_recovery_and_retention | done | Separates promised, collected, reversed, disputed |
| FR-123 | P1 | OPS | Export controls | /reports, /report-jobs, /audit-logs | /ops/list, /audit-logs | TS-062: test_ts062_exports_and_history | done | CSV and Excel; downloads check the grant again |
| FR-124 | P1 | OPS | Audit trail | /reports, /report-jobs, /audit-logs | /ops/list, /audit-logs | TS-062: test_ts062_exports_and_history | done | Database triggers refuse UPDATE and DELETE on history tables |
| FR-125 | P1 | OPS | Outage behavior | /reports, /report-jobs, /audit-logs | /ops/list, /audit-logs | TS-063: test_ts032_copies_and_unknown_outcomes | done | There is no offline mode: without database or bank nothing is confirmed |
| FR-126 | P1 | OPS | Continuity reconciliation | /reports, /report-jobs, /audit-logs | /ops/list, /audit-logs | TS-063: test_ts063_paper_receipts_once | done | Posted by the accountant against paper and cash in the safe; not a two-person step |
| FR-127 | P2 | OPS | Recovery | /recovery-cases, /recovery-cases/{id}/reconcile | /ops/list | TS-064: test_ts061_ts064_at08_collector_results_recovery_and_retention | done | Write lock until missing bank transfers reconciled (AT-08) |
| FR-128 | P2 | OPS | Retention and exit | /retention-policies, /preservation-holds, /retention/check-exit | /ops/list | TS-064: test_ts061_ts064_at08_collector_results_recovery_and_retention | done | Blocks archival on active holds or unresolved credits |

## Integrated gates and other requirements

| ID | Status | Where |
|---|---|---|
| AT-01, AT-02 | done | test_schedule.py, test_ts033_at02_partial_payments_principal_first |
| AT-03 | done | test_races |
| AT-04, AT-06 | done | test_phase2_acceptance.py (atomic reschedule rollback & 1/day reminder cap) |
| AT-05 | done for branches | test_ts002_a_cashier_sees_only_the_own_branch. There is one tenant |
| AT-07 | done | test_ts036_refunds_never_exceed_the_credit |
| AT-08 | done | test_phase2_acceptance.py (post-restoration recovery case & write lock) |
| NFR-001 to NFR-005, NFR-008 to NFR-010 | not measured | They need the load test and recovery exercise of SRS 9 on the target server |
| NFR-006, NFR-007 | done | test_races: 100 callbacks with polling, 100 holds |
| NFR-013 | done for branches | Row-level security by tenant is not used in a single-company installation |
| NFR-014 | done | test_approvals_need_two_step_sign_in; My Account > Two-step sign-in |
| NFR-015 | partly | Access tokens 15 minutes instead of 10, as in the other BMC systems |
| NFR-016 | done | app-shell.tsx: a cashier is signed out after two minutes |
| NFR-017 | done | No links at all: each opening goes through the API, is checked and recorded |
| NFR-020 | done | Database errors are logged without values; identifiers are encrypted |
| NFR-021 | partly | Audit rows cannot be changed in the database; a second, locked store is an infrastructure decision |
| NFR-023, NFR-024 | done | test_schedule.py, test_documents.py, test_ts056 |
| NFR-025 | done | check_khmer.py: 0 missing. The Khmer texts need a reader from the business |
| NFR-026 | done on screen and PDF | The receipt printer of the pilot shop is not tested |

## Readings of the SRS

| Topic | Decision |
|---|---|
| Tenants (FR-001, SRS 10, 16) | Decided 2026-12-28: one company per installation, many branches |
| Screens (SRS 14) | List, detail and review screens of a module share pages with tabs where they show the same records; routes keep the SRS module codes |
| Two front ends, Redis, ARQ (SRS 12) | One staff web app and an in-process job loop, as in the other BMC systems. The customer portal is phase 2 |
| Lists (SRS 15) | Page numbers instead of cursors; at most 100 rows a page |
| Goods per agreement | One serialised unit. Several lines in one quote are not supported |
| Payable rows (FR-067, FR-068) | Everything due by today, otherwise the next open row. More only when the customer asks to pay in advance |
| Customers and branches (FR-004, FR-016) | A customer belongs to the branch that registered them. Only people with a grant for that branch see them |
| Platform administrator | Runs the service, sees no customer, agreement or payment, and approves nothing |
| Chart of accounts (appendix F) | A proposal in `backend/app/services/ledger.py`; the controller decides |
