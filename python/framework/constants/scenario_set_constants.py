"""
Scenario set constants — the names a scenario set file is read by, shared by its loader, the
variants that derive from it and the configuration directory (#674).

Kept apart from the loader so that a check of a variant can name the sections of its base without
importing the loader that runs the check.
"""

# The sections a scenario set's `global` block cascades into every scenario. A variant changes some
# of them and no others: the kinds declare which.
SCENARIO_SET_GLOBAL_SECTIONS = frozenset({
    'strategy_config', 'execution_config', 'trade_simulator_config', 'stress_test_config',
    'order_guard',
})

# The set-wide declarations at a scenario set's top level, which its rendered document names at its
# top and whose layer the loader records (#674)
SET_DECLARATIONS = ('run_purpose', 'features_beyond_venue', 'robustness')

# The key that makes a JSON file a variant: it names the scenario set it derives from. A sweep spec
# has always carried it.
VARIANT_MARKER = 'base_scenario_set'

# The key a variant file names its kind under. A sweep spec carries none, and is a sweep.
VARIANT_KIND_KEY = 'variant_kind'

# The key a sweep spec holds its grid under. A file that names a base and holds neither a kind nor a
# grid is a variant whose kind is missing or misspelt.
SWEEP_GRID_KEY = 'grid'

# The key the run-config store embeds a variant's base under, beside the variant file's own keys:
# a variant run's source is the two together, so its `config_id` moves when either one changes. A
# variant file may not declare it — its kind's key set does not hold it.
VARIANT_BASE_CONTENT_KEY = 'base_scenario_set_content'
