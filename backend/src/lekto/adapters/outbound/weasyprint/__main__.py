"""`python -m lekto.adapters.outbound.weasyprint mail LOCALE MAIL TARGET`: set the mail `MAIL` as
the PDF `TARGET`, in a process of its own (`system.child`); `WeasyPrintMailRenderer` runs it with
its limits. Prints what it set as JSON (`pages`, `renderer`, `pdfa`)."""

import sys

from lekto.adapters.outbound.system.child import serve
from lekto.adapters.outbound.weasyprint.renderer import CHILD, TASK, mail_task

if __name__ == "__main__":
    sys.exit(serve(CHILD, {TASK: mail_task}, sys.argv[1:]))
