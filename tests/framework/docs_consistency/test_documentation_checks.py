"""
The checks themselves (#665): each finds the fault it is for, and leaves a good reference alone.

A check that stopped finding anything would keep the documentation's own tests green, so each one
is shown a page it has to refuse.
"""

from pathlib import Path
from typing import Callable

import pytest

from python.framework.docs_articles.doc_article_index import DocArticleIndex
from python.framework.types.doc_article_types import DocArticle, DocArticleHeader
from tests.shared.documentation_checks import (
    DocumentationChecks,
    code_targets_that_are_gone,
)

_MODULE = 'python/framework/engine.py'


@pytest.fixture
def check(tmp_path: Path) -> Callable[[str], DocumentationChecks]:
    """The checks over one page, in a repository with a module, a guide and a served document."""
    files = {
        _MODULE: 'def start():\n    pass\n\n\nclass Engine:\n    speed: int = 0\n\n'
                 '    def stop(self):\n        pass\n',
        'docs/guide.md': '# Guide\n\n## The `run` — twice\n\n## Notes\n\n## Notes\n',
        'docs/consumer/errors.md': '# Errors\n\n## Codes\n',
        'articles/terms/bar.md': 'Many ticks.\n',
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding='utf-8')

    def over(text: str) -> DocumentationChecks:
        """Write the page and build the checks over it alone."""
        page = tmp_path / 'docs/page.md'
        page.write_text(text, encoding='utf-8')
        return DocumentationChecks(tmp_path, [page], [*files, 'docs/page.md'])
    return over


def _term(code: str = None) -> DocArticle:
    """A term article without a file."""
    return DocArticle(path=Path('bar.md'), text='', header=DocArticleHeader(
        id='bar', article_kind='term', title='bar · candle', audience=['algo'],
        short_text='Many ticks.', code=code))


class TestLinks:
    """Where a link leads."""

    @pytest.mark.parametrize('address', [
        'guide.md', '../docs/guide.md#notes', 'guide.md#notes-1', 'guide.md#the-run--twice', '#here',
        'consumer', '../python/framework/engine.py', '/api/v1/docs', '/api/v1/docs/errors#codes',
        '/api/v1/docs/terms', '/api/v1/docs/terms/bar',
        'https://example.com/gone', 'mailto:someone@example.com',
    ])
    def test_a_good_link_passes(self, check, address):
        assert check(f'# Here\n\n[x]({address})\n').links_that_lead_nowhere() == []

    @pytest.mark.parametrize('address, why', [
        ('gone.md', 'does not exist'),
        ('../../outside.md', 'does not exist'),
        ('guide.md#gone', 'names a heading that does not exist'),
        ('guide.md#notes-2', 'names a heading that does not exist'),
        ('#gone', 'names a heading that does not exist'),
        ('../python/framework/engine.py#start', 'names a heading in a file that has none'),
        ('/api/v1/docs/gone', 'does not exist'),
        ('/api/v1/runs', 'serves no document'),
    ])
    def test_a_dead_link_is_named_with_its_line(self, check, address, why):
        fault, = check(f'# Here\n\n[x]({address})\n').links_that_lead_nowhere()
        assert fault.startswith(f'docs/page.md:3 — {address} ')
        assert why in fault

    def test_a_link_shown_as_code_is_no_link(self, check):
        text = 'Write `[x](gone.md)`.\n\n```\n[x](gone.md)\n```\n'
        assert check(text).links_that_lead_nowhere() == []

    def test_a_link_to_a_line_is_refused(self, check):
        page = check('[x](../python/framework/engine.py#L5) [y](guide.md#L2-L3) [z](guide.md)')
        assert len(page.links_by_line_number()) == 2


class TestSymbols:
    """A link into the code whose label names a class or a function."""

    @pytest.mark.parametrize('label', [
        '`start`', '`Engine`', '`Engine.stop`', '`Engine.speed`', '`engine.py`', 'the engine'])
    def test_a_defined_name_passes(self, check, label):
        page = check(f'[{label}](../python/framework/engine.py)')
        assert page.links_that_name_a_missing_symbol() == []

    @pytest.mark.parametrize('label', ['`stop`', '`Engine.start`', '`Motor`'])
    def test_a_name_the_module_does_not_define_is_refused(self, check, label):
        fault, = check(
            f'[{label}](../python/framework/engine.py)').links_that_name_a_missing_symbol()
        assert fault.endswith(f"does not define {label.strip('`')}")


class TestRepositoryPaths:
    """A path or a served route written out."""

    @pytest.mark.parametrize('code', [
        _MODULE, f'python {_MODULE} run', f'{_MODULE}::Engine', 'python/framework/', 'docs/<name>.md',
        'docs/*.md', 'python/my_algo/worker.py', 'data/raw/ticks.json', 'other/place.md',
        '/srv/python/x.py',
    ])
    def test_a_good_path_passes(self, check, code):
        assert check(f'See `{code}`.').repository_paths_that_do_not_exist() == []

    def test_a_dead_path_is_named_with_its_line(self, check):
        page = check('# Here\n\nRun `python python/cli/gone.py go`.')
        assert page.repository_paths_that_do_not_exist() == [
            'docs/page.md:3 — `python/cli/gone.py` does not exist']

    def test_a_path_in_plain_words_counts_too(self, check):
        assert check('In python/gone.py.').repository_paths_that_do_not_exist() == [
            'docs/page.md:1 — `python/gone.py` does not exist']

    @pytest.mark.parametrize('route, faults', [
        ('errors', 0), ('errors#codes', 0), ('search?q=x', 0), ('{name}', 0), ('gone', 1),
        ('terms', 0), ('terms?q=x', 0), ('terms/bar', 0), ('terms/{term_id}', 0), ('terms/gone', 1)])
    def test_a_served_route_names_a_document(self, check, route, faults):
        page = check(f'Read `GET /api/v1/docs/{route}`.')
        assert len(page.served_documents_that_do_not_exist()) == faults


class TestTerms:
    """What one article says about another and about the code."""

    @pytest.mark.parametrize('name, faults', [
        ('candle', 0), ('The Loop', 0), ('A bold lead', 0), ('wick', 1)])
    def test_a_see_reference_is_a_term_or_a_part_of_the_page(self, check, name, faults):
        page = check(f'## The `Loop`\n\n**A bold lead.** Not a *guess*. See *bar* and\n*{name}*.\n')
        found = page.see_references_that_lead_nowhere(DocArticleIndex([_term()]))
        assert len(found) == faults

    @pytest.mark.parametrize('code, faults', [
        (f'{_MODULE}::Engine', 0), (f'{_MODULE}::Engine.stop', 0), (f'{_MODULE}::Motor', 1),
        ('python/gone.py::Engine', 1), (None, 0)])
    def test_a_code_target_exists(self, check, tmp_path, code, faults):
        assert len(code_targets_that_are_gone([_term(code)], tmp_path)) == faults
