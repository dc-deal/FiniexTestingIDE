"""
The command that asks the linked websites (#665), against answers given here — no request leaves.
"""

import io

import pytest
import requests

from python.framework.docs_articles import docs_external_links_console
from python.framework.docs_articles.docs_external_links_console import DocsExternalLinksConsole


@pytest.fixture
def answers(tmp_path, monkeypatch) -> dict:
    """A page linking to two sites, and what each address answers: a status or an exception."""
    page = tmp_path / 'docs/page.md'
    page.parent.mkdir()
    page.write_text('[a](https://a.example) [b](https://b.example/x)\n\n[a](https://a.example)\n'
                    '[local](page.md) `[c](https://c.example)`\n', encoding='utf-8')
    given = {'https://a.example': 200, 'https://b.example/x': 200}

    def get(address: str, **_) -> requests.Response:
        """The answer of one address."""
        if isinstance(given[address], Exception):
            raise given[address]
        response = requests.Response()
        response.status_code = given[address]
        response.raw = io.BytesIO()
        return response
    monkeypatch.setattr(docs_external_links_console, 'list_documentation_files', lambda root: [page])
    monkeypatch.setattr(requests, 'get', get)
    return given


def _run(tmp_path, capsys) -> tuple:
    """The exit code and the printed lines."""
    return DocsExternalLinksConsole(tmp_path).run(), capsys.readouterr().out.splitlines()


def test_each_address_is_asked_once_and_named_with_its_places(tmp_path, answers, capsys):
    code, lines = _run(tmp_path, capsys)
    assert code == 0
    assert len(lines) == 2
    assert lines[0].endswith('https://a.example  (docs/page.md:1, docs/page.md:3)')


@pytest.mark.parametrize('answer, code, said', [
    (404, 1, 'gone'), (410, 1, 'gone'), (403, 0, 'HTTP 403'), (503, 0, 'HTTP 503'),
    (requests.exceptions.ConnectTimeout(), 0, 'ConnectTimeout')])
def test_only_a_page_that_is_gone_fails(tmp_path, answers, capsys, answer, code, said):
    answers['https://b.example/x'] = answer
    exit_code, lines = _run(tmp_path, capsys)
    assert exit_code == code
    assert said in lines[1]


def test_no_git_is_not_a_passed_check(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(docs_external_links_console, 'list_documentation_files', lambda root: None)
    assert _run(tmp_path, capsys)[0] == 1
