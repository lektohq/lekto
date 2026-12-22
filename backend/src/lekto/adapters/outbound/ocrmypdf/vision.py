"""A vision language model that reads a page image: its lines, each with its box. OCRmyPDF uses
it as OCR engine (`plugin`) when a person has a document read by the model
(`OcrmypdfEngine.make_archive`, `vision`).

The image goes to the model at the size `model_image_size` gives, and the model gives the box
of each line in pixels of the image it sees (`.knowledge/architecture/vlm-reading.md`).

The endpoint speaks OpenAI's chat completions (`response_format` with `SCHEMA`) or Anthropic's
Messages API (`output_config.format` with `SCHEMA`, the system prompt with a cache mark: every
further page reads it from the cache), as the settings say (`VisionSettings.type`).

The model answers in JSON (`SCHEMA`); an answer that does not fit is asked for once more. Each
page leaves a record in the folder the configuration names (`page-<n>.json`): its lines with
their boxes, and what was sent and received. Its words follow from the lines, each with its
share of its line's box (`line_words`), sure except those the model could not read
(`UNREADABLE`). Where OCRmyPDF runs once more on a document (`engine`), that run takes each
page from its record (`read_record`): the model is asked once per page. A page the model
cannot read leaves the reason there (`error.json`, `write_error`). The configuration comes
in the environment (`CONFIG_ENV`) to OCRmyPDF's process and its workers, where the plugin runs.
The key does not: it stands in a file of the records folder that only Lekto's user may read
(`KEY_FILE`), which the environment names, and goes with the folder. Neither the key nor the
page's text is logged.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-pdf.md`.
"""

import base64
import contextlib
import functools
import io
import json
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

import httpx2
from PIL import Image

from lekto.adapters.outbound.http_client import (
    ProtocolError,
    anthropic,
    failure_text,
    response_object,
    sync_client,
)
from lekto.adapters.outbound.http_client.openai import answer_content, auth_headers, chat_url
from lekto.adapters.outbound.imaging import at_model_size
from lekto.core.domain.exchanges import ModelCall
from lekto.core.domain.json_value import loads
from lekto.core.domain.locations import Box
from lekto.core.domain.reading import ReadWord

PROMPT = "read-1"
"""The version of `SYSTEM` and `SCHEMA`, for the processing log."""
CONFIG_ENV = "LEKTO_OCR_VISION"
KEY_FILE = "key"
"""The file of the records folder that holds the key."""
MAX_TOKENS = 16_000  # of the answer for a page
UNREADABLE = "[unreadable]"
SURE = 100
"""The confidence of a word the model read; one it could not read has 0."""
_ATTEMPTS = 2
_ERROR_FILE = "error.json"
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")

SYSTEM = """\
You transcribe one page of a document (printed, scanned or photographed) into its text lines, \
each with where it stands on the page.

Write out all text on the page exactly as it is printed, in reading order, including the \
letterhead, page headers and footers and the small print. One entry per printed line: text \
that stands side by side in separate columns (a sidebar beside the letter, the cells of a \
table row) gives one entry per column. Do not correct, translate, summarise, explain or add \
anything; write text you cannot read as [unreadable].

For each line give its box: [left, top, right, bottom] of the printed text of that line, in \
pixels of the image as given (its size is stated with it), measured from the image's top left \
corner. The box encloses the ink of the line's characters tightly.

Answer as JSON: {"lines": [{"text": "...", "box": [left, top, right, bottom]}, ...]}. A page \
without text has no lines."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "box": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["text", "box"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["lines"],
    "additionalProperties": False,
}


@dataclass(frozen=True, kw_only=True)
class VisionSettings:
    """An endpoint with a vision model (`LEKTO_VISION_*`): OpenAI-compatible or Anthropic's
    Messages API (`type`), with Anthropic's `effort` if set; `timeout` per request."""

    type: Literal["openai-compatible", "anthropic"] = "openai-compatible"
    base_url: str
    model: str
    api_key: str | None = None
    effort: str | None = None
    timeout: timedelta


class VisionError(RuntimeError):
    """The model could not read a page: unreachable, an error, or no usable answer."""


