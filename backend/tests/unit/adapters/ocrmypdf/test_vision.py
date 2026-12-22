"""The vision language model's reading of a page: the request, the answer and its boxes, the
OCR tree OCRmyPDF gets.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import base64
import io
import json
import stat
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from ocrmypdf import OcrOptions
from ocrmypdf.hocrtransform import BoundingBox
from PIL import Image

from lekto.adapters.outbound.ocrmypdf import plugin
from lekto.adapters.outbound.ocrmypdf.plugin import VisionOcrEngine, page_element
from lekto.adapters.outbound.ocrmypdf.vision import (
    CONFIG_ENV,
    KEY_FILE,
    SCHEMA,
    SYSTEM,
    Line,
    PageRecord,
    VisionError,
    VisionSettings,
    configuration,
    environment,
    parse_answer,
    read_error,
    read_page,
    read_record,
    read_records,
    scaled,
    write_error,
    write_record,
)
from lekto.composition.container import VISION_REQUEST_TIMEOUT
from lekto.core.domain.exchanges import answer_json, retry_note
from lekto.core.domain.locations import Box
from lekto.core.domain.reading import ReadWord
from lekto.core.ports.llm import MODEL_IMAGE_PIXELS

SETTINGS = VisionSettings(
    base_url="https://vlm.example/v1",
    model="vlm-1",
    api_key="secret",
    timeout=VISION_REQUEST_TIMEOUT,
)


def answer(lines: list[dict[str, Any]] | str, status: int = 200) -> httpx2.Response:
    content = lines if isinstance(lines, str) else json.dumps({"lines": lines})
    return httpx2.Response(
        status,
        json={
            "model": "vlm-1-2026",
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 2000, "completion_tokens": 300},
        },
    )


@pytest.fixture
def page(tmp_path: Path) -> Path:
    """A page image of 2480 x 3508 pixels (A4 at 300 dpi)."""
    path = tmp_path / "page.png"
    Image.new("L", (2480, 3508), 255).save(path, dpi=(300, 300))
    return path


def test_the_answer_s_lines_with_their_boxes() -> None:
    content = json.dumps(
        {
            "lines": [
                {"text": "  Rechnung   4711 ", "box": [10, 20, 300, 40]},
                {"text": "", "box": [0, 0, 1, 1]},
                {"text": "Rand", "box": [-5, 990, 2000, 1200]},
                {"text": "verdreht", "box": [300, 60, 100, 50]},
            ]
        }
    )
    assert parse_answer(f"```json\n{content}\n```", (1000, 1000)) == [
        Line("Rechnung 4711", (10.0, 20.0, 300.0, 40.0)),
        Line("Rand", (0.0, 990.0, 1000.0, 1000.0)),
        Line("verdreht", (100.0, 50.0, 300.0, 60.0)),
    ]


@pytest.mark.parametrize(
    "content",
    [
        "Here is the page.",
        pytest.param("[" * 500_000, id="nested-deeper-than-the-parser-goes"),
        '{"text": "no lines"}',
        '{"lines": [{"text": "x"}]}',
        '{"lines": [{"text": "x", "box": [1, 2, 3]}]}',
        '{"lines": [{"text": "x", "box": [1, 2, 3, true]}]}',
    ],
)
def test_an_answer_that_does_not_fit(content: str) -> None:
    with pytest.raises(ValueError):
        parse_answer(content, (100, 100))


def test_a_box_keeps_at_least_a_pixel() -> None:
    (line,) = parse_answer('{"lines": [{"text": "x", "box": [5, 7, 5, 7]}]}', (100, 100))
    assert line.box == (5.0, 7.0, 6.0, 8.0)


def test_the_image_goes_at_about_a_megapixel() -> None:
    sent = scaled(Image.new("RGB", (2480, 3508), "white"))
    assert sent.width * sent.height <= MODEL_IMAGE_PIXELS
    assert sent.width * sent.height > MODEL_IMAGE_PIXELS * 0.99
    assert sent.size[0] / sent.size[1] == pytest.approx(2480 / 3508, abs=0.002)
    assert scaled(Image.new("RGB", (1200, 6000))).size == (313, 1567)  # a receipt: its edge
    small = Image.new("1", (400, 300))
    assert scaled(small).size == (400, 300)
    assert scaled(small) is not small  # a copy: the caller closes what it opened
    assert scaled(Image.new("P", (400, 300))).mode == "RGB"


def test_a_page_is_read_and_its_boxes_scaled_back(page: Path) -> None:
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        body = json.loads(request.content)
        text = body["messages"][1]["content"][0]["text"]
        assert text.startswith("Page 2. The image is ")
        return answer([{"text": "Betrag 123,45 EUR [unreadable]", "box": [90, 451, 450, 477]}])

    record = read_page(page, SETTINGS, 2, transport=httpx2.MockTransport(handle))
    (request,) = requests
    assert str(request.url) == "https://vlm.example/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer secret"
    body = json.loads(request.content)
    assert body["model"] == "vlm-1"
    assert "temperature" not in body
    assert body["response_format"]["type"] == "json_schema"
    assert body["messages"][0] == {"role": "system", "content": SYSTEM}
    picture = body["messages"][1]["content"][1]["image_url"]["url"]
    sent = Image.open(io.BytesIO(base64.b64decode(picture.split(",", 1)[1])))
    assert sent.width * sent.height <= MODEL_IMAGE_PIXELS
    (line,) = record.lines
    factor = 2480 / sent.width
    assert line.text == "Betrag 123,45 EUR [unreadable]"
    assert line.box[0] == pytest.approx(90 * factor, rel=0.01)
    assert line.box[3] == pytest.approx(477 * 3508 / sent.height, rel=0.01)
    assert (record.page, record.size) == (2, (2480, 3508))
    assert [(word.text, word.confidence) for word in record.words] == [
        ("Betrag", 100),
        ("123,45", 100),
        ("EUR", 100),
        ("[unreadable]", 0),
    ]
    # Each word has its share of the line's box by its length, on the page.
    first, *_, last = record.words
    assert first.box is not None and last.box is not None
    assert first.box.x == pytest.approx(line.box[0] / 2480, abs=0.001)
    assert last.box.x + last.box.width == pytest.approx(line.box[2] / 2480, abs=0.001)
    assert first.size == pytest.approx((line.box[3] - line.box[1]) / 3508, abs=0.001)
    (call,) = record.calls
    assert call.system == SYSTEM
    assert call.user.endswith(f"[image: page 2, {sent.width} x {sent.height} pixels, PNG]")
    assert call.model == "vlm-1-2026"
    assert call.usage == {"prompt_tokens": 2000, "completion_tokens": 300}


ANTHROPIC = VisionSettings(
    type="anthropic",
    base_url="https://api.anthropic.com/v1",
    model="claude-sonnet-5-5",
    api_key="sk-ant-secret",
    timeout=VISION_REQUEST_TIMEOUT,
)


def messages_answer(
    lines: list[dict[str, Any]] | str, stop: str = "end_turn", **extra: Any
) -> httpx2.Response:
    content = lines if isinstance(lines, str) else json.dumps({"lines": lines})
    blocks = [{"type": "thinking", "thinking": ""}, {"type": "text", "text": content}]
    usage = {"input_tokens": 1900, "cache_read_input_tokens": 587, "output_tokens": 300}
    data = {"model": "claude-sonnet-5-5", "content": blocks, "stop_reason": stop, "usage": usage}
    return httpx2.Response(200, json=data | extra)


def test_anthropic_s_api_gets_the_page_as_an_image_block_and_the_form_of_the_answer(
    page: Path,
) -> None:
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return messages_answer([{"text": "Rechnung", "box": [90, 451, 450, 477]}])

    record = read_page(page, ANTHROPIC, 2, transport=httpx2.MockTransport(handle))
    (request,) = requests
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["Authorization"] == "Bearer sk-ant-secret"
    assert request.headers["anthropic-version"] == "2026-10-21"
    body = json.loads(request.content)
    assert body["model"] == "claude-sonnet-5-5"
    assert body["max_tokens"] == 16_000
    # The system prompt with the one mark: every further page reads it from the cache.
    assert body["system"] == [
        {"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}
    ]
    assert json.dumps(body).count("cache_control") == 1
    assert body["output_config"] == {"format": {"type": "json_schema", "schema": SCHEMA}}
    assert not {"temperature", "response_format", "stream"} & set(body)
    (message,) = body["messages"]
    text, image = message["content"]
    assert message["role"] == "user"
    assert text["text"].startswith("Page 2. The image is ")
    assert (image["type"], image["source"]["media_type"]) == ("image", "image/png")
    sent = Image.open(io.BytesIO(base64.b64decode(image["source"]["data"])))
    assert sent.width * sent.height <= MODEL_IMAGE_PIXELS
    # The answer is read as the other API's.
    (line,) = record.lines
    assert line.text == "Rechnung"
    assert line.box[0] == pytest.approx(90 * 2480 / sent.width, rel=0.01)
    (call,) = record.calls
    assert (call.system, call.model) == (SYSTEM, "claude-sonnet-5-5")
    assert call.usage == {
        "input_tokens": 1900,
        "cache_read_input_tokens": 587,
        "output_tokens": 300,
    }


def test_anthropic_s_effort_goes_where_it_is_set(page: Path) -> None:
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return messages_answer([])

    settings = replace(ANTHROPIC, effort="low", api_key=None)
    read_page(page, settings, 1, transport=httpx2.MockTransport(handle))
    (request,) = requests
    assert "authorization" not in request.headers
    assert json.loads(request.content)["output_config"]["effort"] == "low"


def test_an_answer_of_anthropic_s_api_cut_off_is_asked_for_once_more(page: Path) -> None:
    answers = iter(
        [messages_answer('{"lines": [{"text": "Rech', stop="max_tokens"), messages_answer([])]
    )
    record = read_page(page, ANTHROPIC, 1, transport=httpx2.MockTransport(lambda _: next(answers)))
    assert record.lines == ()
    _, second = record.calls
    assert retry_note("the answer is not JSON") in second.user


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (
            messages_answer("", stop="refusal", stop_details={"category": "cyber"}),
            r"the vision language model: the model refused to answer \(cyber\)",
        ),
        (
            httpx2.Response(529, json={"type": "error", "error": {"message": "Overloaded"}}),
            "HTTP 529: Overloaded",
        ),
        (httpx2.Response(200, json={"type": "message"}), "unusable response"),
    ],
)
def test_anthropic_s_api_that_fails(page: Path, response: httpx2.Response, message: str) -> None:
    with pytest.raises(VisionError, match=message):
        read_page(page, ANTHROPIC, 1, transport=httpx2.MockTransport(lambda _: response))


READ = '{"lines": [{"text": "Rechnung", "box": [10, 10, 90, 30]}]}'
OTHER = '{"lines": [{"text": "Rechnnug", "box": [10, 10, 90, 30]}]}'


@pytest.mark.parametrize(
    ("content", "read"),
    [
        (READ, True),
        (f"\n {READ}\n", True),
        (f"```json\n{READ}\n```", True),
        (f"```\n{READ}\n```", True),
        (f"```json\n{READ}", True),
        (f"Here are the lines of the page:\n```json\n{READ}\n```", True),
        (f"{READ}\nThe page has no further text.", True),
        (f"{OTHER}\n\nWait — corrected answer: {READ}", True),
        (f"{READ}\n\nWait — corrected answer: {OTHER[:-20]}", False),
        (READ[:-3], False),
        ("Rechnung", False),
        ("", False),
    ],
)
def test_a_page_s_answer_is_read_where_the_core_reads_one(content: str, read: bool) -> None:
    """`answer_json` says where the JSON stands, for the classification and for a page alike."""
    found = answer_json(content)
    assert (found is not None and content[found.start : found.end].strip() == READ) is read
    if read:
        assert parse_answer(content, (100, 100)) == [Line("Rechnung", (10.0, 10.0, 90.0, 30.0))]
    else:
        with pytest.raises(ValueError, match="the answer is not JSON"):
            parse_answer(content, (100, 100))


def test_an_answer_with_words_around_its_json_is_asked_for_once(page: Path) -> None:
    words = answer(f"Here are the lines of the page:\n```json\n{READ}\n```")
    record = read_page(page, SETTINGS, 1, transport=httpx2.MockTransport(lambda _: words))
    assert [line.text for line in record.lines] == ["Rechnung"]
    assert len(record.calls) == 1


def test_an_answer_that_does_not_fit_is_asked_for_once_more(page: Path) -> None:
    answers = iter([answer("Sure! The page says: Rechnung"), answer([])])
    record = read_page(page, SETTINGS, 1, transport=httpx2.MockTransport(lambda _: next(answers)))
    assert record.lines == ()
    _, second = record.calls
    assert retry_note("the answer is not JSON") in second.user
    assert record.words == ()


def test_two_answers_that_do_not_fit_fail(page: Path) -> None:
    with pytest.raises(VisionError, match=r"page 1: .*no usable answer: the answer is not JSON"):
        read_page(page, SETTINGS, 1, transport=httpx2.MockTransport(lambda _: answer("no")))


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx2.Response(401, json={"error": {"message": "bad key"}}), "HTTP 401: bad key"),
        (httpx2.Response(200, text="<html>"), "not JSON"),
        (httpx2.Response(200, json={"choices": []}), "unusable response"),
    ],
)
def test_an_endpoint_that_fails(page: Path, response: httpx2.Response, message: str) -> None:
    with pytest.raises(VisionError, match=message):
        read_page(page, SETTINGS, 1, transport=httpx2.MockTransport(lambda _: response))


def test_an_endpoint_that_cannot_be_reached(page: Path) -> None:
    def fail(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    with pytest.raises(VisionError, match=r"cannot reach .* model: cannot connect"):
        read_page(page, SETTINGS, 1, transport=httpx2.MockTransport(fail))


def test_the_configuration_goes_through_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = VisionSettings(
        base_url="https://vlm.example/v1", model="vlm-1", api_key="k", timeout=timedelta(seconds=90)
    )
    env = environment(settings, tmp_path)
    assert list(env) == [CONFIG_ENV]
    assert "k" not in json.loads(env[CONFIG_ENV]).values()
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert configuration() == (settings, tmp_path)
    # Anthropic's API and its effort, as well.
    messages = replace(ANTHROPIC, api_key=None, effort="medium")
    (records := tmp_path / "anthropic").mkdir()
    monkeypatch.setenv(CONFIG_ENV, environment(messages, records)[CONFIG_ENV])
    assert configuration() == (messages, records)
    monkeypatch.delenv(CONFIG_ENV)
    with pytest.raises(VisionError, match="no usable configuration"):
        configuration()


def test_the_key_stays_out_of_the_environment_of_what_ocrmypdf_starts(tmp_path: Path) -> None:
    """The key stands in a file only Lekto's user may read, which the environment names."""
    secret = "sk-vision-0123456789"
    settings = VisionSettings(
        base_url="https://vlm.example/v1",
        model="vlm-1",
        api_key=secret,
        timeout=timedelta(seconds=60),
    )
    env = environment(settings, tmp_path)
    assert all(secret not in value for value in env.values())
    key = tmp_path / KEY_FILE
    assert json.loads(env[CONFIG_ENV])["key_file"] == str(key)
    assert key.read_text(encoding="utf-8") == secret
    assert stat.S_IMODE(key.stat().st_mode) == 0o600


