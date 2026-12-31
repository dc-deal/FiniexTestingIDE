"""
The ledger entries as a table, and the line that makes it trustworthy.

A period summary is believed because it can be recomputed from its records. A COLUMN of period
summaries is believed because it agrees with the figure the run reports by a different route —
the portfolio aggregate. These tests pin that the agreement is computed and stated, and that a
disagreement is reported rather than smoothed over.
"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from python.framework.reporting.builders.booking_periods_report_builder import (
    build_booking_periods_report,
)
from python.framework.reporting.builders.run_unit import RunUnit
from python.framework.reporting.console.booking_periods_summary import (
    BookingPeriodsSummary,
    render_booking_periods,
)
from python.framework.reporting.console.run_console_renderer import RunConsoleRenderer
from python.framework.types.api.report_types import RunSummary, RunSummaryCurrency
from python.framework.types.run_results_types import BookingPeriod, PeriodCloseReason
from python.framework.utils.console_renderer import ConsoleRenderer

_MON = datetime(2026, 9, 21, tzinfo=timezone.utc)


def _figures(**overrides) -> RunSummaryCurrency:
    """One currency's KPI row with the fields every case needs."""
    base = dict(
        currency='USD', net_pnl=0.0, profit_factor=None, win_rate=0.0,
        account_max_drawdown=0.0, total_fees=0.0, total_trades=0, winning_trades=0,
        losing_trades=0, expectancy=0.0, avg_win_r=None, avg_loss_r=None, r_trade_count=0)
    base.update(overrides)
    return RunSummaryCurrency(**base)


def _segment(period_no: int, day: int, net_pnl: float, trades: int,
             currency: str = 'USD',
             reason: PeriodCloseReason = PeriodCloseReason.ANCHOR) -> BookingPeriod:
    """One sealed period on day `day` of the week starting Monday."""
    return BookingPeriod(
        period_no=period_no, unit_name='session',
        opened_at=_MON + timedelta(days=day), closed_at=_MON + timedelta(days=day + 1),
        reason=reason, trade_count=trades,
        figures=_figures(currency=currency, net_pnl=net_pnl, total_trades=trades,
                         final_equity=10_000.0 + net_pnl),
        period_max_equity=10_050.0, period_min_equity=9_960.0, period_max_drawdown=40.0)


def _units(*periods) -> list:
    """The run's one unit, carrying these periods."""
    return [RunUnit(name='session', symbol='DOTUSD', booking_periods=list(periods))]


def _summary(**overrides) -> RunSummary:
    """The run's own figures — the independent side of the reconciliation."""
    return RunSummary(run_id='r', currencies=[_figures(**overrides)])


class TestTheTableReconciles:

    def test_the_periods_sum_to_the_run(self):
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2), _segment(2, 1, -10.0, 2)),
            _summary(net_pnl=50.0, total_trades=4))
        assert report.total_net_pnl == 50.0
        assert report.total_trades == 4
        assert report.reconciles is True

    def test_a_mismatch_is_reported_rather_than_smoothed(self):
        # The finding the table exists to surface: two derivations over the same trades cannot
        # both be right. A trade realised outside every period looks exactly like this.
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2)), _summary(net_pnl=75.0, total_trades=3))
        assert report.reconciles is False
        assert report.total_net_pnl == 60.0
        assert report.run_net_pnl == 75.0

    def test_a_rounding_difference_still_counts_as_agreement(self):
        # Thirty additions do not land on the same last bit as one aggregate over the same
        # trades. A table that cried mismatch over 1e-10 would be a table nobody reads.
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2)), _summary(net_pnl=60.000000001, total_trades=2))
        assert report.reconciles is True


