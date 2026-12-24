"""The domains of free mail: anyone can have an address there, as a customer of a mail or an
internet provider, so the domain tells no contact. Lekto's list, and what an instance adds to it
(`LEKTO_MASTER_DATA_CONTACT_FREE_MAIL_DOMAINS`).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-identifiers.md`.
"""

import re
from collections.abc import Iterable

DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
"""The form of a domain, in lower case."""

# Providers with addresses under `.com`, `.net` and the domains of many countries
# (`yahoo.co.uk`, `gmx.at`, `outlook.com.br`).
_IN_MANY_COUNTRIES = re.compile(
    r"(?:aol|gmx|hotmail|outlook|yahoo)\.(?:com|net|[a-z]{2}|com?\.[a-z]{2})"
)

_DOMAINS = frozenset(
    {
        # everywhere
        *("aim.com", "email.com", "fastmail.com", "fastmail.fm", "gmail.com", "googlemail.com"),
        *("hushmail.com", "icloud.com", "live.com", "mac.com", "mail.com", "me.com", "msn.com"),
        *("pm.me", "proton.me", "protonmail.ch", "protonmail.com", "rocketmail.com", "tuta.io"),
        *("tutamail.com", "tutanota.com", "tutanota.de", "ymail.com", "zohomail.com"),
        *("live.at", "live.be", "live.ca", "live.co.uk", "live.de", "live.dk", "live.fr"),
        *("live.ie", "live.it", "live.nl", "live.no", "live.se"),
        # Germany, Austria, Switzerland
        *("aon.at", "arcor.de", "bluewin.ch", "chello.at", "email.de", "freenet.de"),
        *("hispeed.ch", "mail.de", "mailbox.org", "online.de", "posteo.de", "posteo.net"),
        *("t-online.de", "web.de"),
        # France, Belgium, the Netherlands
        *("bbox.fr", "free.fr", "laposte.net", "neuf.fr", "numericable.fr", "orange.fr", "sfr.fr"),
        *("wanadoo.fr", "scarlet.be", "skynet.be", "telenet.be"),
        *("chello.nl", "hetnet.nl", "home.nl", "kpnmail.nl", "planet.nl", "upcmail.nl"),
        *("xs4all.nl", "ziggo.nl"),
        # Italy, Spain, Portugal
        *("alice.it", "email.it", "fastwebnet.it", "inwind.it", "iol.it", "libero.it", "tin.it"),
        *("tiscali.it", "virgilio.it", "telefonica.net", "terra.es", "sapo.pt"),
        # the United Kingdom, Ireland
        *("blueyonder.co.uk", "btinternet.com", "btopenworld.com", "ntlworld.com"),
        *("talktalk.net", "tiscali.co.uk", "virginmedia.com", "eircom.net"),
        # the north
        *("bredband.net", "comhem.se", "jubii.dk", "luukku.com", "online.no", "suomi24.fi"),
        # the east
        *("azet.sk", "centrum.cz", "centrum.sk", "citromail.hu", "email.cz", "freemail.hu"),
        *("gazeta.pl", "interia.pl", "o2.pl", "onet.eu", "onet.pl", "op.pl", "poczta.fm"),
        *("post.cz", "seznam.cz", "t-online.hu", "tlen.pl", "volny.cz", "vp.pl", "wp.pl"),
        *("zoznam.sk", "bk.ru", "i.ua", "inbox.ru", "list.ru", "mail.ru", "rambler.ru"),
        *("ukr.net", "ya.ru", "yandex.com", "yandex.ru"),
        # the Americas
        *("att.net", "bellsouth.net", "charter.net", "comcast.net", "cox.net", "earthlink.net"),
        *("juno.com", "optonline.net", "sbcglobal.net", "verizon.net"),
        *("shaw.ca", "sympatico.ca", "telus.net", "videotron.ca"),
        *("bol.com.br", "ig.com.br", "terra.com.br", "uol.com.br"),
        # Asia, Australia, New Zealand
        *("126.com", "163.com", "foxmail.com", "qq.com", "sina.com", "sohu.com", "yeah.net"),
        *("daum.net", "hanmail.net", "nate.com", "naver.com", "rediffmail.com"),
        *("docomo.ne.jp", "ezweb.ne.jp", "softbank.ne.jp", "mynet.com"),
        *("bigpond.com", "bigpond.net.au", "iinet.net.au", "optusnet.com.au", "xtra.co.nz"),
    }
)


class FreeMail:
    """Whether a domain is one of free mail (`domain in FREE_MAIL`)."""

    def __init__(self) -> None:
        self._added: frozenset[str] = frozenset()

    def __contains__(self, domain: str) -> bool:
        return (
            domain in _DOMAINS
            or domain in self._added
            or _IN_MANY_COUNTRIES.fullmatch(domain) is not None
        )

    def add_of_instance(self, domains: Iterable[str]) -> None:
        """The domains this instance adds, in place of those set before: once, when Lekto
        starts."""
        self._added = frozenset(domain.lower() for domain in domains)


FREE_MAIL = FreeMail()
