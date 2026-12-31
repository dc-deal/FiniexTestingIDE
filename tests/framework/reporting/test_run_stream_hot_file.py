"""
FiniexTestingIDE - Run Stream Hot File Tests (#579)

A stream's own file read for a page. Where the records come in the order of their time the window is
found by bisection and only the probed and the served lines are parsed — a backtest's stream is one
file, however long the backtest. The bisected answer is held to the one a whole read gives, on the
same file and over every window and limit.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

import pytest

import python.framework.reporting.io.run_stream_hot_file as hot_file_module
from python.framework.exceptions.report_artifact_errors import ReportArtifactUnreadableError
from python.framework.reporting.io.run_stream_hot_file import RunStreamHotFile
from python.framework.reporting.io.run_stream_union_reader import read_stream_page
from python.framework.types.run_stream_types import StreamTimeWindow

_T0 = datetime(2026, 2, 2, 1, 5, 0, 412000, tzinfo=timezone.utc)
_FIELDS = ('frame_time',)
_HEADER = {'record_kind': 'header', 'stream': 'state_frames'}


def _write(path: Path, minutes: List[float], tail: str = '', header: bool = True) -> Path:
    """A stream file with one record per minute given, and a tail written as it stands."""
    lines = [json.dumps(_HEADER)] if header else []
    lines += [json.dumps({'record_kind': 'frame', 'n': index,
                          'frame_time': (_T0 + timedelta(minutes=minute)).isoformat()})
              for index, minute in enumerate(minutes)]
    path.write_text('\n'.join(lines) + '\n' + tail, encoding='utf-8')
    return path


def _page(path: Path, since: Optional[datetime], until: Optional[datetime], limit: int,
          time_ordered: bool):
    return read_stream_page(path, lambda: [], _FIELDS, StreamTimeWindow(since, until), limit,
                            time_ordered)


class TestTheBisectedPageIsTheWholeRead:

    @pytest.mark.parametrize('limit', [1, 2, 3, 50])
    def test_over_every_window(self, tmp_path, limit):
        # Two frames share an instant, two more a millisecond
        path = _write(tmp_path / 's.jsonl', [0, 1, 1, 2, 3, 3.000001, 4, 7])
        edges = [None] + [_T0 + timedelta(minutes=half / 2) for half in range(-1, 17)]
        for since in edges:
            for until in edges:
                if since is not None and until is not None and since >= until:
                    continue
                assert _page(path, since, until, limit, True) == _page(
                    path, since, until, limit, False), (since, until)

    @pytest.mark.parametrize('tail, truncated, count', [
        ('{"record_kind": "frame", "frame_ti', True, 3),
        (json.dumps({'frame_time': (_T0 + timedelta(minutes=9)).isoformat()}), False, 4),
        ('\n\n', False, 3),
    ], ids=['cut-off', 'newline-missing', 'empty-lines'])
    def test_with_an_unfinished_tail(self, tmp_path, tail, truncated, count):
        path = _write(tmp_path / 's.jsonl', [0, 1, 2], tail)

        page = _page(path, None, None, 10, True)

        assert page == _page(path, None, None, 10, False)
        assert (page.truncated_tail, page.matched) == (truncated, count)
        assert page.last_unterminated is (count == 4)

    @pytest.mark.parametrize('minutes, header', [([], True), ([], False), ([0, 1], False)],
                             ids=['header-alone', 'empty', 'no-header'])
    def test_without_a_header_or_a_record(self, tmp_path, minutes, header):
        path = _write(tmp_path / 's.jsonl', minutes, header=header)

        page = _page(path, None, None, 10, True)

        assert page == _page(path, None, None, 10, False)
        assert page.header == (_HEADER if header else None)
        assert page.matched == len(minutes)


    def test_a_further_header_line_is_no_record(self, tmp_path):
        path = _write(tmp_path / 's.jsonl', [0, 1], json.dumps(_HEADER) + '\n' + json.dumps(
            {'frame_time': (_T0 + timedelta(minutes=2)).isoformat()}) + '\n')

        page = _page(path, None, None, 10, True)

        assert page == _page(path, None, None, 10, False)
        assert (page.header, page.matched, page.record_nos) == (_HEADER, 3, [1, 2, 3])


class TestWhatAPageParses:

    def test_a_page_parses_the_probed_and_the_served_lines(self, tmp_path, monkeypatch):
        path = _write(tmp_path / 's.jsonl', list(range(4096)))
        parsed: List[str] = []
        real_parse = hot_file_module.parse_stream_line
        monkeypatch.setattr(hot_file_module, 'parse_stream_line', lambda *args, **kwargs: (
            parsed.append(kwargs['where']) or real_parse(*args, **kwargs)))

        page = _page(path, _T0 + timedelta(minutes=2000), _T0 + timedelta(minutes=3000), 10, True)

        assert (page.matched, len(page.records)) == (1000, 10)
        assert page.record_nos == list(range(2001, 2011))
        # Twelve probes per edge, the page, the record after it, the newest record and the header
        assert len(parsed) <= 2 * 13 + 10 + 3

    def test_a_record_without_its_time_is_refused_where_it_is_read(self, tmp_path):
        path = _write(tmp_path / 's.jsonl', [0, 1, 2], '{"record_kind": "frame"}\n')
        hot = RunStreamHotFile(path, _FIELDS)

        assert hot.time_of(0) == _T0
        with pytest.raises(ReportArtifactUnreadableError, match='carries no time'):
            hot.time_of(3)

    def test_a_damaged_line_names_its_number(self, tmp_path):
        path = _write(tmp_path / 's.jsonl', [0, 1], 'not json\n')

        with pytest.raises(ReportArtifactUnreadableError, match='line 4'):
            RunStreamHotFile(path, _FIELDS).record_of(2)
