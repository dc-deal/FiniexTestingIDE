"""
FiniexTestingIDE - Config Directory (#554)

Every configuration file that can start a run — scenario sets and AutoTrader profiles — with what
each declares and how often it ran. One derivation that the console listing and the API both
render (§12), served from a cache so a request costs a walk and a `stat` per file, and a file is
read only when it changed.

**A read writes nothing but its own cache.** The listing it replaces froze every file it saw into
the run-config store (a RECORD), so a half-finished file being edited became a permanent
"version". Here the run-config store is not touched at all.

**A variant is joined with its base at every refresh** (`config_variant_rows`), after the cache: what it
runs is its base's to say, and the base may change while the variant's file does not (#674).

**The run figures are joined at serve time** from the run index (a run and a row name the file by the
same `configuration_name`), never cached with the row: a run that starts must show up at once,
and the file did not change because it ran.
"""

import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.config_name_resolver import configuration_name, find_configuration
from python.framework.config_directory.config_directory_builder import (
    market_type_lookup,
    read_config_file,
    read_scenarios,
)
from python.framework.config_directory.config_directory_discovery import (
    config_roots,
    discover_config_files,
)
from python.framework.config_directory.config_directory_index import ConfigDirectoryIndex
from python.framework.config_directory.config_variant_rows import ConfigVariantRows
from python.framework.constants.run_layout_constants import RUN_TYPE_AUTOTRADER, RUN_TYPE_SIMULATION
from python.framework.reporting.store.run_index import RunIndex
from python.framework.reporting.store.run_list_figures import get_run_list_figures
from python.framework.types.api.directory_types import (
    DirectoryDetailResponse,
    DirectoryListResponse,
    DirectoryRow,
)
from python.framework.types.api.report_types import RunListFigures
from python.framework.types.config_directory_types import (
    ConfigKind,
    ConfigReadStatus,
    DiscoveredConfigFile,
)
from python.framework.types.run_purpose_types import RunPurpose

# How long a refreshed directory is served before the next request walks the roots again. The
# walk is the cost — a `stat` per entry across the bridged mount (§42), ~0.2 s on this tree — so
# a page that asks twice in a breath pays it once; `refresh` skips the wait.
FRESHNESS_S = 30.0

# Which run type a configuration kind starts — how a row finds its runs in the run index.
_RUN_TYPE_OF = {ConfigKind.SCENARIO_SET: RUN_TYPE_SIMULATION,
                ConfigKind.AUTOTRADER_PROFILE: RUN_TYPE_AUTOTRADER}


@dataclass(frozen=True)
class _ServedDirectory:
    """
    One refresh of the directory.

    Args:
        rows: The served rows, with their run figures
        paths: Where each file lives, by configuration name
        scenario_files: The file each one's scenarios stand in — its own, a variant's base's; no
            entry for a variant whose base was not found
    """
    rows: List[DirectoryRow]
    paths: Dict[str, Path]
    scenario_files: Dict[str, Path]


# The last refresh per cache file, stamped on the MONOTONIC clock: when, and what it found.
_MEMO: Dict[str, Tuple[float, _ServedDirectory]] = {}


def clear_config_directory_memo() -> None:
    """Forget every served directory, so the next request walks the roots again."""
    _MEMO.clear()


def declared_run_purposes() -> Dict[str, Optional[RunPurpose]]:
    """
    What every configuration declares its runs are for, by configuration name (#576).

    The source a rebuild of the real run index hands to `RunIndex` for headers written before
    `run_purpose` existed — one function, so the run-index command, the store catalog and the
    pruner all ask the same.

    Returns:
        Configuration name → declared purpose, None for a file that cannot be read
    """
    return ConfigDirectory().declared_purposes()


def _with_shared_name(row: DirectoryRow, files: int) -> DirectoryRow:
    """
    A row whose name stands for several files, marked as unusable.

    Two files outside the data home and the project root can: their name holds no folder. So can one
    below each of the two, where both are searched.
    Judged at serve time, never cached: it is a fact about OTHER files, and a cached row is a
    function of its own file only.

    Args:
        row: The reading of one of them
        files: How many files have its name

    Returns:
        The row, `unreadable` with the reason when it is not the only one
    """
    if files == 1:
        return row
    return DirectoryRow(
        configuration_name=row.configuration_name, config_origin=row.config_origin,
        modified_at=row.modified_at, read_status=ConfigReadStatus.UNREADABLE,
        reason=f"{files} files go by the name '{row.configuration_name}', and a run of one could not "
               f'be told from a run of another — rename one, or move one that lies outside the '
               f'project below it.')


