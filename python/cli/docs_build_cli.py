"""
FiniexTestingIDE - Documentation Build CLI
Builds the documents under docs/ whose source is an article under articles/

Usage:
    python python/cli/docs_build_cli.py build
"""

import argparse
import sys

from python.framework.docs_articles.docs_build_console import DocsBuildConsole


def main() -> None:
    """Parse the command line and run the chosen command."""
    parser = argparse.ArgumentParser(description='Build the documentation from its articles')
    subparsers = parser.add_subparsers(dest='command', required=True)
    subparsers.add_parser('build', help='Write every document that is built from articles')
    parser.parse_args()
    sys.exit(DocsBuildConsole().run())


if __name__ == '__main__':
    main()
