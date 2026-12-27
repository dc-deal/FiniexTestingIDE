# AutoTrader Architecture

The AutoTrader is the runner of every AutoTrader session — mock, dry run or real money — and the
claim the whole project rests on is that it runs the SAME algorithm classes as the backtest. A
worker that could tell it was running in an AutoTrader session would break the parity proof before
the first tick — so the runner and the executor change, and
nothing above them does.

This document is the entry point: what the thing is, how a tick travels through it, where every
file lives, and which document answers which question. **It is deliberately short.** The detail
sits in the documents below, because a single file of fifteen hundred lines is one nobody reads
to the end.

FiniexAutoTrader is the counterpart of the backtesting `process_event_loop`. It connects tick
sources through workers and decision logic to the `LiveTradeExecutor`, using the same algorithm
classes as backtesting.

**Design constraint:** Workers and DecisionLogic must not know they are running in an AutoTrader
session. Same classes, same interfaces. Only the runner and the executor change.

## From profile to running threads

```
    ┌─────────────────────┐
    │  AutoTraderConfig    │  ← configs/autotrader_profiles/mock/mock_session_test.json
    └─────────┬───────────┘
              │
    ┌─────────▼───────────┐
    │ autotrader_startup   │  ← creates all pipeline objects
    │ setup_pipeline()     │     (mirrors process_startup_preparation)
    └─────────┬───────────┘
              │ creates
              ▼
    ╔═════════════════════════════════════════════════════════╗
    ║  RUNTIME                                                ║
    ║                                                         ║
    ║  Thread 1              Thread 2 (Main — Algo Loop)      ║
    ║  ┌────────────┐        ┌─────────────────────────────┐  ║
    ║  │ TickSource │  queue │ intake.next_instant()       │  ║
    ║  │ (mock or   │───────►│ 1. executor.apply_tick()    │  ║
    ║  │  websocket)│ Queue  │ 2. bar_controller           │  ║
    ║  └────────────┘        │ 3. executor.resolve_due()   │  ║
    ║                        │ 4. workers → decision, once │  ║
    ║                        │ 5. decision_logic → executor│  ║
    ║                        │ 6. clipping_monitor         │  ║
    ║                        └─────────────────────────────┘  ║
    ║                          │            │                 ║
    ║              ┌───────────┘            │                 ║
    ║              ▼                        ▼                 ║
    ║  ┌──────────────────┐   ┌──────────────────────┐        ║
    ║  │ LiveTradeExecutor│   │ ClippingMonitor      │        ║
    ║  │ + MockAdapter    │   │ (per-pass timing)    │        ║
    ║  └──────────────────┘   └──────────────────────┘        ║
    ╚═════════════════════════════════════════════════════════╝
```

## Where to read next

| Document | Answers |
|---|---|
| [autotrader_runtime_model.md](autotrader_runtime_model.md) | which thread does what, why the tick source and the broker adapter are separate, how a session starts / runs / ends, what survives a restart |
| [autotrader_configuration.md](autotrader_configuration.md) | the profile cascade, the deployment identity a restarted bot inherits, the two fingerprints |
| [autotrader_data_intake.md](autotrader_data_intake.md) | tick sources, the sentiment feed, the staleness contract, warmup |
| [autotrader_capital_and_safety.md](autotrader_capital_and_safety.md) | what the bot may spend, committed funds, whose account it is, stops and targets, the circuit breaker |
| [autotrader_venue_integration.md](autotrader_venue_integration.md) | broker config acquisition, the Kraken execution tier, polling, the drift audit, the connection ladder |
| [autotrader_observability.md](autotrader_observability.md) | the live console, the clipping monitor, the three log channels |
| [unattended_operation.md](unattended_operation.md) | what reaches the operator when nobody watches: Telegram alerts, the liveness ping, the supervisor |

Outside this folder, and owned there rather than here: the execution layer
([architecture_execution_layer.md](../architecture/architecture_execution_layer.md)), the live
execution stack's order path
([live_execution_architecture.md](../architecture/live_execution_architecture.md)), the
order-feature contract ([venue_order_features.md](../architecture/venue_order_features.md)), the
session-end policy ([session_end_policy.md](../architecture/session_end_policy.md)) and the
external-connection policy
([external_connection_policy.md](../architecture/external_connection_policy.md)).

