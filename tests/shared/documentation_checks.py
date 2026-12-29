"""
Shared test helper: what in the documentation points at something, held to what is there (#665).

Every check returns one line per fault, `file:line — what is wrong`, so a test can hold the whole
documentation to an empty list and a reader sees every place at once. Nothing is built and nothing
is written.
"""

import ast
import os
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

from python.framework.docs_articles.doc_article_index import DocArticleIndex
from python.framework.docs_articles.markdown_reader import (
    blank_fenced_code,
    read_heading_anchors,
    read_links,
)
from python.framework.types.doc_article_types import DocArticle
from python.framework.types.markdown_types import MarkdownLink

_SERVED_DOCUMENTS = '/api/v1/docs'
_SERVED_DOCUMENT_ROUTE = re.compile(rf'{_SERVED_DOCUMENTS}/([^\s`?#,;()\'"|]+)')
# The routes beside the documents, which name none. A document of such a name could not be fetched.
NOT_A_DOCUMENT = ('search', 'terms')
_SERVED_TERM = 'terms/'
_EXTERNAL = re.compile(r'^[a-z][a-z0-9+.-]*:', re.IGNORECASE)
_LINE_ANCHOR = re.compile(r'L\d+')
_SYMBOL_LABEL = re.compile(r'`([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)`')

# Folders whose content belongs to one installation: git ignores what a run or an operator puts
# there, so a path below them is right without a file in the repository.
_PLACES_OF_ONE_INSTALLATION = ('data', 'user_configs')

# What marks a path as a pattern or an invented example rather than a file.
_PLACEHOLDER = re.compile(r'[<>{}*…]|\.\.\.|(?:^|/)my_')

_SEE = re.compile(r'\b[Ss]ee(?: also)? ((?:the )?\*[^*]+\*(?:(?:,| and|, and| or) (?:the )?\*[^*]+\*)*)')
_ITALIC = re.compile(r'\*([^*]+)\*')
# What a page calls its own parts: a heading, or a paragraph that opens with a bold name.
_OWN_PART = re.compile(r'^#{1,6} (.+)$|\*\*([^*]+)\*\*', re.MULTILINE)
_LINK_ADDRESS = re.compile(r'\]\([^)\s]+\)')


def python_symbols(path: Path) -> Set[str]:
    """
    The classes and functions a module defines at its top level, and each class's members.

    Args:
        path: The module

    Returns:
        `Symbol`, and `Class.member` for a method or a declared field
    """
    symbols: Set[str] = set()
    for node in ast.parse(path.read_text(encoding='utf-8')).body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.add(node.name)
        if isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.add(f'{node.name}.{member.name}')
                elif isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name):
                    symbols.add(f'{node.name}.{member.target.id}')
    return symbols


def _source_of_a_served_name(name: str) -> str:
    """
    The file behind what follows the documents' route.

    Args:
        name: A document's served name, or `terms/` and a glossary term's id

    Returns:
        The file, relative to the repository's root
    """
    return (f'articles/{name}.md' if name.startswith(_SERVED_TERM)
            else f'docs/consumer/{name}.md')


