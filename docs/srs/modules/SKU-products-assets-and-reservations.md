# SKU Products, assets and reservations

Lead role: Inventory officer. Phase 1.

## Requirements
- **FR-017 Catalogue** - The system shall maintain category, unit, warranty term and branch availability. _Check: An inactive model cannot enter a new quote._
- **FR-018 Serial tracking** - The system shall enforce unique normalized serial numbers for tracked goods. _Check: The same serial cannot back two active agreements._
- **FR-019 Cash price** - The system shall retain the effective cash selling price and approved discount separately. _Check: USD 1050 less 50 yields a cash basis of 1000._
- **FR-020 Inventory check** - The system shall exclude damaged, held or delivered units from new reservations. _Check: Of five units with two held and one damaged only two remain available._
- **FR-021 Exclusive hold** - The system shall lock the serial before reserving it for a pending agreement. _Check: Two simultaneous requests for the last device yield one hold._
- **FR-022 Hold expiry** - The system shall release an unused quote reservation after 30 minutes unless extended by an authorized decision. _Check: A cleanup retry never releases a contracted unit._
- **FR-023 Substitution** - The system shall require a new customer-confirmed quote after a model or price change. _Check: Replacing the device invalidates the prior approval digest._
- **FR-024 Handover evidence** - The system shall preserve the exact serial, condition, branch and recipient acknowledgment at delivery. _Check: The invoice and handover show the same device identifier._

## Business rules
- BR-SKU-01 - Retain the effective cash selling price and approved discount separately - USD 1050 less 50 yields a cash basis of 1000
- BR-SKU-02 - Require a new customer-confirmed quote after a model or price change - Replacing the device invalidates the prior approval digest

## API
- API-SKU-01 - /products - publish - sku, name
- API-SKU-02 - /assets - reserve - product_id, serial
- API-SKU-03 - /price-versions - approve - product_id, amount
- API-SKU-04 - /asset-holds - release - asset_id, expires_at

## Screens
- UI-SKU-01 - /sku/list - Products, assets and reservations • Catalogue
- UI-SKU-02 - /sku/detail/{id} - Products, assets and reservations • Inventory check
- UI-SKU-03 - /sku/review - Products, assets and reservations • Substitution

## Entities
- products - sku, name
- assets - product_id, serial
- price_versions - product_id, amount
- asset_holds - asset_id, expires_at