class TestWhatTheTableShows:

    def test_the_periods_are_ordered_by_unit_then_number(self):
        report = build_booking_periods_report(
            'r', _units(_segment(2, 1, -10.0, 1), _segment(1, 0, 60.0, 2)),
            _summary(net_pnl=50.0, total_trades=3))
        assert [row.period_no for row in report.periods] == [1, 2]

    def test_the_drawdown_column_is_the_deepest_SINGLE_period(self):
        # Not the run's drawdown: a fall that crosses a period boundary is deeper than any one
        # period's own, and the run summary is where that figure lives. A MAGNITUDE since #539,
        # so the deepest is the LARGEST — the sign is a display decision.
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2), _segment(2, 1, -10.0, 1)),
            _summary(net_pnl=50.0, total_trades=3))
        assert report.deepest_period_drawdown == 40.0

    def test_one_unit_s_total_equity_is_its_last_period_s(self):
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2), _segment(2, 1, -10.0, 1)),
            _summary(net_pnl=50.0, total_trades=3))
        assert report.total_final_equity == 9_990.0

    def test_a_period_carries_the_running_decline_and_what_was_open(self):
        # Contract 35: what a period DID stands beside what it CARRIES — the account's decline
        # so far, and the open part at the seal (#603, asked for by a consumer).
        period = _segment(3, 2, 4.10, 2)
        period.figures = _figures(net_pnl=4.10, total_trades=2, final_equity=10_004.10,
                                  account_max_drawdown=680.0, account_max_dd_pct=6.8,
                                  unrealized_pnl=-2.30, open_position_count=1)
        report = build_booking_periods_report('r', _units(period),
                                              _summary(net_pnl=4.10, total_trades=2))
        [row] = report.periods
        assert row.period_max_drawdown == 40.0
        assert (row.account_max_drawdown, row.account_max_dd_pct) == (680.0, 6.8)
        assert (row.unrealized_pnl, row.open_position_count) == (-2.30, 1)

    def test_the_close_reason_survives_into_the_row(self):
        # Only a `session_end` on the last period says the books are complete.
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2, reason=PeriodCloseReason.SESSION_END)),
            _summary(net_pnl=60.0, total_trades=2))
        assert report.periods[0].reason == 'session_end'


class TestEachUnitIsFoldedIntoItsTotal:
    """
    A unit is one account, so its total is defined — its equity included. Folded by the
    ledger's own reductions: the rates are rebuilt from their components, never averaged.
    """

    @staticmethod
    def _two_units():
        a = [_segment(1, 0, 60.0, 2), _segment(2, 1, -10.0, 1)]
        b = [BookingPeriod(
            period_no=1, unit_name='other', opened_at=_MON, closed_at=_MON + timedelta(days=1),
            reason=PeriodCloseReason.SESSION_END, trade_count=1,
            figures=_figures(net_pnl=-20.0, total_trades=1, losing_trades=1, gross_loss=20.0,
                             final_equity=9_980.0),
            period_opening_equity=10_000.0)]
        return [RunUnit(name='session', symbol='DOTUSD', booking_periods=a),
                RunUnit(name='other', symbol='ETHUSD', booking_periods=b)]

    def test_there_is_one_total_per_unit_and_the_report_sums_their_equity(self):
        report = build_booking_periods_report(
            'r', self._two_units(), _summary(net_pnl=30.0, total_trades=4))

        totals = {t.unit_name: t for t in report.unit_totals}
        assert set(totals) == {'session', 'other'}
        assert (totals['session'].period_count, totals['session'].net_pnl,
                totals['session'].final_equity) == (2, 50.0, 9_990.0)
        assert report.total_final_equity == pytest.approx(9_990.0 + 9_980.0)
        assert report.keys['unit_totals'] == ['unit_name']

    def test_a_rate_is_rebuilt_from_its_components(self):
        periods = [
            BookingPeriod(period_no=n, unit_name='session', opened_at=_MON + timedelta(days=n),
                          closed_at=_MON + timedelta(days=n + 1), reason=PeriodCloseReason.ANCHOR,
                          trade_count=t, figures=_figures(net_pnl=pnl, total_trades=t,
                                                          winning_trades=w, losing_trades=t - w,
                                                          gross_profit=gp, gross_loss=gl,
                                                          win_rate=w / t, final_equity=10_000.0))
            for n, t, w, gp, gl, pnl in ((1, 1, 1, 10.0, 0.0, 10.0), (2, 3, 0, 0.0, 30.0, -30.0))]
        report = build_booking_periods_report(
            'r', [RunUnit(name='session', symbol='DOTUSD', booking_periods=periods)],
            _summary(net_pnl=-20.0, total_trades=4))

        total = report.unit_totals[0]
        # 1 winner in 4 trades — NOT the mean of 100 % and 0 %
        assert total.win_rate == pytest.approx(0.25)
        assert total.profit_factor == pytest.approx(10.0 / 30.0)

    def test_the_opening_equity_is_the_first_period_s(self):
        first = _segment(1, 0, 60.0, 2)
        first.period_opening_equity = 10_000.0
        second = _segment(2, 1, -10.0, 1)
        second.period_opening_equity = 10_060.0
        report = build_booking_periods_report(
            'r', _units(first, second), _summary(net_pnl=50.0, total_trades=3))

        assert [row.opening_equity for row in report.periods] == [10_000.0, 10_060.0]
        assert report.unit_totals[0].opening_equity == 10_000.0

    def test_an_unrecorded_first_opening_leaves_the_unit_s_opening_unknown(self):
        # A later period's opening is a different instant's — it must not stand in for the
        # unit's start. Measured: a stored session showed its SECOND period's 9924.18.
        first = _segment(1, 0, 60.0, 2)
        second = _segment(2, 1, -10.0, 1)
        second.period_opening_equity = 10_060.0
        report = build_booking_periods_report(
            'r', _units(first, second), _summary(net_pnl=50.0, total_trades=3))

        assert report.unit_totals[0].opening_equity is None


