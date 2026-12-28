"""
A unit's recorded streams over time (#580): its timeline — each stream with its record count and the
time of its first and latest record — and a window of its records a page at a time, read across the
trading days a session sealed and the file it still writes. Walking the window page by page from
where the last page ended meets every frame once; a refused parameter and every absence name their
cause.
"""

import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterator, List, Optional
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from python.api.api_app import create_app
from python.api.endpoints.reports_router import MAX_WINDOW_RECORDS
from python.framework.constants.run_layout_constants import (
    IO_SUBDIR,
    RUN_TYPE_AUTOTRADER,
    RUN_TYPE_SIMULATION,
    STATE_FRAMES_FILE,
)
from python.framework.reporting.io.run_stream_sealer import RunStreamSealer
from python.framework.reporting.store.report_store import ReportStore
from python.framework.reporting.store.run_index import RunIndex
from python.framework.store.entry_members.run_entry_members import RUN_ENTRY_MEMBERS
from python.framework.store.entry_members.run_entry_writer import RunEntryWriter
from python.framework.types.api.report_types import DataWindow, RunHeader
from python.framework.types.api.state_frame_types import StateFrame, StateFrameCause
from python.framework.types.chart_types.indicator_series_entry_types import IndicatorSeriesLayer
from python.framework.types.chart_types.indicator_series_types import Plot, PriceFormat, ValueRange
from python.framework.types.run_kind_types import TicksFrom
from python.framework.types.store_member_types import RunEntryMemberId
from python.framework.utils.time_utils import floor_to_millisecond
from tests.shared.recording_logger import RecordingLogger

_RUN = '20261201_010500_ab12cd34'
_UNIT = 'my_session'
_BASE = f'/api/v1/reports/runs/{_RUN}/units/{_UNIT}/recorded-streams'
_DAY_1 = date(2026, 12, 1)
_DAY_2 = date(2026, 12, 2)
_DAY_3 = date(2026, 12, 3)


def _index(root: Path) -> Path:
    return root / 'index.parquet'


def _run_dir(root: Path) -> Path:
    """Register a session the way a real one registers itself, and return its directory."""
    run_dir = root / 'autotrader' / 'my_profile' / _RUN
    (run_dir / IO_SUBDIR).mkdir(parents=True)
    RunIndex(_index(root)).register_run(
        RunHeader(run_id=_RUN, start_time=datetime(2026, 12, 1, 1, 5, tzinfo=timezone.utc),
                  run_type=RUN_TYPE_AUTOTRADER, run_name='my_profile',
                  ticks_from=TicksFrom.VENUE),
        run_dir)
    return run_dir


def _frame(frame_time: datetime, written_at: datetime) -> dict:
    """One state frame, written on its cadence."""
    return StateFrame(
        frame_time=frame_time, written_at=written_at, written_for=StateFrameCause.CADENCE,
        ticks_processed=10, symbol='ETHUSD', account_currency='USD',
        balance=248.10).model_dump(mode='json')


def _session(root: Path):
    """
    A session's run writer with its stream sealer, and its state-frame stream open.

    Returns:
        (the sealer, the open stream)
    """
    sealer = RunStreamSealer(RecordingLogger())
    writer = RunEntryWriter(_run_dir(root), RUN_TYPE_AUTOTRADER, streams=sealer)
    stream = writer.open_stream(
        RunEntryMemberId.STATE_FRAMES, _RUN, None, stops='-',
        header_fields={'unit_name': _UNIT, 'cadence_timeframe': 'M1', 'cadence_s': 60.0})
    return sealer, stream


def _write_frames(stream, day: date, count: int, written_at: datetime,
                  microsecond: int = 412000, first_minute: int = 0) -> List[datetime]:
    """Write `count` frames a minute apart from 01:05 of a day; their frame times."""
    start = (datetime(day.year, day.month, day.day, 1, 5, 0, microsecond, tzinfo=timezone.utc)
             + timedelta(minutes=first_minute))
    times = [start + timedelta(minutes=minute) for minute in range(count)]
    for moment in times:
        assert stream.write(_frame(moment, written_at))
    return times


def _three_days(root: Path, written_at: datetime) -> List[datetime]:
    """
    A session over three trading days, two sealed and the third running: 3, 4 and 2 frames.

    Returns:
        Every frame time, oldest first
    """
    sealer, stream = _session(root)
    times = _write_frames(stream, _DAY_1, 3, written_at)
    sealer.seal(_DAY_1, _DAY_2)
    times += _write_frames(stream, _DAY_2, 4, written_at)
    sealer.seal(_DAY_2, _DAY_3)
    times += _write_frames(stream, _DAY_3, 2, written_at)
    stream.close()
    return times


