"""Where a passage stands on the pages of a document: page and boxes, for showing the quote
of a field on the page it came from.

Boxes are fractions of the page as it is shown (its rotation applied), measured from the top
left corner.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-domain.md`.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import JsonObject, JsonValue, as_int, as_number

_DIGITS = 4

SAME_LINE = 0.5
"""Characters or boxes whose middles lie within this share of a height of each other stand in
one line."""


@dataclass(frozen=True)
class Box:
    """A rectangle: `x`, `y` of its top left corner, `width` and `height`, each from 0 to 1."""

    x: float
    y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        for name in ("x", "y", "width", "height"):
            value = getattr(self, name)
            if not 0 <= value <= 1:
                raise ValidationError(f"a box's {name} must be between 0 and 1, got {value}")
        if self.x + self.width > 1.0001 or self.y + self.height > 1.0001:
            raise ValidationError("a box must lie on the page")

    @classmethod
    def clamped(cls, left: float, top: float, right: float, bottom: float) -> Box:
        """The box between two corners, cut to the page and rounded."""
        left, right = sorted((_clamp(left), _clamp(right)))
        top, bottom = sorted((_clamp(top), _clamp(bottom)))
        x, y = round(left, _DIGITS), round(top, _DIGITS)
        width = round(min(right - left, 1 - x), _DIGITS)
        height = round(min(bottom - top, 1 - y), _DIGITS)
        return cls(x, y, width, height)

    @property
    def middle(self) -> float:
        """The height its middle stands at."""
        return self.y + self.height / 2

    def turned(self, degrees: int) -> Box:
        """The box on its page turned clockwise by `degrees`, a multiple of 90."""
        left, top, right, bottom = self.x, self.y, self.x + self.width, self.y + self.height
        match degrees % 360:
            case 90:
                return Box.clamped(1 - bottom, left, 1 - top, right)
            case 180:
                return Box.clamped(1 - right, 1 - bottom, 1 - left, 1 - top)
            case 270:
                return Box.clamped(top, 1 - right, bottom, 1 - left)
            case _:
                return self

    def to_json(self) -> JsonObject:
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}

    @classmethod
    def from_json(cls, data: JsonValue) -> Box:
        if not isinstance(data, dict):
            raise ValidationError(f"invalid box {data!r}")
        values = [data.get(name) for name in ("x", "y", "width", "height")]
        numbers = [number for value in values if (number := as_number(value)) is not None]
        if len(numbers) != 4:
            raise ValidationError(f"invalid box {data!r}")
        return cls(*numbers)


@dataclass(frozen=True)
class Location:
    """One place of a passage: its page (from 1) and a box per line it covers."""

    page: int
    boxes: tuple[Box, ...]

    def __post_init__(self) -> None:
        if self.page < 1:
            raise ValidationError("pages are numbered from 1")

    def turned(self, degrees: int) -> Location:
        """The place on its page turned clockwise by `degrees`, a multiple of 90."""
        return Location(self.page, tuple(box.turned(degrees) for box in self.boxes))

    def to_json(self) -> JsonObject:
        return {"page": self.page, "boxes": [box.to_json() for box in self.boxes]}

    @classmethod
    def from_json(cls, data: JsonValue) -> Location:
        if not isinstance(data, dict):
            raise ValidationError(f"invalid location {data!r}")
        page, boxes = as_int(data.get("page")), data.get("boxes")
        if page is None or not isinstance(boxes, list):
            raise ValidationError(f"invalid location {data!r}")
        return cls(page, tuple(Box.from_json(box) for box in boxes))


def locations_to_json(locations: Sequence[Location]) -> list[JsonValue]:
    return [location.to_json() for location in locations]


def locations_from_json(data: JsonValue) -> tuple[Location, ...]:
    """Locations of stored JSON; none for `None`."""
    if data is None:
        return ()
    if not isinstance(data, list):
        raise ValidationError(f"invalid locations {data!r}")
    return tuple(Location.from_json(item) for item in data)


def same_line(first: Box, second: Box, height: float | None = None) -> bool:
    """Whether two boxes stand in one line: their middles lie within `SAME_LINE` of `height`
    (the higher one's, if not given) of each other."""
    reach = max(first.height, second.height) if height is None else height
    return abs(first.middle - second.middle) <= reach * SAME_LINE


def rows(boxes: Iterable[Box]) -> list[list[Box]]:
    """The lines of `boxes`, top to bottom: a box that stands in one line with the last one of a
    line belongs to it, so that a line may run at a slant."""
    found: list[list[Box]] = []
    for box in sorted(boxes, key=lambda box: box.middle):
        if found and same_line(found[-1][-1], box):
            found[-1].append(box)
        else:
            found.append([box])
    return found


def line_boxes(boxes: Sequence[Box]) -> tuple[Box, ...]:
    """One box per line of `boxes` (`rows`, of words or characters): in a line, boxes that
    stand close are joined (left to right), a wide gap (another column) keeps them apart."""
    joined: list[Box] = []
    for row in rows(boxes):
        pieces: list[Box] = []
        for box in sorted(row, key=lambda box: box.x):
            last = pieces[-1] if pieces else None
            gap = box.x - (last.x + last.width) if last is not None else 0.0
            if last is not None and gap <= 2 * max(last.height, box.height):
                pieces[-1] = Box.clamped(
                    last.x,
                    min(last.y, box.y),
                    max(last.x + last.width, box.x + box.width),
                    max(last.y + last.height, box.y + box.height),
                )
            else:
                pieces.append(box)
        joined.extend(pieces)
    return tuple(joined)


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))
