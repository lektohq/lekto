"""The WeasyPrint adapter passes the contract suite and sets what a mail holds: the head with
"E-Mail", sender, recipients, date, subject and attachments, then the HTML or the text. It
loads nothing from the network or the file system.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

from collections.abc import Iterator
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path

import pypdfium2
import pytest
from PIL import ImageFile

from lekto.adapters.outbound.weasyprint.renderer import _fetcher
from lekto.core.domain.errors import UnprocessableDocumentError
from lekto.core.domain.reasons import ReasonCode
from lekto.core.ports.mail_renderer import MailRenderer
from tests.contracts.mail_renderer import MailRendererContract
from tests.integration.services import default_mail_renderer
from tests.mails import PDF, PNG, plain_mail, rich_mail
from tests.webhook_receiver import LocalReceiver


@pytest.fixture(autouse=True)
def pillow_as_it_was() -> Iterator[None]:
    """Pillow reads a truncated image after a test as it did before: WeasyPrint, loaded into
    this process by a test, has Pillow accept one from then on."""
    before = ImageFile.LOAD_TRUNCATED_IMAGES
    yield
    ImageFile.LOAD_TRUNCATED_IMAGES = before


class TestWeasyPrintMailRenderer(MailRendererContract):
    @pytest.fixture
    def renderer(self) -> MailRenderer:
        return default_mail_renderer("de")


def _text(pdf: Path) -> str:
    document = pypdfium2.PdfDocument(str(pdf))
    try:
        return "\n".join(page.get_textpage().get_text_range() for page in document)
    finally:
        document.close()


async def _render(data: bytes, tmp_path: Path, locale: str = "de") -> str:
    mail, target = tmp_path / "mail.eml", tmp_path / "mail.pdf"
    mail.write_bytes(data)
    await default_mail_renderer(locale).render(mail, target)
    return _text(target)


async def test_the_head_and_the_html(tmp_path: Path) -> None:
    text = await _render(rich_mail(), tmp_path)
    for expected in (
        "E-MAIL",
        "Ihre Rechnung über 123,45 €",
        "Von Stadtwerke Musterstadt <rechnung@stadtwerke.example>",
        "An Erika Mustermann <erika@example.test>, ben@example.test",
        "Kopie Buchhaltung <buchhaltung@example.test>",
        "Datum 04.11.2026, 09:00 UTC",
        "Anhänge Rechnung 4711.pdf",
        "anbei die Rechnung über 123,45 €.",
    ):
        assert expected in text


async def test_a_plain_mail_in_english(tmp_path: Path) -> None:
    text = await _render(plain_mail(text="Line one\n\n> quoted line"), tmp_path, "en")
    assert "From Stadtwerke Musterstadt" in text
    assert "Date 2026-11-04 09:00 UTC" in text
    assert "> quoted line" in text


async def test_nothing_is_loaded_from_outside(tmp_path: Path) -> None:
    sheet = tmp_path / "outside.css"
    sheet.write_text('p::after { content: "LEAK" }')  # shows when the file is read
    async with LocalReceiver() as receiver:
        html = (
            "<html><body><p>Tracked</p>"
            f'<img src="{receiver.url}/pixel.png">'
            f'<link rel="stylesheet" href="{receiver.url}/style.css">'
            f'<link rel="stylesheet" href="{sheet.as_uri()}">'
            '<img src="file:///etc/hostname"></body></html>'
        )
        text = await _render(rich_mail(html), tmp_path)
        assert "Tracked" in text
        assert "LEAK" not in text
        assert receiver.hits("/pixel.png") == 0
        assert receiver.hits("/style.css") == 0


@pytest.mark.parametrize(
    "url", ["file:///etc/hostname", "FILE:///etc/hostname", "http://example.test/style.css"]
)
def test_the_fetcher_refuses_what_is_not_in_the_mail(url: str) -> None:
    with pytest.raises(ValueError, match="only pictures of the mail"):
        _fetcher(()).fetch(url)


async def test_what_is_not_taken_is_named(tmp_path: Path) -> None:
    message = EmailMessage()
    message["From"] = "a@example.test"
    message["Date"] = "Wed, 04 Nov 2026 10:00:00 +0100"
    message["Subject"] = "Unterlagen"
    message.set_content("Anbei.")
    message.add_attachment(PDF, maintype="application", subtype="pdf", filename="Vertrag.pdf")
    message.add_attachment(b"PK\x03\x04", maintype="application", subtype="zip", filename="x.zip")
    message.add_attachment(PNG, maintype="image", subtype="png", filename="logo.png")
    text = await _render(bytes(message), tmp_path)
    assert "Anhänge Vertrag.pdf" in text
    assert "Nicht übernommen x.zip" in text
    assert "logo.png" not in text


async def test_a_mail_that_takes_too_long_to_set_is_stopped(tmp_path: Path) -> None:
    """The child process is killed after the time limit."""
    mail, target = tmp_path / "mail.eml", tmp_path / "mail.pdf"
    mail.write_bytes(plain_mail())
    renderer = default_mail_renderer("de", mail_render_timeout=timedelta(milliseconds=20))
    with pytest.raises(UnprocessableDocumentError) as raised:
        await renderer.render(mail, target)
    assert raised.value.reason.code is ReasonCode.MAIL_TOO_COMPLEX
    assert not target.exists()
