"""
Directory routes (#554) — the wiring from the router to the config directory.

What a row SAYS is pinned in `tests/framework/config_directory/`; here only what the routes do
with it: the list passes `refresh` through, the detail answers a known configuration, and an
unknown one is `config_file_not_found` from the error catalog rather than a bare 404. What a grant on
one configuration reaches is pinned in `test_api_auth.py`.
"""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from python.api.api_app import create_app
from python.framework.types.api.directory_types import (
    ConfigConflict,
    DirectoryDetailResponse,
    DirectoryListResponse,
    DirectoryRow,
)
from python.framework.types.config_directory_types import (
    ConfigConflictId,
    ConfigKind,
    ConfigOrigin,
    ConfigReadStatus,
)
from python.framework.types.config_types.config_variant_types import VariantKind

_NAME = 'configs/scenario_sets/my_set.json'
_ROW = DirectoryRow(kind=ConfigKind.SCENARIO_SET, configuration_name=_NAME,
                    config_origin=ConfigOrigin.CONFIGS,
                    modified_at=datetime(2026, 11, 1, 8, tzinfo=timezone.utc),
                    read_status=ConfigReadStatus.READABLE, scenarios_declared=3, scenarios_enabled=2,
                    run_count=0)


@pytest.fixture
def directory():
    """A directory double the router is pointed at, and the client that calls it."""
    double = MagicMock()
    with patch('python.api.endpoints.directory_router._directory', return_value=double):
        yield double, TestClient(create_app())


class TestDirectory:

    def test_the_list_serves_every_row_and_declares_its_key(self, directory):
        double, client = directory
        double.list_configs.return_value = DirectoryListResponse(rows=[_ROW], count=1)

        response = client.get('/api/v1/directory')

        assert response.status_code == 200
        body = response.json()
        assert body['key'] == ['configuration_name'] and body['count'] == 1
        assert body['rows'][0]['run_count'] == 0, 'a file that never ran is a row, not an absence'
        double.list_configs.assert_called_once_with(refresh=False)

    def test_a_row_serves_its_conflicts_and_what_it_derives_from(self, directory):
        double, client = directory
        variant = _ROW.model_copy(update={
            'configuration_name': 'configs/scenario_sets/my_variant.json',
            'variant_kind': VariantKind.STRESS_VARIANT, 'base_configuration_name': _NAME,
            'config_conflicts': [ConfigConflict(conflict_id=ConfigConflictId.BASE_REFUSED,
                                                message='its base is refused')]})
        double.list_configs.return_value = DirectoryListResponse(rows=[_ROW, variant], count=2)

        plain, derived = client.get('/api/v1/directory').json()['rows']

        assert (plain['config_conflicts'], plain['variant_kind'],
                plain['base_configuration_name']) == ([], None, None)
        assert (derived['kind'], derived['variant_kind']) == ('scenario_set', 'stress_variant')
        assert derived['base_configuration_name'] == _NAME
        assert derived['config_conflicts'] == [
            {'conflict_id': 'base_refused', 'message': 'its base is refused'}]

    def test_refresh_walks_now(self, directory):
        double, client = directory
        double.list_configs.return_value = DirectoryListResponse(rows=[], count=0)

        client.get('/api/v1/directory', params={'refresh': 'true'})

        double.list_configs.assert_called_once_with(refresh=True)

    def test_the_detail_of_a_known_file(self, directory):
        double, client = directory
        double.detail.return_value = DirectoryDetailResponse(row=_ROW, runs=['r2', 'r1'])

        response = client.get('/api/v1/directory/entry', params={'configuration_name': _NAME})

        assert response.status_code == 200
        assert response.json()['runs'] == ['r2', 'r1']
        double.detail.assert_called_once_with(_NAME)

    def test_an_unknown_file_names_its_cause(self, directory):
        double, client = directory
        double.detail.return_value = None

        response = client.get('/api/v1/directory/entry',
                              params={'configuration_name': 'configs/nope.json'})

        assert response.status_code == 404
        assert response.json()['error'] == 'config_file_not_found'
        assert "'configs/nope.json'" in response.json()['detail']

    def test_a_request_naming_nothing_is_refused(self, directory):
        double, client = directory

        assert client.get('/api/v1/directory/entry').status_code == 422
        double.detail.assert_not_called()