@dataclass(frozen=True)
class Line:
    """A line as the model read it; `box` is `(left, top, right, bottom)` in pixels."""

    text: str
    box: tuple[float, float, float, float]

    def to_json(self) -> dict[str, Any]:
        return {"text": self.text, "box": list(self.box)}

    @classmethod
    def from_json(cls, data: Any) -> Line:
        left, top, right, bottom = (float(value) for value in data["box"])
        return cls(str(data["text"]), (left, top, right, bottom))


@dataclass(frozen=True)
class PageRecord:
    """What the plugin leaves of a page: its `lines` as the model read them, their boxes in
    pixels of the page image of `size`, and the requests with their answers (two after an
    answer that did not fit)."""

    page: int
    lines: tuple[Line, ...]
    size: tuple[int, int]
    calls: tuple[ModelCall, ...]

    @property
    def words(self) -> tuple[ReadWord, ...]:
        return read_words(self.lines, self.size)

    def to_json(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "lines": [line.to_json() for line in self.lines],
            "size": list(self.size),
            "calls": [call.to_json() for call in self.calls],
        }

    @classmethod
    def from_json(cls, data: Any) -> PageRecord:
        width, height = (int(value) for value in data["size"])
        return cls(
            page=int(data["page"]),
            lines=tuple(Line.from_json(line) for line in data["lines"]),
            size=(width, height),
            calls=tuple(ModelCall.from_json(call) for call in data["calls"]),
        )


def line_words(line: Line) -> list[tuple[str, tuple[float, float, float, float]]]:
    """The words of `line`, each with its share of the line's box by its length (the model gives
    a box per line), in pixels."""
    left, top, right, bottom = line.box
    step = (right - left) / len(line.text)
    words = []
    start = 0
    for word in line.text.split(" "):
        end = start + len(word)
        words.append((word, (left + start * step, top, left + end * step, bottom)))
        start = end + 1
    return words


def read_words(lines: Sequence[Line], size: tuple[int, int]) -> tuple[ReadWord, ...]:
    """The words of a page's `lines` within an image of `size`, as Tesseract's are kept: their
    boxes on the page, the height of their line; sure (`SURE`) unless unreadable."""
    width, height = size
    return tuple(
        ReadWord(
            text,
            0 if UNREADABLE in text else SURE,
            Box.clamped(left / width, top / height, right / width, bottom / height),
            round((bottom - top) / height, 5),
        )
        for line in lines
        for text, (left, top, right, bottom) in line_words(line)
    )


def environment(settings: VisionSettings, records: Path) -> dict[str, str]:
    """The environment for OCRmyPDF's process: where the plugin finds its configuration. Writes
    the key, if any, to `KEY_FILE` in `records` (an existing folder), readable by this user
    only; the environment names the file, not the key."""
    config: dict[str, object] = {
        "type": settings.type,
        "base_url": settings.base_url,
        "model": settings.model,
        "effort": settings.effort,
        "timeout": settings.timeout.total_seconds(),
        "records": str(records),
    }
    if settings.api_key:
        key = records / KEY_FILE
        descriptor = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(settings.api_key)
        config["key_file"] = str(key)
    return {CONFIG_ENV: json.dumps(config)}


def configuration() -> tuple[VisionSettings, Path]:
    """The settings and the folder for the page records, from the environment."""
    try:
        config = json.loads(os.environ[CONFIG_ENV])
        key_file = config.get("key_file")
        effort = config.get("effort")
        settings = VisionSettings(
            type="anthropic" if config.get("type") == "anthropic" else "openai-compatible",
            base_url=str(config["base_url"]),
            model=str(config["model"]),
            api_key=None if key_file is None else Path(key_file).read_text(encoding="utf-8"),
            effort=None if effort is None else str(effort),
            timeout=timedelta(seconds=float(config["timeout"])),
        )
        return settings, Path(config["records"])
    except (KeyError, ValueError, TypeError, OSError) as error:
        raise VisionError(f"the vision plugin has no usable configuration in {CONFIG_ENV}") from (
            error
        )


def _record_path(records: Path, page: int) -> Path:
    return records / f"page-{page}.json"


