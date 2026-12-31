"""
SignalIndexManager - Fast signal-parquet selection via a metadata index (#429).

Mirrors TickIndexManager for the signal data source: one processed parquet per source file
covers all symbols (row per (collected_msc, symbol) + an envelope sentinel row), so a scanned
file is registered under EACH real symbol it carries. Keyed by data_sentiment_type
(= the archive's pipeline_id) instead of broker_type.

Storage: Parquet (flat table). Memory: {data_sentiment_type: {symbol: [entries]}}.
"""

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from python.configuration.app_config_manager import AppConfigManager
from python.data_management.index.index_entry_times import entry_time_bounds
from python.framework.logging.abstract_logger import AbstractLogger
from python.framework.logging.bootstrap_logger import get_global_logger
from python.framework.store.abstract_store_index import store_index_filename
from python.framework.types.signal_data_types import SIGNAL_ENVELOPE_SYMBOL, SignalParquetColumn
from python.framework.types.store_types import StoreId
from python.framework.utils.atomic_file_utils import write_file_atomic

vLog = get_global_logger()


# The version of the index's own SCHEMA — bumped whenever a column is added or its meaning
# changes. `needs_rebuild()` compares mtimes alone, so an index written before a new column
# existed stays "valid" and keeps serving rows without it. The field was already being written
# and read by nothing; giving it a read path is what makes a column addition safe to deploy.
# The proper mechanism is `AbstractStoreIndex.LOGIC_VERSION`, which this legacy manager does not
# have — adopting it is #583's, and this is the stopgap until then.
INDEX_SCHEMA_VERSION = b'1.1'


def _present(parquet_file: Path, columns: List[str]) -> List[str]:
    """
    Narrow a wanted column list to what this file actually carries.

    A parquet written before the origin columns existed is still perfectly readable, and only a
    re-import gives it those columns. Until then the scan must not fail on their absence — an
    index that refuses to build is worse than one that reports `unknown`.

    Args:
        parquet_file: The file about to be read
        columns: The columns the scan would like to read

    Returns:
        Those of them the file carries, in the order given
    """
    have = set(pq.read_schema(parquet_file).names)
    return [name for name in columns if name in have]


def _uniform(df: pd.DataFrame, column: str, absent: str) -> str:
    """
    The one value a whole file carries in a column, or `absent` when its rows disagree.

    Disagreement is not averaged and not majority-voted. An index entry describes a FILE, so a
    file holding two answers has no single answer, and saying so is the only honest reading.

    Args:
        df: The scanned rows
        column: The column to collapse to one value
        absent: What to report when the column is missing or the rows disagree

    Returns:
        The single value, else `absent`
    """
    if column not in df.columns:
        return absent
    values = {str(value) for value in df[column].dropna().unique()}
    return values.pop() if len(values) == 1 else absent


# The producer's envelope vocabulary. `other` is not decoration: the status is a free string
# on the wire, so a value we have never seen has to land somewhere visible rather than be
# dropped into a total that then disagrees with the file.
_STATUS_BUCKETS = ('success', 'partial', 'error')
_STATUS_OTHER = 'other'


def _status_counts(df: pd.DataFrame, symbols: List[str]) -> Dict[str, Dict[str, int]]:
    """
    Per symbol, how many of its rows came from an envelope of each status.

    The question this answers is not bookkeeping: a symbol's rows from `partial` and `error`
    envelopes are the ones a consumer resolves to a substituted neutral result, and until
    this existed that count could only be had by reading every parquet by hand.

    Args:
        df: The scanned rows, including the envelope sentinel rows
        symbols: The real symbols in this file, sentinel excluded

    Returns:
        symbol -> bucket -> count; every bucket present, zeros included, so a reader never
        has to distinguish "none" from "not measured"
    """
    empty = {bucket: 0 for bucket in (*_STATUS_BUCKETS, _STATUS_OTHER)}
    if SignalParquetColumn.STATUS.value not in df.columns:
        return {symbol: dict(empty) for symbol in symbols}

    status = df[SignalParquetColumn.STATUS.value].fillna(_STATUS_OTHER).astype(str)
    bucket = status.where(status.isin(_STATUS_BUCKETS), _STATUS_OTHER)
    grouped = df.groupby([df[SignalParquetColumn.SYMBOL.value], bucket]).size()

    counts = {symbol: dict(empty) for symbol in symbols}
    for (symbol, name), value in grouped.items():
        if symbol in counts:
            counts[symbol][name] = int(value)
    return counts


