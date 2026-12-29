"""
FiniexTestingIDE - Run Kind Types

The two axes that tell the kinds of run apart: where the ticks came from and where the orders went.
Together with `run_type` they say which kind of run a record describes
(`docs/introduction_to_the_ide.md`). Kept apart from the API types because records below them —
the carry-over among them — state a run's kind too, and must not import the API layer to do it.
"""

from enum import StrEnum
from typing import Dict

from python.framework.constants.run_layout_constants import RUN_TYPE_AUTOTRADER, RUN_TYPE_SIMULATION


class RunType(StrEnum):
    """
    Which pipeline ran a run, as a record says it. The values are the folder names of the run tree, so
    the constants a writer lays its folders out with and these members cannot drift apart.

    SIMULATION: a backtest, standalone or one combination of a sweep
    AUTOTRADER: an AutoTrader session — mock, dry run or real orders
    """
    SIMULATION = RUN_TYPE_SIMULATION
    AUTOTRADER = RUN_TYPE_AUTOTRADER

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return RUN_TYPE_LABELS[self]


RUN_TYPE_LABELS: Dict[RunType, str] = {
    RunType.SIMULATION: 'Backtest',
    RunType.AUTOTRADER: 'AutoTrader session',
}


class TicksFrom(StrEnum):
    """
    Where a run's ticks came from — one of the two axes that tell the kinds of run apart.

    ARCHIVE: replayed from the tick archive — every backtest, and a mock session
    VENUE: read from the venue as they happened — a dry run or a real-money session
    """
    ARCHIVE = 'archive'
    VENUE = 'venue'

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return TICKS_FROM_LABELS[self]


TICKS_FROM_LABELS: Dict[TicksFrom, str] = {
    TicksFrom.ARCHIVE: 'Tick archive',
    TicksFrom.VENUE: 'Venue',
}


class OrdersTo(StrEnum):
    """
    Where a run's orders went — the other axis. Together with `run_type` the two say which kind
    of run this is (`docs/introduction_to_the_ide.md`), so no reader has to derive it.

    SIMULATED: filled by a simulator — every backtest, a mock session, and a dry run
    VENUE: placed at the venue — a real-money session, and only that
    """
    SIMULATED = 'simulated'
    VENUE = 'venue'

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return ORDERS_TO_LABELS[self]


ORDERS_TO_LABELS: Dict[OrdersTo, str] = {
    OrdersTo.SIMULATED: 'Simulator',
    OrdersTo.VENUE: 'Venue',
}
