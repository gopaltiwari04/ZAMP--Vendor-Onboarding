"""
Generate realistic synthetic vendor onboarding packets (PDFs & scanned PNGs)
with dynamic dates relative to `date.today()` so fixtures never expire before demos.

Usage:
    uv run python -m fixtures.generate_fixtures
"""

from datetime import date, timedelta
import json
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

from app.validators.tax_ids import calculate_gstin_checksum


GENERATED_ROOT = Path(__file__).resolve().parent / "generated"


def valid_gstin(first_14: str) -> str:
    return first_14.upper() + calculate_gstin_checksum(first_14)


def _draw_pdf_document(
    out_path: Path,
    header_title: str,
    header_subtitle: str,
    accent_color: colors.Color,
    rows: list[tuple[str, str]],
    footer_lines: list[str],
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(out_path), pagesize=LETTER)
    width, height = LETTER

    # Header band
    c.setFillColor(accent_color)
    c.rect(0, height - 95, width, 95, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(48, height - 48, header_title)
    c.setFont("Helvetica", 10)
    c.drawString(48, height - 70, header_subtitle)

    # Outer border box
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(1)
    c.rect(42, 72, width - 84, height - 195, fill=0, stroke=1)

    y = height - 135
    for label, value in rows:
        c.setFont("Helvetica-Bold", 10)
        c.setFillColor(colors.HexColor("#334155"))
        c.drawString(62, y, f"{label}:")
        c.setFont("Helvetica", 10.5)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawString(235, y, value)
        c.setStrokeColor(colors.HexColor("#E2E8F0"))
        c.line(62, y - 8, width - 62, y - 8)
        y -= 28

    # Footer / signature block
    fy = 135
    c.setFont("Helvetica", 9.5)
    c.setFillColor(colors.HexColor("#475569"))
    for line in footer_lines:
        c.drawString(62, fy, line)
        fy -= 16

    c.showPage()
    c.save()


def _draw_scanned_bank_letter_png(
    out_path: Path,
    bank_name: str,
    account_holder: str,
    routing: str,
    account_number: str,
    issue_date_str: str,
    address: str,
    blur_radius: float = 1.1,
    rotate_deg: float = -2.2,
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (1100, 820), color=(248, 247, 242))
    draw = ImageDraw.Draw(img)

    try:
        font_lg = ImageFont.truetype("arial.ttf", 28)
        font_md = ImageFont.truetype("arial.ttf", 20)
        font_sm = ImageFont.truetype("arial.ttf", 16)
    except OSError:
        font_lg = ImageFont.load_default()
        font_md = font_lg
        font_sm = font_lg

    draw.rectangle([(40, 40), (1060, 130)], fill=(20, 45, 85))
    draw.text((70, 68), f"{bank_name} — BANK ACCOUNT VERIFICATION LETTER", fill=(255, 255, 255), font=font_lg)

    lines = [
        f"Date of Issue: {issue_date_str}",
        "",
        "To Whom It May Concern,",
        "",
        "This letter confirms the active commercial checking account maintained at our branch:",
        "",
        f"  Account Holder Name : {account_holder}",
        f"  ABA Routing Number  : {routing}",
        f"  Account Number      : {account_number}",
        f"  Registered Address  : {address}",
        "  Account Status      : ACTIVE / IN GOOD STANDING",
        "",
        "Authorized Bank Officer: M. Alvarez, VP Commercial Treasury",
        "Signature: /s/ M. Alvarez",
    ]
    y = 175
    for ln in lines:
        draw.text((75, y), ln, fill=(30, 35, 45), font=font_md if ":" in ln else font_sm)
        y += 38

    # Simulate scanner noise + slight rotation + blur
    rng = random.Random(42)
    pixels = img.load()
    for _ in range(3500):
        px = rng.randint(0, img.width - 1)
        py = rng.randint(0, img.height - 1)
        noise = rng.randint(-28, 28)
        r, g, b = pixels[px, py]
        pixels[px, py] = (
            max(0, min(255, r + noise)),
            max(0, min(255, g + noise)),
            max(0, min(255, b + noise)),
        )

    img = img.rotate(rotate_deg, expand=False, fillcolor=(235, 234, 228))
    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    img.save(out_path, format="PNG")


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def generate_all_fixtures(eval_date: date | None = None) -> dict:
    today = eval_date or date.today()
    GENERATED_ROOT.mkdir(parents=True, exist_ok=True)

    # Compute valid GSTINs dynamically so Mod-36 always passes
    meridian_gstin = valid_gstin("29AABCM4821K1Z")
    kestrel_gstin = valid_gstin("29AABCK7741D1Z")
    conflict_personal_gstin = valid_gstin("29BXYPK9182P1Z")

    # 1. HAPPY PATH — Meridian Precision Components Pvt. Ltd. (IN -> Approved)
    p1 = GENERATED_ROOT / "01_happy_path_meridian_in"
    p1_form = {
        "legal_name": "Meridian Precision Components Pvt. Ltd.",
        "trade_name": None,
        "entity_type": "private_limited",
        "jurisdiction": "IN",
        "eu_country_code": None,
        "registered_address": "Plot 42, Peenya Industrial Area Phase II, Bengaluru, Karnataka 560058, India",
        "contact_name": "Ananya Deshmukh",
        "contact_email": "finance@meridianprecision.in",
        "tax_id": meridian_gstin,
        "secondary_tax_id": "AABCM4821K",
        "bank_account_holder_name": "MERIDIAN PRECISION COMPONENTS PRIVATE LIMITED",
        "bank_name": "HDFC Bank Ltd",
        "bank_routing_code": "HDFC0000240",
        "bank_account_number": "50200077419283",
        "submission_date": today.isoformat(),
    }
    _write_json(p1 / "form.json", p1_form)
    _draw_pdf_document(
        p1 / "tax_doc_gst_cert.pdf",
        "GOVERNMENT OF INDIA — GOODS AND SERVICES TAX",
        "Form GST REG-06 | Registration Certificate",
        colors.HexColor("#1E3A8A"),
        [
            ("Legal Name of Business", "MERIDIAN PRECISION COMPONENTS PRIVATE LIMITED"),
            ("GSTIN", meridian_gstin),
            ("PAN", "AABCM4821K"),
            ("Constitution of Business", "Private Limited Company"),
            ("Registration Status", "Active"),
            ("Date of Issue", (today - timedelta(days=420)).isoformat()),
            ("Principal Place of Business", "Plot 42, Peenya Industrial Area Phase II, Bengaluru, Karnataka 560058, India"),
        ],
        ["Digitally Verified GST Registration Record.", "Jurisdiction: Karnataka, India."],
    )
    _draw_pdf_document(
        p1 / "bank_doc_bank_letter.pdf",
        "HDFC BANK LIMITED — CORPORATE BANKING",
        "Official Bank Account Verification Letter",
        colors.HexColor("#0F4C81"),
        [
            ("Issue Date", (today - timedelta(days=35)).isoformat()),
            ("Account Holder Name", "MERIDIAN PRECISION COMPONENTS PRIVATE LIMITED"),
            ("Bank Name", "HDFC Bank Ltd"),
            ("IFSC Code", "HDFC0000240"),
            ("Account Number", "50200077419283"),
            ("Branch Address", "Peenya Industrial Estate Branch, Bengaluru 560058"),
            ("Account Status", "Active — Corporate Current Account"),
        ],
        ["Authorized Signatory: Rajesh Nair, Branch Operations Manager", "Signature: /s/ Rajesh Nair"],
    )
    _draw_pdf_document(
        p1 / "compliance_doc_iso_cert.pdf",
        "TUV INDIA — ISO 9001:2015 CERTIFICATE",
        "Quality Management System Compliance Certificate",
        colors.HexColor("#065F46"),
        [
            ("Certified Organization", "Meridian Precision Components Pvt. Ltd."),
            ("Registration / Tax ID", meridian_gstin),
            ("Standard", "ISO 9001:2015 (Precision CNC Manufacturing)"),
            ("Issue Date", (today - timedelta(days=150)).isoformat()),
            ("Expiry Date", (today + timedelta(days=365)).isoformat()),
            ("Site Address", "Plot 42, Peenya Industrial Area Phase II, Bengaluru 560058"),
        ],
        ["Certificate No: TUV-IN-9001-88412", "Authorized Certification Director: /s/ K. Menon"],
    )

    # 2A. EDGE CASE 1 (Initial Pending) — BrightScale Logistics (US -> Pending)
    p2 = GENERATED_ROOT / "02_edge1_brightscale_pending_us"
    p2_form = {
        "legal_name": "BrightScale Logistics",
        "trade_name": "BrightScale Logistics",
        "entity_type": "llc",
        "jurisdiction": "US",
        "eu_country_code": None,
        "registered_address": "800 Congress Ave, Suite 450, Austin, TX 78701, USA",
        "contact_name": "Elena Vance",
        "contact_email": "ap@brightscalelogistics.com",
        "tax_id": "84-3920174",
        "secondary_tax_id": None,
        "bank_account_holder_name": "BrightScale Freight Systems LLC",
        "bank_name": "JPMorgan Chase Bank, N.A.",
        "bank_routing_code": "021000021",
        "bank_account_number": "4490128374",
        "submission_date": today.isoformat(),
    }
    _write_json(p2 / "form.json", p2_form)
    _draw_pdf_document(
        p2 / "tax_doc_w9.pdf",
        "DEPARTMENT OF THE TREASURY — IRS FORM W-9",
        "Request for Taxpayer Identification Number and Certification",
        colors.HexColor("#1F2937"),
        [
            ("Name (as shown on income tax return)", "BrightScale Freight Systems LLC"),
            ("Federal Tax Classification", "Limited Liability Company (LLC)"),
            ("Employer Identification Number (EIN)", "84-3920174"),
            ("Address", "800 Congress Ave, Suite 450, Austin, TX 78701"),
            ("Issue / Signature Date", (today - timedelta(days=45)).isoformat()),
            ("Signatory", "Elena Vance, CFO"),
        ],
        ["Signature: /s/ Elena Vance (Signed & Certified)", "IRS Form W-9 (Rev. March 2024)"],
    )
    _draw_pdf_document(
        p2 / "bank_doc_wrong_invoice.pdf",
        "BRIGHTSCALE LOGISTICS — COMMERCIAL INVOICE",
        "Invoice #INV-2026-9021 (NOT A BANK LETTER)",
        colors.HexColor("#991B1B"),
        [
            ("Invoice Number", "INV-2026-9021"),
            ("Invoice Date", (today - timedelta(days=10)).isoformat()),
            ("Bill To", "Acme Enterprise Corp"),
            ("Freight Services Total", "$14,850.00 USD"),
            ("Payment Terms", "Net 30"),
        ],
        ["Thank you for your business. Remit payment per invoice instructions."],
    )
    _draw_pdf_document(
        p2 / "compliance_doc_expired_coi.pdf",
        "ACORD 25 — CERTIFICATE OF LIABILITY INSURANCE",
        "Commercial General Liability Policy",
        colors.HexColor("#92400E"),
        [
            ("Insured Legal Name", "BrightScale Freight Systems LLC"),
            ("Policy Number", "GL-TX-9948210"),
            ("Effective Date", (today - timedelta(days=425)).isoformat()),
            ("Expiration Date", (today - timedelta(days=60)).isoformat()),
            ("Insurer", "Travelers Indemnity Co."),
            ("Address", "800 Congress Ave, Suite 450, Austin, TX 78701"),
        ],
        ["Authorized Representative: /s/ R. Patel (EXPIRED POLICY)"],
    )

    # 2B. EDGE CASE 1 RESUBMISSION — BrightScale Freight Systems LLC (US -> Approved)
    p2b = GENERATED_ROOT / "02b_edge1_brightscale_resubmit_us"
    p2b_form = {
        **p2_form,
        "legal_name": "BrightScale Freight Systems LLC",
        "trade_name": "BrightScale Logistics",
    }
    _write_json(p2b / "form.json", p2b_form)
    _draw_pdf_document(
        p2b / "bank_doc_bank_letter.pdf",
        "JPMORGAN CHASE BANK, N.A.",
        "Official Commercial Account Verification Letter",
        colors.HexColor("#0F4C81"),
        [
            ("Issue Date", (today - timedelta(days=12)).isoformat()),
            ("Account Holder Name", "BrightScale Freight Systems LLC"),
            ("Bank Name", "JPMorgan Chase Bank, N.A."),
            ("ABA Routing Number", "021000021"),
            ("Account Number", "4490128374"),
            ("Registered Address", "800 Congress Ave, Suite 450, Austin, TX 78701"),
            ("Account Status", "Active — Commercial Checking"),
        ],
        ["Authorized Officer: /s/ D. Morales, Treasury Services"],
    )
    _draw_pdf_document(
        p2b / "compliance_doc_renewed_coi.pdf",
        "ACORD 25 — CERTIFICATE OF LIABILITY INSURANCE",
        "Renewed Commercial General Liability Policy",
        colors.HexColor("#065F46"),
        [
            ("Insured Legal Name", "BrightScale Freight Systems LLC"),
            ("Policy Number", "GL-TX-9948210-R2"),
            ("Effective Date", (today - timedelta(days=15)).isoformat()),
            ("Expiration Date", (today + timedelta(days=350)).isoformat()),
            ("Insurer", "Travelers Indemnity Co."),
            ("Address", "800 Congress Ave, Suite 450, Austin, TX 78701"),
        ],
        ["Authorized Representative: /s/ R. Patel"],
    )
    _draw_pdf_document(
        p2b / "dba_doc_registration.pdf",
        "TEXAS SECRETARY OF STATE — ASSUMED NAME CERTIFICATE",
        "Certificate of Filing (DBA / Trade Name Registration)",
        colors.HexColor("#3730A3"),
        [
            ("Legal Entity Name", "BrightScale Freight Systems LLC"),
            ("Assumed / Trade Name (DBA)", "BrightScale Logistics"),
            ("EIN", "84-3920174"),
            ("Filing Date", (today - timedelta(days=500)).isoformat()),
            ("Jurisdiction", "State of Texas, USA"),
        ],
        ["Certified Filing Record — Texas SOS"],
    )

    # 3. EDGE CASE 2 — Summit Advisory LLC (US -> Rejected: Duplicate Bank + Personal Holder)
    p3 = GENERATED_ROOT / "03_edge2_summit_fraud_us"
    p3_form = {
        "legal_name": "Summit Advisory LLC",
        "trade_name": None,
        "entity_type": "llc",
        "jurisdiction": "US",
        "eu_country_code": None,
        "registered_address": "1201 Market Street, Suite 900, Wilmington, DE 19801, USA",
        "contact_name": "Marcus Carter",
        "contact_email": "billing@summitadvisory.co",
        "tax_id": "82-5103948",
        "secondary_tax_id": None,
        "bank_account_holder_name": "Carter Personal Holdings",
        "bank_name": "JPMorgan Chase Bank, N.A.",
        "bank_routing_code": "021000021",
        "bank_account_number": "88401928374",  # Collides with seeded BlueRidge Consulting Inc.!
        "submission_date": today.isoformat(),
    }
    _write_json(p3 / "form.json", p3_form)
    _draw_pdf_document(
        p3 / "tax_doc_w9.pdf",
        "DEPARTMENT OF THE TREASURY — IRS FORM W-9",
        "Request for Taxpayer Identification Number and Certification",
        colors.HexColor("#1F2937"),
        [
            ("Name (as shown on income tax return)", "Summit Advisory LLC"),
            ("Federal Tax Classification", "Limited Liability Company (LLC)"),
            ("Employer Identification Number (EIN)", "82-5103948"),
            ("Address", "1201 Market Street, Suite 900, Wilmington, DE 19801"),
            ("Signature Date", (today - timedelta(days=20)).isoformat()),
            ("Signatory", "Marcus Carter"),
        ],
        ["Signature: /s/ Marcus Carter"],
    )
    _draw_pdf_document(
        p3 / "bank_doc_bank_letter.pdf",
        "JPMORGAN CHASE BANK, N.A.",
        "Account Verification Letter",
        colors.HexColor("#0F4C81"),
        [
            ("Issue Date", (today - timedelta(days=10)).isoformat()),
            ("Account Holder Name", "Carter Personal Holdings"),
            ("Bank Name", "JPMorgan Chase Bank, N.A."),
            ("ABA Routing Number", "021000021"),
            ("Account Number", "88401928374"),
            ("Account Type", "Individual / Personal Checking"),
        ],
        ["Authorized Officer: /s/ T. Brooks"],
    )
    _draw_pdf_document(
        p3 / "compliance_doc_coi.pdf",
        "ACORD 25 — CERTIFICATE OF LIABILITY INSURANCE",
        "Professional Liability Policy",
        colors.HexColor("#065F46"),
        [
            ("Insured Legal Name", "Summit Advisory LLC"),
            ("Policy Number", "PL-DE-771209"),
            ("Effective Date", (today - timedelta(days=30)).isoformat()),
            ("Expiration Date", (today + timedelta(days=335)).isoformat()),
            ("Address", "1201 Market Street, Suite 900, Wilmington, DE 19801"),
        ],
        ["Authorized Representative: /s/ J. Lin"],
    )

    # 4. EDGE CASE 3 — Kestrel Tech Solutions Pvt. Ltd. (IN -> Rejected: Embedded Personal PAN + German IBAN)
    p4 = GENERATED_ROOT / "04_edge3_kestrel_conflict_in"
    p4_form = {
        "legal_name": "Kestrel Tech Solutions Pvt. Ltd.",
        "trade_name": None,
        "entity_type": "private_limited",
        "jurisdiction": "IN",
        "eu_country_code": None,
        "registered_address": "14 MG Road, Indiranagar, Bengaluru 560038, India",
        "contact_name": "Vikram Rao",
        "contact_email": "accounts@kestreltech.in",
        "tax_id": kestrel_gstin,
        "secondary_tax_id": "AABCK7741D",
        "bank_account_holder_name": "Kestrel Tech Solutions Private Limited",
        "bank_name": "ICICI Bank Ltd",
        "bank_routing_code": "ICIC0000392",
        "bank_account_number": "039205008812",
        "submission_date": today.isoformat(),
    }
    _write_json(p4 / "form.json", p4_form)
    _draw_pdf_document(
        p4 / "tax_doc_gst_conflict.pdf",
        "GOVERNMENT OF INDIA — GOODS AND SERVICES TAX",
        "Form GST REG-06 | Registration Certificate",
        colors.HexColor("#7F1D1D"),
        [
            ("Legal Name of Business", "Rahul Khanna Trading"),
            ("GSTIN", conflict_personal_gstin),
            ("PAN", "BXYPK9182P"),
            ("Constitution of Business", "Proprietorship (Individual)"),
            ("Registration Status", "Active"),
            ("Date of Issue", (today - timedelta(days=200)).isoformat()),
            ("Address", "14 MG Road, Bengaluru 560038, India"),
        ],
        ["Verified GST Record — Conflict Fixture"],
    )
    _draw_pdf_document(
        p4 / "bank_doc_foreign_iban.pdf",
        "DEUTSCHE BANK AG — FRANKFURT",
        "International SEPA / IBAN Confirmation",
        colors.HexColor("#1E3A8A"),
        [
            ("Issue Date", (today - timedelta(days=25)).isoformat()),
            ("Account Holder Name", "Kestrel Tech Solutions Private Limited"),
            ("Bank Name", "Deutsche Bank AG"),
            ("BIC / SWIFT", "DEUTDEFF"),
            ("IBAN", "DE44500105175407324931"),
            ("Branch Location", "Frankfurt am Main, Germany"),
        ],
        ["Authorized Officer: /s/ H. Weber"],
    )
    _draw_pdf_document(
        p4 / "compliance_doc_iso.pdf",
        "BSI — ISO 27001 COMPLIANCE CERTIFICATE",
        "Information Security Certificate",
        colors.HexColor("#065F46"),
        [
            ("Certified Entity", "Kestrel Tech Solutions Pvt. Ltd."),
            ("GSTIN", kestrel_gstin),
            ("Issue Date", (today - timedelta(days=100)).isoformat()),
            ("Expiry Date", (today + timedelta(days=265)).isoformat()),
        ],
        ["Certificate ID: BSI-IS-44901"],
    )

    # 5. EDGE CASE 4 — Northstar Cloud Systems Inc. (US -> Pending: Scanned PNG + ABA Checksum Typo + Unsigned W-9)
    p5 = GENERATED_ROOT / "05_edge4_northstar_scanned_us"
    p5_form = {
        "legal_name": "Northstar Cloud Systems Inc.",
        "trade_name": None,
        "entity_type": "corporation",
        "jurisdiction": "US",
        "eu_country_code": None,
        "registered_address": "500 Terry A Francois Blvd, San Francisco, CA 94158, USA",
        "contact_name": "Priya Nair",
        "contact_email": "finance@northstarcloud.io",
        "tax_id": "88-6192045",
        "secondary_tax_id": None,
        "bank_account_holder_name": "Northstar Cloud Systems Incorporated",
        "bank_name": "Silicon Valley Commercial Bank",
        "bank_routing_code": "021000022",  # Intentional 1-digit ABA checksum typo!
        "bank_account_number": "7731902845",
        "submission_date": today.isoformat(),
    }
    _write_json(p5 / "form.json", p5_form)
    _draw_pdf_document(
        p5 / "tax_doc_w9_unsigned.pdf",
        "DEPARTMENT OF THE TREASURY — IRS FORM W-9",
        "Request for Taxpayer Identification Number and Certification",
        colors.HexColor("#374151"),
        [
            ("Name (as shown on income tax return)", "Northstar Cloud Systems Inc."),
            ("Federal Tax Classification", "C Corporation"),
            ("Employer Identification Number (EIN)", "88-6192045"),
            ("Address", "500 Terry A Francois Blvd, San Francisco, CA 94158"),
            ("Signature Date", ""),
            ("Signatory", "[UNSIGNED — SIGNATURE MISSING]"),
        ],
        ["Signature: ________________________ (Unsigned draft)"],
    )
    _draw_scanned_bank_letter_png(
        p5 / "bank_doc_scanned_letter.png",
        bank_name="SILICON VALLEY COMMERCIAL BANK",
        account_holder="Northstar Cloud Systems Incorporated",
        routing="021000021",
        account_number="7731902845",
        issue_date_str=(today - timedelta(days=25)).isoformat(),
        address="500 Terry A Francois Blvd, San Francisco, CA 94158",
    )
    _draw_pdf_document(
        p5 / "compliance_doc_coi.pdf",
        "ACORD 25 — CERTIFICATE OF LIABILITY INSURANCE",
        "Cyber & Commercial Liability Policy",
        colors.HexColor("#065F46"),
        [
            ("Insured Legal Name", "Northstar Cloud Systems Inc."),
            ("Policy Number", "CYB-CA-550192"),
            ("Effective Date", (today - timedelta(days=60)).isoformat()),
            ("Expiration Date", (today + timedelta(days=240)).isoformat()),
            ("Address", "500 Terry A Francois Blvd, San Francisco, CA 94158"),
        ],
        ["Authorized Representative: /s/ S. Park"],
    )

    manifest = {
        "generated_at": today.isoformat(),
        "scenarios": [
            {
                "id": "01_happy_path_meridian_in",
                "name": "Meridian Precision Components Pvt. Ltd.",
                "jurisdiction": "IN",
                "expected_decision": "Approved",
                "folder": str(p1),
            },
            {
                "id": "02_edge1_brightscale_pending_us",
                "name": "BrightScale Logistics (Initial Submission)",
                "jurisdiction": "US",
                "expected_decision": "Pending",
                "folder": str(p2),
            },
            {
                "id": "02b_edge1_brightscale_resubmit_us",
                "name": "BrightScale Freight Systems LLC (Resubmission)",
                "jurisdiction": "US",
                "expected_decision": "Approved",
                "folder": str(p2b),
            },
            {
                "id": "03_edge2_summit_fraud_us",
                "name": "Summit Advisory LLC",
                "jurisdiction": "US",
                "expected_decision": "Rejected",
                "folder": str(p3),
            },
            {
                "id": "04_edge3_kestrel_conflict_in",
                "name": "Kestrel Tech Solutions Pvt. Ltd.",
                "jurisdiction": "IN",
                "expected_decision": "Rejected",
                "folder": str(p4),
            },
            {
                "id": "05_edge4_northstar_scanned_us",
                "name": "Northstar Cloud Systems Inc.",
                "jurisdiction": "US",
                "expected_decision": "Pending",
                "folder": str(p5),
            },
        ],
    }
    _write_json(GENERATED_ROOT / "manifest.json", manifest)
    return manifest


if __name__ == "__main__":
    result = generate_all_fixtures()
    print(f"Generated {len(result['scenarios'])} vendor packets in {GENERATED_ROOT}")
