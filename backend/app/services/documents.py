"""Bilingual paper (appendix K): quotation, agreement with schedule, receipts. Text shaping keeps Khmer vowels and marks in place (NFR-026)."""
import io
from decimal import Decimal
from pathlib import Path
from typing import Any
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace

from app.services.money import label

FONTS = (  # (Latin regular, Latin bold, Khmer regular, Khmer bold)
    ("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
     "/usr/share/fonts/truetype/noto/NotoSansKhmer-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSansKhmer-Bold.ttf"),
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/LeelawUI.ttf", "C:/Windows/Fonts/LeelaUIb.ttf"),
)
FREQUENCY = {"MONTHLY": "Monthly / ប្រចាំខែ", "WEEKLY": "Weekly / ប្រចាំសប្តាហ៍"}
IDENTITY = {"NATIONAL_ID": "National ID card / អត្តសញ្ញាណប័ណ្ណ", "PASSPORT": "Passport / លិខិតឆ្លងដែន"}
METHOD = {"CASH": "Cash / សាច់ប្រាក់", "KHQR": "KHQR", "MANUAL": "Paper receipt / បង្កាន់ដៃក្រដាស"}


class Paper(FPDF):
    def __init__(self, size: Any = "A4", base: float = 9.5):
        super().__init__(unit="mm", format=size)
        self.base, self.note = base, ""
        for latin, latin_bold, khmer, khmer_bold in FONTS:
            if all(Path(p).exists() for p in (latin, latin_bold, khmer, khmer_bold)):
                self.add_font("Text", "", latin)
                self.add_font("Text", "B", latin_bold)
                self.add_font("Khmer", "", khmer)
                self.add_font("Khmer", "B", khmer_bold)
                self.set_fallback_fonts(["Khmer"], exact_match=False)
                break
        else:
            raise RuntimeError("The Khmer fonts are missing on this server")
        self.set_text_shaping(True)
        margin = 4 if self.w < 100 else 16
        self.set_margins(margin, margin)
        self.set_auto_page_break(True, 4 if self.w < 100 else 18)

    def footer(self):
        if self.w > 100:
            self.set_y(-14)
            self.write_in("", 7)
            self.set_text_color(110)
            self.cell(0, 4, f"{self.note}  ·  {self.page_no()}/{{nb}}", align="C")
            self.set_text_color(0)

    def write_in(self, style: str, size: float) -> None:
        """set_font skips the command when it believes the font is active. After Khmer text and a page break it is wrong
        about that, and the next Latin text comes out empty; so the font is always set anew."""
        self.font_family = ""
        self.set_font("Text", style, size)

    def line_text(self, text: str, size: float = 0, bold: bool = False, align: str = "L", gap: float = 0) -> None:
        height = (size or self.base) * 0.56
        self.write_in("B" if bold else "", size or self.base)
        # A paragraph starts a new page instead of being cut by one
        if self.get_y() + height * len(self.multi_cell(0, height, text, dry_run=True, output="LINES")) > self.page_break_trigger:
            self.add_page()
            self.write_in("B" if bold else "", size or self.base)
        self.multi_cell(0, height, text, align=align, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if gap:
            self.ln(gap)

    def pairs(self, items: list[tuple[str, str]], ratio: float = 0.42) -> None:
        for name, value in items:
            top, height = self.get_y(), self.base * 0.56
            if top + height * 3 > self.page_break_trigger:
                self.add_page()
                top = self.get_y()
            self.write_in("", self.base)
            self.set_text_color(90)
            self.multi_cell(self.epw * ratio, height, name, align="L", new_x=XPos.RIGHT, new_y=YPos.TOP)
            below = self.get_y() + height * len(self.multi_cell(self.epw * ratio, height, name, dry_run=True, output="LINES"))
            self.set_text_color(0)
            self.write_in("B", self.base)
            self.set_xy(self.l_margin + self.epw * ratio, top)
            self.multi_cell(self.epw * (1 - ratio), height, value or "-", align="R" if self.w < 100 else "L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.set_y(max(self.get_y(), below) + 0.6)

    def rows(self, headers: list[str], rows: list[list[str]], widths: tuple[int, ...], right_from: int) -> None:
        self.write_in("", self.base - 1)
        align = tuple("LEFT" if i < right_from else "RIGHT" for i in range(len(headers)))
        with self.table(col_widths=widths, text_align=align, line_height=self.base * 0.55, headings_style=FontFace(emphasis="BOLD", fill_color=(236, 240, 244)), padding=0.8) as table:
            for data in [headers, *rows]:
                table.row(data)

    def done(self) -> bytes:
        return bytes(self.output())


def _head(pdf: Paper, org: Any, branch: dict[str, Any] | None, title: str, number: str) -> None:
    pdf.line_text(org["name_en"] if isinstance(org, dict) else org.org_name_en, 13, True)
    khmer = org["name_km"] if isinstance(org, dict) else org.org_name_km
    if khmer and khmer != (org["name_en"] if isinstance(org, dict) else org.org_name_en):
        pdf.line_text(khmer, 11)
    if branch:
        pdf.line_text(f"{branch['name_en']} / {branch['name_km']}  ·  {branch['address']}  ·  {branch['phone']}", 8.5)
    pdf.ln(3)
    pdf.line_text(title, 14, True)
    pdf.line_text(number, 10.5, gap=2)


def _figures(d: dict[str, Any]) -> list[tuple[str, str]]:
    c = d["currency"]
    return [("Cash price / តម្លៃជាសាច់ប្រាក់", label(d["cash_price"], c)), ("Discount / បញ្ចុះតម្លៃ", label(d["discount"], c)), ("Net price / តម្លៃសុទ្ធ", label(d["net_price"], c)),
            ("Deposit / ប្រាក់កក់", label(d["deposit"], c)), ("Financed amount / ប្រាក់ដើមបង់រំលស់", label(d["principal"], c)), ("Term charge / ការប្រាក់", label(d["charge_total"], c)),
            ("Fees / កម្រៃសេវា", label(d["fees"], c)), ("Total payable / សរុបត្រូវបង់", label(d["total_payable"], c)),
            ("Installments / ចំនួនដង", f"{d['term_count']}  ·  {FREQUENCY[d['frequency']]}")]


def _schedule(pdf: Paper, d: dict[str, Any]) -> None:
    c = d["currency"]
    def day(r):
        return r["due_date"] if r["due_date"] == r["effective_date"] else f"{r['due_date']} > {r['effective_date']}"
    pdf.ln(3)
    pdf.line_text(f"Repayment calendar / កាលវិភាគបង់ប្រាក់ ({c})", 11, True, gap=1)
    pdf.rows(["#", "Due date / ថ្ងៃបង់", "Opening / ដើមគ្រា", "Principal / ប្រាក់ដើម", "Charge / ការប្រាក់", "Payment / ត្រូវបង់", "Closing / ចុងគ្រា"],
             [[str(r["ordinal"]), day(r)] + [f"{Decimal(r[k]):,}" for k in ("opening", "principal", "charge", "payment", "closing")] for r in d["rows"]], (5, 24, 15, 15, 14, 15, 14), 2)
    if any(r["due_date"] != r["effective_date"] for r in d["rows"]):
        pdf.line_text("A > B: the due date falls on a holiday and moves to the next business day at no charge. / ថ្ងៃបង់ត្រូវថ្ងៃឈប់សម្រាក ត្រូវលើកទៅថ្ងៃធ្វើការបន្ទាប់ ដោយមិនគិតថ្លៃ។", 8)


def quote_pdf(settings: Any, q: dict[str, Any]) -> bytes:
    pdf = Paper()
    pdf.note = f"{q['quote_no']} · {q['digest'][:16]}"
    pdf.add_page()
    _head(pdf, settings, None, "QUOTATION / សម្រង់តម្លៃ", q["quote_no"])
    pdf.pairs([("Customer / អតិថិជន", " / ".join(filter(None, (q["customer_name_en"], q["customer_name_km"])))), ("Product / ទំនិញ", f"{q['sku']} {q['product_name_en']}"), ("Serial / លេខស៊េរី", q["serial"] or "-"),
               ("Valid until / មានសុពលភាពដល់", q["expires_at"][:16].replace("T", " ") + " UTC"), *_figures(q)])
    _schedule(pdf, q)
    return pdf.done()


CLAUSES = [
    ("The customer buys the goods named above and pays the financed amount on the dates of the repayment calendar.", "អតិថិជនទិញទំនិញខាងលើ ហើយបង់ប្រាក់រំលស់តាមកាលបរិច្ឆេទក្នុងកាលវិភាគបង់ប្រាក់។"),
    ("Payments are made to the merchant's cash desk or its approved account. Every confirmed payment has a numbered receipt.", "ការបង់ប្រាក់ធ្វើឡើងនៅបេឡារបស់អ្នកលក់ ឬតាមគណនីដែលបានអនុម័ត។ រាល់ការបង់ប្រាក់មានបង្កាន់ដៃមានលេខ។"),
    ("No late charge applies under this agreement.", "កិច្ចសន្យានេះមិនមានការពិន័យលើការបង់យឺតទេ។"),
    ("The terms change only through a written amendment signed by both parties.", "លក្ខខណ្ឌអាចផ្លាស់ប្តូរបានតែតាមរយៈឧបសម្ព័ន្ធដែលចុះហត្ថលេខាដោយភាគីទាំងពីរ។"),
    ("Before delivery the agreement can be cancelled. The deposit is then settled and documented separately.", "មុនពេលប្រគល់ទំនិញ កិច្ចសន្យាអាចលុបចោលបាន។ ប្រាក់កក់ត្រូវដោះស្រាយ និងកត់ត្រាដោយឡែក។"),
]


def contract_pdf(terms: dict[str, Any], digest: str, signatures: list[dict[str, str]], approved_template: bool) -> bytes:
    pdf = Paper()
    pdf.note = f"{terms['contract_no']} · {terms['template']} · {digest[:16]}"
    pdf.add_page()
    _head(pdf, terms["merchant"], terms["branch"], "INSTALLMENT SALE AGREEMENT / កិច្ចសន្យាលក់បង់រំលស់", terms["contract_no"])
    if not approved_template:
        pdf.set_text_color(170, 30, 30)
        pdf.line_text("SAMPLE TEMPLATE. Not reviewed by the legal adviser. Not for live use. / គំរូ មិនទាន់ពិនិត្យដោយទីប្រឹក្សាច្បាប់។", 9, True, gap=2)
        pdf.set_text_color(0)
    k, g = terms["customer"], terms["goods"]
    pdf.pairs([("Date / កាលបរិច្ឆេទ", terms["issued_on"]), ("Customer / អតិថិជន", f"{k['name_en']} / {k['name_km']}  ({k['customer_no']})"), ("Identity / អត្តសញ្ញាណ", f"{IDENTITY.get(k['id_type'], k['id_type'])} ****{k['id_last4']}"),
               ("Address / អាសយដ្ឋាន", k["address"]), ("Phone / ទូរស័ព្ទ", k["phone"]), ("Goods / ទំនិញ", f"{g['sku']} {g['name_en']}" + (f" / {g['name_km']}" if g["name_km"] else "")),
               ("Serial / លេខស៊េរី", g["serial"]), ("Warranty / ការធានា", f"{g['warranty_months']} months / ខែ"), *_figures(terms)])
    for person in terms["guarantors"]:
        pdf.pairs([("Guarantor / អ្នកធានា", f"{person['name_en']} / {person['name_km']}  ({person['customer_no']})"), ("Scope / វិសាលភាព", person["scope"])])
    _schedule(pdf, terms)
    pdf.ln(3)
    pdf.line_text("Terms / លក្ខខណ្ឌ", 11, True, gap=1)
    for number, (en, km) in enumerate(terms["clauses"], start=1):
        pdf.line_text(f"{number}. {en}")
        pdf.line_text(km, gap=1)
    if pdf.get_y() + 45 > pdf.page_break_trigger:
        pdf.add_page()
    pdf.ln(4)
    pdf.line_text("Signatures / ហត្ថលេខា", 11, True, gap=1)
    signed = {s["party"]: s for s in signatures}
    pdf.rows(["Party / ភាគី", "Name / ឈ្មោះ", "Signed / ចុះហត្ថលេខា", "Signature / ហត្ថលេខា"],
             [[name, signed.get(party, {}).get("name", ""), signed.get(party, {}).get("date", ""), "\n\n "] for party, name in terms["parties"]], (24, 28, 24, 24), 4)
    return pdf.done()


def receipt_pdf(org: Any, branch: dict[str, Any], number: str, s: dict[str, Any], copy: bool, voided: bool) -> bytes:
    """For the 80 mm printer. Drawn twice: the second time the paper is as long as the text."""
    length = _receipt(org, branch, number, s, copy, voided, 600).get_y() + 8
    return _receipt(org, branch, number, s, copy, voided, length).done()


def _receipt(org: Any, branch: dict[str, Any], number: str, s: dict[str, Any], copy: bool, voided: bool, length: float) -> Paper:
    c = s["currency"]
    pdf = Paper((80, max(length, 81)), 8)
    pdf.add_page()
    pdf.line_text(org.org_name_en, 11, True, "C")
    pdf.line_text(f"{branch['name_en']} / {branch['name_km']}", 8, align="C")
    pdf.line_text(f"{branch['address']}\n{branch['phone']}", 7, align="C", gap=2)
    pdf.line_text(("DEPOSIT RECEIPT / បង្កាន់ដៃប្រាក់កក់" if s["purpose"] == "DEPOSIT" else "RECEIPT / បង្កាន់ដៃ"), 10, True, "C")
    pdf.line_text(number, 9, align="C")
    for on, text in ((copy, "COPY / ច្បាប់ចម្លង"), (voided, "REVERSED / បានបញ្ច្រាស")):
        if on:
            pdf.line_text(text, 11, True, "C")
    pdf.ln(2)
    items = [("Agreement / កិច្ចសន្យា", s["contract_no"]), ("Customer / អតិថិជន", f"{s['customer']['name_en']}\n{s['customer']['name_km']}"), ("Date / កាលបរិច្ឆេទ", s["posted_local"]),
             ("Method / វិធីបង់", METHOD[s["method"]]), ("Paid / បានបង់", label(s["amount"], c))]
    if s.get("paper_no"):
        items.append(("Paper no. / លេខក្រដាស", s["paper_no"]))
    if s.get("tendered"):
        items += [("Received / បានទទួល", label(s["tendered"], c)), ("Change / ប្រាក់អាប់", label(s["change"], c))]
    if s["purpose"] != "DEPOSIT":
        items += [("Principal / ប្រាក់ដើម", label(s["principal_applied"], c)), ("Charge / ការប្រាក់", label(s["charge_applied"], c))]
        if Decimal(s["credit_created"]):
            items.append(("Credit / ឥណទាននៅសល់", label(s["credit_created"], c)))
        items += [("Principal left / ប្រាក់ដើមនៅសល់", label(s["principal_remaining"], c)), ("Still to pay / នៅត្រូវបង់", label(s["scheduled_remaining"], c))]
    pdf.pairs(items, 0.48)
    pdf.ln(3)
    pdf.line_text("Thank you / សូមអរគុណ", 8, align="C")
    return pdf


def qr_svg(payload: str) -> str:
    import segno

    out = io.BytesIO()
    # A viewBox instead of a fixed size: the page scales the code, and a cut code cannot be scanned
    segno.make(payload, error="m").save(out, kind="svg", border=4, omitsize=True, xmldecl=False, svgns=True, dark="#000", light="#fff")
    return out.getvalue().decode()


def clearance_pdf(org: Any, certificate_no: str, snap: dict[str, Any], locale: str = "en") -> bytes:
    """FR-094: Immutable localized paid clearance certificate (?locale=en|km|zh) retaining its original reference."""
    pdf = Paper("A4", 10)
    pdf.note = f"Clearance Certificate {certificate_no}"
    pdf.add_page()
    titles = {
        "en": "CLEARANCE CERTIFICATE",
        "km": "វិញ្ញាបនបត្របង់ផ្តាច់ / CLEARANCE CERTIFICATE",
        "zh": "CLEARANCE CERTIFICATE (ZH)",
    }
    _head(pdf, org, snap.get("branch"), titles.get(locale, "CLEARANCE CERTIFICATE / វិញ្ញាបនបត្របង់ផ្តាច់"), certificate_no)
    cust = snap.get("customer") or {}
    goods = snap.get("goods") or {}
    c = snap.get("currency", "USD")
    pdf.pairs([
        ("Agreement number / លេខកិច្ចសន្យា", snap.get("agreement_no", "-")),
        ("Customer / អតិថិជន", f"{cust.get('name_en', '-')} / {cust.get('name_km', '-')}"),
        ("Goods / ទំនិញ", f"{goods.get('name_en', '-')} ({goods.get('serial', '-')})"),
        ("Paid date / ថ្ងៃបង់ផ្តាច់", snap.get("paid_date", "-")),
        ("Verified balance / សមតុល្យបានផ្ទៀងផ្ទាត់", label(snap.get("verified_balance", "0"), c)),
    ])
    pdf.ln(5)
    pdf.line_text(
        "This certifies that the installment obligation under the above agreement has been paid in full and verified at zero balance. "
        "Any separate title or ownership document release is recorded under its own controlled release receipt.",
        9, gap=2,
    )
    if locale in ("km", "en"):
        pdf.line_text(
            "វិញ្ញាបនបត្រនេះបញ្ជាក់ថាកាតព្វកិច្ចបង់រំលស់ក្រោមកិច្ចសន្យាខាងលើត្រូវបានបង់ផ្តាច់ពេញលេញ និងផ្ទៀងផ្ទាត់សមតុល្យសូន្យ។",
            9, gap=6,
        )
    return pdf.done()