class TestWhenThereIsNothingToShow:

    def test_a_run_that_booked_no_period_yields_an_empty_report(self):
        # Every simulation until it books too, and every run written before this feature. An
        # empty table with a heading would read as "this run traded nothing".
        report = build_booking_periods_report('r', _units(), _summary(net_pnl=0.0))
        assert report.periods == []

    def test_currencies_are_never_mixed_into_one_table(self):
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2), _segment(1, 0, 0.002, 1, currency='BTC')),
            _summary(net_pnl=60.0, total_trades=2), currency='USD')
        assert {row.currency for row in report.periods} == {'USD'}
        assert report.total_net_pnl == 60.0

    def test_the_default_filters_too_rather_than_summing_across_currencies(self):
        # The filter read `if not currency or …`, so an empty currency — which is what BOTH
        # coordinators pass — admitted every period. The sum then ran over USD AND BTC while
        # `run_net_pnl` was one currency's figure, and `reconciles` was false for a run in
        # which nothing was wrong (#539 audit).
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2), _segment(1, 0, 0.002, 1, currency='BTC')),
            _summary(net_pnl=60.0, total_trades=2))
        assert {row.currency for row in report.periods} == {'BTC'}   # first, alphabetically
        assert report.total_net_pnl == 0.002

    def test_a_currency_the_run_does_not_report_is_NOT_CHECKED_rather_than_passed(self):
        # `run_net_pnl` used to default to 0.0, so a small period sum agreed with a figure
        # that was never reported. An absent check and a passed one must never look alike.
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 0.002, 1, currency='BTC')),
            _summary(net_pnl=60.0, total_trades=2))
        assert report.reconciles is None
        assert report.run_net_pnl is None

    def test_the_other_currencies_are_named_rather_than_dropped_in_silence(self):
        # One table is one currency, and the reader is told the run has more. Nothing is lost:
        # every period of every currency is a ledger row.
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2), _segment(1, 0, 0.002, 1, currency='BTC')),
            _summary(net_pnl=60.0, total_trades=2), currency='USD')
        assert report.currencies == ['BTC', 'USD']
        assert report.currency == 'USD'


