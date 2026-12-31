"""
FiniexTestingIDE - Config Variant Rows (#674)

A stress variant's row joined with the scenario set it derives from: what the variant runs is what
its base declares, and a base nobody can run is the variant's conflict too.

Joined at every refresh and never cached. The base may be edited, deleted or joined by a second file
of its name while the variant's own file does not move, so a cached join would answer for a tree that
is gone. It costs a look-up among the files the walk just found; the folder of the shipped sweep specs,
which the walk leaves out, is read once more and only where a base was not found.
"""

from pathlib import Path
from typing import List, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.config_name_resolver import find_configuration
from python.configuration.optimization_config_loader import SWEEPS_DIR
from python.framework.config_directory.config_directory_builder import (
    MarketTypeOf,
    read_config_file,
)
from python.framework.config_directory.config_directory_discovery import (
    json_files_under,
    scenario_set_roots,
)
from python.framework.exceptions.config_conflict_errors import ConfigConflictError
from python.framework.types.api.directory_types import ConfigConflict, DirectoryRow
from python.framework.types.config_directory_types import (
    ConfigConflictId,
    ConfigReadStatus,
    DiscoveredConfigFile,
)
from python.framework.validators.config_variant_validator import resolve_variant_base

# What a variant runs is its base's: the row fields it takes from the base's row
_FIELDS_OF_THE_BASE = ('scenarios_declared', 'scenarios_enabled', 'symbols', 'data_broker_types',
                       'market_types', 'decision_logics', 'workers', 'run_purpose')


class ConfigVariantRows:
    """
    Joins the variants among the files of one walk with their bases.

    Args:
        app_config: Supplies the folders a base is searched in
        entries: Every file the walk found, with its own reading
        market_type_of: Broker type → market type, for a base outside the walk
    """

    def __init__(self, app_config: AppConfigManager,
                 entries: List[Tuple[DiscoveredConfigFile, DirectoryRow]], market_type_of: MarketTypeOf):
        self._roots = scenario_set_roots(app_config)
        self._files = [candidate.path for candidate, _ in entries]
        self._rows = {candidate.path.absolute(): row for candidate, row in entries}
        self._market_type_of = market_type_of

    def with_base(self, candidate: DiscoveredConfigFile,
                  row: DirectoryRow) -> Tuple[DirectoryRow, Optional[Path]]:
        """
        A row with what its base declares, where it is a variant's.

        Args:
            candidate: The file
            row: Its own reading

        Returns:
            (the row, the file its scenarios stand in) — a variant whose base cannot be used has none,
            and a conflict saying why
        """
        reference = row.base_configuration_name
        if reference is None:
            return row, candidate.path
        file_name = candidate.path.name
        try:
            base_path = resolve_variant_base(file_name, reference, self._resolve_set,
                                             self._resolve_sweep)
        except ConfigConflictError as error:
            return self._refused(row, error.conflict_id, str(error), base_name=None), None
        base = self._row_of(base_path, candidate)
        joined = row.model_copy(update={
            'base_configuration_name': base.configuration_name,
            **{field: getattr(base, field) for field in _FIELDS_OF_THE_BASE}})
        reason = base.reason if base.read_status == ConfigReadStatus.UNREADABLE else None
        if reason is None and base.config_conflicts:
            reason = base.config_conflicts[0].message
        if reason is not None:
            joined = self._refused(
                joined, ConfigConflictId.BASE_REFUSED,
                f'{file_name} derives from {base.configuration_name}, and a run of that is refused: '
                f'{reason}', base_name=base.configuration_name)
        return joined, base_path

    def _resolve_set(self, reference: str) -> Path:
        """
        The scenario set a reference means, among the files the walk found.

        Args:
            reference: The base as the variant names it

        Returns:
            Its path, existing or not
        """
        return (find_configuration(reference, self._roots, files=self._files)
                or self._roots[-1] / reference)

    def _resolve_sweep(self, reference: str) -> Path:
        """
        The sweep spec a reference means, so a sweep named as a base is refused for what it is.

        Args:
            reference: The base as the variant names it

        Returns:
            Its path, existing or not
        """
        return (find_configuration(reference, [*self._roots, SWEEPS_DIR],
                                   files=[*self._files, *json_files_under(SWEEPS_DIR)])
                or SWEEPS_DIR / reference)

    def _row_of(self, base_path: Path, variant: DiscoveredConfigFile) -> DirectoryRow:
        """
        The base's own reading.

        Args:
            base_path: The base
            variant: The file that names it

        Returns:
            Its row, from this walk; read now for a base that lies outside every folder it covers
        """
        known = self._rows.get(base_path.absolute())
        if known is not None:
            return known
        stat = base_path.stat()
        return read_config_file(
            DiscoveredConfigFile(path=base_path, origin=variant.origin, mtime=stat.st_mtime,
                                 size=stat.st_size), self._market_type_of)

    @staticmethod
    def _refused(row: DirectoryRow, conflict_id: ConfigConflictId, message: str,
                 base_name: Optional[str]) -> DirectoryRow:
        """
        A variant's row with one more conflict.

        Args:
            row: The row
            conflict_id: The kind of conflict
            message: What is wrong
            base_name: The base's configuration name, None when it cannot be used as one

        Returns:
            The row
        """
        return row.model_copy(update={
            'base_configuration_name': base_name,
            'config_conflicts': [*row.config_conflicts,
                                 ConfigConflict(conflict_id=conflict_id, message=message)]})
