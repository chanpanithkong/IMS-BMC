# Installment Management System (IMS)

Implementation of **ICTBMC-IMS-SRS-2026-001**. Built from the SRS with the `srs-app-builder` skill; see
`docs/TRACEABILITY.md` for the requirement → code → test map and `docs/BUILD_PLAN.md` for delivery phases.

## Architecture
- **Customer Portal (`frontend-web/`, `:3000` / Nginx `:8080`)**: Separated Next.js App Router public storefront (`GET /api/v1/public/storefront`) & customer self-service portal (`/portal`, zero staff bundles, namespaced `ims_web_*` tokens, EN/KM SVG flag switcher).
- **Staff Admin Console (`frontend-admin/`, `:3001` / Nginx `:8081`)**: Next.js App Router, TypeScript, Tailwind CSS, Lucide icons, Recharts, EN/KM bilingual dictionary with SVG country flags, namespaced `ims_admin_*` tokens, and Phase 1–3 workspaces (ORG, CUS, SKU, PLN, APP, CTR, SCH, PAY, ALC, ARR, COL, SET, AMD, WEB, FIN, OPS, and External Integrations).
- **Backend (`backend/`)**: FastAPI, async SQLAlchemy 2.0, Pydantic v2, Alembic (`0001_baseline` → `0002_phase2_modules` → `0003_phase3_integrations`), Argon2id, JWT access + refresh tokens, role × module RBAC, PDF (fpdf2) & Excel (openpyxl) exports.
- **Database**: PostgreSQL 16 in Docker/production; SQLite for zero-config local development and tests.
- **Storage & edge**: MinIO (S3-compatible) object storage with local-disk fallback, dual-port Nginx reverse proxy (`nginx/nginx.conf` + `nginx/nginx.tls.conf` TLS 1.3 HSTS blueprint). Nginx is the only entrance; no other container is open to the network.
- **Staff alerts**: Telegram, webhook, SMS and email, set up in Settings > Messaging.

## Quick start (Docker Compose)
```powershell
powershell -ExecutionPolicy Bypass -File ops\setup.ps1
docker compose exec backend python -m app.set_password admin
```

The first command makes random secrets (`.env`), an https certificate and starts everything. It prints the addresses. Run it
again when the address of the computer changes. The second one sets the password of the first administrator.

- **On this computer:** http, on the printed port (8080 if it is free).
- **On other devices:** https only. Open `/certificate.crt` there once and install it as a trusted certificate authority.
- **Linux or macOS:** copy `.env.example` to `.env`, fill in the secrets, make the certificate with
  `docker compose run --rm --no-deps -v ./nginx/certs:/certs backend python -m app.make_certificate /certs <address>`, then
  `docker compose up -d --build`.

### Backups
The `pg_backup` container saves the database and the stored files every 10 minutes, keeps them for 14 days, copies them to
`BACKUP_FOLDER` (`backups/`, best on another disk) and practises a restore every day. When this fails, the staff get an alert.

```powershell
powershell -ExecutionPolicy Bypass -File ops\restore.ps1          # choose a backup from a list
powershell -ExecutionPolicy Bypass -File ops\restore.ps1 -Undo    # go back to the data from before the restore
```

## Local development
### Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# ALLOW_DEMO_LOGINS=true in backend/.env lets the demo accounts below sign in
uvicorn app.main:app --reload --port 8000
pytest            # foundation + SRS acceptance tests
```

### Frontends
```bash
# Customer Portal (http://localhost:3000)
cd frontend-web
pnpm install
pnpm dev

# Staff Admin Console (http://localhost:3001)
cd frontend-admin
pnpm install
pnpm dev
```

## Demo accounts
Published passwords: they work only with `ALLOW_DEMO_LOGINS=true`, for testing. The sign-in page lists them then, and the demo
branches, products, plans and bank accounts are made at the first start.

| User | Password | Role |
|---|---|---|
| admin | Admin@2026! | Platform administrator: service and staff accounts, no customers and no money |
| owner | Owner@2026! | Owner |
| sales | Sales@2026! | Sales officer |
| inventory | Stock@2026! | Inventory officer |
| reviewer | Review@2026! | Credit reviewer |
| manager | Manager@2026! | Branch manager PP01 |
| cashier / cashier.sr | Cash@2026! / CashSr@2026! | Cashier PP01 / SR01 |
| collector | Collect@2026! | Collector (read only in phase 1) |
| finance | Finance@2026! | Finance manager |
| accountant | Account@2026! | Accountant |

### One sale from start to end
1. **admin**: Organisation > Cash desks > Pair this device, in the browser of the cashier.
2. **sales**: new customer, check the phone number, add the identity document. **reviewer**: accept the document, confirm the identity.
3. **sales**: new quote with customer and unit, "Customer confirms", start the application, submit.
4. **reviewer**: approve (up to 1,000 USD; above that finance, then the owner).
5. **manager**: issue the agreement, print, record the signatures.
6. **cashier**: open the drawer, take the deposit at the cash desk. **inventory**: check the unit. **manager**: deliver.
7. **cashier**: installments in cash or KHQR, count and close the drawer. **finance**: sign the day.

## Before live use
- **KHQR is not connected to a bank.** `KHQR_PROVIDER=sandbox` simulates one for testing; the default `disabled` switches it off. A real
  bank needs an adapter in `backend/app/services/khqr.py`, tested with that bank (SRS 21).
- **Plans with a charge and the agreement template are off** (Organisation > Policy) until the approval register of the SRS (section 4)
  is signed. The PDF says "sample" until then. The clauses are a proposal, not legal advice.
- **Two-step sign-in**: outside a test system every approver needs it (My Account), otherwise approvals are refused.
- **Keep a copy of `.env`.** `IDENTITY_SECRET_KEY` encrypts the identity numbers; without it they cannot be read, not even from a backup.
- **First set-up**: administrator password, owner account, branches, receiving accounts (proposed by the accountant, approved by finance),
  cash desks, products with approved prices, plans.

## Tests
```powershell
cd backend
.venv\Scripts\python -m pytest -q
$env:TEST_DATABASE_URL = "postgresql+asyncpg://user:password@127.0.0.1:5432/an_empty_test_database"   # also runs the races; empties that database
.venv\Scripts\python -m pytest -q
```
