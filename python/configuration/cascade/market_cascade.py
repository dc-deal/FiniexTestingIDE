"""
FiniexTestingIDE - Market Configuration Cascade (#674)
The layers of market_config.json and how its workspace twin is laid over it; the read itself is
MarketConfigFileLoader's.
"""

from python.framework.types.config_types.config_layer_types import (
    BROKER_LAYERS,
    MergeByKey,
    MergeRule,
    MergeRules,
)

# The layers of a broker's entry and of the market rules, bottom up
LAYERS = BROKER_LAYERS

# How the twin's keys are merged over the shipped file, by path
MERGE_RULES: MergeRules = {
    # A twin names the brokers it changes; every other broker stays as shipped
    ('brokers',): MergeByKey('broker_type'),
    ('market_rules',): MergeRule.DEEP,
}
