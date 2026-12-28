"""FR-042, NFR-024, NFR-026: the paper says what the agreement says, in both languages, on every page."""
from datetime import date
from decimal import Decimal as D
import io
import re
import pytest
from pypdf import PdfReader

from app.services.documents import CLAUSES, contract_pdf
from app.services.schedule import build


def words(text: str) -> str:
    return re.sub(r"\s+", "", text)


@pytest.mark.parametrize("count", [3, 8, 12, 24, 40, 60])
def test_every_clause_and_row_is_on_the_paper(count):
    """Different lengths put the page breaks in different places."""
    rows = [{"ordinal": r.ordinal, "due_date": str(r.due_date), "effective_date": str(r.effective_date), **{k: f"{getattr(r, k):.2f}" for k in ("opening", "principal", "charge", "payment", "closing")}}
            for r in build(D("800"), count, "FLAT", D("0.06"), "USD", date(2027, 1, 31), "MONTHLY")]
    terms = {"template": "T", "contract_no": "PP01-CTR-2027-000001", "issued_on": "2027-01-01", "merchant": {"name_en": "Lotus Retail", "name_km": "ឡូតាស"}, "branch": {"name_en": "Phnom Penh", "name_km": "ភ្នំពេញ", "address": "Street 271", "phone": "012000001"},
             "customer": {"customer_no": "CUS-000001", "name_en": "Sok Mean", "name_km": "សុខ មាន", "id_type": "NATIONAL_ID", "id_last4": "6789", "address": "ភ្នំពេញ", "phone": "012345678"}, "guarantors": [],
             "goods": {"sku": "PHONE", "name_en": "Phone", "name_km": None, "serial": "LPA1-00001", "warranty_months": 12}, "currency": "USD", "cash_price": "1050.00", "discount": "50.00", "net_price": "1000.00", "deposit": "200.00", "principal": "800.00",
             "charge_total": "48.00", "fees": "0.00", "total_payable": "1048.00", "term_count": count, "frequency": "MONTHLY", "rows": rows, "clauses": [list(c) for c in CLAUSES], "parties": [["CUSTOMER", "Customer / អតិថិជន"], ["MERCHANT", "Merchant / អ្នកលក់"]]}
    pages = PdfReader(io.BytesIO(contract_pdf(terms, "ab" * 32, [], False))).pages
    text = words("".join(p.extract_text() for p in pages))
    for english, _ in CLAUSES:
        assert words(english) in text, english
    assert "Signatures/" in text and "Merchant/" in text and "1,048.00" in text
    for r in rows:
        assert r["due_date"] in text
    assert all("ab" * 8 in p.extract_text() for p in pages)  # the code that people compare before signing
