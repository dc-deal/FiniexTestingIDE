"""
A glossary term that is the word for a served field takes its first sentence from the field.

Kept by hand in both places, the two sentences had already drifted apart.
"""

from typing import Dict

import pytest

from python.api.field_catalog.field_catalog import FIELD_ENTRIES
from python.framework.docs_articles.doc_article_index import doc_article_index

ENTRIES = {entry.field_key: entry for entry in FIELD_ENTRIES}
TERMS = {article.header.id: article.header for article in doc_article_index().find_terms()}

# Terms that carry a described field's key and still say their own first sentence, each with why
_OWN_SENTENCE: Dict[str, str] = {
    'configuration-conflict': 'the term is one conflict, the field the list of them',
    'data-broker': 'the term covers a mock session and the bar routes, the field only a scenario',
    'origin': 'the term covers every activity on the machine, the field only the run',
    'rendered-configuration': 'the term is the document, the field its id',
    'rendered-configuration-layers': 'the term is the document, the field its id',
}


def _carries_a_described_key(term_id: str) -> bool:
    """
    Whether what stands in brackets behind a term is a described field's key and nothing else, and
    the field names the term.

    Args:
        term_id: The term's id

    Returns:
        True when it is
    """
    entry = ENTRIES.get((TERMS[term_id].qualifier or '').strip('`'))
    return entry is not None and entry.glossary_term == term_id


@pytest.mark.parametrize('term_id', sorted(TERMS))
class TestEachTerm:
    """The articles against the field catalog, one term at a time."""

    def test_the_field_it_names_names_it_back(self, term_id):
        field_key = TERMS[term_id].field_key
        assert field_key is None or ENTRIES[field_key].glossary_term == term_id

    def test_a_term_for_one_field_does_not_repeat_its_sentence(self, term_id):
        if _carries_a_described_key(term_id) and term_id not in _OWN_SENTENCE:
            assert TERMS[term_id].field_key is not None, (
                f'`field_key` in place of `short_text` and `qualifier` in {term_id}.md, or a reason '
                f'in _OWN_SENTENCE')


@pytest.mark.parametrize('term_id', sorted(_OWN_SENTENCE))
def test_a_declared_exception_still_is_one(term_id):
    assert _carries_a_described_key(term_id)
    assert TERMS[term_id].field_key is None


def test_some_terms_take_their_sentence_from_a_field():
    assert any(header.field_key for header in TERMS.values())
