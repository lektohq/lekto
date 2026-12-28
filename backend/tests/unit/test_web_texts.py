"""What the texts of the web UI repeat from the core: its languages, and the types some reasons
name, the names of what a notification says, the colours of its palette, and the dates a rule
counts from."""

import json
import re
from collections.abc import Collection

import pytest

from lekto.core.domain import media_types
from lekto.core.domain.appearance import PaletteColor
from lekto.core.domain.date_trigger import DOCUMENT_BASES, DateBase, DateTrigger
from lekto.core.domain.fields import DATED_TYPES, SORTABLE_TYPES, SUMMED_TYPES, FieldType
from lekto.core.domain.proposals import PROPOSAL_KIND, PROPOSED_BY, PROPOSED_NAME
from lekto.core.domain.push import DEFAULT_LOCALE, LOCALES, WAITING_TAG, PushParam
from lekto.core.domain.reasons import ReasonCode, because
from tests.repository import ROOT

WEB = ROOT / "web"

FIELD_WORDS = {
    FieldType.TEXT: ("text", "Text"),
    FieldType.NUMBER: ("number", "Zahl"),
    FieldType.AMOUNT: ("amount", "Betrag"),
    FieldType.DATE: ("date", "Datum"),
    FieldType.BOOLEAN: ("yes", "Ja"),
    FieldType.CHOICE: ("choice", "Auswahl"),
    FieldType.LINK: ("link", "Link"),
    FieldType.PERIOD: ("period", "Zeitraum"),
}
"""How the texts name a type of field, in English and in German."""
IMAGE_WORDS = {
    media_types.PNG: ("PNG", "PNG"),
    media_types.JPEG: ("JPEG", "JPEG"),
    media_types.TIFF: ("TIFF", "TIFF"),
    media_types.WEBP: ("WebP", "WebP"),
    media_types.ICO: ("ICO", "ICO"),
}


def _messages(language: str) -> dict[str, str]:
    found: dict[str, str] = json.loads((WEB / "messages" / f"{language}.json").read_text("utf-8"))
    return found


def test_notifications_speak_the_languages_of_the_web_ui() -> None:
    settings = json.loads((WEB / "project.inlang" / "settings.json").read_text("utf-8"))
    assert set(LOCALES) == set(settings["locales"])
    assert settings["baseLocale"] == DEFAULT_LOCALE


def test_the_service_worker_reads_what_a_notification_says() -> None:
    read = set(re.findall(r"\bparams\.(\w+)", (WEB / "src/lib/push-text.ts").read_text("utf-8")))
    assert read == {*PushParam, PROPOSAL_KIND, PROPOSED_NAME, PROPOSED_BY}
    assert f"= '{WAITING_TAG}'" in (WEB / "src/lib/push-device.ts").read_text("utf-8")


def test_the_web_ui_draws_every_colour_of_the_palette() -> None:
    source = (WEB / "src/lib/colors.ts").read_text("utf-8")
    palette = source.partition("export const PALETTE = [")[2].partition("]")[0]
    assert re.findall(r"'(\w+)'", palette) == list(PaletteColor)


@pytest.mark.parametrize("language", ["de", "en"])
def test_a_template_names_a_date_as_the_rule_editor_does(language: str) -> None:
    named = DOCUMENT_BASES - {DateBase.FIELD}  # a field goes by its own name
    labels = {base: DateTrigger(base=base).label(None, language) for base in named}
    messages = _messages(language)
    assert labels == {base: messages[f"rule_date_base_{base.value}"] for base in named}


@pytest.mark.parametrize(
    ("code", "types", "words"),
    [
        (ReasonCode.FIELD_FILTER_NOT_DATED, DATED_TYPES, FIELD_WORDS),
        (ReasonCode.SORT_FIELD_INVALID, SORTABLE_TYPES, FIELD_WORDS),
        (ReasonCode.SUM_FIELD_INVALID, SUMMED_TYPES, FIELD_WORDS),
        (ReasonCode.LOGO_TYPE, media_types.LOGO_IMAGES, IMAGE_WORDS),
        (ReasonCode.LOGO_UPLOAD_TYPE, media_types.LOGO_UPLOADS, IMAGE_WORDS),
    ],
)
def test_a_reason_names_the_types_the_core_takes(
    code: ReasonCode, types: Collection[str], words: dict[str, tuple[str, str]]
) -> None:
    """In the text of the API and in both languages of the web UI: no type missing, none more."""
    message = f"reason_{code.value}"
    api = because(code).text.rpartition(": ")[2]
    texts = [(api, 0), (_messages("en")[message], 0), (_messages("de")[message], 1)]
    for text, language in texts:
        named = {type for type, word in words.items() if word[language] in text}
        assert named == set(types), text
