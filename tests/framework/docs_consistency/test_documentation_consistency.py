"""
The documentation held to what it points at (#665).

A moved file, a renamed class or a reworded heading breaks the documents that name it, and nothing
says so: the page still reads well. Each test holds every page to one kind of reference and lists
every place at once. A broken reference is often a hint that the text around it is out of date too.
"""

from pathlib import Path

import pytest

from python.framework.docs_articles.doc_article_index import doc_article_index
from python.framework.docs_articles.doc_article_loader import PROJECT_ROOT, read_articles
from python.framework.docs_articles.markdown_reader import list_documentation_files
from python.framework.utils.git_info_utils import list_repo_files
from tests.shared.documentation_checks import (
    DocumentationChecks,
    code_targets_that_are_gone,
)


@pytest.fixture(scope='module')
def checks() -> DocumentationChecks:
    """The checks over every page of this repository."""
    documents = list_documentation_files(PROJECT_ROOT)
    repository_files = list_repo_files(str(PROJECT_ROOT), '.')
    assert documents and repository_files, 'git has to answer, or nothing is checked'
    folders = {path.relative_to(PROJECT_ROOT).parts[0] for path in documents}
    assert {'docs', 'articles', 'Readme.md', 'CONTRIBUTING.md'} <= folders
    return DocumentationChecks(PROJECT_ROOT, documents, list(repository_files))


def _none(faults: list) -> None:
    """Fail with every fault on a line of its own."""
    assert not faults, '\n' + '\n'.join(faults)


def test_every_link_leads_somewhere(checks: DocumentationChecks):
    _none(checks.links_that_lead_nowhere())


def test_no_link_names_a_line(checks: DocumentationChecks):
    _none(checks.links_by_line_number())


def test_a_link_into_the_code_names_what_is_there(checks: DocumentationChecks):
    _none(checks.links_that_name_a_missing_symbol())


def test_every_repository_path_exists(checks: DocumentationChecks):
    _none(checks.repository_paths_that_do_not_exist())


def test_every_served_document_named_exists(checks: DocumentationChecks):
    _none(checks.served_documents_that_do_not_exist())


def test_every_see_reference_leads_somewhere(checks: DocumentationChecks):
    _none(checks.see_references_that_lead_nowhere(doc_article_index()))


def test_every_code_target_exists():
    articles = read_articles()
    assert any(article.header.code for article in articles)
    _none(code_targets_that_are_gone(articles, PROJECT_ROOT))
