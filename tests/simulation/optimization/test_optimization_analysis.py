"""Optimization analysis tests (#390) — ranking + one-factor sensitivity (typed rows)."""

from datetime import datetime, timedelta, timezone

import pytest

from python.framework.optimization.optimization_analysis import (
    best_combinations,
    compose_sweep_detail,
    compose_sweep_list,
    degenerate_ranking_advisory,
    mixed_logic_version_advisory,
    rank,
    rank_per_currency,
    sensitivity,
    summarize_sweeps,
    unranked_count,
)
from python.framework.reporting.store.run_ledger_index import RunLedgerIndex
from python.framework.types.api.report_types import RunSummaryCurrency
from python.framework.types.run_results_types import BookingPeriod, PeriodCloseReason


@pytest.fixture
def sweep_rows(tmp_ledger, make_run_summary, make_provenance):
    """A 4-row sweep ledger (2x2 grid sl_pips × tp_pips), read back as typed RunResultRows."""
    rows = [
        ({'decision_logic_config.sl_pips': 100, 'decision_logic_config.tp_pips': 200}, -10.0),
        ({'decision_logic_config.sl_pips': 100, 'decision_logic_config.tp_pips': 300}, -5.0),
        ({'decision_logic_config.sl_pips': 150, 'decision_logic_config.tp_pips': 200}, 4.0),
        ({'decision_logic_config.sl_pips': 150, 'decision_logic_config.tp_pips': 300}, 9.0),
    ]
    for i, (params, pnl) in enumerate(rows):
        tmp_ledger.append(
            make_run_summary(net_pnl=pnl),
            make_provenance(param_hash=f'h{i}', run_id=f'r{i}',
                            scenario_set_name=f's__c{i:03d}',
                            sweep_id='sweep_X', sweep_params=params))
    return tmp_ledger.read_rows(sweep_id='sweep_X')


def test_rank_maximize_best_first(sweep_rows):
    """Maximizing net_pnl puts the highest first."""
    ranked = rank(sweep_rows, 'net_pnl', maximize=True)
    assert [r.net_pnl for r in ranked] == [9.0, 4.0, -5.0, -10.0]


def test_a_sweep_in_two_currencies_is_ranked_within_each(tmp_ledger, make_run_summary,
                                                          make_provenance):
    # net_pnl in EUR and in USD is not one scale: each currency is ranked on its own, and the
    # EUR list comes first. One list over both would put EUR 9 above USD 5 as if comparable.
    for i, (currency, pnl) in enumerate([('USD', 5.0), ('EUR', 9.0), ('USD', 7.0), ('EUR', 1.0)]):
        tmp_ledger.append(
            make_run_summary(currency=currency, net_pnl=pnl),
            make_provenance(param_hash=f'h{i}', run_id=f'r{i}', scenario_set_name=f's__c{i:03d}',
                            sweep_id='sweep_Y', sweep_params={'p': i}))

    ranked = rank_per_currency(tmp_ledger.read_rows(sweep_id='sweep_Y'), 'net_pnl')

    assert [(r.currency, r.net_pnl) for r in ranked] == [
        ('EUR', 9.0), ('EUR', 1.0), ('USD', 7.0), ('USD', 5.0)]


def test_rank_minimize(sweep_rows):
    """Minimizing puts the lowest first (e.g. for a drawdown objective)."""
    ranked = rank(sweep_rows, 'net_pnl', maximize=False)
    assert [r.net_pnl for r in ranked] == [-10.0, -5.0, 4.0, 9.0]


def test_rank_deterministic(sweep_rows):
    """Ranking the same rows twice gives the same order (pairs with #368)."""
    a = rank(sweep_rows, 'net_pnl', maximize=True)
    b = rank(sweep_rows, 'net_pnl', maximize=True)
    assert [r.run_id for r in a] == [r.run_id for r in b]


def test_rank_unknown_objective_raises(sweep_rows):
    """An objective that is not a RunResultRow field is a hard error."""
    with pytest.raises(ValueError):
        rank(sweep_rows, 'nonexistent_kpi', maximize=True)


def test_rank_rejects_an_objective_that_can_be_undefined(sweep_rows):
    """A KPI that may be None cannot order a ranking — the comparison would raise."""
    for objective in ('profit_factor', 'avg_win_r', 'avg_loss_r', 'signal_fresh_ratio'):
        with pytest.raises(ValueError, match='cannot produce a total ranking'):
            rank(sweep_rows, objective, maximize=True)


