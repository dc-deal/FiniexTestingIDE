"""
FiniexTestingIDE - Config Directory Types (#554)

The vocabulary of the directory of every configuration that can start a run — what a file IS,
where it came from, and whether it could be read. The served models are in
`framework/types/api/directory_types.py`.
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class ConfigKind(StrEnum):
    """Which pipeline a configuration file starts."""
    SCENARIO_SET = 'scenario_set'
    AUTOTRADER_PROFILE = 'autotrader_profile'


class ConfigOrigin(StrEnum):
    """
    Where a configuration file lives — in the order a same-named file wins, highest first.

    A file the operator put in `user_configs/` shadows one in `user_algos/`, which shadows the
    shipped one in `configs/`.
    """
    USER_CONFIGS = 'user_configs'
    USER_ALGOS = 'user_algos'
    CONFIGS = 'configs'


class ConfigReadStatus(StrEnum):
    """
    Whether a file could be READ — never whether it is VALID.

    Validation happens at run start (the loader, then the pre-run phases); the directory reads
    files and says what they declare. A file being edited is `unreadable` for minutes at a time,
    and that is a state to show, never an error to raise.

    `unreadable` also covers the one fact about a file that its own bytes cannot show: its NAME is
    taken by a configuration of the other kind. A run records its configuration by file name, so
    such a file could not start a run anyone could trace — the loaders refuse it, and the row
    says why.
    """
    READABLE = 'readable'
    UNREADABLE = 'unreadable'
    # Parsed, but carries neither marker — a JSON file that is not a run configuration (an
    # analysis result beside a strategy, say). Cached so it is not read again, never served.
    NOT_A_CONFIG = 'not_a_config'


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