class TestManyUnitsCollapse:
    """
    A robustness set books one period per trading day PER SCENARIO. Forty scenarios over
    three-day windows is a hundred and twenty console lines, which pushes the run summary off
    the screen and tells the reader nothing they could act on.

    The threshold is the console's existing `scenario_detail_threshold`, deliberately: this is
    the same question the per-scenario detail already answers, and a second rule would be a
    second answer that drifts from the first.
    """

    @staticmethod
    def _multi_unit(units: int, periods_each: int):
        """A run of `units` scenarios, each booking `periods_each` periods."""
        return [
            RunUnit(name=f'scenario_{u:02d}', symbol='DOTUSD', booking_periods=[
                BookingPeriod(
                    period_no=p + 1, unit_name=f'scenario_{u:02d}',
                    opened_at=_MON + timedelta(days=p), closed_at=_MON + timedelta(days=p + 1),
                    reason=PeriodCloseReason.ANCHOR, trade_count=1,
                    figures=_figures(net_pnl=1.0, total_trades=1, final_equity=10_001.0),
                    period_max_equity=10_010.0, period_min_equity=9_990.0,
                    period_max_drawdown=20.0)
                for p in range(periods_each)])
            for u in range(units)
        ]

    def test_the_report_itself_is_unchanged_by_the_collapse(self, capsys):
        # The collapse is a RENDERING decision. Every period stays in the report, in the
        # artifact and in the ledger — what changes is only how many lines the console spends.
        units = self._multi_unit(units=40, periods_each=3)
        report = build_booking_periods_report(
            'r', units, _summary(net_pnl=120.0, total_trades=120))
        assert len(report.periods) == 120
        assert report.reconciles is True

    def test_above_the_threshold_one_line_per_unit(self, capsys):
        units = self._multi_unit(units=12, periods_each=3)
        report = build_booking_periods_report(
            'r', units, _summary(net_pnl=36.0, total_trades=36))
        render_booking_periods(report, detail_threshold=9)
        out = capsys.readouterr().out
        # The count is on the heading, so nothing is dropped silently.
        assert '36 period(s) over 12 unit(s)' in out
        assert 'scenario_00' in out and 'scenario_11' in out
        # …and no individual period line survives the collapse.
        assert out.count('scenario_00') == 1

    def test_at_or_below_the_threshold_every_period_is_printed(self, capsys):
        units = self._multi_unit(units=3, periods_each=2)
        report = build_booking_periods_report(
            'r', units, _summary(net_pnl=6.0, total_trades=6))
        render_booking_periods(report, detail_threshold=9)
        out = capsys.readouterr().out
        assert '6 period(s)' in out
        # Three sub-headings, one per unit, and six period lines beneath them.
        assert out.count('▸ scenario_') == 3

    def test_one_unit_gets_no_sub_heading(self, capsys):
        # An AutoTrader session and the comparison backtest the parity proof uses are both one unit,
        # so the sub-heading would be the same string on every line.
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2)), _summary(net_pnl=60.0, total_trades=2))
        render_booking_periods(report, detail_threshold=9)
        assert '▸' not in capsys.readouterr().out


class TestAPeriodThatValuedNothing:
    """
    A spot session sealed by a heartbeat before its first tick priced the holdings has no equity
    and no band (#476). The row carries the absence, and the table says it rather than printing
    0.00 — or failing on a missing number.
    """

    @staticmethod
    def _unvalued() -> BookingPeriod:
        return BookingPeriod(
            period_no=1, unit_name='session', opened_at=_MON, closed_at=_MON + timedelta(days=1),
            reason=PeriodCloseReason.ANCHOR, trade_count=0,
            figures=_figures(final_equity=None, account_max_drawdown=None),
            period_max_equity=None, period_min_equity=None, period_max_drawdown=None)

    def test_the_row_carries_the_absence(self):
        report = build_booking_periods_report('r', _units(self._unvalued()), _summary())
        row = report.periods[0]
        assert (row.final_equity, row.min_equity, row.max_equity, row.period_max_drawdown) == (
            None, None, None, None)
        assert report.deepest_period_drawdown is None

    def test_the_table_prints_a_dash(self, capsys):
        report = build_booking_periods_report(
            'r', _units(self._unvalued(), _segment(2, 1, 5.0, 1)), _summary(net_pnl=5.0,
                                                                              total_trades=1))
        render_booking_periods(report)
        first_row = next(line for line in capsys.readouterr().out.splitlines()
                         if line.strip().startswith('1 '))
        assert first_row.rstrip().endswith('—')
        assert '0.00' not in first_row.split()[-2:]


