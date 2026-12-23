"""Contracts of the processing ports: OCR, parser, page renderer, text locator, code reader,
metadata reader, page composer. The samples are in `tests/samples` (`builders.SAMPLES`, see
`make_samples.py`)."""

import json
from pathlib import Path

import pytest

from lekto.core.domain import media_types
from lekto.core.domain.codes import giro_code
from lekto.core.domain.editing import PagePick
from lekto.core.domain.errors import LanguageModelError, UnprocessableDocumentError
from lekto.core.domain.locations import Location
from lekto.core.ports.codes import CodeReader
from lekto.core.ports.composer import PageComposer, PageSource
from lekto.core.ports.llm import MODEL_IMAGE_EDGE, MODEL_IMAGE_PIXELS
from lekto.core.ports.locator import TextLocator
from lekto.core.ports.metadata import MetadataReader
from lekto.core.ports.ocr import Ocr, VisionPages
from lekto.core.ports.pages import PageRenderer
from lekto.core.ports.parser import DocumentParser
from tests.builders import SAMPLES
from tests.mails import plain_mail


class OcrContract:
    """Needs the fixtures `ocr` (without a vision language model), `vision_ocr` (with one
    that reads every page) and `failing_vision_ocr` (with one that cannot read)."""

    @pytest.mark.parametrize(
        ("sample", "media_type"),
        [
            ("scan.pdf", media_types.PDF),
            ("text.pdf", media_types.PDF),
            ("photo.jpg", media_types.JPEG),
            ("screenshot.png", media_types.PNG),
        ],
    )
    async def test_makes_an_archive_pdf(
        self, ocr: Ocr, tmp_path: Path, sample: str, media_type: str
    ) -> None:
        target = tmp_path / "archive.pdf"
        result = await ocr.make_archive(SAMPLES / sample, target, media_type=media_type)
        assert target.read_bytes().startswith(b"%PDF-")
        assert result.pages == 1
        assert result.engine
        assert sorted(path.name for path in tmp_path.iterdir()) == ["archive.pdf"]

    async def test_tells_how_well_it_read_the_pages_it_recognised(
        self, ocr: Ocr, tmp_path: Path
    ) -> None:
        target = tmp_path / "archive.pdf"
        scan = await ocr.make_archive(SAMPLES / "scan.pdf", target, media_type=media_types.PDF)
        (reading,) = scan.readings
        assert reading.page == 1
        assert reading.words > 0
        assert 0 <= reading.unsure <= reading.words
        # The words, where it gives them, are those of the pages it recognised.
        assert {page.page for page in scan.words} <= {1}
        # A page with text of its own is not recognised again.
        text = await ocr.make_archive(SAMPLES / "text.pdf", target, media_type=media_types.PDF)
        assert text.readings == ()
        assert text.words == ()

    async def test_replaces_the_target(self, ocr: Ocr, tmp_path: Path) -> None:
        target = tmp_path / "archive.pdf"
        target.write_bytes(b"old")
        await ocr.make_archive(SAMPLES / "scan.pdf", target, media_type=media_types.PDF)
        assert target.read_bytes().startswith(b"%PDF-")

    async def test_a_damaged_file_is_unprocessable(self, ocr: Ocr, tmp_path: Path) -> None:
        target = tmp_path / "archive.pdf"
        with pytest.raises(UnprocessableDocumentError):
            await ocr.make_archive(SAMPLES / "damaged.pdf", target, media_type=media_types.PDF)
        assert list(tmp_path.iterdir()) == []

    async def test_without_a_vision_model_it_cannot_read_with_one(
        self, ocr: Ocr, tmp_path: Path
    ) -> None:
        assert ocr.vision is None
        for pages in (VisionPages.RECOGNISED, VisionPages.EVERY):
            with pytest.raises(ValueError, match="no vision language model"):
                await ocr.make_archive(
                    SAMPLES / "scan.pdf",
                    tmp_path / "archive.pdf",
                    media_type=media_types.PDF,
                    vision=pages,
                )
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize(
        ("sample", "media_type"),
        [("text.pdf", media_types.PDF), ("photo.jpg", media_types.JPEG)],
    )
    async def test_the_vision_model_reads_every_page(
        self, vision_ocr: Ocr, tmp_path: Path, sample: str, media_type: str
    ) -> None:
        """Also a page with text of its own: a person asked for the model."""
        assert vision_ocr.vision is not None
        target = tmp_path / "archive.pdf"
        result = await vision_ocr.make_archive(
            SAMPLES / sample, target, media_type=media_type, vision=VisionPages.EVERY
        )
        assert target.read_bytes().startswith(b"%PDF-")
        assert result.vision is not None
        assert result.vision.model == vision_ocr.vision.model
        assert result.vision.endpoint == vision_ocr.vision.endpoint
        assert result.vision.prompt
        assert len(result.vision.calls) >= result.pages
        assert [reading.page for reading in result.readings] == list(range(1, result.pages + 1))
        # The model gives no confidences: its words are sure, but those it could not read.
        assert [page.page for page in result.words] == list(range(1, result.pages + 1))
        words = [word for page in result.words for word in page.words]
        assert words
        assert all(word.unsure == ("[unreadable]" in word.text) for word in words)
        assert all(reading.content is not None for reading in result.readings)
        assert sorted(path.name for path in tmp_path.iterdir()) == ["archive.pdf"]

    async def test_the_vision_model_reads_what_ocr_reads(
        self, vision_ocr: Ocr, tmp_path: Path
    ) -> None:
        """In Tesseract's place: a scan, not a page with text of its own."""
        target = tmp_path / "archive.pdf"
        text = await vision_ocr.make_archive(
            SAMPLES / "text.pdf", target, media_type=media_types.PDF, vision=VisionPages.RECOGNISED
        )
        assert text.vision is None
        assert text.readings == ()
        assert text.words == ()
        scan = await vision_ocr.make_archive(
            SAMPLES / "scan.pdf", target, media_type=media_types.PDF, vision=VisionPages.RECOGNISED
        )
        assert scan.vision is not None
        assert [reading.page for reading in scan.readings] == [1]
        assert [page.page for page in scan.words] == [1]
        assert sorted(path.name for path in tmp_path.iterdir()) == ["archive.pdf"]

    @pytest.mark.parametrize("pages", [VisionPages.RECOGNISED, VisionPages.EVERY])
    async def test_a_vision_model_that_cannot_read_fails_the_archive(
        self, failing_vision_ocr: Ocr, tmp_path: Path, pages: VisionPages
    ) -> None:
        """With LanguageModelError and nothing left behind: who asked decides what follows
        (`OcrNode`: Tesseract's reading stays, or the run fails)."""
        target = tmp_path / "archive.pdf"
        with pytest.raises(LanguageModelError):
            await failing_vision_ocr.make_archive(
                SAMPLES / "scan.pdf", target, media_type=media_types.PDF, vision=pages
            )
        assert list(tmp_path.iterdir()) == []


