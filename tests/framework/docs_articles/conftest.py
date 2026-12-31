"""
Fixtures for the documentation article tests: a small set of articles in a folder of its own.
"""

from pathlib import Path
from typing import Callable

import pytest

from python.framework.docs_articles.docs_builder import TERMS_MARKER

_GLOSSARY = f"""---
id: glossary
article_kind: document
title: Glossary
audience: [algo]
---

What each word means.

{TERMS_MARKER}
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A project folder holding one document article, the glossary's preface."""
    preface = tmp_path / 'articles/documents/glossary.md'
    preface.parent.mkdir(parents=True)
    preface.write_text(_GLOSSARY, encoding='utf-8')
    return tmp_path


@pytest.fixture
def add_term(project: Path) -> Callable[..., Path]:
    """Writes one term article into the project and returns its file."""
    def write(term_id: str, title: str, short_text: str = 'A thing.', text: str = '',
              header: str = '') -> Path:
        path = project / f'articles/terms/{term_id}.md'
        path.parent.mkdir(exist_ok=True)
        path.write_text(
            f'---\nid: {term_id}\narticle_kind: term\ntitle: {title}\naudience: [algo]\n'
            f'short_text: >-\n  {short_text}\n{header}---\n\n{text}\n', encoding='utf-8')
        return path
    return write
