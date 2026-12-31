"""
The field catalog: what each served field is called, means and can hold, one entry per key.

A consumer that finds a key and no word for it coins one, and the next screen coins another. So the
label, the document and the example are declared here once, and what a field already says about
itself is read from it: the hint is the first sentence of its docstring, the values are its enum's.

Held by `tests/framework/api/test_field_catalog.py`: every field of a covered model has an entry and
every entry a field, one key keeps one meaning wherever it is served, and no two keys share a label.
A model joins `COVERED_MODELS` together with the entries of its fields, or `PARTLY_COVERED_MODELS`
with the keys that have one.
"""

import re
from enum import Enum
from typing import Dict, List, Optional, Tuple, Type, get_args

from pydantic import BaseModel

from python.api.field_catalog.broker_field_entries import BROKER_FIELD_ENTRIES
from python.api.field_catalog.deployment_field_entries import DEPLOYMENT_FIELD_ENTRIES
from python.api.field_catalog.directory_field_entries import DIRECTORY_FIELD_ENTRIES
from python.api.field_catalog.order_field_entries import ORDER_FIELD_ENTRIES
from python.api.field_catalog.run_block_field_entries import RUN_BLOCK_FIELD_ENTRIES
from python.api.field_catalog.run_header_field_entries import RUN_HEADER_FIELD_ENTRIES
from python.api.field_catalog.run_list_field_entries import RUN_LIST_FIELD_ENTRIES
from python.api.field_catalog.run_summary_field_entries import RUN_SUMMARY_FIELD_ENTRIES
from python.framework.types.api.directory_types import (
    ConfigConflict,
    DirectoryDetailResponse,
    DirectoryListResponse,
    DirectoryRow,
    DirectoryScenario,
)
from python.framework.types.api.field_catalog_types import (
    FieldCatalogResponse,
    FieldEntry,
    FieldRow,
    FieldValueRow,
    ServedField,
)
from python.framework.types.api.report_types import (
    BookingPeriodRow,
    BrokerSymbolRow,
    DataWindow,
    DeploymentSessionRow,
    DeploymentSummary,
    OrderEventRow,
    OrderHistoryRow,
    RunHeader,
    RunInfo,
    RunListFigures,
    RunListResponse,
    RunResultFigures,
    RunSummary,
    RunSummaryCurrency,
    ScenarioDetailsRow,
    TradeAnalytics,
    TradeHistoryRow,
    WarningsErrorsOutcome,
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
    ConfigConflict,
    DirectoryRow,
    DirectoryScenario,
    RunListFigures,
    RunSummaryCurrency,
)

# The served models of which only single fields have an entry, each with their keys. A model whose
# last field gets one moves to `COVERED_MODELS`
PARTLY_COVERED_MODELS: Dict[Type[ServedModel], Tuple[str, ...]] = {
    RunSummary: ('orders_submitted', 'orders_adopted', 'orders_executed', 'orders_denied',
                 'orders_rejected', 'orders_cancelled', 'orders_expired', 'orders_undelivered',
                 'orders_unaccounted', 'sl_tp_triggered', 'unit_count', 'tick_timespan_seconds',
                 'tick_timespan_total_seconds', 'units_declared', 'units_disabled', 'units_absent',
                 'signal_fresh_ratio', 'disturbance_episode_count', 'disturbance_stale_seconds',
                 'disturbance_source_count', 'disturbance_stress_injected', 'execution_rate_pct'),
    TradeAnalytics: ('trade_count',),
    WarningsErrorsOutcome: ('shutdown_mode',),
    ScenarioDetailsRow: ('execution_time_ms',),
    BrokerSymbolRow: ('swap_long', 'swap_short'),
    TradeHistoryRow: ('position_id', 'direction', 'lots'),
    OrderHistoryRow: ('order_id', 'position_id', 'direction', 'action', 'event_time', 'order_type',
                      'rejection_reason', 'initiator', 'end_reason'),
    OrderEventRow: ('event_type', 'order_id', 'position_id', 'action', 'order_type', 'direction',
                    'lots', 'fill_price', 'in_flight_ms', 'event_time', 'initiator', 'end_reason',
                    'rejection_reason', 'venue_reason', 'message'),
    BookingPeriodRow: ('opening_equity',),
    DeploymentSummary: ('deployment_id', 'max_drawdown', 'bot', 'longest_gap_hours', 'changed'),
    DeploymentSessionRow: ('max_drawdown', 'bot', 'ran_hours', 'gap_hours', 'gap_between_starts'),
}

