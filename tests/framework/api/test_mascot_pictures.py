"""
FiniexTestingIDE - Mascot Picture Tests

The server carries a few pictures of the Finiex mascot set — the wordmark, the F signet, the
mascot Pip's profile picture — copied unchanged into `docs/assets/mascot/` with their entries from
the set's index. It serves them on two open routes, and an account names one as its profile
picture, which `/caller` returns.

What these tests pin: every copy is unchanged (its hash is the set's), the folder and its index
name the same files both ways, the routes serve exactly those bytes with the hash as the ETag, an
unknown id answers its own cause, and the account loader refuses a picture the server does not
carry — at boot, not as an empty circle in a client.
"""

import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from python.api.api_app import create_app
from python.configuration.api_auth.api_account_manager import ApiAccountManager
from python.framework.exceptions.api_errors import ApiConfigurationError
from python.framework.types.config_types.api_auth_config_types import ApiAccount
from python.framework.utils.mascot_picture_catalog import (
    MASCOT_INDEX_FILE,
    MASCOT_ROOT,
    find_mascot_picture,
    load_mascot_index,
    mascot_picture_path,
)

_WORKSPACE = 'user_configs/credentials'
_ACCOUNTS = 'inbound/accounts.json'
_PICTURE = 'brand.signet-round'
_PICTURE_SUFFIXES = ('.png', '.svg', '.webp', '.jpg')


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A throwaway tree as the working directory, with config isolation off."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('FINIEX_CONFIG_ISOLATION', '0')
    return tmp_path


@pytest.fixture(scope='module')
def client():
    """One app for the route tests; gating stays as the test configuration has it."""
    return TestClient(create_app())


def _write_accounts(root: Path, accounts: dict) -> None:
    """
    Write the workspace accounts file into a throwaway tree.

    Args:
        root: The tree's root, used as the working directory
        accounts: Account id → entry
    """
    path = root / _WORKSPACE / _ACCOUNTS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'accounts': accounts}))


class TestTheMascotFolder:
    """The copies and their index agree, and every copy is the set's file unchanged."""

    def test_every_listed_picture_is_its_sets_file_unchanged(self):
        pictures = load_mascot_index().pictures
        assert pictures
        for picture in pictures:
            data = mascot_picture_path(picture).read_bytes()
            assert hashlib.sha256(data).hexdigest() == picture.sha256, picture.picture_id
            assert len(data) == picture.bytes, picture.picture_id

    def test_every_picture_in_the_folder_is_listed(self):
        index = load_mascot_index()
        listed = {picture.file for picture in index.pictures} | {mark.file for mark in index.traced}
        on_disk = {path.relative_to(MASCOT_ROOT).as_posix()
                   for path in MASCOT_ROOT.rglob('*') if path.suffix in _PICTURE_SUFFIXES}
        assert on_disk == listed

    def test_every_traced_mark_is_held_to_its_hash_and_names_its_source(self):
        index = load_mascot_index()
        assert index.traced
        for mark in index.traced:
            data = (MASCOT_ROOT / mark.file).read_bytes()
            assert hashlib.sha256(data).hexdigest() == mark.sha256, mark.file
            assert len(data) == mark.bytes, mark.file
            assert find_mascot_picture(mark.traced_from) is not None, mark.file
            assert b'All rights reserved' in data, mark.file

    def test_every_id_is_given_once(self):
        ids = [picture.picture_id for picture in load_mascot_index().pictures]
        assert len(ids) == len(set(ids))

    def test_the_rights_travel_with_the_pictures(self):
        index = load_mascot_index()
        assert 'All rights reserved' in index.rights.notice
        assert (MASCOT_ROOT / index.rights.terms).is_file()

    def test_the_index_keeps_the_sets_key(self):
        raw = json.loads((MASCOT_ROOT / MASCOT_INDEX_FILE).read_text(encoding='utf-8'))
        assert all('id' in entry for entry in raw['pictures'])
        assert find_mascot_picture(_PICTURE) is not None
        assert find_mascot_picture('brand.unknown') is None


class TestThePictureRoutes:

    def test_the_list_names_every_picture_and_its_key(self, client):
        body = client.get('/api/v1/pictures').json()
        assert body['key'] == ['picture_id']
        assert [row['picture_id'] for row in body['pictures']] == [
            picture.picture_id for picture in load_mascot_index().pictures]
        assert body['rights_notice'] == load_mascot_index().rights.notice

    def test_the_file_route_serves_the_bytes_with_the_hash_as_its_tag(self, client):
        picture = find_mascot_picture(_PICTURE)
        response = client.get('/api/v1/pictures/file', params={'picture_id': _PICTURE})
        assert response.status_code == 200
        assert response.headers['content-type'] == 'image/png'
        assert response.headers['etag'] == f'"{picture.sha256}"'
        assert response.content == mascot_picture_path(picture).read_bytes()

    def test_an_unchanged_picture_answers_not_modified(self, client):
        picture = find_mascot_picture(_PICTURE)
        response = client.get('/api/v1/pictures/file', params={'picture_id': _PICTURE},
                              headers={'If-None-Match': f'"{picture.sha256}"'})
        assert response.status_code == 304
        assert response.content == b''

    def test_an_unknown_picture_names_its_cause(self, client):
        response = client.get('/api/v1/pictures/file', params={'picture_id': 'brand.unknown'})
        assert response.status_code == 404
        assert response.json()['error'] == 'picture_not_found'

    def test_both_routes_name_their_document(self, client):
        for response in (client.get('/api/v1/pictures'),
                         client.get('/api/v1/pictures/file', params={'picture_id': _PICTURE})):
            assert '</api/v1/docs/server>; rel="describedby"' in response.headers['link']


class TestTheProfilePicture:

    def test_an_account_without_a_picture_names_none(self):
        assert ApiAccount(account_id='x', kind='person', display_name='X').profile_picture is None

    def test_an_account_naming_a_carried_picture_loads(self, workspace):
        _write_accounts(workspace, {'analyst': {'kind': 'person', 'display_name': 'Analyst',
                                                'profile_picture': _PICTURE}})
        assert ApiAccountManager().load_accounts()['analyst'].profile_picture == _PICTURE

    def test_a_picture_the_server_does_not_carry_is_refused_at_load(self, workspace):
        _write_accounts(workspace, {'analyst': {'kind': 'person', 'display_name': 'Analyst',
                                                'profile_picture': 'brand.unknown'}})
        with pytest.raises(ApiConfigurationError, match="'brand.unknown'") as refused:
            ApiAccountManager().load_accounts()
        assert _PICTURE in str(refused.value)

    def test_the_account_block_carries_the_picture(self, workspace):
        block = ApiAccountManager().render_account('analyst', 'person', 'Analyst', '', _PICTURE)
        document = json.loads(block[block.index('{'):block.rindex('}') + 1])
        assert document['accounts']['analyst']['profile_picture'] == _PICTURE

    def test_the_account_block_leaves_out_a_picture_not_named(self, workspace):
        block = ApiAccountManager().render_account('analyst', 'person', 'Analyst', '')
        assert 'profile_picture' not in block

    def test_the_account_block_refuses_an_unknown_picture(self, workspace):
        with pytest.raises(ApiConfigurationError, match='does not carry'):
            ApiAccountManager().render_account('analyst', 'person', 'Analyst', '', 'brand.x')