def test_rank_keeps_the_always_measured_kpis(sweep_rows):
    """The default objective stays rankable — this guards the exclusion."""
    assert rank(sweep_rows, 'net_pnl', maximize=True)


class TestARunWithNoR:
    """A logic keeping its own exits has no R on record, and a zero would rank it as a measurement."""

    def test_a_ranking_by_expectancy_leaves_it_out_and_counts_it(
            self, tmp_ledger, make_run_summary, make_provenance):
        for run_id, summary in (
                ('r0', make_run_summary(expectancy=1.5, r_trade_count=2, total_trades=2)),
                ('r1', make_run_summary(expectancy=None, total_trades=2)),
                ('r2', make_run_summary(expectancy=-0.5, r_trade_count=2, total_trades=2))):
            tmp_ledger.append(summary, make_provenance(param_hash=run_id, run_id=run_id))
        rows = tmp_ledger.read_rows()

        assert [row.run_id for row in rank(rows, 'expectancy')] == ['r0', 'r2']
        assert unranked_count(rows, 'expectancy') == 1

    def test_a_row_written_as_zero_before_it_could_be_empty_reads_empty_too(self, sweep_rows):
        """The fold rebuilds a mean over its population, and `r_trade_count` 0 is none."""
        assert rank(sweep_rows, 'expectancy') == []
        assert unranked_count(sweep_rows, 'expectancy') == len(sweep_rows)


def test_rows_are_typed(sweep_rows):
    """read_rows returns typed RunResultRows with parsed sweep_params (not DataFrame cells)."""
    from python.framework.types.api.report_types import RunResultRow
    assert all(isinstance(r, RunResultRow) for r in sweep_rows)
    assert all(isinstance(r.sweep_params, dict) for r in sweep_rows)


def test_sensitivity_ranks_by_influence(sweep_rows):
    """sl_pips moves net_pnl more than tp_pips → higher influence, ranked first."""
    # sl_pips levels: 100→mean(-10,-5)=-7.5, 150→mean(4,9)=6.5  → spread 14.0
    # tp_pips levels: 200→mean(-10,4)=-3.0, 300→mean(-5,9)=2.0  → spread 5.0
    sens = sensitivity(sweep_rows, 'net_pnl')
    assert sens[0].param == 'decision_logic_config.sl_pips'
    assert sens[0].influence == pytest.approx(14.0)
    assert sens[1].param == 'decision_logic_config.tp_pips'
    assert sens[1].influence == pytest.approx(5.0)


def test_sensitivity_level_means(sweep_rows):
    """Each parameter reports the mean objective per level."""
    sens = {s.param: s for s in sensitivity(sweep_rows, 'net_pnl')}
    sl = sens['decision_logic_config.sl_pips']
    assert sl.level_means['100'] == pytest.approx(-7.5)
    assert sl.level_means['150'] == pytest.approx(6.5)


def test_error_rows_excluded_from_ranking(tmp_ledger, make_run_summary, make_provenance):
    """Error-flagged rows are recorded but never rank or feed the sensitivity (#1)."""
    tmp_ledger.append(make_run_summary(net_pnl=5.0),
                      make_provenance(run_id='ok1', sweep_id='s',
                                      sweep_params={'decision_logic_config.x': 1}))
    tmp_ledger.append(make_run_summary(net_pnl=9.0),
                      make_provenance(run_id='ok2', sweep_id='s',
                                      sweep_params={'decision_logic_config.x': 2}))
    tmp_ledger.append(make_run_summary(),
                      make_provenance(run_id='bad', sweep_id='s',
                                      sweep_params={'decision_logic_config.x': 3},
                                      status='error', error='x out of range'))

    rows = tmp_ledger.read_rows(sweep_id='s')
    assert len(rows) == 3                                   # all recorded (incl. the error)

    ranked = rank(rows, 'net_pnl', maximize=True)
    assert [r.run_id for r in ranked] == ['ok2', 'ok1']    # the error row is excluded
    sens = sensitivity(rows, 'net_pnl')
    # only the two ok levels (x=1, x=2) contribute; x=3 (error) never appears
    assert all(set(s.level_means) == {'1', '2'} for s in sens)


