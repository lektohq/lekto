"""Mails for the tests, built with `email` of the standard library.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import base64
import hashlib
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default
from urllib.parse import quote

from lekto.core.domain.mail import MailLogin, MailSecurity
from lekto.core.domain.mail_intake import SMALL_IMAGE
from lekto.core.domain.mail_oauth import OAuthClient, OAuthProvider

LOGIN = MailLogin(
    host="imap.example.test",
    port=993,
    security=MailSecurity.TLS,
    username="household@example.test",
    password="right",
)
"""The account the tests sign in to, on the memory mail server."""

OAUTH_CLIENT = OAuthClient(
    provider=OAuthProvider.CUSTOM,
    client_id="lekto-mail",
    authorize_url="https://login.example.test/authorize",
    token_url="https://login.example.test/token",
    scopes=("mail.read", "offline_access"),
)
"""The client of a mailbox that signs in to `LOGIN`'s server with OAuth."""

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
PDF = b"%PDF-1.7\n% a test attachment\n%%EOF\n"


def plain_mail(
    subject: str = "Ihre Rechnung Oktober", text: str = "Hallo Erika,\n\nanbei."
) -> bytes:
    message = EmailMessage()
    message["From"] = "Stadtwerke Musterstadt <rechnung@stadtwerke.example>"
    message["To"] = "Erika Mustermann <erika@example.test>"
    message["Date"] = "Wed, 04 Nov 2026 10:00:00 +0100"
    message["Message-ID"] = (
        f"<{hashlib.sha256(subject.encode()).hexdigest()[:16]}@stadtwerke.example>"
    )
    message["Subject"] = subject
    message.set_content(text)
    return bytes(message)


def rich_mail(html: str | None = None) -> bytes:
    """Text and HTML with a picture by `cid:`, a PDF attached, and a forwarded mail."""
    message = EmailMessage()
    message["From"] = "Stadtwerke Musterstadt <rechnung@stadtwerke.example>"
    message["To"] = "Erika Mustermann <erika@example.test>, ben@example.test"
    message["Cc"] = "Buchhaltung <buchhaltung@example.test>"
    message["Date"] = "Wed, 04 Nov 2026 10:00:00 +0100"
    message["Message-ID"] = "<rechnung-4711@stadtwerke.example>"
    message["Subject"] = "=?utf-8?q?Ihre_Rechnung_=C3=BCber_123=2C45_=E2=82=AC?="
    message.set_content("Hallo Erika,\n\nanbei die Rechnung über 123,45 €.\n")
    message.add_alternative(
        html
        or (
            "<html><head><style>p { color: #333 }</style></head><body>"
            "<p>Hallo <b>Erika</b>,</p><p>anbei die Rechnung über 123,45 €.</p>"
            '<img src="cid:logo@stadtwerke"></body></html>'
        ),
        subtype="html",
    )
    alternative = message.get_payload()[1]  # type: ignore[index]
    assert isinstance(alternative, EmailMessage)
    alternative.add_related(PNG, maintype="image", subtype="png", cid="<logo@stadtwerke>")
    message.add_attachment(PDF, maintype="application", subtype="pdf", filename="Rechnung 4711.pdf")
    inner = EmailMessage()
    inner["From"] = "ben@example.test"
    inner["Subject"] = "Vertrag"
    inner["Date"] = "Mon, 03 Nov 2026 08:00:00 +0000"
    inner.set_content("Der Vertrag.")
    message.add_attachment(inner)
    return bytes(message)


