"""
FiniexTestingIDE - ScenarioDataValidator Unit Tests

Covers:
- validate_data_availability() — a coverage report with no date range is reported as a
  scenario error rather than crashing the batch, and the range checks still fire when
  a range is present
- the data-origin gate (#518) — which origins a scenario may READ, and the warning that
  measures what arming the gate would cost before it is armed
- the gap checks (#599) — a start inside a gap and the gaps inside a tick stretch, asked of the
  report by time window rather than by scanning every gap, with unchanged conclusions
- a gap in a venue's published history (#647) — admitted whatever its category, judged by the
  seam the bar file records; a gap in collected data is judged as before
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from python.framework.discoveries.data_coverage.data_coverage_report import DataCoverageReport
from python.framework.types.config_types.data_origin_config_types import OriginClass
from python.framework.types.coverage_report_types import Gap, GapCategory
from python.framework.types.data_origin_types import SymbolDataOrigin
from python.framework.validators.scenario_data_validator import ScenarioDataValidator


def _validator() -> ScenarioDataValidator:
    """
    Build a validator whose collaborators are irrelevant to availability checking.

    Returns:
        Validator instance
    """
    return ScenarioDataValidator(
        data_coverage_reports={},
        app_config=MagicMock(),
        logger=MagicMock(),
    )


def _scenario(start: datetime, end: datetime) -> MagicMock:
    """
    Build a scenario stub with the fields the availability check reads.

    Args:
        start: Scenario start date
        end: Scenario end date

    Returns:
        Scenario stub
    """
    scenario = MagicMock()
    scenario.start_date = start
    scenario.end_date = end
    scenario.symbol = 'BTCUSD'
    scenario.data_broker_type = 'kraken_spot'
    return scenario


def _report(start, end) -> MagicMock:
    """
    Build a coverage report stub.

    Args:
        start: Earliest available tick, or None for a report that found nothing
        end: Latest available tick, or None

    Returns:
        Report stub
    """
    report = MagicMock()
    report.start_time = start
    report.end_time = end
    return report


class TestMissingCoverageRange:
    """A report that found no data must produce an error, never an exception."""

    def test_absent_range_is_an_error_not_a_crash(self):
        # DataCoverageReport is constructed with start_time/end_time None and keeps them
        # when its analysis finds no files. Dereferencing that None used to raise an
        # AttributeError that aborted the whole batch (§33).
        errors = _validator().validate_data_availability(
            _scenario(
                datetime(2026, 1, 1, tzinfo=timezone.utc),
                datetime(2026, 2, 1, tzinfo=timezone.utc),
            ),
            _report(None, None),
        )
        assert len(errors) == 1

    def test_the_error_names_the_broker_and_symbol(self):
        # The operator has to know WHICH scenario to import data for.
        errors = _validator().validate_data_availability(
            _scenario(
                datetime(2026, 1, 1, tzinfo=timezone.utc),
                datetime(2026, 2, 1, tzinfo=timezone.utc),
            ),
            _report(None, None),
        )
        assert 'kraken_spot' in errors[0]
        assert 'BTCUSD' in errors[0]

    def test_a_half_filled_range_is_refused_too(self):
        errors = _validator().validate_data_availability(
            _scenario(
                datetime(2026, 1, 1, tzinfo=timezone.utc),
                datetime(2026, 2, 1, tzinfo=timezone.utc),
            ),
            _report(datetime(2026, 1, 1, tzinfo=timezone.utc), None),
        )
        assert len(errors) == 1


class TestRangeChecksStillFire:
    """The guard must not swallow the checks it stands in front of."""

    def test_scenario_inside_the_range_is_clean(self):
        errors = _validator().validate_data_availability(
            _scenario(
                datetime(2026, 1, 10, tzinfo=timezone.utc),
                datetime(2026, 1, 20, tzinfo=timezone.utc),
            ),
            _report(
                datetime(2026, 1, 1, tzinfo=timezone.utc),
                datetime(2026, 2, 1, tzinfo=timezone.utc),
            ),
        )
        assert errors == []

    def test_start_before_available_data_is_reported(self):
        errors = _validator().validate_data_availability(
            _scenario(
                datetime(2025, 12, 1, tzinfo=timezone.utc),
                datetime(2026, 1, 20, tzinfo=timezone.utc),
            ),
            _report(
                datetime(2026, 1, 1, tzinfo=timezone.utc),
                datetime(2026, 2, 1, tzinfo=timezone.utc),
            ),
        )
        assert len(errors) == 1
        assert 'BEFORE' in errors[0]

    def test_end_after_available_data_is_reported(self):
        errors = _validator().validate_data_availability(
            _scenario(
                datetime(2026, 1, 10, tzinfo=timezone.utc),
                datetime(2026, 3, 1, tzinfo=timezone.utc),
            ),
            _report(
                datetime(2026, 1, 1, tzinfo=timezone.utc),
                datetime(2026, 2, 1, tzinfo=timezone.utc),
            ),
        )
        assert len(errors) == 1
        assert 'AFTER' in errors[0]


def _origin_validator(admitted: list) -> ScenarioDataValidator:
    """
    Build a validator with an explicit origin policy.

    Args:
        admitted: The origin classes a scenario may read

    Returns:
        Validator instance
    """
    app_config = MagicMock()
    app_config.get_admitted_origin_classes.return_value = admitted
    return ScenarioDataValidator(
        data_coverage_reports={},
        app_config=app_config,
        logger=MagicMock(),
    )


def _origin_scenario(classes: list, grades: list) -> MagicMock:
    """
    Build a scenario stub carrying what its loaded files resolved to.

    Args:
        classes: One origin class per overlapping archive file
        grades: One evidence grade per overlapping archive file

    Returns:
        Scenario stub
    """
    scenario = MagicMock()
    scenario.name = 'btcusd_60d'
    scenario.origin_classes = classes
    scenario.origin_evidence_grades = grades
    return scenario


class TestTheDataOriginGate:

    def test_an_inadmissible_class_excludes_the_scenario(self):
        errors = _origin_validator(['production'])._validate_data_origin(
            _origin_scenario(['production', 'development'], ['stamped', 'stamped']))
        assert len(errors) == 1
        assert '1/2' in errors[0]
        assert 'development' in errors[0]

    def test_an_admitted_class_passes(self):
        errors = _origin_validator(
            ['production', 'development'])._validate_data_origin(
            _origin_scenario(['production', 'development'], ['stamped', 'stamped']))
        assert errors == []

    def test_the_open_default_admits_everything(self):
        # The state this ships in, and the reason it does: every file resolves to `unknown`
        # until a producer stamps an identity, so a strict default would refuse every scenario
        # on day one — which is how a gate gets switched off rather than narrowed.
        errors = _origin_validator(
            ['production', 'development', 'unknown'])._validate_data_origin(
            _origin_scenario(['unknown', 'unknown'], ['unknown', 'unknown']))
        assert errors == []

    def test_a_scenario_that_loaded_nothing_is_not_judged(self):
        assert _origin_validator(['production'])._validate_data_origin(
            _origin_scenario([], [])) == []


GAP_T = datetime(2026, 3, 4, 10, 0, tzinfo=timezone.utc)


def _gap_at(start: datetime, minutes: float, category: GapCategory) -> Gap:
    """
    A gap of a category and a length.

    Args:
        start: Gap start
        minutes: Length in minutes
        category: Its category

    Returns:
        The gap
    """
    return Gap(gap_seconds=minutes * 60, category=category, reason='test',
               gap_start=start, gap_end=start + timedelta(minutes=minutes))


def _gap_validator(*also_allowed: str) -> ScenarioDataValidator:
    """
    A validator that allows weekend, holiday and short gaps inside a tick stretch.

    Args:
        also_allowed: Further gap categories the run admits ('moderate', 'large')

    Returns:
        The validator
    """
    app_config = MagicMock()
    app_config.get_allowed_gap_categories.return_value = ['weekend', 'holiday', 'short', *also_allowed]
    app_config.get_admitted_origin_classes.return_value = []
    return ScenarioDataValidator(
        data_coverage_reports={}, app_config=app_config, logger=MagicMock())


def _gap_report(*gaps: Gap, collected_since=None) -> DataCoverageReport:
    """
    A real coverage report holding the given gaps — its window queries are the real ones.

    Args:
        gaps: Its gaps
        collected_since: Where our collection takes over from the venue's history; None leaves
            the bars' origin unread, so every gap is judged by its category as before

    Returns:
        The report
    """
    report = DataCoverageReport(symbol='BTCUSD', broker_type='kraken_spot')
    report.gaps = list(gaps)
    if collected_since is not None:
        report.set_data_origin(SymbolDataOrigin(
            origin_classes=[OriginClass.PRODUCTION, OriginClass.EXTERNAL],
            collected_since=collected_since))
    return report


class TestTheGapChecksSearchTheReport:
    """
    A symbol with years of a venue's history holds hundreds of thousands of gaps, and these two
    checks run once per scenario: they ask the report by time window now instead of scanning
    every gap (#599). What they conclude must not change.
    """

    def test_a_start_inside_a_short_gap_moves_to_its_end(self):
        gap = _gap_at(GAP_T, 10, GapCategory.SHORT)
        scenario = SimpleNamespace(start_date=GAP_T + timedelta(minutes=4))

        errors, warnings = _gap_validator()._validate_start_date_not_in_gap(
            scenario, _gap_report(gap))

        assert errors == []
        assert scenario.start_date == gap.gap_end
        assert warnings and warnings[0].startswith('start_date shifted')

    def test_a_start_inside_a_large_gap_is_an_error(self):
        scenario = SimpleNamespace(start_date=GAP_T + timedelta(hours=1))

        errors, warnings = _gap_validator()._validate_start_date_not_in_gap(
            scenario, _gap_report(_gap_at(GAP_T, 300, GapCategory.LARGE)))

        assert warnings == [] and 'is inside large gap' in errors[0]

    def test_a_start_on_a_gap_s_edge_is_not_inside_it(self):
        scenario = SimpleNamespace(start_date=GAP_T)

        errors, warnings = _gap_validator()._validate_start_date_not_in_gap(
            scenario, _gap_report(_gap_at(GAP_T, 300, GapCategory.LARGE)))

        assert (errors, warnings) == ([], [])
        assert scenario.start_date == GAP_T

    def test_a_stretch_reports_only_the_forbidden_gaps_wholly_inside_it(self):
        first, last = GAP_T, GAP_T + timedelta(days=1)
        inside_large = _gap_at(GAP_T + timedelta(hours=2), 300, GapCategory.LARGE)
        inside_short = _gap_at(GAP_T + timedelta(hours=9), 10, GapCategory.SHORT)
        across_the_end = _gap_at(last - timedelta(hours=1), 300, GapCategory.LARGE)
        scenario = SimpleNamespace(name='scenario_1', symbol='ETHUSD')
        package = SimpleNamespace(ticks={'ETHUSD': object()})

        with patch('python.framework.validators.scenario_data_validator.'
                   'time_range_from_transport_ticks', return_value=(first, last)):
            errors = _gap_validator()._validate_tick_stretch(
                scenario, _gap_report(inside_large, inside_short, across_the_end), package)

        assert len(errors) == 1
        assert inside_large.gap_start.strftime('%Y-%m-%d %H:%M:%S') in errors[0]

    def test_the_stretch_is_read_under_the_symbol_not_the_scenario_name(self):
        """
        The data preparator keys a package's ticks by the scenario's symbol, and a scenario is
        named apart from it. Read under the name, the check found no ticks and returned no
        error, so a window holding a refused gap ran in every real backtest.
        """
        moderate = _gap_at(GAP_T + timedelta(hours=2), 52, GapCategory.MODERATE)
        scenario = SimpleNamespace(name='ETHUSD_w2', symbol='ETHUSD')
        package = SimpleNamespace(ticks={'ETHUSD': object()})

        with patch('python.framework.validators.scenario_data_validator.'
                   'time_range_from_transport_ticks',
                   return_value=(GAP_T, GAP_T + timedelta(days=1))):
            errors = _gap_validator()._validate_tick_stretch(
                scenario, _gap_report(moderate), package)

        assert len(errors) == 1
        assert 'MODERATE gap detected in tick stretch' in errors[0]


class TestAStartInsideAnAdmittedGap:
    """
    The start check and the tick-stretch check answer one question — may this gap be in the
    window — and must agree: a gap the run admits in the middle of a window is admitted at its
    start too, by moving the start to the gap's end. Measured 2026-10-15: a 30-day block of
    ETHUSD 2017 starting inside an admitted moderate gap (09:10 → 09:41) was excluded, while
    the same gap one minute later passed.
    """

    def test_a_start_inside_an_admitted_moderate_gap_moves_to_its_end(self):
        gap = _gap_at(GAP_T, 31, GapCategory.MODERATE)
        scenario = SimpleNamespace(start_date=GAP_T + timedelta(minutes=15))

        errors, warnings = _gap_validator('moderate')._validate_start_date_not_in_gap(
            scenario, _gap_report(gap))

        assert errors == []
        assert scenario.start_date == gap.gap_end
        assert 'inside moderate gap, +16min' in warnings[0]

    def test_a_start_inside_a_moderate_gap_not_admitted_is_an_error(self):
        scenario = SimpleNamespace(start_date=GAP_T + timedelta(minutes=15))

        errors, warnings = _gap_validator()._validate_start_date_not_in_gap(
            scenario, _gap_report(_gap_at(GAP_T, 31, GapCategory.MODERATE)))

        assert warnings == [] and 'is inside moderate gap' in errors[0]
        assert scenario.start_date == GAP_T + timedelta(minutes=15)

    def test_a_start_inside_an_admitted_large_gap_moves_too(self):
        gap = _gap_at(GAP_T, 300, GapCategory.LARGE)
        scenario = SimpleNamespace(start_date=GAP_T + timedelta(hours=1))

        errors, warnings = _gap_validator('large')._validate_start_date_not_in_gap(
            scenario, _gap_report(gap))

        assert errors == [] and scenario.start_date == gap.gap_end
        assert 'inside large gap' in warnings[0]

    def test_a_start_inside_a_market_closure_stays_an_error(self):
        scenario = SimpleNamespace(start_date=GAP_T + timedelta(hours=3))

        errors, warnings = _gap_validator()._validate_start_date_not_in_gap(
            scenario, _gap_report(_gap_at(GAP_T, 48 * 60, GapCategory.WEEKEND)))

        assert warnings == [] and 'is inside weekend gap' in errors[0]


class TestAGapInTheVenueSHistory:
    """
    A venue's published record lists every trade it made, so a gap in it is an hour nobody
    traded there — not data that is missing (#647). It is admitted whatever its category; a gap
    after the seam, in collected data, is judged by the allowed categories as before.
    """

    SEAM = GAP_T + timedelta(days=30)

    def _stretch_errors(self, *gaps: Gap, origin_read: bool = True):
        scenario = SimpleNamespace(name='scenario_1', symbol='ETHUSD')
        package = SimpleNamespace(ticks={'ETHUSD': object()})
        first, last = GAP_T - timedelta(days=1), GAP_T + timedelta(days=60)
        report = _gap_report(*gaps, collected_since=self.SEAM if origin_read else None)
        with patch('python.framework.validators.scenario_data_validator.'
                   'time_range_from_transport_ticks', return_value=(first, last)):
            return _gap_validator()._validate_tick_stretch(scenario, report, package)

    def test_a_large_gap_before_the_seam_is_admitted(self):
        assert self._stretch_errors(_gap_at(GAP_T, 300, GapCategory.LARGE)) == []

    def test_a_moderate_gap_after_the_seam_is_still_refused(self):
        collected = _gap_at(self.SEAM + timedelta(days=2), 45, GapCategory.MODERATE)
        errors = self._stretch_errors(_gap_at(GAP_T, 45, GapCategory.MODERATE), collected)

        assert len(errors) == 1
        assert collected.gap_start.strftime('%Y-%m-%d %H:%M:%S') in errors[0]

    def test_a_start_inside_it_moves_to_its_end(self):
        gap = _gap_at(GAP_T, 300, GapCategory.LARGE)
        scenario = SimpleNamespace(start_date=GAP_T + timedelta(hours=1))

        errors, warnings = _gap_validator()._validate_start_date_not_in_gap(
            scenario, _gap_report(gap, collected_since=self.SEAM))

        assert errors == [] and scenario.start_date == gap.gap_end
        assert "inside large gap of the venue's published history, no trades there" in warnings[0]

    def test_a_start_inside_a_market_closure_there_stays_an_error(self):
        scenario = SimpleNamespace(start_date=GAP_T + timedelta(hours=3))

        errors, warnings = _gap_validator()._validate_start_date_not_in_gap(
            scenario, _gap_report(_gap_at(GAP_T, 48 * 60, GapCategory.WEEKEND),
                                  collected_since=self.SEAM))

        assert warnings == [] and 'is inside weekend gap' in errors[0]

    def test_without_the_bars_origin_it_is_judged_as_before(self):
        gap = _gap_at(GAP_T, 300, GapCategory.LARGE)
        assert len(self._stretch_errors(gap, origin_read=False)) == 1
