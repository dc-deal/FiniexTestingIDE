"""
The documentation articles as an index (#665) — which article explains this word, this class, or
speaks to this reader.

Built from the articles in memory and kept for the process, like the search over the served
documents: the articles ship with the code, so a change to them is a deployment, and a file on disk
would be a second copy that can be out of date.
"""

from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

from python.framework.docs_articles.doc_article_loader import ARTICLES_ROOT, read_articles
from python.framework.types.doc_article_types import DocArticle, DocArticleKind, DocAudience


class DocArticleIndex:
    """
    Looks up glossary terms by what a reader has in hand.

    Args:
        articles: Every article
    """

    def __init__(self, articles: List[DocArticle]):
        self._terms = [article for article in articles
                       if article.header.article_kind is DocArticleKind.TERM]
        self._by_name: Dict[str, List[DocArticle]] = {}
        for term in self._terms:
            for name in term.header.get_term_names():
                self._by_name.setdefault(name.casefold(), []).append(term)

    def get_terms_named(self, name: str) -> List[DocArticle]:
        """
        The entries that explain exactly this word.

        Args:
            name: The term as it is written, in any case

        Returns:
            One entry per meaning; empty where the glossary has none
        """
        return list(self._by_name.get(name.casefold(), []))

    def find_terms(self, text: Optional[str] = None, audience: Optional[DocAudience] = None,
                   code: Optional[str] = None) -> List[DocArticle]:
        """
        The entries every given condition holds for.

        Args:
            text: Part of the term or of its qualifier, in any case
            audience: A reader the entry is written for
            code: The class or function the entry names, alone or as `path::Symbol`

        Returns:
            The entries, in the order of their ids
        """
        return [term for term in self._terms
                if (text is None or self._is_named(term, text))
                and (audience is None or audience in term.header.audience)
                and (code is None or term.header.code is not None
                     and code in (term.header.code, term.header.code.partition('::')[2]))]

    @staticmethod
    def _is_named(term: DocArticle, text: str) -> bool:
        """
        Whether a text stands in a term's title or qualifier.

        Args:
            term: The term's article
            text: The text looked for

        Returns:
            True when it does
        """
        return text.casefold() in f"{term.header.title} {term.header.qualifier or ''}".casefold()


@lru_cache(maxsize=None)
def doc_article_index(root: Path = ARTICLES_ROOT) -> DocArticleIndex:
    """
    The index over a folder of articles, built at the first call.

    Args:
        root: The folder the articles lie in

    Returns:
        The index
    """
    return DocArticleIndex(read_articles(root))
