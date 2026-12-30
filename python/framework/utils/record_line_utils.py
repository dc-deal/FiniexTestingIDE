"""
The records kept as one append-only file, a JSON document per line.

A write can be cut off — the machine stops, the disk is full. What such a file needs is that the
damage stays in that one line: the next line starts on a line of its own, and a reader is told
where a line could not be read instead of finding one record fewer.
"""

from pathlib import Path
from typing import List, Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from python.framework.utils.file_utils import create_directory

RecordModel = TypeVar('RecordModel', bound=BaseModel)


def append_record_line(path: Path, record: BaseModel, holds: str) -> None:
    """
    Append one record. Where the line before it was cut off, that line is ended first, so the new
    record is not lost with it.

    Args:
        path: The record file; its directory is created when missing
        record: The record
        holds: What the file is to hold, as a refused directory's message names it
    """
    create_directory(path.parent, holds=holds)
    with path.open('ab+') as stream:
        if stream.tell() > 0:
            stream.seek(-1, 2)
            if stream.read(1) != b'\n':
                stream.write(b'\n')
        stream.write(record.model_dump_json().encode('utf-8') + b'\n')


def read_record_lines(path: Path, model: Type[RecordModel]) -> List[Optional[RecordModel]]:
    """
    Every line of a record file, oldest first.

    Args:
        path: The record file
        model: What a line holds

    Returns:
        One entry per line; None for a line that could not be read — the tail of a write that was
        cut off, or a line this version cannot read. Empty without a file
    """
    if not path.exists():
        return []
    records: List[Optional[RecordModel]] = []
    for line in path.read_bytes().split(b'\n'):
        if not line.strip():
            continue
        try:
            records.append(model.model_validate_json(line))
        except ValidationError:
            records.append(None)
    return records
