"""
What the documentation tools read out of a Markdown text (#665).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class MarkdownLink:
    """
    One link as it stands in a text.

    Args:
        line: The line it starts on, from 1
        label: What a reader sees; empty for a picture given in HTML
        address: Where it leads, as written
    """
    line: int
    label: str
    address: str