def _write_series(root: Path, bar_times: List[datetime], worker: str = 'rsi_fast',
                  with_header: bool = True,
                  higher_bar_times: Optional[List[datetime]] = None,
                  sealer: Optional[RunStreamSealer] = None) -> None:
    """
    An indicator series stream of the session — one worker's RSI on M5, one value per bar, and
    where asked a second series of the same worker on M30.

    Args:
        root: The test's tree
        bar_times: The M5 bars' opening instants, oldest first; the first holds no value yet
        worker: The worker instance
        with_header: False opens the stream without its header line, as the moment before it lands
        higher_bar_times: The M30 bars' opening instants of a second series; None for none
        sealer: Seals each trading day as the bars' closes pass midnight; None seals nothing
    """
    writer = RunEntryWriter(root / 'autotrader' / 'my_profile' / _RUN, RUN_TYPE_AUTOTRADER,
                            streams=sealer)
    layers = [IndicatorSeriesLayer(
        title='RSI', price_format=PriceFormat(precision=2),
        range=ValueRange(min_value=0, max_value=100), plots=(Plot(id='rsi_value'),),
        layer=f'worker:{worker}', pane=worker, inputs={'period': 14}, timeframe='M5')]
    if higher_bar_times is not None:
        layers.append(IndicatorSeriesLayer(
            title='RSI higher', plots=(Plot(id='rsi_higher'),), layer=f'worker:{worker}:higher',
            pane=f'{worker}:higher', timeframe='M30'))
    stream = writer.open_stream(
        RunEntryMemberId.INDICATOR_SERIES, _RUN, None, stops='-',
        header_fields=({'unit_name': _UNIT, 'worker': worker, 'cadence_timeframe': 'M5',
                        'series': [layer.model_dump(mode='json') for layer in layers]}
                       if with_header else None),
        worker=worker)
    records = [(moment, 'M5', {'rsi_value': None if index == 0 else 40.0 + index})
               for index, moment in enumerate(bar_times)]
    records += [(moment, 'M30', {'rsi_higher': 50.0 + index})
                for index, moment in enumerate(higher_bar_times or [])]
    # A bar is recorded when it closes, so the M30 bar follows the M5 bars inside it (#579)
    minutes = {'M5': 5, 'M30': 30}
    by_close = sorted((moment + timedelta(minutes=minutes[timeframe]), moment, timeframe, values)
                      for moment, timeframe, values in records)
    day = bar_times[0].date()
    for closed_at, moment, timeframe, values in by_close:
        if sealer is not None and closed_at.date() > day:
            sealer.seal(day, closed_at.date())
            day = closed_at.date()
        assert stream.write({'bar_time': moment.isoformat(), 'timeframe': timeframe,
                             'values': values})
    stream.close()


def _declared_kinds() -> set:
    """The stream kinds the store declares, as the routes serve them."""
    return {member.recorded_stream_kind.value for member in RUN_ENTRY_MEMBERS
            if member.recorded_stream_kind is not None}


def _iso(moment: datetime) -> str:
    return moment.isoformat().replace('+00:00', 'Z')


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text.replace('Z', '+00:00'))


def _walk(client: TestClient, url: str, limit: int) -> Iterator[dict]:
    """
    A unit's window page by page, each from where the last one ended.

    Args:
        client: The API client
        url: The window's route
        limit: The most records a page holds

    Returns:
        The pages; one that does not move past the page before it fails the test
    """
    params: Dict[str, object] = {'limit': limit}
    while True:
        page = client.get(url, params=params).json()
        yield page
        if not page['truncated']:
            return
        assert page['next_from'] != params.get('from'), 'the next page starts where this one did'
        params['from'] = page['next_from']


