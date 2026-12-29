"""
FiniexTestingIDE - Served Model Base

The base every model inherits that an API route hands out, directly or inside another one. Kept
outside the API types because records below them are served too — a run's origin, a drawn series —
and must not import the API layer to be.
"""

from pydantic import BaseModel, ConfigDict


class ServedModel(BaseModel):
    """
    Base for a model the API serves: a docstring under a field is that field's description.

    A comment beside a field explains it to a reader of this repository and to nobody else; the
    same sentence as a docstring travels in the schema. The setting reaches the fields a class
    declares itself, never those it inherits from a base without it and never those of a nested
    model — so every served model carries it, wherever its module lies.

    Reading the descriptions costs each class one look at its own source, when it is imported.
    """

    model_config = ConfigDict(use_attribute_docstrings=True)