def _utc(h, m, s):
    return datetime(2026, 1, 1, h, m, s, tzinfo=timezone.utc)


def test_the_sweep_line_names_what_its_set_allowed_beyond_the_venue(
        tmp_ledger, make_run_summary, make_provenance):
    tmp_ledger.append(make_run_summary(), make_provenance(
        run_id='a0', scenario_set_name='base__sweep_A_c000', sweep_id='sweep_A',
        features_beyond_venue='stop_loss'))
    tmp_ledger.append(make_run_summary(), make_provenance(
        run_id='b0', scenario_set_name='base__sweep_B_c000', sweep_id='sweep_B'))

    lines = {line.sweep_id: line for line in summarize_sweeps(tmp_ledger.read_rows())}

    assert lines['sweep_A'].features_beyond_venue == 'stop_loss'
    assert lines['sweep_B'].features_beyond_venue == ''


def test_summarize_sweeps(tmp_ledger, make_run_summary, make_provenance):
    """summarize_sweeps groups rows per sweep with start/duration, run counts, algo, objective."""
    # Sweep A: 2 ok runs, 10s apart, objective net_pnl
    tmp_ledger.append(make_run_summary(net_pnl=1.0), make_provenance(
        run_id='a0', scenario_set_name='base__sweep_A_c000', sweep_id='sweep_A',
        sweep_params={'decision_logic_config.x': 1}, sweep_objective='net_pnl',
        sweep_maximize=True, run_timestamp=_utc(0, 0, 0)))
    tmp_ledger.append(make_run_summary(net_pnl=2.0), make_provenance(
        run_id='a1', scenario_set_name='base__sweep_A_c001', sweep_id='sweep_A',
        sweep_params={'decision_logic_config.x': 2}, sweep_objective='net_pnl',
        sweep_maximize=True, run_timestamp=_utc(0, 0, 10)))
    # Sweep B: 1 ok + 1 error, objective expectancy (minimize)
    tmp_ledger.append(make_run_summary(net_pnl=5.0), make_provenance(
        run_id='b0', scenario_set_name='base__sweep_B_c000', sweep_id='sweep_B',
        sweep_params={'decision_logic_config.x': 1}, sweep_objective='expectancy',
        sweep_maximize=False, run_timestamp=_utc(1, 0, 0)))
    tmp_ledger.append(make_run_summary(), make_provenance(
        run_id='b1', scenario_set_name='base__sweep_B_c001', sweep_id='sweep_B',
        sweep_params={'decision_logic_config.x': 9}, status='error', error='x out of range',
        sweep_objective='expectancy', sweep_maximize=False, run_timestamp=_utc(1, 0, 5)))

    summaries = {s.sweep_id: s for s in summarize_sweeps(tmp_ledger.read_rows())}
    assert set(summaries) == {'sweep_A', 'sweep_B'}

    a = summaries['sweep_A']
    assert (a.run_count, a.ok_run_count, a.errored_run_count) == (2, 2, 0)
    assert a.duration_s == 10.0
    assert a.base_config == 'base'                          # per-combo sweep tag stripped
    assert a.objective == 'net_pnl' and a.maximize is True
    assert a.decision_logic_type == 'CORE/aggressive_trend'

    b = summaries['sweep_B']
    assert (b.run_count, b.ok_run_count, b.errored_run_count) == (2, 1, 1)
    assert b.maximize is False