def test_without_a_key_there_is_no_key_file(tmp_path: Path) -> None:
    settings = VisionSettings(
        base_url="http://ollama:11434/v1",
        model="vlm-1",
        api_key=None,
        timeout=timedelta(seconds=60),
    )
    env = environment(settings, tmp_path)
    assert "key_file" not in json.loads(env[CONFIG_ENV])
    assert not (tmp_path / KEY_FILE).exists()


def record_of(number: int) -> PageRecord:
    lines = (
        Line("Seite", (100.0, 100.0, 300.0, 120.0)),
        Line("[unreadable]", (100.0, 200.0, 400.0, 220.0)),
    )
    return PageRecord(page=number, lines=lines[:number], size=(1000, 1000), calls=())


def test_the_records_of_the_pages_in_order(tmp_path: Path) -> None:
    for number in (2, 1):
        write_record(tmp_path, record_of(number))
    first, second = read_records(tmp_path)
    assert (first, second) == (record_of(1), record_of(2))
    assert second.words == (
        ReadWord("Seite", 100, Box(0.1, 0.1, 0.2, 0.02), 0.02),
        ReadWord("[unreadable]", 0, Box(0.1, 0.2, 0.3, 0.02), 0.02),
    )
    assert [path.name for path in sorted(tmp_path.iterdir())] == ["page-1.json", "page-2.json"]


