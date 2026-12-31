"""
Lot grid — a size rounded down onto a venue's grid of the minimum plus whole steps.

The partial close of the trend channel reference rounded half its lots to two decimals, an MT5
assumption: at Kraken's ETHUSD minimum the half became 0.0 and the rung returned silently. The
helper takes the symbol's own minimum and step instead.
"""

import pytest

from python.framework.utils.trading_math.order_math import lots_down_to_grid


@pytest.mark.parametrize('lots, volume_min, volume_step, expected', [
    (0.002, 0.002, 1e-08, 0.002),         # on the grid: kept
    (0.03 * 0.5, 0.002, 1e-08, 0.015),    # a binary-rounded half keeps its last step
    (0.007 * 0.3, 0.002, 1e-08, 0.0021),
    (0.015, 0.01, 0.01, 0.01),            # MT5's grid: down to the step below
    (0.0074, 0.0025, 0.0025, 0.005),      # a step of four decimals is not cut to three
    (500.123456789, 0.002, 1e-08, 500.12345678),
])
def test_a_size_is_rounded_down_onto_the_grid(lots, volume_min, volume_step, expected):
    assert lots_down_to_grid(lots, volume_min, volume_step) == expected


def test_a_size_below_the_minimum_comes_back_for_the_caller_to_refuse():
    assert lots_down_to_grid(0.001, 0.002, 1e-08) == 0.001


def test_a_symbol_without_a_step_declares_no_grid():
    assert lots_down_to_grid(0.0123, 0.002, 0.0) == 0.0123
