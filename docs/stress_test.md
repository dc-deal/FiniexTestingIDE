# Stress Test System

Config-driven stress test injection for trading simulation scenarios.

## Overview

Stress tests inject controlled disruptions into the simulation to verify how trading algorithms handle adverse conditions. All stress tests use **seeded randomness** for deterministic, reproducible results.

## Configuration

Stress tests are configured via `stress_test_config` in scenario JSON files. The config supports **2-level cascade** (global → scenario override).

### JSON Format

```json
{
  "global": {
    "stress_test_config": {
      "reject_open_order": {
        "enabled": false,
        "seed": 999,
        "probability": 0.3
      }
    }
  },
  "scenarios": [
    {
      "scenario_name": "scenario_01",
      "stress_test_config": {
        "reject_open_order": {
          "enabled": true,
          "probability": 0.5
        }
      }
    }
  ]
}
```

### Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enabled` | bool | `false` | Activate this stress test |
| `seed` | int | `42` | Random seed for deterministic sequence |
| `probability` | float | `0.0` | Trigger probability (0.0 = never, 1.0 = always) |

### Cascade Behavior

- Global config sets defaults for all scenarios
- Scenario-level config overrides global (deep merge)
- Omitted fields inherit from global
- Example: global sets `seed: 999`, scenario overrides only `probability: 0.5` → seed stays 999

### A Set Under Stress Without a Copy — the Stress Variant

