# Build plan — Installment Management System (IMS)

Order: platform foundation (done by the template) → modules phase by phase, respecting `Depends on`.
Inside a phase build master-data modules before transactional ones.

## Phase 1
- [x] **ORG Tenant, branch and staff administration** — depends on: -; type: lead: Owner; brief: `docs/srs/modules/ORG-*.md`
- [x] **CUS Customer and guarantor records** — depends on: ORG; type: lead: Sales officer; brief: `docs/srs/modules/CUS-*.md`
- [x] **SKU Products, assets and reservations** — depends on: ORG; type: lead: Inventory officer; brief: `docs/srs/modules/SKU-*.md`
- [x] **PLN Plan design and quotation** — depends on: SKU; type: lead: Finance manager; brief: `docs/srs/modules/PLN-*.md`
- [x] **APP Applications and decisions** — depends on: CUS, PLN, SKU; type: lead: Credit reviewer; brief: `docs/srs/modules/APP-*.md`
- [x] **CTR Agreements, deposits and delivery** — depends on: APP; type: lead: Branch manager; brief: `docs/srs/modules/CTR-*.md`
- [x] **SCH Installment schedule engine** — depends on: CTR; type: lead: Finance manager; brief: `docs/srs/modules/SCH-*.md`
- [x] **PAY Cash and Bakong KHQR collection** — depends on: CTR, SCH, FIN; type: lead: Cashier; brief: `docs/srs/modules/PAY-*.md`
- [x] **ALC Payment allocation and adjustments** — depends on: PAY; type: lead: Accountant; brief: `docs/srs/modules/ALC-*.md`
- [x] **ARR Overdue monitoring and charges** — depends on: SCH, ALC; type: lead: Collections lead; brief: `docs/srs/modules/ARR-*.md`
- [x] **FIN Cash control and settlement** — depends on: ORG; type: lead: Accountant; brief: `docs/srs/modules/FIN-*.md`
- [x] **OPS Reporting, audit and resilience** — depends on: all; type: lead: Administrator; brief: `docs/srs/modules/OPS-*.md`

## Phase 2
- [x] **COL Collections and respectful communication** — depends on: ARR; type: lead: Collector; brief: `docs/srs/modules/COL-*.md`
- [x] **SET Early payoff and closure** — depends on: ALC; type: lead: Finance manager; brief: `docs/srs/modules/SET-*.md`
- [x] **AMD Rescheduling, returns and loss review** — depends on: SCH; type: lead: Credit reviewer; brief: `docs/srs/modules/AMD-*.md`
- [x] **WEB Customer portal and Telegram** — depends on: CUS, PAY; type: lead: Customer; brief: `docs/srs/modules/WEB-*.md`

Also completed in phase 2: late charges and waivers (FR-077, FR-078, FR-080), collector results (FR-122), recovery cases (FR-127), retention and preservation holds (FR-128).

## Phase 3
- [x] **Data-sharing approval governance** — dual-control partner data-sharing approvals with automatic connector/provider suspension on revocation
- [x] **External accounting connectors** — QuickBooks/Xero/SAP/CSV/IIF/JSON mapped GL journal export with idempotent sync batches
- [x] **Additional payment providers** — pluggable provider registry (Bakong KHQR, ABA PayWay, Wing, ACLEDA, Sandbox) gated by data-sharing approval
- [x] **Separated frontends & dual-port Nginx** — `frontend-web/` (`:3000` / Nginx `:8080`) zero-PII storefront & customer portal + `frontend-admin/` (`:3001` / Nginx `:8081`) staff console + `nginx/nginx.tls.conf` TLS 1.3 HSTS blueprint