def _follow(client: TestClient, held: Dict[int, datetime], counts: List[int]) -> None:
    """
    Follow a running unit one step, the way its document says: ask the timeline, then the window
    from the millisecond of the newest frame held, page by page, dropping the frames already held.

    Args:
        client: The API client
        held: The frames held so far, their time by their record_no — filled in
        counts: Each timeline answer's record count — appended to
    """
    timeline = client.get(_BASE)
    assert timeline.status_code == 200, timeline.json()
    counts.append(timeline.json()['streams'][0]['record_count'])
    params: Dict[str, object] = {'limit': 50}
    if held:
        params['from'] = _iso(floor_to_millisecond(max(held.values())))
    while True:
        answer = client.get(f'{_BASE}/window', params=params)
        assert answer.status_code == 200, answer.json()
        page = answer.json()
        for frame in page['state_frames']:
            moment = _parse(frame['frame_time'])
            # A frame already held keeps its number and its time in every answer
            assert held.setdefault(frame['record_no'], moment) == moment
        if not page['truncated']:
            return
        params['from'] = page['next_from']


@pytest.fixture
def client(tmp_path: Path):
    with patch('python.api.endpoints.reports_router.ReportStore',
               lambda: ReportStore(_index(tmp_path))):
        yield TestClient(create_app())


class TestTheTimeline:

    def test_a_running_unit_lists_its_stream_across_sealed_days_and_its_file(
            self, client, tmp_path):
        times = _three_days(tmp_path, datetime.now(timezone.utc))

        answer = client.get(_BASE).json()

        assert answer['unit_name'] == _UNIT and answer['run_id'] == _RUN
        assert answer['key'] == ['stream_kind', 'stream_name']
        (stream,) = answer['streams']
        assert (stream['stream_kind'], stream['stream_name'], stream['record_time_field']) == (
            'state_frames', 'state_frames', 'frame_time')
        assert stream['record_count'] == len(times) == 9
        assert _parse(stream['first_record_time']) == times[0]
        assert _parse(stream['last_record_time']) == times[-1]
        assert (stream['cadence_timeframe'], stream['cadence_s']) == ('M1', 60.0)
        assert answer['recording'] == 'current'

    def test_its_verdict_is_the_latest_frame_routes(self, client, tmp_path):
        _three_days(tmp_path, datetime.now(timezone.utc) - timedelta(hours=1))

        timeline = client.get(_BASE).json()
        latest = client.get(f'/api/v1/reports/runs/{_RUN}/state-frames/latest').json()

        assert timeline['recording'] == latest['units'][0]['recording'] == 'stopped'

    def test_its_verdict_is_judged_on_the_newest_frame(self, client, tmp_path):
        """Days written long ago do not make a session that wrote a frame just now look stopped."""
        now = datetime.now(timezone.utc)
        sealer, stream = _session(tmp_path)
        _write_frames(stream, _DAY_1, 3, now - timedelta(days=2))
        sealer.seal(_DAY_1, _DAY_2)
        _write_frames(stream, _DAY_2, 2, now - timedelta(days=1))
        _write_frames(stream, _DAY_2, 1, now)
        stream.close()

        timeline = client.get(_BASE).json()
        latest = client.get(f'/api/v1/reports/runs/{_RUN}/state-frames/latest').json()

        assert timeline['recording'] == latest['units'][0]['recording'] == 'current'

    def test_a_unit_before_its_first_seal_lists_its_running_file(self, client, tmp_path):
        now = datetime.now(timezone.utc)
        _, stream = _session(tmp_path)
        times = _write_frames(stream, _DAY_1, 3, now)
        stream.close()

        answer = client.get(_BASE).json()

        (row,) = answer['streams']
        assert row['record_count'] == 3
        assert (_parse(row['first_record_time']), _parse(row['last_record_time'])) == (
            times[0], times[-1])
        assert answer['recording'] == 'current'

    def test_it_lists_every_kind_the_store_declares(self, client, tmp_path):
        """A kind declared on a stream is claimed as served; a session recording it lists it."""
        times = _three_days(tmp_path, datetime.now(timezone.utc))
        _write_series(tmp_path, times[:2])

        answer = client.get(_BASE).json()
        window = client.get(f'{_BASE}/window', params={'limit': 1}).json()

        assert {row['stream_kind'] for row in answer['streams']} == _declared_kinds()
        assert set(window['keys']) == _declared_kinds()

    def test_a_stream_with_its_header_and_no_frame_counts_none(self, client, tmp_path):
        _, stream = _session(tmp_path)
        stream.close()

        (row,) = client.get(_BASE).json()['streams']

        assert row['record_count'] == 0
        assert row['first_record_time'] is None and row['last_record_time'] is None

    def test_a_stream_opened_before_its_header_names_why(self, client, tmp_path):
        (_run_dir(tmp_path) / IO_SUBDIR / STATE_FRAMES_FILE).touch()

        answer = client.get(_BASE)

        assert answer.status_code == 404
        assert answer.json()['error'] == 'state_frame_not_written_yet'


