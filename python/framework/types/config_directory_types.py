"""
FiniexTestingIDE - Config Directory Types (#554)

The vocabulary of the directory of every configuration that can start a run — what a file IS,
where it came from, and whether it could be read. The served models are in
`framework/types/api/directory_types.py`.
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Dict


class ConfigKind(StrEnum):
    """Which pipeline a configuration file starts."""
    SCENARIO_SET = 'scenario_set'
    AUTOTRADER_PROFILE = 'autotrader_profile'

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return CONFIG_KIND_LABELS[self]


CONFIG_KIND_LABELS: Dict[ConfigKind, str] = {
    ConfigKind.SCENARIO_SET: 'Scenario set',
    ConfigKind.AUTOTRADER_PROFILE: 'AutoTrader profile',
}


class ConfigOrigin(StrEnum):
    """
    Where a configuration file lives — in the order a same-named file wins, highest first.

    A file the operator put in `user_configs/` shadows one in `user_algos/`, which shadows the
    shipped one in `configs/`.
    """
    USER_CONFIGS = 'user_configs'
    USER_ALGOS = 'user_algos'
    CONFIGS = 'configs'

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return CONFIG_ORIGIN_LABELS[self]


CONFIG_ORIGIN_LABELS: Dict[ConfigOrigin, str] = {
    ConfigOrigin.USER_CONFIGS: 'Operator configurations',
    ConfigOrigin.USER_ALGOS: 'Operator strategies',
    ConfigOrigin.CONFIGS: 'Shipped',
}


class ConfigReadStatus(StrEnum):
    """
    Whether a file could be READ — never whether it is VALID.

    Validation happens at run start (the loader, then the pre-run phases); the directory reads
    files and says what they declare. A file being edited is `unreadable` for minutes at a time,
    and that is a state to show, never an error to raise. What a readable file holds that no run
    accepts stands beside the status, as its conflicts.

    `unreadable` also covers the one fact about a file that its own bytes cannot show: a file outside
    the project shares its NAME with another one there, so a run of it could not be told from a run
    of the other.
    """
    READABLE = 'readable'
    UNREADABLE = 'unreadable'
    # Parsed, but carries neither marker — a JSON file that is not a run configuration (an
    # analysis result beside a strategy, say). Cached so it is not read again, never served.
    NOT_A_CONFIG = 'not_a_config'

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return CONFIG_READ_STATUS_LABELS[self]


CONFIG_READ_STATUS_LABELS: Dict[ConfigReadStatus, str] = {
    ConfigReadStatus.READABLE: 'Readable',
    ConfigReadStatus.UNREADABLE: 'Unreadable',
    ConfigReadStatus.NOT_A_CONFIG: 'Not a configuration',
}


class ConfigConflictId(StrEnum):
    """
    What kind of thing in a configuration file no run accepts (#674) — a run started from the file is
    refused at its start, and the directory says so where the file is listed.
    """
    # A key nobody reads, almost always a typo
    UNKNOWN_KEY = 'unknown_key'
    # A section or a field of the wrong shape: a list where an object belongs, a required field missing
    MALFORMED_SECTION = 'malformed_section'
    # The file names a base and declares no kind of variant that can run
    VARIANT_KIND_UNKNOWN = 'variant_kind_unknown'
    # A variant changes a section its kind does not allow
    SECTION_NOT_ALLOWED = 'section_not_allowed'
    # A variant's base is itself a variant
    BASE_IS_A_VARIANT = 'base_is_a_variant'
    # A variant's base does not exist
    BASE_NOT_FOUND = 'base_not_found'
    # A variant's base is a file, but no scenario set
    BASE_NOT_A_SCENARIO_SET = 'base_not_a_scenario_set'
    # Several files fit the name a variant gives its base
    BASE_NAME_AMBIGUOUS = 'base_name_ambiguous'
    # A variant's base is found, and a run of the base would be refused itself
    BASE_REFUSED = 'base_refused'

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return CONFIG_CONFLICT_LABELS[self]


CONFIG_CONFLICT_LABELS: Dict[ConfigConflictId, str] = {
    ConfigConflictId.UNKNOWN_KEY: 'Unknown key',
    ConfigConflictId.MALFORMED_SECTION: 'Malformed section',
    ConfigConflictId.VARIANT_KIND_UNKNOWN: 'Unknown kind of variant',
    ConfigConflictId.SECTION_NOT_ALLOWED: 'Section not allowed',
    ConfigConflictId.BASE_IS_A_VARIANT: 'Base is a variant',
    ConfigConflictId.BASE_NOT_FOUND: 'Base not found',
    ConfigConflictId.BASE_NOT_A_SCENARIO_SET: 'Base is no scenario set',
    ConfigConflictId.BASE_NAME_AMBIGUOUS: 'Base name ambiguous',
    ConfigConflictId.BASE_REFUSED: 'Base refused',
}


@dataclass
class DiscoveredConfigFile:
    """
    One JSON file found by the directory's walk — only what a `stat` knows.

    Args:
        path: Where the file lives
        origin: Which root it was found under
        mtime: Its modification time, the cache key's first half
        size: Its size in bytes, the cache key's second half
    """
    path: Path
    origin: ConfigOrigin
    mtime: float
    size: int


@dataclass
class ConfigValidationResult:
    """
    One scenario set, run through the real loader — the check the directory deliberately does not
    make on every read.

    Args:
        configuration_name: Which file it is
        ok: Whether the loader accepted it
        scenarios: How many scenarios it loaded (disabled ones excluded)
        reason: The loader's refusal, '' when accepted
    """
    configuration_name: str
    ok: bool
    scenarios: int = 0
    reason: str = ''
