"""The layout text of a mail Lekto set as a PDF: Nimbus Sans sets `ff` and `ffi` as one glyph,
and the parser keeps all their letters."""

from pathlib import Path

import pypdfium2

from lekto.adapters.outbound.pdfium import LayoutParser
from lekto.adapters.outbound.pdfium.chars import Geometry, page_chars
from lekto.adapters.outbound.pdfium.library import LOCK
from lekto.adapters.outbound.weasyprint import WeasyPrintMailRenderer
from tests.builders import DEFAULT_SETTINGS
from tests.mails import plain_mail


async def test_the_ligatures_of_a_mail_keep_their_letters(tmp_path: Path) -> None:
    mail, pdf = tmp_path / "mail.eml", tmp_path / "mail.pdf"
    mail.write_bytes(plain_mail("Muster Schifffahrt", "Kaffee offen, Effizienz und Rabatt"))
    renderer = WeasyPrintMailRenderer("de", timeout=DEFAULT_SETTINGS.mail_render_timeout)
    await renderer.render(mail, pdf)
    text = tmp_path / "content.txt"
    await LayoutParser().parse(pdf, text=text, structure=tmp_path / "content.json")
    content = text.read_text(encoding="utf-8")
    assert "Muster Schifffahrt" in content and "Kaffee offen, Effizienz und Rabatt" in content
    assert "ff" in _glyphs(pdf)  # the font set the ligature


def _glyphs(pdf: Path) -> set[str]:
    """What the glyphs on the first page spell, one by one."""
    with LOCK:
        document = pypdfium2.PdfDocument(pdf)
        try:
            page = document[0]
            upright, _ = page_chars(page.get_textpage(), Geometry.of(page))
            return {char.text for char in upright}
        finally:
            document.close()