class ConfigDirectory:
    """
    The directory of every configuration file that can start a run.

    Args:
        app_config: Supplies the roots and the store paths
    """

    def __init__(self, app_config: Optional[AppConfigManager] = None):
        self._app_config = app_config or AppConfigManager()
        self._index = ConfigDirectoryIndex(Path(self._app_config.get_config_directory_path()))
        self._run_index = RunIndex(self._app_config.get_file_logging_config_object().run_index)

    def list_configs(self, refresh: bool = False) -> DirectoryListResponse:
        """
        Every configuration file, newest-changed first, with its run figures.

        Args:
            refresh: Walk the roots now instead of serving a directory younger than FRESHNESS_S

        Returns:
            The directory
        """
        rows = self._served(refresh).rows
        return DirectoryListResponse(rows=rows, count=len(rows))

    def name_of(self, reference: str) -> Optional[str]:
        """
        The configuration a command line means — for a person typing, never for the API.

        Args:
            reference: A configuration name, or a file name or the last folders of a path where one
                file fits

        Returns:
            Its configuration name, or None when there is no such file; several files that fit are
            refused with AmbiguousConfigNameError
        """
        # Without a folder it is a file name, also where a file outside the project is listed under
        # it: another file of that name makes it ambiguous, as it does for a run
        if '/' in reference and self.path_of(reference) is not None:
            return reference
        path = find_configuration(reference, config_roots(self._app_config))
        return configuration_name(path) if path is not None else None

    def detail(self, name: str) -> Optional[DirectoryDetailResponse]:
        """
        One configuration file: its row, its scenarios read fresh, and the runs started from it.

        Args:
            name: Its configuration name, as the directory lists it

        Returns:
            The detail, or None when the directory lists no such file
        """
        served = self._served(refresh=False)
        row = next((candidate for candidate in served.rows if candidate.configuration_name == name),
                   None)
        if row is None:
            return None
        scenarios = []
        if row.kind == ConfigKind.SCENARIO_SET and name in served.scenario_files:
            scenarios = read_scenarios(served.scenario_files[name], market_type_lookup())
        runs = self._runs_of(self._run_index.read(), row)
        return DirectoryDetailResponse(row=row, scenarios=scenarios,
                                       runs=list(runs['run_id']) if not runs.empty else [])

    def declared_purposes(self) -> Dict[str, Optional[RunPurpose]]:
        """
        What every configuration declares its runs are for (#576), by its name.

        The name is what a run's header records as `configuration_name`. Read from the files
        alone — no run and no ledger row is joined in, because a run-index rebuild asks this, and
        a repair path must not depend on the stores it repairs or on the ledger.

        Returns:
            Configuration name → declared purpose, a variant's being its base's; None for a file that
            cannot be read and for a variant whose base cannot, which is a file whose purpose is
            unknown and not a file that is missing
        """
        return {row.configuration_name: row.run_purpose for _, row, _ in self._read_rows()}

    def path_of(self, name: str) -> Optional[Path]:
        """
        Where a listed configuration file lives — for a caller on this machine, never served.

        Args:
            name: Its configuration name, as the directory lists it

        Returns:
            Its path, or None when the directory lists no such file
        """
        return self._served(refresh=False).paths.get(name)

    def _served(self, refresh: bool) -> _ServedDirectory:
        """
        The directory as it is served, from the memo when it is fresh enough.

        Args:
            refresh: Ignore the memo

        Returns:
            The directory
        """
        key = str(self._index.get_path())
        cached = _MEMO.get(key)
        if cached and not refresh and time.monotonic() - cached[0] < FRESHNESS_S:
            return cached[1]
        served = self._refreshed()
        _MEMO[key] = (time.monotonic(), served)
        return served

    def _refreshed(self) -> _ServedDirectory:
        """
        Walk the roots, read what changed, write the cache when anything did, join the runs.

        Returns:
            The directory, its rows newest-changed first
        """
        read = self._read_rows()
        runs = self._run_index.read()
        figures = get_run_list_figures(Path(self._app_config.get_run_ledger_path()))
        rows = [self._with_runs(row, runs, figures) for _, row, _ in read]
        rows.sort(key=lambda row: row.modified_at, reverse=True)
        return _ServedDirectory(
            rows=rows,
            paths={row.configuration_name: candidate.path for candidate, row, _ in read},
            scenario_files={row.configuration_name: path for _, row, path in read if path is not None})

    def _read_rows(self) -> List[Tuple[DiscoveredConfigFile, DirectoryRow, Optional[Path]]]:
        """
        Walk the roots, read what changed and write the cache when anything did — the rows as
        the files declare them, before any run is joined in.

        Returns:
            (file, row, the file its scenarios stand in) for every configuration the directory serves,
            one row per name
        """
        candidates = discover_config_files(self._app_config)
        cached = self._cached_rows()
        market_type_of = market_type_lookup()

        entries = []
        changed = set(cached) != {candidate.path.as_posix() for candidate in candidates}
        for candidate in candidates:
            path = candidate.path.as_posix()
            known = cached.get(path)
            if known is not None and (known[0], known[1]) == (candidate.mtime, candidate.size):
                row = known[2]
            else:
                row = read_config_file(candidate, market_type_of)
                changed = True
            entries.append((candidate, row))
        if changed:
            self._index.write(pd.DataFrame(
                [{'path': candidate.path.as_posix(), 'source_mtime': candidate.mtime,
                  'source_size': candidate.size, 'status': row.read_status.value,
                  'row_json': row.model_dump_json()} for candidate, row in entries],
                columns=ConfigDirectoryIndex.COLUMNS))

        # After the cache is written: what a variant takes from its base is never in it
        variants = ConfigVariantRows(self._app_config, entries, market_type_of)
        configurations = [(candidate, *variants.with_base(candidate, row)) for candidate, row in entries
                          if row.read_status != ConfigReadStatus.NOT_A_CONFIG]
        files = Counter(row.configuration_name for _, row, _ in configurations)
        served = {}
        for candidate, row, scenario_file in configurations:
            name = row.configuration_name
            served.setdefault(name, (candidate, _with_shared_name(row, files[name]), scenario_file))
        return list(served.values())

    def _cached_rows(self) -> Dict[str, Tuple[float, int, DirectoryRow]]:
        """
        The cache's rows, when this version of the logic wrote them.

        Returns:
            path → (mtime, size, row); empty when the cache is absent or from other logic, so
            every file is read again
        """
        if not self._index.is_current():
            return {}
        return {entry.path: (float(entry.source_mtime), int(entry.source_size),
                             DirectoryRow.model_validate_json(entry.row_json))
                for entry in self._index.read().itertuples()}

    @staticmethod
    def _runs_of(runs: pd.DataFrame, row: DirectoryRow) -> pd.DataFrame:
        """
        The runs on record started from one configuration file, newest first.

        Args:
            runs: The run index
            row: The configuration's row

        Returns:
            The matching run-index rows
        """
        # A run index written before the column names no run's file until it is rebuilt
        if runs.empty or row.kind is None or 'configuration_name' not in runs.columns:
            return runs.iloc[0:0]
        matching = runs[(runs['configuration_name'] == row.configuration_name)
                        & (runs['run_type'] == _RUN_TYPE_OF[row.kind])]
        return matching.sort_values('start_time', ascending=False)

    def _with_runs(self, row: DirectoryRow, runs: pd.DataFrame,
                   figures: Dict[str, RunListFigures]) -> DirectoryRow:
        """
        A row with its run figures joined in.

        Args:
            row: The cached row
            runs: The run index
            figures: What the run-results ledger recorded per run id — the run list's own join

        Returns:
            The row with run_count, last_run_at, last_run_id and what that run did
        """
        matching = self._runs_of(runs, row)
        if matching.empty:
            return row
        newest = matching.iloc[0]
        return row.model_copy(update={'run_count': len(matching),
                                      'last_run_at': datetime.fromisoformat(newest['start_time']),
                                      'last_run_id': str(newest['run_id']),
                                      'last_run_figures': figures.get(str(newest['run_id']))})
