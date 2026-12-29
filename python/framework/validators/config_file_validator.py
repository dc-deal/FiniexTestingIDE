"""
FiniexTestingIDE - Config File Validator (#674)

What ONE configuration file shows by itself: which keys each of its sections may hold, and what a
variant file may say. Without its base, without the defaults below it and without loading it, so the
loaders and the configuration directory ask the same question of the same file. A loader stops at the
first refusal; the directory collects them and shows them where the file is listed.

Here, not in the loaders: the directory must not load a file to list it. Which base a variant names
is a question about OTHER files, and stands in `config_variant_validator`.
"""

import dataclasses
from functools import lru_cache
from typing import (
    Any,
    Dict,
    FrozenSet,
    Iterable,
    Iterator,
    List,
    Optional,
    Tuple,
    get_args,
    get_origin,
    get_type_hints,
)

from pydantic import BaseModel, ValidationError

from python.framework.constants.scenario_set_constants import (
    SCENARIO_SET_GLOBAL_SECTIONS,
    SWEEP_GRID_KEY,
    VARIANT_KIND_KEY,
    VARIANT_MARKER,
)
from python.framework.exceptions.config_conflict_errors import ConfigConflictError
from python.framework.types.api.directory_types import ConfigConflict
from python.framework.types.autotrader_types.autotrader_config_types import (
    AutoTraderConfig,
    DeploymentConfig,
)
from python.framework.types.config_directory_types import ConfigConflictId
from python.framework.types.config_types.autotrader_defaults_config_types import (
    ApiMonitorConfig,
    AutotraderExecutionDefaults,
    CapitalDefaults,
    ClippingMonitorDefaults,
    ColdStartDefaults,
    DisplayDefaults,
    DriftAuditConfig,
    IndicatorSeriesDefaults,
    OrderGuardDefaults,
    ReconciliationDefaults,
    SafetyConfig,
    SessionEndDefaults,
    ShutdownDefaults,
    StateFramesDefaults,
    StatePersistenceDefaults,
    StorageDefaults,
    TickSourceConfig,
)
from python.framework.types.config_types.backtesting_config_types import (
    DefaultScenarioExecutionConfig,
    TradeSimulatorDefaults,
)
from python.framework.types.config_types.config_variant_types import StressVariantSpec, VariantKind
from python.framework.types.config_types.operator_alerts_config_types import OperatorAlertsConfig
from python.framework.types.config_types.robustness_config_types import RobustnessConfig
from python.framework.types.config_types.scenario_settings_config_types import (
    ScenarioSettingsConfig,
)
from python.framework.types.trading_env_types.order_types import OrderFeature
from python.framework.types.trading_env_types.stress_test_types import StressTestConfig
from python.framework.utils.config_check_utils import (
    allowlist_from,
    check_unknown_keys,
    without_meta_keys,
)

# (where it stands, what stands there, the keys it may hold)
KeySection = Tuple[str, Any, FrozenSet[str]]

# ============================================
# Known keys per section — derived from the schema that holds each section's defaults, so a field
# added there is accepted here without a second list to extend
# ============================================

# The set's own top level. `version` and `created` are the generator's provenance stamps;
# `description` and `run_purpose` say why the set exists and what its runs are for (#576). A
# misspelt `run_purpose` would otherwise read as absent — a fixture silently run as regular.
_KNOWN_SCENARIO_SET_TOP_KEYS: FrozenSet[str] = frozenset({
    'scenario_set_name', 'version', 'created', 'description', 'run_purpose',
    'features_beyond_venue', 'global', 'robustness', 'scenarios',
})
# The checked blocks of `global` and of a scenario's entry. `strategy_config` is not among them: its
# keys are the components' own, checked against their schemas at the start of a batch.
_SCENARIO_BLOCKS: Dict[str, type] = {
    'execution_config': DefaultScenarioExecutionConfig,
    'trade_simulator_config': TradeSimulatorDefaults,
    'order_guard': OrderGuardDefaults,
    'stress_test_config': StressTestConfig,
}
# The fields a rendered scenario names beside its blocks that a scenario's own entry may set
SCENARIO_ENTRY_FIELDS = ('symbol', 'data_broker_type', 'data_sentiment_type', 'start_date', 'end_date',
                         'max_ticks', 'role')
