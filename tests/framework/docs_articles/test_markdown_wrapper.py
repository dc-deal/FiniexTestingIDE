"""
Wrapping changes where lines break and nothing else (#665).
"""

import re

import pytest

from python.framework.docs_articles.markdown_wrapper import LINE_WIDTH, wrap_markdown

_WORDS = 'word ' * 40


class TestWrapping:
    """The lines a paragraph is set into."""

    def test_a_paragraph_is_re_flowed(self):
        lines = wrap_markdown(_WORDS).split('\n')
        assert len(lines) > 1
        assert all(len(line) <= LINE_WIDTH for line in lines)
        assert ' '.join(lines) == _WORDS.strip()

    def test_wrapping_twice_changes_nothing(self):
        text = f'{_WORDS}\n\n- {_WORDS}\n  {_WORDS}\n1. {_WORDS}'
        assert wrap_markdown(wrap_markdown(text)) == wrap_markdown(text)

    def test_a_list_item_keeps_its_line_and_its_indent(self):
        lines = wrap_markdown(f'- {_WORDS}\n- short').split('\n')
        assert lines[0].startswith('- word') and lines[1].startswith('  word')
        assert lines[-1] == '- short'

    @pytest.mark.parametrize('kept', [
        f'| {_WORDS} |', f'## {_WORDS.strip()}', f'> {_WORDS.strip()}', f'```\n{_WORDS}\n  x\n```',
    ])
    def test_what_is_not_prose_stays(self, kept):
        assert wrap_markdown(kept) == kept

    @pytest.mark.parametrize('whole', ['[a link text](a/b.md#c)', '`some inline code`'])
    def test_a_link_and_inline_code_are_never_broken(self, whole):
        for length in range(60, 100):
            assert whole in wrap_markdown(f'{"x" * length} {whole} end')

    def test_a_single_long_word_keeps_the_marker_behind_it(self):
        assert wrap_markdown(f'{"x" * 99} - an aside') == f'{"x" * 99} -\nan aside'

    @pytest.mark.parametrize('opening', ['**bold**', '-', '1.', '#', '>', '|', '---', '==='])
    def test_no_line_begins_a_block_the_text_did_not_have(self, opening):
        for length in range(80, 100):
            wrapped = wrap_markdown(f'{"x" * (length - 5)} abcd {opening} {_WORDS}')
            assert not any(line.startswith(opening) for line in wrapped.split('\n')), length
            assert re.sub(r'\s+', ' ', wrapped) == f'{"x" * (length - 5)} abcd {opening} {_WORDS}'.strip()
