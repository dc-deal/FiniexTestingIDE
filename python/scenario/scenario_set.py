"""
The scenario set as a RUNTIME object — it opens a run, it does not describe one.

`ScenarioSet` lived in `framework/types/scenario_types/` and is not a type: it takes an
`AppConfigManager`, mints a run id, creates the run directory, writes the run header, and registers
the run in the index and in the run-config store. CLAUDE.md §6
says where such a thing belongs — a bundle of runtime COLLABORATORS lives beside the code that
BUILDS it, never in `framework/types/` — and here it sits beside its loader.

**What the move bought, measured 2026-09-22 (#395).** Because it lived among the dataclasses, it
dragged the run index, the broker config, a scenario logger, the run-config store, the signal
coverage report and git into every module that only wanted the scenario listing's pure metadata
dataclass. That import cost 904 modules and 1.97 s against 232 and
0.49 s for the data half alone, and on this tree the difference is nearly all OURS: 375 of our
own files cost 13.48 ms each across the bridged mount, against 0.67 ms for a third-party module
on the container's own disk (§42).
"""

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from python.api.api_contract import API_CONTRACT_VERSION
from python.configuration.app_config_manager import AppConfigManager
from python.configuration.config_name_resolver import configuration_name
from python.framework.constants.run_layout_constants import (
    BACKTEST_GLOBAL_LOG_NAME,
    BACKTEST_SYSTEM_INFO_LOG_NAME,
    RUN_SUMMARY_LOG_NAME,
    RUN_TYPE_SIMULATION,
)
from python.framework.logging.scenario_logger import ScenarioLogger
from python.framework.logging.system_info_writer import write_system_version_parameters
from python.framework.reporting.console.config_layer_display import scenario_set_override_lines
from python.framework.reporting.io.run_header_io import data_windows_of
from python.framework.reporting.store.run_index import RunIndex
from python.framework.store.composite_definition_freeze import freeze_composite_definition
from python.framework.store.entry_members.sweep_entry_writer import SweepEntryWriter
from python.framework.store.rendered_config_layers_freeze import freeze_rendered_config_layers
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.api.report_types import ParentKind, RunHeader, RunReporting
from python.framework.types.composite_types import CompositeDocument, RunAxes
from python.framework.types.config_types.config_layer_types import ValueLayers
from python.framework.types.config_types.robustness_config_types import RobustnessConfig
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.run_origin_types import CodeIdentity, RunChannel, RunOrigin
from python.framework.types.scenario_types.scenario_set_types import (
    LoadedScenarioConfig,
    SingleScenario,
)
from python.framework.types.scenario_types.window_set_types import WindowSet
from python.framework.types.store_member_types import RunEntryMemberId, SweepEntryMemberId
from python.framework.utils.git_info_utils import get_git_commit
from python.framework.utils.run_id_utils import mint_run_id
from python.framework.utils.run_origin_builder import build_run_origin, capture_code_identity
from python.scenario.rendered_scenario_set_builder import (
    render_scenario_set,
    render_scenario_set_layers,
)


def _register_run_config(source: Path, variant_base: Optional[Path] = None) -> str:
    """
    Record which configuration this run is starting from, and return its identity.

    Never fatal. A config the store cannot register is a config the run can still execute — its
    header then names the file with an empty `config_id`, and refusing to start a backtest
    because a parquet index could not be written would be the wrong trade entirely.

    Args:
        source: The scenario set file this run was commissioned with
        variant_base: The base a variant file derives from, registered with it as one source
            (#674); None for a scenario set given as it is

    Returns:
        The registered content id, or an empty string when it could not be registered
    """
    try:
        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        entry = store.register(Path(source), RunConfigKind.SCENARIO_SET, base=variant_base)
        # Registration says the content exists; this says a RUN used it. Two steps on
        # purpose — a config listed by the finder is registered without being run.
        store.note_run(entry.config_id)
        return entry.config_id
    except (OSError, ValueError, KeyError):
        return ''


def _register_rendered_scenario_set(document: Dict[str, Any]) -> str:
    """
    Freeze what this run RUNS with, and return its identity (#547).

    Never fatal, for the same reason as the source: the run executes whether or not the store can
    be written, and its header then names no rendered document rather than an untrue one.

    Args:
        document: The rendered scenario set

    Returns:
        The registered content id, or an empty string when it could not be registered
    """
    try:
        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        entry = store.register_document(document, RunConfigKind.SCENARIO_SET_RENDERED)
        store.note_run(entry.config_id)
        return entry.config_id
    except (OSError, ValueError, KeyError):
        return ''


