"""The layout text of an archive OCRmyPDF made from a scan: the parser reads the text layer OCR
put on it. Skips if the OCR programs are not installed (the devcontainer has them)."""

from datetime import timedelta
from pathlib import Path

from lekto.core.domain import media_types
from tests import probes
from tests.builders import SAMPLES
from tests.integration.services import default_parser, ocr_engine
from tests.samples.make_samples import LINES

pytestmark = probes.requires_ocr


async def test_the_text_layer_of_a_scan_is_read_line_by_line(tmp_path: Path) -> None:
    archive = tmp_path / "archive.pdf"
    engine = ocr_engine(ocr_timeout=timedelta(minutes=2))
    await engine.make_archive(SAMPLES / "scan.pdf", archive, media_type=media_types.PDF)
    text = tmp_path / "content.txt"
    result = await default_parser().parse(archive, text=text, structure=tmp_path / "s.json")
    assert [line.strip() for line in text.read_text(encoding="utf-8").splitlines() if line] == LINES
    assert result.pages == 1
