"""
FiniexTestingIDE - Run Stream Hot File

A run stream's own file as a page reads it: its lines in hand, each parsed only when it is asked
for (#579).

A session starts its file afresh every trading day, so parsing it whole cost little. A backtest
writes one file per scenario, however long the backtest: measured 2026-12-27, a page of a scenario
thirty days long — 41,424 frames, 67 MB — took 2.9 s, almost all of it spent parsing frames the page
does not hold. Where the records come in the order of their time, the window's two edges are found
by bisection, so a page parses about thirty lines beside the ones it serves.

A record that carries no time cannot be placed on a page and makes the stream unreadable where it
is read — in a file that is bisected, on the lines probed and served, not on every line.
"""

import bisect
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from python.framework.constants.run_layout_constants import STREAM_HEADER_KIND
from python.framework.exceptions.report_artifact_errors import ReportArtifactUnreadableError
from python.framework.reporting.io.run_stream_day_record import record_time_of
from python.framework.reporting.io.run_stream_reader import is_stream_header, parse_stream_line
from python.framework.types.run_stream_types import StreamTimeWindow


class RunStreamHotFile:
    """One read of a stream's own file; a record is named by its position after the header."""

    def __init__(self, path: Path, time_fields: Tuple[str, ...]):
        """
        Read the file's bytes and find its lines, its header and a last line cut off.

        Args:
            path: The stream's file
            time_fields: The fields a record takes its time from, the first one it carries
        """
        self._path = Path(path)
        self._time_fields = time_fields
        pieces = self._path.read_bytes().split(b'\n')
        # The piece after the last newline: empty when the file ends on one
        trailing = pieces.pop()
        self._lines: List[Tuple[int, bytes]] = [
            (index + 1, piece) for index, piece in enumerate(pieces) if piece.strip()]
        self.truncated_tail = False
        self._last_unterminated = False
        if trailing.strip():
            # Complete JSON is a record whose newline was not written; anything else was cut off
            if parse_stream_line(trailing, self._path, complete=False,
                                 where='the last line') is None:
                self.truncated_tail = True
            else:
                self._lines.append((len(pieces) + 1, trailing))
                self._last_unterminated = True
        self._parsed: Dict[int, Dict[str, Any]] = {}
        self.header: Optional[Dict[str, Any]] = None
        if self._lines and is_stream_header(self.record_of(0)):
            self.header = self._parsed.pop(0)
            self._lines.pop(0)
        # A further header line is no record, as for the whole read; only a line that holds the
        # word is parsed to tell
        marker = STREAM_HEADER_KIND.encode()
        self._lines = [
            (line_no, line) for line_no, line in self._lines
            if marker not in line or not is_stream_header(parse_stream_line(
                line, self._path, complete=True, where=f'line {line_no}'))]
        self._parsed.clear()

    def record_of(self, position: int) -> Dict[str, Any]:
        """
        One record, parsed when it is first asked for.

        Args:
            position: Its position among the file's records, from 0

        Returns:
            The record
        """
        record = self._parsed.get(position)
        if record is None:
            line_no, line = self._lines[position]
            record = parse_stream_line(line, self._path, complete=True, where=f'line {line_no}')
            self._parsed[position] = record
        return record

    def time_of(self, position: int) -> datetime:
        """
        One record's time.

        Args:
            position: Its position among the file's records, from 0

        Returns:
            The instant; a record without one makes the stream unreadable
        """
        moment = record_time_of(self.record_of(position), self._time_fields)
        if moment is None:
            raise record_without_time(self._path)
        return moment

    def is_unterminated(self, position: int) -> bool:
        """
        Whether a record is the file's last line and its newline was never written.

        Args:
            position: Its position among the file's records, from 0

        Returns:
            True for that line
        """
        return self._last_unterminated and position == len(self._lines) - 1

    def newest_time(self, time_ordered: bool) -> Optional[datetime]:
        """
        The latest time among the file's records.

        Args:
            time_ordered: Whether the stream is written in the order of its records' time

        Returns:
            The instant, or None when the file holds no record
        """
        if not self._lines:
            return None
        if time_ordered:
            return self.time_of(len(self._lines) - 1)
        return max(self.time_of(position) for position in range(len(self._lines)))

    def positions_within(self, window: StreamTimeWindow, time_ordered: bool) -> Sequence[int]:
        """
        The records whose time lies inside a window.

        Args:
            window: The stretch to read
            time_ordered: Whether the stream is written in the order of its records' time — then
                only the lines the bisection probes are parsed

        Returns:
            Their positions, in the order written
        """
        everything = range(len(self._lines))
        if not time_ordered:
            return [position for position in everything if window.holds(self.time_of(position))]
        first = (bisect.bisect_left(everything, window.since, key=self.time_of)
                 if window.since is not None else 0)
        end = (bisect.bisect_left(everything, window.until, key=self.time_of)
               if window.until is not None else len(self._lines))
        return range(first, max(first, end))


def record_without_time(path: Path) -> ReportArtifactUnreadableError:
    """
    The error for a stream read by pages whose record carries no time to place it by.

    Args:
        path: The file the record lies in — a day record or the stream's own file

    Returns:
        The error, to raise
    """
    return ReportArtifactUnreadableError(
        path.name, str(path), 'a record carries no time, so it cannot be placed on a page',
        served_cause='a record carries no time, so it cannot be placed on a page')
