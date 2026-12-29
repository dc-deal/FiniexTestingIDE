"""
The field entries of the small blocks a run is described with: who started it, the window a unit was
declared to cover, a strategy setting that differs from the backtest it was held against, what a run
earned per currency, and how long it took and how it ended.
"""

from typing import Tuple

from python.framework.types.api.field_catalog_types import FieldEntry

_ORIGIN = 'Origin — who started the run'
_TWIN_PAIRING = 'Twin pairing — the backtest a session was held against'
_DATA_WINDOWS = 'Data windows are declared, not measured'
_RUN_FIGURES = 'What the run did'

_NO_FIGURES = ('no figures are booked: the run failed before it measured anything, or none of its '
               'trading days has been booked')

RUN_BLOCK_FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    # --- Who started the run ------------------------------------------------------------------
    FieldEntry('channel', 'Started via', 'run-header', _ORIGIN, 'cli', glossary_term='origin'),
    FieldEntry('client', 'Client', 'run-header', _ORIGIN, 'console', glossary_term='origin',
               null_text='the server asks its callers for no token'),
    FieldEntry('principal', 'Started for', 'run-header', _ORIGIN, 'operator',
               glossary_term='principal'),
    FieldEntry('host', 'Host', 'run-header', _ORIGIN, 'h_7k2m9q', glossary_term='host-id'),
    FieldEntry('allow_dirty', 'Uncommitted code allowed', 'run-header', _ORIGIN, False),
    FieldEntry('first_start', 'Declared first start', 'run-header', _ORIGIN, False,
               glossary_term='first-start'),
    FieldEntry('accept_composite_change', 'Changed configuration accepted', 'run-header', _ORIGIN,
               '7f3a9c2e', glossary_term='accept-composite-change',
               null_text='the start was given none, or the run was recorded before contract 41'),
    FieldEntry('book_closed_externally', 'Notes declared closed outside the bot', 'run-header',
               _ORIGIN, ['pos_btcusd_7'], glossary_term='closed-externally'),
    # --- The window a unit was declared to cover ----------------------------------------------
    FieldEntry('unit_name', 'Unit', 'row-keys', 'One unit, four field names, one identity',
               'my_scenario', glossary_term='run-unit'),
    FieldEntry('start_date', 'Window start', 'run-kinds', _DATA_WINDOWS,
               '2026-03-02T00:00:00+00:00', glossary_term='data-window'),
    FieldEntry('end_date', 'Window end', 'run-kinds', _DATA_WINDOWS,
               '2026-03-06T21:00:00+00:00', glossary_term='data-window',
               null_text='the window is open: a run limited by a tick count, or a session on a '
                         'live feed'),
    # --- A strategy setting that differs ------------------------------------------------------
    FieldEntry('setting', 'Setting', 'run-header', _TWIN_PAIRING,
               'strategy_config.decision_logic_config.min_confidence'),
    FieldEntry('set_value', 'Set value', 'run-header', _TWIN_PAIRING, 0.6,
               glossary_term='twin-pairing',
               null_text='the scenario set does not hold the setting, or holds it without a value'),
    FieldEntry('session_value', 'Session value', 'run-header', _TWIN_PAIRING, 0.7,
               glossary_term='twin-pairing',
               null_text='the session does not hold the setting, or holds it without a value'),
    # --- What a run earned, per currency ------------------------------------------------------
    FieldEntry('currency', 'Currency', 'runs', _RUN_FIGURES, 'USD', null_text=_NO_FIGURES),
    FieldEntry('net_pnl', 'Net P&L', 'runs', _RUN_FIGURES, 412.75, null_text=_NO_FIGURES),
    FieldEntry('total_trades', 'Closed trades', 'runs', _RUN_FIGURES, 38, glossary_term='trade',
               null_text=_NO_FIGURES),
    # --- How long a run took, and how it ended ------------------------------------------------
    FieldEntry('tick_timespan_total_seconds', 'Market time added up', 'run-summary',
               'Two timespans, and they answer different questions', 1263600.0,
               glossary_term='tick-timespan',
               null_text='no unit of the run recorded its market time'),
    FieldEntry('execution_time_ms', 'Execution time', 'scenario-details', 'What the scenario did',
               8412.5, glossary_term='execution-time'),
    FieldEntry('shutdown_mode', 'Shutdown', 'warnings-errors',
               'An emergency is not always a failure', 'normal',
               null_text='not applicable: the run is a backtest'),
)
