"""
FiniexTestingIDE - AutoTrader Config Loader
Loads AutoTraderConfig from JSON file.
"""

import json
from pathlib import Path
from typing import Any, Dict, FrozenSet, Optional

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.cascade.config_merge_walk import merge_layer, record_layer
from python.framework.config_directory.config_directory_discovery import is_user_owned
from python.framework.types.autotrader_types.autotrader_config_types import (
    AdapterType,
    AutoTraderConfig,
    DeploymentConfig,
)
from python.framework.types.config_directory_types import ConfigKind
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
from python.framework.types.config_types.config_layer_types import ConfigLayer
from python.framework.types.config_types.operator_alerts_config_types import OperatorAlertsConfig
from python.framework.types.config_types.performance_tracking_config_types import (
    AutoTraderPerformanceTrackingConfig,
)
from python.framework.types.config_types.scenario_settings_config_types import (
    ScenarioSettingsConfig,
)
from python.framework.utils.config_check_utils import (
    allowlist_from,
    check_unknown_keys,
    without_meta_keys,
)
from python.framework.utils.declared_purpose_utils import read_declared_purpose
from python.framework.validators.adapter_wiring_validator import (
    refuse_live_adapter_on_replayed_ticks,
)
from python.framework.validators.config_name_validator import refuse_config_name_conflict

# ============================================
# Known config keys per profile section
# ============================================
# Derived directly from the backing schema classes — single source of truth.
# Adding a field to a Pydantic model or @dataclass automatically extends the
# allowlist; no parallel hardcoded list to forget. Mixed support for both
# Pydantic BaseModel (model_fields) and @dataclass (dataclasses.fields).

# Top-level fields include where the configuration came from (`config_path`, `value_layers`,
# `replaced_values`), which must NOT appear in profile JSON. Filter them out so the allowlist
# matches the JSON surface.
# `description` (#576) is a key with no field: it is checked on load and served by the
# configuration directory from the file itself, and nothing that runs reads it.
_KNOWN_PROFILE_TOP_KEYS: frozenset = (
    (allowlist_from(AutoTraderConfig) - AutoTraderConfig.SOURCE_PROVENANCE) | {'description'}
)

# The keys the profile cascade replaces entirely — each is one value, set by one layer (#649)
PROFILE_ATOMIC_KEYS: FrozenSet[str] = frozenset({'balances'})
_KNOWN_EXECUTION_KEYS: frozenset            = allowlist_from(AutotraderExecutionDefaults)
_KNOWN_CLIPPING_KEYS: frozenset             = allowlist_from(ClippingMonitorDefaults)
_KNOWN_DISPLAY_KEYS: frozenset              = allowlist_from(DisplayDefaults)
_KNOWN_SAFETY_KEYS: frozenset               = allowlist_from(SafetyConfig)
_KNOWN_ORDER_GUARD_KEYS: frozenset          = allowlist_from(OrderGuardDefaults)
_KNOWN_DRIFT_AUDIT_KEYS: frozenset          = allowlist_from(DriftAuditConfig)
_KNOWN_RECONCILIATION_KEYS: frozenset       = allowlist_from(ReconciliationDefaults)
_KNOWN_API_MONITOR_KEYS: frozenset          = allowlist_from(ApiMonitorConfig)
_KNOWN_STATE_PERSISTENCE_KEYS: frozenset    = allowlist_from(StatePersistenceDefaults)
_KNOWN_STATE_FRAMES_KEYS: frozenset         = allowlist_from(StateFramesDefaults)
_KNOWN_INDICATOR_SERIES_KEYS: frozenset     = allowlist_from(IndicatorSeriesDefaults)
_KNOWN_COLD_START_KEYS: frozenset           = allowlist_from(ColdStartDefaults)
_KNOWN_SESSION_END_KEYS: frozenset          = allowlist_from(SessionEndDefaults)
_KNOWN_SHUTDOWN_KEYS: frozenset             = allowlist_from(ShutdownDefaults)
_KNOWN_STORAGE_KEYS: frozenset              = allowlist_from(StorageDefaults)
_KNOWN_OPERATOR_ALERTS_KEYS: frozenset      = allowlist_from(OperatorAlertsConfig)
_KNOWN_CAPITAL_KEYS: frozenset              = allowlist_from(CapitalDefaults)
_KNOWN_DEPLOYMENT_KEYS: frozenset           = allowlist_from(DeploymentConfig)
_KNOWN_PERFORMANCE_TRACKING_KEYS: frozenset = allowlist_from(AutoTraderPerformanceTrackingConfig)
_KNOWN_TICK_SOURCE_KEYS: frozenset          = allowlist_from(TickSourceConfig)
_KNOWN_SCENARIO_SETTINGS_KEYS: frozenset    = allowlist_from(ScenarioSettingsConfig)