class TestTheListNamesEachSweepsBestCombination:
    """
    A sweep's row in the list carries its first-ranked combination per account currency (#666) —
    the head of what the sweep's detail ranks, by the same rule and the same tie-break.
    """

    @staticmethod
    def _sweep(tmp_ledger, make_run_summary, make_provenance, combinations, objective='net_pnl',
               maximize=True):
        """
        A sweep of the combinations given, read back as the list reads it.

        Args:
            tmp_ledger: The throwaway ledger
            make_run_summary: The summary factory
            make_provenance: The provenance factory
            combinations: (run_id, currency, net_pnl, x) per combination
            objective: The objective the sweep recorded
            maximize: Its direction

        Returns:
            The sweep's rows
        """
        for run_id, currency, pnl, x in combinations:
            tmp_ledger.append(make_run_summary(currency=currency, net_pnl=pnl), make_provenance(
                run_id=run_id, scenario_set_name=f'base__sweep_C_{run_id}', sweep_id='sweep_C',
                sweep_params={'decision_logic_config.x': x}, sweep_objective=objective,
                sweep_maximize=maximize))
        return tmp_ledger.read_rows(sweep_id='sweep_C')

    def test_one_per_currency_and_each_the_detail_s_first(
            self, tmp_ledger, make_run_summary, make_provenance):
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance, [
            ('c0', 'USD', 5.0, 1), ('c1', 'EUR', 9.0, 2), ('c2', 'USD', 7.0, 3),
            ('c3', 'EUR', 1.0, 4)])

        best = best_combinations(rows)

        assert [(b.currency, b.run_id, b.objective_value, b.sweep_params) for b in best] == [
            ('EUR', 'c1', 9.0, {'decision_logic_config.x': 2}),
            ('USD', 'c2', 7.0, {'decision_logic_config.x': 3})]
        detail = compose_sweep_detail('sweep_C', rows).combinations
        firsts = {}
        for row in detail:
            firsts.setdefault(row.currency, row.run_id)
        assert {b.currency: b.run_id for b in best} == firsts

    def test_a_tie_goes_as_the_detail_breaks_it(
            self, tmp_ledger, make_run_summary, make_provenance):
        # Two combinations at 4.0: the ranking breaks the tie by run_id, and so does the list
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance, [
            ('c9', 'USD', 4.0, 1), ('c2', 'USD', 4.0, 2), ('c5', 'USD', -1.0, 3)])

        best, = best_combinations(rows)

        assert best.run_id == compose_sweep_detail('sweep_C', rows).combinations[0].run_id == 'c2'

    def test_the_direction_the_sweep_recorded_ranks(
            self, tmp_ledger, make_run_summary, make_provenance):
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance, [
            ('c0', 'USD', 5.0, 1), ('c1', 'USD', -3.0, 2)], maximize=False)

        assert [b.run_id for b in best_combinations(rows)] == ['c1']

    def test_a_currency_no_combination_measured_has_none(
            self, tmp_ledger, make_run_summary, make_provenance):
        # Ranked by the drawdown, which the EUR combination did not measure: USD has its best,
        # EUR none — the detail ranks nothing there either
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance, [
            ('c0', 'USD', 5.0, 1), ('c1', 'EUR', 9.0, 2)],
            objective='account_max_drawdown', maximize=False)
        rows = [row.model_copy(update={'account_max_drawdown': None if row.currency == 'EUR'
                                       else 12.5}) for row in rows]

        assert [(b.currency, b.run_id, b.objective_value) for b in best_combinations(rows)] == [
            ('USD', 'c0', 12.5)]

    def test_the_sweep_line_carries_them(self, tmp_ledger, make_run_summary, make_provenance):
        self._sweep(tmp_ledger, make_run_summary, make_provenance, [
            ('c0', 'USD', 5.0, 1), ('c1', 'USD', 6.0, 2)])

        summary, = compose_sweep_list(tmp_ledger.read_rows()).sweeps

        assert [(b.currency, b.run_id) for b in summary.best_combinations] == [('USD', 'c1')]

    def test_a_sweep_whose_objective_cannot_rank_has_none_and_the_list_stands(
            self, tmp_ledger, make_run_summary, make_provenance):
        # A recorded objective nothing can rank by: its own detail refuses, the list does not
        self._sweep(tmp_ledger, make_run_summary, make_provenance, [
            ('c0', 'USD', 5.0, 1)], objective='no_such_figure')
        tmp_ledger.append(make_run_summary(net_pnl=2.0), make_provenance(
            run_id='d0', scenario_set_name='base__sweep_D_d0', sweep_id='sweep_D',
            sweep_params={'decision_logic_config.x': 1}, sweep_objective='net_pnl'))

        sweeps = {s.sweep_id: s for s in compose_sweep_list(tmp_ledger.read_rows()).sweeps}

        assert sweeps['sweep_C'].best_combinations == []
        assert [b.run_id for b in sweeps['sweep_D'].best_combinations] == ['d0']
        with pytest.raises(ValueError, match='no_such_figure'):
            compose_sweep_detail('sweep_C', tmp_ledger.read_rows(sweep_id='sweep_C'))


