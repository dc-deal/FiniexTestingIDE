"""
Run-ledger index (#486) — the read shape of the run-results ledger.

One fragment per run is the right WRITE shape: parquet is immutable, so a file per run is the
lock-free append. It is the wrong READ shape — measured here, 404 fragments cost 3.29 s to open
while the same rows as a single file cost 0.008 s, and 99.6 % of that is the open rather than
the work. This index gives the read path one file without giving up the append property.

For a set-shaped store the index and the compaction COINCIDE: what a caller wants is every row,
so the derived file holds every row rather than a pointer table.
"""

import os
import time
from pathlib import Path
from typing import List, Optional

import pandas as pd

from python.framework.exceptions.store_errors import (
    LedgerFragmentVanishedError,
    StoreIndexReplacedError,
)
from python.framework.store.abstract_store_index import (
    AbstractStoreIndex,
    store_index_filename,
)
from python.framework.types.store_types import StoreId

LEDGER_INDEX_FILE = store_index_filename(StoreId.RUN_LEDGER)

# A fragment is rewritten in place when a booking period is added (#537), and on a mount where a
# replace is a delete followed by a rename a rebuild can read it in the gap. It is read again for this
# long before it counts as gone: nothing deletes a fragment, the pruner included
_FRAGMENT_REREAD_S = 1.0
_FRAGMENT_REREAD_INTERVAL_S = 0.02