def _block(raw: Dict[str, Any], **overrides: Any) -> Dict[str, Any]:
    """
    The keyword arguments for one config block, built from its raw section.

    Two things happen here that every block needs and no block should repeat. The
    documentation-only keys are dropped: `check_unknown_keys` deliberately ALLOWS `_comment`
    (it is how a config file explains itself), and the two blocks that are still dataclasses
    rather than Pydantic models would raise a bare TypeError naming an argument the operator
    never thinks of as one. And the values resolved before construction — the mock
    auto-disables — ride on top rather than forcing a second, denser call shape.

    Args:
        raw: The block's raw section from the merged profile
        overrides: Values decided by the loader, applied over the raw ones

    Returns:
        The keyword arguments, ready to splat into the block's model
    """
    return {**without_meta_keys(raw), **overrides}

def load_autotrader_config(config_path: str) -> AutoTraderConfig:
    """
    Load AutoTraderConfig from JSON file.

    Args:
        config_path: Path to autotrader_config.json

    Returns:
        AutoTraderConfig instance
    """
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f'AutoTrader config not found: {config_path}')
    # A run records its configuration by file name alone — a scenario set of the same name would
    # make every record of this session ambiguous.
    refuse_config_name_conflict(path.name, ConfigKind.AUTOTRADER_PROFILE)

    with open(path, 'r') as f:
        raw_profile_only = json.load(f)

    # Capture pre-merge provenance signals — needed by the mock auto-disable
    # logic below. After merge_layer() injects app_config defaults, the merged
    # `raw` can no longer distinguish between "profile explicitly set X" and
    # "X came from app_config defaults". Resolve those checks here against
    # the untouched profile dict.
    profile_explicitly_set_drift_enabled = (
        'enabled' in raw_profile_only.get('drift_audit', {})
    )
    profile_explicitly_set_reconciliation_enabled = (
        'enabled' in raw_profile_only.get('reconciliation', {})
    )
    profile_explicitly_set_api_monitor_enabled = (
        'enabled' in raw_profile_only.get('api_monitor', {})
    )
    profile_explicitly_set_state_persistence_enabled = (
        'enabled' in raw_profile_only.get('state_persistence', {})
    )

    # Cascade: app_config.autotrader defaults → profile (profile wins), each value's layer kept
    merged = merge_layer(AppConfigManager().get_autotrader_defaults_layered(PROFILE_ATOMIC_KEYS),
                         raw_profile_only, ConfigLayer.PROFILE, atomic_keys=PROFILE_ATOMIC_KEYS)
    raw = merged.values
    value_layers = merged.value_layers
    replaced_values = dict(merged.replaced)

    # Parse nested config sections
    scenario_settings_raw = raw.get('scenario_settings', None)
    tick_source_raw = raw.get('tick_source', {})
    execution_raw = raw.get('execution', {})
    clipping_raw = raw.get('clipping_monitor', {})
    display_raw = raw.get('display', {})
    safety_raw = raw.get('safety', {})
    order_guard_raw = raw.get('order_guard', {})
    drift_audit_raw = raw.get('drift_audit', {})
    reconciliation_raw = raw.get('reconciliation', {})
    api_monitor_raw = raw.get('api_monitor', {})
    state_persistence_raw = raw.get('state_persistence', {})
    state_frames_raw = raw.get('state_frames', {})
    indicator_series_raw = raw.get('indicator_series', {})
    cold_start_raw = raw.get('cold_start', {})
    session_end_raw = raw.get('session_end', {})
    shutdown_raw = raw.get('shutdown', {})
    storage_raw = raw.get('storage', {})
    operator_alerts_raw = raw.get('operator_alerts', {})
    capital_raw = raw.get('capital', {})
    deployment_raw = raw.get('deployment', None)
    performance_tracking_raw = execution_raw.get('performance_tracking', {})

    # MANDATORY, and the one block with no default to fall back on (#497). Every other
    # section may be omitted because its default is the safe reading; this one has no safe
    # reading. Omitted and read as one-off, a deployed bot's sessions never group and the join
    # key cannot be added afterwards — a month of history is gone. Omitted and read as
    # continuous, a field study's repeated runs are welded into a history that means nothing.
    # So the profile has to say, and a profile that does not fails HERE — loudly, at load,
    # before anything runs — rather than thirty days later as a missing column.
    if deployment_raw is None or 'continuous' not in deployment_raw:
        raise ValueError(
            f'{path}: missing required block `deployment` with `continuous` (true|false). '
            f'Every profile must declare whether its sessions form ONE continuous deployment '
            f'(their ledger rows join into one history) or whether each start stands alone. '
            f'There is no safe default: guessing one-off loses a deployment\'s history '
            f'irrecoverably, guessing continuous welds unrelated runs together. Add '
            f'"deployment": {{"continuous": false}} for an ordinary or one-off profile.')

    # `profile_name` is REQUIRED: without it the run directory and the unit name used to answer
    # "which profile is this" two different ways.
    if not raw.get('profile_name'):
        raise ValueError(
            f'{path}: missing required `profile_name` — the name every run directory, report row '
            f'and ledger row of this profile carries.')

    # Structural key validation — profile level (pre-construction, full provenance)
    check_unknown_keys('profile (top level)', raw,              _KNOWN_PROFILE_TOP_KEYS)
    check_unknown_keys('execution',           execution_raw,    _KNOWN_EXECUTION_KEYS)
    check_unknown_keys('execution.performance_tracking', performance_tracking_raw, _KNOWN_PERFORMANCE_TRACKING_KEYS)
    check_unknown_keys('clipping_monitor',    clipping_raw,     _KNOWN_CLIPPING_KEYS)
    check_unknown_keys('display',             display_raw,      _KNOWN_DISPLAY_KEYS)
    check_unknown_keys('safety',              safety_raw,       _KNOWN_SAFETY_KEYS)
    check_unknown_keys('order_guard',         order_guard_raw,  _KNOWN_ORDER_GUARD_KEYS)
    check_unknown_keys('drift_audit',         drift_audit_raw,  _KNOWN_DRIFT_AUDIT_KEYS)
    check_unknown_keys('reconciliation',      reconciliation_raw, _KNOWN_RECONCILIATION_KEYS)
    check_unknown_keys('api_monitor',         api_monitor_raw,  _KNOWN_API_MONITOR_KEYS)
    check_unknown_keys('state_persistence',   state_persistence_raw, _KNOWN_STATE_PERSISTENCE_KEYS)
    check_unknown_keys('state_frames',        state_frames_raw, _KNOWN_STATE_FRAMES_KEYS)
    check_unknown_keys('indicator_series',    indicator_series_raw, _KNOWN_INDICATOR_SERIES_KEYS)
    check_unknown_keys('cold_start',          cold_start_raw,   _KNOWN_COLD_START_KEYS)
    check_unknown_keys('session_end',         session_end_raw,  _KNOWN_SESSION_END_KEYS)
    check_unknown_keys('shutdown',            shutdown_raw,     _KNOWN_SHUTDOWN_KEYS)
    check_unknown_keys('storage',             storage_raw,      _KNOWN_STORAGE_KEYS)
    check_unknown_keys('operator_alerts',     operator_alerts_raw, _KNOWN_OPERATOR_ALERTS_KEYS)
    check_unknown_keys('capital',             capital_raw,      _KNOWN_CAPITAL_KEYS)
    check_unknown_keys('deployment',          deployment_raw,   _KNOWN_DEPLOYMENT_KEYS)
    check_unknown_keys('tick_source',         tick_source_raw,  _KNOWN_TICK_SOURCE_KEYS)
    if scenario_settings_raw is not None:
        check_unknown_keys('scenario_settings', scenario_settings_raw, _KNOWN_SCENARIO_SETTINGS_KEYS)

    # Drift-audit default depends on adapter_type. Mock adapters produce
    # synthetic fee/volume figures that don't reflect any real broker — the
    # FEE-drift comparison would always raise huge deltas (noise, not
    # actionable). Auto-disable for mock UNLESS the profile sets `enabled`
    # explicitly. The provenance check uses the pre-merge profile dict
    # captured above — `raw['drift_audit']['enabled']` would always be `true`
    # post-merge because app_config.json sets the global default that way.
    adapter_type_raw = raw.get('adapter_type', AdapterType.MOCK.value)
    try:
        adapter_type_resolved = AdapterType(adapter_type_raw)
    except ValueError:
        raise ValueError(
            f"Profile '{path.name}': `adapter_type` is {adapter_type_raw!r}; it must be one of "
            f'{[adapter.value for adapter in AdapterType]}.') from None
    if adapter_type_resolved is AdapterType.MOCK and not profile_explicitly_set_drift_enabled:
        drift_audit_enabled_resolved = False
        record_layer(value_layers, ('drift_audit', 'enabled'), False, ConfigLayer.RESOLVED,
                     replaced=replaced_values)
    else:
        drift_audit_enabled_resolved = drift_audit_raw.get('enabled', True)

    # Reconciliation auto-disables for mock adapters too: the MockBrokerAdapter
    # does not track submitted orders into its broker-truth state, so any resting
    # order would read as a false orphan. Auto-disable for mock UNLESS the profile
    # sets `enabled` explicitly (same provenance pattern as drift_audit). Live
    # adapters inherit the app_config default (enabled).
    if adapter_type_resolved is AdapterType.MOCK and not profile_explicitly_set_reconciliation_enabled:
        reconciliation_enabled_resolved = False
        record_layer(value_layers, ('reconciliation', 'enabled'), False, ConfigLayer.RESOLVED,
                     replaced=replaced_values)
    else:
        reconciliation_enabled_resolved = reconciliation_raw.get('enabled', True)

    # API monitor: same mock-auto-disable rationale — a mock adapter has no real
    # _fetch_private transport, so the monitor would record nothing useful.
    if adapter_type_resolved is AdapterType.MOCK and not profile_explicitly_set_api_monitor_enabled:
        api_monitor_enabled_resolved = False
        record_layer(value_layers, ('api_monitor', 'enabled'), False, ConfigLayer.RESOLVED,
                     replaced=replaced_values)
    else:
        api_monitor_enabled_resolved = api_monitor_raw.get('enabled', True)

    # State persistence auto-disables for mock adapters too: a mock session is a
    # replay, not a real restart context, and would otherwise write a
    # state file for a test profile. Auto-disable for mock UNLESS the profile sets
    # `enabled` explicitly (same provenance pattern as drift_audit/reconciliation).
    if adapter_type_resolved is AdapterType.MOCK and not profile_explicitly_set_state_persistence_enabled:
        state_persistence_enabled_resolved = False
        record_layer(value_layers, ('state_persistence', 'enabled'), False, ConfigLayer.RESOLVED,
                     replaced=replaced_values)
    else:
        state_persistence_enabled_resolved = state_persistence_raw.get('enabled', True)

    # Operator alerts and the liveness ping auto-disable for mock adapters too (#235): a mock
    # session is a replay, and one switched on through user_configs/app_config.json would page
    # the operator for every test run — and ping the live bot's monitor check. A profile that
    # sets `enabled` explicitly keeps its own answer (same provenance pattern as above).
    profile_alerts_raw = raw_profile_only.get('operator_alerts', {})
    telegram_raw = operator_alerts_raw.get('telegram', {})
    liveness_raw = operator_alerts_raw.get('liveness', {})
    if adapter_type_resolved is AdapterType.MOCK and 'enabled' not in profile_alerts_raw.get('telegram', {}):
        telegram_enabled_resolved = False
        record_layer(value_layers, ('operator_alerts', 'telegram', 'enabled'), False, ConfigLayer.RESOLVED,
                     replaced=replaced_values)
    else:
        telegram_enabled_resolved = telegram_raw.get('enabled', False)
    if adapter_type_resolved is AdapterType.MOCK and 'enabled' not in profile_alerts_raw.get('liveness', {}):
        liveness_enabled_resolved = False
        record_layer(value_layers, ('operator_alerts', 'liveness', 'enabled'), False, ConfigLayer.RESOLVED,
                     replaced=replaced_values)
    else:
        liveness_enabled_resolved = liveness_raw.get('enabled', False)

    run_purpose = read_declared_purpose(raw_profile_only, path.name, is_user_owned(path))
    # Read from the PROFILE alone, like the purpose above: a continuation is a statement one
    # profile makes about one other, and a default merged in from app_config would make every
    # profile claim it — while the boot check, which reads the raw files, would not see it.
    carry_over_from = raw_profile_only.get('carry_over_from', '')
    if not isinstance(carry_over_from, str):
        raise ValueError(
            f"Profile '{path.name}': `carry_over_from` names the profile_name of the profile it "
            f'continues and must be a string, not {type(carry_over_from).__name__}.')

    config = AutoTraderConfig(
        profile_name=raw.get('profile_name', ''),
        bot_id=raw.get('bot_id', ''),
        run_purpose=run_purpose,
        carry_over_from=carry_over_from,
        symbol=raw.get('symbol', ''),
        broker_type=raw.get('broker_type', ''),
        adapter_type=adapter_type_resolved,
        dry_run=raw.get('dry_run', None),
        strategy_config=raw.get('strategy_config', {}),
        scenario_settings=(
            ScenarioSettingsConfig(**scenario_settings_raw)
            if scenario_settings_raw is not None else None
        ),
        # Each block is built from its raw dict as a WHOLE, never field by field. Every
        # transcribed field used to carry a THIRD copy of its default (model, config file,
        # loader fallback) that §28 requires to agree with the other two and nothing
        # enforced — and two fields had no transcription at all, so a profile could set
        # them, pass the allowlist above, and be ignored: `book_drift_interval_ticks` and
        # `warn_above_ratio` were declared, mirrored, read at runtime and never loaded.
        # `_block(raw, **resolved)` cannot forget a field, and it is ONE shape for the
        # blocks that take their section unchanged and the four whose `enabled` the loader
        # decides above.
        tick_source=TickSourceConfig(**_block(tick_source_raw)),
        execution=AutotraderExecutionDefaults(**_block(execution_raw)),
        clipping_monitor=ClippingMonitorDefaults(**_block(clipping_raw)),
        display=DisplayDefaults(**_block(display_raw)),
        safety=SafetyConfig(**_block(safety_raw)),
        order_guard=OrderGuardDefaults(**_block(order_guard_raw)),
        drift_audit=DriftAuditConfig(**_block(drift_audit_raw, enabled=drift_audit_enabled_resolved)),
        reconciliation=ReconciliationDefaults(**_block(reconciliation_raw, enabled=reconciliation_enabled_resolved)),
        api_monitor=ApiMonitorConfig(**_block(api_monitor_raw, enabled=api_monitor_enabled_resolved)),
        cold_start=ColdStartDefaults(**_block(cold_start_raw)),
        session_end=SessionEndDefaults(**_block(session_end_raw)),
        shutdown=ShutdownDefaults(**_block(shutdown_raw)),
        storage=StorageDefaults(**_block(storage_raw)),
        capital=CapitalDefaults(**_block(capital_raw)),
        operator_alerts=OperatorAlertsConfig(**_block(
            operator_alerts_raw,
            telegram={**telegram_raw, 'enabled': telegram_enabled_resolved},
            liveness={**liveness_raw, 'enabled': liveness_enabled_resolved})),
        deployment=DeploymentConfig(**_block(deployment_raw)),
        state_persistence=StatePersistenceDefaults(**_block(state_persistence_raw, enabled=state_persistence_enabled_resolved)),
        state_frames=StateFramesDefaults(**_block(state_frames_raw)),
        indicator_series=IndicatorSeriesDefaults(**_block(indicator_series_raw)),
        config_path=path,
        value_layers=value_layers,
        replaced_values=replaced_values,
    )
    # On the RESOLVED config: the tick source's type comes from the app_config cascade when a
    # profile does not set it, and its default is the replaying source.
    refuse_live_adapter_on_replayed_ticks(config)
    return config


def apply_command_line_overrides(config: AutoTraderConfig, display: bool, tick_delay_ms: Optional[int]) -> None:
    """
    Apply the start's flags to a loaded configuration, and record that the command line set them.

    The flags are applied after the loader decided, so their layer stands above every other one.

    Args:
        config: The loaded profile, changed in place
        display: `--display` — switch the live display on
        tick_delay_ms: `--delay` — the replay's delay between ticks; None leaves the profile's
    """
    if display:
        config.display.enabled = True
        record_layer(config.value_layers, ('display', 'enabled'), True, ConfigLayer.COMMAND_LINE,
                     replaced=config.replaced_values)
    if tick_delay_ms is not None:
        config.tick_source.tick_delay_ms = tick_delay_ms
        record_layer(config.value_layers, ('tick_source', 'tick_delay_ms'), tick_delay_ms,
                     ConfigLayer.COMMAND_LINE, replaced=config.replaced_values)