def write_record(records: Path, record: PageRecord) -> None:
    """Leave `record` in `records`, whole or not at all; a further run reads it
    (`read_record`)."""
    path = _record_path(records, record.page)
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(record.to_json()), encoding="utf-8")
    partial.replace(path)


def read_record(records: Path, page: int, size: tuple[int, int]) -> PageRecord | None:
    """The record a run before left of page `page`, read from an image of `size`; None if
    there is none, and the model is to be asked."""
    try:
        data = json.loads(_record_path(records, page).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    record = PageRecord.from_json(data)
    return record if record.size == size else None


def write_error(records: Path, page: int, message: str) -> None:
    """Leave why page `page` could not be read in `records`, for the engine: its page and the
    message. Pages are read side by side; the first to fail keeps its reason."""
    with (
        contextlib.suppress(FileExistsError),
        (records / _ERROR_FILE).open("x", encoding="utf-8") as file,
    ):
        json.dump({"page": page, "message": message}, file)


def read_error(records: Path) -> str | None:
    """The message `write_error` left in `records`; None if no page failed."""
    try:
        data = json.loads((records / _ERROR_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return str(data["message"])


def read_records(records: Path) -> list[PageRecord]:
    """The records of the pages read, in page order."""
    found = [
        PageRecord.from_json(json.loads(path.read_text(encoding="utf-8")))
        for path in records.glob("page-*.json")
    ]
    return sorted(found, key=lambda record: record.page)


def read_page(
    image_file: Path,
    settings: VisionSettings,
    page: int,
    *,
    transport: httpx2.BaseTransport | None = None,
) -> PageRecord:
    """The record of the page in `image_file` (page `page`, from 1): its lines, their boxes in
    pixels of that image. VisionError if the model cannot read it."""
    with Image.open(image_file) as opened:
        size = opened.size
        sent = scaled(opened)
    buffer = io.BytesIO()
    sent.save(buffer, format="PNG")
    picture = buffer.getvalue()
    text = f"Page {page}. The image is {sent.width} x {sent.height} pixels."
    calls: list[ModelCall] = []
    errors: list[str] = []
    for _ in range(_ATTEMPTS):
        asked = text if not errors else f"{text}\n\n{_retry_hint(errors[-1])}"
        content, data = _ask(settings, asked, picture, transport)
        usage = data.get("usage")
        calls.append(
            ModelCall(
                system=SYSTEM,
                user=f"{asked}\n[image: page {page}, {sent.width} x {sent.height} pixels, PNG]",
                answer=content,
                model=str(data.get("model") or settings.model),
                usage=usage if isinstance(usage, dict) else {},
            )
        )
        try:
            lines = parse_answer(content, sent.size)
        except ValueError as error:
            errors.append(str(error))
            continue
        factor = (size[0] / sent.width, size[1] / sent.height)
        read = tuple(_rescaled(line, factor, size) for line in lines)
        return PageRecord(page=page, lines=read, size=size, calls=tuple(calls))
    raise VisionError(f"page {page}: the vision language model gave no usable answer: {errors[-1]}")


def scaled(image: Image.Image) -> Image.Image:
    """A copy of `image` at the size a model takes (`at_model_size`), in a mode PNG keeps."""
    if image.mode not in ("1", "L", "RGB"):
        image = image.convert("RGB")
    small = at_model_size(image)
    return image.copy() if small is image else small


def parse_answer(content: str, size: tuple[int, int]) -> list[Line]:
    """The lines of the model's answer, their boxes within an image of `size`. ValueError if
    the answer does not fit `SCHEMA`."""
    try:
        data = loads(_FENCE.sub("", content.strip()))
    except ValueError:
        raise ValueError("the answer is not JSON") from None
    items = data.get("lines") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError("the answer has no list of lines")
    lines = []
    for item in items:
        text = item.get("text") if isinstance(item, dict) else None
        box = item.get("box") if isinstance(item, dict) else None
        if not (
            isinstance(text, str)
            and isinstance(box, list)
            and len(box) == 4
            and all(isinstance(value, int | float) and not isinstance(value, bool) for value in box)
        ):
            raise ValueError(f"a line needs a text and a box of four numbers: {item!r:.100}")
        text = " ".join(text.split())
        if text:
            lines.append(Line(text, _clamped([float(value) for value in box], size)))
    return lines


def _clamped(box: list[float], size: tuple[int, int]) -> tuple[float, float, float, float]:
    """`box` within an image of `size`, its edges in order, at least a pixel each way."""
    width, height = size
    left, right = sorted(min(max(value, 0.0), width) for value in (box[0], box[2]))
    top, bottom = sorted(min(max(value, 0.0), height) for value in (box[1], box[3]))
    right, bottom = max(right, min(left + 1, width)), max(bottom, min(top + 1, height))
    return left, top, right, bottom


def _rescaled(line: Line, factor: tuple[float, float], size: tuple[int, int]) -> Line:
    left, top, right, bottom = line.box
    box = [left * factor[0], top * factor[1], right * factor[0], bottom * factor[1]]
    return Line(line.text, _clamped(box, size))


def _retry_hint(error: str) -> str:
    return f"Your previous answer could not be used ({error}). Answer with the JSON only."


def _openai_request(
    settings: VisionSettings, text: str, picture: bytes
) -> tuple[str, dict[str, str], dict[str, Any]]:
    """URL, headers and body of the chat request for the page in `picture` (PNG)."""
    url = "data:image/png;base64," + base64.b64encode(picture).decode("ascii")
    body = {
        "model": settings.model,
        "max_tokens": MAX_TOKENS,
        "stream": False,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "page_lines", "schema": SCHEMA, "strict": True},
        },
        "messages": [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": text},
                    {"type": "image_url", "image_url": {"url": url}},
                ],
            },
        ],
    }
    return chat_url(settings.base_url), auth_headers(settings.api_key), body