class ParserContract:
    """Needs the fixture `parser`."""

    async def test_writes_text_and_structure(self, parser: DocumentParser, tmp_path: Path) -> None:
        text, structure = tmp_path / "content.txt", tmp_path / "content.json"
        result = await parser.parse(SAMPLES / "text.pdf", text=text, structure=structure)
        assert text.read_text(encoding="utf-8").strip()
        assert isinstance(json.loads(structure.read_text(encoding="utf-8")), dict)
        assert result.pages == 1
        assert result.parser
        assert sorted(path.name for path in tmp_path.iterdir()) == ["content.json", "content.txt"]

    async def test_a_damaged_file_is_unprocessable(
        self, parser: DocumentParser, tmp_path: Path
    ) -> None:
        with pytest.raises(UnprocessableDocumentError):
            await parser.parse(
                SAMPLES / "damaged.pdf",
                text=tmp_path / "content.txt",
                structure=tmp_path / "content.json",
            )
        assert list(tmp_path.iterdir()) == []


class PageRendererContract:
    """Needs the fixture `page_renderer`."""

    @pytest.mark.parametrize(
        ("sample", "media_type"),
        [("scan.pdf", media_types.PDF), ("photo.jpg", media_types.JPEG)],
    )
    async def test_renders_every_page_and_the_preview_as_webp(
        self, page_renderer: PageRenderer, tmp_path: Path, sample: str, media_type: str
    ) -> None:
        rendered = await page_renderer.render_pages(
            SAMPLES / sample, media_type=media_type, target=tmp_path
        )
        assert rendered.pages >= 1 and rendered.renderer
        expected = {f"{number}.webp" for number in range(1, rendered.pages + 1)} | {"preview.webp"}
        assert {path.name for path in tmp_path.iterdir()} == expected
        for path in tmp_path.iterdir():
            data = path.read_bytes()
            assert data[:4] == b"RIFF" and data[8:12] == b"WEBP", path.name

    async def test_a_damaged_pdf_is_unprocessable(
        self, page_renderer: PageRenderer, tmp_path: Path
    ) -> None:
        with pytest.raises(UnprocessableDocumentError):
            await page_renderer.render_pages(
                SAMPLES / "damaged.pdf", media_type=media_types.PDF, target=tmp_path
            )
        assert list(tmp_path.iterdir()) == []

    async def test_a_page_image_goes_to_a_model_as_a_jpeg_at_its_size(
        self, page_renderer: PageRenderer, tmp_path: Path
    ) -> None:
        await page_renderer.render_pages(
            SAMPLES / "scan.pdf", media_type=media_types.PDF, target=tmp_path
        )
        page = (tmp_path / "1.webp").read_bytes()
        image = await page_renderer.model_image(page, page=1)
        assert (image.page, image.media_type) == (1, media_types.JPEG)
        assert image.data[:3] == b"\xff\xd8\xff"
        # An A4 page at the page width is larger than a model takes: scaled down to its
        # pixels, no further, and upright as the page.
        assert max(image.width, image.height) <= MODEL_IMAGE_EDGE
        assert 0.99 * MODEL_IMAGE_PIXELS < image.width * image.height <= MODEL_IMAGE_PIXELS
        assert 1.3 < image.height / image.width < 1.5

    async def test_what_is_no_page_image_is_unprocessable(
        self, page_renderer: PageRenderer
    ) -> None:
        with pytest.raises(UnprocessableDocumentError):
            await page_renderer.model_image(b"no image", page=1)


