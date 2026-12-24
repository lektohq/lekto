"""Templates in Liquid (`python-liquid`), for users: no other templates (`include`, `render`
are not tags here), no attributes of Python objects (Liquid looks up keys only), bounded loops
and output, and bounded results of filters (`_Bounded`).

Values come as the domain has them and are given to Liquid in forms its filters understand: a
number is a float that writes itself as its exact decimal text, an amount a mapping of `amount`
and `currency` that writes itself in the locale (`3.650,00 EUR` in `de`), a date stays a date.
The filters `datetime`, `currency` and `decimal` format in the locale (Babel); `datetime` takes
a date without shifting it into a time zone. `json` writes a value as JSON in the forms of the
API (`fields.field_to_json`), for the bodies of webhooks. `shift` and `end_of` reckon with days
(`dates`): `{{ document_date | shift: '14 days' | end_of: 'month' }}`; a literal argument they
cannot take is refused when the template is checked.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-services.md`.
"""

import json
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from datetime import date, datetime, time
from decimal import Decimal
from functools import lru_cache
from typing import Any

from babel import Locale, UnknownLocaleError
from babel.dates import format_date
from babel.numbers import format_currency
from liquid import (
    ContextHint,
    Environment,
    Expression,
    FalsyStrictUndefined,
    FilterContext,
    Node,
    RenderContext,
    ResourceLimits,
    Template,
    Token,
    Undefined,
)
from liquid.exceptions import DetailedLiquidError, LiquidError, UndefinedVariableError
from liquid.expressions import Filtered, StringLiteral
from liquid.filters import Currency, DateTime, Number

from lekto.core.domain.dates import End, Shift, end_of, parse_end
from lekto.core.domain.errors import MissingValueError, ValidationError
from lekto.core.domain.fields import Money, Writing
from lekto.core.domain.periods import Period
from lekto.core.domain.templates import TemplateValue
from lekto.core.ports.templates import TemplateRenderer

_UNDEFINED = re.compile(r"^'?(?P<path>.+?)'? is undefined$")
_LOCATION = re.compile(r"' (?P<line>\d+):(?P<column>\d+)\n")
_FORBIDDEN_TAGS = ("include", "render")
LOOP_NAMES = frozenset({"forloop", "tablerowloop"})
"""What Liquid gives a template in its loops. python-liquid 3.0 names them among the values a
template takes from outside; a test fails once it no longer does
(`.knowledge/decisions/2026-12-23-python-liquid-3.md`)."""


def parse_locale(text: str) -> str:
    """The locale `text` names (`de`, `de-AT`, `de_AT`) as Babel names it; ValueError if it
    names none."""
    try:
        return str(Locale.parse(text.replace("-", "_")))
    except ValueError, UnknownLocaleError:
        raise ValueError(f"unknown locale {text!r}") from None


def language_name(locale: str) -> str:
    """The English name of the language of `locale` (`de_AT`: German), as a prompt names it;
    ValueError if it names none, or a language without an English name in Babel (`skr`)."""
    name = Locale(Locale.parse(parse_locale(locale)).language).english_name
    if name is None:
        raise ValueError(f"no English name for the language of {locale!r}")
    return name


MAX_RESULT = 10_000
"""The characters a filter's result may have at most: as many as the output. A list may have as
many entries, and as many characters in its texts; a number as many digits."""
_LIMITS = ResourceLimits(
    max_context_depth=10,
    max_assign_score=10_000,
    max_loop_iterations=1_000,
    max_render_size=MAX_RESULT,
)
_MAX_NUMBER = 10**MAX_RESULT


class _Environment(Environment):
    def to_date(self, obj: object, context: RenderContext, span: Token) -> datetime | None:
        """A date is the start of its day; Liquid knows moments only and would leave it to the
        filter `date` as it is."""
        if isinstance(obj, date) and not isinstance(obj, datetime):
            return datetime.combine(obj, time.min)
        return super().to_date(obj, context, span)