## What a session records

A backtest of a session's window can only be compared with the session through what the session
recorded of its inputs and its state — most of it taken when it started, the tick stream's record
and the state frames written as the session runs:

- `header.json` — the profile it was given (`config_id`); what it runs with, the application
  defaults merged in and every parameter default filled in (`rendered_config_id`); its code
  (`code_identity`)
- the broker configuration it trades with, frozen in the run-config store and named
  `broker_config_id` in `io/broker.json`, beside `config_hash`
- `io/warmup_history.json` — the bars its workers started from
- `io/tick_stream_events.jsonl` — for a live tick source, every outage with the venue's public
  trade ids around it, so the comparison can bound what the session never saw, and every trade it
  refused ([AutoTrader Data Intake](autotrader_data_intake.md), *KrakenTickSource*)
- `io/state_frames.jsonl` — what the session held and decided, moment by moment: the account, the
  open positions and resting orders, every worker output and the decision — on a cadence of the
  canonical clock, at a closed bar, at an order and at its end (#579). The live side of the
  comparison, which unlike the backtest cannot be run again; its latest frame is served while the
  session runs, with its age (`GET /api/v1/reports/runs/{run_id}/state-frames/latest`, #611)
- `io/trades.jsonl` — every trade the session closed, one line each the moment it closed, in the
  shape the trade history serves (#476). The history the report reads at the end keeps only the
  newest trades, and a session killed before its end writes no report at all
- `diagnostics/<sink>.jsonl` — every row a diagnostics sink records, as the logic records it, beside
  the table written at the end (#476)
- `io/algo_state_restored.json` — the algo state the session found at its start, taken or refused,
  with its age (#476): the store is overwritten while the session runs, so no later read can say
  what the session started from
- its ledger rows — each trading day booked as it seals, the row of its close written last (#476):
  a session killed on day 29 keeps the 28 days it sealed, and the missing close says it did not end
  ([Reading the Results Ledger](../user_guides/results_ledger_guide.md))
- `days/<day>/` — at each trading day's boundary, the day of every stream above that is written line
  by line, sealed into an immutable parquet file at the stream's own path; the stream's file starts
  the next day afresh, and every reader reads the two as one stream
  ([Day Records](../architecture/run_stream_day_records.md))

What keeping them costs the session, measured 2026-10-26 and 2026-10-27 on the development
container with `python/experiments/cost_probes/probe_run_record_cost.py`: a seal rewrites the
session's ledger fragment, durably, in about 13 ms on a local disk and about 110 ms on the
container's drive behind its bridge, once per boundary check; a streamed trade line takes about 15 µs and a diagnostics line about 6 µs
(about 200 µs behind the bridge); letting the log buffer go of a day's ordinary lines about 25 ms per
100,000. Sealing a day of state frames at the default cadence of a minute into its day record takes
about 100 ms on a local disk and about 190 ms behind the bridge, a day of a few trades about 6 ms. The
boundary check itself costs 95 ns per tick. The probe is run again on a server and after the seal
changes.

Why a run keeps these, and what no run records:
[A run is a record, and an old one stays true](../introduction_to_the_ide.md#a-run-is-a-record-and-an-old-one-stays-true).
The other files a session leaves: [autotrader_observability.md](autotrader_observability.md).

## Acceptance Testing — Live Field Study (#332)

The Live Field Study is the real-money acceptance gate: an operator-driven, deterministic phase
sequence (`CORE/live_field_study/live_field_study`) that drives the full live execution stack
through every order type, modify/cancel path, rejection battery, partial close, and idle
heartbeat against real Kraken Spot at min-lot. It records the run as analysis-ready JSONL
(two planes — bot-observed via #348 + broker-truth via #151) and a post-run analyzer emits
a PASS/FAIL acceptance certificate (mirroring the benchmark / live-adapter certificates).

It reuses the existing `request_session_end` API (#348) for a clean exit, asserts the
account is flat before trading (`Reconciler.is_account_flat()`, #151), and self-aborts on
a budget (`max_session_cost_usd`) or wall-clock (`session_timeout_s`) breach.

Operator guide: [field_study_guide.md](../tests/live_field_study/field_study_guide.md).
The certificate is a release-gate item ([release_certificates.md](../architecture/release_certificates.md)).

A second study runs on the same parts: the **security study** (#358) proves the account's
protective rules fire with real money, in a sequence of sessions — see
[security_cert_guide.md](../tests/security_cert/security_cert_guide.md). What the two share lives
in `python/framework/acceptance_studies/`: the phase engine, the interface by which the session
recognises a study, and the capture's setup and preflight.

## File Structure

```
python/framework/autotrader/
  autotrader_main.py             Runner: run(), shutdown, signal handling
  autotrader_event_loop.py        Tick processing loop (main thread, hot path)
  autotrader_display_exporter.py Display frames from the live pipeline state (#400)
  deployment_resolver.py         Whether the session joins a deployment, starts one, or stands alone (#497)
  dry_run_resolver.py            Whether the session places real orders, answered once
  kraken_ohlc_bar_fetcher.py     Kraken OHLC bar fetch (public API, no auth)
  live_clipping_monitor.py       Per-tick timing, clipping detection (#197)
  session_log_rotator.py         Rotates the session log at the trading-day boundary (#476)
  session_log_retention.py       Prunes rotated daily session logs (#357)
  startup/                       Building the session, phase by phase
    autotrader_startup.py          Pipeline object creation, the loggers and the run header
    autotrader_pipeline_bundle.py  What setup_pipeline hands back (named, not positional)
    autotrader_logger_bundle.py    The session's three log channels + run identity
    autotrader_account_model.py    Market, trading model and book currency of the session's account
    autotrader_broker_config_setup.py  Broker config load + adapter (mock static / live dynamic / live static)
    autotrader_data_preparer.py    A mock session's one scenario, prepared through the shared MountPreparer (#438)
    autotrader_warmup_preparator.py  Warmup bar loading (mock: the mount's package, live adapter: API) into a WarmupHistory
  cold_start/                    What an earlier session left behind (#355)
    cold_start_setup.py            Reads the carry-over at boot, builds the cold start, runs its boot step
    cold_start_adopter.py          Takes over what an earlier session left at the venue — or refuses
    carried_readings.py            Whether the carried drawdown curve and risk baseline continue (#626)
  run_record/                    What the run leaves as its record
    rendered_profile_builder.py    What the session runs with, as one document (#547)
    order_event_stream_setup.py    The order-event stream: opened, registered, read back (#362)
    autotrader_report_coordinator.py  Writes every run output from the finished result (#391)
  safety/                        The safety layer #358 certifies with real money
    safety_circuit_breaker.py      Soft breaker, hard stop, daily loss and their record (#356, #314)
    risk_baseline_tracker.py       The one number every risk limit measures against (#356)
  operator_alerts/               Telegram alerts and the liveness ping (#235) — unattended_operation.md
  tick_sources/
    abstract_tick_source.py      AbstractTickSource ABC
    mock_tick_source.py          Scenario base-data replay (#438) tick source
    kraken_tick_source.py        Kraken WS v2 tick source (#232)
    kraken_tick_message_parser.py  WS JSON → TickData parser (#232)
    tick_source_setup.py         Builds the profile's tick source and starts its feeder thread
python/configuration/autotrader/
  autotrader_config_loader.py          JSON → AutoTraderConfig (reads, checks, builds)
  abstract_broker_config_fetcher.py    ABC for venue config fetchers
  broker_config_fetcher_factory.py     Picks the venue's config fetcher
  kraken_config_fetcher.py             Kraken REST API fetch (symbol specs + balance)
python/configuration/cascade/
  autotrader_cascade.py                The profile's layers: app defaults, profile, mock switches, flags

python/framework/types/autotrader_types/
  autotrader_config_types.py     AutoTraderConfig, DisplayConfig, sub-configs
  autotrader_result_types.py     AutoTraderResult
  autotrader_display_types.py    AutoTraderDisplayStats, PositionSnapshot, TradeHistoryEntry (#228)
  autotrader_session_data_types.py  The prepared data a mock session starts from (#438)
  clipping_monitor_types.py      ClippingReport, ClippingSessionSummary
  cold_start_types.py            The boot situation the decision logic sees, and its answer (#493)
  display_label_cache.py         Label tables for the dashboard's ALGO STATE panel (#271)
  field_study_types.py           Field Study phases and their state machine (#332)
  operator_alert_types.py        Operator alert kinds, levels and the message (#235)
  safety_session_types.py        What the circuit breaker saw over one session (#356, #314)

python/system/ui/
  autotrader_live_display.py     Live console dashboard (#228, rich.live, responsive layout)

python/cli/
  autotrader_cli.py              CLI: run --config
  broker_config_cli.py           CLI: sync — fetch + cache broker configs for dynamic brokers

configs/autotrader_profiles/          One folder per PURPOSE — the parent holds no profile
  production/                        the ones that trade for real, unattended
    ethusd_production.json                 ETHUSD, Kraken API
    solusd_production.json                 SOLUSD, Kraken API
    dashusd_production.json                DASHUSD, Kraken API
    dotusd_production.json                 DOTUSD — binds no signal source, a data-independence proof
  observation/                       real feed, dry_run pinned true, nothing is placed at the venue
    dry_run_resting_probe.json       resting-order probe in a dry run
  field_study/                       the real-money acceptance test (#332)
  mock/                              mock sessions, one per test suite
    mock_session_test.json           Full mock session test (BTCUSD parquet replay)
    trade_lifecycle_test.json        Trade lifecycle test (BTCUSD, 15K ticks)
    btcusd_mock_safety.json          Safety circuit breaker test (aggressive thresholds)

configs/credentials/venues/
  kraken_credentials.json        Mock/default credentials (tracked)
```

## Session logs — daily rotation and what is kept

The session log rotates at the market's own trading-day boundary
(`framework/utils/trading_day_anchor.py`; the rotation is `session_log_rotator.py`), so a
long-running session writes `session_logs/autotrader_session_YYYYMMDD.log` once per day rather
than one file that grows for a month. The rotation is driven by BOTH event sources — a feed
that goes quiet across the boundary still rotates, because the heartbeat advances the canonical
clock and calls the same check.

**What the rotation used to leave behind is now pruned on every rotation** (#357). The window
is `file_logging.session_logs.retention_days` in `app_config.json`, 30 by default, and `0`
keeps everything. Three things it will never do: touch the active day's file, touch a file
whose name is not `autotrader_session_YYYYMMDD.log`, or delete without saying so — a removal
reaches the session channel naming the files, where the post-session summary picks it up.

The age comes from the file NAME, not its mtime. The name is the trading day the file holds;
the mtime is only the last time something was written into it, and asking the filesystem costs
a `stat` per file — about 2.1 ms on this bridged mount — to answer a question the name already
answers.

**This is the one retention rule that fires by itself, and it is the exception.** The run TREE
is pruned by `run_index_cli.py prune`, which the operator triggers and which deletes nothing
without `--apply`. The difference is who is present: these files belong to a session that is
still running, unattended, where there is nobody to ask.

## Running a session

```bash
# CLI
python python/cli/autotrader_cli.py run --config configs/autotrader_profiles/mock/mock_session_test.json

# VS Code launch.json
# 🤖 AutoTrader: BTCUSD Mock
```

A session that sends real orders refuses to start while its code is not committed, in this
repository or in the one its strategy comes from — and while that code is edited during the
start. `--allow-dirty` is the recorded way through the first for a deliberate test from a working
tree, never through the second — see
[Run Origin and Code Identity](../architecture/run_origin_and_code_identity.md#real-orders-from-uncommitted-code).

## Roadmap

| Step | Issue | Description | Status |
|------|-------|-------------|--------|
| 1a-α | #229 | Skeleton + mock session | ✅ |
| 1a-β | #230 | Live Broker Config (Kraken API) | ✅ |
| 1b | #231 | Live Warmup (KrakenOhlcBarFetcher) | ✅ |
| 3 | #133 | KrakenAdapter Tier 3 (execution, dry-run, broker settings) | ✅ |
| 4 | #133 | Active Order Lifecycle Lifting | ✅ |
| 2 | #232 | Kraken Tick Source (WebSocket v2) | ✅ |
| — | #228 | Live Console UI (rich.live, responsive layout) | ✅ |
| — | #252 | Broker Config Dual-Use Separation (static seed + runtime cache, config_mode, hash ID) | ✅ |
