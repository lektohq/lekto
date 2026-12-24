"""What the texts of the web UI repeat from the core: its languages, and the types some reasons
name."""

import json
from collections.abc import Collection
from pathlib import Path

import pytest

from lekto.core.domain import media_types
from lekto.core.domain.fields import DATED_TYPES, SORTABLE_TYPES, SUMMED_TYPES, FieldType
from lekto.core.domain.push import DEFAULT_LOCALE, LOCALES
from lekto.core.domain.reasons import ReasonCode, because

WEB = Path(__file__).resolve().parents[3] / "web"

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
