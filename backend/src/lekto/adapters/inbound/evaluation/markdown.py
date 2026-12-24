"""What the reports share of writing Markdown."""

CELL = 300
"""Characters of a free text in a cell at most."""


def cell(text: str) -> str:
    """A free text as one cell of a table."""
    return text.replace("|", "\\|").replace("\n", " ")[:CELL]