To run an existing scenario set under a stress test, name it as the base of a stress variant
rather than copying it: a file with `base_scenario_set`, `"variant_kind": "stress_variant"` and a
`stress_test_config`, which is laid over every scenario of the base and wins over both of its
levels, key by key. The run is named by the variant, and its record names the base it came from.
A shipped example is `configs/scenario_sets/eurusd_3_windows_reference_stress_variant.json`.
How it is laid over the base and what is refused: [Variants](config_cascade_guide.md#-variants--a-file-derived-from-a-scenario-set).

## Available Stress Tests

### `reject_open_order`

Rejects open orders with seeded probability at fill time. Rejected orders appear in order history with `RejectionReason.BROKER_ERROR` and `[STRESS TEST]` prefix.

**Injection point:** `TradeSimulator._process_pending_orders()` Phase 1 (latency queue drain)

**Behavior:**
- Each order that exits the latency queue is evaluated independently
- `probability: 0.3` → ~30% of orders rejected (seeded, deterministic)
- `probability: 1.0` → all orders rejected (useful for testing rejection handling)
- `probability: 0.0` → no rejections (default, same as disabled)
- Rejections flow through the standard reporting pipeline (trade history, executive summary)

### `stale_data_stress` (#436)

Planned, deterministic stale windows on the sim time axis — drills BOTH staleness
contracts ([outage handling guide](user_guides/outage_handling_guide.md))
without a live outage. Not probability-based: events fire at exact timestamps.

```json
"stress_test_config": {
  "stale_data_stress": {
    "enabled": true,
    "events": [
      { "label": "sentiment feed dies 60min",
        "stale_data_source": "crypto_sentiment",
        "stale_start_date": "2026-04-27T06:10:00+00:00",
        "stale_end_date":   "2026-04-27T07:10:00+00:00" },
      { "label": "market data freeze",
        "stale_data_source": "kraken_spot",
        "stale_start_date": "2026-04-27T06:15:00+00:00",
        "stale_end_date":   "2026-04-27T06:25:00+00:00" }
    ]
  }
}
```

**Events block DATA SOURCES — never bars or single workers.** An outage hits a
feed, so every consumer of that source sees the same gap. `stale_data_source` names a
source the scenario binds — its `data_sentiment_type` or its `data_broker_type`
— and the source kind decides the injection plane:
- **Signal source** (`stale_data_source` == the scenario's `data_sentiment_type`) —
  **data-plane carve**: the window is physically carved out of the refined
  signal series at preparation time (`StaleDataSlicer`), for ALL SIGNAL workers
  subscribed to that source. Lookups inside the window resolve as-of the last
  pre-window snapshot, so the REAL #434 chain fires: snapshot age grows →
  `is_stale` flips once `max_staleness_minutes` is exceeded → `on_signal_stale`
  dispatches. The window must therefore be LONGER than the worker's staleness
  threshold for the flip to happen inside it (per-worker flip times stay real:
  a 10-min worker flips before a 30-min worker on the same dead source).
- **Tick source** (`stale_data_source` == the scenario's `data_broker_type`) —
  **status-plane injection**: entering the window sets `MarketDataStatus`
  stale, warns to the scenario pot, and edge-dispatches `on_market_data_stale`;
  leaving restores fresh. **Ticks keep flowing** by
  design: a dead FEED does not freeze the MARKET — carving ticks would also
  freeze simulated broker-side SL/TP fills, and a replay tick gap is
  indistinguishable from data. The OrderGuard entry block (`STALE_MARKET_DATA`)
  is ACTIVE inside the window, deterministically.

**The episode record always comes from the RUN, never from this config (#451).** An
event plans a window; what the report states is what the run experienced. The two
differ regularly — a window reaching past the scenario end is experienced only up to
that end and never recovers, a window the tick stream jumps over is not experienced
at all, and a signal window is experienced only from the moment `max_staleness_minutes`
elapses inside it. The configuration therefore contributes **the label alone**: the
`MarketDataEpisodeTracker` derives the tick-domain span from the observed
`MarketDataStatus` change, the orchestrator derives the signal-domain span from the
observed resolution flip, and the [feed-stability section](architecture/reporting_pipeline.md)
renders both with a `live-real` / `stress-injected` origin column. Reading the plan
instead of the run would turn a report into a claim — and a bug in the injection could
fake a clean episode, which is the opposite of what a fault engine is for.

### How the label finds its episode — two paths, one rule

The label reaches the episode differently per domain, because the two injections happen at
different times:

```
TICK domain — labelled at CAPTURE            SIGNAL domain — labelled at DERIVE
──────────────────────────────────           ─────────────────────────────────────
StaleDataStressDriver runs ALONGSIDE         StaleDataSlicer carved the snapshots
the event loop and knows, at that very        out at DATA PREPARATION. At runtime a
moment, that it is injecting:                worker only sees "nothing newer" — it
  get_active_label()                         cannot tell intent from a real outage.
       │ per tick                                        │
  process_event_loop  ──►  tracker stamps      RunUnit.planned_outages (parsed once
  the label when it OPENS the episode         from the scenario's stress_test_config)
       │                                                 │
       └──────────────►  feed_stability_report_builder._resolve_origin()  ◄─────────┘
                          · a capture-side label is never overruled
                          · otherwise: episode OVERLAPS a planned window
                            of the same stale_data_source → stress-injected
```

The AutoTrader mock side works the same way, and since #444 it drives BOTH planes rather
than only the signal one. A mock profile's `scenario_settings.stress_test_config` reaches the
same two injection points: the signal window is carved by the shared `MountPreparer`, and the
tick window is driven by the same `StaleDataStressDriver` the simulation uses — built for both
pipelines by `build_stale_stress_driver`, so which events belong to a tick source is decided
in one place. Its tick source additionally declares a transport-real silence via
`get_injected_outage_label()` (the `freeze_after_ticks` drill), which is a different event:
freeze means no tick ARRIVES, the planned window means the status is flagged while ticks keep
coming. Both feed the same label join.

**One rule the AutoTrader loop needs and the simulation does not:** the AutoTrader has a second
stale source — the wall-clock evaluation on its idle heartbeat (`market_data_stale_after_s`)
— and both write the same status field. While a planned window is active that evaluation is
SILENT, so a measurement cannot overwrite a deterministic drill. It says nothing new there
anyway: the status is already stale and the edge hook has already fired. If the window ends
while the feed is genuinely quiet, the next heartbeat reports the real outage normally.

**Why overlap and not containment:** a signal episode always starts LATER than its window —
`max_staleness_minutes` has to elapse inside the carve first — so it never sits neatly within the
configured span. Testing for overlap is what makes the join work at all. A consequence worth
knowing: if a genuine outage happens to overlap a planned window, it is reported as injected.

**Validation:** a `stale_data_source` the scenario does not bind → config error
(scenario excluded at preparation, batch continues). Missing
`stale_data_source` / inverted window → config error. A window without (partial)
overlap with the scenario's data range → warning `data deviation` (the event
can never fire).

**Injection points:** `StaleDataSlicer` (series carve at data preparation,
`SharedDataPreparator`) · `StaleDataStressDriver` (per-tick state machine, driven by
`process_event_loop` in the simulation and by `autotrader_event_loop` in the AutoTrader).
Demo scenario: `EURGBP_stale_market_13` in the EURGBP stress set; AutoTrader profile:
`tick_outage_stress_test.json`; probe logic: `CORE/test_probes/outage_probe`.

**This is also how signal-quality test cases are produced.** The per-tick
fresh / stale / blind counters (#433) are validated by carving the anomalies into
the gap-free synthetic archive rather than hand-building data, so every deviation
in a case is provably the injected one — see the `signal_resolution_cases` fixture
set and [Signal Data Source](data_pipeline/signal_data_source.md).

## Architecture

```
Scenario JSON
    └── stress_test_config section
         └── ScenarioConfigLoader (parse + cascade merge)
              └── SingleScenario.stress_test_config (Dict)
                   └── ProcessScenarioConfig.stress_test_config (StressTestConfig)
                        └── TradeSimulatorFactory
                             └── TradeSimulator.__init__()
                                  └── StressTestRejection (uses SeededProbabilityFilter)
```

### Key Units

| Unit | Path | Role |
|------|------|------|
| `StressTestConfig` | `framework/types/trading_env_types/stress_test_types.py` | Config dataclasses |
| `StressTestRejection` | `framework/stress_test/stress_test_rejection.py` | Rejection logic |
| `StaleDataSlicer` | `framework/stress_test/stale_data_slicer.py` | Signal-source window carve (data plane, at preparation) |
| `StaleDataStressDriver` | `framework/stress_test/stale_data_stress_driver.py` | Tick-source window state machine (status plane), both pipelines |
| `build_stale_stress_driver` | `framework/stress_test/stale_data_stress_driver.py` | Builds that driver for either loop — event selection + overlap guard in one place (#444) |
| `MarketDataEpisodeTracker` | `framework/process/market_data_episode_tracker.py` | Observes the status → episode spans + fresh/stale tick counters (#451) |
| `SeededProbabilityFilter` | `framework/utils/seeded_generators/seeded_probability_filter.py` | Reusable probability filter |
| `SeededDelayGenerator` | `framework/utils/seeded_generators/seeded_delay_generator.py` | Reusable delay generator |
| `BacktestCascade` | `configuration/cascade/backtest_cascade.py` | Config merge (2-level) |

## Extending with New Stress Tests

1. Add config dataclass to `stress_test_types.py` (e.g., `StressTestTimeoutConfig`)
2. Add field to `StressTestConfig` container
3. Update `StressTestConfig.from_dict()` and `has_any_enabled()`
4. Create stress test module in `framework/stress_test/` (e.g., `stress_test_timeout.py`)
5. Wire into the appropriate injection point (TradeSimulator, OrderLatencySimulator, etc.)

No changes needed in config loading pipeline — cascade handles nested dicts automatically.

## Reporting Integration

Active stress tests are prominently displayed in batch reports to prevent confusion about intentional errors.

**BatchSummary (top banner):** Red warning banner at the very top of the report output, before any results. Shows active stress test types with parameters.

**SimExecutiveSummary (detailed warning):** Grouped by config signature — scenarios sharing the same stress test config are listed together. Scenarios with overridden configs appear as separate groups.

Both renderers derive stress test status from `SingleScenario.stress_test_config` via `StressTestConfig.from_dict()`. New stress test types are picked up automatically once added to `StressTestConfig.has_any_enabled()`.

Key files: `framework/batch/batch_report_coordinator.py`, `framework/reporting/console/sim_executive_summary.py`

## Determinism

Same `seed` + same order sequence = identical rejection pattern across runs. This is guaranteed by `SeededProbabilityFilter` which wraps `random.Random(seed)`.
