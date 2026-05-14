"""Generate the small acroform PDFs used by forms tests.

Run once (manually or as part of plan execution); commit the resulting PDFs.

Usage:
    cd backend && uv run python tests/fixtures/generate_test_pdfs.py

WARNING: ReportLab embeds /CreationDate and /ModDate timestamps in the
output, so re-running this script produces a binary-different PDF on
every run even when the page content is identical. The committed
blank.pdf is intentionally static — do NOT regenerate and commit unless
the form contents actually change.
"""
from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas


HERE = Path(__file__).resolve().parent
TEST_OFFER_DIR = HERE / "forms" / "test_offer"


def _make_test_offer_pdf() -> bytes:
    TEST_OFFER_DIR.mkdir(parents=True, exist_ok=True)
    target = TEST_OFFER_DIR / "blank.pdf"

    c = canvas.Canvas(str(target), pagesize=LETTER)
    c.setFont("Helvetica", 12)
    c.drawString(72, 740, "TEST OFFER FORM (synthetic — for tests only)")
    c.drawString(72, 710, "Buyer name:")
    c.acroForm.textfield(name="buyer_name", x=200, y=706, width=300, height=18, fontSize=12)
    c.drawString(72, 680, "Property address:")
    c.acroForm.textfield(name="property_address", x=200, y=676, width=300, height=18, fontSize=12)
    c.drawString(72, 650, "Purchase price:")
    c.acroForm.textfield(name="purchase_price", x=200, y=646, width=200, height=18, fontSize=12)
    c.drawString(72, 620, "Year built:")
    c.acroForm.textfield(name="year_built", x=200, y=616, width=200, height=18, fontSize=12)
    c.drawString(72, 590, "County:")
    c.acroForm.textfield(name="county", x=200, y=586, width=200, height=18, fontSize=12)
    c.save()
    return target.read_bytes()


if __name__ == "__main__":
    _make_test_offer_pdf()
    print(f"wrote {TEST_OFFER_DIR / 'blank.pdf'}")
