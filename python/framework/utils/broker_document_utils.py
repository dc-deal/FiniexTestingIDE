"""
What a broker configuration document trades with, apart from what it records about its own making.

A comparison never decides on when something was fetched or exported: two documents that differ only
in those stamps were read from the same venue at different times.
"""

import copy
from typing import Any, Collection, Dict, Mapping, Optional

# What a broker configuration records about its own making rather than about the venue: when and by
# what it was fetched and exported, and the hashes derived from it. A key not named here is
# compared, so a new stamp shows as a difference until it is named.
_DOCUMENT_PROVENANCE_KEYS = frozenset({'_comment', '_config_meta', 'export_info'})
_SYMBOL_PROVENANCE_KEYS = frozenset({'_last_fetched'})


def trading_content(document: Mapping[str, Any],
                    symbols: Optional[Collection[str]] = None) -> Dict[str, Any]:
    """
    What a broker configuration trades with: the document without what it records about its own
    making, and of its symbols only the ones named.

    Args:
        document: The document
        symbols: The symbols kept; None leaves every symbol in

    Returns:
        A copy to compare, the fetch and export stamps left out
    """
    content = {key: copy.deepcopy(value) for key, value in document.items()
               if key not in _DOCUMENT_PROVENANCE_KEYS}
    entries = content.get('symbols')
    if isinstance(entries, dict):
        content['symbols'] = {
            name: ({key: value for key, value in entry.items()
                    if key not in _SYMBOL_PROVENANCE_KEYS}
                   if isinstance(entry, dict) else entry)
            for name, entry in entries.items() if symbols is None or name in symbols}
    return content
