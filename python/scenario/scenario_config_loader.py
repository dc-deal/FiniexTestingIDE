"""
FiniexTestingIDE - Scenario Config System
Config Loader (FIXED: Deep copy prevents config mutation)
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from python.configuration.app_config_manager import AppConfigManager
from python.framework.bars.warmup_record_reader import read_warmup_record
from python.framework.config_directory.config_directory_discovery import is_user_owned
from python.framework.constants.scenario_set_constants import (
    SCENARIO_SET_GLOBAL_SECTIONS,
    SET_DECLARATIONS,
    VARIANT_KIND_KEY,
    VARIANT_MARKER,
)
from python.framework.logging.bootstrap_logger import get_global_logger
from python.framework.store.broker_config_freeze import read_frozen_broker_config
from python.framework.store.entry_members.run_entry_reader import RunEntryReader
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.config_directory_types import ConfigKind
from python.framework.types.config_types.autotrader_defaults_config_types import OrderGuardDefaults
from python.framework.types.config_types.backtesting_config_types import (
    DefaultScenarioExecutionConfig,
    TradeSimulatorDefaults,
)
from python.framework.types.config_types.config_layer_types import (
    ConfigLayer,
    LayeredValues,
    ValueLayers,
)
from python.framework.types.config_types.config_variant_types import (
    StressVariantSpec,
    VariantBase,
    VariantKind,
)
from python.framework.types.config_types.robustness_config_types import (
    RobustnessConfig,
    RobustnessRole,
)
from python.framework.types.market_types.warmup_history_types import WarmupHistoryRecord
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.scenario_types.scenario_set_types import (
    LoadedScenarioConfig,
    SingleScenario,
)
from python.framework.types.scenario_types.window_set_types import WindowSet
from python.framework.types.trading_env_types.order_types import OrderFeature
from python.framework.types.trading_env_types.stress_test_types import StressTestConfig
from python.framework.utils.config_merge_utils import (
    allowlist_from,
    check_unknown_keys,
    record_layer,
    validate_merged_config,
)
from python.framework.utils.declared_purpose_utils import read_declared_purpose
from python.framework.utils.file_utils import create_directory
from python.framework.utils.parameter_override_detector import ParameterOverrideDetector
from python.framework.utils.time_utils import parse_datetime
from python.framework.validators.config_name_validator import refuse_config_name_conflict
from python.framework.validators.config_variant_validator import (
    declared_variant_kind,
    refuse_disallowed_blocks,
    resolve_variant_base,
)
from python.scenario.generator.window_materializer import WindowMaterializer
from python.scenario.scenario_cascade import ScenarioCascade
from python.scenario.scenario_set_freezer import freeze_named_set
from python.scenario.scenario_set_resolver import resolve_scenario_set_path

vLog = get_global_logger()


# ============================================
# Known config keys per cascade section
# ============================================

# Derived from the schema that holds each section's defaults, so a field added there is accepted
# here without a second list to extend.
_KNOWN_EXECUTION_KEYS: frozenset = allowlist_from(DefaultScenarioExecutionConfig)
_KNOWN_TRADE_SIM_KEYS: frozenset = allowlist_from(TradeSimulatorDefaults)
_KNOWN_ORDER_GUARD_KEYS: frozenset = allowlist_from(OrderGuardDefaults)
_KNOWN_STRESS_TEST_KEYS: frozenset = allowlist_from(StressTestConfig)
# The set's own top level. `version` and `created` are the generator's provenance stamps;
# `description` and `run_purpose` say why the set exists and what its runs are for (#576). A
# misspelt `run_purpose` would otherwise read as absent — a fixture silently run as regular.
_KNOWN_SCENARIO_SET_TOP_KEYS: frozenset = frozenset({
    'scenario_set_name', 'version', 'created', 'description', 'run_purpose',
    'features_beyond_venue', 'global', 'robustness', 'scenarios',
})
# The sections `global` cascades into every scenario. Each section's own keys are checked
# against its schema; without this, a misspelt SECTION read as absent and its whole block was
# silently not applied.
_KNOWN_GLOBAL_KEYS: frozenset = SCENARIO_SET_GLOBAL_SECTIONS
# A stress variant's top level (#674): the model's fields, checked before the model so a misspelt
# key is refused in the words every other unknown key is
_KNOWN_STRESS_VARIANT_KEYS: frozenset = frozenset(StressVariantSpec.model_fields)
# The fields a rendered scenario names beside its blocks that a scenario's own entry may set (#674)
_SCENARIO_ENTRY_FIELDS = ('symbol', 'data_broker_type', 'data_sentiment_type', 'start_date', 'end_date',
                          'max_ticks', 'role')


def _declared_purpose(config: Dict[str, Any], config_path: Path) -> RunPurpose:
    """
    Read what a scenario set's runs are for, after checking its top-level keys.

    Args:
        config: The set's raw JSON
        config_path: Where it was read from — named in a refusal, and whether the user owns it

    Returns:
        What its runs are for — REGULAR when the set says nothing
    """
    check_unknown_keys(f'{config_path.name} (top level)', config, _KNOWN_SCENARIO_SET_TOP_KEYS)
    return read_declared_purpose(config, config_path.name, is_user_owned(config_path))


def _declared_features_beyond_venue(config: Dict[str, Any], config_path: Path) -> List[OrderFeature]:
    """
    Read the order features a scenario set declares its venue need not hold (#625).

    An exception, written down in the set, recorded with the run and refused by a certificate.
    Whether each name is needed at all is asked once the scenarios' logics are resolved.

    Args:
        config: The set's raw JSON
        config_path: Where it was read from — named in a refusal

    Returns:
        The declared features — empty when the set says nothing
    """
    declared = config.get('features_beyond_venue', [])
    allowed = [feature.value for feature in OrderFeature]
    unknown = [name for name in declared if name not in allowed]
    if unknown:
        raise ValueError(
            f'{config_path.name}: features_beyond_venue names {unknown}, which is not one of: '
            f'{allowed}')
    return [OrderFeature(name) for name in declared]


def _entry_field_layers(scenario_data: Dict[str, Any]) -> ValueLayers:
    """
    Which of a scenario's own fields its entry sets (#674).

    Args:
        scenario_data: The scenario's entry in the set's file

    Returns:
        The layer of each field the entry sets
    """
    layers: ValueLayers = {}
    for key in _SCENARIO_ENTRY_FIELDS:
        if key in scenario_data:
            record_layer(layers, (key,), scenario_data[key], ConfigLayer.SCENARIO)
    return layers


def _declaration_layers(config: Dict[str, Any]) -> ValueLayers:
    """
    Which set-wide declarations a scenario set's file sets (#674).

    Args:
        config: The set's file as read

    Returns:
        The layer of each value the declarations set
    """
    layers: ValueLayers = {}
    for key in SET_DECLARATIONS:
        if key in config:
            record_layer(layers, (key,), config[key], ConfigLayer.SCENARIO_SET)
    return layers


def _recorded_warmup(scenario_data: Dict[str, Any],
                     reader: Optional[RunEntryReader] = None) -> Optional[WarmupHistoryRecord]:
    """
    Read the warmup history a scenario names with `warmup_from_run` (#512).

    A backtest of a session's window starts from the bars the session started from, so the
    record must belong to the scenario's symbol.

    Args:
        scenario_data: The scenario's raw JSON
        reader: The run reader the session's records are read through — a copy of them; the
            configured one when omitted

    Returns:
        The record, or None when the scenario names no run
    """
    run_id = scenario_data.get('warmup_from_run', '')
    if not run_id:
        return None
    record = read_warmup_record(run_id, reader)
    if record.symbol != scenario_data.get('symbol'):
        raise ValueError(
            f"Scenario '{scenario_data.get('scenario_name', '')}': warmup_from_run {run_id} "
            f"recorded {record.symbol}, the scenario trades {scenario_data.get('symbol')}.")
    return record


class ScenarioConfigLoader:
    """
    Loads test scenarios from JSON config files

    FIXED (Parameter Inheritance Bug):
    Uses deep copy to prevent config mutation across scenarios
    """

    def __init__(self, records_reader: Optional[RunEntryReader] = None,
                 records_run_configs: Optional[RunConfigStore] = None):
        """
        Initialize loader with paths from AppConfigManager.

        Args:
            records_reader: Where a scenario's `warmup_from_run` is read — a copy of the session's
                records; the configured run index when omitted
            records_run_configs: Where its `broker_config_document` is read; the configured
                run-config store when omitted
        """
        self._records_reader = records_reader
        self._records_run_configs = records_run_configs
        app_config = AppConfigManager()
        self.config_path = Path(app_config.get_scenario_sets_path())
        create_directory(self.config_path, holds='the scenario sets')
        self._user_config_path = Path(app_config.get_user_scenario_sets_path())
        create_directory(self._user_config_path, holds="the user's scenario sets")
        self._user_algo_dirs = [Path(d) for d in app_config.get_user_algo_dirs()]
        # The accelerator, not a dependency: every lookup falls back to the search that was
        # always there, so a missing or empty store changes nothing but the speed (#538).
        self._store = RunConfigStore(Path(app_config.get_run_configs_path()))

    def _resolve_path(self, filename: str) -> Path:
        """
        Resolve scenario set file path.

        One line, because the rule lived here TWICE character for character and walked
        `user_algos/` on every call — 11.6 s of a 19.5 s listing (§538).

        Args:
            filename: Full path or config filename (e.g., "eurusd_3_windows.json")

        Returns:
            Resolved Path — refused when its name is also an AutoTrader profile's, because a run
            records its configuration by file name alone
        """
        path = resolve_scenario_set_path(
            filename, self._user_config_path, self._user_algo_dirs, self.config_path, self._store)
        refuse_config_name_conflict(path.name, ConfigKind.SCENARIO_SET)
        return path

    def load_config(self, config_file: str) -> LoadedScenarioConfig:
        """
        Load scenarios from JSON config file

        Args:
            config_file: Config filename (e.g., "eurusd_3_windows.json")

        Returns:
            List of SingleScenario objects
        """
        config_path = self._resolve_path(config_file)

        if not config_path.exists():
            raise FileNotFoundError(f'Config file not found: {config_path}')

        vLog.info(f'📂 Loading scenarios from: {config_path}')

        with open(config_path, 'r') as f:
            config = json.load(f)

        # A file that names a base scenario set is a variant of it (#674)
        if VARIANT_MARKER in config:
            return self._load_variant(config_path, config)

        run_purpose = _declared_purpose(config, config_path)
        features_beyond_venue = _declared_features_beyond_venue(config, config_path)

        # Parse global defaults
        global_config = config.get('global', {})
        global_strategy = global_config.get('strategy_config', {})
        global_execution = global_config.get('execution_config', {})

        # Parse global trade_simulator_config
        global_trade_simulator = global_config.get(
            'trade_simulator_config', {})

        # Parse global stress_test_config
        global_stress_test = global_config.get('stress_test_config', {})

        # Parse global order_guard config
        global_order_guard = global_config.get('order_guard', {})

        # Structural key validation — global level (pre-merge, full provenance)
        check_unknown_keys('global',                         global_config,         _KNOWN_GLOBAL_KEYS)
        check_unknown_keys('global.execution_config',        global_execution,      _KNOWN_EXECUTION_KEYS)
        check_unknown_keys('global.trade_simulator_config',  global_trade_simulator, _KNOWN_TRADE_SIM_KEYS)
        check_unknown_keys('global.order_guard',             global_order_guard,    _KNOWN_ORDER_GUARD_KEYS)
        check_unknown_keys('global.stress_test_config',      global_stress_test,    _KNOWN_STRESS_TEST_KEYS)

        # Set-wide robustness mode (#367) — top-level block, Pydantic-validated (extra='forbid').
        robustness = RobustnessConfig(**config.get('robustness', {}))

        # Get warn_on_override flag from app_config
        app_config = AppConfigManager()
        warn_on_override = app_config.should_warn_on_override()

        scenarios: List[SingleScenario] = []
        disabled_count = 0

        scenario_set_name = config.get('scenario_set_name', 'unknown')

        current_scenario_index = 0
        for scenario_data in config.get('scenarios', []):
            # `scenario_name`, not `name`: a bare name is the word with five meanings, and the
            # set itself already says `scenario_set_name`. A scenario without one is refused by
            # the name check, which says which key it looked for.
            scenario_name = scenario_data.get('scenario_name', '')
            # Filters out disabled scenarios during load
            is_enabled = scenario_data.get('enabled', True)  # Default: True
            if not is_enabled:
                disabled_count += 1
                vLog.debug(
                    f'🔻 Skipping disabled scenario: {scenario_name}')
                continue  # Skip disabled

            # Structural key validation — scenario level (pre-merge, full provenance)
            _scenario_name = scenario_name or '<unnamed>'
            check_unknown_keys(f'scenario[{_scenario_name}].execution_config',       scenario_data.get('execution_config', {}),       _KNOWN_EXECUTION_KEYS)
            check_unknown_keys(f'scenario[{_scenario_name}].trade_simulator_config', scenario_data.get('trade_simulator_config', {}), _KNOWN_TRADE_SIM_KEYS)
            check_unknown_keys(f'scenario[{_scenario_name}].order_guard',            scenario_data.get('order_guard', {}),            _KNOWN_ORDER_GUARD_KEYS)
            check_unknown_keys(f'scenario[{_scenario_name}].stress_test_config',     scenario_data.get('stress_test_config', {}),     _KNOWN_STRESS_TEST_KEYS)

            # Get app-level execution defaults (3-level cascade base)
            app_execution_defaults = app_config.get_scenario_execution_defaults_layered(ScenarioCascade.ATOMIC_KEYS)

            # Deep merge strategy config (2-level: global → scenario)
            scenario_strategy = ScenarioCascade.merge_strategy_config(
                global_strategy,
                scenario_data.get('strategy_config', {})
            )

            # Deep merge execution config (3-level: app → global → scenario)
            scenario_execution = ScenarioCascade.merge_execution_config(
                app_execution_defaults,
                global_execution,
                scenario_data.get('execution_config', {})
            )
            validate_merged_config(DefaultScenarioExecutionConfig, scenario_execution.values, f'execution_config[{_scenario_name}]')

            # Deep merge trade_simulator_config (3-level: app → global → scenario)
            app_trade_simulator_defaults = app_config.get_trade_simulator_defaults_layered(ScenarioCascade.ATOMIC_KEYS)
            scenario_trade_simulator = ScenarioCascade.merge_trade_simulator_config(
                app_trade_simulator_defaults,
                global_trade_simulator,
                scenario_data.get('trade_simulator_config', {})
            )
            validate_merged_config(TradeSimulatorDefaults, scenario_trade_simulator.values, f'trade_simulator_config[{_scenario_name}]')

            # Deep merge stress_test_config (2-level: global → scenario)
            scenario_stress_test = ScenarioCascade.merge_stress_test_config(
                global_stress_test,
                scenario_data.get('stress_test_config', {})
            )

            # Deep merge order_guard config (2-level: global → scenario)
            scenario_order_guard = ScenarioCascade.merge_order_guard_config(
                global_order_guard,
                scenario_data.get('order_guard', {})
            )
            validate_merged_config(OrderGuardDefaults, scenario_order_guard.values, f'order_guard[{_scenario_name}]')

            # ============================================
            # PARAMETER OVERRIDE DETECTION & WARNING (COMPLETE!)
            # ============================================
            ParameterOverrideDetector.detect_and_log_overrides(
                scenario_name=scenario_name,
                global_strategy=global_strategy,
                global_execution=global_execution,
                global_trade_simulator=global_trade_simulator,
                scenario_strategy=scenario_data.get('strategy_config', {}),
                scenario_execution=scenario_data.get('execution_config', {}),
                scenario_trade_simulator=scenario_data.get(
                    'trade_simulator_config', {}),
                logger=vLog,
                warn_on_override=warn_on_override
            )

            # ============================================
            # DATA SOURCE VALIDATION (REQUIRED)
            # ============================================
            # data_broker_type determines which tick/bar index to load from
            data_broker_type = scenario_data.get('data_broker_type')
            if not data_broker_type:
                raise ValueError(
                    f"Scenario '{scenario_name}' missing required field 'data_broker_type'.\n"
                    f"\n"
                    f"This field specifies which data collection to load ticks/bars from.\n"
                    f"\n"
                    f"Add to your scenario:\n"
                    f"  {{\n"
                    f"    \"scenario_name\": \"{scenario_name}\",\n"
                    f"    \"data_broker_type\": \"mt5\",  <-- ADD THIS\n"
                    f"    \"symbol\": \"{scenario_data.get('symbol', 'SYMBOL')}\",\n"
                    f"    ...\n"
                    f"  }}\n"
                    f"\n"
                    f"Available values depend on your imported data:\n"
                    f"  - \"mt5\" for MT5/MetaTrader data\n"
                    f"  - \"kraken_spot\" for Kraken crypto data\n"
                )

            scenario = SingleScenario(
                name=scenario_name,
                # important for data packages in parallel processing -> sub processes.
                scenario_index=current_scenario_index,
                symbol=scenario_data['symbol'],
                data_broker_type=data_broker_type,
                # First-class sentiment source (#429), optional — '' = no SIGNAL input
                data_sentiment_type=scenario_data.get('data_sentiment_type', ''),
                start_date=parse_datetime(scenario_data['start_date']),
                end_date=parse_datetime(scenario_data['end_date']) if scenario_data.get(
                    'end_date') else None,
                max_ticks=scenario_data.get('max_ticks'),
                strategy_config=scenario_strategy.values,
                execution_config=scenario_execution.values,
                # Add trade_simulator_config to SingleScenario
                trade_simulator_config=scenario_trade_simulator.values if scenario_trade_simulator.values else None,
                # Add stress_test_config to SingleScenario
                stress_test_config=scenario_stress_test.values if scenario_stress_test.values else None,
                # Add order_guard_config to SingleScenario
                order_guard_config=scenario_order_guard.values if scenario_order_guard.values else None,
                value_layers={
                    'strategy_config': scenario_strategy.value_layers,
                    'execution_config': scenario_execution.value_layers,
                    'trade_simulator_config': scenario_trade_simulator.value_layers,
                    'stress_test_config': scenario_stress_test.value_layers,
                    'order_guard_config': scenario_order_guard.value_layers,
                },
                field_layers=_entry_field_layers(scenario_data),
                # Per-window IS/OOS label (#367); Pydantic-style enum validation on the value.
                role=RobustnessRole(scenario_data.get('role', RobustnessRole.UNASSIGNED.value)),
                # What a backtest of a session's window reads instead of the archive's warmup
                # and the broker's file (#512); empty for every other scenario
                warmup_from_run=scenario_data.get('warmup_from_run', ''),
                broker_config_document=scenario_data.get('broker_config_document', ''),
                warmup_record=_recorded_warmup(scenario_data, self._records_reader),
                broker_config_document_content=(
                    read_frozen_broker_config(scenario_data['broker_config_document'],
                                              self._records_run_configs)
                    if scenario_data.get('broker_config_document') else None),
            )
            scenarios.append(scenario)
            current_scenario_index += 1

        if disabled_count > 0:
            vLog.debug(
                f'🔻 Filtered out {disabled_count} disabled scenario(s)')

        vLog.info(f'✅ Loaded {len(scenarios)} scenarios from {config_file}')

        for scenario in scenarios:
            scenario.features_beyond_venue = features_beyond_venue

        # ScenarioSet creates its own loggers
        return LoadedScenarioConfig(
            scenario_set_name=scenario_set_name,
            scenarios=scenarios,
            config_path=config_path,
            robustness=robustness,
            disabled_count=disabled_count,
            run_purpose=run_purpose,
            features_beyond_venue=features_beyond_venue,
            declaration_layers=_declaration_layers(config),
        )

    def find_variant_base(self, file_name: str, base_name: str) -> Path:
        """
        Find the base scenario set a variant names, by the resolver any set a run is given goes
        through, refusing a base that is a variant or no scenario set (#674).

        Args:
            file_name: The variant file's name — a sweep spec's included
            base_name: The base as the variant names it

        Returns:
            The base file's path
        """
        return resolve_variant_base(file_name, base_name, self._resolve_path)

    def _load_variant(self, config_path: Path, document: Dict[str, Any]) -> LoadedScenarioConfig:
        """
        Load a variant file: its base as the scenario set it is, with the variant laid over it (#674).

        The variant's stress test is laid over every scenario after the cascade, the way a sweep
        lays its grid values: it wins over the base's global and scenario blocks alike. The base is
        frozen as it stands before the variant touches it, so the record names the base a backtest
        of it would name. The run is named by the variant file, and its purpose is the base's.

        Args:
            config_path: The variant file
            document: Its JSON

        Returns:
            The base's scenarios with the variant applied, naming the variant file and its base
        """
        file_name = config_path.name
        kind = declared_variant_kind(document, file_name)
        if kind is VariantKind.SWEEP:
            # A file naming a base without a kind reads as a sweep spec, as it always has — so a
            # stress variant whose kind key is missing or misspelt lands here, and is told so
            raise ValueError(
                f'{file_name} names a base scenario set and declares no {VARIANT_KIND_KEY}, so it is '
                f'a sweep spec: a sweep runs with optimization_cli.py run, which expands its grid into '
                f'one run per combination. A stress variant declares '
                f'"{VARIANT_KIND_KEY}": "{VariantKind.STRESS_VARIANT.value}"')
        refuse_disallowed_blocks(file_name, kind, document)
        check_unknown_keys(f'{file_name} (top level)', document, _KNOWN_STRESS_VARIANT_KEYS)
        spec = StressVariantSpec(**document)
        check_unknown_keys(f'{file_name}.stress_test_config', spec.stress_test_config,
                           _KNOWN_STRESS_TEST_KEYS)
        base_path = self.find_variant_base(file_name, spec.base_scenario_set)
        loaded = self.load_config(str(base_path))
        frozen = freeze_named_set(loaded)
        for scenario in loaded.scenarios:
            stress_test = ScenarioCascade.apply_variant(
                LayeredValues(values=scenario.stress_test_config or {},
                              value_layers=scenario.value_layers['stress_test_config']),
                spec.stress_test_config)
            scenario.stress_test_config = stress_test.values or None
            scenario.value_layers['stress_test_config'] = stress_test.value_layers
        loaded.variant = VariantBase(
            variant_kind=kind, base_scenario_set=base_path.name, base_config_id=frozen.config_id,
            base_rendered_config_id=frozen.rendered_config_id, freeze_failure=frozen.freeze_failure)
        loaded.variant_base_path = base_path
        loaded.config_path = config_path
        loaded.scenario_set_name = config_path.stem
        vLog.info(f'🧪 {kind.spoken_name().capitalize()} {file_name} of {base_path.name} — base '
                  f'{(frozen.config_id or "—")[:12]}, rendered {(frozen.rendered_config_id or "—")[:12]}; '
                  f'its stress_test_config laid over {len(loaded.scenarios)} scenario(s)')
        return loaded

    def load_from_profiles(
        self,
        window_sets: List[WindowSet],
        scenario_set_json: str
    ) -> LoadedScenarioConfig:
        """
        Create LoadedScenarioConfig from one or more WindowSets.

        Loads global config (strategy, execution, trade_simulator) from
        the scenario set JSON, then creates one SingleScenario per window
        across all sets with globally unique scenario indices and unique
        scenario names (the per-window plumbing lives in WindowMaterializer).

        Args:
            window_sets: List of WindowSets with window definitions
            scenario_set_json: Scenario set config filename for global config

        Returns:
            LoadedScenarioConfig with merged profile-based scenarios
        """
        config_path = self._resolve_path(scenario_set_json)

        if not config_path.exists():
            raise FileNotFoundError(f'Config file not found: {config_path}')

        with open(config_path, 'r') as f:
            config = json.load(f)

        if VARIANT_MARKER in config:
            raise ValueError(
                f'{config_path.name} is a variant: a Profile Run reads its global configuration from '
                f'a scenario set — name the set it derives from, {config[VARIANT_MARKER]}')

        run_purpose = _declared_purpose(config, config_path)
        features_beyond_venue = _declared_features_beyond_venue(config, config_path)

        # Parse global defaults from scenario set
        global_config = config.get('global', {})
        global_strategy = global_config.get('strategy_config', {})
        global_execution = global_config.get('execution_config', {})
        global_trade_simulator = global_config.get('trade_simulator_config', {})
        global_stress_test = global_config.get('stress_test_config', {})
        global_order_guard = global_config.get('order_guard', {})

        # Structural key validation — global level (pre-merge, full provenance)
        check_unknown_keys('global',                         global_config,         _KNOWN_GLOBAL_KEYS)
        check_unknown_keys('global.execution_config',        global_execution,      _KNOWN_EXECUTION_KEYS)
        check_unknown_keys('global.trade_simulator_config',  global_trade_simulator, _KNOWN_TRADE_SIM_KEYS)
        check_unknown_keys('global.order_guard',             global_order_guard,    _KNOWN_ORDER_GUARD_KEYS)
        check_unknown_keys('global.stress_test_config',      global_stress_test,    _KNOWN_STRESS_TEST_KEYS)

        # Set-wide robustness mode (#367) — from the template's top-level block.
        robustness = RobustnessConfig(**config.get('robustness', {}))

        # App-level defaults for 3-tier cascade
        app_config = AppConfigManager()
        app_trade_simulator_defaults = app_config.get_trade_simulator_defaults_layered(ScenarioCascade.ATOMIC_KEYS)
        app_execution_defaults = app_config.get_scenario_execution_defaults_layered(ScenarioCascade.ATOMIC_KEYS)

        # Merge execution_config: app_defaults → global, the same base layer a scenario set's
        # scenarios get — without it a profile run never saw an override of the app's defaults
        merged_execution = ScenarioCascade.merge_execution_config(
            app_execution_defaults,
            global_execution,
            {}  # No per-scenario overrides in profile mode
        )

        # Merge trade_simulator_config: app_defaults → global (no per-scenario in profile mode)
        merged_trade_simulator = ScenarioCascade.merge_trade_simulator_config(
            app_trade_simulator_defaults,
            global_trade_simulator,
            {}  # No per-scenario overrides in profile mode
        )

        # Post-merge type validation (global level — no per-scenario overrides in profile mode)
        validate_merged_config(DefaultScenarioExecutionConfig, merged_execution.values,       'global.execution_config (profile)')
        validate_merged_config(TradeSimulatorDefaults,         merged_trade_simulator.values, 'global.trade_simulator_config (profile)')
        validate_merged_config(OrderGuardDefaults,             global_order_guard,     'global.order_guard (profile)')

        scenario_set_name = config.get('scenario_set_name', 'unknown')

        scenarios: List[SingleScenario] = []
        global_index = 0
        materializer = WindowMaterializer()

        # No per-scenario level in profile mode: each block is its global layer
        merged_strategy = ScenarioCascade.merge_strategy_config(global_strategy, {})
        merged_stress_test = ScenarioCascade.merge_stress_test_config(global_stress_test, {})
        merged_order_guard = ScenarioCascade.merge_order_guard_config(global_order_guard, {})

        for window_set in window_sets:
            set_scenarios = materializer.to_single_scenarios(
                window_set,
                global_strategy=merged_strategy,
                global_execution=merged_execution,
                merged_trade_simulator=merged_trade_simulator,
                global_stress=merged_stress_test,
                global_order_guard=merged_order_guard,
                robustness=robustness,
                start_index=global_index,
            )
            scenarios.extend(set_scenarios)
            global_index += len(set_scenarios)

            vLog.info(
                f'✅ Loaded {window_set.block_count} blocks from profile '
                f'({window_set.mode}, {window_set.symbol})'
            )

        vLog.info(
            f'✅ Created {len(scenarios)} scenarios from '
            f'{len(window_sets)} profile(s)'
        )

        for scenario in scenarios:
            scenario.features_beyond_venue = features_beyond_venue

        return LoadedScenarioConfig(
            scenario_set_name=scenario_set_name,
            scenarios=scenarios,
            config_path=config_path,
            generator_profiles=window_sets,
            robustness=robustness,
            run_purpose=run_purpose,
            features_beyond_venue=features_beyond_venue,
            declaration_layers=_declaration_layers(config),
        )