# A scenario's entry. A misspelt block here read as absent: the scenario ran without it, and nothing
# said so.
_KNOWN_SCENARIO_ENTRY_KEYS: FrozenSet[str] = (
    frozenset(SCENARIO_ENTRY_FIELDS) | SCENARIO_SET_GLOBAL_SECTIONS
    | {'scenario_name', 'enabled', 'description', 'warmup_from_run', 'broker_config_document'})

# A profile's top level: the model's fields without where the configuration came from (`config_path`,
# `value_layers`, `replaced_values`), which must NOT appear in profile JSON. `description` (#576) is a
# key with no field: it is served by the configuration directory from the file itself, and nothing
# that runs reads it.
_KNOWN_PROFILE_TOP_KEYS: FrozenSet[str] = (
    (allowlist_from(AutoTraderConfig) - AutoTraderConfig.SOURCE_PROVENANCE) | {'description'})
_PROFILE_BLOCKS: Dict[str, type] = {
    'execution': AutotraderExecutionDefaults,
    'clipping_monitor': ClippingMonitorDefaults,
    'display': DisplayDefaults,
    'safety': SafetyConfig,
    'order_guard': OrderGuardDefaults,
    'drift_audit': DriftAuditConfig,
    'reconciliation': ReconciliationDefaults,
    'api_monitor': ApiMonitorConfig,
    'state_persistence': StatePersistenceDefaults,
    'state_frames': StateFramesDefaults,
    'indicator_series': IndicatorSeriesDefaults,
    'cold_start': ColdStartDefaults,
    'session_end': SessionEndDefaults,
    'shutdown': ShutdownDefaults,
    'storage': StorageDefaults,
    'operator_alerts': OperatorAlertsConfig,
    'capital': CapitalDefaults,
    'deployment': DeploymentConfig,
    'tick_source': TickSourceConfig,
    'scenario_settings': ScenarioSettingsConfig,
}


def scenario_set_sections(document: Dict[str, Any], file_name: str) -> Iterator[KeySection]:
    """
    The sections of a scenario set above its scenarios.

    Args:
        document: The set's JSON
        file_name: Its name, for a refusal

    Yields:
        Each section with the keys it may hold
    """
    yield f'{file_name} (top level)', document, _KNOWN_SCENARIO_SET_TOP_KEYS
    if 'robustness' in document:
        yield from _schema_sections('robustness', document['robustness'], RobustnessConfig)
    if 'global' in document:
        yield 'global', document['global'], SCENARIO_SET_GLOBAL_SECTIONS
        yield from _blocks_of('global', document['global'], _SCENARIO_BLOCKS)


def scenario_entry_sections(entry: Dict[str, Any]) -> Iterator[KeySection]:
    """
    The sections of one scenario's entry.

    Args:
        entry: The scenario's entry in its set

    Yields:
        Each section with the keys it may hold
    """
    location = f"scenario[{entry.get('scenario_name') or '<unnamed>'}]"
    yield location, entry, _KNOWN_SCENARIO_ENTRY_KEYS
    yield from _blocks_of(location, entry, _SCENARIO_BLOCKS)


def profile_sections(profile: Dict[str, Any]) -> Iterator[KeySection]:
    """
    The sections of an AutoTrader profile.

    Args:
        profile: The profile — its file as written, or merged with the defaults below it

    Yields:
        Each section with the keys it may hold
    """
    yield 'profile (top level)', profile, _KNOWN_PROFILE_TOP_KEYS
    # `scenario_settings` may be null: no backtest settings
    yield from _blocks_of('', {key: value for key, value in profile.items()
                               if key != 'scenario_settings' or value is not None}, _PROFILE_BLOCKS)
    settings = profile.get('scenario_settings')
    # A plain dict to its model, so the schema cannot name what it holds
    if isinstance(settings, dict) and settings.get('stress_test_config') is not None:
        yield from _schema_sections('scenario_settings.stress_test_config',
                                    settings['stress_test_config'], StressTestConfig)


def refuse_unknown_keys(sections: Iterable[KeySection]) -> None:
    """
    Refuse the first section that holds a key nobody reads — a loader's check (C1).

    Args:
        sections: The sections to check
    """
    for location, values, known in sections:
        check_unknown_keys(location, values, known)


