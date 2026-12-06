"""Making a contact's logo from an image.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-ports.md`."""

from typing import Protocol

LOGO_SIZE = 128
"""Pixels a logo fits into, square."""
MAX_PIXELS = 4096 * 4096
"""Pixels of an image a logo is made from at most (64 MB decoded as RGBA)."""
MAX_ICON_ENTRIES = 64
"""Pictures of an ICO a logo is made from at most."""
MAX_DOCUMENT_PIXELS = 120_000_000
"""Pixels of an image a document is (or a page of it) at most; the adapters check it before they
decode."""


class ImageNormaliser(Protocol):
    """Reads a raster image and makes it a logo. First adapter: Pillow.

    The image comes from an admin or from a website (`LogoFetcher`): adapters read only the
    kinds named below, check its size before they decode it, and run outside the event loop (in
    a thread)."""

    async def normalise(self, data: bytes) -> bytes:
        """`data`, a PNG, JPEG, WebP or ICO image (of an ICO its largest picture), scaled down
        to fit `LOGO_SIZE` pixels square keeping its proportions, as WebP keeping its
        transparency; a smaller one keeps its size. UnsupportedMediaTypeError for another kind
        (SVG among them); ImageError if it cannot be read or would be too large decoded (more
        than `MAX_PIXELS`, an ICO with more than `MAX_ICON_ENTRIES` pictures)."""
        ...
