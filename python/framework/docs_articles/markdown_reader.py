"""
Reads what a Markdown text refers to and what it can be referred to by (#665): its links and
its headings.

Fenced code is left out everywhere — a `#` in it is a comment and a bracket an index — and a link
written inside inline code is an example of one, not a link.
"""

import re
from pathlib import Path
from typing import Dict, List, Optional, Set

from python.framework.types.markdown_types import MarkdownLink
from python.framework.utils.git_info_utils import list_repo_files

_FENCE = re.compile(r'^\s*(```|~~~)')
_HEADING = re.compile(r'^#{1,6}\s+(.+?)\s*#*$')
_INLINE_CODE = re.compile(r'`([^`\n]+)`')
_LINK = re.compile(r'\[((?:[^\[\]]|\[[^\]]*\])*)\]\(([^)\s]+)\)')
_HTML_LINK = re.compile(r'(?:src|href)="([^"]+)"')

# Beside `docs/` and `articles/`, the pages a reader of the repository opens first.
_PAGES_AT_THE_TOP = ('Readme.md', 'CONTRIBUTING.md')


def list_documentation_files(root: Path) -> Optional[List[Path]]:
    """
    Every Markdown file of the documentation, as git sees it.

    Args:
        root: The repository's top-level directory

    Returns:
        The files, or None when git cannot answer
    """
    files: List[str] = list(_PAGES_AT_THE_TOP)
    for folder in ('articles', 'docs'):
        listed = list_repo_files(str(root), folder)
        if listed is None:
            return None
        files.extend(name for name in listed if name.endswith('.md'))
    return [root / name for name in files if (root / name).is_file()]


def blank_fenced_code(text: str) -> str:
    """
    The text with its fenced code emptied, every line still at its number.

    Args:
        text: The Markdown

    Returns:
        The same number of lines
    """
    lines: List[str] = []
    fence = None
    for line in text.split('\n'):
        match = _FENCE.match(line)
        if match and fence in (None, match.group(1)):
            fence = None if fence else match.group(1)
            lines.append('')
        else:
            lines.append('' if fence else line)
    return '\n'.join(lines)


def read_links(text: str) -> List[MarkdownLink]:
    """
    Every link and picture of a text.

    Args:
        text: The Markdown

    Returns:
        The links in the order they stand
    """
    prose = blank_fenced_code(text)
    # Emptied rather than removed, so a link keeps its place and its label stays readable.
    without_code = _INLINE_CODE.sub(lambda match: ' ' * len(match.group(0)), prose)
    found = [(match.start(), prose[match.start(1):match.end(1)], match.group(2))
             for match in _LINK.finditer(without_code)]
    found += [(match.start(), '', match.group(1)) for match in _HTML_LINK.finditer(without_code)]
    return [MarkdownLink(line=prose.count('\n', 0, start) + 1, label=label, address=address)
            for start, label, address in sorted(found)]


def read_heading_anchors(text: str) -> Set[str]:
    """
    The anchors GitHub derives from a text's headings.

    Args:
        text: The Markdown

    Returns:
        One per heading: lower-cased, punctuation dropped, spaces turned into hyphens; a heading
        that repeats is numbered from its second place on
    """
    anchors: Set[str] = set()
    seen: Dict[str, int] = {}
    for line in blank_fenced_code(text).split('\n'):
        heading = _HEADING.match(line)
        if heading is None:
            continue
        shown = _LINK.sub(lambda match: match.group(1), heading.group(1))
        anchor = re.sub(r'[^\w\- ]', '', shown.lower()).replace(' ', '-')
        repeated = seen.get(anchor, 0)
        seen[anchor] = repeated + 1
        anchors.add(f'{anchor}-{repeated}' if repeated else anchor)
    return anchors
