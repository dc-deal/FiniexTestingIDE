"""
The glossary as the terminal answers from it (#665): which entry explains this word or this class.
"""

import textwrap
from typing import Optional

from python.framework.docs_articles.doc_article_index import doc_article_index
from python.framework.docs_articles.doc_article_loader import PROJECT_ROOT
from python.framework.exceptions.doc_article_errors import DocArticleError
from python.framework.types.doc_article_types import DocArticle, DocAudience


class DocsLookupConsole:
    """Prints the terms that fit, each with the place its entry is edited in."""

    def run(self, text: Optional[str], audience: Optional[DocAudience], code: Optional[str]) -> int:
        """
        Look the terms up and print them.

        Args:
            text: Part of the term or of its qualifier
            audience: A reader the entry is written for
            code: The class or function the entry names

        Returns:
            Process exit code: 0 when a term fits, 1 when none does or an article is refused
        """
        try:
            terms = doc_article_index().find_terms(text=text, audience=audience, code=code)
        except DocArticleError as error:
            print(f'❌ {error}')
            return 1
        for term in terms:
            self._print_term(term)
        print(f'{len(terms)} term(s)')
        return 0 if terms else 1

    @staticmethod
    def _print_term(term: DocArticle) -> None:
        """
        One term: its name, its first sentence, its file, and the field that holds the sentence.

        Args:
            term: The term's article
        """
        qualifier = f' ({term.header.qualifier})' if term.header.qualifier else ''
        print(f'{term.header.title}{qualifier}')
        print(textwrap.fill(term.header.short_text, width=100, initial_indent='    ',
                            subsequent_indent='    '))
        field = term.header.field_key
        sentence = f' · first sentence: the docstring of the served field `{field}`' if field else ''
        print(f'    {term.path.relative_to(PROJECT_ROOT)}{sentence}\n')
