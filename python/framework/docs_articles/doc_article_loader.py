"""
Reads the documentation articles (#665) — the header, the text, and the rules both are held to.

`articles/` lies beside `docs/`, never inside it: `docs/` is what the articles are built into, and
a source inside the tree it builds would be found twice by everything that reads that tree.

A term that is the word for one served field names the field and holds no first sentence of its own:
the field's docstring has it, and it is set here, so every reader of the articles finds it filled. Where
such a term is served, the place that explains it is the one the field's entry names.

The header is refused wherever YAML would quietly read something else than what is written: a key
given twice keeps only the last one, and a ` #` outside quotes cuts the value off at that point.
"""

import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml
from pydantic import ValidationError

from python.api.field_catalog.field_catalog import FIELD_ENTRIES, covered_fields, hint_of
from python.framework.exceptions.doc_article_errors import DocArticleError
from python.framework.types.doc_article_types import (
    DocArticle,
    DocArticleHeader,
    DocArticleKind,
    DocAudience,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ARTICLES_ROOT = PROJECT_ROOT / 'articles'

# Where each kind lies under the root. A document keeps the sub-path it has under `docs/`.
KIND_FOLDERS = {
    DocArticleKind.TERM: 'terms',
    DocArticleKind.DOCUMENT: 'documents',
}

_HEADER = re.compile(r'\A---\n(.*?\n)---\n(.*)\Z', re.DOTALL)
_KEY = re.compile(r'^([A-Za-z_]+):', re.MULTILINE)
_BLOCK_VALUE = re.compile(r'^[A-Za-z_]+: *[>|][-+]?\s*$')
_QUOTED = re.compile(r'"[^"]*"' + r"|'[^']*'")
_COMMENT = re.compile(r'(?:^|\s)#')


def read_article(path: Path) -> DocArticle:
    """
    One article, validated. A term that names a served field has no first sentence yet:
    `read_articles` sets it.

    Args:
        path: The article's file

    Returns:
        The article
    """
    match = _HEADER.match(path.read_text(encoding='utf-8'))
    if match is None:
        raise DocArticleError(f'{path}: no header — the file starts with a block between two `---` lines')
    raw_header, text = match.groups()
    try:
        header = DocArticleHeader(**_read_header(raw_header))
    except (ValidationError, yaml.YAMLError, ValueError) as error:
        raise DocArticleError(f'{path}: {error}') from error
    if header.id != path.stem:
        raise DocArticleError(f"{path}: the id is '{header.id}', but the file is named '{path.stem}'")
    return DocArticle(path=path, header=header, text=text.strip())


def _read_header(raw_header: str) -> Dict[str, Any]:
    """
    A header's keys, refused where YAML would drop part of what is written.

    Args:
        raw_header: The lines between the two `---`

    Returns:
        The keys and their values
    """
    keys = _KEY.findall(raw_header)
    repeated = sorted({key for key in keys if keys.count(key) > 1})
    if repeated:
        raise ValueError(f"the header gives {', '.join(repeated)} more than once")
    _refuse_a_cut_off_value(raw_header)
    header = yaml.safe_load(raw_header)
    if not isinstance(header, dict):
        raise ValueError('the header holds no keys')
    return header


def _refuse_a_cut_off_value(raw_header: str) -> None:
    """
    Refuse a line YAML would read only up to its `#`.

    Args:
        raw_header: The lines between the two `---`
    """
    in_block = False
    for line in raw_header.split('\n'):
        if not line.startswith(' '):
            in_block = _BLOCK_VALUE.match(line) is not None
        # The lines under `key: >-` are text to YAML too, a # included.
        elif in_block:
            continue
        if _COMMENT.search(_QUOTED.sub('', line)):
            raise ValueError(f'put the value in quotes, or everything from the # on is lost: {line}')


def read_articles(root: Path = ARTICLES_ROOT) -> List[DocArticle]:
    """
    Every article, terms first, each kind in the order of its paths.

    Args:
        root: The folder the articles lie in

    Returns:
        The articles
    """
    articles: List[DocArticle] = []
    for kind, folder in KIND_FOLDERS.items():
        for path in sorted((root / folder).rglob('*.md')):
            article = read_article(path)
            if article.header.article_kind is not kind:
                raise DocArticleError(
                    f'{path}: a {article.header.article_kind} does not belong under {folder}/')
            articles.append(article)
    if not articles:
        raise DocArticleError(f'no articles under {root}')
    articles = _with_the_sentences_of_their_fields(articles)
    _refuse_an_id_used_twice(articles)
    _refuse_a_term_explained_twice(articles)
    return articles


def _with_the_sentences_of_their_fields(articles: List[DocArticle]) -> List[DocArticle]:
    """
    The articles with every term that names a served field completed from it.

    Args:
        articles: Every article, as written

    Returns:
        The same articles, each term with its first sentence, its qualifier and, where it is
        served, the place that explains it
    """
    fields = covered_fields()
    entries = {entry.field_key: entry for entry in FIELD_ENTRIES}
    completed: List[DocArticle] = []
    for article in articles:
        field_key = article.header.field_key
        if field_key is not None:
            if field_key not in fields:
                raise DocArticleError(
                    f"{article.path}: the field catalog describes no served field '{field_key}'")
            from_the_field = {
                'short_text': hint_of(fields[field_key][0]), 'qualifier': f'`{field_key}`'}
            if DocAudience.CONSUMER in article.header.audience:
                from_the_field['served_document'] = entries[field_key].document
                from_the_field['served_heading'] = entries[field_key].heading
            article = replace(article, header=article.header.model_copy(update=from_the_field))
        completed.append(article)
    return completed


def _refuse_an_id_used_twice(articles: List[DocArticle]) -> None:
    """
    An id names one article of its kind, wherever its file lies.

    Args:
        articles: Every article
    """
    seen: Dict[Tuple[DocArticleKind, str], Path] = {}
    for article in articles:
        key = (article.header.article_kind, article.header.id)
        if key in seen:
            raise DocArticleError(f"{article.path}: the id '{key[1]}' belongs to {seen[key]} already")
        seen[key] = article.path


def _refuse_a_term_explained_twice(articles: List[DocArticle]) -> None:
    """
    Two entries for one term need a qualifier each, or a reader cannot tell them apart.

    Args:
        articles: Every article
    """
    seen: Dict[str, Path] = {}
    for article in articles:
        if article.header.article_kind is not DocArticleKind.TERM:
            continue
        for name in article.header.get_term_names():
            key = f'{name.casefold()} ({article.header.qualifier})'
            if key in seen:
                raise DocArticleError(
                    f"{article.path}: '{name}' is explained in {seen[key]} already — "
                    f'one entry, or a qualifier that says which meaning each one is')
            seen[key] = article.path
