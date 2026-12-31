"""
The committed documents are what their articles build (#665).

Whoever edits a built document by hand, or an article or a served field's first sentence without
building, turns this red.
"""

from python.framework.docs_articles.doc_article_loader import PROJECT_ROOT, read_articles
from python.framework.docs_articles.docs_builder import (
    BUILD_COMMAND,
    BUILT_NOTICE,
    build_documents,
)
from python.framework.types.doc_article_types import DocArticleKind


class TestTheCommittedDocuments:
    """`docs/` against `articles/`."""

    def test_each_built_document_is_what_its_articles_say(self):
        for path, text in build_documents().items():
            assert path.read_text(encoding='utf-8') == text, (
                f'{path.relative_to(PROJECT_ROOT)} is not what its articles build. Edit the '
                f'article, or the docstring of the field it names, never the document. Then run: '
                f'{BUILD_COMMAND}')

    def test_no_built_document_has_lost_its_article(self):
        built = set(build_documents())
        for path in (PROJECT_ROOT / 'docs').rglob('*.md'):
            if path.read_text(encoding='utf-8').startswith(BUILT_NOTICE.split(' — ')[0]):
                assert path in built, f'{path} was built from an article that is gone'

    def test_the_glossary_is_built(self):
        assert PROJECT_ROOT / 'docs/glossary.md' in build_documents()
        assert any(article.header.article_kind is DocArticleKind.TERM
                   for article in read_articles())
