"""
What the build makes of the articles (#665): the order, the entry, the links, the command.
"""

import pytest

from python.framework.docs_articles import docs_build_console
from python.framework.docs_articles.docs_build_console import DocsBuildConsole
from python.framework.docs_articles.docs_builder import (
    BUILT_NOTICE,
    TERMS_MARKER,
    build_documents,
)
from python.framework.exceptions.doc_article_errors import DocArticleError


def _glossary(project) -> str:
    """The built glossary of a test project."""
    return build_documents(project / 'articles', project)[project / 'docs/glossary.md']


class TestTheGlossary:
    """The terms set into the preface."""

    def test_the_whole_page(self, project, add_term):
        add_term('tick', 'tick', 'One price.', 'See *bar*.')
        add_term('bar', 'bar', 'Many ticks.', header="qualifier: '`Bar`'\n")
        assert _glossary(project) == (
            f'{BUILT_NOTICE}\n\n# Glossary\n\nWhat each word means.\n\n'
            '**bar** (`Bar`) — Many ticks.\n\n**tick** — One price. See *bar*.\n')

    def test_a_list_keeps_its_items(self, project, add_term):
        add_term('inbox', 'inbox', 'Two places:', '- **one** — here\n- **two** — there')
        assert '**inbox** — Two places:\n- **one** — here\n- **two** — there\n' in _glossary(project)

    @pytest.mark.parametrize('text, joined', [
        ('1. one\n2. two', '\n'), ('| a |\n|---|', '\n\n'), ('```\nx\n```', '\n\n'), ('And so.', ' '),
    ])
    def test_only_prose_runs_on_behind_the_first_sentence(self, project, add_term, text, joined):
        add_term('inbox', 'inbox', 'Two places.', text)
        assert f'Two places.{joined}{text}\n' in _glossary(project)

    def test_the_order_is_the_reader_s_not_the_file_s(self, project, add_term):
        add_term('b', 'Zone')
        add_term('c', 'run unit')
        add_term('d', 'run')
        built = _glossary(project)
        assert built.index('**run**') < built.index('**run unit**') < built.index('**Zone**')

    @pytest.mark.parametrize('markers', [0, 2])
    def test_the_terms_need_exactly_one_place(self, project, add_term, markers):
        add_term('bar', 'bar')
        preface = project / 'articles/documents/glossary.md'
        text = preface.read_text(encoding='utf-8')
        preface.write_text(text.replace(TERMS_MARKER, f'{TERMS_MARKER}\n' * markers), encoding='utf-8')
        with pytest.raises(DocArticleError, match=f'{markers} documents hold'):
            _glossary(project)


class TestTheLinks:
    """Written from the article, read from the document."""

    @pytest.mark.parametrize('written, built', [
        ('../../docs/a/b.md#part', 'a/b.md#part'),
        ('../../configs/x.json', '../configs/x.json'),
        ('https://example.org/a', 'https://example.org/a'),
        ('/api/v1/docs/runs', '/api/v1/docs/runs'),
        ('#part', '#part'),
    ])
    def test_a_link_reaches_the_same_place(self, project, add_term, written, built):
        add_term('bar', 'bar', text=f'See [it]({written}).')
        assert f'See [it]({built}).' in _glossary(project)

    def test_a_document_in_a_sub_folder(self, project):
        path = project / 'articles/documents/guides/bars.md'
        path.parent.mkdir()
        path.write_text('---\nid: bars\narticle_kind: document\ntitle: Bars\naudience: [algo]\n---\n'
                        '\n[words](../../../docs/glossary.md)\n', encoding='utf-8')
        built = build_documents(project / 'articles', project)
        assert '[words](../glossary.md)' in built[project / 'docs/guides/bars.md']


class TestTheCommand:
    """`docs_build_cli.py build`."""

    def test_it_writes_once_and_then_finds_nothing_to_do(self, project, add_term, monkeypatch, capsys):
        add_term('bar', 'bar')
        monkeypatch.setattr(docs_build_console, 'PROJECT_ROOT', project)
        monkeypatch.setattr(docs_build_console, 'build_documents',
                            lambda: build_documents(project / 'articles', project))
        assert DocsBuildConsole().run() == 0
        assert 'written' in capsys.readouterr().out
        assert (project / 'docs/glossary.md').read_text(encoding='utf-8') == _glossary(project)
        assert DocsBuildConsole().run() == 0
        assert 'unchanged' in capsys.readouterr().out

    def test_a_refused_article_writes_nothing(self, project, add_term, monkeypatch, capsys):
        add_term('bar', 'bar', header='titel: typo\n')
        monkeypatch.setattr(docs_build_console, 'build_documents',
                            lambda: build_documents(project / 'articles', project))
        assert DocsBuildConsole().run() == 1
        assert 'bar.md' in capsys.readouterr().out
        assert not (project / 'docs').exists()
