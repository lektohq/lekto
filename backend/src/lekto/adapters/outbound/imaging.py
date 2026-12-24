"""What the adapters that read images with Pillow share: an image as it looks on white paper
(PDFium's page images, OCRmyPDF's input), the size of the page an image makes (OCRmyPDF's
input, the PDF pages of an edit), and an image at the size a model takes (the language model's
page images, the vision model's).

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-images.md`."""

import re
from collections.abc import Iterable

from PIL import Image

from lekto.core.domain import media_types
from lekto.core.domain.errors import UnprocessableDocumentError
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.images import MAX_DOCUMENT_PIXELS
from lekto.core.ports.llm import model_image_size

A4_LONG_EDGE = 11.69  # inches
PLAUSIBLE_PAGE = (3.0, 17.0)  # long edge in inches: from a receipt to A3

# Modes with an alpha channel, straight or premultiplied (`RGBa`, `La`).
_ALPHA = ("RGBA", "LA", "PA", "RGBa", "La")


# How Pillow names the size of an image beyond its own limit: "Image size (200000000 pixels)
# exceeds limit of 178956970 pixels, could be decompression bomb DOS attack."
_BEYOND_PILLOW = re.compile(r"Image size \((\d+) pixels\) exceeds limit")


def check_pixels(image: Image.Image) -> None:
    """UnprocessableDocumentError unless `image` (a frame of it) has at most
    `MAX_DOCUMENT_PIXELS`: on what Pillow read of its header, before anything is decoded."""
    width, height = image.size
    if width * height > MAX_DOCUMENT_PIXELS:
        raise _too_large(width * height)


def image_unreadable(error: Exception) -> UnprocessableDocumentError:
    """Why Lekto cannot read a document's image, from what opening or loading it raised. One
    beyond Pillow's own limit (twice `Image.MAX_IMAGE_PIXELS`, about 179 megapixels), which
    Pillow refuses before `check_pixels` sees it, is too large like one beyond
    `MAX_DOCUMENT_PIXELS`, with the pixels Pillow names (`.knowledge/closed/image-too-large.md`);
    any other cannot be read."""
    if isinstance(error, Image.DecompressionBombError):
        named = _BEYOND_PILLOW.search(str(error))
        if named is not None:
            return _too_large(int(named.group(1)))
    return UnprocessableDocumentError(
        because(ReasonCode.IMAGE_UNREADABLE_DETAIL, detail=str(error))
    )


def _too_large(pixels: int) -> UnprocessableDocumentError:
    return UnprocessableDocumentError(
        because(
            ReasonCode.IMAGE_TOO_LARGE,
            pixels=-(-pixels // 1_000_000),  # rounded up
            max=MAX_DOCUMENT_PIXELS // 1_000_000,
        )
    )


_DECODERS = {
    media_types.JPEG: "JPEG",
    media_types.PNG: "PNG",
    media_types.TIFF: "TIFF",
    media_types.WEBP: "WEBP",
    media_types.ICO: "ICO",
}


def decoders(types: Iterable[str]) -> tuple[str, ...]:
    """Pillow's names of the decoders for images of these media types: an untrusted image is
    opened with them alone (`Image.open(..., formats=...)`)."""
    return tuple(_DECODERS[media_type] for media_type in types)


DOCUMENT_FORMATS = decoders(media_types.DOCUMENT_IMAGES)
"""The decoders a document's image is opened with."""


def flatten_on_white(image: Image.Image) -> Image.Image:
    """`image` on white: one with transparency (an alpha channel, or a palette with a
    transparent colour) becomes an RGB copy on white; any other is returned as it is."""
    if image.mode == "P" and "transparency" in image.info:
        image = image.convert("RGBA")
    if image.mode not in _ALPHA:
        return image
    if image.mode == "La":
        image = image.convert("LA")  # premultiplied grey by way of straight grey
    rgba = image if image.mode == "RGBA" else image.convert("RGBA")  # RGBA without a copy
    white = Image.new("RGB", rgba.size, "white")
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white


def at_model_size(image: Image.Image) -> Image.Image:
    """`image` at the size at which it goes to a model (`model_image_size`): itself if it is
    within, else scaled down. A bilevel one becomes grey first."""
    size = model_image_size(*image.size)
    if size == image.size:
        return image
    if image.mode == "1":
        image = image.convert("L")
    return image.resize(size, Image.Resampling.LANCZOS)


def in_plain_mode(image: Image.Image, *, palette: bool = False) -> Image.Image:
    """`image` as one bit, grey or RGB, and with `palette` also as a palette: itself if it is in
    one of them, an image of integers or floats as grey (`in_eight_bits`), any other (CMYK,
    YCbCr, LAB, HSV, and a palette without `palette`) as RGB."""
    if image.mode in ("1", "L", "RGB") or (palette and image.mode == "P"):
        return image
    if image.mode.startswith(("I", "F")):
        return in_eight_bits(image)
    return image.convert("RGB")


def in_eight_bits(image: Image.Image) -> Image.Image:
    """An image of integers or floats as grey of eight bits, scaled from the range its values
    are in: 16 bits for `I;16` (a scanner's grey), else the least of 0 to 1 (floats only), 0 to
    255 and 0 to 65535 that holds them, or up to the largest."""
    wide = image if image.mode in ("I", "F") else image.convert("I")
    if image.mode.startswith("I;16"):
        top = 65535.0
    else:
        highest = wide.getextrema()[1]  # one band: its least and its largest value
        assert isinstance(highest, int | float)
        ranges = (1.0, 255.0, 65535.0) if image.mode == "F" else (255.0, 65535.0)
        top = next((limit for limit in ranges if highest <= limit), highest)
    if top != 255.0:
        factor = 255.0 / top
        wide = wide.point(lambda value: value * factor)
    return wide.convert("L")


def image_dpi(size: tuple[int, int], stated: object) -> int:
    """The resolution for an image of `size` pixels that states `stated` (Pillow's `dpi`): the
    stated one if it gives a page within `PLAUSIBLE_PAGE`, else the one that makes its long edge
    that of A4."""
    long_edge = max(size)
    if isinstance(stated, tuple) and stated:
        resolution = min(float(value) for value in stated)
        if resolution > 0 and PLAUSIBLE_PAGE[0] <= long_edge / resolution <= PLAUSIBLE_PAGE[1]:
            return max(1, round(resolution))
    return max(1, round(long_edge / A4_LONG_EDGE))
