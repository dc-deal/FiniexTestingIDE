"""
A configuration value as a message writes it — the way a configuration file writes it, compact, and
shortened when long. One rule for every message that quotes a value: a refused carry-over, a twin
pairing's changes, the display at a run's start (#674).
"""

import json
from typing import Any

# The longest a value is written in a message before it is shortened: a long list or path reads as
# noise in a table
_MAX_SHOWN = 60


def shown_value(value: Any, null_text: str = 'not set') -> str:
    """
    A value as a message shows it — written the way a configuration file writes it (`false`,
    `"leave"`), compact, and shortened when long.

    Args:
        value: The value
        null_text: What a missing value reads as — `not set` where one side holds no value, `null`
            where a file set it to null

    Returns:
        Its text; a value JSON cannot write is written as its text
    """
    if value is None:
        return null_text
    text = json.dumps(value, separators=(',', ':'), ensure_ascii=False, default=str)
    return text if len(text) <= _MAX_SHOWN else f'{text[:_MAX_SHOWN - 1]}…'
