"""
Run Results Ledger (#390) — the persistent accumulating store the Parameter
Optimization system ranks over.

A flat directory of parquet fragments, ONE file per run (`<scenario_set_name>_<run_id>.parquet`):
parquet is immutable, so "one file per run" is the lock-free append. Read the whole
directory back as a single logical table. All identity (param_hash, sweep_id,
scenario_set_name, …) is COLUMNS, never folder structure — the free-text config name
never becomes load-bearing layout.

Row grain: one per BOOKING PERIOD (#537) — `LEDGER_ROW_KEY`, i.e. run × account currency × unit ×
period — each carrying the run's provenance. A run that booked no periods writes one row per
RunSummary currency instead, and a run that produced nothing one figureless `status='error'` row.
A reader wanting one row per run folds them with `aggregate_ledger_rows`. The logical leading key
for ranking is `param_hash`; filter by any column.
"""

import json
import math
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple, get_args

import pandas as pd

from python.configuration.app_config_manager import AppConfigManager
from python.framework.exceptions.store_errors import LedgerRowUnreadableError
from python.framework.reporting.aggregation.figure_catalog import COLUMN_REDUCTION
from python.framework.reporting.store.run_ledger_index import RunLedgerIndex
from python.framework.types.aggregation_types import FigureKind
from python.framework.types.api.report_types import (
    RunResultRow,
    RunSummary,
    RunSummaryCurrency,
)
from python.framework.types.run_results_types import BookingPeriod, RunProvenance
from python.framework.types.store_types import StoreId
from python.framework.types.trading_env_types.trading_env_stats_types import EXECUTION_COUNT_FIELDS
from python.framework.utils.atomic_file_utils import write_file_atomic
from python.framework.utils.file_utils import create_directory

# Fixed column order — kept stable so fragments stay schema-compatible across runs.

