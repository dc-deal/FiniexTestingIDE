"""
Shared test helper: what a served sentence may not hold, because its reader has no repository.
"""

import re
from typing import Optional

# What a reader without the repository cannot look up: an issue number, a file, a path, a code name.
# AutoTrader is none of them, it is the word the documents use
_REPOSITORY_WORDS = re.compile(
    r'#\d|\.(?:py|json|jsonl|md|parquet)\b|\w/\w|§|(?<!\bAuto)(?<=[a-z])[A-Z]')
# A route is this server's own and can be asked.
_ROUTE = re.compile(r'/api/v1[/\w{}?=.-]*')


def repository_word_in(text: str) -> Optional[str]:
    """
    The first thing in a served text that only the repository explains.

    Args:
        text: The text

    Returns:
        What was met, or None where the text stands without the repository
    """
    met = _REPOSITORY_WORDS.search(_ROUTE.sub('', text))
    return met.group(0) if met else None