class TestEveryAbsenceNamesItsCause:

    @pytest.mark.parametrize('suffix', ['', '/window'])
    def test_an_unknown_run(self, client, suffix):
        answer = client.get(f'/api/v1/reports/runs/19990101_000000_00000000/units/{_UNIT}'
                            f'/recorded-streams{suffix}')

        assert answer.status_code == 404 and answer.json()['error'] == 'run_not_found'

    @pytest.mark.parametrize('suffix', ['', '/window'])
    def test_a_run_that_records_no_stream(self, client, tmp_path, suffix):
        _run_dir(tmp_path)

        answer = client.get(f'{_BASE}{suffix}')

        assert answer.status_code == 404 and answer.json()['error'] == 'streams_not_recorded'

    @pytest.mark.parametrize('suffix', ['', '/window'])
    def test_a_unit_the_run_does_not_record(self, client, tmp_path, suffix):
        _three_days(tmp_path, datetime.now(timezone.utc))

        answer = client.get(f'/api/v1/reports/runs/{_RUN}/units/other_unit/recorded-streams'
                            f'{suffix}')

        assert answer.status_code == 404 and answer.json()['error'] == 'unit_not_found'

    def test_a_stream_of_another_schema_is_unreadable(self, client, tmp_path):
        stream_file = _run_dir(tmp_path) / IO_SUBDIR / STATE_FRAMES_FILE
        stream_file.write_text('{"record_kind": "header", "stream": "state_frames", '
                               '"schema_version": 999, "run_id": "x", "unit_name": "my_session", '
                               '"cadence_timeframe": "M1", "cadence_s": 60.0}\n', encoding='utf-8')

        answer = client.get(_BASE)

        assert answer.status_code == 409 and answer.json()['error'] == 'artifact_unreadable'


