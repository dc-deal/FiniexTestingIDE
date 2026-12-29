"""
The documentation articles as an index (#665) — which article explains this word, this class, or
speaks to this reader.

Built from the articles in memory and kept for the process, like the search over the served
documents: the articles ship with the code, so a change to them is a deployment, and a file on disk
would be a second copy that can be out of date.
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

from python.framework.docs_articles.doc_article_loader import ARTICLES_ROOT, read_articles
from python.framework.types.doc_article_types import DocArticle, DocArticleKind, DocAudience

_WORD_BREAK = re.compile(r'[_-]')


class DocArticleIndex:
    """
    Looks up glossary terms by what a reader has in hand.

    Args:
        articles: Every article
    """

    def __init__(self, articles: List[DocArticle]):
        self._terms = sorted((article for article in articles
                              if article.header.article_kind is DocArticleKind.TERM),
                             key=lambda term: term.header.get_lookup_key())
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

    def get_term(self, term_id: str, audience: DocAudience) -> Optional[DocArticle]:
        """
        One entry by its id, where it is written for a reader.

        Args:
            term_id: The entry's id
            audience: The reader

        Returns:
            The entry, or None where there is none for this reader
        """
        return next((term for term in self.find_terms(audience=audience)
                     if term.header.id == term_id), None)

    def find_terms(self, text: Optional[str] = None, audience: Optional[DocAudience] = None,
                   code: Optional[str] = None, in_first_sentence: bool = False) -> List[DocArticle]:
        """
        The entries every given condition holds for.

        Args:
            text: Words that all stand in the term or its qualifier, in any case and as parts of
                words too; `_` and `-` part words like a space, so `dry_run` finds *dry run*.
                None asks for no word, while a text without one finds nothing
            audience: A reader the entry is written for
            code: The class or function the entry names, alone or as `path::Symbol`
            in_first_sentence: Whether a word may stand in the first sentence instead

        Returns:
            The entries in the glossary's order, those whose own name holds every word first
        """
        words = _WORD_BREAK.sub(' ', (text or '').casefold()).split()
        if text is not None and not words:
            return []
        found = [term for term in self._terms
                 if self._holds(term, words, in_first_sentence)
                 and (audience is None or audience in term.header.audience)
                 and (code is None or term.header.code is not None
                      and code in (term.header.code, term.header.code.partition('::')[2]))]
        return sorted(found, key=lambda term: not _all_stand_in(words, term.header.title))

    @staticmethod
    def _holds(term: DocArticle, words: List[str], in_first_sentence: bool) -> bool:
        """
        Whether every word stands in a term's title, its qualifier or, where asked, its sentence.

        Args:
            term: The term's article
            words: The words looked for, in lower case
            in_first_sentence: Whether the first sentence is looked through too

        Returns:
            True when each does
        """
        header = term.header
        sentence = header.short_text if in_first_sentence else ''
        return _all_stand_in(words, f"{header.title} {header.qualifier or ''} {sentence}")


def _all_stand_in(words: List[str], text: str) -> bool:
    """
    Whether every word stands in a text, as a word or as a part of one.

    Args:
        words: The words, in lower case
        text: The text, in any case

    Returns:
        True when each does
    """
    return all(word in text.casefold() for word in words)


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
