"""
FiniexTestingIDE - Documentation Build CLI
Builds the documents under docs/ whose source is an article under articles/, looks a term up, and
asks the websites the documentation links to

Usage:
    python python/cli/docs_build_cli.py build
    python python/cli/docs_build_cli.py find-term drawdown
    python python/cli/docs_build_cli.py find-term --code BookingPeriod
    python python/cli/docs_build_cli.py find-term price --audience consumer
    python python/cli/docs_build_cli.py check-external-links
"""

import argparse
import sys

from python.framework.docs_articles.docs_build_console import DocsBuildConsole
from python.framework.docs_articles.docs_external_links_console import DocsExternalLinksConsole
from python.framework.docs_articles.docs_lookup_console import DocsLookupConsole
from python.framework.types.doc_article_types import DocAudience


def main() -> None:
    """Parse the command line and run the chosen command."""
    parser = argparse.ArgumentParser(description='Build the documentation from its articles')
    subparsers = parser.add_subparsers(dest='command', required=True)
    subparsers.add_parser('build', help='Write every document that is built from articles')
    find = subparsers.add_parser('find-term', help='Print the glossary entries that fit')
    find.add_argument('text', nargs='?', help='Words that all stand in the term or its qualifier')
    find.add_argument('--audience', type=DocAudience, choices=list(DocAudience),
                      help='Only entries written for this reader')
    find.add_argument('--code', help='Only the entry that names this class or function')
    subparsers.add_parser('check-external-links',
                          help='Ask every website the documentation links to')
    args = parser.parse_args()

    if args.command == 'find-term':
        sys.exit(DocsLookupConsole().run(args.text, args.audience, args.code))
    if args.command == 'check-external-links':
        sys.exit(DocsExternalLinksConsole().run())
    sys.exit(DocsBuildConsole().run())


if __name__ == '__main__':
    main()
