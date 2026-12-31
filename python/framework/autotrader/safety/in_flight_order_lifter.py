"""
FiniexTestingIDE - Lifting the Entry Hold When the Orders In Flight at the Start Have Ended (#652-D)

A market buy of ours that the venue still worked when the session started holds its entries: its fill
may come yet, and a session that opened meanwhile could buy the same position twice. The start adopts
such a buy (`LiveTradeExecutor.adopt_in_flight_orders`), and the session's ordinary poll books its fill.
Where the hold stands over those orders and nothing else, it lifts by itself once every one of them has
ended with an outcome the venue reported — filled and booked, or cancelled, expired or refused without
a fill. Time alone lifts nothing. An ending that says we stopped asking (unaccounted) or that the venue
never had the order (undelivered, which contradicts an order the start saw working) leaves the hold for
the operator, as the start placed it — and says so out of band, because the start's alert promised that
the hold would lift by itself.
"""

from typing import Dict, Optional

from python.framework.autotrader.operator_alerts.operator_alerts import OperatorAlerts
from python.framework.logging.abstract_logger import AbstractLogger
from python.framework.trading_env.live.live_trade_executor import LiveTradeExecutor
from python.framework.types.autotrader_types.cold_start_types import BootRead
from python.framework.types.autotrader_types.operator_alert_types import (
    OperatorAlertKind,
    OperatorAlertLevel,
)
from python.framework.types.trading_env_types.entry_hold_types import EntryHoldLift, EntryHoldReason
from python.framework.types.trading_env_types.order_event_types import (
    ENDING_EVENT_TYPES,
    OrderEvent,
    OrderEventType,
)

# Whether an ending of an adopted order is the venue's own word on what became of it. Beside the
# endings it judges, held complete against ENDING_EVENT_TYPES by its test, so a new ending cannot
# lift the hold unjudged
OBSERVED_ENDING: Dict[OrderEventType, bool] = {
    OrderEventType.FILLED: True,           # booked by the poll at the venue's price and fee
    OrderEventType.CANCELLED: True,        # what executed before, if anything, is booked as its fill
    OrderEventType.EXPIRED: True,
    OrderEventType.REJECTED: True,
    OrderEventType.UNACCOUNTED: False,     # we stopped asking: it may still fill at the venue
    OrderEventType.UNDELIVERED: False,     # contradicts the start, which saw the order working
    OrderEventType.DENIED: False,          # refused before sending; an adopted order was sent
}


class InFlightOrderLifter:
    """
    Follows the orders the start adopted in flight to their endings, and lifts the hold over them.

    Created only where the hold stands over those orders and nothing else
    (`BootRead.holds_only_adopted_orders`). It hears the endings as order events, matched by the
    venue's reference: a market order is never amended, so its reference names it for its whole life,
    while its order id repeats on the close of the position it opens.

    Args:
        boot_read: What the start read, with the orders it adopted
        executor: The session's executor, whose holds it lifts and whose order events it hears
        operator_alerts: Where the lifting, or an ending that keeps the hold, is reported out of band
        logger: The session logger
    """

    def __init__(self, boot_read: BootRead, executor: LiveTradeExecutor,
                 operator_alerts: OperatorAlerts, logger: AbstractLogger):
        self._executor = executor
        self._operator_alerts = operator_alerts
        self._logger = logger
        # The venue's reference → the order id the start adopted it under
        self._order_ids: Dict[str, str] = {
            fill.broker_ref: fill.adopted_order_id for fill in boot_read.get_adopted_fills()}
        # The venue's reference → how its order ended; None while it has not
        self._endings: Dict[str, Optional[OrderEventType]] = {ref: None for ref in self._order_ids}
        self._symbol = boot_read.get_adopted_fills()[0].symbol
        executor.add_order_event_listener(self.observe)

    def observe(self, event: OrderEvent) -> None:
        """
        Note how an adopted order ended, and lift the hold once all of them have.

        Args:
            event: One order event, as the executor records it
        """
        if event.event_type not in ENDING_EVENT_TYPES or event.broker_ref not in self._endings:
            return
        # One ending per order: what follows under the same reference is a late answer
        if self._endings[event.broker_ref] is not None:
            return
        self._endings[event.broker_ref] = event.event_type
        if not OBSERVED_ENDING[event.event_type]:
            self._report_hold_stays(event)
            return
        self._lift_when_all_ended()

    def _report_hold_stays(self, event: OrderEvent) -> None:
        """
        Say, in the log and out of band, that an adopted order ended without the venue's word on it.

        The start's alert said the hold lifts by itself; without this one the operator waits for an
        *Entries lifted* that will not come.

        Args:
            event: The ending that keeps the hold
        """
        if not self._executor.get_entry_holds().is_held(EntryHoldReason.UNBOOKED_FILL):
            return
        ended = (f'the order {self._order_ids[event.broker_ref]} in flight at the start '
                 f'(broker_ref={event.broker_ref}) ended {event.event_type.value} — the venue has not '
                 f'said what became of it')
        self._logger.warning(
            f'⚠️ Entries stay held: {ended}. Reconcile the account by hand, then start once with '
            f'--attended to lift the hold.')
        self._operator_alerts.send(
            OperatorAlertKind.ENTRIES_HELD, OperatorAlertLevel.WARNING,
            f'Entries stay held on {self._symbol}',
            f'{ended[0].upper()}{ended[1:]}, so the hold over it does not lift by itself. The session '
            f'runs: it manages and closes its position and opens nothing new.\nReconcile the account '
            f'by hand, then start once with --attended to lift the hold.')

    def _lift_when_all_ended(self) -> None:
        """
        Lift the hold when every adopted order ended with an outcome the venue reported.
        """
        holds = self._executor.get_entry_holds()
        if not holds.is_held(EntryHoldReason.UNBOOKED_FILL):
            return
        if any(ending is None or not OBSERVED_ENDING[ending] for ending in self._endings.values()):
            return
        holds.lift(EntryHoldReason.UNBOOKED_FILL, EntryHoldLift.OBSERVED,
                   self._executor.get_current_time_if_set())
        ended = ', '.join(f'{self._order_ids[ref]} {ending.value}'
                          for ref, ending in self._endings.items())
        self._logger.info(
            f'✅ Entries lifted: the orders of ours in flight at the start have ended as the venue '
            f'reports them ({ended}); the book holds what they executed.')
        self._operator_alerts.send(
            OperatorAlertKind.ENTRIES_LIFTED, OperatorAlertLevel.INFO,
            f'Entries lifted on {self._symbol}',
            f'The orders of ours in flight at the start have ended ({ended}); the book holds what '
            f'they executed, and the session may open positions again.')
