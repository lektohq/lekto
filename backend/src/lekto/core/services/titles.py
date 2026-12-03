"""The title the machine gives a document: the language model's proposal. A type's title
pattern is a rule (`rules.title_rule`), which replaces it as any rule's title does.

A title is the machine's as long as the document has it and the log shows the machine gave
it (or it is the file name): the fields node may replace it, and a rule may set another one
without the document becoming uncertain. A title a person or a rule gave stays.
"""

from collections.abc import Sequence

from lekto.core.domain.classification import TITLE, checks_of
from lekto.core.domain.documents import Document
from lekto.core.domain.pipeline import Node, NodeRun, ProcessingHistory


def machine_title(log: Sequence[NodeRun]) -> str | None:
    """The title the machine gave last: the fields node's title check."""
    for entry in ProcessingHistory(log).newest_first():
        if entry.node is not Node.FIELDS:
            continue
        for check in checks_of(entry.result):
            if check.field == TITLE and isinstance(check.value, str):
                return check.value
    return None


def has_machine_title(document: Document, log: Sequence[NodeRun]) -> bool:
    """Whether the document's title is the file name or the one the machine gave last."""
    return document.title in (document.file_title, machine_title(log))