def test_a_page_s_record_is_that_of_an_image_of_its_size(tmp_path: Path) -> None:
    assert read_record(tmp_path, 1, (1000, 1000)) is None
    write_record(tmp_path, record_of(1))
    assert read_record(tmp_path, 1, (1000, 1000)) == record_of(1)
    assert read_record(tmp_path, 1, (1000, 1400)) is None
    assert read_record(tmp_path, 2, (1000, 1000)) is None


def test_the_first_page_the_model_cannot_read_leaves_its_reason(tmp_path: Path) -> None:
    assert read_error(tmp_path) is None
    write_error(tmp_path, 2, "page 2: no usable answer")
    write_error(tmp_path, 1, "the vision language model cannot be reached: ConnectError")
    assert read_error(tmp_path) == "page 2: no usable answer"
    assert json.loads((tmp_path / "error.json").read_text()) == {
        "page": 2,
        "message": "page 2: no usable answer",
    }


def test_the_plugin_leaves_the_reason_of_a_page_it_cannot_read(
    tmp_path: Path, page: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in environment(SETTINGS, tmp_path).items():
        monkeypatch.setenv(name, value)

    def unreachable(*args: object) -> None:
        raise VisionError("the vision language model cannot be reached: ConnectError")

    monkeypatch.setattr(plugin, "read_page", unreachable)
    options = OcrOptions(input_file=page, output_file=tmp_path / "out.pdf")
    with pytest.raises(VisionError):
        VisionOcrEngine.generate_ocr(page, options, page_number=2)
    assert read_error(tmp_path) == "the vision language model cannot be reached: ConnectError"
    assert json.loads((tmp_path / "error.json").read_text())["page"] == 3
    assert read_records(tmp_path) == []


def test_a_further_run_takes_a_page_from_its_record(
    tmp_path: Path, page: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OCRmyPDF runs once more on some documents (a colour space PDF/A cannot hold, a plain
    PDF): the plugin does not ask the model for a page it has read."""
    for name, value in environment(SETTINGS, tmp_path).items():
        monkeypatch.setenv(name, value)
    asked: list[int] = []

    def read(image_file: Path, settings: VisionSettings, number: int) -> PageRecord:
        asked.append(number)
        line = Line("Rechnung Nummer 4711", (248.0, 350.0, 1488.0, 420.0))
        return PageRecord(page=number, lines=(line,), size=(2480, 3508), calls=())

    monkeypatch.setattr(plugin, "read_page", read)
    options = OcrOptions(input_file=page, output_file=tmp_path / "out.pdf")
    first = VisionOcrEngine.generate_ocr(page, options, page_number=0)
    again = VisionOcrEngine.generate_ocr(page, options, page_number=0)
    assert asked == [1]
    assert again[1] == first[1] == "Rechnung Nummer 4711"
    assert [word.text for line in again[0].children for word in line.children] == [
        "Rechnung",
        "Nummer",
        "4711",
    ]
    assert [line.bbox for line in again[0].children] == [line.bbox for line in first[0].children]
    VisionOcrEngine.generate_ocr(page, options, page_number=1)
    assert asked == [1, 2]


def test_the_words_of_a_line_share_its_box_by_length() -> None:
    lines = [Line("ab [unreadable] c", (100.0, 50.0, 270.0, 70.0))]
    tree = page_element(lines, (1000, 1400), 300.0, 0)
    assert tree.bbox == BoundingBox(left=0, top=0, right=1000, bottom=1400)
    assert (tree.dpi, tree.page_number) == (300, 0)
    (line,) = tree.lines
    assert line.bbox == BoundingBox(left=100, top=50, right=270, bottom=70)
    words = line.words
    assert [word.text for word in words] == ["ab", "[unreadable]", "c"]
    # 17 characters over 170 pixels: ten each, the spaces included.
    boxes = [word.bbox for word in words if word.bbox is not None]
    assert [(box.left, box.right) for box in boxes] == [
        (100, 120),
        (130, 250),
        (260, 270),
    ]
    assert [word.confidence for word in words] == [1.0, 0.0, 1.0]