def _anthropic_request(
    settings: VisionSettings, text: str, picture: bytes
) -> tuple[str, dict[str, str], dict[str, Any]]:
    """URL, headers and body of the Messages request for the page in `picture` (PNG): the
    system prompt with the cache mark, the form of the answer in `output_config`."""
    output: dict[str, Any] = {"format": {"type": "json_schema", "schema": SCHEMA}}
    if settings.effort is not None:
        output["effort"] = settings.effort
    body = {
        "model": settings.model,
        "max_tokens": MAX_TOKENS,
        "system": [anthropic.marked({"type": "text", "text": SYSTEM})],
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": text},
                    anthropic.image_block("image/png", picture),
                ],
            }
        ],
        "output_config": output,
    }
    return anthropic.messages_url(settings.base_url), anthropic.headers(settings.api_key), body


def _ask(
    settings: VisionSettings, text: str, picture: bytes, transport: httpx2.BaseTransport | None
) -> tuple[str, dict[str, Any]]:
    """The text of the model's answer to the page in `picture` (PNG), and the whole answer;
    VisionError if there is none to read."""
    messages = settings.type == "anthropic"
    request = _anthropic_request if messages else _openai_request
    url, headers, body = request(settings, text, picture)
    timeout = settings.timeout.total_seconds()
    client = (
        contextlib.nullcontext(_client(timeout))
        if transport is None
        else _new_client(timeout, transport)
    )
    try:
        with client as http:
            response = http.post(url, json=body, headers=headers)
    except httpx2.TimeoutException:
        raise VisionError(f"the vision language model gave no answer within {timeout:g} s") from (
            None
        )
    except httpx2.HTTPError as failure:
        raise VisionError(failure_text(failure, "the vision language model")) from None
    try:
        data = response_object(response)
        if not messages:
            return answer_content(data), data
        refused = anthropic.refusal(data)
        if refused is not None:
            raise ProtocolError(refused)
        return anthropic.answer_text(data), data
    except ProtocolError as problem:
        raise VisionError(f"the vision language model: {problem}") from None


@functools.cache
def _client(timeout: float) -> httpx2.Client:
    """One client per process (OCRmyPDF's workers each have theirs): its connections stay open
    from page to page."""
    return _new_client(timeout, None)


def _new_client(timeout: float, transport: httpx2.BaseTransport | None) -> httpx2.Client:
    return sync_client(timeout, transport, proxy=True, connect=timeout)
