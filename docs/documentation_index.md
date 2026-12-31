# Documentation Index

## Getting Started

| Document | Description |
|----------|-------------|
| [Introduction to the IDE](introduction_to_the_ide.md) | The two pipelines, the kinds of run, what every run records so that an old one stays true, and where each part is explained |
| [Glossary](glossary.md) | What each term means — one meaning per word |
| [Quickstart Guide](user_guides/quickstart_guide.md) | Create your first strategy (Worker + Decision Logic + Config) |
| [CLI Tools Guide](cli_tools_guide.md) | All CLI commands with examples and workflow overview |
| [Worker Naming](user_guides/worker_naming_doc.md) | Worker reference system, path-based loading, requirements contract |
| [Algo Masks](user_guides/algo_masks.md) | What an algo receives instead of an engine object — the read-only masks, their fields and where each value comes from (#653) |
| [Algo State Persistence](user_guides/algo_state_persistence_guide.md) | Restart-safe algo memory — snapshot/restore hooks, staleness, JSON contract |
| [Reading the Results Ledger](user_guides/results_ledger_guide.md) | What one ledger row is, which of its numbers add up, and what changes between one account and several |
| [Robustness Validation](user_guides/robustness_validation_guide.md) | Multi-window + In-Sample/Out-of-Sample overfit guard — roles, WFE, distribution, trust gate (#367) |
| [Trend Channel Reference](user_guides/trend_channel_reference_guide.md) | Didactic full-order-surface reference strategy — LIMIT/STOP entries, SL/TP, trailing, partial close, multi-position (#118) |

## User Algo Workspace

| Document | Description |
|----------|-------------|
| [User Algo Workspace & Loading](user_guides/user_modules_and_hot_reload_mechanics.md) | user_algos/ layout, on-demand loading, hot-reload mechanics |
| [External Workspace Setup](user_guides/external_workspace_setup.md) | Docker volume setup for external algo directories |
| [FiniexViewer Setup](user_guides/finiexviewer_setup.md) | Visual frontend — dual-repo dev environment, API server, Vite dev server |

## Configuration

| Document | Description |
|----------|-------------|
| [Config Cascade](config_cascade_guide.md) | Multi-level config cascade (app → global → scenario), parameter overrides |
| [user_configs/ Override System](user_configs_override_system.md) | How `user_configs/` overrides `configs/` — content-merge vs file-replace, list-merge by identifier |
| [Broker Config](broker_config_guide.md) | Multi-broker setup (MT5, Kraken), fees, symbol specifications |

## AutoTrader

| Document | Description |
|----------|-------------|
| [AutoTrader Architecture](autotrader/autotrader_architecture.md) | Start here — what it is, how a tick travels, where every file lives, and the map to the documents below |
| [AutoTrader Runtime Model](autotrader/autotrader_runtime_model.md) | Threading, tick source vs broker adapter, session lifecycle, what survives a restart |
| [AutoTrader Configuration](autotrader/autotrader_configuration.md) | The profile cascade, the deployment declaration, the two fingerprints |
| [AutoTrader Data Intake](autotrader/autotrader_data_intake.md) | Tick sources, sentiment feed, the staleness contract, warmup from the venue |
| [AutoTrader Capital and Safety](autotrader/autotrader_capital_and_safety.md) | What the bot may spend, committed funds, whose account it is, stops and targets, the circuit breaker |
| [AutoTrader Venue Integration](autotrader/autotrader_venue_integration.md) | Broker config acquisition, the Kraken execution tier, polling, drift audit, the connection ladder |
| [AutoTrader Observability](autotrader/autotrader_observability.md) | The live console, the clipping monitor, the three log channels |
| [When the Venue's Account and the Bot's Book Disagree](autotrader/venue_account_divergence.md) | The account is the bot's alone; every case where the venue and the bot's book part — what the bot does, and the operator's way out |
| [Unattended Operation](autotrader/unattended_operation.md) | What reaches the operator when nobody watches: Telegram alerts, the liveness ping a monitor turns into an alarm, the supervisor (#235) |
| [Outage Handling](user_guides/outage_handling_guide.md) | Connection/feed outages — mandatory staleness hooks, escalation ladder, OrderGuard floor, outage drills (#434/#436) |
| [Deployment & Ledger](user_guides/deployment_ledger_guide.md) | Reading a bot across its restarts — the mandatory `deployment` declaration, the history command, gaps and parameter changes (#497) |
| [Changing a Live Bot](user_guides/changing_a_live_bot_guide.md) | One invented week of real money: what each change of a running bot's configuration does to its trades, its record and its series (#626) |
| [Comparing Two Code Stands Before a Deploy](user_guides/behaviour_comparison_guide.md) | The same fixed backtest on the code that runs now and on the code to be deployed, each from a throwaway tree and scratch data home: which paths changed, both stands run, each run proving which code it loaded, their records held value by value — identical, different, reshaped or unseen; for a deployment the checkpoint it keeps, and whether a deploy was checked (#641) |
| [Comparing a Live Bot With Its Backtest](user_guides/divergence_report_guide.md) | The recommended setup of a live and a backtest system on one version, copying the live records, proving the comparing tree with an A/A, running the comparison and reading its verdict (#512) |
| [Adapter Development Guide](user_guides/adapter/adapter_development_guide.md) | How to implement a new broker adapter (Tier 1/2/3, config files, credentials, test suite) |
| [Kraken Adapter Setup](user_guides/adapter/setup_kraken_adapter.md) | API keys, broker settings, dry run, first run |

## Architecture

| Document | Description |
|----------|-------------|
| [Execution Layer](architecture/architecture_execution_layer.md) | Core Sim/Live hybrid architecture, shared portfolio logic |
| [Simulation vs Live Flow](architecture/simulation_vs_autotrader_flow.md) | Side-by-side tick flow comparison |
| [Loop Core](architecture/loop_core_architecture.md) | The event model and its one timeline, and the dispatcher that owns the order of every pass in both pipelines (#457, #458) |
| [Live Execution](architecture/live_execution_architecture.md) | LiveTradeExecutor, broker polling, LiveRequestProcessor |
| [Pending Order Lifecycle](architecture/pending_order_architecture.md) | 3-world model (latency, limit, stop), trigger logic |
| [Order-Event Stream](architecture/order_event_stream.md) | One record per order transition in both pipelines — the vocabulary and who writes it, where each step is recorded, the stream on disk and in the run index, determinism (#362) |
| [Broker Trade Records](architecture/broker_trade_records.md) | Order ↔ executions pairing model, BrokerTrade type, Tier-3 trades-query layer |
| [Trade Execution Visibility](architecture/trade_execution_visibility.md) | Trigger / BrokerOrder / Fills three-level model, Position.entry_trades + TradeRecord.entry_trades / exit_trades propagation, sub-line rendering, long-format event-stream CSV (#330) |
| [Warmup History](architecture/warmup_history.md) | The bars a run starts from — the last N bars complete at its first tick in every path, the seam a live session closes at that tick, the one checked route into the renderer, and what each pipeline does when a history falls short (#588) |
| [Market Model](architecture/market_model.md) | The three independent axes describing a venue — asset class, how a position is financed, and how prices come about — all eight combinations with what this project supports, and which price the strategy plane reads against the valuation plane |
| [Price representation](architecture/price_representation.md) | How a price is stored, computed and served, why float64 and not Decimal, and when to re-open it |
| [Data Storage Layout](architecture/data_storage_layout.md) | The store catalog — every data store by kind (record · carry-over · archive · derived · special) and retrieval form, the index obligation, why the bulk form stays outside the abstraction (#486) |
| [Store Entry Members](architecture/store_entry_members.md) | What one run or sweep directory may hold, file by file — the shapes, who writes each file and when, what the run list serves, and how a file is added (#621) |
| [Day Records](architecture/run_stream_day_records.md) | A session's streams sealed per trading day — what a day folder holds, how a day is sealed, what a day record keeps, and how a stream is read as one (#476) |
| [Accounting Periods](architecture/accounting_periods.md) | Which clock resets what — the swap rollover at 17:00 New York against the risk day at midnight UTC, the tick-level equity sample, the two carry-over cadences, and what deliberately does not reset |
| [Data Provenance](architecture/data_provenance.md) | Who wrote an imported file and what that is allowed to mean — the identity a producer states, the registry that maps it here, the three evidence grades, and the gate that keeps development data out of a measurement |
| [Fixture Catalog](architecture/fixture_catalog.md) | The runs a consumer pins as a committed procedure — every entry produced and checked by one command, the production record, why the current fixture is derived rather than stored (#576), and the golden samples frozen from it (#557) |
| [Run Origin and Code Identity](architecture/run_origin_and_code_identity.md) | What every run header states about where a run came from — the declared channel, client, principal and minted host — and which code it ran across every repository a component came from; who reads it (ledger, run index), what the capture costs, and why a real-money session from uncommitted code refuses to start unless `--allow-dirty` is typed (#551) |
| [Credentials Layout](architecture/credentials_layout.md) | Which secret points which way — the inbound consumer registry against the outbound peer and venue credentials, why an address never travels apart from its credential, and when the folder splits |
| [External Connection Policy](architecture/external_connection_policy.md) | One retry ladder, one give-up rule, one classification for all seven outbound connections — TRANSIENT / TERMINAL / INADMISSIBLE, why a write is resolved by asking rather than retried, the `cl_ord_id` wire key, who owns the wait (#473) |
| [Drift Audit](architecture/drift_audit.md) | Read-only local-vs-broker drift telemetry (#327) — FEE / VOLUME / PRICE counters, async trades-query consumer, live-display footer |
| [Decision Event Channel](architecture/decision_event_channel.md) | Typed ordered event channel — order/fill/cancel/partial-close/session-end hooks for decision logic, drain-at-boundary, request_session_end (#348) |
| [Session End Policy](architecture/session_end_policy.md) | What a run leaves behind (#492): which order types rest, what the run end does with them, spot against margin, and the incoherent pair with cold start |
| [Reporting Pipeline](architecture/reporting_pipeline.md) | One result model for console/file/API across sim + AutoTrader — capture → derive (postprocessor) → present; trade-history / order-history / portfolio slices, section taxonomy, ReportStore, /reports endpoints (#391) |
| [Parameter Optimization System](architecture/parameter_optimization_system.md) | Grid sweep over strategy params + run-results ledger (parquet) + objective ranking + one-factor sensitivity; sweep spec, dotted-path overrides, pluggable generator seam (#390) |
| [Swap / Overnight-Funding Cost Model](trading_realism/swap_cost_model.md) | Overnight swap accrual — signed debit/credit, triple-swap (T+2), DST-aware rollover, MarketClock awareness, per-trade reporting (#365) |
| [The Drawing Channel](architecture/drawing_channel_architecture.md) | What a worker shows on a run's chart (#379): its declared indicator series, the check at creation, the schema route, the stream per worker and the value that stands for a closed bar |
| [Live Telemetry Stream](architecture/live_telemetry_architecture.md) | The throttled live feed behind the console dashboards (LiveCoreSnapshot + frames), both pipelines, frames serializable as JSON (#400) — distinct from the report pipeline |
| [Warnings & Errors Tiers](architecture/warnings_errors_tiers.md) | Tier taxonomy (errors / Tier-1 major → validators / Tier-2 log) + the "no decisions in reports" principle; pre-run vs post-run validators, sim/AutoTrader channels (#395) |
| [Release Certificates](architecture/release_certificates.md) | The release-gate certificates, their shared CertificateIdentity, the version/dirty-tree guards and the observed-not-re-read rule |
| [Mock Adapter Guide](architecture/mock_adapter_guide.md) | MockBrokerAdapter for deterministic pipeline testing |
| [Order Guard](architecture/order_guard_architecture.md) | Pre-trade guard (the rules that deny an order before the executor, rejection cooldown, async callback) |
| [Performance Tracking Layers](architecture/performance_tracking_layers.md) | Two-layer model (per-component + event-loop profiler), defaults, graceful degradation, why no context-manager wrappers in the event loop |
| [What a Venue Holds](architecture/venue_order_features.md) | An adapter offers what its venue's API offers: what a run refuses, what a logic does instead (own exits) and what that costs |
| [Safety Circuit Breaker](architecture/safety_circuit_breaker_architecture.md) | Account-level protection (account-value floor, drawdown and daily limits, the risk baseline that survives a restart, the hard flatten, and the end-of-session record — AutoTrader only) |
| [Design Decisions](architecture/execution_design_decisions.md) | Historical reasoning behind architectural choices |
| [Batch Data Flow](architecture/batch_data_flow.md) | Subprocess data channels, serialization boundaries |
| [Market Capabilities](architecture/market_capabilities.md) | Worker activity metric declaration, pre-flight compatibility validation |
| [Normalization System](architecture/normalization_system.md) | `Normalizer` — central rescale/clamp/normalize for cross-instrument-comparable indicator values |
| [Diagnostics CSV Sink](architecture/diagnostics_csv_sink.md) | Generic per-run CSV channel — framework owns file logistics, strategy owns the schema (both pipelines) |
| [Component Metadata](architecture/component_metadata.md) | Author-declared version, doc link, recommended markets/instruments; soft market-fit warning |
| [Generator & Block Splitting](generator/generator_block_splitting_architecture.md) | Block splitting analysis, Generator Profile system, Correctness Metric |
| [API Server Architecture](architecture/api_server_architecture.md) | FastAPI foundation, CORS, endpoint guide, cache integration note |
| [API Contract Log](consumer/contract-log.md) | Every contract version newest first — what moved in each, for a consumer whose fixtures are several versions behind |

## Served to API Consumers

| Document | Description |
|----------|-------------|
| [Reading the documentation from the API](consumer/docs.md) | The three documentation routes, the ranked search, and the `Link` header every answer carries |
| [Why a field is null](consumer/nulls.md) | The three causes of a null — not applicable, not measured, not recorded — and what to render for each |
| [How a price is read](consumer/prices.md) | Which prices are the venue's decimals and which are computed, and how to round a computed one for display |
| [What makes one row unique](consumer/row-keys.md) | The declared row key, the several-lists form, and the one-unit-four-names join |
| [Which kind of run this is](consumer/run-kinds.md) | `group`, `ticks_from` and `orders_to`; which combination means money moved |
| [The run header](consumer/run-header.md) | Every key a run's header holds, its meaning, and the label to show it under |
| [What a field is called](consumer/fields.md) | The field catalog: label, tooltip, value labels and the meaning of null for each described key |
| [What a refusal says](consumer/errors.md) | The error vocabulary, and why one absence has four codes |
| [API Contract Log](consumer/contract-log.md) | Every contract version newest first |
| [One document per route family](consumer/) | Served at `/api/v1/docs`, which lists them at runtime |

## Data Pipeline

| Document | Description |
|----------|-------------|
| [TickCollector Guide](data_pipeline/tick_collector_guide.md) | MQL5 data collection, JSON schema, error classification |
| [Data Import Pipeline](data_pipeline/data_import_pipeline.md) | JSON→Parquet conversion, UTC normalization, bar rendering |
| [Signal Data Source](data_pipeline/signal_data_source.md) | Sentiment/signal source: JSONL→Parquet import, index, `data_sentiment_type` resolution, the live SSE stream transport |
| [Batch Preparation](data_pipeline/batch_preparation_system.md) | 7-phase orchestration system |
| [Duplicate Detection](data_pipeline/duplicate_detection_usage.md) | Artificial duplicate detection, data integrity protection |

## System

| Document | Description |
|----------|-------------|
| [What Runs on This Machine](architecture/activity_registry.md) | The activity list: one entry per running activity, held by a kernel lock, with the memory its processes hold |
| [Process Execution](process_execution_guide.md) | Subprocess architecture, ProcessPoolExecutor |
| [Tick Processing Budget](tick_processing_budget_guide.md) | Deterministic clipping simulation, virtual clock filtering |
| [Discovery System](discovery_system.md) | Volatility profiling, extreme moves, data coverage caching |
| [Stress Test System](stress_test.md) | Config-driven fault injection, seeded randomness |

## Contributing

| Document | Description |
|----------|-------------|
| [Documentation Style Guide](documentation_style_guide.md) | How documentation is written here — opening, boundaries, headings, wrapping, diagrams |
| [Documentation Articles](documentation_articles_guide.md) | One text file per term or page, and the build that makes the glossary from them (#665) |

## Test Suites

Each test suite has its own documentation in [`tests/`](tests/).

| Document | Description |
|----------|-------------|
| [Test Runner](tests/tests_runner_docs.md) | Unified runner, configuration, fail-fast |
| [Benchmark Baseline History](tests/simulation/benchmark_baseline_history.md) | Why the throughput baseline is what it is — what a re-registration has to carry, and the evidence behind each change |
| [Bar Parity Tests](tests/parity/bar_parity_tests.md) | Cross-pipeline parity: simulation vs. AutoTrader bar identity |
| [Tick-Route Parity](tests/parity/tick_route_parity_tests.md) | Each pipeline's ticks obtained the way it really does — the live parser against the collector's file through the importer — compared tick by tick and bar by bar |
| [Heartbeat Ghost-Pass Parity](tests/parity/heartbeat_ghost_tests.md) | Sim ghost-pass between ticks + weekend-gap gate (#360 Stage 2) |
| [Close-in-Flight Parity](tests/parity/close_in_flight_parity_tests.md) | A second close for a position joins the close already in flight, in both pipelines |
| [Booking Period Parity](tests/parity/booking_period_parity_tests.md) | A trading day's booking period holds its own closing value, in both pipelines and both account models |
| [AutoTrader Config](tests/autotrader/config_tests.md) | What the AutoTrader pipeline resolves before a session starts: `dry_run`, profile loadability, the account fee tier, the run origin, the uncommitted-code guard |
| [AutoTrader Integration](tests/autotrader/integration_tests.md) | End-to-end mock session validation |
| [Kraken Adapter Live Integration](tests/live_adapters/kraken_adapter_integration_tests.md) | Full order lifecycle against the real Kraken API — validate-only, real limit orders and a real fill round trip; funded account required, release-gate |
| [Live Field Study](tests/live_field_study/field_study_guide.md) | End-to-end real-money acceptance test + PASS/FAIL certificate — operator-driven, release-gate (#332) |
| [Field Study Machine](tests/autotrader/field_study_machine_tests.md) | The offline state machine behind that run — every phase outcome reachable without spending money (#332) |
| [Security Study](tests/security_cert/security_cert_guide.md) | The account's protective rules provoked with real money, stage by stage, and a certificate that says how each rule is proven — operator-driven, release-gate (#358) |
| [Security Study Tests](tests/autotrader/security_study_tests.md) | The offline phase machine behind that study — every verdict reachable without spending money (#358) |
| [Live Signal Feed Certificate](tests/live_signal_feed/signal_feed_certificate_guide.md) | Producer contract proof + PASS/FAIL certificate — operator-driven, release-gate (#466) |
| [Safety Circuit Breaker](tests/autotrader/safety_tests.md) | Account-value safety, phantom drawdown fix, config split, the baseline across a restart, the hard flatten, and what the session recorded |
| [Tick Sources](tests/autotrader/tick_source_tests.md) | What a venue tick IS before anything sees it: the quote a trade executed against, two subscriptions on one connection (#520) |
| [Live Executor](tests/autotrader/live_executor_tests.md) | LiveTradeExecutor pipeline |
| [Loop Cadence](tests/autotrader/loop_cadence_tests.md) | Clock injection, heartbeat re-poll, decision ghost-pass (#360) |
| [Algo State Persistence](tests/autotrader/state_persistence_tests.md) | Snapshot store, corrupt/stale policy, weekend-aware staleness, pre-flight (#354) |
| [State Frames](tests/autotrader/state_frames_tests.md) | What a session records of its own state, moment by moment (#579): the cadence, the frames at a closed bar and an order, the last frame against the report |
| [Order Guard](tests/autotrader/order_guard_tests.md) | Rejection cooldown, async callback |
| [Cold Start](tests/autotrader/cold_start_tests.md) | Boot-time adoption of our own resting orders + the framework carry-over (#355) |
| [Capital](tests/autotrader/capital_tests.md) | What the bot may actually spend (#489): committed funds on both check sites, the minimum-order boot refusal |
| [Reconciliation](tests/autotrader/reconciliation_tests.md) | Broker truth-pull + Reconciler ALERT_ONLY (#151) |
| [Session End](tests/autotrader/session_end_tests.md) | What a session leaves standing and how it is reported (#492): the two axes, the incoherent pair, realised vs valued, the phantom-drawdown guard, and the stop's wait for the orders on their way (#630) |
| [Session Stop](tests/autotrader/session_stop_tests.md) | A session's stop (#630): its settings, the budget under a declared supervisor kill, the check at the start |
| [Session Validation](tests/autotrader/session_validation_tests.md) | The AutoTrader Tier-1 channel: SessionPostRunValidator + the checks shared with the sim batch |
| [API Monitor](tests/autotrader/api_monitor_tests.md) | Per-endpoint broker REST latency/error telemetry (#351) |
| [Operator Alerts](tests/autotrader/operator_alerts_tests.md) | The alert channel, its dispatcher and the liveness ping (#235): the loop never waits, an outage costs one message, a refusal closes the channel, the ping follows the loop, no secret in a log line |
| [Kraken Adapter](tests/autotrader/kraken_adapter_tests.md) | The adapter's pure layers, offline: nonce monotonicity (#332), the client order id on the wire (#473), the stop / stop-limit price semantics in both directions (#500), and the venue's documented "not now" read as a passing fault (#598) |
| [Test Taxonomy](tests/test_taxonomy.md) | The human-readable test map — which suite covers which pipeline domain |
| [Baseline Tests](tests/simulation/baseline_tests.md) | Core functionality validation |
| [Batch Core Tests](tests/simulation/batch_core_tests.md) | Prepare/execute seam (#417): split equivalence, mount reuse/determinism, data identity |
| [Margin Validation](tests/simulation/margin_validation_tests.md) | Margin rejection, fill timing |
| [Multi-Position](tests/simulation/multi_position_tests.md) | Concurrent position management |
| [Modify Lifecycle](tests/simulation/modify_lifecycle_tests.md) | Order modification across its lifecycle |
| [Trade Emission](tests/simulation/trade_emission_tests.md) | Per-execution BrokerTrade records on fill |
| [Pending Stats](tests/simulation/pending_stats_tests.md) | Pending-order counters |
| [SL/TP & Limit Validation](tests/simulation/sltp_limit_validation_tests.md) | Stop-Loss/Take-Profit, limit/stop orders |
| [Partial Close](tests/simulation/partial_close_tests.md) | Partial position close |
| [Active Order Display](tests/simulation/active_order_display_tests.md) | Unresolved order reporting |
| [Spot SELL](tests/simulation/spot_sell_tests.md) | Spot BUY/SELL execution, insufficient base balance rejection |
| [Tick Clipping](tests/simulation/tick_clipping_tests.md) | Bar rendering correctness under tick processing budget clipping |
| [Event Channel](tests/simulation/event_channel_tests.md) | Decision event channel dual-world parity (#348) |
| [Order Precision](tests/simulation/order_precision_tests.md) | Order price → digits normalization (#332) |
| [Parameter Optimization](tests/simulation/parameter_optimization_tests.md) | Grid expand, override, ledger, ranking, sensitivity, grid validation (#390) |
| [Swap Cost Accrual](tests/simulation/swap_cost_tests.md) | Overnight swap accrual: debit/credit/triple, spot=0, determinism (#365) |
| [Robustness Validation](tests/simulation/robustness_tests.md) | Multi-window + IS/OOS: roles, distribution, WFE, constancy guard, verdict (#367) |
| [Trend Channel Reference](tests/simulation/trend_channel_reference_tests.md) | Didactic full-order-surface reference: LIMIT/STOP entries, its own SL/TP and trail, partial close, multi-position (#118) |
| [Stale-Data Stress](tests/simulation/stale_stress_tests.md) | Planned stale windows drive both staleness contracts (#436) + per-tick signal resolution counters (#433) |
| [Benchmark](tests/simulation/benchmark_tests.md) | Performance regression (environment-specific) |
| [Import Pipeline](tests/data/import_pipeline_tests.md) | Tick/bar import pipeline |
| [Signal Import](tests/data/signal_import_tests.md) | Signal JSONL→parquet import, index, projected reader, v0 parity (#429) |
| [Data Integration](tests/data/data_integration_tests.md) | Data chain integration |
| [Inter-Tick Interval](tests/data/inter_tick_interval_tests.md) | Market-side interval measurement |
| [Tick Processing Budget](tests/data/tick_processing_budget_tests.md) | Virtual clock filtering, ClippingStats |
| [Raw Archive Re-import](tests/data/raw_archive_reimport_tests.md) | The re-import tool over a temp archive: selection by member name, extract, verify's checks, clean's SHA-256 proof (#562) |
| [Scenario Generator](tests/data/scenario_generator_tests.md) | Block generation tests |
| [Batch Validations](tests/framework/batch_validations_tests.md) | Phase 0 validation: ScenarioValidator, BrokerDataPreparator map filtering |
| [Config Tests (Cascade + Merge Utility + Loader Field Coverage)](tests/framework/config_cascade_tests.md) | execution_config 3-level cascade, nested sub-group merge, unknown-key safety net (#137), deep_merge list-merge unit tests, the merge rule of every key, every AutoTrader config-block field reachable from JSON, app_config strictness, what a producing instance's identity means here, the installation's minted host identity, configuration variants derived from a scenario set, every merge step naming its configuration layer, and the workspace twin reader |
| [Suite Runner Contract](tests/framework/suite_runner_contract_tests.md) | How the test runner names the way a suite ended, and that its defaults are the ones the operator reads in the config file |
| [Worker Tests](tests/framework/worker_tests.md) | Worker framework validation |
| [Live Telemetry Tests](tests/framework/live_telemetry_tests.md) | Frame serialization, the signal-transport block in the operator's CONNECTION panel, every dashboard panel rendered from a full frame, the progress screen, and how a failing panel is reported |
| [Reporting Pipeline Tests](tests/framework/reporting_tests.md) | Unified reporting (#391–#403): builders, IO/store, console renderers — including the two signal planes and what a live-adapter session may not claim |
| [Logging Tests](tests/framework/logging_tests.md) | The log buffer carries records, not rendered lines: the fact survives, the rendering is reproduced character-identically, and a display setting cannot hide a report input |
| [Signal Worker Tests](tests/framework/signal_workers_tests.md) | SIGNAL worker type (#141): types, provider, llm_sentiment, hybrid decision, orchestrator dispatch, live transports (#468) |
| [Signal Coverage Tests](tests/framework/signal_coverage_tests.md) | Signal-series gap detection + scenario signal-window validation |
| [Data Coverage Tests](tests/framework/data_coverage_tests.md) | Data format version spans, the gap listing and its origin reading, the window queries a run asks |
| [Spread Estimate Tests](tests/framework/spread_estimate_tests.md) | The spread from trades without a quote, and the measurement checked against recorded quotes |
| [Normalizer Tests](tests/framework/normalizer_tests.md) | Central rescale/clamp/normalize apparatus |
| [Account Value Tests](tests/framework/account_value_tests.md) | One account-value definition per account model — the input every circuit-breaker limit sits on, and why spot answers None rather than guessing |
| [Account Drawdown Period Tests](tests/framework/account_drawdown_periods_tests.md) | The five deepest declines of the account curve: what a period is, the ranking, the hot-path discipline and the carry-over |
| [Account Leverage Tests](tests/framework/account_leverage_tests.md) | What an algo's `get_leverage()` answers — the account's leverage from the broker configuration, the figure margin divides by |
| [Round-Trip Fee Tests](tests/framework/round_trip_fees_tests.md) | What one completed trade costs in both account models, the two fee totals a run reports, the rule for a trade that realised nothing, and the excursion a spot trade records |
| [Spot Entry Capital Tests](tests/framework/spot_entry_capital_tests.md) | How much capital a new entry may commit, per account model — why `free_margin` is not that number at spot, and that the margin answer is unchanged |
| [Indicator Series Tests](tests/framework/indicator_series_tests.md) | Each worker's drawing declaration held to its outputs, the value the recorder writes for a closed bar, and the orders of a backtest the same with the recording on and off (#379) |
| [Indicator Tests](tests/framework/indicator_tests.md) | The shared indicator library: what each name means, that the per-tick and bulk forms of one indicator agree, and how much history each average needs |
| [Lot Grid Tests](tests/framework/lot_grid_tests.md) | A size rounded down onto a venue's lot grid — the symbol's minimum plus whole steps, never two decimals |
| [Price Trigger Tests](tests/framework/price_trigger_tests.md) | The shared order-vs-market predicate: has the market reached this price — on the quote, or on the trade where the venue decides on it (#605) — and which side of the book does this direction trade at |
| [Resting Order Venue Rule Tests](tests/framework/resting_order_venue_rule_tests.md) | The simulation executor fires stops and fills resting limits by the venue's declared rule, in both account models, and the dry run fills on the same tick (#605) |
| [Order Features Tests](tests/framework/order_features_tests.md) | What a logic declares against what its venue's API holds: refused at the start, in the batch's main process and at order time, and the exception a backtest may declare |
| [Own Exit Levels Tests](tests/framework/own_exit_levels_tests.md) | A logic's own stop and target per position: seeded, only tightened, closed once, gone with their position, restored only for restored positions (#625) |
| [Order Endings Tests](tests/framework/order_endings_tests.md) | One status per way an order ends, in both pipelines — who refused it, who cancelled it, what the end of a run leaves — and the counts declared from them |
| [Order Events Tests](tests/framework/order_events_tests.md) | Every order transition as one event in both pipelines — the declared vocabulary held to the source, each order life step by step, the stream file, the run index and the route |
| [Loop Event Tests](tests/framework/loop_events_tests.md) | The loop core's event vocabulary and its one timeline (#457): two stamps per event, the earliest stamp first, one instant per stamp, the ticks of an instant as one data slice |
| [Loop Pass Order Tests](tests/framework/loop_pass_order_tests.md) | What each event loop calls in each kind of pass, and in which order — pinned before the passes move behind one dispatcher (#458) |
| [Loop Timeline Tests](tests/framework/loop_timeline_tests.md) | The backtest's timeline driver (#460): the instants the intake hands over, and an order filled when it comes due |
| [Field Study Recorder Tests](tests/framework/field_study_recorder_tests.md) | The field study's capture as a copy of the order-event stream, and the certificate that reads it — offline, no order placed |
| [Security Study Certificate Tests](tests/framework/security_cert_certificate_tests.md) | The certificate that judges the security study's stages together, and the catalog of how each rule is proven — offline |
| [Trading Day Anchor Tests](tests/framework/trading_day_anchor_tests.md) | Where a market flips its trading day, and which day an instant belongs to — DST-aware, one answer for the log rotation, the daily-loss baseline and the record seal |
| [Warmup History Tests](tests/framework/warmup_history_tests.md) | One synthetic stream through the backtest, the mock and the live warmup path — the same history at the first tick, the venue read by period and commit, start invariance, the guard and the outcome table (#588) |
| [Execution Counters Tests](tests/framework/execution_counters_tests.md) | The executor's order counts over the run and over the running booking period, so a run's periods add up to its execution statistics |
| [Atomic File Utils Tests](tests/framework/atomic_file_utils_tests.md) | A file written atomically is old or new, never half; written durably, it also survives a crash of the machine |
| [Record Line Utils Tests](tests/framework/record_line_utils_tests.md) | A record of one JSON document per line loses only the line a write was cut off in, never the one after it |
| [Time Utils UTC Tests](tests/framework/time_utils_tests.md) | Every parsed or normalised datetime comes back in UTC — also on a machine whose own zone is not UTC |
| [Server Clock Tests](tests/framework/server_clock_tests.md) | A broker server's wall clock to UTC through the zone's own daylight saving rules — both seasons, the payroll and weekly-open anchors, the changed hours refused |
| [Market Calendar / Swap Rollover](tests/framework/market_calendar_tests.md) | Swap-rollover + DST calendar helpers + MarketClock awareness (#365) |
| [Diagnostics CSV Sink Tests](tests/framework/diagnostics_csv_sink_tests.md) | Strategy-owned diagnostics CSV channel + flush helper |
| [Bar Rendering Consistency](tests/framework/bar_rendering_tests.md) | BarRenderer vs VectorizedBarRenderer equivalence |
| [Tick Parquet Reader](tests/framework/tick_parquet_reader_tests.md) | Column normalization, volume chain integration |
| [Activity List Tests](tests/framework/activity_registry_tests.md) | The kernel lock, entering and leaving the list, a killed holder cleared, memory counted once, every long-running entry point |
| [API Endpoint Tests](tests/framework/api_endpoint_tests.md) | Health, brokers, symbols, coverage, bars, caller, token accounts — mocked, no parquet required |
| [Path-Based Loading](tests/framework/path_based_loading_tests.md) | Worker/logic path loading, introspection, CORE integrity |
| [Market Compatibility](tests/framework/market_compatibility_tests.md) | Worker activity metric declaration, pre-flight scenario rejection |
| [Algo Clock Convention](tests/framework/algo_clock_tests.md) | Wall-clock ban lint (decision logic/workers, CI plane) |
| [Algo Clock Validator](tests/framework/algo_clock_validator_tests.md) | Wall-clock ban, runtime startup validator — AST scan of loaded algos (CORE + user) + batch pre-flight |
| [Discovery Cache Validity](tests/framework/discovery_validity_tests.md) | The config-fingerprint comparison across all three cache families, and the single-open metadata reader behind it |
| [Cache Transparency Tests](tests/framework/cache_transparency_tests.md) | Nothing an algo sees depends on the portfolio's lazy marking — the observer probe with the cache on and off, a session read at its tick, the read-only algo masks and frozen bars (#653, #654) |
| [Behaviour Comparison Tests](tests/framework/behaviour_comparison_tests.md) | One fixed backtest on two code stands — the rule of what a run does not execute held to what shipped sets load, the clone that leaves its source untouched, the scratch home, whether each stand ran on its own code, which records are compared and why the rest are not, the records held value by value and judged, the checkpoint and when it stands in, and a neutral and a defective commit end to end (#641) |
| [Divergence Report Tests](tests/framework/divergence_report_tests.md) | A live session against a backtest of exactly its window — the backtest built from the session's record: the rendered profile with every block declared, the frozen broker document, the recorded warmup; the live side's segments, windows and trading days, each compared or excluded with every cause; the gate that refuses a backtest which does not compute what the session computed; the measures of each day's decision, each order, the account values and each day's change; the window's gaps; what the venue's own record confirms; the verdict and the command (#512) |
| [Venue History Tests](tests/framework/venue_history_tests.md) | What a venue itself records, read from Kraken: the public trade list and an account's ledger at the venue, against recorded answers; the seam that hands readers out by broker type (#512, #127) |
| [Composite Key Tests](tests/framework/composite_tests.md) | Which accounts may add up to one result — the composite definition and its floor, the key projected from the rendered configuration, what joins and what splits, the excluded member, the changed values, every value of every shipped document classified (#615) |
| [Rendered Configuration Tests](tests/framework/rendered_config_tests.md) | What a run records it ran with, held to what it actually ran with — every shipped scenario set's document against its subprocess configuration, the portable strategy key, the header naming it, a sweep combination's own, never fatal, one strategy section in both pipelines, which layer set each value |
| [Run Entry Census Tests](tests/framework/run_entry_census_tests.md) | Real runs held to what the run store declares a run directory may hold — both directions, the stream versions, the run index row (#621) |
| [Store Model Tests](tests/framework/store_tests.md) | Catalog completeness, the shared index base (atomic write, delete-and-rebuild, logic version), generic form-A retrieval, carry-over envelope |
| [Config Directory Tests](tests/framework/config_directory_tests.md) | Every file that can start a run, read without running it — unreadable files as rows, precedence, the per-file cache, run figures |
| [Fixture Catalog Tests](tests/framework/fixture_catalog_tests.md) | The runs a consumer pins — the catalog's completeness, the production record, and one real production carrying every asserted property |
| [Golden Samples Tests](tests/framework/golden_samples_tests.md) | Every aggregate frozen from a fixture production, rebuilt through today's code and compared field by field — the proof the aggregation refactor moves no number |
| [Documentation Article Tests](tests/framework/docs_articles_tests.md) | The committed glossary held to its articles, what the article loader refuses, the built entry, its links and its wrapping, looking a term up (#665) |
| [Documentation Consistency Tests](tests/framework/docs_consistency_tests.md) | Every link, heading, repository path, term reference and code target in the documentation held to what exists (#665) |
| [Static Analysis Tests](tests/framework/static_analysis_tests.md) | Undefined-name gate (pyflakes) + the measured ruff/vulture backlog tier |
