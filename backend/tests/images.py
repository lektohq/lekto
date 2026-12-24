"""Images for the tests whose size, not their content, matters."""

import struct
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from PIL import Image

import lekto.adapters.outbound.imaging
from lekto.core.ports.images import MAX_DOCUMENT_PIXELS


@contextmanager
def undecoded() -> Iterator[None]:
    """Nothing in the block decodes an image: Pillow asks for no decoder, which it does at one
    place for every format."""
    asked: list[object] = []

    def decoder(mode: str, name: str, *_: object) -> None:
        asked.append(name)
        raise OSError(f"decoder {name} asked for")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Image, "_getdecoder", decoder)
        yield
    assert asked == []


def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def png_claiming(width: int, height: int, *, decoy: bool = False) -> bytes:
    """A PNG whose header claims `width` by `height` grey pixels, with a few bytes of data after
    it: Pillow opens it, and only decoding it fails. `decoy`: a first header of one pixel before
    the real one (Pillow takes the last)."""

    def header(wide: int, high: int) -> bytes:
        return _chunk(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, 0, 0, 0, 0))

    first = header(1, 1) if decoy else b""
    data = _chunk(b"IDAT", zlib.compress(b"\x00" * 64))
    return b"\x89PNG\r\n\x1a\n" + first + header(width, height) + data + _chunk(b"IEND", b"")


def stated_png(path: Path, width: int, height: int) -> Path:
    """`png_claiming` as a file."""
    path.write_bytes(png_claiming(width, height))
    return path


def over_the_document_limit(path: Path) -> Path:
    """A PNG that states one row more than a document's image may have."""
    width = 10_000
    return stated_png(path, width, MAX_DOCUMENT_PIXELS // width + 1)


def icon_of(*pictures: bytes, side: int = 16) -> bytes:
    """An ICO holding `pictures` as they are; its directory says `side` by `side` pixels for
    each, whatever they are."""
    offset = 6 + 16 * len(pictures)
    directory = struct.pack("<HHH", 0, 1, len(pictures))
    for picture in pictures:
        edge = side % 256  # 256 is written as 0
        directory += struct.pack("<BBBBHHII", edge, edge, 0, 0, 1, 32, len(picture), offset)
        offset += len(picture)
    return directory + b"".join(pictures)


def bomb_on_page_two(path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A TIFF whose second page is over Pillow's own limit, lowered here."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 20_000)
    return _two_pages(path, (300, 300))


def too_large_on_page_two(path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A TIFF whose second page has 1.1 megapixels, over the limit lowered here to one."""
    monkeypatch.setattr(lekto.adapters.outbound.imaging, "MAX_DOCUMENT_PIXELS", 1_000_000)
    return _two_pages(path, (1100, 1000))


def _two_pages(path: Path, second: tuple[int, int]) -> Path:
    Image.new("L", (100, 100), 255).save(
        path,
        save_all=True,
        append_images=[Image.new("L", second, 255)],
        compression="tiff_lzw",  # a compressed page, which Pillow checks
    )
    return path
