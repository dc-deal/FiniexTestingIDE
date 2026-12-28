"""
Builds the documents under `docs/` from the documentation articles (#665).

One renderer, used by the command that writes the files and by the test that holds the committed
files to it. It returns text and writes nothing. A link in an article is written from where the
article lies, so an editor and GitHub follow it there; the built document carries it from its own
place.
"""

import os
import re
from pathlib import Path
from typing import Dict, List, Tuple

from python.framework.docs_articles.doc_article_loader import (
    ARTICLES_ROOT,
    KIND_FOLDERS,
    PROJECT_ROOT,
    read_articles,
)
from python.framework.docs_articles.markdown_wrapper import wrap_markdown
from python.framework.exceptions.doc_article_errors import DocArticleError
from python.framework.types.doc_article_types import DocArticle, DocArticleKind

BUILD_COMMAND = 'python python/cli/docs_build_cli.py build'

# The line of a document at which the glossary's terms are set.
TERMS_MARKER = '<!-- terms -->'

# What a built document opens with, for whoever opens it to edit it.
BUILT_NOTICE = f'<!-- Built from articles/ — edit the article, then: {BUILD_COMMAND} -->'
_LINK_TARGET = re.compile(r'(\]\()([^)\s]+)(\))')
_LIST_START = re.compile(r'(?:[-*+]|\d+[.)]) ')
_OTHER_BLOCK_START = re.compile(r'\||>|#{1,6} |```|~~~')
_ABSOLUTE = re.compile(r'^(?:[a-z][a-z0-9+.-]*:|/|#)', re.IGNORECASE)


def build_documents(articles_root: Path = ARTICLES_ROOT,
                    project_root: Path = PROJECT_ROOT) -> Dict[Path, str]:
    """
    Every document the articles are built into.

    Args:
        articles_root: The folder the articles lie in
        project_root: The folder `docs/` lies in

    Returns:
        The text of each document, by the path it belongs at
    """
    articles = read_articles(articles_root)
    terms = [article for article in articles if article.header.article_kind is DocArticleKind.TERM]
    documents = [article for article in articles
                 if article.header.article_kind is DocArticleKind.DOCUMENT]
    markers = sum(article.text.split('\n').count(TERMS_MARKER) for article in documents)
    if terms and markers != 1:
        raise DocArticleError(f'{markers} documents hold the line {TERMS_MARKER}; one has to')

    source_root = articles_root / KIND_FOLDERS[DocArticleKind.DOCUMENT]
    built: Dict[Path, str] = {}
    for document in documents:
        target = project_root / 'docs' / document.path.relative_to(source_root)
        text = _relink(document.text, document.path, target)
        if TERMS_MARKER in text.split('\n'):
            text = text.replace(TERMS_MARKER, _render_terms(terms, target))
        built[target] = f'{BUILT_NOTICE}\n\n# {document.header.title}\n\n{wrap_markdown(text)}\n'
    return built


def _render_terms(terms: List[DocArticle], target: Path) -> str:
    """
    The glossary's entries, in the order a reader looks them up.

    Args:
        terms: The term articles
        target: The document they are set into

    Returns:
        The entries, separated by blank lines
    """
    return '\n\n'.join(_relink(render_term(term), term.path, target)
                       for term in sorted(terms, key=_lookup_order))


def _lookup_order(term: DocArticle) -> Tuple[str, str, str]:
    """
    Where a term stands: by its first name, then the names beside it, then the qualifier.

    Args:
        term: The term's article

    Returns:
        The sort key
    """
    first, *further = term.header.get_term_names()
    return first.casefold(), ' '.join(further).casefold(), (term.header.qualifier or '').casefold()


def render_term(term: DocArticle) -> str:
    """
    One glossary entry: the term, its qualifier, the first sentence, the rest.

    Args:
        term: The term's article

    Returns:
        The entry's Markdown, not wrapped yet
    """
    header = term.header
    qualifier = f' ({header.qualifier})' if header.qualifier else ''
    opening = f'**{header.title}**{qualifier} — {header.short_text}'
    # Prose runs on behind the first sentence; a list or another block starts below it.
    separator = ' '
    if _LIST_START.match(term.text):
        separator = '\n'
    elif _OTHER_BLOCK_START.match(term.text):
        separator = '\n\n'
    return f'{opening}{separator}{term.text}'.rstrip()


def _relink(text: str, source: Path, target: Path) -> str:
    """
    A text's relative links, rewritten from the article's place to the document's.

    Args:
        text: The Markdown
        source: The article's file
        target: The document it is built into

    Returns:
        The Markdown with its links rewritten
    """
    def rewritten(match: re.Match) -> str:
        """One link; an address, a served route or a heading of the same page stays."""
        address = match.group(2)
        if _ABSOLUTE.match(address):
            return match.group(0)
        path, hash_sign, heading = address.partition('#')
        reached = os.path.normpath(source.parent / path)
        relative = Path(os.path.relpath(reached, target.parent)).as_posix()
        return f'{match.group(1)}{relative}{hash_sign}{heading}{match.group(3)}'

    return _LINK_TARGET.sub(rewritten, text)
