"""The PDF library and the configured Chinese font work together (CRM-TASK-145).

A missing font file must fail here, not skip: without it no quotation PDF can be
generated. Machines without the Debian package set PDF_FONT_PATH to a CJK font.
"""

from io import BytesIO

from fpdf import FPDF
from pypdf import PdfReader

from app.config import Settings, settings

LINES = ["报价单 QUOTATION", "拆除旧屋顶并清运 420.00 m²", "总计 Total RM 38,880.00"]


def test_configured_font_makes_a_chinese_pdf_that_reads_back():
    """Criterion 4: Chinese, English and m² come back unchanged."""
    pdf = FPDF()
    # Font 0 of the collection: the proportional face, not the monospaced one.
    pdf.add_font("cjk", fname=settings.pdf_font_path, collection_font_number=0)
    pdf.set_font("cjk", size=12)
    pdf.add_page()
    for line in LINES:
        pdf.cell(0, 8, line, new_x="LMARGIN", new_y="NEXT")

    # Text without a glyph still reads back but prints as an empty box.
    missing = {ch for line in LINES for ch in line if ord(ch) not in pdf.fonts["cjk"].cmap}
    assert missing == set()

    pages = PdfReader(BytesIO(bytes(pdf.output()))).pages
    assert len(pages) == 1
    assert pages[0].extract_text().splitlines() == LINES


def test_font_path_defaults_to_the_debian_package_and_can_be_overridden(monkeypatch):
    """Criterion 3: the default location, and the environment variable."""
    monkeypatch.delenv("PDF_FONT_PATH", raising=False)
    packaged = "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"
    assert Settings(_env_file=None).pdf_font_path == packaged

    monkeypatch.setenv("PDF_FONT_PATH", "/fonts/other.ttc")
    assert Settings(_env_file=None).pdf_font_path == "/fonts/other.ttc"
