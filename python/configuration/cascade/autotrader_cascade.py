"""
FiniexTestingIDE - AutoTrader Profile Cascade (#674)
The layers of an AutoTrader session's configuration and how they are laid: the app's autotrader
defaults under the profile, what the start resolves for a mock adapter, and the start's flags last.
The loader reads the profile, checks it and builds the model; this decides each value and its layer.
"""

from typing import Any, Dict, Optional

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.cascade.config_merge_walk import merge_layer, record_layer
from python.framework.types.autotrader_types.autotrader_config_types import (
    AdapterType,
    AutoTraderConfig,
    ResolvedStartSwitches,
)
from python.framework.types.config_types.config_layer_types import (
    AUTOTRADER_LAYERS,
    ConfigLayer,
    LayeredValues,
    MergeRule,
    MergeRules,
    ReplacedValues,
    ValueLayers,
)

# The layers of a session's configuration, bottom up
LAYERS = AUTOTRADER_LAYERS

# How a profile's keys are merged over the app's autotrader defaults, by path
MERGE_RULES: MergeRules = {
    # The balances a session starts from are one value, set by one layer (#649)
    ('scenario_settings', 'balances'): MergeRule.ATOMIC,
    ('scenario_settings', 'stress_test_config'): MergeRule.DEEP,
    # One rule for the whole strategy: a parameter has none of its own
    ('strategy_config',): MergeRule.DEEP,
    ('operator_alerts', 'telegram', 'endpoints'): MergeRule.DEEP,
}


def cascade_profile(raw_profile_only: Dict[str, Any]) -> LayeredValues:
    """
    Lay the profile over the app's autotrader defaults (the profile wins), each value's layer kept.

    Args:
        raw_profile_only: The profile as its file holds it

    Returns:
        The merged values, their layers and what each step replaced
    """
    return merge_layer(AppConfigManager().get_autotrader_defaults_layered(MERGE_RULES),
                       raw_profile_only, ConfigLayer.PROFILE, rules=MERGE_RULES)


def resolve_start_switches(
    raw: Dict[str, Any],
    raw_profile_only: Dict[str, Any],
    adapter_type_resolved: AdapterType,
    value_layers: ValueLayers,
    replaced_values: ReplacedValues,
) -> ResolvedStartSwitches:
    """
    Work out the switches a mock adapter turns off, and record each one it turns off as resolved.

    Args:
        raw: The merged profile
        raw_profile_only: The profile as its file holds it — what it sets explicitly
        adapter_type_resolved: The session's adapter
        value_layers: The merged profile's layers, updated in place
        replaced_values: Its replaced values, updated in place

    Returns:
        The six switches
    """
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
    drift_audit_raw = raw.get('drift_audit', {})
    reconciliation_raw = raw.get('reconciliation', {})
    api_monitor_raw = raw.get('api_monitor', {})
    state_persistence_raw = raw.get('state_persistence', {})
    operator_alerts_raw = raw.get('operator_alerts', {})

    # Drift-audit default depends on adapter_type. Mock adapters produce
    # synthetic fee/volume figures that don't reflect any real broker — the
    # FEE-drift comparison would always raise huge deltas (noise, not
    # actionable). Auto-disable for mock UNLESS the profile sets `enabled`
    # explicitly. The provenance check uses the pre-merge profile dict
    # captured above — `raw['drift_audit']['enabled']` would always be `true`
    # post-merge because app_config.json sets the global default that way.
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

    return ResolvedStartSwitches(
        drift_audit=drift_audit_enabled_resolved,
        reconciliation=reconciliation_enabled_resolved,
        api_monitor=api_monitor_enabled_resolved,
        state_persistence=state_persistence_enabled_resolved,
        telegram=telegram_enabled_resolved,
        liveness=liveness_enabled_resolved,
    )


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