def scenario_set_conflicts(document: Dict[str, Any], file_name: str) -> List[ConfigConflict]:
    """
    Every conflict a scenario set's file shows by itself.

    Args:
        document: The set's JSON, its `scenarios` a list of objects
        file_name: Its name

    Returns:
        One conflict per section refused; a disabled scenario is not judged, as no run reads it
    """
    conflicts = _refusals(scenario_set_sections(document, file_name))
    try:
        declared_features_beyond_venue(document, file_name)
    except ConfigConflictError as error:
        conflicts.append(ConfigConflict(conflict_id=error.conflict_id, message=str(error)))
    for entry in document.get('scenarios') or []:
        if entry.get('enabled', True):
            conflicts += _refusals(scenario_entry_sections(entry))
    return conflicts


def profile_conflicts(profile: Dict[str, Any]) -> List[ConfigConflict]:
    """
    Every conflict an AutoTrader profile's file shows by itself.

    Args:
        profile: The profile's JSON

    Returns:
        One conflict per section refused
    """
    return _refusals(profile_sections(profile))


def declared_features_beyond_venue(document: Dict[str, Any], file_name: str) -> List[OrderFeature]:
    """
    Read the order features a scenario set declares its venue need not hold (#625).

    An exception, written down in the set, recorded with the run and refused by a certificate.
    Whether each name is needed at all is asked once the scenarios' logics are resolved.

    Args:
        document: The set's JSON
        file_name: Its name, for the refusal

    Returns:
        The declared features — empty when the set says nothing
    """
    declared = document.get('features_beyond_venue', [])
    allowed = [feature.value for feature in OrderFeature]
    if not isinstance(declared, list):
        raise ConfigConflictError(ConfigConflictId.MALFORMED_SECTION,
                                  f'{file_name}: features_beyond_venue is not a list of: {allowed}')
    unknown = [name for name in declared if name not in allowed]
    if unknown:
        raise ConfigConflictError(
            ConfigConflictId.MALFORMED_SECTION,
            f'{file_name}: features_beyond_venue names {unknown}, which is not one of: {allowed}')
    return [OrderFeature(name) for name in declared]


def is_sweep_spec(document: Dict[str, Any]) -> bool:
    """
    Whether a file is a sweep spec: it names a base and a grid, and declares no kind.

    Args:
        document: The file's JSON

    Returns:
        True for a sweep spec; False for a variant whose kind is missing or misspelt, which has no
        grid
    """
    return (VARIANT_MARKER in document and document.get(VARIANT_KIND_KEY) is None
            and SWEEP_GRID_KEY in document)


def declared_variant_kind(document: Dict[str, Any], file_name: str) -> VariantKind:
    """
    The kind a variant file declares — a sweep where it declares none, as a sweep spec never did.

    Args:
        document: The variant file's JSON
        file_name: Its name, for the refusal

    Returns:
        The declared kind
    """
    declared = document.get(VARIANT_KIND_KEY)
    if declared is None:
        return VariantKind.SWEEP
    try:
        return VariantKind(declared)
    except ValueError:
        raise ConfigConflictError(
            ConfigConflictId.VARIANT_KIND_UNKNOWN,
            f"{file_name}: {VARIANT_KIND_KEY} '{declared}' is not one of: "
            f'{[kind.value for kind in VariantKind]}') from None


def refuse_disallowed_blocks(file_name: str, kind: VariantKind, document: Dict[str, Any]) -> None:
    """
    Refuse a variant that changes a section its kind does not allow (C4).

    Only the sections a scenario set cascades are judged here; any other unknown key is the unknown-
    key check's to refuse.

    Args:
        file_name: The variant file's name
        kind: Its kind
        document: Its JSON
    """
    allowed = kind.allowed_blocks()
    changed = sorted(key for key in document
                     if key in SCENARIO_SET_GLOBAL_SECTIONS and key not in allowed)
    if changed:
        raise ConfigConflictError(
            ConfigConflictId.SECTION_NOT_ALLOWED,
            f'{file_name} ({kind.value}) changes {", ".join(changed)} — a {kind.spoken_name()} may '
            f'change {", ".join(sorted(allowed))} only')


