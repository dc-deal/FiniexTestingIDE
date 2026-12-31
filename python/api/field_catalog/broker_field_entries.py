"""
The field entries of a broker's symbols: what the venue charges for holding a position overnight.
"""

from typing import Tuple

from python.framework.types.api.field_catalog_types import FieldEntry

_SYMBOL_ROW = 'What one symbol row says'

BROKER_FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    FieldEntry('swap_long', 'Swap long', 'broker', _SYMBOL_ROW, -6.2),
    FieldEntry('swap_short', 'Swap short', 'broker', _SYMBOL_ROW, 1.4),
)
