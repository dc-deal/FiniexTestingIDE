"""
The field entries of an order and of the position it belongs to: what was asked, what happened to it
and when, and who ended it and why.
"""

from typing import Tuple

from python.framework.types.api.field_catalog_types import FieldEntry

_EVENT_FIELDS = 'One event, field by field'
_WHO_ENDED_IT = 'Who ended it, and why — `initiator` and `end_reason`'

_NOT_RECORDED = 'not recorded'
_NO_ENDING = 'this is no cancel, no expiry and no order given up on'

ORDER_FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    # --- Which order, and what it asks for ----------------------------------------------------
    FieldEntry('position_id', 'Position', 'trade-history', 'What one row is', 'pos_btcusd_7',
               null_text='the record names no position, as before an order has opened one'),
    FieldEntry('order_id', 'Order id', 'order-history',
               "`order_id` is the position's id, so it repeats", 'pos_btcusd_7',
               glossary_term='order-id', null_text='the frame records no order the decision sent'),
    FieldEntry('order_type', 'Order type', 'order-history', 'What one row carries', 'limit',
               glossary_term='order-type', null_text=_NOT_RECORDED),
    FieldEntry('action', 'Action', 'order-history', 'What one row carries', 'open',
               null_text=_NOT_RECORDED),
    FieldEntry('direction', 'Direction', 'order-history', 'What one row carries', 'long',
               null_text=_NOT_RECORDED),
    FieldEntry('lots', 'Lots', 'order-events', _EVENT_FIELDS, 0.25,
               null_text='the step states no quantity of its own'),
    # --- What happened to it ------------------------------------------------------------------
    FieldEntry('event_type', 'What happened', 'order-events', 'What happened — `event_type`',
               'partially_filled', glossary_term='order-event'),
    FieldEntry('event_time', 'When', 'order-events', _EVENT_FIELDS,
               '2026-03-04T14:30:00.120000+00:00', glossary_term='event-time',
               null_text="the run's clock was not set at that moment"),
    FieldEntry('in_flight_ms', 'Time to the answer', 'order-events', _EVENT_FIELDS, 120.0,
               glossary_term='in-flight',
               null_text="the step is not the venue's own answer to a submission, or the time was "
                         'not measured'),
    FieldEntry('fill_price', 'Fill price', 'order-events', _EVENT_FIELDS, 64212.0,
               null_text='the step is no execution'),
    FieldEntry('message', 'Message', 'order-events', _EVENT_FIELDS,
               'the venue never named the order within the time it was asked',
               null_text='no sentence goes with it'),
    # --- Why it did not fill ------------------------------------------------------------------
    FieldEntry('rejection_reason', 'Why refused', 'order-history', 'Rejections',
               'insufficient_funds', null_text='the order itself was not refused'),
    FieldEntry('venue_reason', "Venue's code", 'order-events', _EVENT_FIELDS,
               'EOrder:Insufficient funds', null_text='the venue gave no code'),
    FieldEntry('initiator', 'Initiator', 'order-history', _WHO_ENDED_IT, 'framework',
               glossary_term='initiator', null_text=_NO_ENDING),
    FieldEntry('end_reason', 'End reason', 'order-history', _WHO_ENDED_IT, 'order_timeout',
               glossary_term='end-reason', null_text=_NO_ENDING),
)
