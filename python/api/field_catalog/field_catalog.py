"""
The field catalog: what each served field is called, means and can hold, one entry per key.

A consumer that finds a key and no word for it coins one, and the next screen coins another. So the
label, the document and the example are declared here once, and what a field already says about
itself is read from it: the hint is the first sentence of its docstring, the values are its enum's.

Held by `tests/framework/api/test_field_catalog.py`: every field of a covered model has an entry and
every entry a field, one key keeps one meaning wherever it is served, and no two keys share a label.
A model joins `COVERED_MODELS` together with the entries of its fields.
"""

import re
from enum import StrEnum
from typing import Dict, List, Optional, Tuple, Type, get_args

from pydantic import BaseModel

from python.api.field_catalog.run_block_field_entries import RUN_BLOCK_FIELD_ENTRIES
from python.api.field_catalog.run_header_field_entries import RUN_HEADER_FIELD_ENTRIES
from python.api.field_catalog.run_list_field_entries import RUN_LIST_FIELD_ENTRIES
from python.framework.types.api.field_catalog_types import (
    FieldCatalogResponse,
    FieldEntry,
    FieldRow,
    FieldValueRow,
    ServedField,
)
from python.framework.types.api.report_types import (
    DataWindow,
    RunHeader,
    RunInfo,
    RunListResponse,
    RunResultFigures,
)
from python.framework.types.run_origin_types import (
    CodeIdentity,
    ComponentIdentity,
    RepositoryState,
    RunOrigin,
)
from python.framework.types.served_model import ServedModel
from python.framework.types.twin_pairing_types import StrategyChange, TwinPairingRecord

# The served models whose every field has an entry
COVERED_MODELS: Tuple[Type[ServedModel], ...] = (
    RunOrigin,
    DataWindow,
    StrategyChange,
    RunResultFigures,
    RunInfo,
    RunHeader,
    TwinPairingRecord,
    CodeIdentity,
    RepositoryState,
    ComponentIdentity,
)

# The served models left out on purpose, each with the reason
UNCOVERED_MODELS: Dict[Type[ServedModel], str] = {
    RunListResponse: 'the envelope of a list: its keys hold the rows and say how to tell them apart, '
                     'no screen shows them, and `docs/consumer/runs.md` explains them',
}

FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    RUN_BLOCK_FIELD_ENTRIES + RUN_HEADER_FIELD_ENTRIES + RUN_LIST_FIELD_ENTRIES)

# Where a sentence ends: a full stop, a space and a new start — never after an abbreviation
_SENTENCE_END = re.compile(r'(?<=[.!?])(?<!e\.g\.)(?<!i\.e\.)\s+(?=[`A-Z])')


def build_field_catalog() -> FieldCatalogResponse:
    """
    Every entry, joined with what its field says about itself.

    Returns:
        The catalog as it is served, in the order the entries are declared
    """
    fields = covered_fields()
    return FieldCatalogResponse(fields=[
        _describe(entry, fields[entry.field_key][0]) for entry in FIELD_ENTRIES])


def covered_fields() -> Dict[str, List[ServedField]]:
    """
    The fields of the covered models by key, computed ones included; a key several of them serve has
    several.

    Returns:
        Key → its fields
    """
    fields: Dict[str, List[ServedField]] = {}
    for model in COVERED_MODELS:
        for field_key, field in fields_of(model).items():
            fields.setdefault(field_key, []).append(field)
    return fields


def fields_of(model: Type[BaseModel]) -> Dict[str, ServedField]:
    """
    Every field a model serves: the ones it declares and the ones it computes.

    Args:
        model: A served model

    Returns:
        Key → the field, in the order they are served
    """
    declared = {field_key: ServedField(field.annotation, field.description)
                for field_key, field in model.model_fields.items()}
    computed = {field_key: ServedField(field.return_type, field.description)
                for field_key, field in model.model_computed_fields.items()}
    return {**declared, **computed}


def hint_of(field: ServedField) -> str:
    """
    The first sentence of a field's description, on one line.

    Args:
        field: The field

    Returns:
        The sentence; empty where the field has no description
    """
    return _SENTENCE_END.split(' '.join((field.description or '').split()), maxsplit=1)[0]


def value_enum_of(annotation: object) -> Optional[Type[StrEnum]]:
    """
    The enum a field takes its values from, alone, optional or in a list. Only an enum of words
    counts, because its members carry their labels; a covered field declares no other kind of set.

    Args:
        annotation: The field's type

    Returns:
        The enum, or None where the field has no fixed set of values
    """
    if isinstance(annotation, type) and issubclass(annotation, StrEnum):
        return annotation
    return next((found for argument in get_args(annotation)
                 if (found := value_enum_of(argument)) is not None), None)


def _describe(entry: FieldEntry, field: ServedField) -> FieldRow:
    """
    One entry as it is served.

    Args:
        entry: What is declared about the key
        field: A field that serves it

    Returns:
        The row
    """
    values = value_enum_of(field.annotation)
    return FieldRow(
        field_key=entry.field_key,
        label=entry.label,
        hint=hint_of(field),
        document=entry.document,
        heading=entry.heading,
        example=entry.example,
        value_labels=[FieldValueRow(value=member.value, label=member.label())
                      for member in values or ()],
        null_text=entry.null_text,
        glossary_term=entry.glossary_term,
    )