LEDGER_COLUMNS: List[str] = [
    # Which version of the producing LOGIC wrote this row. The index stamps the same number
    # into its own metadata, but that says what the INDEX was built with — it cannot say what
    # a given ROW means. Without it a ranking cannot tell that it is comparing a drawdown
    # measured one way against one measured another, which is exactly what happened when the
    # measure changed under a stable column name (#497). Absent on fragments written before
    # this column existed, which reads back as None — unknown, never a made-up version.
    'logic_version',
    'param_hash', 'status', 'error', 'run_id', 'run_timestamp', 'sweep_id', 'sweep_params',
    'sweep_objective', 'sweep_maximize',
    # How many candidates this row's run was selected FROM (#32). The one input to the Deflated
    # Sharpe Ratio that cannot be recovered afterwards: it is a property of the SEARCH, and a
    # search leaves no other trace once it is over. Appended, so older fragments read back None —
    # which is "unknown", deliberately distinct from the 1 a run nobody swept writes.
    'trial_count',
    'scenario_set_name', 'app_version', 'git_commit', 'git_branch', 'git_dirty',
    'decision_logic_type', 'decision_version', 'worker_versions',
    'strategy_config_json', 'symbols', 'data_broker_type', 'currency',
    'net_pnl', 'expectancy', 'profit_factor', 'win_rate', 'account_max_drawdown',
    # The drawdown's two companions. The PERCENTAGE cannot be re-derived from the amount
    # and the peak — it was measured against the peak standing at the time, and dividing
    # the two finished figures understates every run that recovered (#497). A live row is
    # CUMULATIVE over its deployment, so `max()` is the right reduction over a deployment's
    # rows and `sum()` would count one decline several times.
    'max_equity', 'account_max_drawdown_pct',
    # #492 — realised (net_pnl) and valued (final_equity) side by side. A ranking on
    # net_pnl alone rates a combination still HOLDING a winner below one that closed it, and
    # a run end no longer closes anything. Appended, so older fragments stay readable.
    'unrealized_pnl', 'final_equity', 'open_position_count',
    'total_fees', 'total_trades', 'winning_trades', 'losing_trades',
    # The two halves profit_factor is the quotient of. A rate cannot be folded out of two
    # rows; its components can be summed on any level, which is what makes a session's
    # profit factor recoverable from its booking periods (#537). Appended, so older
    # fragments read back as None.
    'gross_profit', 'gross_loss',
    'avg_win_r', 'avg_loss_r', 'r_trade_count', 'r_win_count', 'r_loss_count',
    # #362 — one count per thing counted: the submissions, then the rows by the status they
    # ended with. The list is EXECUTION_COUNT_FIELDS, spelled out here because column order is
    # part of the fragment layout.
    'orders_submitted', 'orders_adopted', 'orders_executed', 'orders_denied', 'orders_rejected',
    'orders_cancelled', 'orders_expired', 'orders_undelivered', 'orders_unaccounted',
    'sl_tp_triggered',
    'signal_fresh_ratio',
    # #518 — WHICH DATA this row was produced over. The same argument as `logic_version` at the
    # top of this list, one drawer over: that one says a measure may have changed under a stable
    # column name, these say the INPUT may have. A ranking across rows that read different
    # archives compares runs that are not comparable, and the thirty-day parity proof rests on
    # being able to show that the backtest compared with a real-money session read our own
    # collector's stamped recording of that session's window — the session itself read a socket.
    # `input_plane` is what keeps an empty triple honest — a live-adapter session reads a
    # socket, so empty MEANS something there and would otherwise be indistinguishable from a
    # sim row that recorded nothing.
    # Appended, so older fragments stay readable and read back as None.
    'input_plane', 'data_format_versions', 'data_origin_classes',
    'data_origin_evidence_grades',
    'input_files', 'unstamped_input_files', 'price_bases', 'features_beyond_venue',
    # WHICH deployment this row belongs to and what the OPERATIONAL half of the
    # profile looked like (#497). The pair is what lets a reader attribute a change:
    # the rows of one deployment, and the hash that says where the parameters moved.
    'deployment_id', 'bot_id', 'profile_hash',
    # WHICH PIPELINE produced this row — 'simulation' or 'autotrader', from the same two constants
    # the run tree and the run index are named after (`run_layout_constants`). Declared rather
    # than inferred: before it, telling a backtest from an AutoTrader session meant reading
    # `input_plane`, which exists to answer a different question and is empty on everything
    # written before #518 — measured 2026-09-18, 520 of 616 rows could not say what they were.
    # The SUBTYPE is deliberately NOT a column: `sweep_id` and `deployment_id` already carry
    # it, and a second encoding of a fact is the copy that eventually disagrees (§19).
    # `RunResultRow.run_kind` derives it instead.
    'run_type',
    # WHERE the run's orders went — `simulated` or `venue`, i.e. whether real money moved
    # (#362) — as the run header records it. Without it a deployment that rehearsed in a dry run
    # and then traded real money reads as one series, and its P&L adds simulated fills to real
    # ones. Appended, so older fragments read back None: not recorded.
    'orders_to',
    # When the session's start found its account's declared exclusivity false on its own
    # instrument and held its entries (#499) — its start, ISO-8601 UTC. The money figures on the
    # row stand, but their denominator is not provably the bot's own. None where the start found
    # nothing, on every backtest, and on an older fragment: not recorded.
    'exclusivity_violated_at',
    # How the run ENDED and what its warnings-errors channels held, from the outcome the report
    # counted once for both pipelines — so a run list can say whether a run is worth opening
    # without opening it. Run-level values, repeated on every row of the run. Appended, so older
    # fragments read back None: not recorded, never a clean run.
    'run_outcome', 'error_count', 'warning_count', 'log_warning_count',
    # How many units the run had and how many of them failed (#666), from the same outcome —
    # so a run list can read "2 of 3" without opening the run. Run-level like the four above.
    'total_units', 'failed_count',
    # The market time the run processed — its units' tick timespans covered together, overlap
    # once (contract 17). Run-level like the four above, so the run list serves it from the
    # same read. None where it was not recorded.
    'tick_timespan_seconds',
    # What the run's accounts in this currency held at its end and started with, summed (#32-E):
    # a TOTAL over separate accounts, so a sweep can rank its combinations by their end equity —
    # `final_equity` is one account's and empty over several. Run-level like the counts above.
    'total_final_equity', 'total_initial_balance',
    # WHAT the run ran with (#547): the run-config store ids of its rendered configuration and of
    # the broker configuration it froze. On every row since a session books its trading days
    # while it runs (#476): a session killed on day 29 names its configuration in the rows it
    # left, not only in its header and a log line. Appended, so older fragments read back ''.
    'rendered_config_id', 'broker_config_id',
    # WHICH CODE a session started on, per repository (#559): the commit, whether the tree was
    # clean, and what the history said, read from the run header's code identity like
    # `git_commit` and never from git. JSON like `worker_versions`. It says what `git_commit`
    # cannot: a strategy from another repository moves neither that nor `git_dirty`. None on a
    # backtest and on a fragment written before the column existed: no stand, never a change.
    'code_stand',
    # More of WHICH DATA the row was produced over (#647): the server clock rules its tick files'
    # times were converted with (#562), and the bar timeframes whose warmup reached into a venue's
    # published history (decision 4 of #561). Joined-distinct like the #518 block above. Appended,
    # so older fragments read back ''.
    'server_clock_rules', 'external_warmup_timeframes',
    # WHEN this row was written, which is within seconds of when the run ENDED — the reports
    # are persisted at its close and the append is the last step. The ledger had no end of any
    # kind, and `SweepSummary.duration_s` says so in its own comment ("last - first run start,
    # no per-run end in the ledger"). Without it a deployment's gap can only be measured
    # between two STARTS, which counts the previous session's whole runtime as downtime: a
    # bot that ran 06:00-18:00 and restarted at 19:00 reads as a 13-hour gap instead of one.
    # A pure PROVENANCE stamp off the wall clock, and legitimately so (§9): it records when WE
    # wrote this, nothing decides on it, and the gap it feeds is REPORTED and never judged.
    'recorded_at_utc',
    # WHEN we deleted this row's run directory, empty while we have not. The row survives the
    # prune deliberately: a result whose evidence was removed is still a result, and dropping it
    # would rewrite history to say the run never happened (#390 — index and ledger have opposite
    # retention). What the column changes is what the row CLAIMS: with a stamp here, nobody can
    # re-derive its figures from the records, and the row says so instead of letting a reader
    # find out.
    #
    # It is a POSITIVE record of an action, never a guarantee about the other direction: a
    # directory removed by hand leaves this empty. That is why the symmetric check exists in
    # `run_completion_audit` — this column says what WE did, the check says what is THERE.
    'records_pruned_at',
    # === THE BOOKING PERIOD (#537) — what turns this table into a ledger of periods =======
    # Which run UNIT this period belongs to: a scenario in the simulation, the session in live.
    # Part of the key rather than decoration — a run's scenarios cover DIFFERENT windows, so
    # "day 1 of the run" is not a thing and only "day 1 of this unit" is.
    'unit_name',
    # The running number inside that unit, its two instants, and what closed it. A date is
    # deliberately NOT the key: it cannot express two closes on one day, and the industry books
    # more than once a day in several places (perp funding every 8 h, an intraday margin call,
    # an operator's period close). Absent on a row that books no period.
    'period_no', 'period_opened_at', 'period_closed_at', 'period_close_reason',
    # The CONTROL TOTAL (§48) of a period row is `total_trades` above — on a period row it is
    # `len(rows)` over the window the figures came from. There used to be a second column
    # saying the same thing under another name; both were that same `len(rows)` from one call,
    # so it could not disprove anything, which is the one thing a control total is for.
    # The period's own equity band. `period_min_equity` is tracked rather than derived — the
    # peak and the trough are different moments, so `peak - drawdown` answers a value that never
    # occurred. And the period's OWN drawdown sits beside the cumulative one above, because
    # neither can be recovered from the other: the cumulative keeps `max()` correct across rows,
    # the own one answers how far this single day fell.
    'period_max_equity', 'period_min_equity', 'period_max_drawdown',
    # What the period OPENED with, and its costs split the way a trade row splits them — summed
    # over the trades the period closed, the same set `total_fees` is. Absent on a row that
    # books no period, and on periods recorded before contract 17 unless back-filled.
    'period_opening_equity',
    'period_commission_cost', 'period_swap_cost', 'period_spread_cost',
    'period_modelled_spread_cost',
    # How many ticks the period applied (#476). Zero is a trading day the run never heard from —
    # a data gap the market calendar still counts as a trading day — booked so every trading day
    # has its row, and so a measure over the rows can leave out a day that observed nothing.
    'period_tick_count',
    # Excursion, holding time and streaks — what a period looks like beyond its net result.
    'avg_mae_winners', 'avg_mae_losers', 'avg_mfe_losers', 'largest_mae', 'largest_mfe',
    'avg_trade_duration_s', 'max_consecutive_wins', 'max_consecutive_losses',
    # The five deepest drawdown periods of the account's curve at the seal, and when that curve
    # began (#529) — JSON like `code_stand`, CUMULATIVE like the drawdown trio, so the newest row of
    # a deployment holds its five and the span they cover. Written on period rows only: the
    # run-summary row of a backtest spans several accounts, where a reading of one account has no
    # value. Appended, so older fragments read back None: not recorded.
    'account_drawdown_periods', 'drawdown_started_at',
]


