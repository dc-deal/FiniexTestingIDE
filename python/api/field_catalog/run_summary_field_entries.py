"""
The field entries of the run summary: what a run earned, how deep its account fell, what its trades
went through, and which orders, units and feeds stand behind the figures.
"""

from typing import Tuple

from python.framework.types.api.field_catalog_types import FieldEntry

_SUMMARY = 'run-summary'
_PORTFOLIO = 'portfolio'
_COUNTS = 'execution-stats'

_CURRENCY_ROW = 'What one currency row says'
_HALVES = 'A rate carries the halves it is a quotient of'
_RATES = '`win_rate` and `profit_factor` say "undefined" two different ways'
_WON_OR_LOST = 'A trade that realised nothing is neither a winner nor a loser'
_FEES = 'Two fee totals, and they answer different questions'
_DECLINE = 'The decline, and why the share is carried rather than computed'
_VALUED = 'Realised and valued, kept apart'
_ACCOUNTS = "One account's figure, and the sum beside it"
_IN_R = 'The R figures, and when they are null'
_EXCURSION = 'How far it went while it was open'
_STREAK = 'A streak belongs to one account'
_RUN_WIDE = 'Run-wide counts'
_ORDER_COUNTS = 'The counts'
_MISSING_UNITS = 'Which units are missing from the figures, and why'
_FEED = 'Feed quality the figures were produced under'

_NOT_RECORDED = 'not recorded: the record is older than the field'
_NOT_VALUED = 'not measured: the account was never valued, or the record is older than the field'

