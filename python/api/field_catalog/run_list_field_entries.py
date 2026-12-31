"""
The field entries of one row of the run list: what the run was, which kind of run it was, what it
wrote and what it did.
"""

from dataclasses import replace
from typing import Optional, Tuple

from python.api.field_catalog.run_block_field_entries import RUN_BLOCK_FIELD_ENTRIES
from python.api.field_catalog.run_header_field_entries import RUN_HEADER_FIELD_ENTRIES
from python.framework.store.entry_members.run_entry_members import run_member_file_name
from python.framework.types.api.field_catalog_types import FieldEntry
from python.framework.types.store_member_types import RunEntryMemberId

_WHAT_IT_WAS = 'What the run was'
_WHAT_IT_DID = 'What the run did'
_AXES = 'The two axes'
_PARENT = '`parent_id` and `parent_kind`'
_ARTIFACTS = '`artifacts` and `reporting`, read as a pair'

_OLDER_THAN_THE_FIELD = 'unknown: the run is older than the field'
_NOT_RECORDED = ('not recorded: the run still goes on, died before its close, or is older than the '
                 'field')


def _repeated(field_key: str, same_as: str, null_text: Optional[str] = None) -> FieldEntry:
    """
    The entry of a key under which the run list repeats a fact the run header holds under another.

    Args:
        field_key: The key as the run list serves it
        same_as: The key it repeats
        null_text: What null means in the run list, which can differ from the original

    Returns:
        The original's entry under the new key
    """
    original = next(entry for entry in RUN_BLOCK_FIELD_ENTRIES + RUN_HEADER_FIELD_ENTRIES
                    if entry.field_key == same_as)
    return replace(original, field_key=field_key, null_text=null_text, same_as=same_as)