def test_summarize_sweeps_ignores_non_sweep_runs(tmp_ledger, make_run_summary, make_provenance):
    """A plain (non-sweep) run is not a sweep → never appears in the sweep list."""
    tmp_ledger.append(make_run_summary(), make_provenance(run_id='plain'))  # no sweep_id
    assert summarize_sweeps(tmp_ledger.read_rows()) == []


class TestARankingWhoseWinnerNeverTraded:
    """
    A combination that never opened a position scores perfectly on every measure of loss.

    Pardo names it for drawdown: *"minimum drawdown is not enough as a sole criterion, since
    a drawdown of zero occurs when a model has no losing trades and possibly no winning
    trades."* Making the measure honest does not help — a model that did nothing genuinely
    has no drawdown, and minimising genuinely prefers it.

    So the detector names no KPI. The ranking is misleading exactly when its WINNER did
    nothing, whatever it was ranked by, and that is what is tested here (#497).
    """

    @pytest.fixture
    def drawdown_sweep(self, tmp_ledger, make_run_summary, make_provenance):
        """Two combinations that never traded, two that did — ranked by drawdown ascending."""
        combos = [
            ({'decision_logic_config.min_confidence': 0.99}, 0.0, 0),
            ({'decision_logic_config.min_confidence': 0.95}, 0.0, 0),
            ({'decision_logic_config.min_confidence': 0.60}, 412.5, 38),
            ({'decision_logic_config.min_confidence': 0.40}, 980.0, 71),
        ]
        for i, (params, dd, trades) in enumerate(combos):
            tmp_ledger.append(
                make_run_summary(max_drawdown=dd, total_trades=trades, net_pnl=trades * 1.5),
                make_provenance(param_hash=f'd{i}', run_id=f'd{i}',
                                scenario_set_name=f's__c{i:03d}',
                                sweep_id='sweep_D', sweep_params=params))
        return tmp_ledger.read_rows(sweep_id='sweep_D')

    def test_it_fires_and_names_what_the_reader_needs(self, drawdown_sweep):
        ranked = rank(drawdown_sweep, 'account_max_drawdown', maximize=False)
        advisory = degenerate_ranking_advisory(ranked, 'account_max_drawdown')

        assert advisory is not None, (
            'the two zero-trade combinations rank first on a minimised drawdown — if this '
            'passes silently, the sweep recommends the strategy that does not trade')
        assert advisory.zero_trade_count == 2
        assert len(advisory.zero_trade_leaders) == 2
        assert advisory.best_trading_row is not None
        assert advisory.best_trading_row.total_trades == 38, (
            'the shallowest drawdown among those that traded is the row the reader wants')
        assert advisory.best_trading_rank == 3
        assert advisory.total_ranked == 4

    def test_it_stays_silent_when_the_winner_traded(self, drawdown_sweep):
        """The guard against a warning that cries on every sweep — it must be rare."""
        ranked = rank(drawdown_sweep, 'net_pnl', maximize=True)

        assert degenerate_ranking_advisory(ranked, 'net_pnl') is None

    def test_it_names_no_KPI_of_its_own(self, drawdown_sweep):
        """
        The condition is 'the winner did nothing', not 'the objective was account_max_drawdown'.

        Minimising net_pnl is a different objective with the same failure, and a detector
        keyed on a list of KPI names would miss it.
        """
        ranked = rank(drawdown_sweep, 'total_trades', maximize=False)

        assert degenerate_ranking_advisory(ranked, 'total_trades') is not None

    def test_a_sweep_where_nothing_traded_says_so(
            self, tmp_ledger, make_run_summary, make_provenance):
        for i in range(3):
            tmp_ledger.append(
                make_run_summary(max_drawdown=0.0, total_trades=0),
                make_provenance(param_hash=f'z{i}', run_id=f'z{i}',
                                scenario_set_name=f's__c{i:03d}', sweep_id='sweep_Z',
                                sweep_params={'decision_logic_config.min_confidence': 0.99}))
        ranked = rank(tmp_ledger.read_rows(sweep_id='sweep_Z'), 'account_max_drawdown', maximize=False)

        advisory = degenerate_ranking_advisory(ranked, 'account_max_drawdown')

        assert advisory is not None
        assert advisory.best_trading_row is None, (
            'there is no row to point the reader at, and the message has to say that rather '
            'than leaving the field blank')
        assert advisory.zero_trade_count == 3

    def test_an_empty_ranking_is_not_a_warning(self):
        assert degenerate_ranking_advisory([], 'account_max_drawdown') is None