class _Bounded:
    """A filter whose result stops the render once it is larger than `MAX_RESULT`. `before` looks
    at the arguments of a filter that multiplies in a single call, before it runs. A missing value
    it is given (but to `default`), as the value or an argument, stays missing: writing it fails
    the render, `default` and `{% if %}` take its place (Liquid's arithmetic would count it as
    0, `date` write nothing)."""

    def __init__(
        self, name: str, inner: Callable[..., object], before: _Before | None = None
    ) -> None:
        self._name = name
        self._inner = inner
        self._before = before

    def __call__(self, context: FilterContext, left: object, *args: Any, **kwargs: Any) -> object:
        if self._name not in _TAKES_MISSING:
            for value in (left, *args, *kwargs.values()):
                if isinstance(value, Undefined):
                    return value
        if self._before is not None:
            self._before(self._name, left, *args)
        result = self._inner(context, left, *args, **kwargs)
        _check_result(self._name, result)
        return result


type _Before = Callable[..., None]

_TAKES_MISSING = frozenset({"default"})
"""The filters a missing value is given to as it is."""


def _check_result(name: str, result: object) -> None:
    match result:
        case str() if len(result) > MAX_RESULT:
            raise _too_large(name, "characters")
        case list() | tuple() if len(result) > MAX_RESULT:
            raise _too_large(name, "entries")
        case list() | tuple() if sum(len(item) for item in result if isinstance(item, str)) > (
            MAX_RESULT
        ):
            raise _too_large(name, "characters")
        case int() if not isinstance(result, bool) and abs(result) >= _MAX_NUMBER:
            raise _too_large(name, "digits")


def _too_large(name: str, unit: str) -> ValidationError:
    return ValidationError(
        f"invalid template: the result of the filter {name!r} has more than {MAX_RESULT} {unit}"
    )


def _text(value: object) -> str:
    """`value` as a string filter takes it (`liquid.FilterContext.to_str`)."""
    return "" if value is None else value if isinstance(value, str) else str(value)


def _before_replace(
    name: str, left: object, seq: object = "", sub: object = "", *_: object
) -> None:
    """Refuse a `replace` whose result would be larger than `MAX_RESULT`: it writes `sub` for
    every `seq`."""
    text, seq, sub = _text(left), _text(seq), _text(sub)
    grows = len(sub) - len(seq)
    if grows > 0 and len(text) + text.count(seq) * grows > MAX_RESULT:
        raise _too_large(name, "characters")


def _before_join(name: str, left: object, separator: object = " ", *_: object) -> None:
    """Refuse a `join` whose result would be larger than `MAX_RESULT`: it writes the separator
    between every two entries."""
    if isinstance(left, (list, tuple)):
        texts = sum(len(item) for item in left if isinstance(item, str))
        if texts + max(0, len(left) - 1) * len(_text(separator)) > MAX_RESULT:
            raise _too_large(name, "characters")


_BEFORE: Mapping[str, _Before] = {"replace": _before_replace, "join": _before_join}


class _DateTime(DateTime):
    """Babel's `datetime`, with a date formatted as a date, not as a moment."""

    def __init__(self, locale: str) -> None:
        super().__init__(default_locale=locale, default_timezone="UTC")
        self._locale = locale

    def __call__(self, context: FilterContext, left: object, *, format: str | None = None) -> str:
        if isinstance(left, date) and not isinstance(left, datetime):
            return format_date(left, format=str(format or "medium"), locale=self._locale)
        return super().__call__(context, left, format=format)


class _Json:
    """`json`: a value as JSON text, as the API writes it (`fields.field_to_json`): a number as
    its exact decimal text, an amount as `{amount, currency}`, a date in ISO 8601, a period as
    `{start, end}`; text, yes/no, lists and mappings as they are. A missing value is missing
    (`| default: nil` makes it `null`)."""

    name = "json"

    def __call__(self, context: FilterContext, value: object) -> str:
        return json.dumps(_plain(value), ensure_ascii=False)


def _day(name: str, left: object) -> date:
    """The date a filter of days is given: a date, or a day in ISO 8601 (`2026-11-25`), as a
    template writes one."""
    match left:
        case datetime():
            return left.date()
        case date():
            return left
        case str():
            try:
                return date.fromisoformat(left.strip())
            except ValueError:
                pass
    raise ValidationError(f"invalid template: {name!r} takes a date, not {_text(left)!r:.40}")