RUN_LIST_FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    # --- What the run was ---------------------------------------------------------------------
    FieldEntry('run_id', 'Run', 'runs', _WHAT_IT_WAS, '20261018_143102_e1f2a3b4',
               glossary_term='run', null_text='the activity writes no run'),
    _repeated('group', 'run_type'),
    FieldEntry('name', 'Name', 'runs', _WHAT_IT_WAS, 'my_scenario_set',
               null_text='none is declared, or the file could not be read'),
    FieldEntry('start_time', 'Started', 'runs', _WHAT_IT_WAS, '2026-10-18T14:31:02.072335Z'),
    FieldEntry('parent_id', 'Parent id', 'run-kinds', _PARENT, 'sweep_20261018_140200_ab12cd34',
               glossary_term='parent', null_text='the run stands alone'),
    FieldEntry('parent_kind', 'Parent', 'run-kinds', _PARENT, 'sweep', glossary_term='parent',
               null_text='the run stands alone, or it names a parent and is older than this field'),
    FieldEntry('configuration_name', 'Configuration', 'runs', _WHAT_IT_WAS,
               'user_algos/my_algo/my_scenario_set.json', glossary_term='configuration-name',
               null_text='unknown: the run is older than the field, or its file is not known any '
                         'more'),
    FieldEntry('config_snapshot', 'Configuration file', 'runs', _WHAT_IT_WAS,
               'my_scenario_set.json', glossary_term='config-snapshot'),
    FieldEntry('config_id', 'Configuration id', 'runs', _WHAT_IT_WAS,
               'bbfafdec83eb2b85f7a72b51fd2dd496602e77117ac222b744db7b07d7a535ec',
               glossary_term='config-id'),
    FieldEntry('app_version', 'App version', 'runs', _WHAT_IT_WAS, '1.6.0'),
    FieldEntry('git_commit', 'Commit', 'runs', _WHAT_IT_WAS, '4c1d9e07', null_text='unknown'),
    FieldEntry('report_contract', 'Report contract', 'runs', _WHAT_IT_WAS, 80,
               glossary_term='report-contract', null_text=_OLDER_THAN_THE_FIELD),
    _repeated('origin_channel', 'channel', 'not recorded'),
    _repeated('origin_client', 'client', 'not recorded, or the server asks its callers for no '
                                         'token'),
    _repeated('origin_principal', 'principal', 'not recorded'),
    _repeated('origin_host', 'host', 'not recorded'),
    # --- Which kind of run it was -------------------------------------------------------------
    FieldEntry('ticks_from', 'Ticks from', 'run-kinds', _AXES, 'archive',
               glossary_term='ticks-from', null_text=_OLDER_THAN_THE_FIELD),
    FieldEntry('orders_to', 'Orders to', 'run-kinds', _AXES, 'simulated', glossary_term='orders-to',
               null_text='unknown: the run is older than the field, or its dry-run setting was '
                         'refused and it never traded'),
    FieldEntry('run_purpose', 'Purpose', 'run-kinds', '`run_purpose` says what the run is FOR',
               'regular', glossary_term='run-purpose',
               null_text='unknown: the configuration could not be read, or the run is older than '
                         'the field'),
    FieldEntry('data_windows', 'Data windows', 'run-kinds',
               'Data windows are declared, not measured',
               [{'unit_name': 'my_scenario', 'start_date': '2026-03-02T00:00:00+00:00',
                 'end_date': '2026-03-06T21:00:00+00:00'}],
               glossary_term='data-window', null_text=_OLDER_THAN_THE_FIELD),
    FieldEntry('fixture_superseded', 'Fixture superseded', 'runs', _WHAT_IT_WAS, False,
               glossary_term='catalog-production',
               null_text='no catalog production made this run'),
    # --- What it wrote ------------------------------------------------------------------------
    FieldEntry('artifacts', 'Report files', 'runs', _ARTIFACTS,
               [run_member_file_name(RunEntryMemberId.PORTFOLIO),
                run_member_file_name(RunEntryMemberId.TRADE_HISTORY_CSV)]),
    FieldEntry('has_reports', 'Has reports', 'runs', _ARTIFACTS, True),
    FieldEntry('reporting', 'Reporting', 'run-kinds',
               '`reporting` says whether to expect anything at all', 'expected'),
    FieldEntry('stream_files', 'Stream files', 'runs', "`stream_files` — the run's streams",
               [run_member_file_name(RunEntryMemberId.ORDER_EVENTS)],
               glossary_term='stream-files'),
    FieldEntry('recording', 'Recording', 'runs', '`recording` — whether a session still records',
               'current', glossary_term='recording',
               null_text='not judged: no state frame was recorded, the recorded data is still being '
                         'replayed, or the stream cannot be read'),
    FieldEntry('size_bytes', 'Size on disk', 'runs',
               '`size_bytes` is zero for two different reasons', 48213),
    # --- What it did --------------------------------------------------------------------------
    FieldEntry('results', 'Results by currency', 'runs', _WHAT_IT_DID,
               [{'currency': 'USD', 'net_pnl': 412.75, 'total_trades': 38}],
               null_text='nothing is booked: the run still goes on, died before it booked a day, or '
                         'was never meant to report'),
    FieldEntry('run_outcome', 'Run outcome', 'runs', _WHAT_IT_DID, 'success',
               glossary_term='run-outcome', null_text=_NOT_RECORDED),
    FieldEntry('error_count', 'Error count', 'runs', _WHAT_IT_DID, 0, glossary_term='error-count',
               null_text=_NOT_RECORDED),
    FieldEntry('warning_count', 'Warning count', 'runs', _WHAT_IT_DID, 2,
               glossary_term='warning-count', null_text=_NOT_RECORDED),
    FieldEntry('log_warning_count', 'Log warning count', 'runs', _WHAT_IT_DID, 5,
               glossary_term='log-warning-count', null_text=_NOT_RECORDED),
    FieldEntry('tick_timespan_seconds', 'Market time', 'runs', _WHAT_IT_DID, 421200.0,
               glossary_term='tick-timespan', null_text='not recorded'),
    FieldEntry('total_units', 'Units', 'runs', _WHAT_IT_DID, 3, glossary_term='run-unit',
               null_text=_NOT_RECORDED),
    FieldEntry('failed_count', 'Failed units', 'runs', _WHAT_IT_DID, 1, null_text=_NOT_RECORDED),
    FieldEntry('succeeded_count', 'Succeeded units', 'runs', _WHAT_IT_DID, 2,
               null_text=_NOT_RECORDED),
)
