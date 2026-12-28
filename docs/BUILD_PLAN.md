# Build plan — Installment Management System (IMS)

Order: platform foundation (done by the template) → modules phase by phase, respecting `Depends on`.
Inside a phase build master-data modules before transactional ones.

## Phase 1
- [ ] **ORG Tenant, branch and staff administration** — depends on: -; type: lead: Owner; brief: `docs/srs/modules/ORG-*.md`
- [ ] **CUS Customer and guarantor records** — depends on: ORG; type: lead: Sales officer; brief: `docs/srs/modules/CUS-*.md`
- [ ] **SKU Products, assets and reservations** — depends on: ORG; type: lead: Inventory officer; brief: `docs/srs/modules/SKU-*.md`
- [ ] **PLN Plan design and quotation** — depends on: SKU; type: lead: Finance manager; brief: `docs/srs/modules/PLN-*.md`
- [ ] **APP Applications and decisions** — depends on: CUS, PLN, SKU; type: lead: Credit reviewer; brief: `docs/srs/modules/APP-*.md`
- [ ] **CTR Agreements, deposits and delivery** — depends on: APP; type: lead: Branch manager; brief: `docs/srs/modules/CTR-*.md`
- [ ] **SCH Installment schedule engine** — depends on: CTR; type: lead: Finance manager; brief: `docs/srs/modules/SCH-*.md`
- [ ] **PAY Cash and Bakong KHQR collection** — depends on: CTR, SCH, FIN; type: lead: Cashier; brief: `docs/srs/modules/PAY-*.md`
- [ ] **ALC Payment allocation and adjustments** — depends on: PAY; type: lead: Accountant; brief: `docs/srs/modules/ALC-*.md`
- [ ] **ARR Overdue monitoring and charges** — depends on: SCH, ALC; type: lead: Collections lead; brief: `docs/srs/modules/ARR-*.md`
- [ ] **FIN Cash control and settlement** — depends on: ORG; type: lead: Accountant; brief: `docs/srs/modules/FIN-*.md`
- [ ] **OPS Reporting, audit and resilience** — depends on: all; type: lead: Administrator; brief: `docs/srs/modules/OPS-*.md`

## Phase 2
- [ ] **COL Collections and respectful communication** — depends on: ARR; type: lead: Collector; brief: `docs/srs/modules/COL-*.md`
- [ ] **SET Early payoff and closure** — depends on: ALC; type: lead: Finance manager; brief: `docs/srs/modules/SET-*.md`
- [ ] **AMD Rescheduling, returns and loss review** — depends on: SCH; type: lead: Credit reviewer; brief: `docs/srs/modules/AMD-*.md`
- [ ] **WEB Customer portal and Telegram** — depends on: CUS, PAY; type: lead: Customer; brief: `docs/srs/modules/WEB-*.md`

