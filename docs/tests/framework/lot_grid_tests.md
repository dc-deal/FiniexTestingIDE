# Lot Grid Tests

`tests/framework/test_lot_grid.py` — `lots_down_to_grid` in
`python/framework/utils/trading_math/order_math.py`: a size rounded down onto a venue's lot grid,
the minimum plus whole steps. Runs under the synthetic `framework/_root` suite. Pure — no venue,
no data.

## Why it exists

A size a logic derives — half of a position, say — has to land on the grid the venue accepts.
Rounding to two decimals is MT5's grid and nobody else's: at Kraken's ETHUSD minimum of 0.002 it
turned half of a 0.004 position into 0.0, and the trend channel reference's partial close returned
without a word. The helper reads the symbol's own minimum and step.

## What Is Tested

| Test | What it pins |
|------|--------------|
| `test_a_size_is_rounded_down_onto_the_grid` | a size on the grid is kept; a binary-rounded half (0.03 × 0.5) keeps its last step; MT5's grid rounds down to the step below; a step with four decimals is not cut to three; a large size keeps its eighth decimal |
| `test_a_size_below_the_minimum_comes_back_for_the_caller_to_refuse` | below the minimum there is no grid point, and the size comes back unchanged |
| `test_a_symbol_without_a_step_declares_no_grid` | a step of zero leaves the size as it is |

## Related

- The logic end to end, on Kraken's grid and MT5's, in both account models:
  [Trend Channel Reference](../simulation/trend_channel_reference_tests.md),
  `test_the_partial_close_is_sized_on_the_symbol_s_lot_grid`.