RUN_SUMMARY_FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    # --- What the trades earned ---------------------------------------------------------------
    FieldEntry('win_rate', 'Win rate', _PORTFOLIO, _RATES, 0.58, null_text=_NOT_RECORDED),
    FieldEntry('profit_factor', 'Profit factor', _PORTFOLIO, _RATES, 1.42,
               null_text='undefined: no trade lost, or none closed'),
    FieldEntry('gross_profit', 'Gross profit', _SUMMARY, _HALVES, 1390.2, null_text=_NOT_RECORDED),
    FieldEntry('gross_loss', 'Gross loss', _SUMMARY, _HALVES, 977.45, null_text=_NOT_RECORDED),
    FieldEntry('winning_trades', 'Winning trades', _PORTFOLIO, _WON_OR_LOST, 22,
               glossary_term='winning-trade', null_text=_NOT_RECORDED),
    FieldEntry('losing_trades', 'Losing trades', _PORTFOLIO, _WON_OR_LOST, 16,
               glossary_term='winning-trade', null_text=_NOT_RECORDED),
    FieldEntry('trade_count', 'Closed trades', 'trade-history',
               'The analytics, one entry per account currency', 38, same_as='total_trades'),
    FieldEntry('total_fees', 'Fees of closed trades', _PORTFOLIO, _FEES, 61.3,
               glossary_term='fees-charged', null_text=_NOT_RECORDED),
    FieldEntry('fees_charged', 'Fees charged', _PORTFOLIO, _FEES, 64.1,
               glossary_term='fees-charged',
               null_text='not applicable: a booking period counts the fees of its trades only'),
    # --- The account --------------------------------------------------------------------------
    FieldEntry('account_max_drawdown', 'Max account drawdown', _SUMMARY, _DECLINE, 312.4,
               glossary_term='drawdown', same_as='max_drawdown', null_text=_NOT_VALUED),
    FieldEntry('account_max_dd_pct', 'Max account drawdown (%)', _SUMMARY, _DECLINE, 3.1,
               glossary_term='drawdown', null_text=_NOT_VALUED),
    FieldEntry('account_max_drawdown_unit', 'Unit with the deepest drawdown', _SUMMARY, _DECLINE,
               'eurusd_spring'),
    FieldEntry('max_equity', 'Highest equity', _SUMMARY, _DECLINE, 10480.6, null_text=_NOT_VALUED),
    FieldEntry('final_equity', 'Final equity', _SUMMARY, _ACCOUNTS, 10412.75,
               null_text='not one figure: the row covers several accounts; or the account was never '
                         'valued'),
    FieldEntry('total_final_equity', 'Final equity, all accounts', _SUMMARY, _ACCOUNTS, 30655.9,
               glossary_term='total-final-equity',
               null_text='not applicable on a booking period, or not recorded'),
    FieldEntry('total_initial_balance', 'Initial balance, all accounts', _SUMMARY, _ACCOUNTS,
               30000.0, null_text='not applicable on a booking period, or not recorded'),
    FieldEntry('unrealized_pnl', 'Unrealized P&L', _SUMMARY, _VALUED, -18.25,
               null_text=_NOT_VALUED),
    FieldEntry('open_position_count', 'Open positions', _SUMMARY, _VALUED, 1,
               null_text=_NOT_RECORDED),
    FieldEntry('unit_count', 'Units counted', _SUMMARY, _ACCOUNTS, 3, glossary_term='run-unit',
               null_text='not applicable: a booking period belongs to one unit'),
    # --- In units of the risk -----------------------------------------------------------------
    FieldEntry('expectancy', 'Expectancy (R)', _SUMMARY, _IN_R, 0.21, glossary_term='r-multiple',
               null_text='undefined: no closed trade had a stop loss'),
    FieldEntry('avg_win_r', 'Average win (R)', _SUMMARY, _IN_R, 1.35, glossary_term='r-multiple',
               null_text='undefined: no winning trade had a stop loss'),
    FieldEntry('avg_loss_r', 'Average loss (R)', _SUMMARY, _IN_R, -0.94,
               glossary_term='r-multiple',
               null_text='undefined: no losing trade had a stop loss'),
    FieldEntry('r_trade_count', 'Trades with an R', _SUMMARY, _IN_R, 36,
               glossary_term='r-multiple', null_text=_NOT_RECORDED),
    FieldEntry('r_win_count', 'Wins with an R', _SUMMARY, _IN_R, 21, glossary_term='r-multiple',
               null_text=_NOT_RECORDED),
    FieldEntry('r_loss_count', 'Losses with an R', _SUMMARY, _IN_R, 15, glossary_term='r-multiple',
               null_text=_NOT_RECORDED),
    # --- What a trade went through ------------------------------------------------------------
    FieldEntry('avg_mae_winners', 'Average MAE of winners', 'trade-history', _EXCURSION, -9.8,
               glossary_term='excursion', null_text=_NOT_RECORDED),
    FieldEntry('avg_mae_losers', 'Average MAE of losers', 'trade-history', _EXCURSION, -66.2,
               glossary_term='excursion', null_text=_NOT_RECORDED),
    FieldEntry('avg_mfe_losers', 'Average MFE of losers', 'trade-history', _EXCURSION, 14.5,
               glossary_term='excursion', null_text=_NOT_RECORDED),
    FieldEntry('largest_mae', 'Largest MAE', 'trade-history', _EXCURSION, 104.0,
               glossary_term='excursion', null_text=_NOT_RECORDED),
    FieldEntry('largest_mfe', 'Largest MFE', 'trade-history', _EXCURSION, 148.7,
               glossary_term='excursion', null_text=_NOT_RECORDED),
    FieldEntry('avg_trade_duration_s', 'Average trade duration', _SUMMARY, _CURRENCY_ROW, 5460.0,
               null_text=_NOT_RECORDED),
    FieldEntry('max_consecutive_wins', 'Longest winning streak', _SUMMARY, _STREAK, 5,
               null_text=_NOT_RECORDED),
    FieldEntry('max_consecutive_losses', 'Longest losing streak', _SUMMARY, _STREAK, 3,
               null_text=_NOT_RECORDED),
    # --- The orders ---------------------------------------------------------------------------
    FieldEntry('orders_submitted', 'Orders submitted', _COUNTS, _ORDER_COUNTS, 78,
               null_text=_NOT_RECORDED),
    FieldEntry('orders_adopted', 'Orders adopted', _COUNTS, _ORDER_COUNTS, 0,
               glossary_term='adopted', null_text=_NOT_RECORDED),
    FieldEntry('orders_executed', 'Orders executed', _COUNTS, _ORDER_COUNTS, 76,
               null_text=_NOT_RECORDED),
    FieldEntry('orders_denied', 'Orders denied', _COUNTS, _ORDER_COUNTS, 1,
               glossary_term='denied', null_text=_NOT_RECORDED),
    FieldEntry('orders_rejected', 'Orders rejected', _COUNTS, _ORDER_COUNTS, 1,
               null_text=_NOT_RECORDED),
    FieldEntry('orders_cancelled', 'Orders cancelled', _COUNTS, _ORDER_COUNTS, 1,
               null_text=_NOT_RECORDED),
    FieldEntry('orders_expired', 'Orders expired', _COUNTS, _ORDER_COUNTS, 0,
               null_text=_NOT_RECORDED),
    FieldEntry('orders_undelivered', 'Orders undelivered', _COUNTS, _ORDER_COUNTS, 0,
               glossary_term='undelivered', null_text=_NOT_RECORDED),
    FieldEntry('orders_unaccounted', 'Orders unaccounted', _COUNTS, _ORDER_COUNTS, 0,
               glossary_term='unaccounted', null_text=_NOT_RECORDED),
    FieldEntry('sl_tp_triggered', 'Stop loss and take profit closes', _COUNTS, _ORDER_COUNTS, 31,
               null_text=_NOT_RECORDED),
    FieldEntry('execution_rate_pct', 'Execution rate (%)', _SUMMARY, _RUN_WIDE, 97.4),
    # --- What stands behind the figures -------------------------------------------------------
    FieldEntry('units_declared', 'Units declared', _SUMMARY, _MISSING_UNITS, 5,
               glossary_term='run-unit', null_text=_NOT_RECORDED),
    FieldEntry('units_disabled', 'Units switched off', _SUMMARY, _MISSING_UNITS, 1,
               glossary_term='run-unit', null_text=_NOT_RECORDED),
    FieldEntry('units_absent', 'Units without figures', _SUMMARY, _MISSING_UNITS,
               [{'name': 'usdjpy_autumn', 'reason': 'Not enough bars before the start.',
                 'reason_code': 'ValidationError', 'checks': ['warmup_history_empty']}],
               glossary_term='run-unit', null_text=_NOT_RECORDED),
    FieldEntry('signal_fresh_ratio', 'Signal freshness', _SUMMARY, _FEED, 0.98,
               null_text='not applicable: no worker read a signal; or the record is older than the '
                         'field'),
    FieldEntry('disturbance_episode_count', 'Feed disturbances', _SUMMARY, _FEED, 2),
    FieldEntry('disturbance_stale_seconds', 'Stale time', _SUMMARY, _FEED, 340.0),
    FieldEntry('disturbance_source_count', 'Disturbed sources', _SUMMARY, _FEED, 1),
    FieldEntry('disturbance_stress_injected', 'Injected disturbances', _SUMMARY, _FEED, 0),
)