class ScenarioSet:
    """Self-contained scenario set with its own logging infrastructure"""

    def __init__(self, scenario_config: LoadedScenarioConfig, app_config: AppConfigManager,
                 sweep_id: Optional[str] = None, mount_only: bool = False,
                 reporting: RunReporting = RunReporting.EXPECTED,
                 channel: RunChannel = RunChannel.DIRECT):
        """
        Args:
            scenario_config: The loaded scenario set
            app_config: Application configuration
            sweep_id: When given, this set's runs nest under that sweep's directory
            mount_only: This set exists solely to BUILD A DATA MOUNT (#419), not to run. It
                writes its one log flat into the sweep directory as mount_build.log and opens
                no run directory — a shared data load is not a run, and a directory shaped like
                one is indistinguishable from a real run in the API's index. No summary logger
                either: there is no batch report to summarise
            reporting: Whether this run will be given a report coordinator. Declared here
                because only the CALLER knows — a test that stops after `orchestrator.run()`
                passes NONE, so its empty artifact list reads as intended rather than as a
                run that died before reporting (#475)
            channel: How this run was started, DECLARED by the entry point that builds it (#551)
                — `cli` from the strategy runner, `sweep` from the optimization runner. Code
                that constructs a set without saying keeps `direct`; nothing is inferred
        """

        self.scenario_set_name = scenario_config.scenario_set_name
        self._scenarios = scenario_config.scenarios
        self.config_path = scenario_config.config_path
        self.app_config = app_config
        self._generator_profiles = scenario_config.generator_profiles
        self._robustness = scenario_config.robustness or RobustnessConfig()
        self._disabled_count = scenario_config.disabled_count
        self._run_purpose = scenario_config.run_purpose
        self._features_beyond_venue = scenario_config.features_beyond_venue
        # Which set-wide declarations its file sets (#674), for the layers of its rendered document
        self._declaration_layers = scenario_config.declaration_layers
        # The base a variant run derives from (#674); its rendered document names it
        self._variant = scenario_config.variant
        self._variant_base_path = scenario_config.variant_base_path
        self._sweep_id = sweep_id

        # Where this run's logs land, from config (file_logging.run_logs) — the same paths the
        # API reads. A sweep's combinations nest under their sweep id, a standalone run does
        # not: a directory level, while the run TYPE stays `simulation` for both.
        run_logs = app_config.get_file_logging_config_object().run_logs
        self._log_root = (run_logs.sweeps / sweep_id if sweep_id
                          else Path(run_logs.simulation))

        # ScenarioSet creates its own loggers
        self._run_timestamp = datetime.now(
            timezone.utc)
        self._run_started_monotonic = time.monotonic()
        # Minted ONCE here and handed to every logger of this run — they must share a directory.
        # The owner dir is passed so a taken id is re-minted rather than silently joined.
        self._run_id = mint_run_id(self._run_timestamp, self._log_root / self.scenario_set_name)
        # Who starts it, for whom, on which installation (#551) — built BEFORE the logger creates
        # the run directory, so a broken host identity refuses the start without leaving behind a
        # directory shaped like a run that has no header. A mount build is not a run.
        origin = None if mount_only else build_run_origin(channel)
        self._run_origin: Optional[RunOrigin] = origin
        self._code_identity: Optional[CodeIdentity] = None

        self.logger = ScenarioLogger(
            scenario_set_name=self.scenario_set_name,
            scenario_name=BACKTEST_GLOBAL_LOG_NAME,
            run_timestamp=self._run_timestamp,
            run_id=self._run_id,
            log_root_override=self._log_root,
            log_member=RunEntryMemberId.BACKTEST_GLOBAL_LOG,
            run_type=RUN_TYPE_SIMULATION,
            use_global_log_level_for_console=True,
            flat_log_path=(SweepEntryWriter(self._log_root).log_path(
                SweepEntryMemberId.MOUNT_BUILD_LOG) if mount_only else None)
        )
        # The run header goes down FIRST, before anything else can fail. A mount build gets
        # none: it has no run directory, because it is not a run.
        # Only the COMMIT is needed here — `get_git_commit()` costs 68 ms where the full
        # read costs ~2.0 s, and the header has no use for branch / dirty (§42). The dirty
        # state arrives with the code identity below, and only for a run that reports (#551).
        if not mount_only and self.logger.get_log_dir() is not None:
            # Registered HERE, at the start, for the same reason the header is written here: the
            # configuration a run used is the one it STARTED with, and a file edited while the
            # run is in flight must not change what the run says it ran (#538). Registration is
            # idempotent — unchanged content writes no second copy.
            config_id = _register_run_config(self.config_path, self._variant_base_path)
            # What the run RUNS with — every default filled in — frozen at the same moment as
            # what it was given, and named by the same header (#547)
            rendered_config_id, rendered_config_layers_id = self._freeze_rendered_configuration()
            self._report_variant_base()
            # Which rules its composite keys are made under (#615), frozen at the same moment and
            # for the same reason: the definition can be edited while the run is in flight
            composite = freeze_composite_definition(CompositeDocument.SCENARIO, self.logger)
            axes = RunAxes.of_backtest()
            # Which code it runs, over EVERY scenario's strategy — a set may mix logics. Only
            # for a run that will report: the capture costs a `git status` (§42), which a
            # test that stops after the batch has no reader for. The ledger reads its
            # versions and dirty flag from here at the end instead of deriving them again, and
            # the post-run validation warns from it when the code is under no version control.
            self._code_identity = (capture_code_identity(
                [scenario.strategy_config for scenario in self._scenarios])
                if reporting == RunReporting.EXPECTED else None)
            header = RunHeader(
                run_id=self._run_id,
                start_time=self._run_timestamp,
                run_type=RUN_TYPE_SIMULATION,
                run_name=self.scenario_set_name,
                parent_id=sweep_id,
                # Written WITH the id, never after it: a parent id whose kind is unknown is a
                # row nothing can group correctly (#386).
                parent_kind=ParentKind.SWEEP if sweep_id else None,
                # The SOURCE file, not a copy in the run directory — that copy was retired
                # once the store began freezing the same content under `config_id`.
                config_snapshot=Path(self.config_path).name,
                configuration_name=configuration_name(self.config_path),
                config_id=config_id,
                rendered_config_id=rendered_config_id,
                rendered_config_layers_id=rendered_config_layers_id,
                composite_definition_id=composite.definition_id,
                composite_definition_fingerprint=composite.definition_fingerprint,
                composite_key_version=composite.key_version,
                app_version=app_config.get_version(),
                git_commit=get_git_commit(),
                reporting=reporting,
                origin=origin,
                code_identity=self._code_identity,
                # A backtest replays the archive and simulates every fill — the same two answers
                # for every simulation run, recorded so the run list needs no rule of its own.
                # Taken from the one place its keys take them from, so the two cannot part.
                ticks_from=axes.ticks_from,
                orders_to=axes.orders_to,
                data_windows=data_windows_of(self._scenarios),
                # What the run is FOR, as the set declares it (#576) — a sweep's combinations
                # inherit it with the rest of their base set.
                run_purpose=self._run_purpose,
                features_beyond_venue=self._features_beyond_venue,
                report_contract=API_CONTRACT_VERSION,
            )
            RunIndex(app_config.get_file_logging_config_object().run_index).register_run(
                header, self.logger.get_log_dir())

        # Which values one file layer sets over another (#674), at the run's start and into its
        # own log. A sweep shows its base once, so its combinations do not repeat it.
        if not mount_only and sweep_id is None:
            for line in scenario_set_override_lines(self._scenarios):
                self.logger.info(line)

        # A mount build produces no batch report, so a summary logger would only ever write its
        # own header — which is exactly what it used to do.
        self.printed_summary_logger = None if mount_only else ScenarioLogger(
            scenario_set_name=self.scenario_set_name,
            scenario_name=RUN_SUMMARY_LOG_NAME,
            run_timestamp=self._run_timestamp,
            run_id=self._run_id,
            log_root_override=self._log_root,
            log_member=RunEntryMemberId.BACKTEST_SUMMARY_LOG,
            run_type=RUN_TYPE_SIMULATION
        )

    def _freeze_rendered_configuration(self) -> Tuple[str, Optional[str]]:
        """
        Render what this run runs with and freeze it, and beside it which layer set each of its
        values, without ever failing the run for either (#547, #674).

        A scenario whose strategy cannot be rendered most likely names a component that cannot be
        resolved, and the run's validation refuses that scenario a moment later with its own
        message. The header then names no rendered document rather than an incomplete one, and
        the warning says so.

        Returns:
            The rendered document's registered content id, or an empty string; and its layers' id,
            or None where they were not frozen
        """
        try:
            document = render_scenario_set(
                self._scenarios, self._run_purpose, self._features_beyond_venue,
                self._robustness, self.app_config, variant=self._variant)
        except Exception as error:
            self.logger.warning(
                f"⚠️ Rendered configuration not frozen — this run's header names no record of what "
                f'it ran with: {error}')
            return '', None
        rendered_config_id = _register_rendered_scenario_set(document)
        if not rendered_config_id:
            return '', None
        self.logger.info(
            f'🗂️ Rendered configuration frozen as {RunConfigKind.SCENARIO_SET_RENDERED.value} '
            f'{rendered_config_id[:12]} ({len(self._scenarios)} scenarios)')
        return rendered_config_id, freeze_rendered_config_layers(
            self._trace_rendered_layers(document), rendered_config_id, self.logger)

    def _trace_rendered_layers(self, document: Dict[str, Any]) -> Optional[ValueLayers]:
        """
        Which layer set each value of the rendered document (#674), held apart from rendering it: the
        map labels values and decides nothing, so a failure to build it must not cost the record.

        Args:
            document: The rendered scenario set

        Returns:
            The layer of each value by its path in the document; None where the map failed
        """
        try:
            return render_scenario_set_layers(self._scenarios, document, self._declaration_layers)
        except Exception as error:
            self.logger.warning(
                f"⚠️ Which layer set each value of the rendered configuration could not be recorded "
                f"— this run's header names what it ran with, not where those values came from: "
                f'{type(error).__name__}: {error}')
            return None

    def _report_variant_base(self) -> None:
        """
        Say in the run's log which base a variant run derives from, and what of it could not be
        frozen (#674). A base not frozen never fails the run: its ids still stand in the rendered
        document, computed before the store was touched.
        """
        if self._variant is None:
            return
        variant = self._variant
        self.logger.info(
            f'🧪 {variant.variant_kind.spoken_name().capitalize()} of {variant.base_scenario_set} — '
            f'base {(variant.base_config_id or "—")[:12]}, rendered '
            f'{(variant.base_rendered_config_id or "—")[:12]}')
        if variant.freeze_failure:
            self.logger.warning(
                f'⚠️  The base {variant.base_scenario_set} of this variant run is not fully frozen — '
                f'{variant.freeze_failure}. Its ids stand in the rendered document; the run is not '
                f'affected.')

    def get_code_identity(self) -> Optional[CodeIdentity]:
        """
        The code this run executes, as its header recorded it (#551).

        Returns:
            The captured identity, or None for a run commissioned not to report or a mount build
        """
        return self._code_identity

    @property
    def run_id(self) -> str:
        """The identity this run is known by — directory name, artifact key, ledger column."""
        return self._run_id

    @property
    def run_origin(self) -> Optional[RunOrigin]:
        """Who started this run, for whom, on which installation (#551) — None for a mount build."""
        return self._run_origin

    @property
    def run_timestamp(self) -> datetime:
        """Expose run_timestamp for easy access"""
        return self._run_timestamp

    @property
    def run_started_monotonic(self) -> float:
        """The run's start on the monotonic clock, what a runtime on this machine is counted from."""
        return self._run_started_monotonic

    @property
    def log_root(self) -> Path:
        """The category root this run's logs land under (file_logging.run_logs)."""
        return self._log_root

    def write_scenario_system_info_log(self):
        """
        Write System Information for Performance Tracking
        """
        if self.app_config.get_logging_write_system_info():
            system_info_logger = ScenarioLogger(
                scenario_set_name=self.scenario_set_name,
                scenario_name=BACKTEST_SYSTEM_INFO_LOG_NAME,
                run_timestamp=self.logger.get_run_timestamp(),
                run_id=self._run_id,
                log_root_override=self._log_root,
                log_member=RunEntryMemberId.BACKTEST_SYSTEM_INFO_LOG,
                run_type=RUN_TYPE_SIMULATION
            )

            write_system_version_parameters(system_info_logger)
            system_info_logger.close(flush_buffer=True)

    def close_loggers(self) -> None:
        """
        Close the set's own log files — its run log and its summary — once nothing writes to them.
        A sweep builds one set per combination in one process, so a set that leaves its files open
        leaves two open files per combination.
        """
        self.logger.close()
        if self.printed_summary_logger is not None:
            self.printed_summary_logger.close()

    def get_valid_scenarios(self) -> List[SingleScenario]:
        """Get all scenarios that passed validation."""
        return [scenario for scenario in self._scenarios if scenario.is_valid()]

    def get_failed_scenarios(self) -> List[SingleScenario]:
        """Get all scenarios that passed validation."""
        return [scenario for scenario in self._scenarios if not scenario.is_valid()]

    def is_in_sweep(self) -> bool:
        """
        Whether this set is one of a sweep's: its base or one of its combinations.

        Returns:
            True when it was built with a sweep id
        """
        return self._sweep_id is not None

    def get_all_scenarios(self) -> List[SingleScenario]:
        """Get all scenarios that passed validation."""
        return self._scenarios

    def get_generator_profiles(self) -> Optional[List[WindowSet]]:
        """
        Get generator window sets for Profile Runs.

        Returns:
            List of WindowSet objects, or None for normal runs
        """
        return self._generator_profiles

    def get_disabled_count(self) -> int:
        """
        How many scenarios the set switched off — the ones the loader never handed over.

        Returns:
            The count of `enabled: false` scenarios
        """
        return self._disabled_count

    def get_robustness_config(self) -> RobustnessConfig:
        """
        Get the set-wide robustness config (#367).

        Returns:
            RobustnessConfig (a disabled default when the set has no robustness block)
        """
        return self._robustness