class _Shift:
    """`shift`: a date moved by days, weeks, months or years (`dates.Shift`): `'14 days'`,
    `'-3 months'`. A missing date stays missing."""

    name = "shift"

    def __call__(self, context: FilterContext, left: object, by: object = None) -> object:
        shift, day = _shifted(self.name, by), _day(self.name, left)
        try:
            return shift.of(day)
        except ValidationError as error:
            raise ValidationError(f"invalid template: {self.name}: {error}") from None


class _EndOf:
    """`end_of`: the last day of the month, quarter or year of a date (`dates.end_of`). A missing
    date stays missing."""

    name = "end_of"

    def __call__(self, context: FilterContext, left: object, period: object = None) -> object:
        return end_of(_day(self.name, left), _end(self.name, period))


def _shifted(name: str, by: object) -> Shift:
    try:
        return Shift.parse(by if isinstance(by, str) else "")
    except ValidationError as error:
        raise ValidationError(f"invalid template: {name}: {error}") from None


def _end(name: str, period: object) -> End:
    try:
        return parse_end(period if isinstance(period, str) else "")
    except ValidationError as error:
        raise ValidationError(f"invalid template: {name}: {error}") from None


_ARGUMENTS: Mapping[str, Callable[[str, object], object]] = {"shift": _shifted, "end_of": _end}
"""The filters whose literal argument is checked with the template."""


def _check_arguments(nodes: Iterable[Node]) -> None:
    """Refuse a filter of `_ARGUMENTS` without its argument or with a literal one it cannot
    take; an argument from a value is checked when the template renders."""
    for node in nodes:
        if isinstance(node, str):
            continue
        for expression in node.expressions():
            for part in _parts(expression):
                if not isinstance(part, Filtered) or part.name.value not in _ARGUMENTS:
                    continue
                name = part.name.value
                if not part.args:
                    _ARGUMENTS[name](name, None)
                elif isinstance(argument := part.args[0], StringLiteral):
                    _ARGUMENTS[name](name, argument.value)
        _check_arguments(node.children())


def _parts(expression: Expression) -> Iterator[Expression]:
    yield expression
    for child in expression.children():
        yield from _parts(child)


def _plain(value: object) -> object:
    match value:
        case Undefined():
            str(value)  # raises UndefinedVariableError, naming the value
            return None
        case _Number():
            return str(value)
        case _Amount():
            return {"amount": str(value["amount"]), "currency": value["currency"]}
        case _Period():
            start, end = value["start"], value["end"]
            assert isinstance(start, date) and isinstance(end, date)
            return {"start": start.isoformat(), "end": end.isoformat()}
        case date():
            return value.isoformat()
        case None | bool() | int() | float() | str():
            return value
        case Mapping():
            return {str(key): _plain(item) for key, item in value.items()}
        case Sequence():
            return [_plain(item) for item in value]
    raise TypeError(f"not a template value: {type(value).__name__}")


