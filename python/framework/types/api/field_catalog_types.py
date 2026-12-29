"""
FiniexTestingIDE - Field Catalog Types

What the API says about its own fields: how to label one, what it means, where it is explained. The
declaration an entry is written in, and the shape it is served in.
"""

from dataclasses import dataclass
from typing import Any, List, Optional

from python.framework.types.served_model import ServedModel


@dataclass(frozen=True)
class FieldEntry:
    """
    What is declared about one served field key; what the field says about itself is read from it.

    One entry per KEY and not per field, because several models serve one key and a reader meets it
    under one name. That is also why the label stands here and not as a title on the field, which
    would repeat it in every model.

    Args:
        field_key: The key as it is served
        label: The words a screen shows for it
        document: The served document that explains it
        heading: The heading in that document
        example: A value the field can hold
        null_text: What null means, a clause without a full stop; None where no served model holds the key as null
        glossary_term: The id of the glossary's term behind it; None where it has none
        same_as: The key that holds the same fact elsewhere, such as `channel` for `origin_channel`
            or `run_type` for `group`; None for a key of its own. Two keys share a label only this way
    """
    field_key: str
    label: str
    document: str
    heading: str
    example: Any
    null_text: Optional[str] = None
    glossary_term: Optional[str] = None
    same_as: Optional[str] = None


@dataclass(frozen=True)
class ServedField:
    """
    What a covered model says about one of its fields, declared or computed.

    Args:
        annotation: The type it is served in
        description: Its docstring; None where it has none
    """
    annotation: Any
    description: Optional[str]


class FieldValueRow(ServedModel):
    """One value of a field that holds one of a fixed set, and the words to show for it."""

    value: str
    """The value as it is served."""

    label: str
    """The words to show for the value."""


class FieldRow(ServedModel):
    """What a consumer needs to show one served field without coining a word of its own."""

    field_key: str
    """The key as it is served, without the block it stands in: `channel` for `origin.channel`."""

    label: str
    """The words to show for the field."""

    hint: str
    """One sentence saying what the field holds, short enough for a tooltip."""

    document: str
    """The document that explains the field, as `/api/v1/docs/{document}` takes it."""

    heading: str
    """The heading in that document under which the field is explained."""

    example: Any
    """A value the field can hold, of the type it is served in."""

    value_labels: List[FieldValueRow]
    """Every value the field can hold with its label; empty where it holds none of a set of words."""

    null_text: Optional[str]
    """What null means, as a clause to put after a dash. Null itself where the field is never null."""

    glossary_term: Optional[str]
    """The id of the glossary term behind the field. Null where it has none."""


class FieldCatalogResponse(ServedModel):
    """The fields this server describes, one row per key."""

    key: List[str] = ['field_key']
    """What makes one row unique."""

    fields: List[FieldRow]
    """The rows, each block's fields together."""
