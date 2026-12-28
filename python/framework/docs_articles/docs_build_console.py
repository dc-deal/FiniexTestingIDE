"""
The documentation build as the terminal runs it (#665): write what changed, and say what that was.
"""

from python.framework.docs_articles.doc_article_loader import PROJECT_ROOT
from python.framework.docs_articles.docs_builder import build_documents
from python.framework.exceptions.doc_article_errors import DocArticleError
from python.framework.utils.file_utils import create_directory


class DocsBuildConsole:
    """Writes the built documents and reports each one."""

    def run(self) -> int:
        """
        Build every document and write the ones whose text changed.

        Returns:
            Process exit code: 0 when the documents stand, 1 when an article has to be corrected
        """
        try:
            documents = build_documents()
        except DocArticleError as error:
            print(f'❌ Nothing written — {error}')
            return 1
        for path, text in documents.items():
            unchanged = path.exists() and path.read_text(encoding='utf-8') == text
            if not unchanged:
                create_directory(path.parent, holds='the built documents')
                path.write_text(text, encoding='utf-8', newline='\n')
            print(f"{'  unchanged' if unchanged else '✅ written  '}  {path.relative_to(PROJECT_ROOT)}")
        return 0
