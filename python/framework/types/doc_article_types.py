"""
The documentation articles (#665) — the text files the documentation is built from.

One article is one Markdown file under `articles/`: a header saying what it is, the text under it.
A TERM is one entry of the glossary; a DOCUMENT is a whole page. The header is YAML front matter,
the form static site generators read, so the same files can be published as a site later.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import List, Optional, Self, Tuple

from pydantic import field_validator, model_validator

from python.framework.types.config_types.strict_config_model import StrictConfigModel

# An id is a file name and a route segment, so it is hyphenated like the served documents' names.
_ARTICLE_ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')

# A class or function by its module, never by a line: a line moves with the next edit above it.
_CODE_TARGET = re.compile(r'[\w/]+\.py::[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?')


class DocArticleKind(StrEnum):
    """What an article is built into."""
    TERM = 'term'
    DOCUMENT = 'document'


class DocAudience(StrEnum):
    """
    Who an article is written for.

    ALGO writes an algorithm. CONSUMER calls the API from outside and cannot open the repository.
    CODE develops this project itself.
    """
    ALGO = 'algo'
    CONSUMER = 'consumer'
    CODE = 'code'


class DocArticleHeader(StrictConfigModel):
    """
    What an article says about itself, above its text.

    Args:
        id: Its name, equal to its file name without the ending
        article_kind: A glossary term or a whole document
        title: The heading or the term as a reader sees it; ` · ` joins terms explained together
        qualifier: What stands in brackets behind a term — the name in the code, or which of several
            meanings this is; None where the term needs none. With `field_key` it is that key
        audience: Who it is written for
        short_text: A term's first sentence, which stands alone wherever only one sentence is
            shown; None on a document. With `field_key` it is the field's sentence, set when the
            articles are read together
        field_key: The served field a term is the word for, by its key. Its docstring holds the
            term's first sentence; None where the term is no single field
        served_document: The served document that explains a term to a consumer, by its served name;
            None on a term the API does not serve. With `field_key` it is the one of the field's
            entry, set when the articles are read together
        served_heading: The heading in it, under the same rules
        code: The one class or function a term is about, as `path::Symbol`; None where it is about
            several or none
    """
    id: str
    article_kind: DocArticleKind
    title: str
    qualifier: Optional[str] = None
    audience: List[DocAudience]
    short_text: Optional[str] = None
    field_key: Optional[str] = None
    served_document: Optional[str] = None
    served_heading: Optional[str] = None
    code: Optional[str] = None

    @field_validator('id')
    @classmethod
    def _id_is_hyphenated(cls, value: str) -> str:
        """
        Refuse an id that could not be a file name and a route segment.

        Args:
            value: The declared id

        Returns:
            The id unchanged
        """
        if not _ARTICLE_ID.fullmatch(value):
            raise ValueError(f"'{value}' is not lower-case letters and digits joined by hyphens")
        return value

    @field_validator('audience')
    @classmethod
    def _audience_is_stated_once(cls, value: List[DocAudience]) -> List[DocAudience]:
        """
        Refuse an article for nobody, and an audience named twice.

        Args:
            value: The declared audiences

        Returns:
            The audiences unchanged
        """
        if not value or len(set(value)) != len(value):
            raise ValueError('name at least one audience, and each only once')
        return value

    @field_validator('code')
    @classmethod
    def _code_names_a_symbol(cls, value: Optional[str]) -> Optional[str]:
        """
        Refuse a code target that is not a module and a name in it.

        Args:
            value: The declared target

        Returns:
            The target unchanged
        """
        if value is not None and not _CODE_TARGET.fullmatch(value):
            raise ValueError(f"'{value}' is not written as path/to/module.py::Symbol")
        return value

    @model_validator(mode='after')
    def _the_kind_decides_the_fields(self) -> Self:
        """
        Hold a term to one source of its first sentence, and a document to none of a term's fields.

        Returns:
            The header itself
        """
        if self.article_kind is DocArticleKind.TERM and not (self.short_text or self.field_key):
            raise ValueError('a term needs `short_text`, its first sentence, or `field_key`, the '
                             'served field that holds it')
        if self.field_key and (self.short_text or self.qualifier):
            raise ValueError('`field_key` brings the first sentence and the qualifier; leave '
                             '`short_text` and `qualifier` out')
        if self.article_kind is DocArticleKind.DOCUMENT and (
                self.short_text or self.qualifier or self.field_key or self.code):
            raise ValueError('`short_text`, `qualifier`, `field_key` and `code` belong to a term, '
                             'not to a document')
        return self

    @model_validator(mode='after')
    def _a_served_term_says_where_it_is_explained(self) -> Self:
        """
        Hold a term served to a consumer to a place it is explained at, and any other article to none.

        Returns:
            The header itself
        """
        needs_a_place = (self.article_kind is DocArticleKind.TERM
                         and DocAudience.CONSUMER in self.audience and not self.field_key)
        if needs_a_place and not (self.served_document and self.served_heading):
            raise ValueError('a term for a `consumer` is served: name the document that explains it '
                             'in `served_document`, and the heading in `served_heading`')
        if not needs_a_place and (self.served_document or self.served_heading):
            raise ValueError('`served_document` and `served_heading` belong to a term for a '
                             '`consumer`; with `field_key` the field brings them')
        return self

    def get_term_names(self) -> List[str]:
        """
        The single terms the title names.

        Returns:
            One name per term, in the title's order
        """
        return self.title.split(' · ')

    def get_lookup_key(self) -> Tuple[str, str, str]:
        """
        Where a term stands in the glossary: by its first name, then the names beside it, then the
        qualifier.

        Returns:
            The sort key
        """
        first, *further = self.get_term_names()
        return first.casefold(), ' '.join(further).casefold(), (self.qualifier or '').casefold()


@dataclass(frozen=True)
class DocArticle:
    """
    One article as read from its file.

    Args:
        path: The file it was read from
        header: What it says about itself
        text: Its Markdown below the header, without surrounding blank lines
    """
    path: Path
    header: DocArticleHeader
    text: str
