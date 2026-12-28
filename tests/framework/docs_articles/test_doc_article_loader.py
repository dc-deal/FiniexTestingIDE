"""
What the article loader refuses (#665) — above all what YAML would read without a word.
"""

import pytest

from python.framework.docs_articles.doc_article_loader import read_article, read_articles
from python.framework.exceptions.doc_article_errors import DocArticleError


class TestTheHeader:
    """A header is read whole or refused."""

    def test_a_term_is_read(self, add_term):
        article = read_article(add_term('tick', 'tick', 'One price: a `quote` or trade #1.', 'More.'))
        assert article.header.short_text == 'One price: a `quote` or trade #1.'
        assert article.text == 'More.'

    @pytest.mark.parametrize('line, named', [
        ('qualifier: see issue #582 there\n', 'put the value in quotes'),
        ('qualifier: #582\n', 'put the value in quotes'),
        ('qualifier: see\n  issue #582 there\n', 'put the value in quotes'),
        ('title: another\n', 'title more than once'),
        ('titel: typo\n', 'titel'),
        ('qualifier: `code`\n', 'cannot start any token'),
    ])
    def test_what_yaml_would_drop_or_choke_on_is_refused(self, add_term, line, named):
        path = add_term('tick', 'tick', header=line)
        with pytest.raises(DocArticleError, match=named) as refusal:
            read_article(path)
        assert str(path) in str(refusal.value)

    @pytest.mark.parametrize('quote', ['"', "'"])
    def test_a_quoted_hash_is_kept(self, add_term, quote):
        article = read_article(
            add_term('tick', 'tick', header=f'qualifier: {quote}see issue #582{quote}\n'))
        assert article.header.qualifier == 'see issue #582'

    @pytest.mark.parametrize('old, new, named', [
        ('audience: [algo]', 'audience: [everyone]', 'audience'),
        ('audience: [algo]', 'audience: []', 'at least one audience'),
        ('audience: [algo]', 'audience: [algo, algo]', 'only once'),
        ('id: tick', 'id: Tick Data', 'hyphens'),
        ('id: tick', 'id: tock', "named 'tick'"),
        ('short_text: >-\n  A thing.\n', '', 'needs `short_text`'),
        ('article_kind: term', 'article_kind: document', 'belong to a term'),
        ('---\nid', 'id', 'no header'),
        ('title: tick', 'title: tick\ncode: python/bar.py#L12', 'module.py::Symbol'),
        ('title: tick', 'title: tick\ncode: Bar', 'module.py::Symbol'),
    ])
    def test_a_header_that_says_the_wrong_thing(self, add_term, old, new, named):
        path = add_term('tick', 'tick')
        text = path.read_text(encoding='utf-8')
        assert old in text
        path.write_text(text.replace(old, new, 1), encoding='utf-8')
        with pytest.raises(DocArticleError, match=named):
            read_article(path)


class TestTheSet:
    """What one article cannot show."""

    def test_one_term_explained_twice(self, project, add_term):
        add_term('seq', 'seq')
        add_term('seq-order', 'Seq · other')
        with pytest.raises(DocArticleError, match='explained in'):
            read_articles(project / 'articles')

    def test_two_meanings_told_apart_by_their_qualifier(self, project, add_term):
        add_term('seq', 'seq')
        add_term('seq-order', 'seq', header='qualifier: on an order\n')
        assert len(read_articles(project / 'articles')) == 3

    def test_one_id_in_two_folders(self, project, add_term):
        add_term('seq', 'seq')
        other = project / 'articles/terms/orders/seq.md'
        other.parent.mkdir()
        other.write_text(add_term('seq', 'seq').read_text(encoding='utf-8')
                         .replace('title: seq', 'title: order seq'), encoding='utf-8')
        with pytest.raises(DocArticleError, match="the id 'seq' belongs to"):
            read_articles(project / 'articles')

    def test_an_article_in_the_wrong_folder(self, project, add_term):
        path = add_term('seq', 'seq')
        path.rename(project / 'articles/documents/seq.md')
        with pytest.raises(DocArticleError, match='does not belong under documents/'):
            read_articles(project / 'articles')

    def test_a_folder_without_articles(self, tmp_path):
        with pytest.raises(DocArticleError, match='no articles'):
            read_articles(tmp_path)
