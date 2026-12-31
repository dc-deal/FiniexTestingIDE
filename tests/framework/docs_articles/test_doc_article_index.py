"""
Looking an article up (#665): by its word, by its reader, by the class it names — and the command
that prints the answer.
"""

import pytest

from python.framework.docs_articles import docs_lookup_console
from python.framework.docs_articles.doc_article_index import DocArticleIndex, doc_article_index
from python.framework.docs_articles.doc_article_loader import read_articles
from python.framework.docs_articles.docs_lookup_console import DocsLookupConsole
from python.framework.types.doc_article_types import DocAudience

_CODE = 'python/framework/types/bar_types.py::Bar'


@pytest.fixture
def index(project, add_term) -> DocArticleIndex:
    """Three terms: one naming a class, two sharing a word."""
    add_term('bar', 'bar · candle', header=f'code: {_CODE}\n')
    add_term('seq-event', 'seq', header='qualifier: on an order event\n')
    add_term('seq-loop', 'seq', header='qualifier: on a loop event\n')
    return DocArticleIndex(read_articles(project / 'articles'))


def _ids(terms) -> list:
    """The ids of some articles."""
    return [term.header.id for term in terms]


class TestTheIndex:
    """What each query finds."""

    def test_a_word_finds_every_meaning_of_it(self, index):
        assert _ids(index.get_terms_named('SEQ')) == ['seq-loop', 'seq-event']
        assert _ids(index.get_terms_named('candle')) == ['bar']
        assert index.get_terms_named('se') == []

    def test_a_part_of_the_word_or_its_qualifier_finds_it(self, index):
        assert _ids(index.find_terms(text='cand')) == ['bar']
        assert _ids(index.find_terms(text='Order Event')) == ['seq-event']

    def test_the_first_sentence_is_looked_through_where_asked(self, index):
        assert index.find_terms(text='thing') == []
        assert len(index.find_terms(text='thing', in_first_sentence=True)) == 3

    @pytest.mark.parametrize('text', ['order seq', 'seq_order', 'SEQ-Order'])
    def test_every_word_has_to_stand_there_in_any_order(self, index, text):
        assert _ids(index.find_terms(text=text)) == ['seq-event']

    @pytest.mark.parametrize('text', ['', '  ', '-', '_-_'])
    def test_a_text_without_a_word_finds_nothing(self, index, text):
        assert index.find_terms(text=text) == []

    def test_a_term_named_by_the_words_comes_first(self, project, add_term):
        add_term('account', 'account', header='qualifier: of a tick\n')
        add_term('tick', 'tick')
        index = DocArticleIndex(read_articles(project / 'articles'))
        assert _ids(index.find_terms()) == ['account', 'tick']
        assert _ids(index.find_terms(text='tick')) == ['tick', 'account']

    def test_one_term_is_found_for_its_reader_alone(self, index):
        assert index.get_term('bar', DocAudience.ALGO).header.id == 'bar'
        assert index.get_term('bar', DocAudience.CONSUMER) is None
        assert index.get_term('candle', DocAudience.ALGO) is None

    @pytest.mark.parametrize('code, found', [
        (_CODE, ['bar']), ('Bar', ['bar']), ('bar', []), ('python/framework/types/bar_types.py', [])])
    def test_the_class_finds_its_term(self, index, code, found):
        assert _ids(index.find_terms(code=code)) == found

    def test_the_conditions_hold_together(self, index):
        assert len(index.find_terms()) == 3
        assert index.find_terms(text='seq', code='Bar') == []
        assert index.find_terms(audience=DocAudience.CONSUMER) == []
        assert _ids(index.find_terms(text='seq', audience=DocAudience.ALGO)) == [
            'seq-loop', 'seq-event']

    def test_it_is_built_once(self, project, add_term):
        add_term('bar', 'bar')
        root = project / 'articles'
        assert doc_article_index(root) is doc_article_index(root)


class TestTheCommand:
    """What the terminal prints."""

    def test_a_term_is_printed_with_its_file(self, project, index, monkeypatch, capsys):
        monkeypatch.setattr(docs_lookup_console, 'doc_article_index', lambda: index)
        monkeypatch.setattr(docs_lookup_console, 'PROJECT_ROOT', project)
        assert DocsLookupConsole().run('candle', None, None) == 0
        printed = capsys.readouterr().out
        assert printed.startswith('bar · candle\n')
        assert 'articles/terms/bar.md' in printed

    def test_a_term_that_names_a_field_says_where_its_sentence_is_edited(self, capsys):
        assert DocsLookupConsole().run('error count', None, None) == 0
        printed = capsys.readouterr().out
        assert 'articles/terms/error-count.md · first sentence: the docstring of' in printed
        assert '`error_count`' in printed.splitlines()[0]

    def test_nothing_found_is_said(self, index, monkeypatch, capsys):
        monkeypatch.setattr(docs_lookup_console, 'doc_article_index', lambda: index)
        assert DocsLookupConsole().run('wick', None, None) == 1
        assert capsys.readouterr().out == '0 term(s)\n'
