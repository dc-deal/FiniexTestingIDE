# Trend Channel Reference — Didactic Strategy Guide

> **Teaching example, not a profitable strategy.** `CORE/trend_channel_reference` exists to
> demonstrate and validate the framework's full order surface end-to-end. It is a deliberately
> mechanical multi-timeframe channel reference — **no profitability is claimed or implied**. Tune
> the defaults freely for exploration; the point is the unified run report and the robustness
> validation tooling, not the P&L.

## What it demonstrates

The three other CORE decision logics (`simple_consensus`, `aggressive_trend`, `cautious_macd`) are
market-order, single-position references. This one is the reference for the **advanced order
surface**:

| Capability | How it is exercised |
|---|---|
| Resting **LIMIT** entry | `limit_pullback` mode — buy a pullback to the lower band (maker fill) |
| Resting **STOP** entry | `stop_breakout` mode — buy a breakout above the band |
| **Own SL/TP** from submission | every entry gets a stop-loss and take-profit the logic keeps itself (`OwnExitLevels`) |
| **Trailing stop** (always-on) | the own SL ratchets toward price in the profit direction, never back |
| **Partial close** ladder | a fraction of the position is closed at an R-multiple rung |
| **Multi-position** stacking | several concurrent positions on the symbol, each managed independently |
| Resting-order **re-price / cancel** | the resting entry follows the band, and is cancelled if the trend gate flips |
| **Cold-start answer** (#493) | `on_cold_start` — what to do when a restart finds one of its own orders still resting at the venue |
| **Closing on the way out** (#642) | with `close_at_session_end` it closes what it holds from `on_session_end`, and hears how each close ended in `on_session_end_order_outcome` — a backtest settles such a close at its last quote, a session through the stop's second wait, which runs on a requested stop (a session whose input ran out reads it at its cleanup) |
| **The strategy lifecycle** (#628) | one setting carried from its backtest to a real-money template, each profile naming the backtest that tested it — [The whole chain](#the-whole-chain--from-backtest-to-real-money) |

> **Who enforces what, if you run this on a live adapter.** The two RESTING ENTRIES are real orders at the
> venue: `stop_breakout` places a Kraken `stop-loss` and `limit_pullback` a `limit`, so both
> survive this process dying and both are cancelled or left standing by the session-end policy.
> The **SL/TP and the trailing stop are the logic's own levels** (`OwnExitLevels`, #625): it
> checks them against every tick and closes through `close_position` — in an AutoTrader session
> exactly as in a backtest. No order carries them, because Kraken's API holds no stop or target
> for a position (its API team, 2026-10-27), so a position is unprotected while the process is
> not running. The close keeps its `sl_triggered` / `tp_triggered` reason and is measured against
> the level that fired; the trailed stop, the initial risk and the taken partial-close rung are
> carried across a restart through the algo state persistence.
> One more asymmetry is worth knowing before reading a backtest of `stop_breakout`: the
> simulation triggers a stop on ask/bid while Kraken triggers on the last traded price, and it
> fills at the triggering tick with no slippage model, so a **stop ENTRY is the one order type
> whose backtest is optimistic by construction.**

## The strategy (mechanical, textbook)

```
H1 trend gate (CORE/ma_trend)          ── direction screen: longs only if UP, shorts only if DOWN
        │                                 (completed-bar-only, recomputes on H1 close — a stable gate)
        ▼
M15 channel (CORE/bollinger)           ── entry trigger inside the gate's direction
   limit_pullback: LIMIT at the band edge on a pullback   (maker, fill better than market)
   stop_breakout:  STOP beyond the band on a breakout     (momentum continuation)
        │
        ▼
Risk geometry sized off the M15 band half-width (a local volatility unit — no ATR worker needed)
   SL  = entry ∓ sl_mult  · band_half        TP = entry ± tp_mult · band_half
   trailing stop ratchets by trail_mult · (the position's own initial risk)
   partial close: close partial_fraction of the original lots once price reaches partial_rr (R-multiple)
```

**Multi-position note:** the backtest engine runs **one symbol per scenario** today (portfolio
multi-symbol is a later milestone), so "multi-position" means several positions stacked on the
**same** symbol — each with its own SL / TP / trailing stop / partial close.

## Parameters

| Parameter | Default | Meaning |
|---|---|---|
| `entry_mode` | `limit_pullback` | `limit_pullback` (resting LIMIT) or `stop_breakout` (resting STOP) |
| `entry_band_pos` | `0.15` | %B threshold that arms a pullback entry (limit_pullback) |
| `breakout_offset_mult` | `0.25` | STOP trigger distance beyond the band, in band halves |
| `sl_mult` | `1.0` | Stop-loss distance from entry, in band halves |
| `tp_mult` | `2.0` | Take-profit distance from entry, in band halves |
| `trail_mult` | `1.0` | Trailing-stop distance behind price, in R-units of the initial risk |
| `partial_rr` | `1.0` | R-multiple rung at which the partial close fires |
| `partial_fraction` | `0.5` | Fraction of the original lots closed at the partial rung |
| `max_positions` | `2` | Max concurrent positions stacked on the symbol |
| `lot_size` | `0.1` | Fixed entry size |
| `min_entry_capital` | `0` | Capital floor before opening an entry, in account currency — the free quote balance at spot, free margin at margin. `0` disables it |
| `write_strategy_files` | `false` | Keep the last submitted setup in the run as `strategy_files/last_setup.json` |
| `close_at_session_end` | `false` | Close every open position from the session-end event, so the run ends flat — a backtest at its data end, a session on a requested stop. Off, an open position is left open and reported as open |

The required workers (`CORE/ma_trend` H1, `CORE/bollinger` M15): keep `m15_channel` on the default
`compute_basis: live` (it reads the live band position), and run `h1_trend` with
`"compute_basis": "bar_close"` so the gate is a stable, completed-bar screen (~3× cheaper — it
recomputes once per H1 close). See [Worker Naming](worker_naming_doc.md) for the `compute_basis` axis.

## Running it

The shipped reference sets live in `configs/scenario_sets/backtesting/`:

```bash
# Multi-window IS/OOS robustness demo (limit_pullback, EURUSD + GBPUSD, 36 windows)
python python/cli/strategy_runner_cli.py run backtesting/trend_channel_reference_robustness_test.json

# STOP-breakout validation set (drives the resting STOP path)
python python/cli/strategy_runner_cli.py run backtesting/trend_channel_reference_stop_breakout_test.json
```

The robustness run produces the **ROBUSTNESS VALIDATION** section (distribution + In-Sample /
Out-of-Sample + Walk-Forward Efficiency); see the [Robustness Validation guide](robustness_validation_guide.md).
VS Code: the `🧪 Simulation: Trend Channel Reference (Robustness)` / `(Stop Breakout)` launch entries.

## Parameter sweep

A reference grid sweep ships alongside the bot — a worked example of the parameter-optimization
harness ranking the risk geometry by net P&L:

```bash
# run the grid (sl_mult × tp_mult over a small EURUSD base set), then rank it
python python/cli/optimization_cli.py run trend_channel_reference_grid.json
python python/cli/optimization_cli.py report <sweep_id>   # the run prints the sweep_id
```

- Spec: `configs/sweeps/trend_channel_reference_grid.json` — varies
  `decision_logic_config.sl_mult` × `decision_logic_config.tp_mult`, objective `net_pnl`. This logic
  keeps its own exits, so its trades have no R-multiple and `expectancy` stays empty.
- Base set: `configs/scenario_sets/backtesting/trend_channel_reference_sweep_base.json` (two
  EURUSD windows, kept small so the sweep runs quickly).
- VS Code: `✨ Optimization: Trend Channel Reference Grid`.

The harness runs one batch per grid combination, appends each run to the run-results ledger, and
`report` ranks the combinations + shows per-parameter sensitivity. **Reminder:** ranking on a small
fixed window is exactly the curve-fit a single "best" number invites — the robustness validation
above is the honest judge that keeps a sweep result from being self-deception. See
[Parameter Optimization](../architecture/parameter_optimization_system.md).

## The whole chain — from backtest to real money

Every strategy goes the way the [strategy lifecycle](../introduction_to_the_ide.md#the-strategy-lifecycle)
describes, and this one ships every file of that way, for Kraken spot ETHUSD in `limit_pullback`
mode. Each file says in its `description` which step it is and which file comes next.

| Step | File | Run it | What this file shows |
|---|---|---|---|
| Backtest | `configs/scenario_sets/trend_channel_reference_ethusd_backtest.json` | `python python/cli/strategy_runner_cli.py run trend_channel_reference_ethusd_backtest.json` | the starting setting over two weeks our Kraken collector recorded |
| Sweep | `configs/sweeps/trend_channel_reference_ethusd_grid.json` | `python python/cli/optimization_cli.py run trend_channel_reference_ethusd_grid.json`, then `optimization_cli.py list` for its id and `optimization_cli.py report <sweep_id>` | `sl_mult × tp_mult` over the backtest, ranked by `net_pnl` |
| Confirmation | `configs/scenario_sets/trend_channel_reference_ethusd_confirmation.json` | `python python/cli/strategy_runner_cli.py run trend_channel_reference_ethusd_confirmation.json` | the combination the sweep ranks first, over a later week that neither the backtest nor the sweep saw |
| Stress test | `configs/scenario_sets/trend_channel_reference_ethusd_confirmation_stress.json` | `python python/cli/strategy_runner_cli.py run trend_channel_reference_ethusd_confirmation_stress.json` | the confirmation week with half the opening orders rejected — a stress variant of the confirmation ([the stress variant](../stress_test.md#a-set-under-stress-without-a-copy--the-stress-variant)) |
| Rehearsal | — | — | **not shipped yet:** a mock session carries market orders only, and this strategy's entries rest at the venue (#556) |
| Dry run | `configs/autotrader_profiles/observation/trend_channel_reference_ethusd_dry_run.json` | `python python/cli/autotrader_cli.py run --config configs/autotrader_profiles/observation/trend_channel_reference_ethusd_dry_run.json --attended` | the confirmed strategy on the real Kraken feed, `dry_run` pinned true: Kraken validates every order and nothing is placed |
| Real money | `configs/autotrader_profiles/production/trend_channel_reference_ethusd_production.json` | `python python/cli/autotrader_cli.py run --config configs/autotrader_profiles/production/trend_channel_reference_ethusd_production.json` | a template for the last step — read *Before real money* below first |

Both profiles name the confirmation in `deployment.tested_by`, and each start says whether it
still runs the confirmed strategy (`✅ Twin pairing: … the same strategy part`) —
[The backtest a deployment names](../autotrader/autotrader_configuration.md#the-backtest-a-deployment-names--tested_by).
Never the sweep, and never the stress variant: a sweep's first combination fits the data it was
chosen on, and a run under injected faults stands beside no session.

**The confirmation is a copy.** Nothing writes the sweep's first combination into a scenario set
for you, so the confirmation holds the backtest's strategy with that combination written in by
hand, and both profiles hold the same strategy once more. Run the sweep on other data and another
combination may come first: the confirmation is then edited by hand, and each profile's next start
says `Twin pairing DIFFERENT` until it follows. `tests/framework/composite/test_strategy_lifecycle_chain.py`
holds the files to each other.

**What the figures say.** Nothing about profit. An entry is 0.004 ETH — the smallest lot Kraken
takes once the partial close halves it — and at that size the fees take most of what a trade wins.
The chain is there to show the way, not a result.

**Before real money.** The template declares no `dry_run`, so it follows the broker's setting in
`market_config.json`, which ships Kraken spot as a dry run
([the `dry_run` field](../autotrader/autotrader_configuration.md#configuration)). It trades real
money only once your own market configuration switches Kraken spot to live, and your Kraken API
credentials are in place — the dry run needs them too, because Kraken validates each of its orders
against your account. Set `deployment.continuous` to `true` on the day the profile becomes a real
deployment, and read [Changing a Live Bot](changing_a_live_bot_guide.md) before the first change
to a running one. The template has no launch entry: it is there to be copied, not run as it ships.
Every file of the chain sets `close_at_session_end`, because the stop and the target are the
logic's own levels (see *Who enforces what* above): a stopped session closes what it holds instead
of leaving a position that nothing watches.

## What it answers at a restart (`on_cold_start`, #493)

A resting order outlives your process. If the bot is restarted — a deploy, a crash, a
container, the rehearsed weekly restart — the venue is still holding the entry it armed
yesterday, and the boot step rebuilds it into the session's shadow (see
`docs/architecture/live_execution_architecture.md`).

The framework then has a question it cannot answer: **may this session start, given what it
found?** So it asks the strategy. Any logic that declares a resting order type must implement
the hook — a MARKET-only logic is never asked, because it cannot find anything resting:

```python
def on_cold_start(self, situation: ColdStartSituation) -> ColdStartVerdict:
    if situation.is_clean():
        return ColdStartVerdict(True, 'nothing was resting — starting as if fresh')
    ...
    return ColdStartVerdict(
        True,
        f'one armed {self.entry_mode} entry — this logic holds at most one',
        # A yes must NAME every adopted order, or it is not honoured.
        accounted_order_ids=[order.order_id for order in situation.adopted],
    )
```

The full implementation is in `python/framework/decision_logic/core/trend_channel_reference.py`
(`on_cold_start`) — worth reading before writing your own, because it shows the shape of the
answer rather than only its signature.

This reference logic arms at most ONE resting entry at a time, so its answer is simply: one
adopted order of the configured entry type and nothing else → the world is as it left it,
carry on. Two orders, a position that came back without an order, or a book the account no
longer covers → it declines.

One thing this reference deliberately does not do: it only **judges** the situation, it does
not feed it back into its own state. A production bot would — that is what the persisted
memory is for. Here it would mean two subsystems in one teaching example.

Declining is **not** a refusal to start. It hands the decision back to the framework, which
applies its configured policy: `adoption_mode: "auto"` adopts and logs it, `operator_confirm`
refuses and stays flat until somebody looks. The verdict can only ever LOOSEN that policy,
never tighten it — an algo cannot lock itself out of starting.

A production bot would compare the situation against its own persisted memory
(`docs/user_guides/algo_state_persistence_guide.md`) instead of counting orders. This one
deliberately does not: a teaching example that needs two subsystems to be readable teaches
neither. `cautious_macd` shows the other valid shape — a written, reasoned decline, because
the MACD state that set its stop levels is not persisted.

## Reading the strategy's own output

The logic narrates its state per tick (the `notify_awareness` channel — gate direction, armed
setup, no-setup) and emits events on entry / partial / cancel. It also writes a strategy-owned
**setup-funnel** diagnostics CSV (`trend_channel_setups`) into the run's `diagnostics/` folder —
one row per submitted entry (mode, side, gate, entry/SL/TP, band width). See
[Diagnostics CSV Sink](../architecture/diagnostics_csv_sink.md).

With `write_strategy_files` on, it also keeps the **last submitted setup** — gate, both bands,
entry, SL and TP — as a file of its own, `strategy_files/last_setup.json`, replaced on every entry.
The table above is the run's record of every setup; this file is what the strategy itself keeps,
written at the decision moment. See
[Store Entry Members — Strategy files](../architecture/store_entry_members.md#strategy-files).