class DocumentationChecks:
    """
    Holds a set of Markdown files to the repository they stand in.

    Args:
        root: The repository's top-level directory
        documents: The Markdown files to check
        repository_files: Every file of the repository, relative to its root
    """

    def __init__(self, root: Path, documents: List[Path], repository_files: List[str]):
        self._root = root
        self._texts = {path: path.read_text(encoding='utf-8') for path in documents}
        self._files = set(repository_files)
        self._folders = {parent.as_posix() for name in repository_files
                         for parent in Path(name).parents}
        self._top_folders = {name.split('/')[0] for name in repository_files if '/' in name}
        self._anchors: Dict[Path, Set[str]] = {}
        self._symbols: Dict[Path, Set[str]] = {}

    def links_that_lead_nowhere(self) -> List[str]:
        """
        Links whose file, served document or heading does not exist.

        Returns:
            One line per fault
        """
        return self._each_internal_link(self._why_it_leads_nowhere)

    def links_by_line_number(self) -> List[str]:
        """
        Links to a line, which moves with the next edit above it while the link still opens.

        Returns:
            One line per fault
        """
        return self._each_internal_link(
            lambda path, link: 'names a line; name the class, the function or the heading'
            if _LINE_ANCHOR.match(link.address.partition('#')[2]) else None)

    def links_that_name_a_missing_symbol(self) -> List[str]:
        """
        Links to a module whose label names a class or function the module does not define.

        Returns:
            One line per fault
        """
        return self._each_internal_link(self._why_the_symbol_is_missing)

    def repository_paths_that_do_not_exist(self) -> List[str]:
        """
        Paths of this repository, in inline code or not, that name no file and no folder.

        Returns:
            One line per fault
        """
        path_start = re.compile(
            rf'(?<![\w/.~<>-])(?:{"|".join(map(re.escape, sorted(self._top_folders)))})/[^\s`,;()\'"|*\]]*')
        faults: List[str] = []
        for document, text in self._texts.items():
            for line, prose in self._prose_lines(text):
                for written in path_start.findall(prose):
                    named = re.split(r'::|#|:\d', written)[0].rstrip('/.:')
                    if (named.split('/')[0] in _PLACES_OF_ONE_INSTALLATION
                            or _PLACEHOLDER.search(written)
                            or named in self._files or named in self._folders):
                        continue
                    faults.append(f'{self._name(document)}:{line} — `{named}` does not exist')
        return faults

    def served_documents_that_do_not_exist(self) -> List[str]:
        """
        Routes of a served document, written out rather than linked, that serve none.

        Returns:
            One line per fault
        """
        faults: List[str] = []
        for document, text in self._texts.items():
            for line, prose in self._prose_lines(text):
                for name in _SERVED_DOCUMENT_ROUTE.findall(prose):
                    if (name in NOT_A_DOCUMENT or _PLACEHOLDER.search(name)
                            or _source_of_a_served_name(name.rstrip('.:')) in self._files):
                        continue
                    faults.append(
                        f'{self._name(document)}:{line} — no document is served as {name}')
        return faults

    def see_references_that_lead_nowhere(self, index: DocArticleIndex) -> List[str]:
        """
        A "See *name*" that is neither a term of the glossary nor a part of the same page.

        Args:
            index: The glossary's terms

        Returns:
            One line per fault
        """
        faults: List[str] = []
        for document, text in self._texts.items():
            prose = blank_fenced_code(text)
            own_parts = ' '.join(heading or bold for heading, bold in _OWN_PART.findall(prose))
            own_parts = own_parts.replace('`', '').casefold()
            for reference in _SEE.findall(' '.join(prose.split())):
                faults.extend(
                    f'{self._name(document)} — *{name}* is no term and no part of the page'
                    for name in _ITALIC.findall(reference)
                    if not index.get_terms_named(name) and name.casefold() not in own_parts)
        return faults

    @staticmethod
    def _prose_lines(text: str) -> List[Tuple[int, str]]:
        """
        A text's lines without its code blocks and without the addresses of its links.

        Args:
            text: The Markdown

        Returns:
            One (line number, line) each
        """
        return list(enumerate(_LINK_ADDRESS.sub(']', blank_fenced_code(text)).split('\n'), start=1))

    def _each_internal_link(self, why: Callable[[Path, MarkdownLink], Optional[str]]) -> List[str]:
        """
        Ask one question of every link that stays inside the repository.

        Args:
            why: Says what is wrong with a document's link, or None

        Returns:
            One line per fault
        """
        faults: List[str] = []
        for document, text in self._texts.items():
            for link in read_links(text):
                if _EXTERNAL.match(link.address):
                    continue
                fault = why(document, link)
                if fault:
                    faults.append(f'{self._name(document)}:{link.line} — {link.address} {fault}')
        return faults

    def _why_it_leads_nowhere(self, document: Path, link: MarkdownLink) -> Optional[str]:
        """
        What a link misses.

        Args:
            document: The file it stands in
            link: The link

        Returns:
            The fault, or None where the link is good
        """
        path, _, heading = link.address.partition('#')
        if path in (_SERVED_DOCUMENTS, *(f'{_SERVED_DOCUMENTS}/{name}' for name in NOT_A_DOCUMENT)):
            return None
        target = self._target(document, path)
        if target is None:
            return 'is an address of the server that serves no document'
        name = self._name(target)
        if name not in self._files and name not in self._folders:
            return 'does not exist'
        if not heading or _LINE_ANCHOR.match(heading):
            return None
        if target.suffix != '.md':
            return 'names a heading in a file that has none'
        if target not in self._anchors:
            self._anchors[target] = read_heading_anchors(target.read_text(encoding='utf-8'))
        return None if heading in self._anchors[target] else 'names a heading that does not exist'

    def _why_the_symbol_is_missing(self, document: Path, link: MarkdownLink) -> Optional[str]:
        """
        What a link into the code names that is not there.

        Args:
            document: The file it stands in
            link: The link

        Returns:
            The fault, or None where the label names no symbol or a defined one
        """
        label = _SYMBOL_LABEL.fullmatch(link.label)
        target = self._target(document, link.address.partition('#')[0])
        if label is None or label.group(1).endswith('.py') or target is None \
                or target.suffix != '.py' or not target.is_file():
            return None
        if target not in self._symbols:
            self._symbols[target] = python_symbols(target)
        return None if label.group(1) in self._symbols[target] \
            else f'does not define {label.group(1)}'

    def _target(self, document: Path, path: str) -> Optional[Path]:
        """
        The file or folder a link's path leads to.

        Args:
            document: The file the link stands in
            path: The address without its heading

        Returns:
            The place, or None for a server address that serves no document
        """
        if path.startswith(f'{_SERVED_DOCUMENTS}/'):
            return self._root / _source_of_a_served_name(path[len(_SERVED_DOCUMENTS) + 1:])
        if path.startswith('/'):
            return None
        return Path(os.path.normpath(document.parent / path)) if path else document

    def _name(self, path: Path) -> str:
        """
        A path as the repository names it.

        Args:
            path: The path

        Returns:
            It relative to the root; as it is where it leads out of the repository
        """
        return path.relative_to(self._root).as_posix() if path.is_relative_to(self._root) \
            else str(path)


def code_targets_that_are_gone(articles: List[DocArticle], root: Path) -> List[str]:
    """
    Articles whose `code` names a module or a symbol that does not exist.

    Args:
        articles: Every article
        root: The repository's top-level directory

    Returns:
        One line per fault
    """
    faults: List[str] = []
    for article in articles:
        if article.header.code is None:
            continue
        module, _, symbol = article.header.code.partition('::')
        path = root / module
        if not path.is_file() or symbol not in python_symbols(path):
            faults.append(f'{article.path.name} — {article.header.code} does not exist')
    return faults
