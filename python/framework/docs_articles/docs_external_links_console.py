"""
Asks every website the documentation links to whether the page is still there (#665).

A command and never a test: the answer depends on other people's servers, and a suite that turns
red because one of them is down says nothing about this repository.
"""

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List

import requests

from python.framework.docs_articles.doc_article_loader import PROJECT_ROOT
from python.framework.docs_articles.markdown_reader import list_documentation_files, read_links
from python.framework.exceptions.connection_errors import ConnectionAttemptFailedError
from python.framework.utils.http_attempt import send_classified

_WEBSITE = re.compile(r'^https?://')
_TIMEOUT_S = 15.0
# Nearly all of the time is waiting for an answer.
_ASKED_AT_ONCE = 8

# The two answers that say the page itself is gone. Every other refusal is about the asking: many
# sites turn a program away and show the same page to a browser.
_GONE = (404, 410)


class DocsExternalLinksConsole:
    """Asks each address once and prints what it answered."""

    def __init__(self, root: Path = PROJECT_ROOT):
        self._root = root

    def run(self) -> int:
        """
        Check every external link and print one line per address.

        Returns:
            Process exit code: 0 when no page is gone, 1 when one is or git cannot list the files
        """
        documents = list_documentation_files(self._root)
        if documents is None:
            print('❌ Nothing checked — git cannot list the documentation')
            return 1
        places = sorted(self._places_by_address(documents).items())
        with ThreadPoolExecutor(max_workers=_ASKED_AT_ONCE) as pool:
            verdicts = list(pool.map(self._ask, [address for address, _ in places]))
        for verdict, (address, linked_from) in zip(verdicts, places):
            print(f"{verdict}  {address}  ({', '.join(linked_from)})")
        return 1 if any(verdict.startswith('❌') for verdict in verdicts) else 0

    def _places_by_address(self, documents: List[Path]) -> Dict[str, List[str]]:
        """
        Every external address with the places that link to it.

        Args:
            documents: The Markdown files

        Returns:
            `file:line` of each place, by address
        """
        places: Dict[str, List[str]] = {}
        for document in documents:
            for link in read_links(document.read_text(encoding='utf-8')):
                if _WEBSITE.match(link.address):
                    places.setdefault(link.address, []).append(
                        f'{document.relative_to(self._root)}:{link.line}')
        return places

    @staticmethod
    def _ask(address: str) -> str:
        """
        One request, and what its answer means for the link.

        Args:
            address: The page's address

        Returns:
            The verdict as it is printed
        """
        try:
            with send_classified(
                    lambda: requests.get(address, timeout=_TIMEOUT_S, stream=True), address):
                return '✅ there     '
        except ConnectionAttemptFailedError as error:
            answer = getattr(error.__cause__, 'response', None)
            if answer is not None and answer.status_code in _GONE:
                return '❌ gone      '
            reason = f'HTTP {answer.status_code}' if answer is not None \
                else type(error.__cause__).__name__
            return f'⚠️ not checked: {reason}'