def read_stress_variant(document: Dict[str, Any], file_name: str) -> StressVariantSpec:
    """
    Read a stress variant's file, refusing the first thing in it no run accepts.

    Args:
        document: The variant file's JSON
        file_name: Its name, for the refusal

    Returns:
        The variant
    """
    kind = declared_variant_kind(document, file_name)
    if kind is VariantKind.SWEEP:
        # A file naming a base without a kind reads as a sweep spec, as it always has — so a
        # stress variant whose kind key is missing or misspelt lands here, and is told so
        raise ConfigConflictError(
            ConfigConflictId.VARIANT_KIND_UNKNOWN,
            f'{file_name} names a base scenario set and declares no {VARIANT_KIND_KEY}, so it is '
            f'a sweep spec: a sweep runs with optimization_cli.py run, which expands its grid into '
            f'one run per combination. A stress variant declares '
            f'"{VARIANT_KIND_KEY}": "{VariantKind.STRESS_VARIANT.value}"'
            if document.get(VARIANT_KIND_KEY) is None else
            f'{file_name} declares "{VARIANT_KIND_KEY}": "{VariantKind.SWEEP.value}" — a sweep spec '
            f'declares no kind, and runs with optimization_cli.py run')
    refuse_disallowed_blocks(file_name, kind, document)
    check_unknown_keys(f'{file_name} (top level)', document, frozenset(StressVariantSpec.model_fields))
    try:
        spec = StressVariantSpec(**without_meta_keys(document))
    except ValidationError as error:
        # The model's own text runs over several lines and names a web page per field
        reasons = '; '.join(f"{'.'.join(str(part) for part in entry['loc'])}: {entry['msg']}"
                            for entry in error.errors())
        raise ConfigConflictError(ConfigConflictId.MALFORMED_SECTION, f'{file_name}: {reasons}') from None
    refuse_unknown_keys(_schema_sections(f'{file_name}.stress_test_config', spec.stress_test_config,
                                         StressTestConfig))
    return spec


def _blocks_of(location: str, parent: Any, blocks: Dict[str, type]) -> Iterator[KeySection]:
    """
    The blocks one section holds, and the sections inside each.

    Args:
        location: Where the section stands; '' for a file's top level
        parent: The section — one that is no object holds none, and is refused itself
        blocks: The schema per block name

    Yields:
        Each block the section holds, with the keys it may hold
    """
    if not isinstance(parent, dict):
        return
    for name, schema in blocks.items():
        if name in parent:
            yield from _schema_sections(f'{location}.{name}' if location else name, parent[name], schema)


def _schema_sections(location: str, values: Any, schema: type) -> Iterator[KeySection]:
    """
    A section and every section inside it, as deep as its schema goes — a key misspelt two levels down
    is lost as silently as one at the top.

    Args:
        location: Where the section stands
        values: What stands there
        schema: The model or dataclass that holds its defaults

    Yields:
        Each section with the keys it may hold
    """
    yield location, values, allowlist_from(schema)
    if not isinstance(values, dict):
        return
    for name, (inner, holder) in _inner_schemas(schema).items():
        value = values.get(name)
        # Null is the schema's to judge: some of these may be null
        if value is None:
            continue
        if holder is None:
            yield from _schema_sections(f'{location}.{name}', value, inner)
        elif holder is dict and isinstance(value, dict):
            for key, entry in value.items():
                yield from _schema_sections(f'{location}.{name}.{key}', entry, inner)
        elif holder is list and isinstance(value, list):
            for position, entry in enumerate(value):
                yield from _schema_sections(f'{location}.{name}[{position}]', entry, inner)


@lru_cache(maxsize=None)
def _inner_schemas(schema: type) -> Dict[str, Tuple[type, Optional[type]]]:
    """
    The fields of a schema that hold a schema of their own.

    Args:
        schema: A Pydantic model or a dataclass

    Returns:
        Field name → (the inner schema, what holds it: None for the field itself, `list` or `dict`
        for a field with many)
    """
    inner = {}
    hints = get_type_hints(schema)
    for name in allowlist_from(schema):
        hint = hints[name]
        holder = get_origin(hint) if get_origin(hint) in (list, dict) else None
        for candidate in get_args(hint) or (hint,):
            if isinstance(candidate, type) and (
                    issubclass(candidate, BaseModel) or dataclasses.is_dataclass(candidate)):
                inner[name] = (candidate, holder)
    return inner


def _refusals(sections: Iterable[KeySection]) -> List[ConfigConflict]:
    """
    What the unknown-key check refuses, section by section.

    Args:
        sections: The sections to check

    Returns:
        One conflict per refused section
    """
    conflicts = []
    for section in sections:
        try:
            refuse_unknown_keys([section])
        except ConfigConflictError as error:
            conflicts.append(ConfigConflict(conflict_id=error.conflict_id, message=str(error)))
    return conflicts