class TestADayThatNeverFellReadsZero:
    """`-abs(0.0)` is -0.0, which printed as "-0.00" — a decline nobody had."""

    def test_a_zero_decline_prints_as_zero(self, capsys):
        flat = replace(_segment(1, 0, 0.0, 0), period_max_drawdown=0.0)
        render_booking_periods(build_booking_periods_report(
            'r', _units(flat), _summary(net_pnl=0.0, total_trades=0)))
        printed = capsys.readouterr().out
        assert '-0.00' not in printed
        first_row = next(line for line in printed.splitlines() if line.strip().startswith('1 '))
        assert first_row.split()[-1] == '0.00'


class TestTheFileGetsEverythingAndOnlyTheConsoleIsTrimmed:
    """
    The project's rule for every end-of-run section: the summary FILE carries the whole thing,
    and `summary.detail` trims the CONSOLE alone. A file may grow; a terminal may not.

    Both coordinators render the file pass with detail ON, so the compact form below can only
    ever reach a terminal. What it keeps is the reconciliation, because that is a CHECK rather
    than a detail — a compact run is precisely the one nobody re-reads, so the statement that
    its ledger rows are complete has to survive the trim.
    """

    @staticmethod
    def _report(**overrides):
        return build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2), _segment(2, 1, -20.0, 1)),
            _summary(**{'net_pnl': 40.0, 'total_trades': 3, **overrides}))

    def test_compact_keeps_the_heading_and_the_check(self, capsys):
        render_booking_periods(self._report(), detail_threshold=9, compact=True)
        out = capsys.readouterr().out
        assert '📕 BOOKING PERIODS — 2 period(s)' in out
        assert '✓ reconciles with the run total' in out

    def test_compact_drops_every_period_row(self, capsys):
        render_booking_periods(self._report(), detail_threshold=9, compact=True)
        out = capsys.readouterr().out
        # The column header is the cheapest proof that no table was drawn at all.
        assert 'period DD' not in out
        assert '60.00' not in out and '-20.00' not in out

    def test_the_full_form_still_prints_the_rows(self, capsys):
        """The same report, the same call, detail on — the file's view."""
        render_booking_periods(self._report(), detail_threshold=9, compact=False)
        out = capsys.readouterr().out
        assert 'period DD' in out and '60.00' in out

    def test_a_failed_reconciliation_survives_the_trim(self, capsys):
        """
        The one thing that must never be compacted away. A disagreement between the periods and
        the run is the finding this table exists to surface, and hiding it on the console would
        hide it exactly where a reader is not looking at the file.
        """
        render_booking_periods(self._report(net_pnl=99.0), detail_threshold=9, compact=True)
        assert 'DOES NOT RECONCILE' in capsys.readouterr().out


class TestTheSectionIsWiredIntoTheSharedRenderer:
    """
    It renders INSIDE `render_all`, not after each coordinator's capture — which is where it sat
    when the simulation's table reached the terminal and nothing else.
    """

    @staticmethod
    def _console(summary):
        return RunConsoleRenderer(
            unit_count=1, threshold=9, booking_periods_summary=summary)

    def test_detail_on_renders_the_table(self, capsys):
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2)), _summary(net_pnl=60.0, total_trades=2))
        self._console(BookingPeriodsSummary(report)).render_all(
            ConsoleRenderer(), summary_detail=True)
        assert 'period DD' in capsys.readouterr().out

    def test_detail_off_renders_the_check_alone(self, capsys):
        report = build_booking_periods_report(
            'r', _units(_segment(1, 0, 60.0, 2)), _summary(net_pnl=60.0, total_trades=2))
        self._console(BookingPeriodsSummary(report)).render_all(
            ConsoleRenderer(), summary_detail=False)
        out = capsys.readouterr().out
        assert '✓ reconciles' in out and 'period DD' not in out

    def test_a_run_with_no_period_renders_no_section(self, capsys):
        """A heading over an empty table would read as "this run traded nothing"."""
        report = build_booking_periods_report('r', _units(), _summary())
        self._console(BookingPeriodsSummary(report)).render_all(
            ConsoleRenderer(), summary_detail=True)
        assert 'BOOKING PERIODS' not in capsys.readouterr().out