class TestARankingThatSpansLogicVersions:
    """
    A ledger column can keep its name while the measure behind it changes.

    That is not hypothetical: the account drawdown changed from "the largest decline across
    closed trades" to "the largest decline of the equity curve" under a stable column name,
    and nothing in a fragment said which one it held. A ranking across that boundary is
    best-first over entries that answer different questions, and it looks exactly like a
    valid ranking — which is why the row carries its producing version (#497).
    """

    def _sweep(self, tmp_ledger, make_run_summary, make_provenance, versions):
        for i, version in enumerate(versions):
            tmp_ledger.append(
                make_run_summary(net_pnl=float(i)),
                make_provenance(param_hash=f'v{i}', run_id=f'v{i}',
                                scenario_set_name=f's__c{i:03d}', sweep_id='sweep_V',
                                sweep_params={'decision_logic_config.sl_pips': 10 + i}))
        rows = tmp_ledger.read_rows(sweep_id='sweep_V')
        for row, version in zip(rows, versions):
            row.logic_version = version
        return rows

    def test_the_two_generations_of_the_unstamped_count_are_flagged(
            self, tmp_ledger, make_run_summary, make_provenance):
        """
        `unstamped_input_files` counts something else from logic version 22 on (#647): files without
        a stamp, where version 21 counted the files that were not production-and-stamped. A ranking
        over a row of each is flagged rather than read as one measure.
        """
        current = RunLedgerIndex.LOGIC_VERSION
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance, [current - 1, current])

        advisory = mixed_logic_version_advisory(rows)

        assert advisory is not None
        assert advisory.versions == [current - 1, current]

    def test_one_version_is_not_a_warning(self, tmp_ledger, make_run_summary, make_provenance):
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance, [3, 3, 3])

        assert mixed_logic_version_advisory(rows) is None

    def test_two_versions_are(self, tmp_ledger, make_run_summary, make_provenance):
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance, [2, 3, 3])

        advisory = mixed_logic_version_advisory(rows)

        assert advisory is not None
        assert advisory.versions == [2, 3]
        assert advisory.counts == [1, 2]
        assert advisory.unknown_count == 0

    def test_an_unversioned_row_sorts_first_and_is_counted_as_unknown(
            self, tmp_ledger, make_run_summary, make_provenance):
        """
        None means the version was never recorded, not that the row is old.

        Sorting it first is what a reader needs: it is the entry nothing can resolve
        automatically, so it is the one that decides whether the ranking is usable.
        """
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance, [3, None, 3])

        advisory = mixed_logic_version_advisory(rows)

        assert advisory is not None
        assert advisory.versions == [None, 3]
        assert advisory.unknown_count == 1

    def test_an_empty_ranking_is_not_a_warning(self):
        assert mixed_logic_version_advisory([]) is None


class TestTheLedgerStampsTheVersionItWroteWith:
    """The column is only worth having if the writer fills it — and from ONE source."""

    def test_a_freshly_written_row_carries_the_index_logic_version(
            self, tmp_ledger, make_run_summary, make_provenance):
        tmp_ledger.append(make_run_summary(net_pnl=1.0), make_provenance())

        row = tmp_ledger.read_rows()[0]

        assert row.logic_version == RunLedgerIndex.LOGIC_VERSION, (
            'the row and the index must be stamped from the same constant, or the two '
            'disagree about which logic produced the data the index describes')