# What a run knows only when it ENDS (#476). A session writes its booking periods into the ledger
# as each trading day seals, long before it ends, and those rows leave these columns empty: an
# early `ok` would outlive a later `error` under the first-present fold, and a count taken at the
# first seal would stand as if it were the run's. The session's last write fills them on every
# row, because a fragment is always written whole.
# Read back, an empty `status` takes the row model's default, as a fragment from before the column
# does — the two cannot be told apart once the fragments are read as one table. What says a run
# ended is the row its close wrote (`run_completion_audit.closes_its_run`), never its status.
RUN_END_COLUMNS: Tuple[str, ...] = (
    'status', 'error', 'run_outcome', 'error_count', 'warning_count', 'log_warning_count',
    'total_units', 'failed_count', 'signal_fresh_ratio', 'tick_timespan_seconds',
    'total_final_equity', 'total_initial_balance',
)


# The figures a run that measured nothing leaves empty: every column the ledger declares a figure —
# its reduction is no description — that the row model lets be empty. A test holds every numeric
# figure column to that, so a new one cannot read back as its default on such a row.
_FIGURE_COLUMNS: Tuple[str, ...] = tuple(
    column for column in LEDGER_COLUMNS
    if COLUMN_REDUCTION[column].figure_kind() is not FigureKind.DESCRIPTION
    and type(None) in get_args(RunResultRow.model_fields[column].annotation))