def apple_mail() -> bytes:
    """As Apple Mail sends a mail with a PDF: its HTML split around what it
    shows inline, the PDF and a photo `inline` with a file name, and a logo the second part of
    the HTML embeds by `cid:`."""
    pdf = base64.b64encode(PDF).decode()
    png = base64.b64encode(PNG).decode()
    photo = base64.b64encode(PNG + bytes(SMALL_IMAGE)).decode()  # larger than a logo
    return (
        "From: Erika Mustermann <erika@example.test>\r\n"
        "To: dms@example.test\r\n"
        "Subject: Ein Test mit Anhang\r\n"
        "Date: Fri, 06 Nov 2026 09:27:00 +0100\r\n"
        "Message-ID: <apple-1@example.test>\r\n"
        "MIME-Version: 1.0\r\n"
        'Content-Type: multipart/alternative; boundary="alt"\r\n'
        "\r\n"
        "--alt\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "\r\n"
        "Hallo,\r\nanbei die Rechnung.\r\n"
        "--alt\r\n"
        'Content-Type: multipart/mixed; boundary="mix"\r\n'
        "\r\n"
        "--mix\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        "\r\n"
        "<html><body><p>Hallo,</p><p>anbei die Rechnung.</p></body></html>\r\n"
        "--mix\r\n"
        'Content-Type: application/pdf; name="Rechnung.pdf"\r\n'
        'Content-Disposition: inline; filename="Rechnung.pdf"\r\n'
        "Content-Transfer-Encoding: base64\r\n"
        "\r\n"
        f"{pdf}\r\n"
        "--mix\r\n"
        'Content-Type: image/png; name="Foto.png"\r\n'
        'Content-Disposition: inline; filename="Foto.png"\r\n'
        "Content-Transfer-Encoding: base64\r\n"
        "\r\n"
        f"{photo}\r\n"
        "--mix\r\n"
        'Content-Type: image/png; name="Logo.png"\r\n'
        'Content-Disposition: inline; filename="Logo.png"\r\n'
        "Content-ID: <Logo@Example>\r\n"
        "Content-Transfer-Encoding: base64\r\n"
        "\r\n"
        f"{png}\r\n"
        "--mix\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        "\r\n"
        '<html><body><p>Gruß</p><img src="cid:logo@example"></body></html>\r\n'
        "--mix--\r\n"
        "--alt--\r\n"
    ).encode()


def named_attachments_mail(*names: str, subject: str = "Ihre Unterlagen") -> bytes:
    """A mail with a PDF under each of `names`, written as a sender may (RFC 2231, so path
    separators and control characters come through), and `subject` as it stands (it may be an
    encoded word)."""
    message = EmailMessage()
    message["From"] = "Muster Versicherung <post@versicherung.example>"
    message["To"] = "Jane Doe <jane@example.test>"
    message["Date"] = "Wed, 04 Nov 2026 10:00:00 +0100"
    message["Message-ID"] = (
        f"<{hashlib.sha256(repr(names).encode()).hexdigest()[:16]}@example.test>"
    )
    message["Subject"] = "placeholder"
    message.set_content("Anbei die Unterlagen.")
    for index, _ in enumerate(names):
        message.add_attachment(
            PDF + f"% {index}\n".encode(),
            maintype="application",
            subtype="pdf",
            filename=f"placeholder-{index}.pdf",
        )
    data = bytes(message)
    data = data.replace(b"Subject: placeholder", b"Subject: " + subject.encode(), 1)
    for index, name in enumerate(names):
        encoded = "utf-8''" + quote(name, safe="")
        data = data.replace(
            f'filename="placeholder-{index}.pdf"'.encode(), f"filename*={encoded}".encode(), 1
        )
    return data


def with_attachments(subject: str, *files: tuple[str, bytes]) -> bytes:
    """A mail with a PDF for each of `files` (its name, its content)."""
    message = _mail("Stadtwerke <rechnung@stadtwerke.example>", subject, "Anbei.")
    for name, data in files:
        message.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    return bytes(message)


def forwarding(subject: str, mail: bytes) -> bytes:
    """`mail` as an attachment of one that says nothing itself."""
    outer = _mail("Ben <ben@example.test>", subject, "")
    outer.add_attachment(message_from_bytes(mail, _class=EmailMessage, policy=default))
    return bytes(outer)


def _mail(sender: str, subject: str, text: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["Date"] = "Wed, 04 Nov 2026 10:00:00 +0100"
    message["Subject"] = subject
    message.set_content(text)
    return message


def nested_mail(depth: int) -> bytes:
    """A mail attached in a mail, `depth` deep, written by hand."""
    data = plain_mail("Innen")
    for level in range(depth):
        boundary = f"level-{level}".encode()
        data = (
            b"From: Jane Doe <jane@example.test>\r\nTo: John Doe <john@example.test>\r\n"
            b"Subject: Weitergeleitet " + str(level).encode() + b"\r\n"
            b"Date: Wed, 04 Nov 2026 10:00:00 +0100\r\n"
            b"Message-ID: <nested-" + str(level).encode() + b"@example.test>\r\n"
            b"MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary="
            + boundary
            + b"\r\n\r\n"
            b"--" + boundary + b"\r\nContent-Type: message/rfc822\r\n\r\n" + data + b"\r\n"
            b"--" + boundary + b"--\r\n"
        )
    return data
