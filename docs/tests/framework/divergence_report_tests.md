# Divergence Report Tests

`tests/framework/divergence_report/` — the comparison of a live session with a backtest of exactly
its window (#512): what the backtest is built from, whether a backtest may be compared with the
session at all, which trading days of the live side are compared, and what the report measures.

Run: `python -m pytest tests/framework/divergence_report/ -v`
Launch entry: `🧩 Pytest: Divergence Report (All)`

---

## What this suite exists to catch

A backtest of a session's window is only a comparison when it runs what the session ran. Built
from the configuration files of the day it would run what they say now: a runtime cache refreshed
since, `app_config.json` edited since, a default moved by a release. So every input comes from the
session's record, and each seam that carries one is held here.

| Failure | What it costs |
|---|---|
| A block of the rendered profile reaches no part of the backtest, unnoticed | The backtest runs another configuration than the session, and the divergence measures that |
| The projected component type stays in the strategy | The factory reads a parameter the strategy never had |
| A workspace override changes the simulator | The comparison measures a latency or spread model nobody chose |
| A recorded warmup of another symbol is accepted | The backtest warms up on the wrong market |
| The batch reads the broker file instead of the frozen document | Fees and symbol specifications of today replace the session's |
| One broker configured from two sources in one run | One of the two scenarios runs with the other's configuration |
| A live day slips into the comparison although its record is incomplete, its session was killed in it, or no session saw its opening | The divergence measures a day the live account did not trade the way the backtest did |
| A day's order events are counted otherwise than the executor counted them | Every day with a partial fill the venue ended reads incomplete and drops out |
| A segment's window starts at the first period's opening instead of the first tick | The backtest decides on bars the session never saw |
| A position changed by hand across a restart goes unnoticed | The days after compare two different accounts |
| A file the backtest's code path reaches changes after the session's release, undeclared — or a declared one changes again | The divergence measures a change of code, not parity |
| The backtest runs another strategy, strategy configuration, broker document or window than the session | The divergence measures that difference instead of the simulator |
| A measure reports a divergence between a run and itself | What it measures is the instrument, not the difference between the two runs |
| A day whose decision frame is missing on one side counts as agreeing | A one-sided day the verdict should have named slips through |
| A stretch one side did not see stays in a measure | The divergence measures a capture or an outage, not the simulator |
| The parts of a day's change of account value do not add up to the change | The attribution names a cause for a divergence that is not where it says |
| The A/A reads IDENTICAL for two runs whose code, broker document or bars nobody can vouch for | The proof that the instrument did not change rests on runs that may not have read the same inputs |

Not here: the warmup read back from a record, bar for bar against the archive path — that is the
warmup history suite (`test_warmup_from_record.py`); the count of a day's order events held to the
live executor's own counts on every way an order lives — that is `test_order_event_count_pin.py` in
the [Order Events Tests](order_events_tests.md).

The live side's tests build their deployments with `tests/shared/divergence_live_chain.py`:
sessions in memory with their ledger rows in the shape the ledger writes them, how each ended, their
first ticks and state frames, and the day records each sealed — on the crypto market, starting five
minutes after midnight the way the thirty-day run does. The collector's own tests write real run
directories instead. The gate's tests start from `tests/shared/divergence_gate_pair.py`, a session
and a backtest the gate lets through, and change one thing each.

## The tests

### `test_recorded_inputs.py`

| Test | Description |
|------|-------------|
| `TestEveryBlockIsDeclared` | every block of a rendered profile, and every field of its execution block, is declared once — where it goes in the backtest, or why it has no counterpart — and says why |
| `TestTheScenarioSet` | the built set names the session's warmup run and broker document and the window; the strategy is the rendered one without the projected type keys; the heartbeat cadence, the frame cadence and the order guard are carried; every field of the execution model and of the simulator model is written, so no workspace override reaches one; the second backtest's set writes the measured span as the simulator's order latency; a regular comparison declares no purpose; another history depth and a document without blocks are refused |
| `TestTheLoaderReadsTheRecordedWarmup` | a scenario naming `warmup_from_run` carries that run's record; a record of another symbol is refused; a copy of the records is read through the reader and the store the loader was given |
| `TestTheFrozenBrokerDocument` | a scenario naming `broker_config_document` trades with the frozen document; an unknown document is refused at load; a document is read from the store it is given; a document no configuration can be built from is that scenario's error; one broker from a document and from another source in one set is refused; a static seed's document, which names no broker type, is frozen again by the backtest under its own id |

### `test_inputs_of_record_events.py`

One scenario of the backtesting validation set runs four times in this process (`DEBUG_MODE`): the
archive's warmup and the broker file with frames off, then frames on, then the archive's own warmup fed
back as a record, then the broker file frozen and read back as a document. Each run must give the same
order events and trades, event by event, as the first.

| Test | Description |
|------|-------------|
| `TestTheBaselineIsWorthComparing` | the first run placed orders and closed trades — a comparison over nothing would prove nothing |
| `TestFramesChangeNothing` | the frames were written (cadence, order and end frames, no memory reading); the same order events and trades with frames on as off |
| `TestFramesChangeNothingAtSpot` | the same at spot, where a frame that re-marked a position would change what the decision reads next — trades equal, excursions included |
| `TestTheRecordedWarmupIsTheArchiveWarmup` | the record came from the archive; the same order events, trades and probe bar snapshots when it is fed back; the backtest records the bars it injected under its scenario's name, and its run directory holds nothing undeclared; a backtest warmed up from the archive records none |
| `TestTheBrokerDocumentIsTheBrokerFile` | the same order events and trades with the frozen document as with the file |

### `test_live_side_days.py`

The trading days as the report places them, and the counting a day is checked by.

| Test | Description |
|------|-------------|
| `TestTheGridIsTheRecorders` | the booking period recorder, driven hour by hour, seals exactly the grid's days with the grid's closings — the crypto anchor at midnight UTC, and the forex anchor at 17:00 New York across a weekend and the switch back to winter time; the forex grid skips the closed days; a grid that closes no day is empty |
| `TestTheCountDeclaration` | every order event is counted in one column or declared uncounted; every count is counted or declared uncompared; its endings are the executor's own two maps composed |
| `TestADaysEventsAreCountedAsTheExecutorCounts` | an order submitted and filled; the step after a partial fill — an ending carrying `cum_lots` — counts nowhere; a cancel with nothing executed counts; an adoption counts as adopted |
| `TestThePositionAtABoundary` | the last frame strictly before the boundary; a short is negative and flat is empty; no frame before it reads nothing |
| `TestTwoPositionsAgree` | within exactly one lot step; flat against flat; a side without a frame is apart; at spot the base currency's holding decides too |
| `TestPairing` | compared days pair with the backtest's rows by their closing, a day without a counterpart says so; orders pair by rank — the live ones by session, then `seq` — and what is left over is listed per side |

### `test_live_side_segments.py`

| Test | Description |
|------|-------------|
| `TestTheBoundaryDetectors` | every boundary kind but the deployment's start has exactly one detector; the same code is one segment; a code change begins one and names what moved; a stand nobody could read counts as moved; a session without booked figures never cuts; a further boundary kind is one more detector, and one segment names both boundaries |
| `TestWhenASessionBegan` | a session is placed by its first tick — a replay started on today's clock with ticks of another month is placed in that month; its start only where no tick came |
| `TestSessionsThatCoverNoDay` | a session that failed before it measured anything, one that refused at its first tick and one that recorded neither a tick nor a frame are named with why |
| `TestWhereASessionEnds` | a close row with its report says closed, Ctrl+C or crashed (its cause quoted); without its close a session was killed when a later one followed, and is open when none did |
| `TestTheWindow` | it starts at the first tick, never at the first period's opening; it ends at the boundary asked for once sealed, at the last sealed boundary while that one is not, and there without one asked for; a requested end that is no boundary is refused; no recorded first tick leaves it without a start |
| `TestAStopThatChangedTheAccount` | a declared stop ends the window at the last boundary before it; a position that moved across a restart with no stop declared ends it as an undeclared account change; a stop declared as changing nothing lets it run on; the same position within one lot step is no change |
| `TestTheReplaysInputs` | a segment's window gives what a backtest of it starts from — the first session's warmup run, the window's ends, the first frame's balances, the configuration ids; a window without a start cannot be replayed |
| `test_nothing_reads_a_clock` | the builders run with a clock that fails when read, and the same records give the same segments |

### `test_live_side_completeness.py`

| Test | Description |
|------|-------------|
| `TestADaysRecordAgainstItsRow` | complete; incomplete with every disagreeing count named; more executions than counted and nothing else apart is complete, the surplus counted as unbooked; fewer executions, or more beside another difference, is incomplete; a partial fill the venue then ended is complete; every way a day cannot be checked — no record, unreadable, mislabelled, a line cut off, an event after the day closed, a row without a count, pruned — says why |
| `TestTheThirtyDayRunAsPlanned` | one session still running: every sealed day compared; the first day, whose first tick comes five minutes after midnight, is exempt from its opening |
| `TestAKilledSession` | killed and restarted the same day: that day excluded, the days after wait for the positions; restarted two days later: the empty day and the restart day named; an emergency shutdown is a kill with its cause quoted; an orderly stop is named as a stop |
| `TestALateSealOverSeveralDays` | a machine that slept: the days its loop did not run through are named once, the day after waits; a day another stream sealed but whose order record is missing is not checked rather than a loop that stopped; a session killed between booking a day and sealing its records leaves that day not checked |
| `TestGuardsAgainstADaySlippingIn` | a day sealed twice by overlapping sessions; a record holding a fill nothing was booked for stays compared and names the execution the book did not book; pruned records; the days after a declared stop lie after the window; without a first tick no day is placed |
| `TestPropertiesOfEveryClassification` | every grid day appears; a day is included exactly when no cause holds; every cause has its sentence and names its rule section; which causes break the record |
| `TestTheResumption` | apart, apart, then the same: compared again from there; exactly one lot step counts as the same; a side without a position is apart; the live positions come from each day's last frame |

### `test_live_side_collector.py`

Real run directories, each session written the way a session writes itself: registered under its
deployment in the run index, its order events and state frames sealed into day records by the
stream sealer, its warmup history and warnings-errors report beside them, its periods through the
ledger's writer.

| Test | Description |
|------|-------------|
| `TestTheSessionsWithoutAStream` | every session with its booking state, first tick, outcome, frame ends, lot step and base currency from the frozen document, code stand, release, rendered strategy and the code identity of its header; a session only the run index names has booked nothing yet; a deployment nobody names and one naming two brokers are refused |
| `TestEverySessionsOutages` | a session's tick-stream outages read back as written; a session without the record has none |
| `TestTheWarmupsReach` | the longest stretch a timeframe's required bars span; a record naming no timeframe has none |
| `TestEverySessionsFrames` | each session's state frames read whole across its sealed days, in time order; a session that records none says so |
| `TestTheSealedDays` | each day's records — its events in `seq` order, its label, its last frame, its position at the closing; an unbroken session is compared every day and the restart after its stop waits; a day record gone is not checked |

### `test_import_closure.py`

The closure of a code path is computed from source text, so a synthetic tree of a few files shows
every way an import reaches a file.

| Test | Description |
|------|-------------|
| `TestTheClosure` | `from a import b` reaches `a` and the module `b`, a plain import and a conditional one count; an import naming no file and a relative one add nothing; an excluded prefix is neither held nor followed; on this tree the path holds its entry points and no served model, and none of the divergence report's own modules |
| `TestTheSyntaxTree` | docstrings, comments and layout leave the tree and its digest unchanged; a changed value and a string that is no docstring change it; the rendering is the module's own and leaves empty fields out, pinned to one digest |

### `test_divergence_gate_code_path.py`

A repository in `tmp_path` laid out like the backtest's path — entry points, a data-preparation
module, a served model — with a release commit; each test commits one change on top and reads both
trees back through git, as the gate does.

| Test | Description |
|------|-------------|
| `TestReadingATreeAtACommit` | every file of the directory with the suffix, at the commit; a commit the repository does not hold reads nothing |
| `TestTheCodePathFileByFile` | unchanged and docstring-only pass; a code change is refused undeclared and passes declared at its tree; a declared file that changed again is refused, a docstring fix keeps its declaration; a file entering the path — new or newly imported — and one leaving it are refused undeclared; a served model is outside the path; a malformed declaration is a fault |
| `TestTheGateOverTheCode` | the release against an unchanged commit is comparable; an undeclared change is refused with the file; a release without declarations permits no change; an uncommitted session or backtest, a commit the repository does not hold, sessions on two commits, a session whose code or release cannot be read are refused; declarations pinned under this interpreter are judged, under another refused once with both versions named, and declarations naming no interpreter are a fault |
| `TestTheGatesOwnDeclarations` | every declaration names known categories and a full digest; every release names the interpreter its declarations were pinned under; every category is declared somewhere |

### `test_divergence_gate_checks.py`

The code path is judged over an empty tree here, so each check stands alone.

| Test | Description |
|------|-------------|
| `test_the_pair_as_built_is_comparable` | the starting pair passes every check |
| `TestTheStrategy` | a component of different code, one on one side only, the strategy repository on another commit or uncommitted on either side are refused; a repository is compared by its label, never by its root |
| `TestTheRenderedStrategy` | the strategy as both sides rendered it: a deep value and a default filled in on one side only are refused by their path; key order and a comment do not count; a session or a scenario whose rendered strategy cannot be read is refused |
| `TestTheBrokerDocument` | another frozen configuration, and a session without one, are refused |
| `TestTheWindow` | a first tick more than the gap bound after the window's start, a last tick more than it before the end, a tick limit, a scenario without ticks, a window without an end and a backtest without a scenario are refused; a first tick within the bound passes |
| `TestWhatTheBacktestRecorded` | an order feature beyond the venue, a backtest without a ledger row and a scenario without state frames are refused |
| `test_every_refusal_is_an_error_with_a_declared_check` | every refusal is an error whose check id the catalog declares |

### `test_backtest_side_collector.py`

A real run directory, written the way a backtest writes itself: its header, registered in the run
index, a state-frame stream per scenario, its scenario details, its ledger row through the ledger's
writer, and its rendered scenario set in a run-config store.

| Test | Description |
|------|-------------|
| `TestTheRunAsItRecordedItself` | the header's release and code identity, the ledger row's broker document, each scenario's declared window, first and last tick, frames and rendered strategy from the run-config store; a scenario without frames says so; missing scenario details and a run naming no rendered set are named, never filled in; a tick limit leaves the window open; a run nobody names and a session are refused |
| `TestWhatAScenarioRecordedAsItRan` | a scenario's own order events, taken from the run's one stream that holds every scenario's, and its frames |
| `test_the_gate_takes_what_the_collector_read` | the gate passes the pair the collector read |
| `test_the_render_stamps_of_the_bar_files_the_backtest_read` | each timeframe's bar file and its render stamp; an unknown stamp reads as none, a timeframe the index lacks is left out |
| `test_the_trade_ids_of_a_windows_ticks` | the trade ids and event times of the ticks inside a window, a tick without an id left out |
| `test_the_archives_mid_at_an_instant` | the last quoted tick at or before the instant, one without a bid skipped; none where the newest lies further back than the gap bound |

### `test_paired_difference_statistics.py`

| Test | Description |
|------|-------------|
| tests at module level | the mean and the tracking error of a series worked by hand; the 90 % interval with the t quantile of its degrees of freedom, the wider one between two tabulated degrees; the lag-1 autocorrelation and its Ljung-Box statistic; a trending series rejects independence; too few days give no figure, a series without variation no autocorrelation |

### `test_order_divergence.py`

One day's orders on both sides, built from the record's own types, with one thing changed per test.

| Test | Description |
|------|-------------|
| `TestAnOrderOnBothSides` | the same order shows nothing; a worse live fill is a positive execution difference, for a buy and for a sell; the live fee rate against the taker rate, and a fee the venue did not report is not checked; a partial fill counts its executed lots, several fills are priced by their lot-weighted mean; a refusal is named with its cause; the size against the two account values; the delay from the decision mid apart |
| `TestWhatIsLeftOver` | an order on one side only is listed, and the fills are counted per side; an order whose record names no side measures no price |
| `TestTheMeasuredLatency` | the span of every live order that filled, from submission to fill, in whole milliseconds, with how many measured it; no live fill measures nothing |
| `TestTheDecisionFrame` | found by the order it names, else the order frame written when the order was submitted; no frame of the pass gives none |
| `TestTheMidAtTheFill` | the market's move during the latency is taken out against each side's mid at its fill; a side without a mid at its fill gives no figure |
| tests at module level | a close sells what a long held and buys back what a short held; the taker and the maker rate come from the frozen document, in percent |

### `test_equity_divergence.py`

| Test | Description |
|------|-------------|
| `TestTheSlots` | only slots both sides valued inside a compared day, the largest gap and the gap at the end; an unvalued frame is no slot |
| `TestTheDays` | each side changes in percent of its opening value; an excluded day is not measured; a day without a frame before its opening opens from its first valued frame — a segment's first day opens at the first tick; a side without a valued frame in the day has no change; the days' differences read as a series |
| tests at module level | the valued frame before an instant skips unvalued ones and never takes the instant itself |

### `test_day_attribution.py`

A spot day worked by hand: 1000 USD at a mid of 3000, 0.1 ETH bought at 3001 for a fee of 0.60 —
decided at 2999, submitted at 3000 — and a mid of 3010 at the end.

| Test | Description |
|------|-------------|
| `TestOneSpotDay` | a paired fill splits at its decision and its submission and the parts add up; an unpaired fill stays whole; what was held at the start is valued over the day; a missing quantity leaves a residual; a fill outside the two frames belongs to another day; the order an opening frame sent fills inside the day, though a venue that fills at once stamps it with the frame's own instant |
| `TestWhatAFrameHolds` | a fill before a frame is in its holdings, one after it is not; a fill at the frame's instant is held unless the frame sent its order |
| `TestWhatIsNotTakenApart` | a margin day says why; a day without frames at both ends; a spot day without a base currency |
| `TestTwoRuns` | the difference is taken part by part; a side that cannot be taken apart names itself |

### `test_divergence_measures_on_a_backtest.py`

Two fixture scenarios run once each with state frames, in this process: a spot account and a margin
account.

| Test | Description |
|------|-------------|
| `TestTheRunsAreWorthMeasuring` | each run filled orders and valued its frames |
| `TestTheEquationAtSpot` | every window of the spot run is taken apart and its parts add up to its change of account value; the fees it paid are seen |
| `test_a_margin_run_is_not_taken_apart_and_says_why` | the margin run is not taken apart, and says why |
| `TestARunAgainstItself` | held against itself, every decision agrees, every order measures nothing and the account values never part, in both account models; every part of the spot attribution is zero |

### `test_segment_measures.py`

The live side's deployment of a session killed and restarted the same day, against a backtest that
recorded the same orders and account values.

| Test | Description |
|------|-------------|
| `TestTheSegmentAgainstABacktestOfIt` | the days after the restart are compared where both sides are flat, and a position the backtest holds keeps a waiting day out; every compared day is paired with the backtest row of its boundary; the same records show nothing in any measure, every decision agreeing; what could not be read is named, and so is a comparison given no decision timeframe |

### `test_gap_list.py`

| Test | Description |
|------|-------------|
| `TestEachSource` | an archive gap across the window's edge counts; a run of missing trade ids longer than the bound, a short one is none; an outage between the venue's trades, else from loss to restoration, and none without an end; an outage reads back as written; a pause in the frames longer than the bound |
| `TestTheList` | gaps merge into stretches and an unconfirmed run leaves nothing out; a run the venue published trades in does; a run it published none in is refuted and leaves nothing out; a stretch holds its start and not its end |
| `TestWhatAGapLeavesOut` | a decision whose bar closed in a gap, and one whose pass came late after its bar closed; an order submitted or filled in a gap is named and left out; a slot in a gap leaves measure 3 |

### `test_decision_divergence.py`

Frames on both sides with a decision on the day bar's close; each test changes one thing.

| Test | Description |
|------|-------------|
| `TestTwoDecisions` | the same action and orders agree and are counted in the table; a different action is one-sided; an order one side sent alone is one-sided though the actions agree; a side without its decision frame is not checked, never agreeing |
| `TestTheProposedKind` | the live breaker held back the backtest's order; differing workers within a restart's warmup are a re-warmup; differing workers with no restart in reach are a capture, unconfirmed; agreeing workers, differing decision outputs and account values apart after an earlier order moved them — a fill apart or an order one side sent — are the account value; account values within a cent, agreeing decision outputs, or no earlier order moving them stay unexplained; a one-sided day with nothing differing stays unexplained |
| `TestTheDecisionFrame` | a pass that closed no decision bar is no decision; the segment's first day decides on its first tick |

### `test_venue_record.py`

What the venue's own record says: its trades inside a run of ids our archive lacks, its trades in
a decision bar, and its ledger's movements of the account. The venue's readers stand in as small
classes; the Kraken readers themselves are held in the venue history suite.

| Test | Description |
|------|-------------|
| `TestARunOfMissingIds` | the venue's trades strictly between the run's two archive trades are counted; ids it never published count none; a run without its ids is refused |
| `TestACaptureDifference` | the decision bar is the one that closed in the pass; only one-sided days proposed as a capture are fetched; trades the archive lacks confirm it, an archive holding every one refutes it |
| `TestTheAccountsMovements` | the bot's own trade moves nothing, a deposit, a conversion, a trade of another order and a trade without an order each count; another currency and a zero movement count nothing; the bot's orders are every handle its events carry |
| `TestTheLedgerDecidesTheWindow` | a movement ends the window at the last boundary before it; a ledger without movements overrides a position change the frames show; a movement before the window counts nothing; the live side carries the movements |
| `TestTheVenueSide` | each run is answered and a failed one is named; a venue without a trade list or a ledger reader says so; a deployment with no venue to ask says why in every answer; a ledger that gave up is never an empty one; the bars' trades |

### `test_divergence_verdict.py`

Measures built from the report's own types, one bound crossed at a time.

| Test | Description |
|------|-------------|
| `TestMeasure1` | agreeing days pass; two explained flips pass and are named, a third fails; an unexplained flip fails; a capture counts as explained only once the venue confirms it; agreeing days on a warmup that differs, was not checked or has no check are never a pass; a day without a frame is never a pass |
| `TestTheZonesOfMeasure2` | green, yellow (each order traced to its cause, named with its delays, passes) and red (fails); one order not traced makes the zone red; an execution price is traced where the market's move during the latency explains it, and is red without a mid at the fill or still beyond the bound at it; a fee the venue did not charge is not checked; fill completeness has no zone; a size within one lot step of the scaled backtest size is traced to the lot step, one further apart is red; an order one side filled nothing of, refused or not, is measure 2a's and not 2d's; no order leaves the measure not checked and the cross-section out |
| `TestTheSegment` | every measure within its bound passes and the cross-section agrees; below the floor of days a pass is not one; the floor holds measure 1 to the days it judged and the attribution to the days it took apart; a measure counts days exactly where its compared count is days; the rehearsal has no floor and describes measure 2; a residual beyond its bound is a defect, not a pass; excluded days and their longest run; the chances beside every measure |
| `TestTheExitCode` | 0 every segment passed; 2 a segment not compared; 3 a segment failed or not checked |

### `test_warmup_check.py`

The warmup a backtest of a session's window started from: records built in place, one thing
changed per test.

| Test | Description |
|------|-------------|
| `TestTheInjectedWarmup` | the bars as recorded are equal; a changed bar is named with both values; a lost bar and a lost timeframe are named; bars complete at another instant differ; no record on either side, or on one side only, is not checked, never equal; an unreadable record is not checked; a missing file is no record, not a fault |
| `TestTheArchiveLine` | the archive holding the same bars shows no difference and a volume ratio of one; a volume the collector saw less of is a ratio, never a difference; a differing bar is counted and named; a period the archive lacks is counted apart; a timeframe without a bar file is not compared |

### `test_session_records.py`

| Test | Description |
|------|-------------|
| `TestACopy` | every run directory the copied index names is moved into the copy; one missing from the copy is refused; a copy holding two run indexes is refused |
| `test_without_a_copy_the_configured_stores_are_read` | no copy reads this machine's stores |

### `test_divergence_report_command.py`

The steps of the command that join the building blocks.

| Test | Description |
|------|-------------|
| `TestTheArchiveCoversTheWindow` | a window past the archive waits for the import; one inside it may be backtested; a window without a start and a symbol the archive lacks are named |
| `test_the_backtest_is_found_by_its_sets_name` | the newest run of the comparison's scenario set; none where no run carries the name — read from an index of its own, never the shared one |
| `test_a_capture_difference_is_confirmed_by_the_trades_the_archive_lacks` | the venue's trades in the decision bar against the archive's ids |
| `test_a_segment_not_compared_is_printed_with_why_and_kept` | the text names the cause; the record holds the report as JSON and as text, read back equal |
| `TestTheWarmupItStartedFrom` | the session's warmup history is copied beside the comparison as `warmup_segment_<n>.json`; a session without one keeps nothing |
| `test_every_measured_backtest_gets_the_archives_mid_at_each_fill` | the step both the verdict's backtest and the one at the measured latency go through hangs the archive's mid at each fill on both sides of a paired order |

### `test_divergence_aa.py`

The A/A: one window backtested on the sessions' release and on the current tree with the same
inputs. The two backtests run as processes of their own trees and cannot run here; what they would
compare is built from the stream's own record shapes.

| Test | Description |
|------|-------------|
| `TestTheSetBothStandsRead` | the release's set holds only the strategy, the shared execution fields, the account and the window — no recorded warmup, no frozen broker document; only the current tree's set records frames, and otherwise the two sets are equal; every shared execution field is one the comparison carries |
| `TestTheComparison` | equal streams differ nowhere; a differing value is named with its position and both values; a value one record leaves out is null; a record only one side holds is named whole; a trade field only one stand writes is named and not compared; fills are counted, partial or whole |
| `TestTheVerdict` | the same events on the claimed code are identical, a difference is one; a window neither run filled in is not checked, never a pass, and one only one run filled in still differs; the release on another commit or uncommitted, the current tree uncommitted, two broker documents, a bar rendered between the runs, no indexed bar file, an unread stream or a failed run each leave the window not checked — never a pass, even where values differ; a short and a long hash name one commit |
| `TestTheExitCode` | 0 every window identical; 3 a window differs; 2 refused, no window, or one not checked |
| `TestTheRefusals` | no data home, a data home holding code, a release tree without the strategy runner, sessions on two commits — each refused before anything runs; a good setup runs |

### `test_divergence_report_end_to_end.py`

The comparison from end to end over a session's real records: a mock session
(`configs/autotrader_profiles/mock/divergence_report_test.json`) replays the collector's own BTCUSD
ticks across a trading-day boundary, buying on its first tick, and the comparison runs over its
deployment as the command runs it. About 50 seconds.

| Test | Description |
|------|-------------|
| `TestTheRecord` | the record keeps the generated set, the warmup and the report; the kept warmup is the session's own, byte for byte; the printed text is kept |
| `TestTheLiveSide` | one segment of one session, its window opening at the first tick on the replayed day; a session on the mock adapter is asked of no venue |
| `TestTheGateAndTheVerdict` | the gate sees the session and both froze one broker document, so its only possible refusal is uncommitted code; on a committed tree the chain reaches the verdict and the backtest of the session's own window passes, decisions and attribution included, on a warmup injected equal to the session's record, and beside it a second backtest at the latency the session's two fills measured, with measure 2b against it |

