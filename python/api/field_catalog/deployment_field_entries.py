"""
The field entries of a deployment, its sessions and the trading days they book.
"""

from typing import Tuple

from python.framework.types.api.field_catalog_types import FieldEntry

_WHAT_ADDS_UP = 'What adds up, and what never does'
_TIME_FIELDS = 'The time fields, and the one that overstates'

DEPLOYMENT_FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    # --- Which deployment ---------------------------------------------------------------------
    FieldEntry('deployment_id', 'Deployment', 'deployments',
               'One row is one deployment and one account currency', 'dep_4f8a21c6',
               glossary_term='deployment'),
    FieldEntry('bot', 'Bot', 'deployments', '`bot` and `bot_id` answer different questions',
               'my_bot_btcusd'),
    FieldEntry('changed', 'Changed', 'deployments',
               '`changed` is a flag; the advisory and the code summary are its reasons', False),
    # --- When its sessions ran ----------------------------------------------------------------
    FieldEntry('ran_hours', 'Ran', 'deployments', _TIME_FIELDS, 23.6,
               null_text='the start or the end is not known, as while the session still runs or '
                         'after it died'),
    FieldEntry('gap_hours', 'Idle before', 'deployments', _TIME_FIELDS, 1.0,
               null_text='the first session of its series, a session without booked figures, or a '
                         'start that could not be read'),
    FieldEntry('gap_between_starts', 'Gap measured between starts', 'deployments', _TIME_FIELDS,
               False),
    FieldEntry('longest_gap_hours', 'Longest gap', 'deployments', _WHAT_ADDS_UP, 5.5,
               null_text='no gap could be measured, or the row does not state one'),
    # --- What its account did -----------------------------------------------------------------
    FieldEntry('opening_equity', 'Opening equity', 'booking-periods', 'What one period says',
               10388.1, glossary_term='opening-equity',
               null_text='the account could not be valued, or the period was recorded before the '
                         'field existed'),
    FieldEntry('max_drawdown', 'Max account drawdown', 'deployments', _WHAT_ADDS_UP, 312.4,
               glossary_term='drawdown', null_text='no drawdown was measured or recorded'),
)
