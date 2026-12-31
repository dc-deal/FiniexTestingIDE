"""
The records kept one JSON document per line (#641, #576): a write that was cut off costs its own line
and nothing around it.
"""

from pathlib import Path

import pytest
from pydantic import BaseModel

from python.framework.utils.record_line_utils import append_record_line, read_record_lines


class _Entry(BaseModel):
    name: str


@pytest.fixture
def path(tmp_path) -> Path:
    return tmp_path / 'kept' / 'record.jsonl'


def test_records_read_back_in_their_order(path):
    assert read_record_lines(path, _Entry) == []
    for name in ('a', 'b · c'):
        append_record_line(path, _Entry(name=name), holds='a test record')
    assert [entry.name for entry in read_record_lines(path, _Entry)] == ['a', 'b · c']


@pytest.mark.parametrize('cut', [b'{"name": "x', '{"name": "·'.encode('utf-8')[:-1], b'{"other": 1}'])
def test_a_line_that_cannot_be_read_costs_only_itself(path, cut):
    append_record_line(path, _Entry(name='a'), holds='a test record')
    with path.open('ab') as stream:
        stream.write(cut)
    append_record_line(path, _Entry(name='b'), holds='a test record')
    assert read_record_lines(path, _Entry) == [_Entry(name='a'), None, _Entry(name='b')]


def test_a_separator_character_inside_a_value_ends_no_line(path):
    append_record_line(path, _Entry(name='a\u2028b\x85c'), holds='a test record')
    assert read_record_lines(path, _Entry) == [_Entry(name='a\u2028b\x85c')]