class RunResultsLedger:
    """Append-per-run + read-all over the persistent run-results parquet dataset."""

    def __init__(self, ledger_dir: Path):
        """
        Args:
            ledger_dir: Directory holding the per-run parquet fragments
        """
        self._dir = Path(ledger_dir)
        self._index = RunLedgerIndex(self._dir, LEDGER_COLUMNS)

    def append(
        self,
        run_summary: RunSummary,
        provenance: RunProvenance,
        periods: Optional[List[BookingPeriod]] = None,
    ) -> Path:
        """
        Write one fragment for a finished run.

        One row per RunSummary currency, and `status` is a FLAG on that row rather than a
        reason to discard it. A run that produced NOTHING — no usable currencies — writes one
        `status='error'` row instead, so a failed combination is recorded rather than silently
        absent. The status/error are decided upstream from the canonical run outcome
        (`build_run_provenance`), not here.

        Status used to ALSO route a run to the error row, and that lost real money figures.
        Live has exactly one unit, so any uncaught exception — including one in the shutdown
        path — makes `failed_count >= total_units` and marks the whole session a total failure;
        the KPIs were then replaced by 26 literal zeros. Measured on a real-money field-study
        run: the session's own `io/run_summary.json` recorded a final equity of 71.97 USD read
        from Kraken while its ledger row said 0. The figures exist, were persisted seconds
        earlier by the same coordinator, and were thrown away on the way to the books. A
        ranking is unaffected — `optimization_analysis` filters on `status == 'ok'` — and the
        deployment history, which does not filter, now reads what happened instead of a zero
        nobody measured (CLAUDE.md §48).

        Args:
            run_summary: The run's cross-section KPI summary
            provenance: The run's provenance bundle (carries status + error)

        Returns:
            Path of the written fragment
        """
        if periods:
            # The run booked in PERIODS, so the periods ARE the rows and no aggregate row is
            # written beside them (#537). Writing both would put the same money in the same
            # column twice, and no reader can tell a summary from its own evidence: the
            # deployment history sums and would double every month, the sweep ranking sorts and
            # would see one candidate four times. The aggregate is not information — since
            # `COLUMN_REDUCTION` states how every column combines, it is derivable from these
            # rows, and a derivable copy kept beside its source is the pair that drifts (§19).
            rows = [self._period_row(provenance, period, run_summary) for period in periods]
        elif not run_summary.currencies:
            rows = [self._error_row(provenance, provenance.error or 'run produced no usable data')]
        else:
            rows = [self._row(provenance, currency, run_summary)
                    for currency in run_summary.currencies]
        create_directory(self._dir, holds='the run-results ledger')
        path = self._fragment_path(provenance)
        self._atomic_write(pd.DataFrame(rows, columns=LEDGER_COLUMNS), path)
        return path

    def write_sealed_periods(
        self,
        provenance: RunProvenance,
        periods: List[BookingPeriod],
    ) -> Path:
        """
        Write a running session's sealed booking periods as its fragment (#476).

        Called at every trading day's seal with ALL periods so far, so the fragment is always
        written whole and a later write can never leave a duplicate beside an earlier one — the
        session's last write, `append`, replaces it with the complete set. A session killed on
        day 29 leaves the 28 days it sealed; what it never reached, the closing row, is what
        says it did not end.

        The rows carry everything known at the start — the code, the parameters, the profile,
        the deployment — and leave `RUN_END_COLUMNS` empty.

        Args:
            provenance: The session's provenance as far as the start knows it
            periods: Every period sealed so far, oldest first

        Returns:
            Path of the written fragment
        """
        rows = [self._sealed_period_row(provenance, period) for period in periods]
        create_directory(self._dir, holds='the run-results ledger')
        path = self._fragment_path(provenance)
        self._atomic_write(pd.DataFrame(rows, columns=LEDGER_COLUMNS), path)
        return path

    def _fragment_path(self, provenance: RunProvenance) -> Path:
        """
        Where one run's fragment lives — the same file for every write of that run.

        Args:
            provenance: The run's provenance

        Returns:
            The fragment's path
        """
        # Fragment name unique per run: scenario_set_name is sweep-tagged per combination,
        # so combos that finish in the same wall-clock second never overwrite each other.
        return self._dir / f'{provenance.scenario_set_name}_{provenance.run_id}.parquet'

    @staticmethod
    def _atomic_write(frame: pd.DataFrame, path: Path) -> None:
        """
        Write the fragment via a temp file + os.replace, so a crash never truncates one — and
        durably, so a crash of the machine does not either (the shared atomic writer).

        While a fragment is written exactly once, at run close, writing straight onto the
        target was harmless: a torn file belonged to a run that had just died anyway. That
        stops being true the moment the same file is rewritten to add a booking period
        (#537) — then a crash mid-write can truncate a fragment that already held COMPLETED
        periods, and nothing downstream notices: `RunLedgerIndex.rebuild()` raises on the
        read rather than reporting a corrupt fragment.

        The temp file carries a `.tmp` suffix on purpose. The index globs `*.parquet`, so a
        half-written file is invisible to it rather than merely unlikely to be caught.

        Args:
            frame: The fragment's rows
            path: Where the finished fragment belongs
        """
        write_file_atomic(path, lambda temporary: frame.to_parquet(temporary, index=False),
                          StoreId.RUN_LEDGER)

    def mark_records_pruned(self, run_ids: Iterable[str]) -> int:
        """
        Record that these runs' directories are gone, on the rows that describe them.

        Called after a prune deleted the run tree. The rows STAY — a figure whose evidence was
        removed is still what that run produced, and deleting the row would rewrite the history
        to say the run never happened. What changes is what the row can claim: nothing can
        re-derive its figures from the records any more, so it says so rather than letting a
        reader discover it by following a path that is not there.

        Fragments are found by NAME (`*_<run_id>.parquet`) and then confirmed by reading the
        column, rather than by reading every fragment in the store: the prune already walks the
        whole run tree, and on this mount a file open costs 616x what it does on a local disk
        (§42). A run with no fragment is silently skipped — it never reached the ledger, which
        is the ordinary case for a session that was killed before its close.

        The index is rebuilt here and not by the caller, because the reason it goes stale is
        THIS write: the prune itself never touches a ledger fragment, so without the marking the
        index would stay valid. Rewriting a fragment moves its mtime, and `staleness_reason`
        compares exactly that.

        Args:
            run_ids: The runs whose directories were removed

        Returns:
            How many fragments were marked
        """
        wanted = {str(run_id) for run_id in run_ids}
        if not wanted or not self._dir.exists():
            return 0
        # A wall-clock stamp, and legitimately one (§9): it records when WE did something, no
        # decision hangs on it, and it is never an event time.
        stamp = datetime.now(timezone.utc).isoformat()
        marked = 0
        for run_id in sorted(wanted):
            for path in self._dir.glob(f'*_{run_id}.parquet'):
                frame = pd.read_parquet(path)
                if 'run_id' not in frame.columns or not (frame['run_id'] == run_id).any():
                    continue
                frame = frame.reindex(columns=LEDGER_COLUMNS)
                frame.loc[frame['run_id'] == run_id, 'records_pruned_at'] = stamp
                self._atomic_write(frame, path)
                marked += 1
        if marked:
            self._index.rebuild()
        return marked

    def read(
        self,
        sweep_id: Optional[str] = None,
        scenario_set_name: Optional[str] = None,
        deployment_id: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> pd.DataFrame:
        """
        Read the whole ledger as one table, optionally filtered.

        Args:
            sweep_id: Keep only rows of this sweep
            scenario_set_name: Keep only rows of this scenario set
            deployment_id: Keep only rows of this deployment — the live counterpart of
                `sweep_id`, and its absence is why a live row was written and unreachable (#539)
            run_id: Keep only the rows of this one run. Since #537 a run writes one row per
                booking period, so this is a SET and not a single row

        Returns:
            DataFrame of ledger rows (empty if the ledger does not exist yet)
        """
        if not self._index.fragments():
            return pd.DataFrame(columns=LEDGER_COLUMNS)
        df = self._index.read_valid()
        if sweep_id is not None:
            df = df[df['sweep_id'] == sweep_id]
        if scenario_set_name is not None:
            df = df[df['scenario_set_name'] == scenario_set_name]
        if deployment_id is not None:
            df = df[df['deployment_id'] == deployment_id]
        if run_id is not None:
            df = df[df['run_id'] == run_id]
        return df.reset_index(drop=True)

    def read_rows(
        self,
        sweep_id: Optional[str] = None,
        scenario_set_name: Optional[str] = None,
        deployment_id: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> List[RunResultRow]:
        """
        Read the ledger as typed rows (the JSON columns parsed back to structured types).

        Args:
            sweep_id: Keep only rows of this sweep
            scenario_set_name: Keep only rows of this scenario set
            deployment_id: Keep only rows of this deployment
            run_id: Keep only the rows of this one run

        Returns:
            Typed ledger rows — what the optimization analysis + the API consume
        """
        return [self._to_row(record)
                for record in self.read(
                    sweep_id, scenario_set_name, deployment_id, run_id).to_dict('records')]

    def _to_row(self, record: Dict[str, Any]) -> RunResultRow:
        """Build a typed RunResultRow from a raw parquet record (parse the JSON columns)."""
        # Drop None/missing cells so the model's field defaults apply — a fragment from before a
        # column existed (schema evolution) leaves that column NaN → must not override the default
        # (e.g. an int field would reject None).
        data = {k: v for k, v in ((k, _none_if_missing(v)) for k, v in record.items())
                if v is not None}
        # The run names itself in a parse failure. The ledger is read as ONE table, so a
        # single malformed cell stopped every reader with a bare JSONDecodeError that said
        # nothing about WHICH row — and with 564 fragments that is a search rather than a
        # fix. The fault is still raised rather than defaulted away: a books reader that
        # silently substitutes a value for an unreadable one is worse than one that stops.
        run_id = str(record.get('run_id', '<unknown>'))
        data['worker_versions'] = _json_or(record.get('worker_versions'), {}, run_id, 'worker_versions')
        data['symbols'] = _json_or(record.get('symbols'), [], run_id, 'symbols')
        sweep_params = _json_or(record.get('sweep_params'), None, run_id, 'sweep_params')
        if sweep_params is not None:
            data['sweep_params'] = sweep_params
        data['code_stand'] = _json_or(record.get('code_stand'), None, run_id, 'code_stand')
        data['account_drawdown_periods'] = _json_or(
            record.get('account_drawdown_periods'), None, run_id, 'account_drawdown_periods')
        row = RunResultRow(**data)
        # The row of a run that measured nothing reads every figure as None: the writer leaves
        # those cells empty on purpose, and the writer before it stored a literal zero there
        # (#646). A model default must not turn either back into a number. Told apart by the
        # row's own status and currency, never by its empty cells: the fragments are read as one
        # table, so a fragment from before a column existed is empty there too.
        if row.measured_nothing():
            return row.model_copy(update=dict.fromkeys(_FIGURE_COLUMNS, None))
        return row

    def _provenance_fields(self, p: RunProvenance) -> Dict[str, Any]:
        """The shared provenance columns (identical for ok + error rows)."""
        return {
            'param_hash': p.param_hash,
            'run_id': p.run_id,
            'run_timestamp': p.run_timestamp.isoformat(),
            'sweep_id': p.sweep_id,
            'sweep_params': json.dumps(p.sweep_params, sort_keys=True) if p.sweep_params else None,
            'sweep_objective': p.sweep_objective,
            'sweep_maximize': p.sweep_maximize,
            'scenario_set_name': p.scenario_set_name,
            'app_version': p.app_version,
            'git_commit': p.git_commit,
            'git_branch': p.git_branch,
            'git_dirty': p.git_dirty,
            'decision_logic_type': p.decision_logic_type,
            'decision_version': p.decision_version,
            'worker_versions': json.dumps(p.worker_versions, sort_keys=True),
            'strategy_config_json': p.strategy_config_json,
            'symbols': json.dumps(p.symbols),
            'data_broker_type': p.data_broker_type,
            'input_plane': p.input_plane,
            'data_format_versions': p.data_format_versions,
            'data_origin_classes': p.data_origin_classes,
            'data_origin_evidence_grades': p.data_origin_evidence_grades,
            'input_files': p.input_files,
            'unstamped_input_files': p.unstamped_input_files,
            'price_bases': p.price_bases,
            'features_beyond_venue': p.features_beyond_venue,
            'deployment_id': p.deployment_id,
            'bot_id': p.bot_id,
            'profile_hash': p.profile_hash,
            # An empty cell reads back as unknown, which an empty text is not
            'run_type': p.run_type or None,
            # A parquet column holds the enum's VALUE; reading it back restores the enum.
            'orders_to': p.orders_to.value if p.orders_to else None,
            'exclusivity_violated_at': p.exclusivity_violated_at,
            'trial_count': p.trial_count,
            # A parquet column holds the enum's VALUE; reading it back restores the enum.
            'run_outcome': p.run_outcome.value if p.run_outcome else None,
            'error_count': p.error_count,
            'warning_count': p.warning_count,
            'log_warning_count': p.log_warning_count,
            'total_units': p.total_units,
            'failed_count': p.failed_count,
            'rendered_config_id': p.rendered_config_id,
            'broker_config_id': p.broker_config_id,
            'code_stand': (json.dumps(p.code_stand.model_dump(), sort_keys=True)
                           if p.code_stand is not None else None),
            'server_clock_rules': p.server_clock_rules,
            'external_warmup_timeframes': p.external_warmup_timeframes,
            # Empty at birth: the records exist, because the run that wrote this row just
            # produced them. Only `mark_records_pruned` ever fills it.
            'records_pruned_at': '',
            'recorded_at_utc': datetime.now(timezone.utc).isoformat(),
            'logic_version': RunLedgerIndex.LOGIC_VERSION,
        }

    def _row(self, p: RunProvenance, currency, run_summary: RunSummary) -> Dict[str, Any]:
        """
        A KPI row: provenance + one currency's figures (+ run-global order counts).

        `status` and `error` come from the PROVENANCE and are not hardcoded to 'ok'. A run
        that errored still produced these figures, and the row carries both — the numbers and
        the fact that the run did not finish cleanly. Hardcoding 'ok' here would hand a failed
        session to `optimization_analysis`, which admits a row into a ranking on exactly that
        column.

        Args:
            p: The run's provenance, including its status
            currency: One RunSummary currency row
            run_summary: The run's summary, for the run-global order counts

        Returns:
            The row as a column → value mapping
        """
        return {
            **self._provenance_fields(p),
            'status': p.status,
            'error': p.error,
            'currency': currency.currency,
            'net_pnl': currency.net_pnl,
            'expectancy': currency.expectancy,
            'profit_factor': currency.profit_factor,
            'win_rate': currency.win_rate,
            'account_max_drawdown': currency.account_max_drawdown,
            'max_equity': currency.max_equity,
            'account_max_drawdown_pct': currency.account_max_dd_pct,
            'unrealized_pnl': currency.unrealized_pnl,
            'final_equity': currency.final_equity,
            'open_position_count': currency.open_position_count,
            'total_fees': currency.total_fees,
            'gross_profit': currency.gross_profit,
            'gross_loss': currency.gross_loss,
            'total_trades': currency.total_trades,
            'winning_trades': currency.winning_trades,
            'losing_trades': currency.losing_trades,
            'avg_win_r': currency.avg_win_r,
            'avg_loss_r': currency.avg_loss_r,
            'r_trade_count': currency.r_trade_count,
            'r_win_count': currency.r_win_count,
            'r_loss_count': currency.r_loss_count,
            **{field_name: getattr(run_summary, field_name)
               for field_name in EXECUTION_COUNT_FIELDS},
            # Data quality the row was produced under (#433): a ranking over rows with
            # different fresh ratios compares runs that saw different signal.
            'signal_fresh_ratio': run_summary.signal_fresh_ratio,
            'tick_timespan_seconds': run_summary.tick_timespan_seconds,
            **_run_end_equity(currency),
        }

    def _period_row(
        self,
        p: RunProvenance,
        period: BookingPeriod,
        run_summary: RunSummary,
    ) -> Dict[str, Any]:
        """
        One booking period as a ledger row — the ledger entry.

        The order counts are the period's own: the executor counts every order over the run and
        over the running period in one statement, and the seal takes the period's (#476). Never
        the difference of two run totals, which would be the one measure here that silently
        looks right because it happens to be additive. A period nothing counted leaves them
        empty — "not measured", and it means it.

        Args:
            p: The run's provenance
            period: The sealed period
            run_summary: The run's summary, for the figures that belong to the RUN rather than
                to any one period

        Returns:
            The row as a column → value mapping
        """
        return {
            **self._provenance_fields(p),
            'status': p.status,
            'error': p.error,
            **period_ledger_fields(period),
            **_drawdown_period_columns(period),
            # Run-level and therefore identical on every period of this run: the data quality
            # the whole run saw, and the market time it covered, are not properties of one day.
            'signal_fresh_ratio': run_summary.signal_fresh_ratio,
            'tick_timespan_seconds': run_summary.tick_timespan_seconds,
            # The run's closing sums in this period's currency — of the run, never of the period
            **_run_end_equity(next((currency for currency in run_summary.currencies
                                    if currency.currency == period.figures.currency), None)),
        }

    def _sealed_period_row(self, p: RunProvenance, period: BookingPeriod) -> Dict[str, Any]:
        """
        One booking period as a ledger row, written while its run is still going (#476).

        Args:
            p: The run's provenance as far as its start knows it
            period: The sealed period

        Returns:
            The row as a column → value mapping, every run-end column empty
        """
        row = {**self._provenance_fields(p), **period_ledger_fields(period),
               **_drawdown_period_columns(period)}
        for column in RUN_END_COLUMNS:
            row[column] = None
        return row

    def _error_row(self, p: RunProvenance, error: str) -> Dict[str, Any]:
        """
        An error row: provenance and the failure reason, and no figure at all.

        A run that produced nothing measured nothing, so every figure column stays empty — the
        frame the row is written with leaves each column the row does not name empty. A zero
        would claim a measurement, and a fold would take it: a unit's latest final equity, a
        count that has to agree across a run's rows.

        Args:
            p: The run's provenance
            error: Why the run produced nothing

        Returns:
            The row
        """
        return {
            **self._provenance_fields(p),
            'status': 'error',
            'error': error,
            'currency': '',
        }


def _run_end_equity(currency: Optional[RunSummaryCurrency]) -> Dict[str, Any]:
    """
    The run's closing equity and starting capital in one currency, each summed over its accounts.

    Args:
        currency: The run summary's row for the currency, or None when it has none

    Returns:
        The two run-level columns, empty when the run summary holds no row for the currency
    """
    return {
        'total_final_equity': currency.total_final_equity if currency else None,
        'total_initial_balance': currency.total_initial_balance if currency else None,
    }


def period_ledger_fields(period: BookingPeriod) -> Dict[str, Any]:
    """
    One booking period's own columns — its figures and the period itself, without the run's
    provenance.

    Shared by the ledger row and the booking-periods report, which folds a unit's periods into
    its total with the SAME reductions the ledger declares: one mapping, so the two cannot come
    to describe a period differently.

    Args:
        period: The sealed period

    Returns:
        Column → value for every period-level column
    """
    f = period.figures
    return {
        'currency': f.currency,
        'net_pnl': f.net_pnl,
        'expectancy': f.expectancy,
        'profit_factor': f.profit_factor,
        'win_rate': f.win_rate,
        'account_max_drawdown': f.account_max_drawdown,
        'max_equity': f.max_equity,
        'account_max_drawdown_pct': f.account_max_dd_pct,
        'unrealized_pnl': f.unrealized_pnl,
        'final_equity': f.final_equity,
        'open_position_count': f.open_position_count,
        'total_fees': f.total_fees,
        'gross_profit': f.gross_profit,
        'gross_loss': f.gross_loss,
        'total_trades': f.total_trades,
        'winning_trades': f.winning_trades,
        'losing_trades': f.losing_trades,
        'avg_win_r': f.avg_win_r,
        'avg_loss_r': f.avg_loss_r,
        'r_trade_count': f.r_trade_count,
        'r_win_count': f.r_win_count,
        'r_loss_count': f.r_loss_count,
        'avg_mae_winners': f.avg_mae_winners,
        'avg_mae_losers': f.avg_mae_losers,
        'avg_mfe_losers': f.avg_mfe_losers,
        'largest_mae': f.largest_mae,
        'largest_mfe': f.largest_mfe,
        'avg_trade_duration_s': f.avg_trade_duration_s,
        'max_consecutive_wins': f.max_consecutive_wins,
        'max_consecutive_losses': f.max_consecutive_losses,
        # --- the period itself
        'unit_name': period.unit_name,
        'period_no': period.period_no,
        'period_opened_at': period.opened_at.isoformat(),
        'period_closed_at': period.closed_at.isoformat(),
        'period_close_reason': period.reason.value,
        'period_max_equity': period.period_max_equity,
        'period_min_equity': period.period_min_equity,
        'period_max_drawdown': period.period_max_drawdown,
        'period_tick_count': period.tick_count,
        'period_opening_equity': period.period_opening_equity,
        'period_commission_cost': period.commission_cost,
        'period_swap_cost': period.swap_cost,
        'period_spread_cost': period.spread_cost,
        'period_modelled_spread_cost': period.modelled_spread_cost,
        # --- the orders the period handled (#476): its own counts, empty where none were taken
        **{field_name: (getattr(period.execution, field_name)
                        if period.execution is not None else None)
           for field_name in EXECUTION_COUNT_FIELDS},
    }


def _drawdown_period_columns(period: BookingPeriod) -> Dict[str, Any]:
    """
    The five deepest drawdown periods a sealed period read, and when their curve began (#529), as
    ledger columns.

    Beside `period_ledger_fields` rather than in it: that mapping also builds the typed rows the
    booking-periods report folds, and those need neither the five nor a JSON text in their place.

    Args:
        period: The sealed period

    Returns:
        The two columns; the periods as JSON with their rank, None where the seal read no curve —
        an empty list is a reading, the curve never fell
    """
    periods = period.account_drawdown_periods
    return {
        'account_drawdown_periods': (
            json.dumps([{'rank': rank, **asdict(drawdown)}
                        for rank, drawdown in enumerate(periods, start=1)], sort_keys=True)
            if periods is not None else None),
        'drawdown_started_at': period.drawdown_started_at,
    }


def append_run_to_ledger(
        run_summary: RunSummary,
        provenance: Optional[RunProvenance],
        periods: Optional[List[BookingPeriod]] = None) -> None:
    """
    Append a finished run to the persistent run-results ledger (#390).

    The shared tail both pipelines use: resolves the ledger directory from app config and
    appends the run's RunSummary + provenance. No-ops when there is no provenance (an empty
    sim batch yields none). The provenance is built pipeline-side (from_batch / from_session).

    Args:
        run_summary: The run's cross-section KPI summary
        provenance: The run's provenance bundle (None → skip)
        periods: The run's booking periods, flattened across its units (#537). When present
            they ARE the rows and no aggregate row is written; when absent the run books once,
            as it always did
    """
    if provenance is None:
        return
    ledger = RunResultsLedger(Path(AppConfigManager().get_run_ledger_path()))
    ledger.append(run_summary, provenance, periods)


def _none_if_missing(value: Any) -> Any:
    """Normalize a raw parquet cell: pandas NaN → None, numpy scalar → Python native."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, 'item'):      # numpy scalar (int64/float64/bool_) → native
        return value.item()
    return value


def _json_or(value: Any, default: Any, run_id: str = '<unknown>', column: str = '') -> Any:
    """
    Parse a JSON-string column back to its structured value (default if null/empty).

    Args:
        value: The raw cell
        default: What an absent or empty cell means
        run_id: The row's run, so a failure names itself
        column: Which column failed

    Returns:
        The parsed structure, or the default
    """
    if value is None or (isinstance(value, float) and math.isnan(value)) or value == '':
        return default
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError) as exc:
        raise LedgerRowUnreadableError(run_id, column, str(exc)) from exc