class TestTheWindow:

    def test_left_open_it_serves_the_whole_stream_and_says_which_instants(
            self, client, tmp_path):
        times = _three_days(tmp_path, datetime.now(timezone.utc))

        answer = client.get(f'{_BASE}/window').json()

        assert [_parse(frame['frame_time']) for frame in answer['state_frames']] == times
        assert [frame['record_no'] for frame in answer['state_frames']] == list(range(1, 10))
        assert answer['keys'] == {'state_frames': ['record_no'], 'indicator_series': ['layer']}
        assert answer['indicator_series'] == []
        assert (answer['matched'], answer['returned'], answer['limit']) == (
            9, 9, MAX_WINDOW_RECORDS)
        assert answer['truncated'] is False and answer['next_from'] is None
        assert _parse(answer['window']['from']) == times[0].replace(microsecond=412000)
        assert _parse(answer['window']['to']) == times[-1].replace(microsecond=413000)

    @pytest.mark.parametrize('limit', [1, 2, 4, 9])
    def test_walking_the_pages_meets_every_frame_once(self, client, tmp_path, limit):
        times = _three_days(tmp_path, datetime.now(timezone.utc))
        seen: List[int] = []
        page = client.get(f'{_BASE}/window', params={'limit': limit}).json()
        seen += [frame['record_no'] for frame in page['state_frames']]
        while page['truncated']:
            page = client.get(f'{_BASE}/window',
                              params={'from': page['next_from'], 'limit': limit}).json()
            seen += [frame['record_no'] for frame in page['state_frames']]

        assert seen == list(range(1, len(times) + 1))

    def test_a_window_across_a_day_boundary_serves_both_sides(self, client, tmp_path):
        times = _three_days(tmp_path, datetime.now(timezone.utc))

        answer = client.get(f'{_BASE}/window', params={
            'from': _iso(times[1]), 'to': _iso(times[5])}).json()

        assert [_parse(frame['frame_time']) for frame in answer['state_frames']] == times[1:5]
        assert [frame['record_no'] for frame in answer['state_frames']] == [2, 3, 4, 5]

    def test_a_bound_left_out_is_the_millisecond_of_a_record_never_finer(self, client, tmp_path):
        """A client keeps time in milliseconds, so a bound it is handed back is one it can send."""
        _, stream = _session(tmp_path)
        times = _write_frames(stream, _DAY_1, 3, datetime.now(timezone.utc), microsecond=412789)
        stream.close()

        answer = client.get(f'{_BASE}/window').json()

        assert _parse(answer['window']['from']) == times[0].replace(microsecond=412000)
        assert _parse(answer['window']['to']) == times[-1].replace(microsecond=413000)
        assert [_parse(frame['frame_time']) for frame in answer['state_frames']] == times

    @pytest.mark.parametrize('params', [
        {'to': '2026-11-30T00:00:00Z'},
        {'from': '2026-12-04T00:00:00Z'},
    ], ids=['before-the-stream', 'after-the-stream'])
    def test_a_window_without_a_record_resolves_no_bound(self, client, tmp_path, params):
        """
        A bound left out is resolved from the records the window holds, so a window holding none
        leaves it null — never an end before its start, which the route itself would refuse.
        """
        _three_days(tmp_path, datetime.now(timezone.utc))

        answer = client.get(f'{_BASE}/window', params=params).json()

        assert answer['state_frames'] == [] and answer['matched'] == 0
        assert answer['truncated'] is False and answer['next_from'] is None
        for bound in ('from', 'to'):
            if bound in params:
                assert _parse(answer['window'][bound]) == _parse(params[bound])
            else:
                assert answer['window'][bound] is None, bound

    def test_a_stream_holding_its_header_alone_resolves_no_bound(self, client, tmp_path):
        _, stream = _session(tmp_path)
        stream.close()

        answer = client.get(f'{_BASE}/window').json()

        assert answer['window'] == {'from': None, 'to': None}
        assert (answer['matched'], answer['returned'], answer['state_frames']) == (0, 0, [])

    def test_seeking_serves_the_first_frame_at_or_after_the_instant(self, client, tmp_path):
        times = _three_days(tmp_path, datetime.now(timezone.utc))

        answer = client.get(f'{_BASE}/window', params={
            'from': _iso(times[4] - timedelta(seconds=20)), 'limit': 1}).json()

        (frame,) = answer['state_frames']
        assert _parse(frame['frame_time']) == times[4] and frame['record_no'] == 5
        assert answer['truncated'] is True
        assert _parse(answer['next_from']) == times[5].replace(microsecond=412000)

    @pytest.mark.parametrize('limit', [0, MAX_WINDOW_RECORDS + 1])
    def test_a_limit_outside_the_ceiling_is_refused_never_clamped(self, client, tmp_path, limit):
        _three_days(tmp_path, datetime.now(timezone.utc))

        answer = client.get(f'{_BASE}/window', params={'limit': limit})

        assert answer.status_code == 400 and answer.json()['error'] == 'invalid_limit'

    def test_a_window_that_ends_before_it_starts_is_refused(self, client, tmp_path):
        _three_days(tmp_path, datetime.now(timezone.utc))

        answer = client.get(f'{_BASE}/window', params={
            'from': '2026-12-02T00:00:00Z', 'to': '2026-12-01T00:00:00Z'})

        assert answer.status_code == 400 and answer.json()['error'] == 'invalid_range'

    def test_an_instant_that_is_not_iso_is_refused(self, client, tmp_path):
        _three_days(tmp_path, datetime.now(timezone.utc))

        answer = client.get(f'{_BASE}/window', params={'from': 'yesterday'})

        assert answer.status_code == 400 and answer.json()['error'] == 'invalid_timestamp'


class TestFollowingASessionWhileItWrites:
    """
    A running session is followed by asking (#380): the timeline every second or two, and the
    window from the newest frame held whenever the timeline moved. The session here writes and
    seals a trading day on a thread of its own while the routes are asked.
    """

    def test_following_meets_every_frame_once_across_a_seal(self, client, tmp_path):
        now = datetime.now(timezone.utc)
        sealer, stream = _session(tmp_path)
        written: List[datetime] = []
        failures: List[BaseException] = []
        # The session goes on only once the follower has seen the stage it is in, so the answers
        # come from before the seal and from after it, whatever the pace of the two threads
        followed_first_day = threading.Event()
        followed_after_seal = threading.Event()

        def run_session() -> None:
            try:
                written.extend(_write_frames(stream, _DAY_1, 300, now))
                followed_first_day.wait(timeout=30)
                sealer.seal(_DAY_1, _DAY_2)
                written.extend(_write_frames(stream, _DAY_2, 100, now))
                followed_after_seal.wait(timeout=30)
                written.extend(_write_frames(stream, _DAY_2, 200, now, first_minute=100))
            except BaseException as e:
                failures.append(e)

        session = threading.Thread(target=run_session)
        held: Dict[int, datetime] = {}
        counts: List[int] = []
        session.start()
        while session.is_alive():
            _follow(client, held, counts)
            if counts[-1]:
                followed_first_day.set()
            if counts[-1] > 300:
                followed_after_seal.set()
        session.join()
        stream.close()
        _follow(client, held, counts)

        assert not failures, failures
        assert counts == sorted(counts)
        assert any(0 < count <= 300 for count in counts)
        assert any(300 < count < len(written) for count in counts)
        assert sorted(held) == list(range(1, len(written) + 1))
        assert [held[number] for number in sorted(held)] == written