class LiquidTemplateRenderer(TemplateRenderer):
    def __init__(self, *, locale: str, currency: str) -> None:
        """`locale` writes dates and amounts (`LEKTO_LOCALE_CODE`); `currency` is that
        of the `currency` filter where a template names none (`LEKTO_LOCALE_CURRENCY`)."""
        self._locale = parse_locale(locale)
        environment = _Environment(undefined=FalsyStrictUndefined, resource_limits=_LIMITS)
        for tag in _FORBIDDEN_TAGS:
            del environment.tags[tag]
        environment.filters["datetime"] = _DateTime(self._locale)
        environment.filters["currency"] = Currency(
            default_locale=self._locale, default_currency_code=currency
        )
        environment.filters["decimal"] = Number(default_locale=self._locale)
        environment.filters["json"] = _Json()
        environment.filters["shift"] = _Shift()
        environment.filters["end_of"] = _EndOf()
        for name, inner in list(environment.filters.items()):
            environment.filters[name] = _Bounded(name, inner, _BEFORE.get(name))
        self._environment = environment
        self._parse = lru_cache(maxsize=512)(self._parsed)
        self._writing = Writing(Locale.parse(self._locale).language, currency)

    @property
    def writing(self) -> Writing:
        return self._writing

    def check(self, template: str) -> frozenset[str]:
        parsed = self._parse(template)
        unknown = sorted(set(parsed.filter_names()) - set(self._environment.filters))
        if unknown:
            raise ValidationError(f"invalid template: unknown filter {unknown[0]!r}")
        _check_arguments(parsed.nodes)
        return frozenset(
            variable["path"]
            for name, variables in parsed.analyze().globals.items()
            if name not in LOOP_NAMES
            for variable in variables
        )

    def render(self, template: str, values: Mapping[str, TemplateValue]) -> str:
        parsed = self._parse(template)
        try:
            return parsed.render(_mapping(values, self._locale))
        except UndefinedVariableError as error:
            found = _UNDEFINED.match(str(error.message or ""))
            raise MissingValueError(found.group("path") if found else "a value") from None
        except LiquidError as error:
            raise _invalid(error) from None
        except ValidationError:
            raise  # a filter's result too large (`_Bounded`)
        except Exception as error:
            # A valid template can still fail on its values: a time pattern on a date (`HH:mm`,
            # or `mm` meant as the month), a sum over text, a date out of range.
            raise ValidationError(f"invalid template: a filter failed: {error}") from None

    def _parsed(self, template: str) -> Template:
        try:
            return self._environment.parse(template)
        except LiquidError as error:
            raise _invalid(error) from None


def _invalid(error: LiquidError) -> ValidationError:
    if not isinstance(error, DetailedLiquidError):
        return ValidationError(f"invalid template: {error}")
    found = _LOCATION.search(error.detailed_message())
    where = f" (line {found.group('line')}, column {found.group('column')})" if found else ""
    return ValidationError(f"invalid template: {error.message}{where}")


class _Number(float):
    """A number for Liquid's filters that writes itself as its exact decimal text."""

    _text: str

    def __new__(cls, value: Decimal) -> _Number:
        number = super().__new__(cls, value)
        number._text = format(value, "f")
        return number

    def __str__(self) -> str:
        return self._text

    __repr__ = __str__


class _Written(Mapping[str, object]):
    """A mapping that writes itself as its text, not as its entries."""

    _values: dict[str, object]
    _text: str

    def __getitem__(self, key: str) -> object:
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __str__(self) -> str:
        return self._text

    def __liquid__(self, hint: ContextHint, context: RenderContext) -> object:
        return self._text if hint in ("output", "string") else self


class _Amount(_Written):
    """An amount: `amount` and `currency`, written as `3.650,00 EUR` in the locale."""

    def __init__(self, money: Money, locale: str) -> None:
        self._values: dict[str, object] = {
            "amount": _Number(money.amount),
            "currency": money.currency,
        }
        self._text = format_currency(
            money.amount, money.currency, "#,##0.00 ¤¤", locale=locale, currency_digits=True
        )


class _Period(_Written):
    """A period: `start` and `end` (dates for `date` and `datetime`), written in ISO 8601 by
    what it is: `2026-09`, `2026-W38`, `2026-Q3`, `2026`, a day as `2026-09-15`, else its ends,
    `2026-09-01/2026-09-14` (`Period.notation`)."""

    def __init__(self, period: Period) -> None:
        self._values: dict[str, object] = {"start": period.start, "end": period.end}
        self._text = period.notation


def _mapping(values: Mapping[str, TemplateValue], locale: str) -> dict[str, object]:
    return {key: _value(value, locale) for key, value in values.items() if value is not None}


def _value(value: TemplateValue, locale: str) -> object:
    match value:
        case bool() | str() | int() | date():
            return value
        case Decimal():
            return _Number(value)
        case Money():
            return _Amount(value, locale)
        case Period():
            return _Period(value)
        case Mapping():
            return _mapping(value, locale)
        case Sequence():
            return [_value(item, locale) for item in value if item is not None]
    raise TypeError(f"not a template value: {type(value).__name__}")
