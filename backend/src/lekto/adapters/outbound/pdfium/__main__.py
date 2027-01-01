"""`python -m lekto.adapters.outbound.pdfium TASK ARGS...`: read a PDF with PDFium in a process
of its own, with the limits its parent sets (`child`). The tasks:

- `text-layer PDF`: what its text layer needs from the OCR (`library.text_layer`)
- `pages PDF TARGET WIDTH PREVIEW_WIDTH`: its page images (`pages.render`)
- `parse PDF TEXT STRUCTURE`: its text as it is set (`layout.parse`)
- `locate PDF`, the texts as JSON on the standard input: their places (`locator.locate`)

A child starts for each PDF and each step: it loads only the module of its task, and nothing that
only the parent needs (the lazy imports here and in the modules of the tasks)."""

import sys

from lekto.adapters.outbound.system.child import Task, serve
lazy from lekto.adapters.outbound.pdfium.layout import parse_task
lazy from lekto.adapters.outbound.pdfium.library import MODULE, text_layer_task
lazy from lekto.adapters.outbound.pdfium.locator import locate_task
lazy from lekto.adapters.outbound.pdfium.pages import render_task

TASKS: dict[str, Task] = {
    "text-layer": lambda args, input: text_layer_task(args, input),
    "pages": lambda args, input: render_task(args, input),
    "parse": lambda args, input: parse_task(args, input),
    "locate": lambda args, input: locate_task(args, input),
}

if __name__ == "__main__":
    sys.exit(serve(MODULE, TASKS, sys.argv[1:]))
