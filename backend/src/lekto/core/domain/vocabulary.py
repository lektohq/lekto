"""The words Lekto reads and writes in documents, by language, in one module of the core
(the search's stop words and synonyms stay in language files): the names of the months and
their other spellings, how dates are written in figures, the words between the ends of a span, of
a week and a quarter, of yes and no, of currencies, and those beside an account number that say
whose it is.
`periods`, `evidence`, `holders`, the identifiers and the index build their patterns from them; a
further language or spelling is added here."""

MONTH_NAMES: dict[str, tuple[str, ...]] = {
    "de": (
        "Januar",
        "Februar",
        "März",
        "April",
        "Mai",
        "Juni",
        "Juli",
        "August",
        "September",
        "Oktober",
        "November",
        "Dezember",
    ),
    "en": (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ),
}
"""The names of the months, by language, January first."""

DATE_NOTATIONS = ("%d.%m.%Y",)
"""How a date is searched for in figures besides ISO 8601."""
MONTH_NOTATIONS = ("%m/%Y", "%m.%Y")
"""How a month of a year is searched for in figures besides ISO 8601."""

# Other ways to write the months than their names: Austrian, without umlauts, abbreviated.
OTHER_MONTH_SPELLINGS = (
    ("jänner", "jaenner", "jan"),
    ("feb",),
    ("maerz", "mär", "mrz", "mar"),
    ("apr",),
    (),
    ("jun",),
    ("jul",),
    ("aug",),
    ("sept", "sep"),
    ("okt", "oct"),
    ("nov",),
    ("dez", "dec"),
)

DATE_MONTH_WORDS: tuple[str, ...] = (
    *("jan", "januar", "january"),
    *("feb", "februar", "february"),
    *("mär", "märz", "maer", "maerz", "mar", "march"),
    *("apr", "april"),
    *("mai", "may"),
    *("jun", "juni", "june"),
    *("jul", "juli", "july"),
    *("aug", "august"),
    *("sep", "sept", "september"),
    *("okt", "oktober", "oct", "october"),
    *("nov", "november"),
    *("dez", "dezember", "dec", "december"),
)
"""A month before a year that makes a value a date and no number (`März 2019`, `Nov. 2023`),
lower case, each optionally with a full stop (`identifiers.base.is_date`). Narrowed only, never
widened."""

SPAN_WORDS: tuple[str, ...] = (
    "bis",
    "bis zum",
    "bis einschl",
    "bis einschl.",
    "bis einschließlich",
    "to",
    "until",
    "through",
)
"""Between the ends of a span (`1. bis 30. September 2026`), besides dashes."""

WEEK_WORDS: tuple[str, ...] = ("kw", "kalenderwoche", "calendar week", "week", "wk")
"""Before the number of a week (`KW 38`), each optionally with a full stop."""

WEEK_ABBREVIATION = "KW"
"""How the index writes a week (`KW 38 2026`)."""

QUARTER_WORDS: tuple[str, ...] = ("quartal", "quarter")
"""Beside the number of a quarter (`3. Quartal`, `quarter 3`)."""

QUARTER_ABBREVIATION = "Q"
"""Before the number of a quarter, in a document and in the index (`Q3 2026`)."""

TRUTH_WORDS: dict[str, bool] = {
    "true": True,
    "yes": True,
    "ja": True,
    "false": False,
    "no": False,
    "nein": False,
}
"""Yes and no as a document writes them, lower case."""

CURRENCY_WORDS: dict[str, set[str]] = {
    "€": {"EUR"},
    "euro": {"EUR"},
    "euros": {"EUR"},
    "$": {"USD"},
    "dollar": {"USD"},
    "dollars": {"USD"},
    "£": {"GBP"},
    "pfund": {"GBP"},
    "¥": {"JPY", "CNY"},
    "fr.": {"CHF"},
    "sfr.": {"CHF"},
    "sfr": {"CHF"},
    "franken": {"CHF"},
    "kč": {"CZK"},
    "zł": {"PLN"},
    "kr": {"SEK", "NOK", "DKK"},
    "kr.": {"SEK", "NOK", "DKK"},
}
"""Signs and names of currencies, lower case, with the ISO 4217 codes they may mean."""

CURRENCY_SIGNS = "".join(word for word in CURRENCY_WORDS if len(word) == 1)
"""The signs among them (`€$£¥`)."""

CURRENCY_ABBREVIATIONS = frozenset({"fr.", "sfr", "sfr.", "kr", "kr."})
"""Those among them that may be another word too (`Mo. - Fr.`)."""

# --- whose a bank account is (`holders`) ------------------------------------------------------
# Patterns, lower case: `(en)?` for an ending, `\s+` between two words.

BANK_WORDS: tuple[str, ...] = (
    *(r"bank", r"\bbk\b", r"landesbk", r"sparkasse", r"raiffeisen", r"\bbic\b", r"swift"),
    *(r"kreditinstitut", r"\beg\b", r"\bblz\b", r"sort\s+code", r"routing"),
)
"""In the line of a bank, not of a holder's name."""

STREET_WORDS: tuple[str, ...] = (r"str(\.|aße|asse)\s*", r"\bweg\s+", r"\bplatz\s+")
"""Before the number of a house."""

STREET_WORDS_AFTER: tuple[str, ...] = ("street", "road", "avenue", "lane", "drive")
"""After the number of a house and the name of its street."""

BOOKING_WORDS: tuple[str, ...] = (
    *(r"lastschrift(en)?", r"gutschrift(en)?", r"belastung(en)?", r"überweisung(en)?"),
    *(r"uberweisung(en)?", r"dauerauftr\w*", r"zahlungseingang", r"zahlungsausgang", r"umsätze"),
    *(r"buchung(en)?", r"miete", r"gehalt", r"lohn", r"direct\s+debits?", r"credits?", r"debits?"),
    *(r"transfers?", r"standing\s+orders?", r"payments?", r"transactions?", r"rent", r"salary"),
)
"""At the start of a line that names a kind of booking, not a person."""

_VAT = r"((ust|umsatzsteuer)[-.\s]*id\w*|vat\b)"

SENDER_WORDS: tuple[str, ...] = (
    *(r"unser(e|em)?\s+(konto|bankverbindung)", r"bankverbindung", r"zahlbar\s+an\s+uns"),
    *(r"auf\s+unser", r"our\s+(account|bank\s+details)", r"bank\s+details"),
    *(r"pay(able)?\s+to\s+us", r"remit\s+to", rf"unser(e|er)?\s+{_VAT}", rf"our\s+{_VAT}"),
)
"""Beside a number of who wrote the document."""

RECIPIENT_WORDS: tuple[str, ...] = (
    *(r"ihre?[ms]?\s+(kontos?|iban|bankverbindung)", r"kontoinhaber", r"von\s+ihrem\s+konto"),
    *(r"your\s+(account|iban|bank\s+details)", r"account\s+holder", r"from\s+your\s+account"),
    *(rf"ihre?r?\s+{_VAT}", rf"your\s+{_VAT}"),
)
"""Beside a number of who the document is for."""

TARGET_WORDS: tuple[str, ...] = (
    *(r"überweisung", r"uberweisung", r"auszahlung", r"gutschrift\s+auf", r"empfänger"),
    *(r"begünstigter", r"zahlungsempfänger", r"auftraggeber", r"payee", r"beneficiary"),
    *(r"pay\s+to", r"paid\s+to", r"transfer\s+to"),
)
"""Beside a number money goes to or comes from: a party's of a booking."""