class TextLocatorContract:
    """Needs the fixture `text_locator`, which knows `text.pdf`: one page with the lines
    "Rechnung Nummer 4711", "Lekto Testdokument" and "Betrag 123,45 EUR"."""

    @staticmethod
    def on_the_page(location: Location) -> None:
        assert location.page == 1
        assert location.boxes
        for box in location.boxes:
            assert box.width > 0 and box.height > 0
            assert box.x + box.width <= 1 and box.y + box.height <= 1

    async def test_finds_a_quote_with_page_and_box(self, text_locator: TextLocator) -> None:
        (places,) = await text_locator.locate(SAMPLES / "text.pdf", ["Betrag 123,45 EUR"])
        (place,) = places
        self.on_the_page(place)
        assert len(place.boxes) == 1

    async def test_case_spacing_and_line_breaks_do_not_matter(
        self, text_locator: TextLocator
    ) -> None:
        spaced, broken = await text_locator.locate(
            SAMPLES / "text.pdf", ["betrag   123,45 eur", "Testdokument\nBetrag"]
        )
        assert len(spaced) == 1
        (place,) = broken
        self.on_the_page(place)
        assert len(place.boxes) == 2  # one per line
        assert place.boxes[0].y < place.boxes[1].y

    async def test_markdown_marks_do_not_hide_a_quote(self, text_locator: TextLocator) -> None:
        (places,) = await text_locator.locate(SAMPLES / "text.pdf", ["**Betrag** | 123,45 EUR"])
        assert len(places) == 1

    async def test_one_answer_per_text_in_order(self, text_locator: TextLocator) -> None:
        second, missing, first = await text_locator.locate(
            SAMPLES / "text.pdf", ["Lekto Testdokument", "Kündigung", "Rechnung Nummer 4711"]
        )
        assert missing == ()
        assert first[0].boxes[0].y < second[0].boxes[0].y  # the first line is higher up

    async def test_no_texts_no_answers(self, text_locator: TextLocator) -> None:
        assert await text_locator.locate(SAMPLES / "damaged.pdf", []) == []

    async def test_a_damaged_pdf_is_unprocessable(self, text_locator: TextLocator) -> None:
        with pytest.raises(UnprocessableDocumentError):
            await text_locator.locate(SAMPLES / "damaged.pdf", ["Betrag"])


class CodeReaderContract:
    """Needs the fixture `code_reader`, which finds the GiroCode of `codes.pdf`."""

    async def test_reads_a_giro_code_with_its_place(self, code_reader: CodeReader) -> None:
        reading = await code_reader.read_codes(SAMPLES / "codes.pdf")
        assert reading.reader
        assert reading.pages == 1
        giro = next(code for code in reading.codes if code.text.startswith("BCD"))
        assert (giro.page, giro.format) == (1, "QR Code")
        transfer = giro_code(giro.text)
        assert transfer is not None
        assert (transfer.name, transfer.iban) == ("Lekto Test GmbH", "DE89370400440532013000")
        # At the bottom right of the page.
        assert giro.box.x > 0.5 and giro.box.y > 0.5
        assert giro.box.width > 0 and giro.box.height > 0

    async def test_a_damaged_pdf_is_unprocessable(self, code_reader: CodeReader) -> None:
        with pytest.raises(UnprocessableDocumentError):
            await code_reader.read_codes(SAMPLES / "damaged.pdf")