class TestASweepRanksCandidatesNotDays:
    """
    Since #537 a run books one row per BOOKING PERIOD, so a combination writes several rows —
    measured, a simulation scenario averages 3.4 days, which turns a sweep of 500 combinations
    into about 1700 rows.

    Sorted as they arrive, one candidate would appear several times and the top ten would be the
    ten best DAYS rather than the ten best parameter sets. `_scope` folds them first, using the
    declared reductions, so a ranking stays a ranking.
    """

    @staticmethod
    def _periods(tmp_ledger, make_run_summary, make_provenance):
        """Two combinations, each booking three periods that sum to its result."""
        start = datetime(2026, 9, 21, tzinfo=timezone.utc)
        for run, parts in (('rA', (10.0, -4.0, 6.0)), ('rB', (1.0, 1.0, 1.0))):
            segments = [
                BookingPeriod(
                    period_no=i + 1, unit_name='scenario',
                    opened_at=start + timedelta(days=i),
                    closed_at=start + timedelta(days=i + 1),
                    reason=PeriodCloseReason.ANCHOR, trade_count=1,
                    figures=RunSummaryCurrency(
                        currency='USD', net_pnl=part, profit_factor=None, win_rate=0.0,
                        account_max_drawdown=0.0, total_fees=0.0, total_trades=1,
                        winning_trades=1 if part > 0 else 0,
                        losing_trades=0 if part > 0 else 1,
                        expectancy=0.0, avg_win_r=None, avg_loss_r=None, r_trade_count=0))
                for i, part in enumerate(parts)
            ]
            tmp_ledger.append(
                make_run_summary(),
                make_provenance(param_hash=f'h_{run}', run_id=run,
                                scenario_set_name=f's__{run}',
                                sweep_id='sweep_P', sweep_params={'x': run}),
                segments)
        return tmp_ledger.read_rows(sweep_id='sweep_P')

    def test_each_candidate_appears_once(
            self, tmp_ledger, make_run_summary, make_provenance):
        rows = self._periods(tmp_ledger, make_run_summary, make_provenance)
        assert len(rows) == 6                      # three periods per combination, on disk
        ranked = rank(rows, 'net_pnl', maximize=True)
        assert len(ranked) == 2                    # two candidates in the ranking
        assert [r.run_id for r in ranked] == ['rA', 'rB']

    def test_the_ranked_figure_is_the_combination_s_total(
            self, tmp_ledger, make_run_summary, make_provenance):
        # 10 − 4 + 6 = 12 for rA, and 3 for rB. Sorting the periods themselves would have put
        # rA's best DAY (10) at the top and its worst (−4) below rB's every day.
        rows = self._periods(tmp_ledger, make_run_summary, make_provenance)
        ranked = rank(rows, 'net_pnl', maximize=True)
        assert [r.net_pnl for r in ranked] == [12.0, 3.0]

    def test_sensitivity_measures_the_combination_too(
            self, tmp_ledger, make_run_summary, make_provenance):
        # `sensitivity` shares `_scope`, so it folds by the same rule — otherwise a parameter's
        # marginal effect would be a mean over days weighted by how long each run happened
        # to last.
        rows = self._periods(tmp_ledger, make_run_summary, make_provenance)
        effects = sensitivity(rows, 'net_pnl')
        assert len(effects) == 1
        # One level per combination, each holding that combination's TOTAL — not a mean over
        # its days, which is what an unfolded input would have produced.
        assert effects[0].level_means == {'rA': 12.0, 'rB': 3.0}


