"""The web UI has words for every setting a preset may hold (`web/src/lib/preset-settings.json`,
which `preset-settings.test.ts` holds the web UI's texts to).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import json

from lekto.core.domain.preset_settings import keys
from lekto.core.domain.presets import PresetKind
from tests.repository import WEB_LIB

SETTINGS = WEB_LIB / "preset-settings.json"


def test_the_web_ui_has_the_settings_of_each_kind() -> None:
    assert json.loads(SETTINGS.read_text(encoding="utf-8")) == {
        kind.value: list(keys(kind)) for kind in PresetKind if not kind.placeholder
    }
