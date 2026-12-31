"""
Wraps Markdown at a fixed width without changing what it says (#665).

A paragraph is re-flowed; a list item keeps its own lines and its indent; a table, a heading, a
quote and a fenced block stay as they are. No line may begin with something Markdown would read as
a new block, nor with bold text, which the documentation search takes for the start of a new entry:
such a word pulls the one before it onto its line. A link and a piece of inline code are never broken.
"""

import re
from typing import List

LINE_WIDTH = 100

_LIST_ITEM = re.compile(r'^(\s*)([-*+]|\d+[.)])\s+')
_KEPT = re.compile(r'^\s*(?:#{1,6}\s|\||>|<!--|---+\s*$)')
_FENCE = re.compile(r'^\s*(?:```|~~~)')
_WORD = re.compile(r'(?:\[[^\[\]]*\]\([^()\s]*\)|`[^`]+`|\S)+')
_BLOCK_START = re.compile(r'^(?:[-+*]|\d+[.)]|#{1,6}|>.*|\|.*|\*\*.*|---+|=+|```.*|~~~.*)$')


def wrap_markdown(text: str, width: int = LINE_WIDTH) -> str:
    """
    The same Markdown, its paragraphs and list items wrapped.

    Args:
        text: The Markdown
        width: The longest line, except for a single word that is longer

    Returns:
        The wrapped Markdown, without a trailing line break
    """
    wrapped: List[str] = []
    block: List[str] = []
    fenced = False
    for line in text.split('\n'):
        if _FENCE.match(line):
            _flush(block, wrapped, width)
            fenced = not fenced
            wrapped.append(line)
        elif fenced or not line.strip() or _KEPT.match(line):
            _flush(block, wrapped, width)
            wrapped.append(line if fenced else line.rstrip())
        else:
            if _LIST_ITEM.match(line):
                _flush(block, wrapped, width)
            block.append(line)
    _flush(block, wrapped, width)
    return '\n'.join(wrapped)


def _flush(block: List[str], wrapped: List[str], width: int) -> None:
    """
    Wrap the lines collected for one paragraph or list item and empty the collection.

    Args:
        block: The collected lines
        wrapped: The lines written so far, extended here
        width: The longest line
    """
    if not block:
        return
    item = _LIST_ITEM.match(block[0])
    first = item.group(0) if item else re.match(r'\s*', block[0]).group(0)
    words = _WORD.findall(' '.join(' '.join([block[0][len(first):], *block[1:]]).split()))
    wrapped.extend(_fill(words, first, ' ' * len(first), width))
    block.clear()


def _fill(words: List[str], first: str, indent: str, width: int) -> List[str]:
    """
    Words set into lines, none of which starts a block of its own.

    Args:
        words: The words in order
        first: What the first line begins with
        indent: What every further line begins with
        width: The longest line

    Returns:
        The lines
    """
    lines: List[List[str]] = [[]]
    length = len(first)
    for word in words:
        line = lines[-1]
        if line and length + 1 + len(word) > width:
            following = [word]
            while _BLOCK_START.match(following[0]) and len(line) > 1:
                following.insert(0, line.pop())
            if _BLOCK_START.match(following[0]):
                # Nothing left to pull along: a line too long is the lesser fault.
                line.extend(following)
                length += 1 + len(' '.join(following))
                continue
            lines.append(following)
            length = len(indent) + len(' '.join(following))
        else:
            length += len(word) + (1 if line else 0)
            line.append(word)
    return [(first if index == 0 else indent) + ' '.join(line) for index, line in enumerate(lines)]
