# Test Taxonomy

All tests are classified by **pipeline domain** and **test type**. pytest marks are applied automatically by `tests/conftest.py` based on the file path — no marks needed in individual test files.

---

## Mark Reference

| Mark | Applied to | Run with |
|---|---|---|
| `simulation` | `tests/simulation/` | `pytest -m simulation` |
| `autotrader` | `tests/autotrader/` | `pytest -m autotrader` |
| `parity` | `tests/parity/` | `pytest -m parity` |
| `framework` | `tests/framework/` | `pytest -m framework` |
| `data` | `tests/data/` | `pytest -m data` |
| `benchmark` | `tests/simulation/benchmark/` | excluded from normal runner |
| `live_adapter` | `tests/live_adapters/` | excluded from normal runner — requires real account |
| `live_field_study` | `tests/live_field_study/` | excluded from normal runner — operator-driven live release gate (#332) |
| `live_signal_feed` | `tests/live_signal_feed/` | excluded from normal runner — operator-driven producer contract gate (#466) |
| `security_cert` | `tests/security_cert/` | excluded from normal runner — operator-driven real-money security study gate (#358) |

Every mark above is a **path synonym**: it falls out of the tree, so it cannot drift from the
suites it claims to cover. A `unit` / `integration` pair used to sit here too and was removed —
those two were the only ones that needed a maintained list of directories, the list was wrong
(eight suites were missing from it), and nothing ever selected on them. Where this document says
*unit* or *integration* below, it is describing what a suite DOES; there is no mark behind it.

---

## Test Matrix

```
                      parity   live-api   benchmark
simulation                                     ✓
autotrader              ✓          ✓
framework
data
live_adapters                      ✓
```

**Axes:**
- **Horizontal (test type):** parity → sim vs. AT identical output; live-api → real broker contract (not in normal runner); benchmark → throughput regression. Each column is a mark that exists
- **Vertical (pipeline domain):** which world(s) the test exercises

Whether a suite is isolated or drives the whole pipeline is described per suite in the map below,
in prose — it is a useful thing to know and a poor thing to select on.

---

## Suite Directory Map

```
tests/
├── simulation/
│   ├── baseline/          integration — deterministic trade sequence, P&L, order flow
│   ├── core/              integration — prepare/execute seam (#417): split equivalence, mount reuse/determinism, data identity
│   ├── margin_validation/ integration — margin check, rejection, zero-balance
│   ├── multi_position/    integration — concurrent positions, close sequences
│   ├── partial_close/     integration — partial close mechanics
│   ├── sltp_limit_validation/ integration — SL/TP + limit/stop order semantics
│   ├── spot_trading/      integration — spot sell sequences, dual-balance
│   ├── active_order_display/  integration — order display in scenario summary
│   ├── pending_stats/     integration — pending-order counters
│   ├── modify_lifecycle/  unit — async modify/cancel scheduling + resolution (#318)
│   ├── trade_emission/    unit — sim BrokerTrade emission via shared _fill_open_order (#326)
│   ├── tick_clipping/     unit — bar rendering ordering guard (#293 regression)
│   ├── order_precision/   unit — order price → digits normalization (#332)
│   ├── event_channel/     integration — decision event channel dual-world parity (#348)
│   ├── optimization/      unit — parameter optimization: grid expand, override, ledger, ranking, sensitivity, grid validation (#390)
│   ├── swap_cost/         unit — overnight swap accrual: debit/credit/triple, spot=0, determinism (#365)
│   ├── robustness/        unit — multi-window + IS/OOS validation: roles, distribution, WFE, constancy, verdict (#367)
│   ├── trend_channel_reference/ integration + unit — didactic full-order-surface reference: LIMIT/STOP entries, its own SL/TP and trail (#625), partial, multi-position (#118)
│   ├── stale_stress/      integration — planned stale-data windows drive both staleness contracts + overlap guard (#436)
│   └── benchmark/         benchmark — throughput regression (excluded from runner)
│
├── autotrader/
│   ├── integration/       integration — mock session, trade lifecycle, trade scenarios (full pipeline)
│   ├── live_executor/     unit — LiveTradeExecutor, LiveRequestProcessor, async submit/modify/cancel/trades_query/polling_cadence/drift_audit/decision_event_dispatcher, undecided dry-run poll (#319, #321, #318, #326, #320, #327, #348, #505)
│   ├── loop_cadence/      unit — clock injection + heartbeat re-poll + decision ghost-pass cadence (#360) + market-data staleness contract (#436) + disturbance episodes (#451) + session-log rotation and retention (#476, #357)
│   ├── operator_alerts/   unit + integration — operator alerts and the liveness ping (#235): channel, dispatcher,
│   │                      pinger, messages, setup, and a short mock session end to end
│   ├── order_guard/       unit — OrderGuard scenarios and unit cases
│   ├── safety/            unit + integration — circuit breaker (margin + spot), the hard stop through the real loop
│   ├── cold_start/        unit — boot adoption of our own resting orders + carry-over (#355)
│   ├── reconciliation/    unit — broker truth-pull + Reconciler ALERT_ONLY (#151)
│   ├── session_end/       unit — what a session leaves standing and how it is reported (#492):
│   │                      the policy, the cleanup, realised-vs-valued, the phantom-drawdown guard, and
│   │                      that a normal stop waits for the orders on their way (#630)
│   ├── session_stop/      unit + integration — a session's stop (#630): its settings, the budget under a
│   │                      declared supervisor kill, the check at the start
│   ├── session_validation/ unit — SessionPostRunValidator: the AutoTrader Tier-1 channel, shared stress/slow-component checks
│   ├── state_frames/      unit + integration — what a session records of its own state, moment by moment (#579):
│   │                      the cadence, a closed bar, an order, the last frame against the report
│   ├── api_monitor/       unit — broker REST latency/error telemetry (#351)
│   ├── field_study_machine/  unit — Field Study phase state machine (#332)
│   ├── security_study/    unit — security study phase machine, phase declarations, lot rules, the
│                          session's end concluding what the hard stop overtook (#358)
│   ├── kraken_adapter/    unit — Kraken private-call nonce monotonicity + lock (#332), client-order-id wire key + read-back (#473), dry-run fill rules (#505)
│   └── tick_sources/      unit — a venue tick before anything sees it: the quote a trade executed
│                          against, two subscriptions on one connection, recorded Kraken frames (#520)
│
├── parity/                parity — simulation vs. AutoTrader identical output (#294, #318, #326, #360 sim ghost-pass)
│
├── framework/
│   ├── bar_rendering/     unit — BarRenderingController consistency
│   ├── batch_validations/ unit — ScenarioValidator, BrokerDataPreparator, PostRunValidator, market-fit advisory (Phase 0 batch pipeline)
│   ├── config/            unit — execution_config 3-level cascade (#137) · deep_merge list-merge ·
│   │                      AutoTrader loader field coverage (every block field reachable from JSON) ·
│   │                      configuration variants: a stress variant laid over its base, the refusals (#674) ·
│   │                      every merge step names its configuration layer · the workspace twin reader (#674)
│   ├── connection_ladder/ unit — shared retry decision for every external connection: classification, backoff, jitter, budget, give-up (#473)
│   ├── config_directory/  unit — every configuration that can start a run: what a file declares, unreadable files as rows, precedence, the per-file cache, run figures from the run index, and the console views over it (#554)
│   ├── fixture_catalog/   unit + one real production — the runs a consumer pins: the catalog's completeness, the production record and the current fixture, a session sequence's profiles, the report-coverage run carrying every asserted property (#576)
│   ├── golden_samples/    unit over committed samples — every aggregate frozen from a fixture production, rebuilt through today's code and compared field by field, and the read-time views composed from the frozen rows (#557)
│   ├── indicator_series/  unit + one real backtest — what a worker draws on a run's chart (#379): each declaration held to the worker's outputs, the value recorded for a closed bar, the orders the same with the recording on and off
│   ├── indicators/        unit — the shared indicator library: what each name means (Wilder vs EMA vs simple), the scalar/series parity, and the warmup each recursive average needs (#517)
│   ├── loop_events/       unit — the loop core's event vocabulary and its one timeline (#457): two stamps per event, earliest stamp then submission order, no kind first, one instant per stamp, ticks of one instant as one data slice
│   ├── loop_pass_order/   integration — what each event loop calls in each kind of pass, and in which order, spied on the real collaborators: the backtest's tick, clipped tick and ghost pass, the AutoTrader's tick, idle and stop-wait pass (#458)
│   ├── loop_timeline/     unit + integration — the backtest's timeline driver (#460): ticks grouped by arrival, due times and timers merged into instants, an order filled when it comes due, a due cancel first, a stop inside a sweep, the same run twice and no wall clock in the record
│   ├── worker_tests/      unit — worker computation, parameter schema, factory
│   ├── warmup_history/    unit + cross-path — the bars a run starts from: one synthetic stream through the backtest, mock and live
│   │                      warmup paths, the venue read by period and commit, start invariance, the injection guard, the outcome table (#588)
│   ├── signal_workers/    unit — SIGNAL worker type, provider, llm_sentiment, hybrid decision (#141), outage contract + episode capture (#434/#451)
│   ├── reporting/         unit — report builders, aggregators, IO/store, console renderers (#391/#433/#451)
│   ├── signal_coverage/   unit — SignalCoverageReport gap detection + scenario signal-window validation
│   ├── spread_estimate/   unit — the spread estimated from the trades' aggressor sides, and its measurement over an archive with the quoted truth beside it (#602)
│   ├── data_coverage/     unit — data format version spans (#453), which file a gap falls in (open times through the server clock, #562), how long a gap reads, which gaps are listed and whose silence each is, the window queries a run asks and the cache load it pays (#599)
│   ├── market_calendar/  unit — swap-rollover + DST calendar helpers + MarketClock awareness (#365)
│   ├── test_lot_grid.py  unit — a size rounded down onto a venue's lot grid of the minimum plus whole steps, not onto two decimals
│   ├── test_price_trigger.py  unit — the shared order-vs-market predicate: limit/stop reached on the quote or on the venue's trade, book side (#505, #605)
│   ├── test_resting_order_venue_rule.py  unit — the simulation fires stops and fills resting limits by the venue's declared rule, both account models; the dry run fills on the same tick (#605)
│   ├── test_order_features.py  unit — a logic declares its order features, a run refuses what its venue does not hold: the start, the batch's main process, the four entry points, the recorded exception (#625)
│   ├── test_own_exit_levels.py  unit — a logic's own stop and target: seeded, only tightened, closed once, restored only for restored positions (#625)
│   ├── test_order_endings.py  unit — one status per way an order ends, in both pipelines, and the counts declared from them (#362)
│   ├── order_events/      unit — every order transition as one event in both pipelines: the declared vocabulary held to the source, each order life step by step, the stream file, its run-index listing (#362)
│   ├── test_atomic_file_utils.py  unit — an atomic write is old or new; a durable one is synced before and after its rename
│   ├── test_record_line_utils.py  unit — a record of one JSON document per line loses only the line a write was cut off in (#576, #641)
│   ├── test_execution_counters.py  unit — every order count reaches the run and the running booking period; a period is taken once
│   ├── test_time_utils_utc.py  unit — every parsed or normalised datetime is UTC, also on a machine in another zone
│   ├── test_create_directory.py  unit — the one way the IDE creates a directory; a refusal is a named hard error that says why (#621)
│   ├── test_suite_runner_contract.py  unit — how the test runner names the way a suite ended, and that its defaults are the ones the config file shows (#660)
│   ├── test_server_clock.py  unit — a broker server's wall clock to UTC through the zone's daylight saving rules: both seasons, the changed hours refused (#562)
│   ├── market_compatibility/ unit — market activity metric, validator
│   ├── tick_parquet_reader/  unit — parquet reader normalization
│   ├── path_based_loading/ unit — workers and decision logics loaded by CORE name or file path
│   ├── activities/        unit + process — the activity list (#603): the kernel lock, entering and leaving, a holder
│   │                      killed with `kill -9` cleared, memory counted once per process, the memory check, every long-running entry point
│   ├── api/               unit — REST API endpoints
│   ├── live_telemetry/    unit — live-telemetry frame serializer (frame_to_json, #400); every dashboard panel rendered, the progress screen and its senders, render-failure reporting (#586)
│   ├── field_study_recorder/ unit — Field Study JSONL recorder + stream projection + certificate analyzer (#332, #566)
│   ├── security_cert_certificate/ unit — security study certificate analyzer over five stage runs + rule catalog completeness (#358)
│   ├── algo_clock/        unit — wall-clock ban lint (decision logic/workers, CI plane)
│   ├── algo_clock_validator/ unit — wall-clock ban, runtime startup validator: AST scan of loaded algos (CORE + user) + batch pre-flight (#359)
│   ├── discovery_validity/ unit — the three discovery caches compare the config fingerprint they were already writing (#486 finding 57); a config change moves no bar file, so mtime alone kept serving a stale cache
│   ├── docs_articles/     unit — the committed glossary held to its articles, what the article loader refuses, the entry, its links and its wrapping, looking a term up (#665)
│   ├── docs_consistency/  unit — every link, heading, repository path, term reference and code target in the documentation exists (#665)
│   ├── static_analysis/   unit — undefined-name gate (pyflakes) over python/ + tests/; the ruff/vulture backlog tier is measured, not gated
│   ├── cache_transparency/ unit + integration — nothing an algo sees depends on the portfolio's lazy marking: the observer
│   │                      probe's record with the cache on and off, a session read at its tick, the read-only algo mask (#653)
│   ├── behaviour_comparison/ unit + integration — one fixed backtest on two code stands (#641): the rule of what a run
│   │                      does not execute held to what shipped sets load; a clone at a commit that leaves its source
│   │                      untouched; the scratch home — caches copied, archive and workspace linked; whether each stand
│   │                      ran on its own code; which records are compared and why the rest are not; the records
│   │                      held value by value and judged; a neutral and a defective commit end to end, nothing left
│   │                      behind
│   ├── divergence_report/ unit + integration — a live session against a backtest of its window: the backtest built from the session's
│   │                      record — rendered profile, frozen broker document, recorded warmup — every block declared; the live
│   │                      side's segments, windows and trading days, each day compared or excluded with every cause; the
│   │                      gate — code path, strategy, configuration, broker document, window — that refuses a pair; the
│   │                      measures — each day's decision, each order, the account values, the day attribution — on
│   │                      real backtests too; the window's gaps and what they leave out; what the venue's own record
│   │                      confirms and refutes — its trades, the account's movements in its ledger; the verdict by
│   │                      the rules, and the command that joins it all (#512)
│   ├── venue_history/     unit — what a venue itself records, read from Kraken: the public trade list and an account's
│   │                      ledger at the venue, against recorded answers; the seam that hands readers out (#512, #127)
│   ├── composite/         unit — which accounts may add up: the composite definition and its floor, the key projected from
│   │                      the rendered configuration, joins and splits, the excluded member, every shipped value classified (#615);
│   │                      the start's twin pairing and the shipped strategy lifecycle chain (#628)
│   ├── rendered_config/   unit — what a run records it ran with: the one strategy renderer and its portable type key, every shipped
│   │                      scenario set's document against what its subprocess reads, the header naming it, never fatal (#547);
│   │                      which layer set each value, frozen beside it (#674)
│   ├── run_entry_census/  integration — real runs held to the run store's declaration: no undeclared file, every member written
│   │                      somewhere, the stream versions, the run index row; a sweep and mock sessions, one without log files (#621)
│   └── store/             unit — the store catalog: completeness, what it prints, its two dated-claim advisories, the shared index base (atomic write, delete-and-rebuild, logic version, the lock per index between processes, #650), generic form-A retrieval, carry-over envelope (#486), carry-over identity + declared continuation + boot continuity checks (#358)
│
├── data/
│   ├── import_pipeline/   unit + integration — tick import, duplicate detection
│   ├── data_integration/  integration — volume integrity
│   ├── inter_tick_interval/   unit — interval stats
│   ├── raw_archive_reimport/  unit — the raw-archive re-import tool over a temp archive: selection
│   │                          by member name, broker resolution, extract, verify's checks, clean's
│   │                          SHA-256 proof (#562)
│   ├── scenario_generator/    unit — block generation
│   ├── signal_import/     unit — signal JSONL→parquet import, index, projected reader, v0 parity (#429)
│   └── tick_processing_budget/ unit — budget filtering
│
├── live_adapters/         live-api — real broker API validation (excluded from runner)
│   ├── test_kraken_adapter_order_lifecycle_dry.py    AddOrder dry-run (validate=true), no funds
│   ├── test_kraken_adapter_order_lifecycle_live.py   Full lifecycle, real orders, no fills
│   ├── test_kraken_adapter_order_lifecycle_fill.py   Fill validation, real MARKET execution
│   └── reports/           release receipt JSON files (committed per release)
│
├── live_field_study/      acceptance — operator-driven live release gate (excluded from runner) (#332)
│   ├── test_field_study_certificate.py  CI-friendly committed-certificate validation
│   └── reports/           PASS/FAIL acceptance certificates (committed per release)
│
├── live_signal_feed/      acceptance — producer contract gate (excluded from runner) (#466)
│   ├── test_signal_feed_transport.py    endpoint, credential, free-routes-only, provenance
│   ├── test_signal_feed_contract.py     envelope shape / stamps / reader — transport-independent
│   ├── test_signal_feed_series.py       seq + epoch in-run, and rewind across two certificates
│   ├── test_signal_feed_certificate.py  CI-friendly committed-certificate validation
│   └── reports/           PASS/FAIL contract certificates (committed per release)
│
└── security_cert/         acceptance — real-money security study gate (excluded from runner) (#358)
    ├── test_security_cert_certificate.py  CI-friendly committed-certificate validation
    └── reports/           PASS/FAIL security certificates (committed per release)
```

The contract assertions themselves are pure functions over an envelope, so they are also
exercised WITHOUT a network in `data/signal_import/` against the frozen frame sample and
against deliberately broken copies of it (#466 netless half).

---

## Parity Suite — Category Notes

Parity tests (`tests/parity/`) are the only tests that exercise **both** pipelines simultaneously.
They prove that simulation and AutoTrader produce identical output given identical input. See
[bar_parity_tests.md](parity/bar_parity_tests.md) for the full matrix.

Parity tests complement shared code — they are not a substitute. See `docs/architecture/simulation_vs_autotrader_flow.md` for the architectural rationale.

---

## Adding New Tests

When adding a new test suite:

1. Place it under the correct pipeline domain directory (`tests/simulation/`, `tests/autotrader/`, etc.)
2. The root `tests/conftest.py` marks it automatically — no action needed
3. If a new top-level category is added (rare), update `tests/conftest.py` and this document
4. Add an entry to this matrix table and the suite directory map above
