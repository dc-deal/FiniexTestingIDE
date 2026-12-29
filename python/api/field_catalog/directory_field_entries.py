"""
The field entries of the configuration directory: what a configuration file declares, what of it no
run accepts, its scenarios, and what the newest run started from it did.
"""

from typing import Tuple

from python.framework.types.api.field_catalog_types import FieldEntry

_READ = 'A row is a file, read and not validated'
_REFUSED = 'What a run would refuse'
_VARIANT = 'A stress variant'
_WHICH_FILE = 'Which file it is'
_DECLARES = 'What the file declares'
_HAS_RUN = 'What has been run from it'
_IN_DETAIL = 'One file in detail'

_NEVER_RAN = 'no run on record was started from the file'

DIRECTORY_FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    # --- Which file it is, and whether it could be read ---------------------------------------
    FieldEntry('kind', 'Kind', 'directory', _READ, 'scenario_set',
               null_text='the file could not be read'),
    FieldEntry('config_origin', 'Configuration origin', 'directory', _WHICH_FILE, 'configs'),
    FieldEntry('read_status', 'Read status', 'directory', _READ, 'readable'),
    FieldEntry('modified_at', 'Last changed', 'directory', _DECLARES, '2026-10-18T14:31:02.072335Z'),
    # --- What a run would refuse --------------------------------------------------------------
    FieldEntry('config_conflicts', 'Conflicts', 'directory', _REFUSED,
               [{'conflict_id': 'unknown_key',
                 'message': 'Unknown keys in scenario[monday]: stress_test_confg'}],
               glossary_term='configuration-conflict'),
    FieldEntry('conflict_id', 'Conflict', 'directory', _REFUSED, 'unknown_key',
               glossary_term='configuration-conflict'),
    # --- A variant ----------------------------------------------------------------------------
    FieldEntry('variant_kind', 'Variant', 'directory', _VARIANT, 'stress_variant',
               glossary_term='variant',
               null_text='the file is no variant, or its kind is not known'),
    FieldEntry('base_configuration_name', 'Base configuration', 'directory', _VARIANT,
               'configs/scenario_sets/my_set.json', glossary_term='variant',
               null_text='the file is no variant, or its base cannot be used'),
    # --- What the file declares ---------------------------------------------------------------
    FieldEntry('config_description', 'Description', 'directory', _DECLARES,
               'Three quiet weeks, to compare against a busy one.', glossary_term='config-description',
               null_text='the file has none, or could not be read'),
    FieldEntry('scenarios_declared', 'Scenarios declared', 'directory', _DECLARES, 4),
    FieldEntry('scenarios_enabled', 'Scenarios enabled', 'directory', _DECLARES, 3),
    FieldEntry('symbols', 'Symbols', 'directory', _DECLARES, ['EURUSD', 'GBPUSD']),
    FieldEntry('data_broker_types', 'Data brokers', 'directory', _DECLARES, ['mt5'],
               glossary_term='data-broker'),
    FieldEntry('market_types', 'Markets', 'directory', _DECLARES, ['forex']),
    FieldEntry('decision_logics', 'Decision logics', 'directory', _DECLARES,
               ['CORE/aggressive_trend'], glossary_term='decision-logic'),
    FieldEntry('workers', 'Workers', 'directory', _DECLARES, ['CORE/rsi', 'CORE/envelope'],
               glossary_term='worker'),
    FieldEntry('bot_id', 'Bot id', 'directory', _DECLARES, 'my_bot',
               null_text='a scenario set, or a profile that declares none'),
    FieldEntry('adapter_type', 'Adapter', 'directory', _DECLARES, 'mock',
               null_text='a scenario set, or a file that could not be read'),
    FieldEntry('dry_run_declared', 'Dry run declared', 'directory', _DECLARES, True, glossary_term='dry-run',
               null_text="a scenario set, or a profile that declares nothing: the broker's own "
                         'default applies'),
    # --- What has been run from it ------------------------------------------------------------
    FieldEntry('run_count', 'Runs', 'directory', _HAS_RUN, 12),
    FieldEntry('last_run_at', 'Last run', 'directory', _HAS_RUN, '2026-10-18T14:31:02.072335Z',
               null_text=_NEVER_RAN),
    FieldEntry('last_run_id', 'Last run id', 'directory', _HAS_RUN, '20261018_143102_e1f2a3b4',
               null_text=_NEVER_RAN),
    FieldEntry('last_run_figures', 'Last run figures', 'directory', _HAS_RUN,
               {'results': [{'currency': 'USD', 'net_pnl': 412.75, 'total_trades': 38}],
                'run_outcome': 'success'},
               null_text=f'{_NEVER_RAN}, or nothing is booked for it'),
    # --- One scenario -------------------------------------------------------------------------
    FieldEntry('symbol', 'Symbol', 'directory', _IN_DETAIL, 'EURUSD',
               null_text='not known, or none is named'),
    FieldEntry('data_broker_type', 'Data broker', 'directory', _IN_DETAIL, 'mt5', glossary_term='data-broker',
               null_text='the scenario names none'),
    FieldEntry('market_type', 'Market', 'directory', _IN_DETAIL, 'forex',
               null_text='the scenario names no broker'),
    FieldEntry('start', 'Start', 'directory', _IN_DETAIL, '2026-03-02T00:00:00+00:00',
               null_text='the scenario gives none'),
    FieldEntry('end', 'End', 'directory', _IN_DETAIL, '2026-03-06T21:00:00+00:00',
               null_text='the window is open'),
    FieldEntry('max_ticks', 'Tick cap', 'directory', _IN_DETAIL, 50000,
               null_text='the scenario runs by time'),
    FieldEntry('enabled', 'Enabled', 'directory', _IN_DETAIL, True),
    FieldEntry('decision_logic', 'Decision logic', 'directory', _IN_DETAIL,
               'CORE/aggressive_trend', glossary_term='decision-logic',
               null_text='the scenario names none'),
)
