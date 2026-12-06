"""
The validation checks, declared once — what each `check` id a finding carries means to a reader.

A finding names the assertion that produced it by a stable id (`warmup_quality`), and that id is
what makes "which scenarios did warmup cost me" a filter instead of a text search. An id alone is
a label nobody outside this repository can read, so every check is declared here with a short
title and one sentence; `GET /api/v1/validation-checks` serves exactly this list.

Held by `tests/framework/batch_validations/test_validation_check_catalog.py`, in both directions:
every id the code emits is declared here, and every entry here is emitted somewhere — an entry for
a check that no longer exists would describe a finding nobody can receive.
"""

from typing import Dict, Tuple

from python.framework.types.validation_types import ValidationCheckInfo

VALIDATION_CHECKS: Tuple[ValidationCheckInfo, ...] = (
    # --- Configuration of a scenario ---------------------------------------------------------
    ValidationCheckInfo(
        'order_feature_refused', 'Order feature the venue does not hold',
        "The scenario's decision logic declares an order feature its venue's API does not hold, "
        'and its scenario set declares no exception for it.'),
    ValidationCheckInfo(
        'order_feature_undeclared', 'Order features not declared',
        "The scenario's decision logic does not say which order features it uses."),
    ValidationCheckInfo(
        'feature_beyond_venue_unneeded', 'Exception nothing needs',
        'The scenario set declares an order feature as beyond its venue that no scenario needs, '
        'or that the venue holds anyway.'),
    ValidationCheckInfo(
        'features_beyond_venue', 'Order features beyond the venue',
        "The run used order features its venue's API does not hold, as its scenario set declared."),
    ValidationCheckInfo(
        'scenario_name_missing', 'Scenario without a name',
        'A scenario in the set has no name.'),
    ValidationCheckInfo(
        'scenario_name_duplicate', 'Duplicate scenario name',
        'Two or more scenarios in the set share a name; every copy is refused.'),
    ValidationCheckInfo(
        'scenario_boundary', 'No end to the scenario',
        'The scenario sets neither an end date nor a tick limit, so nothing says where it stops.'),
    ValidationCheckInfo(
        'date_logic', 'Invalid date range',
        "The scenario's end date is not after its start date."),
    ValidationCheckInfo(
        'balances_missing', 'No balances configured',
        'The scenario configures no starting balances.'),
    ValidationCheckInfo(
        'balance_currency_mismatch', "No balance in the symbol's currencies",
        'None of the configured balances is in the base or the quote currency of the symbol.'),
    ValidationCheckInfo(
        'account_currency_invalid', 'Account currency not in the symbol',
        'The configured account currency is neither the base nor the quote currency of the '
        'symbol; settling in a third currency is not supported.'),
    ValidationCheckInfo(
        'account_currency_normalized', 'Account currency set to the quote',
        'At spot the account currency was changed to the quote currency, because spot settles '
        'in the quote currency and a base-currency profit would mix units.'),
    ValidationCheckInfo(
        'parameter_validation', 'Invalid parameter',
        'A decision logic or worker parameter is unknown, missing, or outside its declared range.'),
    ValidationCheckInfo(
        'requirements_aggregation', 'Data requirements could not be computed',
        'Working out which bars and how much warmup the workers need failed with an error.'),
    # --- The algorithm -----------------------------------------------------------------------
    ValidationCheckInfo(
        'worker_compat', 'Worker does not fit the market',
        "A worker needs an activity measure (such as traded volume) that the broker's market does "
        'not provide.'),
    ValidationCheckInfo(
        'worker_signal_subscription', 'Subscribed worker output does not exist',
        'The decision logic subscribes to a worker output that the worker does not produce.'),
    ValidationCheckInfo(
        'algo_state_snapshot', 'Algorithm state cannot be saved',
        'The decision logic keeps state across sessions, but its state cannot be written as JSON.'),
    ValidationCheckInfo(
        'algo_clock', 'Algorithm reads the system clock',
        "The decision logic or a worker reads the system clock instead of the run's own clock, "
        'which makes a backtest impossible to reproduce.'),
    ValidationCheckInfo(
        'algo_preflight_skipped', 'A check of the algorithm could not run',
        'A pre-flight that checks the decision logic or a worker could not find one of the files it '
        'names, so the check did not run; the run itself may still find and use the file.'),
    ValidationCheckInfo(
        'market_fit', 'Algorithm not recommended for this market',
        'The decision logic names the markets or instruments it is meant for, and this one is '
        'not among them.'),
    # --- The broker --------------------------------------------------------------------------
    ValidationCheckInfo(
        'broker_config_unavailable', 'Broker configuration unavailable',
        "The broker's configuration could not be fetched or loaded."),
    ValidationCheckInfo(
        'broker_config_document_unavailable', 'Recorded broker configuration unavailable',
        "A backtest of a session's window names the broker configuration the session froze at its "
        'start, and no configuration can be built from the document the loader read.'),
    ValidationCheckInfo(
        'broker_config_sources_differ', 'One broker configured from two sources',
        'One scenario set configures a broker from a recorded document and another scenario '
        'configures it differently; a run trades one configuration per broker.'),
    ValidationCheckInfo(
        'symbol_unknown', 'Symbol not in the broker configuration',
        'The broker configuration does not list the symbol.'),
    ValidationCheckInfo(
        'swap_mode_unsupported', 'Swap mode not modelled',
        'The symbol charges overnight swap in a way the simulation does not model.'),
    ValidationCheckInfo(
        'broker_spec_stale', 'Symbol specification fetched long ago',
        "The backtest read a symbol's minimums and steps from a cache entry older than its refresh "
        'interval; the venue may have changed them since.'),
    # --- The data a scenario reads -----------------------------------------------------------
    ValidationCheckInfo(
        'coverage_report_missing', 'No data coverage report',
        "No coverage report exists for the broker and symbol, so the scenario's window cannot be "
        'checked against the data.'),
    ValidationCheckInfo(
        'data_availability', 'Data does not cover the window',
        "The scenario's window starts before the first tick or ends after the last one."),
    ValidationCheckInfo(
        'start_date_in_gap', 'Start inside a data gap',
        'The scenario starts inside a gap in the tick data.'),
    ValidationCheckInfo(
        'tick_stretch_gap', 'Gap in the tick data',
        "The tick data has a gap inside the scenario's window that is longer than allowed."),
    ValidationCheckInfo(
        'warmup_quality', 'Not enough warmup bars',
        "A timeframe has fewer bars complete at the scenario's first tick than its indicators "
        'need to settle, because the archive holds no more; the scenario runs and says so.'),
    ValidationCheckInfo(
        'warmup_history_empty', 'No warmup bars',
        "A timeframe the workers read has not a single bar complete at the scenario's first "
        'tick, so its indicators would start from nothing; the scenario is refused.'),
    ValidationCheckInfo(
        'warmup_capacity', 'Warmup larger than the bar history',
        'A worker requires more bars than the renderer keeps per timeframe (bar_max_history), '
        'so its history would be cut short at the start; the scenario is refused.'),
    ValidationCheckInfo(
        'tick_data_missing', 'No tick data loaded',
        'No tick data could be loaded for the scenario.'),
    ValidationCheckInfo(
        'data_origin', 'Data origin not admitted',
        'The scenario read data files whose origin is not on the admitted list.'),
    ValidationCheckInfo(
        'signal_data_load', 'Signal data unavailable',
        'The signal data the scenario binds could not be loaded.'),
    ValidationCheckInfo(
        'tick_data_unusable', 'Tick data unusable',
        "The scenario's symbol reads a tick file whose prices no bar may be built from — a price "
        'that is not above zero, or a midpoint of a quote with a side at zero; every scenario of '
        'that symbol is refused, the others run.'),
    ValidationCheckInfo(
        'modelled_spread_unavailable', 'Spread of the ticks without a quote unavailable',
        'The scenario reads ticks that recorded no quote and models their spread, but the day '
        'estimates it is priced from could not be built; the scenario is refused rather than '
        'run without a spread.'),
    ValidationCheckInfo(
        'signal_availability', 'Signal data thin in the window',
        "The scenario's signal source has little or patchy data in its window; the scenario "
        'still runs.'),
    ValidationCheckInfo(
        'signal_stretch_gap', 'Gap in the signal data',
        "The signal data has a gap inside the scenario's window."),
    ValidationCheckInfo(
        'stale_data_stress_source', 'Stress test names a source the scenario lacks',
        'A planned data outage names a data source the scenario does not read.'),
    ValidationCheckInfo(
        'scenario_execution', 'Refused before it ran',
        'The scenario was refused right before it would have started, for the reason stated.'),
    # --- Advisories on the run as a whole ----------------------------------------------------
    ValidationCheckInfo(
        'debug_mode', 'Debug mode',
        'The run executed serially under a debugger, so its timings are not representative.'),
    ValidationCheckInfo(
        'stress_test', 'Stress test active',
        'At least one unit ran with a stress test that injects errors and rejections on purpose.'),
    ValidationCheckInfo(
        'uncommitted_code', 'Real orders from uncommitted code',
        'A session trading real orders was started with --allow-dirty from code that is not '
        'exactly one commit.'),
    ValidationCheckInfo(
        'composite_change_accepted', 'Open positions continued under a changed configuration',
        'A start declared --accept-composite-change and continued what the venue still held '
        'under another composite than the one that opened it.'),
    ValidationCheckInfo(
        'book_closed_externally', 'Position notes booked as closed outside the bot',
        'A start declared --book-closed-externally and booked spot position notes whose holding the '
        'account no longer held, at their entry price, without a measured exit.'),
    ValidationCheckInfo(
        'twin_pairing_different', 'The named backtest tested another strategy',
        'The scenario set the profile names as the backtest that tested it runs another strategy '
        'part of the composite key than the session; every differing setting is named.'),
    ValidationCheckInfo(
        'twin_pairing_not_checked', 'The named backtest could not be compared',
        'The profile names a backtest, and the start could not hold its strategy against it — the '
        'file is missing, a sweep, beyond its venue, run on another market model or only under '
        'stress, or the session itself runs under a stress test.'),
    ValidationCheckInfo(
        'twin_pairing_not_declared', 'No backtest named',
        'A profile whose run purpose is regular — a dry run included — names no backtest that '
        'tested its strategy, so nothing ties the session to one.'),
    ValidationCheckInfo(
        'carried_configuration_not_compared', 'Configuration not compared with the carry-over',
        'The session took over what the venue still held without being able to compare its '
        'configuration with the one that opened it.'),
    ValidationCheckInfo(
        'carried_readings_not_continued', 'Drawdown and risk baseline started fresh',
        'The session did not continue the drawdown curve and the risk baseline its carry-over '
        'held: a rehearsal wrote them and the session placed real orders, or the other way round, '
        'or the carry-over does not say which.'),
    ValidationCheckInfo(
        'unversioned_code', 'Code not under version control',
        'A component was loaded from a directory that git does not track or cannot read, so the '
        'run cannot name the code it ran.'),
    ValidationCheckInfo(
        'data_version_unknown', 'Data format version unknown',
        'Some data files the run read carry no format version in the tick index.'),
    ValidationCheckInfo(
        'data_origin_unstamped', 'Data origin not stamped',
        'Some data files the run read carry no origin stamped by their producer, so they are '
        'usable but cannot enter a parity comparison.'),
    ValidationCheckInfo(
        'data_origin_external', 'External data read',
        "Some data files the run read, or the bars a warmup history started from, are a "
        "venue's published history rather than our own collection; such ticks are never "
        'admissible for a parity comparison.'),
    ValidationCheckInfo(
        'shutdown_waits_beyond_kill', 'Waits of a stop longer than the supervisor allows',
        "A session's stop can spend more on its waits, on the orders on their way and on its "
        'records than the time the session declares its supervisor gives it; the end of the stop '
        'would be lost to the kill.'),
    ValidationCheckInfo(
        'shutdown_kill_undeclared', 'Unattended session declares no supervisor kill',
        'A live session runs unattended without declaring when its supervisor kills it after a '
        'stop signal, so its stop has no budget to keep the session records out of the kill.'),
    ValidationCheckInfo(
        'shutdown_order_wait_below_poll', 'Wait for orders shorter than two status reads',
        "The time a session's stop waits for the orders on their way is below the broker's poll "
        "interval plus a second, so it can end before an order's second status read."),
    # --- What the data LACKS (#561) — one per DataDeficiency, worded from its declaration ------
    ValidationCheckInfo(
        'data_no_quote', 'Ticks without a quote',
        'Some tick files the run read carry no quote (bid equals ask as recorded), so no spread '
        'was measured on them; what a backtest charged there instead is the modelled spread.'),
    ValidationCheckInfo(
        'data_modelled_spread', 'Modelled spread on ticks without a quote',
        'A backtest gave its ticks without a quote the quote the spread estimated for the '
        'previous day implies, so its fills, marks and stops crossed a modelled spread there; '
        'the count says how many such ticks were given one and at what median, factor and '
        'estimator version.'),
    ValidationCheckInfo(
        'data_no_arrival_time', 'Ticks without an arrival time',
        'Some tick files the run read record no receive time, so tick timing falls back to the '
        'event time.'),
    ValidationCheckInfo(
        'data_arrival_time_reconstructed', 'Arrival time reconstructed',
        'Some tick files the run read carry an arrival time that was reconstructed after the '
        'fact rather than recorded on arrival.'),
    ValidationCheckInfo(
        'data_arrival_time_offset', 'Arrival time offset',
        'Some tick files the run read carry an arrival time whose clock was off from the event '
        'time by more than a delivery takes, so the backtest orders them by the event time.'),
    ValidationCheckInfo(
        'data_missing_trades', 'Trades missing from the data',
        "Some tick files the run read miss more of the venue's trades than reconnect noise "
        'explains.'),
    ValidationCheckInfo(
        'data_synthetic', 'Synthetic signal data',
        'Some signal data the run read is generated rather than a market record.'),
    ValidationCheckInfo(
        'multi_currency', 'Several account currencies',
        'The run mixes account currencies; profit and loss is shown per currency and never added '
        'across them.'),
    ValidationCheckInfo(
        'order_event_stream_incomplete', 'Order-event stream lacks submissions',
        'The order-event stream holds fewer submissions than the executor counted — a record was '
        'lost, most likely to a failed write — so the counters derived from it are too low.'),
    ValidationCheckInfo(
        'usable_funds_negative', 'Funds below zero after own orders',
        "A unit's funds in a currency fall below zero once its own unfilled orders are counted — "
        'the balance moved past a claim the bot still holds, so the order cannot be filled in '
        'full from what the account holds.'),
    ValidationCheckInfo(
        'time_divergence', 'Scenarios far apart in time',
        'The scenarios of one currency span many days, so their combined profit and loss is a '
        'statistic, not a portfolio.'),
    # --- Performance and tick processing -----------------------------------------------------
    ValidationCheckInfo(
        'budget', 'Processing slower than the ticks arrive',
        'In some scenarios a tick takes longer to process, on average, than the shortest gaps '
        'between ticks; a tick processing budget would simulate the ticks a live run would skip.'),
    ValidationCheckInfo(
        'budget_granularity', 'Budget below data resolution',
        'The tick processing budget is below one millisecond, which the data cannot resolve, so '
        'it has no effect.'),
    ValidationCheckInfo(
        'budget_too_high', 'Budget skips ticks needlessly',
        'The tick processing budget is more than twice the usual processing time, so ticks are '
        'skipped that a live run would have processed.'),
    ValidationCheckInfo(
        'clipping', 'Ticks arrived while the last was processing',
        'More ticks than the configured share arrived while the previous one was still being '
        'processed, so those decisions ran on data that was already old.'),
    ValidationCheckInfo(
        'coordination_overhead', 'High coordination overhead',
        'Coordinating the workers and the decision logic costs more than half of their own '
        'computation in some scenarios.'),
    ValidationCheckInfo(
        'bottleneck', 'Infrastructure dominates the cost',
        'An operation outside the trading logic is the largest cost in many scenarios.'),
    ValidationCheckInfo(
        'parallel_penalty', 'Parallel workers cost time',
        'Running the workers in parallel was slower than running them one after another.'),
    # --- Robustness --------------------------------------------------------------------------
    ValidationCheckInfo(
        'robustness_param_drift', 'Parameters differ across windows',
        'The strategy parameters are not the same in every window, so comparing in-sample with '
        'out-of-sample is not a fair test.'),
    ValidationCheckInfo(
        'robustness_low_windows', 'Too few windows',
        'The robustness figures rest on fewer windows than the configured minimum.'),
    ValidationCheckInfo(
        'robustness_metric_unmeasured', 'Expectancy not measured in some windows',
        'Some windows have no trade with an R, so the metric has no value there and no verdict is '
        'given. A logic keeping its own exits has none; use another metric.'),
    ValidationCheckInfo(
        'robustness_low_trust', 'Block splitting distorts the windows',
        'Splitting the data into blocks distorted the windows beyond the trust limit, so no '
        'verdict is given.'),
    ValidationCheckInfo(
        'robustness_insufficient_buckets', 'Too few in- or out-of-sample windows',
        'The in-sample or the out-of-sample group has fewer windows than the minimum, so no '
        'verdict is given.'),
    ValidationCheckInfo(
        'robustness_overfit', 'Overfit',
        'Out-of-sample results fall sharply below in-sample results: the strategy is likely fitted '
        'to the in-sample windows.'),
    # --- The divergence gate: may a backtest be compared with a live session ----------------
    ValidationCheckInfo(
        'divergence_gate_code_unknown', 'Code of a run unknown',
        'Which code the session or the backtest ran cannot be read, so their code paths cannot '
        'be held against each other.'),
    ValidationCheckInfo(
        'divergence_gate_uncommitted', 'Run on uncommitted code',
        'The session or the backtest ran a framework that is not exactly one commit, so nobody '
        'can say which code ran.'),
    ValidationCheckInfo(
        'divergence_gate_sessions_disagree', 'Sessions ran different code',
        'The sessions of the compared window ran different releases or commits, where one '
        'backtest can reproduce only one.'),
    ValidationCheckInfo(
        'divergence_gate_commit_unreadable', 'Commit not in this repository',
        'The framework commit a run names is not in this repository, so its code path cannot be '
        'read.'),
    ValidationCheckInfo(
        'divergence_gate_code_path', "File of the backtest's path changed",
        "A file the backtest's code path reaches differs from the session's release in more than "
        'its docstrings, and the release does not declare that change.'),
    ValidationCheckInfo(
        'divergence_gate_interpreter', 'Pinned under another interpreter',
        "The release's declarations pin each changed file's syntax tree as one Python version "
        'parses it, and the report runs under another, so the code path is not judged.'),
    ValidationCheckInfo(
        'divergence_gate_strategy', 'Strategy code differs',
        'A decision logic or worker, or a repository it was loaded from, is different code in the '
        'session and in the backtest.'),
    ValidationCheckInfo(
        'divergence_gate_strategy_config', 'Strategy configuration differs',
        'The resolved strategy configuration holds a different value in the session and in the '
        'backtest.'),
    ValidationCheckInfo(
        'divergence_gate_broker_config', 'Broker configuration differs',
        'The session and the backtest did not trade under the same broker configuration — compared '
        'by what it trades with, its fetch and export stamps left out; documents that differ only '
        'in those stamps are named as advice and refuse nothing.'),
    ValidationCheckInfo(
        'divergence_gate_window', 'Window not read as measured',
        "A backtest scenario did not read the compared window from its start to its end, or ran "
        'to a tick limit instead.'),
    ValidationCheckInfo(
        'divergence_gate_feature_beyond_venue', 'Backtest allowed more than the venue',
        'The backtest allowed order features the venue does not hold, which the session could not '
        'have used.'),
    ValidationCheckInfo(
        'divergence_gate_frames_missing', 'Backtest recorded no state frames',
        'A backtest scenario recorded no state frames, so its decisions and positions cannot be '
        "held against the session's."),
    # --- Dated declarations the installation holds -------------------------------------------
    ValidationCheckInfo(
        'certificate_expired', 'Release certificate expired',
        'The newest certificate of a release gate is past its validity date, so the gate has to '
        'be run again before a release.'),
    ValidationCheckInfo(
        'fee_structure_frozen_long', 'Fee structure frozen long ago',
        "A broker's declared fee rates were frozen more than ninety days ago; the venue may "
        'charge this account differently by now.'),
)

# Each check by its id.
VALIDATION_CHECKS_BY_ID: Dict[str, ValidationCheckInfo] = {
    info.check: info for info in VALIDATION_CHECKS}