class TestASweepRanksByWhatItsAccountsHoldAtTheEnd:
    """
    #32-E: a sweep may rank its combinations by their end equity. `final_equity` is ONE account's
    and empty over a run's several scenarios, so the run writes the sum over its accounts on every
    row, and the ranking reads that. The end equity holds what is still open (#492), so it can
    order two combinations differently from their realised P&L.
    """

    @staticmethod
    def _sweep(tmp_ledger, make_run_summary, make_provenance, combinations):
        """Combinations of two scenarios, one booking period each, the sweep ranking by end equity."""
        start = datetime(2026, 9, 21, tzinfo=timezone.utc)
        for run, pnl, closing in combinations:
            periods = [
                BookingPeriod(
                    period_no=1, unit_name=unit, opened_at=start,
                    closed_at=start + timedelta(days=1),
                    reason=PeriodCloseReason.ANCHOR, trade_count=1,
                    figures=RunSummaryCurrency(
                        currency='USD', net_pnl=pnl / 2, profit_factor=None, win_rate=1.0,
                        account_max_drawdown=0.0, total_fees=0.0, total_trades=1,
                        winning_trades=1, losing_trades=0, expectancy=0.0, avg_win_r=None,
                        avg_loss_r=None, r_trade_count=0, final_equity=10_000.0 + pnl / 2))
                for unit in ('week_1', 'week_2')]
            tmp_ledger.append(
                make_run_summary(net_pnl=pnl, total_final_equity=closing,
                                 total_initial_balance=None if closing is None else 20_000.0),
                make_provenance(param_hash=f'h_{run}', run_id=run, scenario_set_name=f's__{run}',
                                sweep_id='sweep_E', sweep_params={'x': run},
                                sweep_objective='total_final_equity', sweep_maximize=True),
                periods)
        return tmp_ledger.read_rows(sweep_id='sweep_E')

    def test_the_end_equity_and_the_realised_pnl_rank_apart(
            self, tmp_ledger, make_run_summary, make_provenance):
        # A closed +50 and holds nothing: 20,050. B closed +80 and still holds a position 120 under
        # water: 19,960. By P&L B is first, by what the accounts hold A is
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance,
                           [('rA', 50.0, 20_050.0), ('rB', 80.0, 19_960.0)])

        assert [r.run_id for r in rank(rows, 'net_pnl')] == ['rB', 'rA']
        assert [(r.run_id, r.total_final_equity, r.total_initial_balance)
                for r in rank(rows, 'total_final_equity')] == [
            ('rA', 20_050.0, 20_000.0), ('rB', 19_960.0, 20_000.0)]

    def test_one_account_s_equity_has_no_value_over_two(
            self, tmp_ledger, make_run_summary, make_provenance):
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance,
                           [('rA', 50.0, 20_050.0), ('rB', 80.0, 19_960.0)])

        assert [r.final_equity for r in rank(rows, 'total_final_equity')] == [None, None]

    def test_a_run_from_before_the_columns_is_left_out_and_counted(
            self, tmp_ledger, make_run_summary, make_provenance):
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance,
                           [('rA', 50.0, 20_050.0), ('rB', 80.0, 19_960.0), ('rC', 99.0, None)])

        assert [r.run_id for r in rank(rows, 'total_final_equity')] == ['rA', 'rB']
        assert unranked_count(rows, 'total_final_equity') == 1

    def test_the_sweep_list_names_the_best_by_it(
            self, tmp_ledger, make_run_summary, make_provenance):
        rows = self._sweep(tmp_ledger, make_run_summary, make_provenance,
                           [('rA', 50.0, 20_050.0), ('rB', 80.0, 19_960.0)])

        assert [(best.run_id, best.objective_value) for best in best_combinations(rows)] == [
            ('rA', 20_050.0)]


class TestAnObjectiveThatIsNoNumberIsRefused:
    """A name, a flag or a structure is a row field too, and sorting by it orders nothing."""

    @pytest.mark.parametrize('objective', ['run_id', 'git_dirty', 'worker_versions'])
    def test_it_is_refused(self, sweep_rows, objective):
        with pytest.raises(ValueError, match='is not a number'):
            rank(sweep_rows, objective)

    def test_the_refusal_lists_only_what_can_rank(self, sweep_rows):
        with pytest.raises(ValueError) as refused:
            rank(sweep_rows, 'nonexistent_kpi')

        assert 'total_final_equity' in str(refused.value)
        assert 'run_id' not in str(refused.value)
        assert 'profit_factor' not in str(refused.value)


class TestAFigureSomeRunsDidNotMeasure:
    """
    A null that means 'not measured' leaves its run out of the ranking and is counted; a null
    that means 'undefined' still refuses the objective (#476).
    """

    @pytest.fixture
    def partly_measured(self, sweep_rows):
        return [row.model_copy(update={'account_max_drawdown': None})
                if row.run_id == 'r1' else row.model_copy(update={'account_max_drawdown': 10.0 * i})
                for i, row in enumerate(sweep_rows, start=1)]

    def test_the_ranking_leaves_the_unmeasured_run_out_and_counts_it(self, partly_measured):
        ranked = rank(partly_measured, 'account_max_drawdown', maximize=False)

        assert [row.run_id for row in ranked] == ['r0', 'r2', 'r3']
        assert unranked_count(partly_measured, 'account_max_drawdown') == 1

    def test_an_objective_every_run_measured_leaves_nothing_out(self, sweep_rows):
        assert unranked_count(sweep_rows, 'net_pnl') == 0

    def test_the_sensitivity_reads_only_the_measured_runs(self, partly_measured):
        """A null would raise in the mean; it is left out like in the ranking."""
        assert sensitivity(partly_measured, 'account_max_drawdown')
