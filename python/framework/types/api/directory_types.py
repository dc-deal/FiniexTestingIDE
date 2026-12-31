"""
Directory API types (#554) — every configuration that can start a run, as the API serves it.

Pydantic, because FastAPI serializes them and the console renders the same objects. The row is
what one file DECLARES, read from its raw JSON; the run figures are joined from the run index at
serve time and are never part of the cached row.
"""

from datetime import datetime
from typing import List, Optional

from python.framework.types.api.report_types import RunListFigures
from python.framework.types.config_directory_types import (
    ConfigConflictId,
    ConfigKind,
    ConfigOrigin,
    ConfigReadStatus,
)
from python.framework.types.config_types.config_variant_types import VariantKind
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.served_model import ServedModel

# What makes one directory row unique: which FILE it is, by its path below the data home or the
# project root — the name a run records under `configuration_name`. The file name alone does not:
# a real-money profile and its rehearsal may share it (#674). `kind` is an attribute of the row,
# and it is None on an unreadable one.
DIRECTORY_ROW_KEY = ['configuration_name']


class ConfigConflict(ServedModel):
    """One thing in a configuration file no run accepts."""

    conflict_id: ConfigConflictId
    """Which kind of fault in a configuration file it is. This is what a program branches on."""

    message: str
    """
    The sentence that goes with the row, for a person to read. Here it says what is wrong and where; its
    wording may change at any time.
    """


class DirectoryRow(ServedModel):
    """
    One configuration file, as far as reading it — not running it — can tell.

    A stress variant is a row of kind `scenario_set`, because the scenario-set run starts it: its name,
    description and runs are its own, and what it declares is its base's, which it runs.
    """

    kind: Optional[ConfigKind] = None
    """What a configuration file starts, a backtest or a session. Null where the file could not be read."""

    configuration_name: str
    """
    The configuration file, named by its path in the project. The last segment is the file name. A file
    outside the project has no slash in its name, and its folder is not served.
    """

    config_origin: ConfigOrigin
    """Which of the places for configurations the file lives in: shipped, or one of the operator's own."""

    read_status: ConfigReadStatus
    """
    Whether the configuration file could be read. Never whether a run would accept it: that is checked
    when a run starts. `not_a_config` marks a file the directory leaves out, so no answer holds it.
    """

    reason: Optional[str] = None
    """The reason for what the row states. Here why the file is unreadable; null for a readable one."""

    config_conflicts: List[ConfigConflict] = []
    """
    What in the file a run would be refused for, as far as reading it shows. Empty where nothing was
    found, which is no promise that a run starts.
    """

    variant_kind: Optional[VariantKind] = None
    """
    Which kind of variant the file is. Null for a file that is no variant, and for one whose kind is not
    known, which a conflict says. `sweep` is never served here: a sweep is no row of the directory.
    """

    base_configuration_name: Optional[str] = None
    """
    The scenario set a variant derives from, by its configuration name. Null for a file that is no
    variant, and for a variant whose base cannot be used, which a conflict says.
    """

    name: Optional[str] = None
    """
    The name of what the row describes. On a configuration it is the name the file declares; a variant's
    is its file name without the ending. Null where the file could not be read or declares none.
    """

    modified_at: datetime
    """When the file last changed, in UTC. A file being edited shows here."""

    scenarios_declared: int = 0
    """How many scenarios the configuration file names, switched-off ones included. A profile counts as one."""

    scenarios_enabled: int = 0
    """How many of the file's scenarios a run would execute."""

    symbols: List[str] = []
    """The symbols the row covers. On a configuration those of its enabled scenarios, each once."""

    data_broker_types: List[str] = []
    """
    The brokers whose archives the enabled scenarios read, each once. A profile's is the one its scenario
    settings name, or its own broker where they name none.
    """

    market_types: List[str] = []
    """
    The kinds of market those data brokers trade, each once: `crypto`, `forex`, or `unknown`. Unknown is one
    this server has no market type configured for.
    """

    decision_logics: List[str] = []
    """The decision logics the enabled scenarios resolve to, each once."""

    workers: List[str] = []
    """The workers of the strategy. On a configuration their types, each once."""

    bot_id: Optional[str] = None
    """The bot's declared identity. Null for a scenario set, and for a profile that declares none."""

    adapter_type: Optional[str] = None
    """How a profile reaches its broker: `mock` or `live`. Null for a scenario set."""

    dry_run_declared: Optional[bool] = None
    """
    What the profile declares for `dry_run`. Null means that it declares nothing, so the broker's own
    default applies and is resolved when the session starts; it is not false. Always null for a scenario
    set.
    """

    run_purpose: Optional[RunPurpose] = None
    """
    What a run is for, as its configuration declares it. `regular` where the file declares nothing; null
    where it could not be read.
    """

    config_description: Optional[str] = None
    """Why the configuration exists, in its own words. Markdown is allowed. Null where it has none."""

    run_count: int = 0
    """
    How many runs the row counts. On a configuration, the runs on record that were started from it; runs
    whose records were pruned no longer count.
    """

    last_run_at: Optional[datetime] = None
    """When the newest run started from the file began, in UTC. Null where none is on record."""

    last_run_id: Optional[str] = None
    """The run id of the newest run started from the file. Null where none is on record."""

    last_run_figures: Optional[RunListFigures] = None
    """
    What the newest run started from the file did, as the ledger recorded it. The same figures the run
    list carries. Null where there is no run, or the ledger holds nothing for it.
    """


class DirectoryScenario(ServedModel):
    """One scenario of a scenario set, as the file declares it after the strategy cascade."""

    name: Optional[str] = None
    """The name of what the row describes. Here the scenario's; null where the file gives it none."""

    symbol: Optional[str] = None
    """The instrument, as its broker names it. Null where the file names none."""

    data_broker_type: Optional[str] = None
    """The broker whose archive is read. Null where the file names none."""

    market_type: Optional[str] = None
    """The kind of market the broker trades. Null where the file names no broker."""

    start: Optional[str] = None
    """When the window begins. Here as the file writes it; null where it gives none."""

    end: Optional[str] = None
    """When the window ends. Here as the file writes it; null where the window is open."""

    max_ticks: Optional[int] = None
    """After how many ticks the scenario ends. Null where it runs by time."""

    enabled: bool = True
    """Whether what the row describes is switched on. A scenario that is not is never run."""

    decision_logic: Optional[str] = None
    """The decision logic the scenario resolves to. Null where the file names none."""


class DirectoryListResponse(ServedModel):
    """Every configuration file that can start a run, newest-changed first."""

    key: List[str] = DIRECTORY_ROW_KEY
    """What makes one row unique."""

    rows: List[DirectoryRow]
    """The files, newest-changed first."""

    count: int
    """How many files the answer holds."""


class DirectoryDetailResponse(ServedModel):
    """One configuration file: its row, its scenarios and the runs started from it."""

    key: List[str] = ['name']
    """What makes one of `scenarios` unique: a scenario is addressed by its name within its set."""

    row: DirectoryRow
    """The file's row, as the list serves it."""

    scenarios: List[DirectoryScenario] = []
    """
    The scenarios of a scenario set, read fresh from the file; a variant's from its base's. Empty for a
    profile and for an unreadable file.
    """

    runs: List[str] = []
    """The ids of the runs started from the file, newest first."""