# The served models left out on purpose, each with the reason
UNCOVERED_MODELS: Dict[Type[ServedModel], str] = {
    RunListResponse: 'the envelope of a list: its keys hold the rows and say how to tell them apart, '
                     'no screen shows them, and `docs/consumer/runs.md` explains them',
    DirectoryListResponse: 'the envelope of a list, as on the run list; `docs/consumer/directory.md` '
                           'explains its keys',
    DirectoryDetailResponse: 'the frame around one file: `row` and `scenarios` hold models with rows of '
                             'their own, each entry of `runs` is a `run_id`, and both list keys hold '
                             'another type elsewhere; `docs/consumer/directory.md` explains them',
}

FIELD_ENTRIES: Tuple[FieldEntry, ...] = (
    RUN_BLOCK_FIELD_ENTRIES + RUN_HEADER_FIELD_ENTRIES + RUN_LIST_FIELD_ENTRIES
    + RUN_SUMMARY_FIELD_ENTRIES + ORDER_FIELD_ENTRIES + DEPLOYMENT_FIELD_ENTRIES
    + BROKER_FIELD_ENTRIES + DIRECTORY_FIELD_ENTRIES)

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
        _describe(entry, fields[entry.field_key]) for entry in FIELD_ENTRIES])


def covered_fields() -> Dict[str, List[ServedField]]:
    """
    The fields with an entry by key, computed ones included: every field of a covered model, and the
    named ones of a model covered in part. A key several models serve has several.

    Returns:
        Key → its fields
    """
    fields: Dict[str, List[ServedField]] = {}
    for model in COVERED_MODELS:
        for field_key, field in fields_of(model).items():
            fields.setdefault(field_key, []).append(field)
    for model, field_keys in PARTLY_COVERED_MODELS.items():
        served = fields_of(model)
        for field_key in field_keys:
            fields.setdefault(field_key, []).append(served[field_key])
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


def value_enum_of(annotation: object) -> Optional[Type[Enum]]:
    """
    The enum a field takes its values from, alone, optional or in a list. Only an enum whose members
    have a `label()` counts; a described field declares no other kind of set.

    Args:
        annotation: The field's type

    Returns:
        The enum, or None where the field has no fixed set of values
    """
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return annotation if hasattr(annotation, 'label') else None
    return next((found for argument in get_args(annotation)
                 if (found := value_enum_of(argument)) is not None), None)


def value_enum_among(fields: List[ServedField]) -> Optional[Type[Enum]]:
    """
    The enum a key takes its values from. One field that declares it is enough, should another serve the
    same words as plain text.

    Args:
        fields: The fields that serve the key

    Returns:
        The enum, or None where none of them has a fixed set of values
    """
    return next((found for field in fields
                 if (found := value_enum_of(field.annotation)) is not None), None)


def _describe(entry: FieldEntry, fields: List[ServedField]) -> FieldRow:
    """
    One entry as it is served.

    Args:
        entry: What is declared about the key
        fields: The fields that serve it

    Returns:
        The row
    """
    values = value_enum_among(fields)
    return FieldRow(
        field_key=entry.field_key,
        label=entry.label,
        hint=hint_of(fields[0]),
        document=entry.document,
        heading=entry.heading,
        example=entry.example,
        value_labels=[FieldValueRow(value=member.value, label=member.label())
                      for member in values or ()],
        null_text=entry.null_text,
        glossary_term=entry.glossary_term,
    )