class TestTheIndicatorSeries:
    """
    A drawing worker's series beside the state frames (#379): one timeline row per worker, served in
    the window as one entry per layer, its bars in parallel arrays — merged with the frames by time,
    so walking the pages meets every record of every stream once.
    """

    def _bars(self, count: int) -> List[datetime]:
        start = datetime(2026, 12, 1, 1, 5, 0, 412000, tzinfo=timezone.utc)
        return [start + timedelta(minutes=5 * index) for index in range(count)]

    def test_each_drawing_worker_is_a_row_of_the_timeline(self, client, tmp_path):
        _three_days(tmp_path, datetime.now(timezone.utc))
        bars = self._bars(4)
        _write_series(tmp_path, bars)

        rows = {row['stream_name']: row for row in client.get(_BASE).json()['streams']}

        series = rows['rsi_fast']
        assert series['stream_kind'] == 'indicator_series'
        assert series['record_time_field'] == 'bar_time'
        assert series['record_count'] == 4
        assert (series['cadence_timeframe'], series['cadence_s']) == ('M5', 300.0)
        assert _parse(series['first_record_time']) == bars[0]
        assert _parse(series['last_record_time']) == bars[-1]

    def test_the_window_serves_one_entry_per_layer_in_parallel_arrays(self, client, tmp_path):
        _three_days(tmp_path, datetime.now(timezone.utc))
        bars = self._bars(3)
        _write_series(tmp_path, bars)

        (entry,) = client.get(f'{_BASE}/window').json()['indicator_series']

        assert (entry['layer'], entry['pane'], entry['timeframe']) == (
            'worker:rsi_fast', 'rsi_fast', 'M5')
        assert [_parse(moment) for moment in entry['times']] == bars
        assert entry['data'] == {'rsi_value': [None, 41.0, 42.0]}
        assert entry['range'] == {'min_value': 0.0, 'max_value': 100.0}

    def test_a_worker_on_two_timeframes_serves_each_series_its_own_bars(self, client, tmp_path):
        _three_days(tmp_path, datetime.now(timezone.utc))
        bars = self._bars(7)
        _write_series(tmp_path, bars, higher_bar_times=[bars[0]])

        entries = {entry['layer']: entry
                   for entry in client.get(f'{_BASE}/window').json()['indicator_series']}

        lower, higher = entries['worker:rsi_fast'], entries['worker:rsi_fast:higher']
        assert (lower['timeframe'], higher['timeframe']) == ('M5', 'M30')
        assert [_parse(moment) for moment in lower['times']] == bars
        assert len(lower['data']['rsi_value']) == len(bars)
        assert [_parse(moment) for moment in higher['times']] == [bars[0]]
        assert higher['data'] == {'rsi_higher': [50.0]}

    @pytest.mark.parametrize('sealed', [False, True])
    @pytest.mark.parametrize('limit', [1, 2, 4, 5, 100])
    def test_walking_the_pages_meets_every_bar_of_a_worker_on_two_timeframes(
            self, client, tmp_path, limit, sealed):
        """
        The higher bar carries the earliest opening instant and stands last in the file: cut in
        the order written, the first page ended before it and every later one began after it.
        Sealed, a bar opened before midnight and closed after it lies in the next day's record.
        """
        run_dir = _run_dir(tmp_path)
        start = datetime(2026, 12, 1, 23, 20, tzinfo=timezone.utc)
        bars = [start + timedelta(minutes=5 * index) for index in range(12)]
        _write_series(tmp_path, bars, higher_bar_times=[bars[0], bars[6]],
                      sealer=RunStreamSealer(RecordingLogger()) if sealed else None)
        assert (run_dir / 'days').is_dir() == sealed
        seen: Dict[str, List[datetime]] = {'M5': [], 'M30': []}
        for page in _walk(client, f'{_BASE}/window', limit):
            for entry in page['indicator_series']:
                seen[entry['timeframe']] += [_parse(moment) for moment in entry['times']]

        assert seen == {'M5': bars, 'M30': [bars[0], bars[6]]}
        (row,) = client.get(_BASE).json()['streams']
        assert _parse(row['last_record_time']) == bars[-1]

    def test_the_latest_record_is_the_newest_bar_not_the_last_line(self, client, tmp_path):
        _run_dir(tmp_path)
        bars = self._bars(6)
        _write_series(tmp_path, bars, higher_bar_times=[bars[0]])

        (row,) = client.get(_BASE).json()['streams']
        window = client.get(f'{_BASE}/window').json()['window']

        assert (_parse(row['first_record_time']), _parse(row['last_record_time'])) == (
            bars[0], bars[-1])
        assert _parse(window['to']) == bars[-1] + timedelta(milliseconds=1)

    @pytest.mark.parametrize('limit', [1, 2, 5, 13])
    def test_walking_the_pages_meets_every_record_of_every_stream_once(
            self, client, tmp_path, limit):
        frame_times = _three_days(tmp_path, datetime.now(timezone.utc))
        bars = self._bars(4)
        _write_series(tmp_path, bars)
        frames_seen: List[int] = []
        bars_seen: List[datetime] = []
        for page in _walk(client, f'{_BASE}/window', limit):
            frames_seen += [frame['record_no'] for frame in page['state_frames']]
            for entry in page['indicator_series']:
                bars_seen += [_parse(moment) for moment in entry['times']]
            assert page['returned'] == (len(page['state_frames']) + sum(
                len(entry['times']) for entry in page['indicator_series']))

        assert frames_seen == list(range(1, len(frame_times) + 1))
        assert bars_seen == bars

    def test_a_unit_that_records_only_its_series_is_served(self, client, tmp_path):
        _run_dir(tmp_path)
        _write_series(tmp_path, self._bars(2))

        timeline = client.get(_BASE).json()
        window = client.get(f'{_BASE}/window').json()

        assert [row['stream_kind'] for row in timeline['streams']] == ['indicator_series']
        assert timeline['recording'] is None
        assert window['state_frames'] == [] and len(window['indicator_series']) == 1

    def test_a_series_another_unit_recorded_is_not_this_ones(self, client, tmp_path):
        _run_dir(tmp_path)
        _write_series(tmp_path, self._bars(2))

        answer = client.get(_BASE.replace(_UNIT, 'another_session'))

        assert answer.status_code == 404 and answer.json()['error'] == 'unit_not_found'


