"""
FiniexTestingIDE - App Configuration Cascade (#674)
The layers of app_config.json and how its workspace twin is laid over it; the read itself is
ConfigFileLoader's.
"""

from python.framework.types.config_types.config_layer_types import (
    APP_CONFIG_LAYERS,
    MergeRule,
    MergeRules,
)

# The layers of the app configuration, bottom up
LAYERS = APP_CONFIG_LAYERS

# How the twin's keys are merged over the shipped file, by path
MERGE_RULES: MergeRules = {
    # The same rule the backtest's cascade has for them: balances never accumulate currencies
    ('backtesting', 'default_trade_simulator_config', 'balances'): MergeRule.ATOMIC,
    ('backtesting', 'data_validation', 'allowed_gap_categories'): MergeRule.WHOLE_LIST,
    ('backtesting', 'data_validation', 'admitted_origin_classes'): MergeRule.WHOLE_LIST,
    ('autotrader', 'operator_alerts', 'telegram', 'endpoints'): MergeRule.DEEP,
    ('docs_search', 'extra_commands'): MergeRule.WHOLE_LIST,
    ('docs_search', 'snapshot_stamps'): MergeRule.DEEP,
    ('paths', 'user_algo_dirs'): MergeRule.WHOLE_LIST,
}