class MetadataReaderContract:
    """Needs the fixture `metadata_reader`."""

    async def test_reads_a_pdf(self, metadata_reader: MetadataReader) -> None:
        metadata = await metadata_reader.read_metadata(SAMPLES / "text.pdf")
        assert (metadata.format, metadata.pages) == ("PDF", 1)
        assert metadata.pdf_version

    async def test_reads_an_image(self, metadata_reader: MetadataReader) -> None:
        metadata = await metadata_reader.read_metadata(SAMPLES / "photo.jpg")
        assert metadata.format == "JPEG"
        assert metadata.width and metadata.height

    async def test_reads_a_mail(self, metadata_reader: MetadataReader, tmp_path: Path) -> None:
        mail = tmp_path / "mail.eml"
        mail.write_bytes(plain_mail())
        metadata = await metadata_reader.read_metadata(mail)
        assert metadata.format == "E-Mail"

    @pytest.mark.parametrize("name", ["damaged.pdf", "unsupported.docx"])
    async def test_what_it_cannot_read_is_unprocessable(
        self, metadata_reader: MetadataReader, name: str
    ) -> None:
        with pytest.raises(UnprocessableDocumentError):
            await metadata_reader.read_metadata(SAMPLES / name)


SCAN = PageSource(SAMPLES / "scan.pdf", media_types.PDF)
PHOTO = PageSource(SAMPLES / "photo.jpg", media_types.JPEG)


class PageComposerContract:
    """Needs the fixture `page_composer`."""

    async def test_counts_the_pages_of_a_pdf_and_an_image(
        self, page_composer: PageComposer
    ) -> None:
        assert await page_composer.count_pages(SCAN) == 1
        assert await page_composer.count_pages(PHOTO) == 1

    async def test_puts_pages_of_pdfs_and_images_together(
        self, page_composer: PageComposer, tmp_path: Path
    ) -> None:
        target = tmp_path / "part.pdf"
        picks = [PagePick(1, 1), PagePick(0, 1, rotate=90)]
        await page_composer.compose([SCAN, PHOTO], {target: picks})
        assert target.read_bytes().startswith(b"%PDF-")
        assert await page_composer.count_pages(PageSource(target, media_types.PDF)) == 2
        assert sorted(path.name for path in tmp_path.iterdir()) == ["part.pdf"]

    async def test_makes_every_part_of_the_same_sources(
        self, page_composer: PageComposer, tmp_path: Path
    ) -> None:
        """A page may stand in several of them."""
        pages = {
            "first.pdf": [PagePick(0, 1)],
            "second.pdf": [PagePick(1, 1), PagePick(0, 1), PagePick(0, 1)],
            "third.pdf": [PagePick(1, 1)],
        }
        parts = {tmp_path / name: picks for name, picks in pages.items()}
        await page_composer.compose([SCAN, PHOTO], parts)
        assert {
            path.name: await page_composer.count_pages(PageSource(path, media_types.PDF))
            for path in tmp_path.iterdir()
        } == {name: len(picks) for name, picks in pages.items()}

    async def test_every_file_is_new(self, page_composer: PageComposer, tmp_path: Path) -> None:
        first, second = tmp_path / "first.pdf", tmp_path / "second.pdf"
        await page_composer.compose([SCAN], {first: [PagePick(0, 1)]})
        await page_composer.compose([SCAN], {second: [PagePick(0, 1)]})
        assert first.read_bytes() != second.read_bytes()

    async def test_a_page_a_source_does_not_have_is_an_error(
        self, page_composer: PageComposer, tmp_path: Path
    ) -> None:
        target = tmp_path / "part.pdf"
        for pick in (PagePick(0, 2), PagePick(1, 1)):
            with pytest.raises(ValueError):
                await page_composer.compose([SCAN], {target: [pick]})
        assert not target.exists()

    async def test_a_damaged_file_is_unprocessable(
        self, page_composer: PageComposer, tmp_path: Path
    ) -> None:
        damaged = PageSource(SAMPLES / "damaged.pdf", media_types.PDF)
        with pytest.raises(UnprocessableDocumentError):
            await page_composer.count_pages(damaged)
        with pytest.raises(UnprocessableDocumentError):
            await page_composer.compose([damaged], {tmp_path / "part.pdf": [PagePick(0, 1)]})