_BACKTEST = '20261202_090000_cd34ef56'


class TestABacktestsScenarios:
    """
    Each scenario of a backtest is a unit with streams of its own (#579): served by the same two
    routes, in the same shapes, one file per scenario and stream.
    """

    @staticmethod
    def _url(unit_name: str) -> str:
        return f'/api/v1/reports/runs/{_BACKTEST}/units/{unit_name}/recorded-streams'

    @staticmethod
    def _backtest(root: Path, declares_windows: bool = True) -> RunEntryWriter:
        """
        Register a backtest of three scenarios: `february` and `march` record, `april` does not.

        Args:
            root: The test's tree
            declares_windows: False registers it as a run from before the windows were recorded

        Returns:
            The run's writer
        """
        run_dir = root / 'scenario_sets' / 'my_set' / _BACKTEST
        (run_dir / IO_SUBDIR).mkdir(parents=True)
        windows = [DataWindow(unit_name=name, start_date='2026-02-01T00:00:00+00:00')
                   for name in ('february', 'march', 'april')]
        RunIndex(_index(root)).register_run(
            RunHeader(run_id=_BACKTEST, start_time=datetime(2026, 12, 2, 9, tzinfo=timezone.utc),
                      run_type=RUN_TYPE_SIMULATION, run_name='my_set',
                      ticks_from=TicksFrom.ARCHIVE,
                      data_windows=windows if declares_windows else None), run_dir)
        return RunEntryWriter(run_dir, RUN_TYPE_SIMULATION)

    @staticmethod
    def _record(writer: RunEntryWriter, scenario: str, day: date, count: int,
                ended: bool = True) -> List[datetime]:
        """A scenario's frames, a minute apart, and its RSI on M5; the frame times."""
        frames = writer.open_stream(
            RunEntryMemberId.SCENARIO_STATE_FRAMES, _BACKTEST, None, stops='-', scenario=scenario,
            header_fields={'unit_name': scenario, 'cadence_timeframe': 'M1', 'cadence_s': 60.0})
        now = datetime.now(timezone.utc)
        times = _write_frames(frames, day, count, now)
        if ended:
            assert frames.write({**_frame(times[-1], now), 'written_for': 'shutdown'})
            times.append(times[-1])
        frames.close()
        layer = IndicatorSeriesLayer(title='RSI', plots=(Plot(id='rsi_value'),),
                                     layer='worker:rsi_fast', pane='rsi_fast', timeframe='M5')
        series = writer.open_stream(
            RunEntryMemberId.SCENARIO_INDICATOR_SERIES, _BACKTEST, None, stops='-',
            scenario=scenario, worker='rsi_fast',
            header_fields={'unit_name': scenario, 'worker': 'rsi_fast', 'cadence_timeframe': 'M5',
                           'series': [layer.model_dump(mode='json')]})
        for moment in times[::5]:
            assert series.write({'bar_time': moment.isoformat(), 'timeframe': 'M5',
                                 'values': {'rsi_value': 50.0}})
        series.close()
        return times

    def test_each_scenario_serves_its_own_streams(self, client, tmp_path):
        writer = self._backtest(tmp_path)
        february = self._record(writer, 'february', date(2026, 2, 2), 10)
        march = self._record(writer, 'march', date(2026, 3, 2), 20)

        for name, times in (('february', february), ('march', march)):
            timeline = client.get(self._url(name)).json()
            window = client.get(f'{self._url(name)}/window').json()

            rows = {row['stream_kind']: row for row in timeline['streams']}
            assert timeline['unit_name'] == window['unit_name'] == name
            assert set(rows) == _declared_kinds()
            assert rows['state_frames']['record_count'] == len(times)
            assert rows['state_frames']['stream_name'] == 'state_frames'
            assert rows['indicator_series']['stream_name'] == 'rsi_fast'
            assert [_parse(frame['frame_time']) for frame in window['state_frames']] == times
            assert [_parse(moment) for moment in window['indicator_series'][0]['times']] == (
                times[::5])

    @pytest.mark.parametrize('ended, verdict', [(True, 'ended'), (False, None)])
    def test_its_recording_is_judged_only_at_its_end(self, client, tmp_path, ended, verdict):
        self._record(self._backtest(tmp_path), 'february', date(2026, 2, 2), 3, ended=ended)

        assert client.get(self._url('february')).json()['recording'] == verdict

    @pytest.mark.parametrize('limit', [1, 3, 7])
    def test_walking_its_pages_meets_every_frame_once(self, client, tmp_path, limit):
        times = self._record(self._backtest(tmp_path), 'february', date(2026, 2, 2), 25)
        seen: List[int] = []
        for page in _walk(client, f"{self._url('february')}/window", limit):
            seen += [frame['record_no'] for frame in page['state_frames']]

        assert seen == list(range(1, len(times) + 1))

    @pytest.mark.parametrize('suffix', ['', '/window'])
    @pytest.mark.parametrize('unit_name, error', [
        ('april', 'streams_not_recorded'),
        ('may', 'unit_not_found'),
        ('%2E%2E', 'unit_not_found'),
        ('february.jsonl', 'unit_not_found'),
    ])
    def test_a_unit_without_a_stream_names_why(self, client, tmp_path, suffix, unit_name, error):
        self._record(self._backtest(tmp_path), 'february', date(2026, 2, 2), 3)

        answer = client.get(f'{self._url(unit_name)}{suffix}')

        assert answer.status_code == 404 and answer.json()['error'] == error

    @pytest.mark.parametrize('declares_windows', [True, False])
    def test_a_backtest_that_recorded_nothing_says_so(self, client, tmp_path, declares_windows):
        self._backtest(tmp_path, declares_windows)

        answer = client.get(self._url('february'))

        assert answer.status_code == 404 and answer.json()['error'] == 'streams_not_recorded'

    def test_a_run_from_before_the_windows_still_knows_what_it_recorded(self, client, tmp_path):
        self._record(self._backtest(tmp_path, declares_windows=False), 'february',
                     date(2026, 2, 2), 3)

        assert client.get(self._url('february')).status_code == 200
        assert client.get(self._url('march')).json()['error'] == 'unit_not_found'

    def test_the_latest_frame_route_stays_a_sessions(self, client, tmp_path):
        self._record(self._backtest(tmp_path), 'february', date(2026, 2, 2), 3)

        answer = client.get(f'/api/v1/reports/runs/{_BACKTEST}/state-frames/latest')

        assert answer.json()['error'] == 'state_frames_not_recorded'
