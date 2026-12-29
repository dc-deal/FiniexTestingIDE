# AutoTrader Integration Tests

## Purpose

End-to-end validation of AutoTrader mock sessions and unit testing of AutoTrader components.

## Both account models

The event loop is one for both account models, and the money paths branch inside it, so a margin
defect hides behind a green spot suite. Where a whole session runs on a margin account:

| Test | Profile | What runs at margin |
|---|---|---|
| `test_partial_close_live_pipeline.py` | `partial_close_lifecycle.json` (MT5 USDJPY) | warmup, a worker, partial closes, entry and exit trades, the event stream |
| `test_event_channel_live_pipeline.py` | `event_channel_lifecycle.json` (MT5 USDJPY) | the decision event channel end to end |
| `session_end/test_stop_waits_for_orders.py` | `session_stop_awaited_order_margin.json` (MT5 USDJPY) | a stop that waits for its order |
| `safety/test_margin_safety_integration.py` | `margin_safety_test.json` (MT5 EURUSD) | the safety breaker on margin equity |

The live executor suite builds its portfolio at margin unless a test asks for spot
(`MockOrderExecution(spot_mode=True)`), and the money paths that differ are run in both
(`[margin, spot]` in [live_executor_tests.md](live_executor_tests.md)). A margin session's whole
report is also frozen as a golden sample (the fixture catalog's `mock_session_margin`).

## Test Files

### test_autotrader_mock_session.py

Full pipeline integration: runs a complete session with deterministic parquet replay data and asserts on the `AutoTraderResult`. Plus profile-loader parse guards (no session run).

| Test | What it validates |
|------|-------------------|
| `test_full_mock_session` | Normal shutdown + **exit code 0**, tick count (63412), 0 warnings/errors, trades produced, stats collected. Clipping is not asserted: a replay is never behind and never coalesces, so it never clips (#461) — the monitor's rule is tested in `test_live_clipping_monitor.py` |
| `test_log_files_created` | Log directory structure: global, summary, session_logs/, events.csv |
| `test_broker_report_written` | Broker report persisted (unified model) + rendered in the summary |
| `test_safety_report_written` | The safety record reaches disk and names its baseline (#356 Phase C) — the end-to-end the unit tests cannot show: a chain of proven links is not a proven chain. Also pins that an unarmed limit reports `null`, not `0.0` |
| `test_tick_source_fields_fully_parsed` | Every `tick_source` profile key reaches the config (no silently dropped keys, incl. the #436 freeze-lever fields) |
| `test_staleness_contract_fields_parsed` | #436 knobs: `execution.market_data_stale_after_s` + `order_guard.block_stale_market_data` — per-profile override AND app_config JIC defaults |

`TestSessionExitCode` covers the outcome→exit-code projection the CLI calls
(`AutoTraderResult.get_outcome()` / `get_exit_code()`, #372): a framework emergency → 2, a normal
shutdown → 0, an **operator** Ctrl+C → 0, a #348 safety escalation *without* an `emergency_reason`
→ still 2, and a normal session that logged errors → 3. The last one closes the asymmetry with the
simulation, which already graded logged errors, and
replaces the pinned assertion that used to hold the old behaviour in place.

The two that carry the most weight are the operator/safety pair: both arrive as
`shutdown_mode='emergency'` with no reason attached, so only `operator_interrupted` separates a
deliberate stop from a safety-triggered one. Reading it off a missing reason would let the safety
layer fire and still report success.

`TestTheSessionBooks` is the end-to-end proof the unit tests cannot give (#537). Every piece of
the booking path is pinned elsewhere — the derivation, the ledger row, the table — and a chain of
proven links is still not a proven chain: the loop collects, the result carries, the coordinator
writes, and any one of those could be missing without a unit test noticing. This profile's replay
crosses midnight UTC, so the session must produce MORE than its closing seal — the anchor one is
the half that only fires if the boundary check is wired into the loop at all. It also pins the
control total (the periods partition the session's trades), that the numbering continues across
restarts without a hole, and — since #539 — that the table reaches DISK as `io/booking_periods.json`
carrying its reconciliation, not only the console.

`TestTheSessionRecordsWhatItRan` is the same kind of proof for #547: a real session started, and
both documents it froze resolve from what the run left behind. The header's `rendered_config_id`
names a document the store holds, that hashes back to its id and equals a fresh rendering of the
profile; the broker section's `broker_config_id` names a frozen broker configuration carrying the
very `config_hash` the section reports; and `autotrader_session.log` names it too — the one record
a session killed before its report still keeps. The header's `composite_definition_id` names the
frozen composite definition, equal to the definition the session read, beside the fingerprint of
its session section and the key version (#615); `twin_pairing` records that the test profile
names no backtest (#628); the header's `rendered_config_layers_id` names the frozen layer map
of its rendered profile, describing the same `rendered_config_id`, and the two are served together
with the absolute path of the named backtest reduced to its name (#674); and the session log shows,
at the start, what the profile sets over the app defaults and what it repeats (#674).

`TestTheVenuesHalfOfTheStream` proves the broker-truth reads of #362 are wired into a real session:
the stream's venue lines are exactly `session_start` and `session_end` (a mock session runs no
reconciler), the first precedes every order event and the last follows them, and no part went
unread. The session's `venue_account.json` is derived from exactly those two lines — its start and
end reads name their `seq`, the end read's balances are the line's — and the session's result
carries the lines it read back.

### test_deployment_continuity.py

The only end-to-end run of the deployment mechanism (#497). Four sessions through ONE carry-over
directory, in sequence: mint → inherit → `--one-off` → `--new-deployment`. Everything else in the
project pins a piece of this — the loader, the resolver, the history reader — and none of them
prove the identity actually TRAVELS out of one session's carry-over, through a process that has
ended, into the next session's ledger row.

| Test | What it validates |
|------|-------------------|
| `test_the_first_session_mints_one` | A profile declaring `deployment.continuous: true` with nothing to inherit names itself |
| `test_the_second_session_inherits_it` | The carry-over reached the successor |
| `test_every_session_is_a_declared_run` | Each of the four run directories holds only what the run store declares (#621) |
| `test_both_ledger_rows_name_it` | It reached the RECORD, not only the running process |
| `test_the_rows_read_back_as_one_history` | `build_deployment_histories` groups them, in order, with the gap |
| `test_the_two_fingerprints_hold_across_a_restart` | Nothing changed, so `param_hash` and `profile_hash` must not move — a fingerprint that drifts would mark every restart |
| `test_the_probe_records_no_deployment` | `--one-off` writes `''` and joins no history |
| `test_the_probe_does_not_become_the_deployment` | It stays out of the history without destroying it |
| `test_one_off_is_refused_once_the_deployment_exists` | Past the deployment's first start the flag is refused, with the ways out named |
| `test_new_deployment_begins_a_second_history` | Two deployments over the same three rows |
| `test_the_document_carries_the_identity_but_no_venue_claim` | A dry run hands on the identity and no venue claim: the limit of the mechanism, pinned rather than discovered at a venue |
| `test_the_drawdown_periods_belong_to_the_curve_the_successor_continued` | #529 — both sessions' rows carry the deepest drawdown periods their seals read, and the successor's curve keeps its predecessor's start, so its five cover both sessions |
| `test_an_ordinary_restart_continues_them` · `test_a_new_deployment_starts_them_fresh` | #626 — the drawdown curve and the risk baseline follow the deployment: `second` continues `first`'s, and `--new-deployment` begins its own curve (`restarts` 0) instead of inheriting the first deployment's; the document stamps them as a rehearsal's |
| `TestTheRowsNameTheCode` | #559 — through real sessions: a session of the deployment records the commit history on its row, the one-off outside it pays for none, and two sessions on one tree name one stand |

**No arming, no patching.** These are ordinary mock sessions, which is possible because the
carry-over's write gate is split by what each field CLAIMS: a session whose `dry_run` resolves
true writes the deployment
identity and the risk records, never the session key or the open position book. Before that
split the test had to resolve the session as armed, because `_is_dry_run` answers `True` for a
mock adapter before it looks at anything else — so the chain is now exactly what an operator can
run by hand.

**Data Dependency:** `configs/autotrader_profiles/mock/deployment_continuity_test.json`
— the one MOCK profile declaring `deployment.continuous: true`. The carry-over goes to the
test's own directory; the ledger is redirected for the whole suite by `tests/conftest.py`.

**Runtime:** ~65 seconds — five sessions, chained in one module-scoped fixture because the
properties are four questions about one sequence rather than four sequences.

**Data Dependency:** Uses `configs/autotrader_profiles/mock/mock_session_test.json`, replaying
2026-01-25 02:19:46 → 2026-01-26 02:14:00 from the BTCUSD parquet files
`BTCUSD_20260124_141946.parquet` and `BTCUSD_20260125_141348.parquet`. The window starts twelve
hours into the archive so that its warmup bars exist, exactly as a backtest of it needs them.

**Runtime:** ~6 seconds total (session shared across both tests via `scope='module'`).

### test_autotrader_sentiment_feed.py

End-to-end validation of the `scenario_settings.data_sentiment_type` mock feed (#438): index
resolution through the shared `MountPreparer`, provider injection into SIGNAL workers, decision
fusion in a mock session, and a deterministic signal outage via `stale_data_stress`.

| Class | Tests | What it validates |
|-------|-------|-------------------|
| `TestSentimentMockSession` | 3 | Full session with index-resolved feed: normal shutdown, tick count (20000), clean pot; SIGNAL worker recomputed on snapshot crossings; portfolio report carries `data_sentiment_type` |
| `TestSentimentOutageSession` | 3 | Deterministic signal outage (`stale_data_stress` carve of the sentiment series): the worker computes while fresh then goes `is_stale`, graceful degradation, no errors; the #434 `on_signal_stale` reaction surfaces exactly once in the warning pot |
| `TestScenarioSettingsValidation` | 1 | Structural guard: a typo in `scenario_settings` hard-fails at load (Pydantic `extra='forbid'`) |

**Data Dependency:** `sentiment_mock_test.json` / `sentiment_outage_test.json` with BTCUSD tick
parquets (2026-04-27 / 2026-05-04) and the imported `crypto_sentiment` signal archive
(`data/processed/signals/crypto_sentiment/`).

**Runtime:** ~16 seconds total (both sessions shared via `scope='module'`).

### test_market_data_outage.py

The #436 combined outage session (`market_data_outage_test.json`): the mock feeder freezes
mid-replay (`freeze_after_ticks: 1500`, `freeze_duration_s: 2.0`, threshold 1 s) while the
aged sentiment archive keeps the SIGNAL side stale — "runs fine → silence → notified →
recovered", both staleness contracts in ONE fast session driven by the
`CORE/test_probes/outage_probe` decision logic.

| Test | What it validates |
|------|-------------------|
| `test_session_completes_normally` | Normal shutdown, 3000 ticks, empty error pot despite the outage |
| `test_stale_episode_reaches_the_pot_with_span` | Exactly one flip warning + one recovery line with the from–to span (the v0 stale protocol) |
| `test_the_pause_keeps_the_session_on_the_replay_s_day` | The freeze is a pause in real time inside a replay of 2026-04-27 (#616): the session seals exactly one booking period, its end, and it opens and closes on the replay's day — before the replay's own time, an idle pass read the wall clock and the session sealed a period for every day up to the day it ran |
| `test_decision_hook_fired_once` | `on_market_data_stale` edge-dispatched exactly once per episode |
| `test_guard_blocked_the_stale_entry` | The probe's deliberate ghost-pass entry was refused by the guard (`STALE_MARKET_DATA` floor) and counted as a denial — nothing was sent |
| `test_signal_side_fired_too` | `on_signal_stale` fired once (aged archive) — both contracts in one session |

**Runtime:** ~10 seconds (one shared session; includes the 2 s deliberate freeze).

### test_external_history_replay.py

A mock session over a venue's published history (`external_history_replay_test.json`, ETHUSD on
2025-06-02, before our own collection began) reports what it read as a backtest does (#647). External
data is not admitted by default, so the test admits it for its own run, as an operator widens
`admitted_origin_classes`; a plain run of the profile is refused at that gate. Where the archive holds
no external ETHUSD history for that day — a published dataset never carries it — the test is
skipped, not failed.

| Test | What it validates |
|------|-------------------|
| `test_external_data_is_reported_with_the_warmup_into_it` | `data_origin_external` names the venue's published history and the warmup that reached into it |
| `test_what_the_files_lack_is_reported` | the deficiency finding for the missing quote (`data_no_quote`) |

**Runtime:** ~7 seconds (one shared session).

### test_tick_outage_stress.py

The #444 drill (`tick_outage_stress_test.json`): a PLANNED stale window on the tick source,
driven on the AutoTrader loop by the same `StaleDataStressDriver` the simulation uses. Until #444
such a window was expressible on an AutoTrader profile and driven by nobody — the only
market-data drill the AutoTrader loop could rehearse was the transport-real freeze.

The difference from the session above is the whole point: there the feed goes SILENT, here it
keeps DELIVERING and only its status is flagged. Its own profile rather than a second window
on `market_data_outage_test`, because that session already produces a wall-clock episode and a
second one in the same counts cannot be told from it — here `market_data_stale_after_s` is set
so high that the wall clock cannot speak at all.

| Test | What it validates |
|------|-------------------|
| `test_session_completes_normally` | Normal shutdown, 3000 ticks, empty error pot |
| `test_the_window_flipped_the_status_and_recovered` | Both edges once each — a window, not a permanent state |
| `test_the_mandatory_hook_fired` | `on_market_data_stale` is rehearsable deterministically on the AutoTrader loop |
| `test_the_guard_blocked_an_entry_inside_the_window` | The `STALE_MARKET_DATA` floor holds on the AutoTrader path |
| `test_the_ticks_kept_flowing_while_the_status_was_stale` | The contract, in one number: ticks are COUNTED as stale, not absent (a carve would show zero) |
| `test_the_episode_is_recorded_as_injected` | Origin `STRESS_INJECTED` + the window label — a drill must never read as a venue fault |
| `test_the_stress_config_reaches_the_session_validation_channel` | The Tier-1 advisory names the planned window |

**Runtime:** ~20 seconds (one shared session).

### test_autotrader_trade_lifecycle.py

Trade lifecycle validation in a mock session. Uses `mock_session_test.json` (simple_consensus, parquet replay), so every fill carries the replayed quote.

One session is shared across all test classes (`scope='module'`) to avoid running 63412 ticks multiple times.

| Class | Tests | What it validates |
|-------|-------|-------------------|
| `TestNormalCycle` | 6 | Normal shutdown, trades produced, orders recorded, no errors, valid entry/exit prices, valid directions |
| `TestClosePaths` | 3 | All close_reason values are valid enum members, no orphaned positions, finite P&L |
| `TestPortfolioIntegrity` | 4 | Portfolio stats present, trade count matches history, W+L = total, balance changed after trades |
| `TestSessionEndWithOpenPosition` | 3 | No exit is fabricated; an open position is reported and valued; the policy the session ran under is recorded (#492) |
| `TestLogFiles` | 1 | All log files and directories created |

**Data Dependency:** Uses `configs/autotrader_profiles/mock/trade_lifecycle_test.json` — same BTCUSD parquet, `max_ticks: 3000`, display off.

**Runtime:** ~6 seconds total (session shared across 14 tests via `scope='module'`, LogFiles test runs own session).

### test_autotrader_trade_scenarios.py

Targeted scenario tests for specific AutoTrader pipeline behaviors: a logic's own exits at a stop and a target, duplicate signal suppression, and resilience under minimal warmup data.

Each class runs an independent session from its own profile. Sessions are module-scoped.

> **Architectural note:** A session holds no level since #625, because Kraken's API holds none for
> a position. The probe keeps the two levels as its own (`exit_mode: own`, `OwnExitLevels`), so the
> stop and the target act through the probe's own `close_position`, and the trade names the level
> that fired (`exit_level`) while carrying no `stop_loss` of its own. The tests assert that the
> level ACTED, not that it was stored.
>
> Two properties of the AutoTrader close shape what they may assert. The exit goes through the
> asynchronous `close_position()`, so it lands at the broker's next price and **never at the level**
> — one of the tests pins exactly that. And the number of exits is not a fixed 1: a close still in
> flight at session end is recorded as an anomaly and cleared rather than filled (`clear_pending`),
> and a partially filled close leaves lots that trigger again. The tests therefore assert the
> OUTCOME — something closed for the right reason and nothing is left open — not a count. See
> [session_end_policy.md](../../architecture/session_end_policy.md).

| Class | Tests | What it validates |
|-------|-------|-------------------|
| `TestStopLossConfiguration` | 4 | The stop ACTED: an exit carries `SL_TRIGGERED` and nothing is left open; the exit price is a real fill at or below the 88964.0 level, never the level itself, and the trade names that level as `exit_level` with no `stop_loss` of its own; the close counts in `sl_tp_triggered`; no session errors |
| `TestTakeProfitConfiguration` | 3 | The target ACTED: an exit carries `TP_TRIGGERED` and nothing is left open; the exit price is a real fill at or above the 88865.0 level, named as `exit_level`; no session errors |
| `TestDuplicateSignalGuard` | 3 | Exactly 1 position opened despite 490 repeated BUY signals (hold_ticks=5000 > max_ticks=500); the session end fabricates no exit; no errors |
| `TestMinimalWarmup` | 2 | A warmup the bar history cannot hold is REFUSED at startup: bar_max_history=30 against the RSI's 71 M5 bars ends the session before its first tick, naming `M5: 30/71` and the setting |

**Data Dependency:** All four profiles use BTCUSD parquet `BTCUSD_20260124_141946.parquet`, from
windows that start twelve (the take profit: fourteen) hours into the archive so their warmup bars
exist. The stop and target levels were measured on those windows. Profiles: `sl_triggered_test.json`, `tp_triggered_test.json`, `duplicate_signal_guard_test.json`, `minimal_warmup_test.json`.

**Runtime:** ~6 seconds total across all 4 sessions.

### test_partial_close_live_pipeline.py

Runs the `partial_close_lifecycle.json` profile (scripted `MultiPositionProbe` + mock adapter)
end-to-end and verifies the multi-fill visibility paradigm (#330) on the AutoTrader side. Mirrors
what the sim partial_close suite validates for the sim path.

| Class | Tests | What it validates |
|-------|-------|-------------------|
| `TestSessionCompletes` | 3 | Normal shutdown, no errors, 4 expected TradeRecords (3 partials of pos_usdjpy_1 + 1 full of pos_usdjpy_2) |
| `TestEntryTradesSharedAcrossPartials` | 4 | All 3 partial-close records share the same `entry_trades[0].trade_id`; entry-trade volume reflects the original open (0.03), not the per-record close share (0.01); exit trade_ids are distinct per record; close_type split is 2 PARTIAL + 1 FULL (remainder) |
| `TestSinglePositionIsolation` | 2 | pos_usdjpy_2 is a single FULL record; its entry trade_id does NOT appear in the pos_usdjpy_1 chain (no false-shared contamination) |
| `TestEventStreamCsv` | 6 | events.csv exists; header matches `EVENT_FIELDS`; 2 ORDER_SUBMIT (one per open) + 4 CLOSE_SUBMIT (one per close) + 2 POSITION_OPEN + 4 POSITION_CLOSE; FILL count matches sum of entry_trades + exit_trades across all TradeRecords |

**Data Dependency:** `configs/autotrader_profiles/mock/partial_close_lifecycle.json` — USDJPY+mt5+mock, parquet `data/processed/mt5/ticks/USDJPY/USDJPY_20250917_205834.parquet`, max_ticks 12000, display off.

**Runtime:** ~2 seconds (single session via `scope='module'`).

### test_live_clipping_monitor.py

Unit tests for `LiveClippingMonitor` — no external dependencies, no tick data, no time dependency (mocked where needed).

| Class | Tests | What it validates |
|-------|-------|-------------------|
| `TestClipping` | 4 | Clipping since #461: the ticks of a slice the algo did not compute on — a backlog's ticks behind the newest — counted as ticks against ticks; a frame's ticks arriving together, and a late tick the algo still computed on, are not clipped |
| `TestCounterAccuracy` | 5 | Mixed sequences, max/avg tracking — the processing time is a pass's, however many ticks it held — the processing times reaching the display, and the window behind the display's percentiles keeping only the most recent ticks while the session totals still count every one |
| `TestQueueDepthTracking` | 2 | Max queue depth updates, zero depth |
| `TestPeriodicReports` | 5 | Interval timing, report generation with ticks and passes, counter reset, zero-tick intervals, session totals persistence |
| `TestSessionSummaryEdgeCases` | 4 | Empty session, a backlog with all but its newest tick clipped, 0% clipping, single tick |

**Runtime:** <0.5 seconds.

### test_answer_wakes_the_loop.py

A venue's answer wakes the loop on arrival instead of waiting for the next tick or heartbeat
(#461). A session's outcome is the same either way, so no outcome check can see a lost wake, and
an unthrottled replay is taken whole before any answer arrives. The test therefore throttles
`tp_triggered_test.json` (50 ms a tick, 40 ticks) and times the probe's answer from its put in the
request processor's inbox to its take.

| Test | What it validates |
|------|-------------------|
| `test_a_venue_answer_wakes_the_loop_between_ticks` | The answer reached the execution lane and waited less than half a tick gap. A listener that is never connected fails the first check, a wake that is never sent fails the second: the answer then waits one full gap for the next tick |

**Runtime:** about 7 seconds.

### test_sim_at_parity.py

A mock session prepares its data through the same shared mount a backtest uses. These tests hold
it to that: the same ticks, the same signal sources and the same warmup bars for the same window,
so no second preparation path can grow back beside the shared one.

| Test | What it validates |
|------|-------------------|
| `test_mock_session_prepares_exactly_the_backtests_data` | Ticks, signal sources AND warmup bars equal those of a backtest over the same window |
| `test_mock_session_warms_up_on_bars_complete_at_its_first_tick` | The warmup was selected for the first tick replayed, and every bar's PERIOD has ended by then — judged by its end, not its opening stamp, which let through a bar ending 219 s after the start |
| `test_mock_session_records_the_price_basis_of_its_warmup_bars` | The consumption record carries the price basis of the bar files the warmup read, measured like a backtest's |

**Data Dependency:** `configs/autotrader_profiles/mock/sentiment_mock_test.json` — BTCUSD, the
`crypto_sentiment_mock` signal source, and an RSI on M5 that needs warmup bars.

**Runtime:** ~30 seconds (the mock session's mount is prepared once per module, the backtest's once).

### test_field_study_capture.py

Runs the mock field study (`configs/autotrader_profiles/mock/field_study_mock.json`) end to end and
reads its capture: the order and venue lines are the session's own order-event stream, copied in
while it is written (#566). The phases' outcomes are deliberately NOT asserted — the mock venue fills
on the first status read, paced on the machine's clock while the ticks replay at full speed, so a
phase passes or times out by processing speed (#494). Measured 2026-10-07: the same profile ended
with different phases timed out from run to run, before #566 as after it. Which phase a late fill
belongs to is held deterministically by the projection's unit tests.

| Test | What it validates |
|------|-------------------|
| `test_its_run_directory_holds_only_declared_files` | The run directory holds only what the run store declares, its capture among them — the run entry census counts on this run for the field study's capture (#621) |
| `test_it_is_the_projected_schema` | The header is schema 2.0 and carries no `release_target` |
| `test_the_header_records_where_the_venue_reports_a_fill_s_fee` | The header's `fee_report` is the mock venue's declaration, `status_answer` — as Kraken's — and `venue_fee_expected` is true: the mock session reads its venue's account |
| `test_a_fill_names_the_phase_that_submitted_its_order` | The first order's fill is filed under the first phase |
| `test_the_session_ended_cleanly` | Normal shutdown and no ERROR — a failure inside the projection would show here, since the run itself survives it |
| `test_every_execution_of_the_stream_is_one_fill_line` | Every `filled` / `partially_filled` event of `io/order_events.jsonl` is exactly one fill line, joined by `extra.stream_seq`, with its lots, fee, fee source and action — a close included, however many the run's timing let fill |
| `test_the_rejection_battery_writes_its_refusals` | The lot-size refusals made before sending are `order_rejected` lines with status `denied` |
| `test_the_venue_reads_bracket_the_session` | A `preflight` and a `session_end` snapshot, each with its order count |
| `test_it_reads_the_fees_and_measures_the_slippage` | The certificate analysis reads `fees_charged` from the run's report, measures market slippage, and derives the account delta |
| `test_the_report_s_fees_are_the_capture_s` | The run's `fees_charged` equals the sum of the capture's fill fees |
| `test_a_mock_session_says_it_did_not_reconcile` | The certificate's `reconciliation` reads `disabled` for a mock session, never a bare zero |
| `test_every_fee_is_the_venue_s_own` | The certificate's `fee_source` counts every fill as the venue's — the mock venue reports each fill's fee in its answer — and warns of nothing |

**Runtime:** ~12 seconds.

### test_field_study_stop_waits_for_close.py

Runs the field study's phase `stop_waits_for_close` alone, as a whole mock session
(`configs/autotrader_profiles/mock/field_study_stop_waits_mock.json`), twice (#630). The phase sends a
close and asks for the session's end in one pass, so the close is still awaited when the loop ends.
On today's stop the close is booked before the session-end event and the phase passes; the control
runs the stop as it was before #630, with the session-end event right after the loop, and the phase
fails; the control patches out both of the stop's waits. A wait of no length would not serve as the control: the stop's last read books an answer that
has already arrived, and this mock venue answers at once. The open gets an hour of replayed time, so
its fill never races the replay (#494). Spot only: the acceptance studies refuse a margin account until
#209; the stop's wait is held in both account models by the session-end suite.

| Test | What it validates |
|------|-------------------|
| `test_the_phase_passes_and_the_summary_is_overtaken` | The certificate's analysis reads the phase as `pass` and the final summary as `skipped`, nothing failed or missing |
| `test_the_close_is_booked_under_the_phase` | The capture holds the close's fill, filed under the phase |
| `test_the_phase_fails_and_names_the_position_still_in_the_book` | On the stop before #630 the phase fails, naming the position the book still held at the session-end event |
| `test_the_session_ended_normally` (in both classes) | Each session ends `normal` with no emergency reason, so a crash cannot pass for either result: one after the session-end event would leave the pass standing, and one in the control's stop would fail the phase for the wrong reason |

**Runtime:** ~20 seconds.

### test_security_study_stages.py

Runs the security study's mock rehearsal profiles (`configs/autotrader_profiles/mock/security_cert/`)
in order, each as a session of its own (#358), and reads what each leaves behind. Held here: every
stage STARTS — the declared continuation passes the boot's identity and continuity checks — the
refusals that cost nothing are refused for the reason the guard gives, the restart stages measure
against the baseline the stage before them took, a phase that ends in the pass it began is filed
under its own name, and the session's end concludes the phases the hard stop overtook. Outcomes that
wait for a mock fill are not asserted, for the reason the field study's capture test gives (#494).

| Class | What it validates |
|-------|-------------------|
| `TestEveryStageIsADeclaredRun` | every stage's run directory holds only what the run store declares, its capture among them — the run entry census counts on these runs for the security study's capture (#621) |
| `TestEveryStageStarts` | every stage writes a capture that reaches its `session_end` line |
| `TestTheRefusalsThatCostNothing` | the guards stage's refusals pass with the reason the guard gives |
| `TestAPhaseThatEndsWhereItBegan` | `s_start_flat`'s start and result are filed under its own name |
| `TestTheRestartStageContinuesTheSoftStage` | the restart stage's baseline is the soft stage's, restored with its stamp, and its first order is suppressed |
| `TestTheSessionsEndConcludesTheHardStop` | each stop-awaiting phase passes on the stop the breaker records, and the last stage measures against the kept stage's baseline |

**Runtime:** ~32 seconds (measured 2026-10-14).

## Running the Tests

```bash
# Full suite
pytest tests/autotrader/integration/ -v --tb=short

# Trade lifecycle only
pytest tests/autotrader/integration/test_autotrader_trade_lifecycle.py -v

# Clipping monitor only
pytest tests/autotrader/integration/test_live_clipping_monitor.py -v

# Trade scenarios only
pytest tests/autotrader/integration/test_autotrader_trade_scenarios.py -v
```

VS Code: `🧩 Pytest: AutoTrader Integration (All)` — runs all five files.
VS Code: `🧩 Pytest: Multi-Fill Visibility (#330)` — partial_close_live_pipeline + sim event-stream CSV checks.
VS Code: `🧪 AutoTrader: SL Triggered` / `TP Triggered` / `Duplicate Signal Guard` / `Minimal Warmup` / `Partial Close Lifecycle` — individual scenario CLI runs with live display.
