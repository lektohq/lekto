"""The WeasyPrint adapter of `MailRenderer`.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-pdf.md`."""

import html
import re
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any, cast
lazy from importlib.metadata import version

from lekto.adapters.outbound.system import child
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.mail_intake import Letter
from lekto.core.domain.mail_message import MailMessage, MailPart, address_line, read_mail
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.mail_renderer import MailRenderer, RenderedMail

CHILD = "lekto.adapters.outbound.weasyprint"
"""The module the child process runs (`__main__`)."""
TASK = "mail"
"""Its task: `mail LOCALE MAIL TARGET` (`mail_task`)."""
ENDS = child.Ends(too_complex=because(ReasonCode.MAIL_TOO_COMPLEX))
"""What a mail is that a child cannot finish: `mail_too_complex` for one that needs more memory or
time than the child has, at once; a child that ends any other way is an error of Lekto's, tried
again."""

PDF_VARIANT = "pdf/a-3b"
"""PDF/A-3b."""

_LABELS = {
    "de": {
        "kind": "E-Mail",
        "from": "Von",
        "to": "An",
        "cc": "Kopie",
        "date": "Datum",
        "subject": "Betreff",
        "attachments": "Anhänge",
        "left": "Nicht übernommen",
        "none": "(ohne Betreff)",
        "moment": "%d.%m.%Y, %H:%M UTC",
    },
    "en": {
        "kind": "E-mail",
        "from": "From",
        "to": "To",
        "cc": "Cc",
        "date": "Date",
        "subject": "Subject",
        "attachments": "Attachments",
        "left": "Not taken",
        "none": "(no subject)",
        "moment": "%Y-%m-%d %H:%M UTC",
    },
}

_BASE = """
@page { size: A4; margin: 16mm 15mm 18mm; }
body { font: 10pt/1.45 "Nimbus Sans", "DejaVu Sans", sans-serif; color: #1b1a17; }
"""
"""The page and a plain font, before the mail's own styles, which may change them."""

_STYLE = """
.lekto-head { font: 9.5pt/1.4 "Nimbus Sans", "DejaVu Sans", sans-serif !important;
  color: #1b1a17 !important; background: #fff !important; margin: 0 0 6mm !important;
  padding: 0 0 3mm !important; border-bottom: 0.6pt solid #b9b5ad !important; }
.lekto-head .lekto-kind { font-size: 8pt !important; letter-spacing: 0.06em;
  color: #5f5c55 !important; text-transform: uppercase; margin: 0 0 1.5mm !important; }
.lekto-head .lekto-subject { font-size: 13pt !important; font-weight: 600 !important;
  margin: 0 0 2mm !important; }
.lekto-head .lekto-row { margin: 0 !important; padding: 0 !important; }
.lekto-head .lekto-label { display: inline-block; min-width: 18mm; color: #5f5c55 !important; }
.lekto-text { font: 10pt/1.45 "Nimbus Sans", "DejaVu Sans", sans-serif; white-space: pre-wrap;
  overflow-wrap: anywhere; margin: 0; }
img { max-width: 100%; }
"""

