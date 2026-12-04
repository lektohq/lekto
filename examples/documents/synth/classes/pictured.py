"""Documents whose deciding hint stands only in a picture, for the page images that go to the
language model with the text (`LEKTO_LLM_PAGE_IMAGES`): invoices whose sender only its logo
names, and forms whose ticked box says what they are. All are born digital, so their text layer
holds neither: the name is drawn into the logo's picture, a tick is drawn, not written. Their
manifest entries say what only the pictures show (`pictured`)."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from PIL import Image, ImageDraw

from synth import contacts as c
from synth.classes.common import vat
from synth.document import Doc, doc, money
from synth.fonts import SANS, SANS_BOLD, Font, truetype
from synth.household import LENA, MAX, Person, address
from synth.layout import BLACK, GREY, WHITE, Page
from synth.letter import LEFT, RIGHT, Sender
from synth.numbers import euro, german

D = Decimal
_PX_PER_MM = 12


def wordmark(sender: Sender, h: float = 24) -> Image.Image:
    """The sender's mark with its name and tagline beside it, as one picture `h` millimetres
    high (`_PX_PER_MM`) and as wide as they need: the name is no text of the page."""
    px = _PX_PER_MM
    family = sender.style.family
    name = truetype(Font(family, bold=True), 8 * px)
    small = truetype(Font(family), 3.6 * px)
    side = h - 4
    needed = max(name.getlength(sender.head_name), small.getlength(sender.style.tagline))
    image = Image.new("RGB", (round((side + 6) * px + needed), round(h * px)), WHITE)
    draw = ImageDraw.Draw(image)
    accent = sender.style.accent
    draw.ellipse((0, 2 * px, side * px, (2 + side) * px), fill=accent)
    draw.polygon(
        [
            (side * 0.5 * px, 5 * px),
            (side * 0.8 * px, (2 + side * 0.55) * px),
            (side * 0.5 * px, (side - 1) * px),
            (side * 0.2 * px, (2 + side * 0.55) * px),
        ],
        fill=WHITE,
    )
    draw.text(((side + 4) * px, 3 * px), sender.head_name, font=name, fill=accent)
    if sender.style.tagline:
        draw.text(((side + 4) * px, 14 * px), sender.style.tagline, font=small, fill=GREY)
    return image


def logo_invoice(
    sender: Sender,
    number: str,
    day: date,
    items: Sequence[tuple[str, Decimal, str, Decimal]],
    *,
    cls: str,
    title: str,
    paid: str,
) -> Doc:
    """An invoice to Max whose sender only its logo names: no back address with the name, no
    name in the footer, no web or mail address that spells it, no bank details."""
    page = Page()
    mark = wordmark(sender)
    page.picture(LEFT, 12, mark.width / _PX_PER_MM, mark.height / _PX_PER_MM, mark)
    back = f"{sender.street} · {sender.city}"
    page.text(LEFT, 57, back, SANS, 7)
    page.line((LEFT, 58.2), (LEFT + 52, 58.2), width=0.3)
    y = 66.0
    for line in address(MAX, day):
        page.text(LEFT, y, line, SANS, 10)
        y += 4.5
    y = 52.0
    for label, value in (("Rechnungsnummer", number), ("Datum", german(day))):
        page.text(125, y, label, SANS, 8, color=GREY)
        page.text(RIGHT, y, value, SANS, 8.5, "right")
        y += 4.4
    page.text(LEFT, 100, f"Rechnung Nr. {number}", SANS_BOLD, 12)
    page.text(LEFT, 110, "Guten Tag Herr Mustermann,", SANS, 10)
    page.text(LEFT, 116, "vielen Dank für Ihren Auftrag. Wir berechnen:", SANS, 10)
    y = 126.0
    for label, x, align in (
        ("Leistung", LEFT, "left"),
        ("Menge", 130, "right"),
        ("Einzelpreis", 160, "right"),
        ("Gesamt", RIGHT, "right"),
    ):
        page.text(x, y, label, SANS_BOLD, 9, align)
    page.line((LEFT, y + 2), (RIGHT, y + 2), width=0.4)
    net = D("0")
    for text, quantity, unit, price in items:
        y += 7
        line_total = (quantity * price).quantize(D("0.01"))
        net += line_total
        page.text(LEFT, y, text, SANS, 9)
        page.text(130, y, f"{quantity.normalize():f} {unit}", SANS, 9, "right")
        page.text(160, y, euro(price), SANS, 9, "right")
        page.text(RIGHT, y, euro(line_total), SANS, 9, "right")
    tax = vat(net)
    gross = net + tax
    page.line((LEFT, y + 3), (RIGHT, y + 3), width=0.4)
    for label, value, font in (
        ("Nettobetrag", net, SANS),
        ("zzgl. 19 % USt.", tax, SANS),
        ("Gesamtbetrag", gross, SANS_BOLD),
    ):
        y += 6.5
        page.text(160, y, label, font, 9, "right")
        page.text(RIGHT, y, f"{euro(value)} EUR", font, 9, "right")
    page.text(LEFT, y + 14, f"Betrag dankend erhalten ({paid} am {german(day)}).", SANS, 10)
    page.text(LEFT, y + 21, "Mit freundlichen Grüßen", SANS, 10)
    footer = f"{sender.street} · {sender.city} · {sender.phone} · USt-IdNr. {sender.vat_id}"
    page.text(page.width / 2, 285, footer, SANS, 7, "center", GREY)
    return doc(
        cls,
        "Rechnung",
        sender,
        day,
        title,
        [page],
        fields={"Betrag": money(gross), "Rechnungsnummer": number},
        facts=[("invoice_number", number, "own"), ("vat_id", sender.vat_id)],
        download=f"Rechnung_{number}.pdf",
        pictured={"contact": sender.name},
    )


def _box(page: Page, x: float, y: float, ticked: bool) -> None:
    """A box to tick (`y`: the baseline of its label), crossed where ticked: lines, no text."""
    page.rect(x, y - 3.6, 4.2, 4.2, stroke=BLACK, width=0.35)
    if ticked:
        page.line((x + 0.6, y - 3.0), (x + 3.6, y), width=0.7)
        page.line((x + 3.6, y - 3.0), (x + 0.6, y), width=0.7)


def ticked_form(
    sender: Sender,
    day: date,
    heading: str,
    filled: Sequence[tuple[str, str]],
    options: Sequence[str],
    ticked: int,
    *,
    cls: str,
    document_type: str,
    title: str,
    word: str,
    signer: Person = MAX,
    note: str = "",
) -> Doc:
    """A form of `sender`, filled in on a computer and printed to PDF: what was typed into it,
    and `options` with a box each, of which the one at `ticked` is crossed. `word`: what the
    ticked box decides, for the title or the type of the document."""
    page = Page()
    accent = sender.style.accent
    page.rect(0, 0, page.width, 24, fill=accent)
    page.text(LEFT, 15, sender.head_name, Font(sender.style.family, bold=True), 16, color=WHITE)
    page.text(RIGHT, 15, "Formular", SANS, 10, "right", WHITE)
    page.text(LEFT, 40, heading, SANS_BOLD, 14)
    page.text(LEFT, 47, f"Bitte zurück an: {sender.name}, {sender.street}, {sender.city}", SANS, 8)
    y = 60.0
    for label, value in filled:
        page.text(LEFT, y, label, SANS, 8, color=GREY)
        page.rect(70, y - 4.5, RIGHT - 70, 6.2, stroke=GREY, width=0.3)
        page.text(72, y, value, SANS, 10)
        y += 9
    y += 5
    page.text(LEFT, y, "Ich beantrage / teile mit (bitte ankreuzen):", SANS_BOLD, 10)
    for index, option in enumerate(options):
        y += 9
        _box(page, LEFT, y, index == ticked)
        page.text(LEFT + 7, y, option, SANS, 10)
    if note:
        y += 14
        page.text(LEFT, y, note, SANS, 9)
    y += 22
    page.text(LEFT, y, f"Musterstadt, {german(day)}", SANS, 10)
    page.text(120, y, signer.name, Font("hand"), 13)
    page.line((LEFT, y + 2), (90, y + 2), width=0.3)
    page.line((120, y + 2), (RIGHT, y + 2), width=0.3)
    page.text(LEFT, y + 6, "Ort, Datum", SANS, 7, color=GREY)
    page.text(120, y + 6, "Unterschrift", SANS, 7, color=GREY)
    footer = f"{sender.name} · {sender.street} · {sender.city}"
    page.text(page.width / 2, 285, footer, SANS, 7, "center", GREY)
    return doc(
        cls,
        document_type,
        sender,
        day,
        title,
        [page],
        layout="form",
        download=f"{heading.replace(' ', '_')}.pdf",
        pictured={"ticked": word},
    )


def garden_invoice(day: date) -> Doc:
    return logo_invoice(
        c.GAERTNEREI,
        "2025-0412",
        day,
        [
            ("Hecke schneiden, Grünschnitt entsorgen", D("6"), "Std.", D("48.00")),
            ("Rasen vertikutieren und nachsäen", D("1"), "pauschal", D("145.00")),
            ("Rasensaat, Dünger", D("1"), "pauschal", D("38.50")),
        ],
        cls="garden-invoice",
        title="Rechnung Gartenpflege Mai 2025",
        paid="Kartenzahlung",
    )


def bike_invoice(day: date) -> Doc:
    return logo_invoice(
        c.FAHRRAD,
        "W-8812",
        day,
        [
            ("Inspektion Kinderrad", D("1"), "pauschal", D("39.00")),
            ("Bremsbeläge vorn und hinten", D("2"), "Paar", D("12.90")),
            ("Schlauch 20 Zoll", D("1"), "Stück", D("7.50")),
        ],
        cls="bike-invoice",
        title="Rechnung Inspektion Kinderrad",
        paid="bar",
    )


def club_pause(day: date) -> Doc:
    return ticked_form(
        c.TSV,
        day,
        "Änderungsmeldung Mitgliedschaft",
        [
            ("Mitglied", LENA.name),
            ("Mitgliedsnummer", "1890-3317"),
            ("Abteilung", "Schwimmen"),
            ("Erziehungsberechtigt", MAX.name),
        ],
        [
            "Adressänderung",
            "Wechsel der Abteilung",
            "Kündigung der Mitgliedschaft zum Jahresende",
            "Ruhen der Mitgliedschaft für ein halbes Jahr",
        ],
        3,
        cls="club-change",
        document_type="Antrag",
        title="Ruhen der Mitgliedschaft TSV Lena",
        word="Ruhen",
    )


def family_insurance(day: date) -> Doc:
    return ticked_form(
        c.GESUNDKASSE,
        day,
        "Antrag zur Versicherung",
        [
            ("Versicherte Person", MAX.name),
            ("Versichertennummer", MAX.health_insurance_number),
            ("Angehörige", f"{LENA.name}, geb. {german(LENA.born)}"),
        ],
        [
            "Änderung der Bankverbindung",
            "Familienversicherung der Angehörigen",
            "Wahltarif Krankengeld",
            "Teilnahme am Bonusprogramm",
        ],
        1,
        cls="insurance-application",
        document_type="Antrag",
        title="Antrag Familienversicherung Lena",
        word="Familienversicherung",
    )