class SignalIndexManager:
    """
    Manages the signal parquet index for fast time-based file selection.

    Storage: Parquet (flat table)
    Memory: Nested dict {data_sentiment_type: {symbol: [entries]}}
    """

    # One naming rule for every index (#486): <store_id>_index.parquet. No dot —
    # a store index is not a hidden file, and two of the seven used to be.
    INDEX_FILE_PARQUET = store_index_filename(StoreId.SIGNALS)

    def __init__(self, logger: AbstractLogger = vLog, data_dir: Optional[str] = None):
        """
        Args:
            logger: Logger instance
            data_dir: Signal parquet root (default: <data_processed>/signals)
        """
        self.logger = logger
        self._app_config = AppConfigManager()
        self.data_dir = Path(data_dir) if data_dir else (
            Path(self._app_config.get_data_processed_path()) / 'signals')

        self.index_file = self.data_dir / self.INDEX_FILE_PARQUET

        # {data_sentiment_type: {symbol: [entries]}}
        self.index: Dict[str, Dict[str, List[Dict]]] = {}
        # The files the last scan could not read (see get_unreadable_files)
        self._unreadable_files: List[str] = []
        self.logger.info('📡 Signal Index Manager initialized.')

    # =========================================================================
    # INDEX BUILDING
    # =========================================================================

    def build_index(self, force_rebuild: bool = False, check_stale: bool = False,
                    on_file_scanned: Optional[Callable[[int, int], None]] = None) -> None:
        """
        Build or load the index from the signal parquet files.

        Args:
            force_rebuild: Force complete rebuild, ignore an existing index
            check_stale: Rebuild only if newer parquet files exist (filesystem scan)
            on_file_scanned: Called with (file number, file count) for each file a rebuild scans
        """
        # An index written under an older schema is rebuilt regardless of mtimes: its
        # rows are complete for the columns that existed then and silently missing the
        # ones added since.
        if not force_rebuild and self.index_file.exists() and self._schema_outdated():
            self.logger.info(
                '🔄 The signal index was written under an older schema — rebuilding')
            force_rebuild = True

        if not force_rebuild and self.index_file.exists():
            if not check_stale:
                self._load_index()
                self.logger.info(
                    f'📡 Loaded existing signal index ({len(self.index)} sources)')
                return
            if not self.needs_rebuild():
                self._load_index()
                self.logger.info(
                    f'📡 Loaded existing signal index ({len(self.index)} sources)')
                return

        self.logger.info('🔍 Scanning signal parquet files...')
        start_time = time.monotonic()

        parquet_files = self._parquet_files()
        if not parquet_files:
            self.logger.warning(f'No signal parquet found in {self.data_dir}')
            self.index = {}
            return

        unreadable: List[str] = []
        for file_no, parquet_file in enumerate(parquet_files, 1):
            if on_file_scanned is not None:
                on_file_scanned(file_no, len(parquet_files))
            try:
                base = self._scan_file(parquet_file)
                sentiment_type = base['data_sentiment_type']
                symbols = base.pop('symbols')
                symbol_row_counts = base.pop('symbol_row_counts')
                symbol_status_counts = base.pop('symbol_status_counts')

                for symbol in symbols:
                    status = symbol_status_counts[symbol]
                    entry = {**base, 'symbol': symbol,
                             'row_count': symbol_row_counts[symbol],
                             'rows_success': status['success'],
                             'rows_partial': status['partial'],
                             'rows_error': status['error'],
                             'rows_other': status['other']}
                    self.index.setdefault(sentiment_type, {}).setdefault(
                        symbol, []).append(entry)
            except Exception as e:
                self.logger.warning(
                    f'Failed to index {parquet_file.name}: {e}')
                unreadable.append(f'{parquet_file.name}: {e}')
        self._unreadable_files = unreadable

        for sentiment_type in self.index:
            for symbol in self.index[sentiment_type]:
                self.index[sentiment_type][symbol].sort(
                    key=lambda x: x['start_time'])

        self._save_index()

        elapsed = time.monotonic() - start_time
        total_files = sum(
            len(files)
            for st in self.index.values()
            for files in st.values()
        )
        self.logger.info(
            f'✅ Signal index built: {total_files} file-entries across '
            f'{len(self.index)} sources in {elapsed:.2f}s'
        )

    def get_unreadable_files(self) -> List[str]:
        """
        The files the last scan could not read — each one is missing from the index, which
        announces nothing on its own, so a caller counts them.

        Returns:
            One 'filename: error' entry per file; empty when the scan read every file, or
            when the index was loaded instead of scanned
        """
        return list(self._unreadable_files)

    def _parquet_files(self) -> List[Path]:
        """Signal parquet files (<pipeline_id>/*.parquet — excludes the index file at root)."""
        return sorted(self.data_dir.glob('*/*.parquet'))

    def _scan_file(self, parquet_file: Path) -> Dict:
        """
        Scan one signal parquet: its data_sentiment_type, real symbols, and collected_msc
        range. The whole-file range is used per symbol — the envelope sentinel rows keep
        every symbol resolvable across the full window.

        Every count says its own GRAIN in its name, because one column called `row_count`
        carrying a file-wide number on a per-symbol row is how a coverage figure came out
        8.5x too high. `row_count` and the `rows_*` breakdown are that SYMBOL's rows in this
        file and may be summed; `envelope_count` is the FILE's and may not.

        The status breakdown is what makes the pair readable rather than merely correct: a
        symbol's rows against the file's envelopes says how often the producer actually
        scored it, and the `partial` / `error` split says why it did not.
        """
        cols = [
            SignalParquetColumn.COLLECTED_MSC.value,
            SignalParquetColumn.SYMBOL.value,
            SignalParquetColumn.STATUS.value,
            SignalParquetColumn.PIPELINE_ID.value,
            SignalParquetColumn.ORIGIN_INSTANCE_ID.value,
            SignalParquetColumn.ORIGIN_CLASS.value,
            SignalParquetColumn.ORIGIN_EVIDENCE.value,
        ]
        df = pd.read_parquet(parquet_file, columns=_present(parquet_file, cols))

        pipeline_col = df[SignalParquetColumn.PIPELINE_ID.value]
        sentiment_type = str(pipeline_col.iloc[0]) if len(
            pipeline_col) else parquet_file.parent.name

        msc = df[SignalParquetColumn.COLLECTED_MSC.value]
        start_time = datetime.fromtimestamp(int(msc.min()) / 1000.0, tz=timezone.utc)
        end_time = datetime.fromtimestamp(int(msc.max()) / 1000.0, tz=timezone.utc)

        symbol_series = df[SignalParquetColumn.SYMBOL.value]
        symbols = sorted(set(symbol_series.unique()) - {SIGNAL_ENVELOPE_SYMBOL})
        symbol_row_counts = symbol_series.value_counts()

        # One sentinel row per envelope, so counting them IS the envelope count — and it is
        # the only row a file is guaranteed to carry for a moment at which the producer
        # scored no symbol at all.
        envelope_count = int((symbol_series == SIGNAL_ENVELOPE_SYMBOL).sum())
        status_counts = _status_counts(df, symbols)

        file_size_mb = round(parquet_file.stat().st_size / (1024 * 1024), 4)

        return {
            'file': parquet_file.name,
            'path': str(parquet_file.absolute()),
            'data_sentiment_type': sentiment_type,
            'symbols': symbols,
            'symbol_row_counts': {s: int(symbol_row_counts[s]) for s in symbols},
            'symbol_status_counts': status_counts,
            'envelope_count': envelope_count,
            'start_time': start_time.isoformat(),
            'end_time': end_time.isoformat(),
            'file_size_mb': file_size_mb,
            # Read back from the stamp, never re-resolved. Collapsed per FILE because an index
            # entry is per file while the stamp is per envelope — and a file whose envelopes
            # disagree is collapsed to `unknown` rather than to either answer, because a
            # producer that re-minted mid-bucket wrote part of it under an identity nobody has
            # adjudicated. Conservative on purpose: the weakest element governs admissibility.
            'origin_instance_id': _uniform(
                df, SignalParquetColumn.ORIGIN_INSTANCE_ID.value, ''),
            'origin_class': _uniform(
                df, SignalParquetColumn.ORIGIN_CLASS.value, 'unknown'),
            'origin_evidence': _uniform(
                df, SignalParquetColumn.ORIGIN_EVIDENCE.value, 'unknown'),
        }

    def needs_rebuild(self) -> bool:
        """True if any signal parquet is newer than the index."""
        if not self.index_file.exists():
            return True

        index_mtime = self.index_file.stat().st_mtime
        parquet_files = self._parquet_files()
        if parquet_files:
            newest_parquet = max(f.stat().st_mtime for f in parquet_files)
            if newest_parquet > index_mtime:
                self.logger.info(
                    '📋 Signal index outdated - newer parquet files found')
                return True
        return False

    # =========================================================================
    # FILE SELECTION
    # =========================================================================

    def get_relevant_files(
        self,
        data_sentiment_type: str,
        symbol: str,
        start_date: datetime,
        end_date: datetime
    ) -> List[Path]:
        """
        Find the signal parquet files covering [start_date, end_date] for one
        (data_sentiment_type, symbol) — PLUS the preceding file when needed.

        The preceding file is part of the contract, not an optimization: a SIGNAL
        worker resolves the nearest snapshot at or before the tick, so the FIRST
        tick needs a snapshot that already exists. That snapshot usually lives in
        the previous bucket — a window starting at a day boundary would otherwise
        run blind until the first snapshot of its own day. It mirrors the live
        contract, where the AutoTrader pulls the producer's last known signal at
        startup regardless of when it was determined.

        Only added when no overlapping file already begins at or before
        start_date; a window opening inside a file needs no predecessor.

        Args:
            data_sentiment_type: Source identity (= pipeline_id)
            symbol: Trading symbol
            start_date: Range start (UTC)
            end_date: Range end (UTC)

        Returns:
            Overlapping parquet paths in chronological order, preceded by the
            carrier of the last pre-start snapshot where one is needed (empty if
            the source/symbol is unknown)
        """
        return [Path(entry['path']) for entry in self.get_relevant_entries(
            data_sentiment_type, symbol, start_date, end_date)]

    def get_relevant_entries(
        self,
        data_sentiment_type: str,
        symbol: str,
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """
        The same selection as `get_relevant_files`, as INDEX ENTRIES.

        Split out rather than duplicated because two questions are asked of one
        selection — which files to read, and what their provenance resolved to — and
        the predecessor rule above is subtle enough that a second copy of it would
        eventually answer a different question than the first.

        Args:
            data_sentiment_type: Source identity (= pipeline_id)
            symbol: Trading symbol
            start_date: Range start (UTC)
            end_date: Range end (UTC)

        Returns:
            The selected index entries, in the same order the paths come back in
        """
        if data_sentiment_type not in self.index:
            self.logger.warning(
                f"Sentiment source '{data_sentiment_type}' not found in signal index")
            return []

        if symbol not in self.index[data_sentiment_type]:
            self.logger.warning(
                f"Symbol '{symbol}' not found in signal index for "
                f"source '{data_sentiment_type}'")
            return []

        relevant = []
        covers_start = False
        preceding: Optional[Dict] = None

        entries = self.index[data_sentiment_type][symbol]
        starts, ends = entry_time_bounds(entries)
        for entry, file_start, file_end in zip(entries, starts, ends):
            if file_start <= end_date and file_end >= start_date:
                relevant.append(entry)
                if file_start <= start_date:
                    covers_start = True
            elif file_end < start_date:
                # Entries are sorted by start_time — the last one to land here is
                # the immediate predecessor.
                preceding = entry

        if not covers_start and preceding is not None:
            relevant.insert(0, preceding)

        return relevant

    # =========================================================================
    # INDEX PERSISTENCE - PARQUET FORMAT
    # =========================================================================

    def _save_index(self) -> None:
        """Save the index to a flat parquet table."""
        rows = []
        for sentiment_type, symbols in self.index.items():
            for symbol, entries in symbols.items():
                for entry in entries:
                    rows.append({
                        'data_sentiment_type': sentiment_type,
                        'symbol': symbol,
                        'file': entry['file'],
                        'path': entry['path'],
                        'start_time': pd.to_datetime(entry['start_time']),
                        'end_time': pd.to_datetime(entry['end_time']),
                        'row_count': entry['row_count'],
                        'rows_success': entry['rows_success'],
                        'rows_partial': entry['rows_partial'],
                        'rows_error': entry['rows_error'],
                        'rows_other': entry['rows_other'],
                        'envelope_count': entry['envelope_count'],
                        'file_size_mb': entry['file_size_mb'],
                        'origin_instance_id': entry.get('origin_instance_id', ''),
                        'origin_class': entry.get('origin_class', 'unknown'),
                        'origin_evidence': entry.get('origin_evidence', 'unknown'),
                    })

        columns = [
            'data_sentiment_type', 'symbol', 'file', 'path',
            'start_time', 'end_time', 'row_count',
            'rows_success', 'rows_partial', 'rows_error', 'rows_other',
            'envelope_count', 'file_size_mb',
            'origin_instance_id', 'origin_class', 'origin_evidence',
        ]
        df = pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)

        metadata = {
            b'created_at': datetime.now(timezone.utc).isoformat().encode(),
            b'data_dir': str(self.data_dir).encode(),
            b'index_version': INDEX_SCHEMA_VERSION,
        }
        table = pa.Table.from_pandas(df)
        table = table.replace_schema_metadata({**table.schema.metadata, **metadata})
        # Replaced whole, so a reader never opens half an index (#632)
        write_file_atomic(self.index_file, lambda temporary: pq.write_table(table, temporary),
                          StoreId.SIGNALS)
        self.logger.debug(f'💾 Signal index saved to {self.index_file}')

    def _schema_outdated(self) -> bool:
        """
        Whether the index on disk was written under an older schema version.

        An unreadable or unstamped index counts as outdated: every index written before the
        field had a read path is exactly the one whose columns cannot be trusted.

        Returns:
            True when the stored version differs from the current one
        """
        try:
            stored = pq.read_schema(self.index_file).metadata or {}
        except Exception:
            return True
        return stored.get(b'index_version') != INDEX_SCHEMA_VERSION

    def load_index(self) -> None:
        """
        Load the index as it stands, for a reader that must not write one: `build_index` renews an
        outdated index, this never does.
        """
        self._load_index()

    def _load_index(self) -> None:
        """Load the index from parquet into the nested dict."""
        try:
            # Straight to Python records, as the tick index reads: every backtest batch loads
            # this index, and a Series built per row cost 0.4 s over 4,201 rows (2026-10-15)
            records = pq.read_table(self.index_file).to_pylist()
            self.index = self._records_to_nested_dict(records)
        except Exception as e:
            self.logger.warning(f'Failed to load signal index: {e}')
            self.index = {}

    def _records_to_nested_dict(self, records: List[Dict]) -> Dict[str, Dict[str, List[Dict]]]:
        """
        Convert the index's flat rows to the nested dict structure.

        Args:
            records: One dict per index row, as the parquet file holds it

        Returns:
            data_sentiment_type → symbol → entries, each list sorted by start time
        """
        result: Dict[str, Dict[str, List[Dict]]] = {}
        for row in records:
            sentiment_type = row['data_sentiment_type']
            symbol = row['symbol']
            entry = {
                'file': row['file'],
                'path': row['path'],
                'symbol': symbol,
                'data_sentiment_type': sentiment_type,
                'start_time': row['start_time'].isoformat() if pd.notna(row['start_time']) else None,
                'end_time': row['end_time'].isoformat() if pd.notna(row['end_time']) else None,
                'row_count': int(row['row_count']),
                'rows_success': int(row.get('rows_success', 0)),
                'rows_partial': int(row.get('rows_partial', 0)),
                'rows_error': int(row.get('rows_error', 0)),
                'rows_other': int(row.get('rows_other', 0)),
                'envelope_count': int(row.get('envelope_count', 0)),
                'file_size_mb': float(row['file_size_mb']),
                'origin_instance_id': row.get('origin_instance_id', ''),
                'origin_class': row.get('origin_class', 'unknown'),
                'origin_evidence': row.get('origin_evidence', 'unknown'),
            }
            result.setdefault(sentiment_type, {}).setdefault(symbol, []).append(entry)

        for sentiment_type in result:
            for symbol in result[sentiment_type]:
                result[sentiment_type][symbol].sort(
                    key=lambda x: x['start_time'] or '')
        return result

    # =========================================================================
    # COVERAGE + UTILITY
    # =========================================================================

    def get_symbol_file_coverage(self, data_sentiment_type: str, symbol: str) -> Dict:
        """Coverage statistics for one (data_sentiment_type, symbol)."""
        if data_sentiment_type not in self.index:
            return {}
        if symbol not in self.index[data_sentiment_type]:
            return {}

        entries = self.index[data_sentiment_type][symbol]
        return {
            'num_files': len(entries),
            'total_rows': sum(e['row_count'] for e in entries),
            'total_size_mb': round(sum(e['file_size_mb'] for e in entries), 4),
            'start_time': entries[0]['start_time'],
            'end_time': entries[-1]['end_time'],
            'files': [e['file'] for e in entries],
        }

    def list_symbols(self, data_sentiment_type: Optional[str] = None) -> List[str]:
        """List available symbols (optionally for one source)."""
        if data_sentiment_type:
            if data_sentiment_type not in self.index:
                return []
            return sorted(self.index[data_sentiment_type].keys())

        all_symbols = set()
        for st in self.index:
            all_symbols.update(self.index[st].keys())
        return sorted(all_symbols)

    def list_sentiment_types(self) -> List[str]:
        """List available signal sources (data_sentiment_type keys)."""
        return sorted(self.index.keys())

    def print_summary(self) -> None:
        """Print an index summary grouped by data_sentiment_type."""
        print('\n' + '=' * 60)
        print('📡 Signal Index Summary')
        print('=' * 60)

        if not self.index:
            print('   (empty signal index)')
            return

        for sentiment_type in sorted(self.index.keys()):
            print(f'\n📂 {sentiment_type}:')
            for symbol in sorted(self.index[sentiment_type].keys()):
                coverage = self.get_symbol_file_coverage(sentiment_type, symbol)
                print(f'   {symbol}:')
                print(f"      Files:  {coverage['num_files']}")
                print(f"      Rows:   {coverage['total_rows']:,}")
                print(f"      Range:  {coverage['start_time'][:10]} → {coverage['end_time'][:10]}")

        print('=' * 60 + '\n')