class RunLedgerIndex(AbstractStoreIndex):
    """
    The union of every ledger fragment, kept as one file.

    Args:
        ledger_dir: The directory holding the per-run fragments
        columns: The ledger's canonical column set
    """

    # 3 (#497): the column is now `account_max_drawdown` and it holds a different measure
    # than the `max_drawdown` before it. Two changes in one version, because they shipped
    # together:
    #   - The MEASURE: the largest decline of the EQUITY CURVE, sampled on every TICK in
    #     both pipelines. It used to be the largest decline across CLOSED TRADES, which is
    #     one of the two things Pardo names under the one word and not the one people mean.
    #   - The NAME: `account_` says which of the three drawdowns this is — the account's,
    #     not a single trade's excursion (`mae_pnl`) and not the safety reading against a
    #     configured baseline (`SafetyConfig.max_drawdown_pct`, a threshold).
    # Fragments written before this version carry the old column name and were renamed in
    # place by `python/experiments/migrate_ledger_drawdown_column.py`; their VALUES are
    # still the old measure, so a sweep must not rank across the boundary.
    #
    # 3 → 4 (#518): six columns appended saying WHICH DATA a row was produced over. Unlike the
    # rename above this changes no existing value, so ranking across the boundary stays valid —
    # what an older fragment cannot do is answer the question at all, and it reads back as None
    # rather than as a made-up answer.
    #
    # 4 → 5 (#520 / §31c): `price_bases` appended — WHICH PRICE the bars a row was produced
    # over were rendered from. Same shape as 3 → 4: one column, no existing value changes, so
    # ranking across the boundary stays valid. It is its own column rather than part of
    # `data_format_versions` because the two answer different questions and come from
    # different archives — the format version from the tick files, the basis from the bar
    # files, which are the only ones that stamp it.
    #
    # 5 → 6 (#497): `max_equity` and `account_max_drawdown_pct` appended. The percentage is not
    # derivable from the amount and the peak — it was measured against the peak standing at the
    # time — so without the column the ledger holds a drawdown it cannot express as a share.
    # Same shape again: appended, no existing value changes.
    #
    # 6 → 7 (#497): `deployment_id` and `profile_hash` appended. The first is the join key that
    # makes a restarted live bot readable as ONE history; the second is the fingerprint over the
    # operational half of the profile, which `param_hash` deliberately does not cover — a raised
    # stop level must not read as a different strategy. Appended, no existing value changes; an
    # older fragment reads back None for both, which is honest: no live row before this version
    # ever carried a deployment.
    #
    # 7 → 8 (#390): `run_type` appended — WHICH PIPELINE wrote the row, from the same two
    # constants the run tree is laid out with. Before it, telling a backtest from a live
    # session meant reading `input_plane`, which answers a different question and is empty on
    # everything written before #518: measured 2026-09-18, 520 of 616 rows could not say what
    # they were. Backfilled where it could be resolved rather than left blank
    # (`python/experiments/backfill_ledger_run_type.py`), so this is the one appended column
    # whose older rows DO carry an answer — and the ones that could not be resolved were
    # removed rather than guessed.
    #
    # 8 → 9 (#497): `recorded_at_utc` appended — when the row was written, which is within
    # seconds of when its run ended. The ledger had no end of any kind, so the only measurable
    # gap between two sessions of a deployment ran from START to START and counted the
    # previous session's whole runtime as downtime. Appended, no existing value changes; an
    # older row reads back empty and its gap falls back to the old measure, labelled.
    # 9 → 10 (#537): `gross_profit` / `gross_loss` appended, the two halves `profit_factor` is
    # the quotient OF — without them a rate cannot be recovered from the rows it was folded out
    # of, which is what a booking journal has to do. Nine columns that used to read back a
    # measured 0.0 where nothing had been measured became nullable in the same step:
    # `final_equity` was absent on 503 of 564 fragments and read as a balance of zero.
    #
    # 10 → 11 (#32 / #537): `trial_count` appended — how many candidates a run was selected
    # from — together with `records_pruned_at` and the seventeen booking-period columns. ONE
    # version for the three because they shipped in one stretch and nothing was written between
    # them; a version per column would say the ledger changed three times when it changed once.
    #
    # Same shape as every append above: no existing value changes, so ranking across the
    # boundary stays valid, and an older fragment answers None rather than a made-up number.
    # The booking columns carry the sharper form of that: absent means "this row books no
    # period", which every row written before this version is, and it must never read as a
    # period zero.
    #
    # 12 → 13 (contract 12, the vocabulary renames of 2026-09-28): `config_snapshot` — the full
    # strategy configuration as JSON — is `strategy_config_json`, because the run index's
    # `config_snapshot` is a FILE NAME and one column name held two different things; and
    # `run_type` reads `autotrader` where it read `live`. A RENAME, unlike every step above: the
    # fragments on disk were rewritten once by `python/experiments/migrate_run_vocabulary/`, and
    # an index built before reports itself out of date.
    #
    # 13 → 14 (contract 15): `run_outcome`, `error_count`, `warning_count` and `log_warning_count`
    # appended — how a run ended and what its warnings-errors channels held, so the run list can
    # serve them from one read. An append like the ones above: an older fragment answers None.
    # 14 → 15 (contract 17): `period_opening_equity` and the period's cost split appended —
    # what a period opened with, and commission / swap / spread beside `total_fees`. An older
    # fragment answers None, which the back-fill fills where the value is exactly derivable.
    # 15 → 16 (contract 23, #362): the order counts follow the ways an order can end, and three
    # of them measure something new. `orders_submitted` replaces `orders_sent` and is NOT that
    # count under another name: closes and protective orders are counted now, and a refusal
    # before sending is not — it is `orders_denied`. `orders_executed` counts close fills too,
    # `orders_rejected` only what the venue refused. `orders_denied`, `orders_cancelled`,
    # `orders_expired`, `orders_undelivered` and `orders_unaccounted` are appended. A fragment
    # written before this version keeps `orders_executed` and `orders_rejected` under their old
    # meaning — its `logic_version` says which — and answers None for every other count,
    # `orders_submitted` included: its old counts are not re-derivable, so nothing is carried
    # over.
    # 16 → 17 (contract 23, #362): `orders_adopted` — the orders a session took over at boot
    # from a previous one — beside `orders_submitted`, which until now counted them as its own.
    # A fragment written before this version answers None for it, and its `orders_submitted`
    # still holds the adoptions.
    # 17 → 18 (contract 23, #362): `orders_to` appended — whether a run's orders went to a
    # simulator or to the venue, as its header records it. It is what lets a deployment say which
    # of its sessions traded real money, and a deployment that mixes the two is reported rather
    # than summed as one series. Appended, no existing value changes; an older fragment answers
    # None — not recorded.
    # 18 → 19 (contract 40, #476): a session books its trading days while it runs — a fragment
    # is rewritten whole at each seal, its rows leaving the run-end columns (`status`, `error`,
    # the outcome and its counts, `signal_fresh_ratio`, `tick_timespan_seconds`) empty until the
    # session's last write fills them. A day ends at its boundary instant, the move of the tick
    # that crosses it belonging to the new day, and every trading day of the market calendar
    # gets its row. `rendered_config_id`, `broker_config_id` and `period_tick_count` appended —
    # what the run ran with, and how many ticks a period applied (zero: a trading day the run
    # never heard from). An older fragment answers '' or None.
    # 19 → 20 (#625): `features_beyond_venue` appended — the order features a backtest was
    # allowed beyond what its venue's API holds. Appended, no existing value changes; an older
    # fragment reads back None, which is honest: no run before this version could declare one.
    # 20 → 21 (#559): `code_stand` appended — per repository, the code a session started on, read
    # from its header's code identity. Appended, no existing value changes; an older fragment
    # reads back None: no stand, never a change. Nothing is back-filled, because nothing needs the
    # old rows to say more.
    # 21 → 22 (contract 59, #647): `unstamped_input_files` counts the files whose origin no stamp
    # attests — evidence grade other than `stamped` — whatever their class. A fragment written
    # before this version keeps the old meaning, the files not production-and-stamped, so every
    # stamped external file counts there; its `logic_version` says which, and the sweep ranking's
    # mixed-version advisory flags a ranking over both generations. `server_clock_rules`
    # and `external_warmup_timeframes` appended; an older fragment reads them back ''. Nothing is
    # back-filled: the old count is a different measure, not a wrong one.
    # 22 → 23 (contract 62, #499): `exclusivity_violated_at` appended — when a session's start found
    # its account's declared exclusivity false on its own instrument (held over, or accepted). An
    # older fragment reads it back None: not recorded, never a clean start.
    # 23 → 24 (contract 67, #529): `account_drawdown_periods` and `drawdown_started_at` appended —
    # the five deepest drawdown periods of the account's curve at each seal, as JSON, and when that
    # curve began. Written on period rows; an older fragment reads them back None: not recorded.
    # 24 → 25 (contract 79, #582): two columns renamed, no value changes — `origin_classes` →
    # `data_origin_classes`, `origin_evidence_grades` → `data_origin_evidence_grades`. The migration
    # renames the fragments and leaves each row's `logic_version`, so a ranking over both versions
    # is reported as mixed although no measure differs.
    LOGIC_VERSION: int = 25

    def __init__(self, ledger_dir: Path, columns: List[str]):
        super().__init__(Path(ledger_dir) / LEDGER_INDEX_FILE)
        self._dir = Path(ledger_dir)
        self.COLUMNS = list(columns)

    def fragments(self) -> List[Path]:
        """
        The ledger's fragment files, index and leftovers excluded.

        Dot-files are skipped as well as the index itself: a superseded derived file left in the
        directory must never be mistaken for a run's record.

        Returns:
            Sorted fragment paths; empty when the ledger does not exist yet
        """
        if not self._dir.exists():
            return []
        return sorted(f for f in self._dir.glob('*.parquet')
                      if f.name != LEDGER_INDEX_FILE and not f.name.startswith('.'))

    def staleness_reason(self) -> Optional[str]:
        """
        Why the index may not be served.

        Two questions, and the second is the one a plain mtime rule misses: the fragments are
        append-only, so "newer than every fragment" settles freshness against the DATA — but a
        changed column set is a change in the CODE, invisible to any mtime.

        Returns:
            The reason, or None when the index is valid
        """
        code = super().staleness_reason()
        if code is not None:
            return code
        fragments = self.fragments()
        if not fragments:
            return None
        newest = max(f.stat().st_mtime_ns for f in fragments)
        if self.get_path().stat().st_mtime_ns < newest:
            return f'{len(fragments)} fragment(s) on disk, some newer than the index'
        return None

    def rebuild(self) -> int:
        """
        Rebuild the union from the fragments.

        Fragments are read INDIVIDUALLY rather than as one directory: one written before a column
        existed simply lacks it, and a directory read would collapse to a common schema and
        silently drop the newer columns. reindex pins the canonical set.

        Returns:
            How many rows the ledger holds
        """
        # The instant the READ begins, not the one the write ends at. Reading 564 fragments
        # took 3.5 s on a copy and 6.4 s on this mount, and a fragment written inside that
        # window is not in the result — while the finished file's own mtime would be NEWER
        # than it, so `staleness_reason` below would call the index fresh and the fragment
        # would stay invisible until something else forced a rebuild. Stamping the start
        # makes the mtime mean "the store as of this instant", which is what the comparison
        # already assumes, and the missed fragment shows up as stale on the next read.
        read_started_ns = time.time_ns()
        frame = self.derive()
        # The write and the date it carries are one step for every other reader
        with self.updating():
            self.write(frame)
            self._stamp(read_started_ns)
        return len(frame)

    def derive(self) -> pd.DataFrame:
        """
        The union of the fragments, computed without writing it.

        Returns:
            Every fragment's rows in the canonical columns; empty with the columns when there is none
        """
        fragments = self.fragments()
        if not fragments:
            return pd.DataFrame(columns=self.COLUMNS)
        frame = pd.concat([self._read_fragment(f) for f in fragments], ignore_index=True)
        return frame.reindex(columns=self.COLUMNS)

    @staticmethod
    def _read_fragment(path: Path) -> pd.DataFrame:
        """
        One fragment, read again for a moment when it is caught between the two halves of its replace.

        Args:
            path: The fragment

        Returns:
            Its rows
        """
        deadline = time.monotonic() + _FRAGMENT_REREAD_S
        while True:
            try:
                return pd.read_parquet(path)
            except FileNotFoundError as error:
                if time.monotonic() >= deadline:
                    raise LedgerFragmentVanishedError(path, _FRAGMENT_REREAD_S) from error
                time.sleep(_FRAGMENT_REREAD_INTERVAL_S)

    def _stamp(self, read_started_ns: int) -> None:
        """
        Date the index by when its read began.

        Args:
            read_started_ns: The instant the fragment read started
        """
        path = self.get_path()
        try:
            os.utime(path, ns=(read_started_ns, read_started_ns))
        except FileNotFoundError as error:
            raise StoreIndexReplacedError(path, 'dated after its rebuild') from error
