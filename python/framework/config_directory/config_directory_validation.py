"""
FiniexTestingIDE - Config Directory Validation (#554)

The deep check the directory deliberately does not make on every read: every scenario set it
lists, run through the REAL loader — cascade, structural guard and Pydantic validation — the way
a run would load it. It is an explicit command rather than part of the listing because the
loader creates directories and logs, which a listing must never do. What one file shows by itself the
listing does say, as a row's conflicts; this finds the rest, such as a wrong value type or a missing
field. A stress variant is loaded without freezing its base: validating writes no record (#674).

Parameter-schema validation is still not part of it: that runs at the start of a batch, against
the resolved components, and is where a stale parameter name surfaces.
"""

from typing import List, Optional, Set, Tuple

from python.framework.config_directory.config_directory import ConfigDirectory
from python.framework.exceptions.config_name_errors import AmbiguousConfigNameError
from python.framework.types.config_directory_types import (
    ConfigKind,
    ConfigReadStatus,
    ConfigValidationResult,
)
from python.scenario.scenario_config_loader import ScenarioConfigLoader


def validate_scenario_sets(files: Optional[List[str]] = None) -> List[ConfigValidationResult]:
    """
    Run the loader over the directory's scenario sets.

    Args:
        files: Only these — a configuration name each, or a file name where one file has it; None
            validates every scenario set the directory lists

    Returns:
        One result per file, in the directory's order; an unreadable file is a failed result
        with its read error, never an exception. So is a name asked for that no file or several
        files have, and those come first
    """
    directory = ConfigDirectory()
    listed = directory.list_configs(refresh=True).rows
    names, results = (None, []) if files is None else _names_of(directory, files)
    rows = [row for row in listed
            if row.kind in (ConfigKind.SCENARIO_SET, None)
            and (names is None or row.configuration_name in names)]
    loader = ScenarioConfigLoader()
    for row in rows:
        if row.read_status == ConfigReadStatus.UNREADABLE:
            results.append(ConfigValidationResult(
                configuration_name=row.configuration_name, ok=False, reason=row.reason))
            continue
        try:
            loaded = loader.load_config(str(directory.path_of(row.configuration_name)),
                                        freeze_base=False)
        except (ValueError, KeyError, TypeError, OSError) as error:
            # A configuration the loader refuses is the finding (§33); anything else is a defect
            # in the loader and propagates.
            results.append(ConfigValidationResult(
                configuration_name=row.configuration_name, ok=False, reason=str(error)))
            continue
        results.append(ConfigValidationResult(
            configuration_name=row.configuration_name, ok=True, scenarios=len(loaded.scenarios)))
    return results


def _names_of(directory: ConfigDirectory,
              files: List[str]) -> Tuple[Set[str], List[ConfigValidationResult]]:
    """
    The configurations asked for, and a failed result for each request that names none.

    Args:
        directory: The directory that knows the names
        files: What was asked for

    Returns:
        (their configuration names, the refusals)
    """
    names: Set[str] = set()
    refused = []
    for file in files:
        try:
            name = directory.name_of(file)
        except AmbiguousConfigNameError as error:
            refused.append(ConfigValidationResult(
                configuration_name=file, ok=False, reason=str(error)))
            continue
        if name is None:
            refused.append(ConfigValidationResult(
                configuration_name=file, ok=False, reason='no configuration file has this name'))
        else:
            names.add(name)
    return names, refused
