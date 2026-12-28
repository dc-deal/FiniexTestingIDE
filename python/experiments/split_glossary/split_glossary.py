"""
One-time: splits the hand-kept docs/glossary.md into one article per term (#665).

Reads the glossary, writes `articles/terms/<id>.md` and `articles/documents/glossary.md`, then
builds the glossary again and proves that every entry still says the same, word for word and block
for block. It refuses a glossary that is built already.

Usage:
    PYTHONPATH=. python python/experiments/split_glossary/split_glossary.py
"""

import os
import re
import sys
import textwrap
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

from python.framework.docs_articles.doc_article_loader import ARTICLES_ROOT, PROJECT_ROOT
from python.framework.docs_articles.docs_builder import TERMS_MARKER, build_documents
from python.framework.docs_articles.markdown_wrapper import wrap_markdown

GLOSSARY = PROJECT_ROOT / 'docs/glossary.md'
_LEAD = re.compile(r'((?:\*\*[^*]+\*\*(?:\s+·\s+)?)+)(?:\s+\((.*?)\))?\s+—\s+(.*)\Z', re.DOTALL)
_SENTENCE_END = re.compile(r'(?<=[.?!])\s+(?=[A-Z`*\[(])')


def flat(text: str) -> str:
    """The text on one line, each run of blanks one space."""
    return re.sub(r'\s+', ' ', text).strip()


def read_entry(entry: str) -> Tuple[str, str, str, str]:
    """An entry's title, qualifier, first sentence and remaining text."""
    lead, qualifier, body = _LEAD.match(entry).groups()
    title = ' · '.join(flat(name) for name in re.findall(r'\*\*([^*]+)\*\*', lead))
    qualifier = flat(qualifier or '')
    head, line_break, items = body.partition('\n- ')
    sentences = _SENTENCE_END.split(flat(head), maxsplit=1)
    rest = sentences[1] if len(sentences) > 1 else ''
    if line_break:
        assert not rest, f'a list after more than one sentence: {title}'
        rest = f'- {items}'
    return title, qualifier, sentences[0], rest


def slug(text: str) -> str:
    """Lower-case letters and digits joined by hyphens."""
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def relink(text: str, folder: Path) -> str:
    """The glossary's links as they are written from an article's folder."""
    prefix = Path(os.path.relpath(GLOSSARY.parent, folder)).as_posix()
    return re.sub(r'\]\((?![a-z]+:|/|#)([^)\s]+)\)',
                  lambda match: f']({os.path.normpath(f"{prefix}/{match.group(1)}")})', text)


def write_article(path: Path, header: Dict[str, object], text: str) -> None:
    """One article file."""
    short_text = header.pop('short_text', None)
    raw = yaml.safe_dump(header, sort_keys=False, allow_unicode=True, width=10_000)
    if short_text:
        # A folded block: wrapped like the text, and nothing in it is read as YAML.
        raw += 'short_text: >-\n' + textwrap.indent(wrap_markdown(short_text, width=98), '  ') + '\n'
    body = wrap_markdown(relink(text, path.parent))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'---\n{raw}---\n' + (f'\n{body}\n' if body else ''), encoding='utf-8')


def main() -> int:
    """Split, build, compare."""
    before = GLOSSARY.read_text(encoding='utf-8')
    if before.startswith('<!-- Built from'):
        print('the glossary is built from articles already')
        return 1
    preface, _, body = before.partition('\n---\n')
    entries: List[str] = re.split(r'\n\n(?=\*\*)', body.strip())
    parsed = [read_entry(entry) for entry in entries]
    firsts = [title.split(' · ')[0] for title, *_ in parsed]
    taken = set()
    for (title, qualifier, short_text, rest), first in zip(parsed, firsts):
        shared = firsts.count(first) > 1
        article_id = slug(f'{first} {qualifier}' if shared else first)
        assert article_id not in taken, article_id
        taken.add(article_id)
        header = {'id': article_id, 'article_kind': 'term', 'title': title}
        if qualifier:
            header['qualifier'] = qualifier
        header |= {'audience': ['algo', 'code'],
                   'short_text': relink(short_text, ARTICLES_ROOT / 'terms')}
        write_article(ARTICLES_ROOT / 'terms' / f'{article_id}.md', header, rest)
    page = preface.split('\n', 1)[1].strip() + f'\n\n---\n\n{TERMS_MARKER}'
    write_article(ARTICLES_ROOT / 'documents/glossary.md',
                  {'id': 'glossary', 'article_kind': 'document', 'title': 'Glossary',
                   'audience': ['algo', 'code']}, page)

    built = build_documents()[GLOSSARY]
    after = re.split(r'\n\n(?=\*\*)', built.partition('\n---\n')[2].strip())

    def blocks(entry: str) -> str:
        """An entry's words, its list items kept apart and a double lead written as one."""
        lead, qualifier, text = _LEAD.match(entry).groups()
        title = flat(lead).replace('** · **', ' · ')
        return f'{title} {flat(qualifier or '')} — ' + '\n- '.join(flat(part) for part in text.split('\n- '))

    assert sorted(map(blocks, entries)) == sorted(map(blocks, after)), 'an entry changed its words'
    assert flat(preface) == flat(built.partition('\n---\n')[0].split('-->', 1)[1]), 'the preface changed'
    print(f'{len(entries)} terms, every entry unchanged')
    return 0


if __name__ == '__main__':
    sys.exit(main())
