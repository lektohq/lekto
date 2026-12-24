"""The files of parts put together of pages, one PDF each: `EditingService` makes them as a person
arranged the pages, `services.separating` of what lies between the sheets of a stack."""

import asyncio
from collections.abc import Sequence
from pathlib import Path

from lekto.core.domain.editing import PagePick
from lekto.core.ports.composer import PageComposer, PageSource
from lekto.core.services.pipeline import IncomingFile


async def compose_parts(
    composer: PageComposer,
    sources: Sequence[PageSource],
    parts: Sequence[Sequence[PagePick]],
    work: Path,
) -> list[IncomingFile]:
    """The file of each of `parts`, made of pages of `sources`, in the folder `work`."""
    files = [work / f"part-{number}.pdf" for number in range(1, len(parts) + 1)]
    await composer.compose(sources, dict(zip(files, parts, strict=True)))
    return [await asyncio.to_thread(IncomingFile.of, file) for file in files]
