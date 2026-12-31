"""
The field entries of the run header: what a run was given and ran with, the backtest a session was
held against, and which code ran.
"""

from typing import Tuple

from python.framework.types.api.field_catalog_types import FieldEntry

_WHAT_IT_HOLDS = 'What the header holds'
_TWIN_PAIRING = 'Twin pairing — the backtest a session was held against'
_CODE = 'Code — which code ran'

_OLDER = 'not recorded: the run is older than the field'
_NOT_LOADED = f'{_OLDER}, or the definition could not be loaded'
_NO_SET = 'the profile names no backtest, or its scenario set was not read'
_NOT_RESOLVED = 'the component could not be found'
_NO_HISTORY = ('not read: only a session of a deployment reads the history, or it could not be '
               'read')

RUN_HEADER_FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    # --- What the run was given and ran with --------------------------------------------------
    FieldEntry('run_type', 'Pipeline', 'run-header', _WHAT_IT_HOLDS, 'simulation',
               glossary_term='run-type', null_text='the row was written before it stated one'),
    FieldEntry('run_name', 'Run name', 'run-header', _WHAT_IT_HOLDS, 'my_scenario_set'),
    FieldEntry('rendered_config_id', 'Rendered configuration id', 'run-header', _WHAT_IT_HOLDS,
               '0d4e6f1a9b27c35880f2ab6d7e91c4f35a68b0d2e7c94f1386ab5d20c7f9e143',
               glossary_term='rendered-configuration'),
    FieldEntry('rendered_config_layers_id', 'Rendered configuration layers id', 'run-header',
               _WHAT_IT_HOLDS, '5b8e2c07d1f64a93be70c5128fd3a6e9471b0c8d25fe693ad7841e0b9c36f2a5',
               glossary_term='rendered-configuration-layers',
               null_text=f'{_OLDER}, or the layers could not be built or kept'),
    FieldEntry('composite_definition_id', 'Composite definition id', 'run-header', _WHAT_IT_HOLDS,
               'c1a7f40e92d85b36e0fb7a2d64c8193f5e70ab1d8c2496f3b5da08e71c4f6290',
               glossary_term='composite-definition', null_text=f'{_NOT_LOADED} or kept'),
    FieldEntry('composite_definition_fingerprint', 'Composite rules', 'run-header', _WHAT_IT_HOLDS,
               '9e3b61d8f0427ac5b81d6e93f7c20a4589de13b6740fac2e95d8b1637fe04c2a', glossary_term='composite-definition', null_text=_NOT_LOADED),
    FieldEntry('composite_key_version', 'Composite key version', 'run-header', _WHAT_IT_HOLDS, 1,
               glossary_term='composite-key-version', null_text=_NOT_LOADED),
    FieldEntry('features_beyond_venue', 'Beyond the venue', 'run-header', _WHAT_IT_HOLDS,
               ['stop_loss'], glossary_term='features-beyond-venue', null_text=_OLDER),
    # --- The blocks ---------------------------------------------------------------------------
    FieldEntry('origin', 'Origin', 'run-header', 'Origin — who started the run',
               {'channel': 'cli', 'client': 'console', 'principal': 'operator', 'host': 'h_7k2m9q'},
               glossary_term='origin', null_text='not recorded: the run is older than the block'),
    FieldEntry('twin_pairing', 'Twin pairing', 'run-header', _TWIN_PAIRING,
               {'state': 'not_declared'}, glossary_term='twin-pairing',
               null_text='a backtest, or a session older than the field'),
    FieldEntry('code_identity', 'Code', 'run-header', _CODE,
               {'framework': {'root': '.', 'commit': '4c1d9e07', 'restorable': True},
                'repositories': [],
                'components': [{'role': 'worker', 'name': 'rsi_fast', 'type': 'CORE/rsi'}]},
               null_text='not recorded: the run is older than the block, was not meant to write '
                         'reports, or its code could not be read'),
    # --- The backtest a session was held against ----------------------------------------------
    FieldEntry('state', 'Pairing', 'run-header', _TWIN_PAIRING, 'same',
               glossary_term='twin-pairing'),
    FieldEntry('tested_by', 'Tested by', 'run-header', _TWIN_PAIRING, 'my_scenario_set.json',
               glossary_term='twin-pairing', null_text='the profile names no backtest'),
    FieldEntry('set_config_id', 'Set configuration id', 'run-header', _TWIN_PAIRING,
               'bbfafdec83eb2b85f7a72b51fd2dd496602e77117ac222b744db7b07d7a535ec',
               glossary_term='config-id', null_text=_NO_SET),
    FieldEntry('set_rendered_config_id', 'Set rendered configuration id', 'run-header',
               _TWIN_PAIRING, '0d4e6f1a9b27c35880f2ab6d7e91c4f35a68b0d2e7c94f1386ab5d20c7f9e143',
               glossary_term='rendered-configuration',
               null_text='the profile names no backtest, or its scenario set was not read, or could '
                         'not be rendered or kept'),
    FieldEntry('set_composite_strategy', 'Set strategy', 'run-header', _TWIN_PAIRING,
               '7f3a9c2e51d80b46fa93c7e2085bd16f4e90a3c87db25f1609ec84ba73d2f165',
               glossary_term='composite-key', null_text='no comparison was made'),
    FieldEntry('session_composite_strategy', 'Session strategy', 'run-header', _TWIN_PAIRING,
               '7f3a9c2e51d80b46fa93c7e2085bd16f4e90a3c87db25f1609ec84ba73d2f165', glossary_term='composite-key',
               null_text="the profile names no backtest, or the session's own strategy part could "
                         'not be made'),
    FieldEntry('reason', 'Reason', 'run-header', _TWIN_PAIRING,
               'the named set runs 2 strategies — a twin runs one',
               null_text='nothing needs one: the comparison was made, the profile names no '
                         'backtest, or the file could be read'),
    FieldEntry('left_out', 'Left out', 'run-header', _TWIN_PAIRING,
               ['my_stress_scenario (under a stress test)'], null_text=_NO_SET),
    FieldEntry('strategy_changes', 'Strategy changes', 'run-header', _TWIN_PAIRING,
               [{'setting': 'strategy_config.decision_logic_config.min_confidence',
                 'set_value': 0.6, 'session_value': 0.7}], glossary_term='twin-pairing'),
    # --- The repositories ---------------------------------------------------------------------
    FieldEntry('framework', 'Framework repository', 'run-header', _CODE,
               {'root': '.', 'commit': '4c1d9e07', 'restorable': True}, null_text='not recorded'),
    FieldEntry('repositories', 'Repositories', 'run-header', _CODE,
               [{'root': 'user_algos', 'commit': '2f054f5a', 'restorable': True}]),
    FieldEntry('root', 'Repository folder', 'run-header', _CODE, 'user_algos'),
    FieldEntry('in_repository', 'Versioned', 'run-header', _CODE, True,
               null_text='unknown: version control gave no answer, or the code could not be read'),
    FieldEntry('commit', 'Repository commit', 'run-header', _CODE, '4c1d9e07',
               null_text='unknown: the code lies in no repository, or its commit could not be read'),
    FieldEntry('branch', 'Branch', 'run-header', _CODE, 'main',
               null_text='unknown: the code lies in no repository, or its branch could not be read'),
    FieldEntry('commit_subject', 'Commit message', 'run-header', _CODE, 'Widen the entry zone',
               null_text=_NO_HISTORY),
    FieldEntry('recent_commits', 'Recent commits', 'run-header', _CODE,
               ['4c1d9e07ab12', '91f0c3d27e58'], null_text=_NO_HISTORY),
    FieldEntry('dirty', 'Uncommitted changes', 'run-header', _CODE, False),
    FieldEntry('uncommitted_count', 'Uncommitted count', 'run-header', _CODE, 2),
    FieldEntry('changes', 'Changes', 'run-header', _CODE, ['?? my_algo/']),
    FieldEntry('diff_hash', 'Change hash', 'run-header', _CODE,
               'e07c5a1839bd42f6a8d07b3ce915f264c8ab70d3521fe946b07dc83a5e1f9264',
               null_text='nothing was changed, or the state is unknown'),
    FieldEntry('patch_ref', 'Patch', 'run-header', _CODE,
               'run_patches/a46f0b7e2d91c8355be03fa7461dc92870eb5a3f1c6d84927f0ab3de65c81f07.patch',
               null_text='no patch was kept'),
    FieldEntry('patch_excluded', 'Not in the patch', 'run-header', _CODE,
               ['configs/credentials/my_broker.json']),
    FieldEntry('restorable', 'Restorable', 'run-header', _CODE, True),
    # --- The components -----------------------------------------------------------------------
    FieldEntry('components', 'Components', 'run-header', _CODE,
               [{'role': 'worker', 'name': 'rsi_fast', 'type': 'CORE/rsi', 'version': '1.2.0'}]),
    FieldEntry('role', 'Role', 'run-header', _CODE, 'worker'),
    FieldEntry('type', 'Type', 'run-header', _CODE, 'CORE/rsi', glossary_term='core-type-string'),
    FieldEntry('version', 'Version', 'run-header', _CODE, '1.2.0'),
    FieldEntry('source_path', 'Source', 'run-header', _CODE, 'my_algo/my_worker.py',
               null_text=_NOT_RESOLVED),
    FieldEntry('repository', 'Repository', 'run-header', _CODE, 'user_algos',
               null_text='the component lies in no repository, or could not be found or read'),
    FieldEntry('package_digest', 'Package digest', 'run-header', _CODE,
               'b71c40de8f2593a6e17d0bc4925af83601ed7bc5934f28ad60fb17c2e8395d4a',
               null_text='a component that comes with the application, or one whose files could '
                         'not be read'),
)
