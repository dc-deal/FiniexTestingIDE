"""
FiniexTestingIDE - A Watched Run Is the Same Run (#579)

The progress screen takes a frame from the running scenario whenever its throttle lets it. The
frame carries the account's value, and the read behind it must not mark a position, accrue a swap
or clear the flag that asks for a mark: the run would then depend on whether somebody looked.
The scenario runs here once without a screen and once with a frame at every tick.
"""

import dataclasses
import queue
from typing import Any, Dict

import pytest

from python.framework.types.live_types.live_scenario_stats_types import LiveScenarioStats
from python.framework.types.process_data_types import ProcessEventLoopResult
from tests.shared.booking_day_harness import simulation_result, ticks_across_midnight


def _trading_facts(result: ProcessEventLoopResult) -> Dict[str, Any]:
    """
    What a scenario did and what its account came to, without its timings.

    Args:
        result: What the event loop returned

    Returns:
        The facts by name
    """
    return {
        'orders': [dataclasses.asdict(order) for order in result.order_history],
        'order_events': [dataclasses.asdict(event) for event in result.order_events],
        'trades': [dataclasses.asdict(trade) for trade in result.trade_history],
        'portfolio': dataclasses.asdict(result.portfolio_stats),
        'periods': [dataclasses.asdict(period) for period in result.booking_periods],
        'open_positions': [dataclasses.asdict(position) for position in result.open_positions],
    }


@pytest.mark.parametrize('spot_mode', [False, True], ids=['margin', 'spot'])
def test_a_frame_at_every_tick_changes_nothing_the_run_records(spot_mode):
    ticks = ticks_across_midnight()
    frames: queue.Queue = queue.Queue()

    unwatched = _trading_facts(simulation_result(ticks, spot_mode))
    watched = _trading_facts(simulation_result(ticks, spot_mode, live_queue=frames))

    sent = [frame for frame in frames.queue if isinstance(frame, LiveScenarioStats)]
    assert len(sent) >= len(ticks) and unwatched['trades'], 'nothing was watched, or nothing traded'
    assert len({frame.core.equity for frame in sent}) > 1, 'the value on the frames never moved'
    assert watched == unwatched