_STYLE_BLOCK = re.compile(r"<style\b[^>]*>.*?</style>", re.IGNORECASE | re.DOTALL)
_BODY = re.compile(r"<body\b[^>]*>(.*?)(?:</body>|$)", re.IGNORECASE | re.DOTALL)
_HEAD = re.compile(r"<head\b[^>]*>.*?</head>", re.IGNORECASE | re.DOTALL)
_SCRIPT = re.compile(r"<script\b[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)


class WeasyPrintMailRenderer(MailRenderer):
    """Sets each mail in a child process (`python -m lekto.adapters.outbound.weasyprint`) with a
    time limit. `language`: the language of the head
    (ISO 639-1: `de`, else English; the composition takes it from the templates' locale);
    `timeout`: the child is killed after it; `memory`: the address space the child may take
    (`run_process`). A mail that needs more of either is too complex (`ENDS`)."""

    def __init__(self, language: str, *, timeout: timedelta, memory: int | None = None) -> None:
        self._locale = language
        self._timeout = timeout
        self._memory = memory

    @property
    def language(self) -> str:
        return self._locale

    async def render(self, mail: Path, target: Path) -> RenderedMail:
        answer = await child.run_child(
            CHILD,
            TASK,
            [self._locale, str(mail), str(target)],
            timeout=self._timeout,
            memory=self._memory,
            ends=ENDS,
        )
        try:
            data = cast(dict[str, Any], answer)
            return RenderedMail(
                pages=int(data["pages"]), renderer=str(data["renderer"]), pdfa=bool(data["pdfa"])
            )
        except KeyError, TypeError, ValueError:
            raise RuntimeError("setting the mail gave no usable answer") from None


def mail_task(args: Sequence[str], _: JsonValue) -> JsonValue:
    """The child's task: set the mail `MAIL` as the PDF `TARGET` (`set_mail`)."""
    locale, mail, target = args
    rendered = set_mail(Path(mail), Path(target), locale)
    return {"pages": rendered.pages, "renderer": rendered.renderer, "pdfa": rendered.pdfa}


def set_mail(mail: Path, target: Path, locale: str) -> RenderedMail:
    """Write the mail `mail` as a PDF to `target`, in this process: what the child of
    `WeasyPrintMailRenderer.render` does. UnprocessableDocumentError if it is no mail."""
    # Imported here, in the child only.
    import weasyprint

    message = read_mail(mail.read_bytes())
    page = weasyprint.HTML(string=page_of(message, locale), url_fetcher=_fetcher(message.pictures))
    document = page.render()
    document.write_pdf(target, pdf_variant=PDF_VARIANT)
    return RenderedMail(
        pages=len(document.pages), renderer=f"weasyprint {version('weasyprint')}", pdfa=True
    )


def page_of(message: MailMessage, locale: str) -> str:
    """The HTML the PDF is set from, its head in `locale` (`de`, else English)."""
    labels = _LABELS.get(locale.split("-")[0].lower(), _LABELS["en"])
    styles, body = _content(message)
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f"<style>{_BASE}</style>{styles}<style>{_STYLE}</style></head><body>"
        f"{_head(message, labels)}{body}</body></html>"
    )


def _head(message: MailMessage, labels: dict[str, str]) -> str:
    letter = Letter(message)
    rows = [
        ("from", address_line(message.sender)),
        ("to", address_line(message.to)),
        ("cc", address_line(message.cc)),
        ("date", "" if message.date is None else message.date.strftime(labels["moment"])),
        ("attachments", ", ".join(_names(letter.taken))),
        ("left", ", ".join(_names(letter.left))),
    ]
    lines = "".join(
        f'<p class="lekto-row"><span class="lekto-label">{labels[key]}</span> '
        f"{html.escape(value)}</p>"
        for key, value in rows
        if value
    )
    subject = message.subject or labels["none"]
    return (
        f'<header class="lekto-head"><p class="lekto-kind">{labels["kind"]}</p>'
        f'<p class="lekto-subject">{html.escape(subject)}</p>{lines}</header>'
    )


def _content(message: MailMessage) -> tuple[str, str]:
    """The mail's own styles and body: of its HTML, else its text."""
    if message.html is not None:
        source = _SCRIPT.sub("", message.html)
        styles = "".join(_STYLE_BLOCK.findall(source))
        found = _BODY.search(source)
        body = found[1] if found else _HEAD.sub("", source)
        return styles, f'<div class="lekto-mail">{body}</div>'
    return "", f'<pre class="lekto-text">{html.escape(message.text or "")}</pre>'


def _names(parts: tuple[MailPart, ...]) -> list[str]:
    return [part.filename for part in parts if part.filename]


def _fetcher(pictures: tuple[MailPart, ...]) -> Any:
    """A fetcher of the pictures of the mail by `cid:` and `data:` URLs; anything else (the
    network, files) is refused, and WeasyPrint leaves it out."""
    from weasyprint.urls import URLFetcher, URLFetcherResponse

    found = {part.content_id: part for part in pictures if part.content_id}

    class MailFetcher(URLFetcher):  # type: ignore[misc]
        def fetch(self, url: str, headers: Any = None) -> Any:
            if url.lower().startswith("cid:"):
                part = found.get(url[4:].strip("<>"))
                if part is None:
                    raise ValueError("no such picture in the mail")
                return URLFetcherResponse(
                    url, body=part.data, headers={"Content-Type": part.media_type}
                )
            if url.lower().startswith("data:"):
                return super().fetch(url, headers)
            raise ValueError("only pictures of the mail itself are shown")

    return MailFetcher(allowed_protocols=("data", "cid"))
