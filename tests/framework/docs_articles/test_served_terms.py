"""
The glossary terms the API serves (#665): each stands without the repository and leads somewhere.

Only an entry's first sentence and qualifier leave this repository, so those two are held to what
their reader can follow.
"""

import re
from typing import Dict

import pytest

from python.api.field_catalog.field_catalog import build_field_catalog
from python.framework.docs_articles.doc_article_index import doc_article_index
from python.framework.docs_search.docs_corpus import DOCS_ROOT, read_corpus
from python.framework.types.doc_article_types import DocAudience
from tests.shared.served_text_checks import repository_word_in

FIELDS = build_field_catalog().fields
SERVED = {term.header.id: term.header
          for term in doc_article_index().find_terms(audience=DocAudience.CONSUMER)}
HEADINGS = {(passage.document, passage.heading) for passage in read_corpus(DOCS_ROOT)[0]}

_CODE = re.compile(r'`[^`]*`')
_ITALIC = re.compile(r'\*([^*]+)\*')
_TERM_ROUTE = re.compile(r'/api/v1/docs/terms/([a-z0-9-]+)')

# Terms a label or a value's label of the field catalog names and that are not served, each with why
_NOT_SERVED: Dict[str, str] = {
    'adapter': 'the term is the code that speaks to a broker; the label stands for a mock or a live one',
    'balance': 'one entry over four words that tells them apart; `position` alone has none',
    'fixture': 'says the word is never used alone; the label stands for a run purpose',
    'resolved': 'keeps two meanings apart, and no first sentence holds for both',
    'short': 'keeps two meanings apart, and no first sentence holds for both',
    'stop': 'says the word is never used alone; the label stands for an order type',
}


def _terms_a_label_names() -> set:
    """The ids of the terms whose name is a label a screen shows."""
    labels = {label for row in FIELDS
              for label in (row.label, *(value.label for value in row.value_labels))}
    return {term.header.id for label in labels
            for term in doc_article_index().get_terms_named(label)}


@pytest.mark.parametrize('term_id', sorted(SERVED))
class TestEachServedTerm:

    def test_it_needs_no_repository(self, term_id):
        header = SERVED[term_id]
        assert repository_word_in(f"{header.qualifier or ''} · {header.short_text}") is None

    def test_a_word_in_italics_is_served_too(self, term_id):
        """A reader is promised that such a word can be looked up."""
        header = SERVED[term_id]
        text = _CODE.sub('', f"{header.qualifier or ''} · {header.short_text}")
        for name in _ITALIC.findall(text):
            assert any(term.header.id in SERVED
                       for term in doc_article_index().get_terms_named(name)), name

    def test_its_heading_stands_in_its_document(self, term_id):
        header = SERVED[term_id]
        assert (header.served_document, header.served_heading) in HEADINGS


def test_a_served_document_leads_to_served_terms_alone():
    """An article of that name is not enough: one written for another reader answers 404."""
    linked = {term_id for document in DOCS_ROOT.glob('*.md')
              for term_id in _TERM_ROUTE.findall(document.read_text(encoding='utf-8'))}
    assert linked <= set(SERVED)


def test_every_term_the_field_catalog_names_is_served():
    named = {row.glossary_term for row in FIELDS if row.glossary_term}
    assert named and named <= set(SERVED)


def test_a_term_a_label_names_is_served_or_declared():
    """The label is what a reader looks up; one left out is a decision with a reason."""
    assert _terms_a_label_names() - set(SERVED) == set(_NOT_SERVED)
