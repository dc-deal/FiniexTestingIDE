"""
What a run ran with, served with the layer that set each value (#674): the two documents its header
names, one path reaching a value and its layer; the refusals; and no path of the machine in it or in
the configuration the run was given.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Tuple
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from python.api.api_app import create_app
from python.configuration.app_config_manager import AppConfigManager
from python.framework.constants.run_layout_constants import (
    RUN_HEADER_ARTIFACT,
    RUN_TYPE_AUTOTRADER,
    RUN_TYPE_SIMULATION,
)
from python.framework.reporting.io.run_header_io import write_run_header
from python.framework.reporting.store.report_store import ReportStore
from python.framework.reporting.store.run_index import RunIndex
from python.framework.store.rendered_config_layers_freeze import layers_document
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.api.report_types import RunHeader, RunReporting
from python.framework.types.config_types.config_layer_types import ConfigLayer
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.run_origin_types import CodeIdentity, RepositoryState
from python.scenario.scenario_config_loader import ScenarioConfigLoader
from python.scenario.scenario_set import ScenarioSet

_ROOT = Path(__file__).resolve().parents[3]
_RUN = '20261229_120000_aaaaaaaa'
_BASE_SET = 'backtesting/config_variant_base_test.json'
_MACHINE = '/srv/releases/v1'
_LAYERS = {('strategy_config', 'decision_logic_type'): ConfigLayer.PROFILE,
           ('blocks', 'watch'): ConfigLayer.PROFILE,
           ('blocks', 'folder'): ConfigLayer.APP_CONFIG_WORKSPACE}


def _store() -> RunConfigStore:
    """The run-config store the test session isolates. Returns: it."""
    return RunConfigStore(Path(AppConfigManager().get_run_configs_path()))


def _rendered(marker: str) -> Dict[str, Any]:
    """
    A small rendered profile that holds paths in every form one can be written in.

    Args:
        marker: A text that makes the document, and so its id, this test's own

    Returns:
        The document
    """
    return {
        'kind': 'autotrader_rendered',
        'strategy_config': {'decision_logic_type': f'{_MACHINE}/user_algos/my_bot/my_logic.py',
                            'workers': {'fast': 'CORE/rsi', 'own': '/elsewhere/entirely/my_worker.py'}},
        'blocks': {'watch': ['state=/var/lib/my_bot/state', 'data/runtime'], 'folder': '/tmp/some/state',
                   'address': 'https://api.example.com/0/public', 'marker': marker, 'limit': 0.33,
                   'nothing': None},
    }


def _url(route: str, run_id: str = _RUN) -> str:
    """
    A route of one run.

    Args:
        route: Its last part
        run_id: The run

    Returns:
        The path
    """
    return f'/api/v1/reports/runs/{run_id}/{route}'


class _PlantedRun:
    """One indexed run whose header names what a test hands it."""

    def __init__(self, tmp_path: Path):
        self._tmp_path = tmp_path
        self.directory = tmp_path / 'logs' / 'my_run' / _RUN

    def plant(self, rendered_config_id: str = '', layers_id: Optional[str] = None,
              run_type: str = RUN_TYPE_AUTOTRADER, config_id: str = '',
              identity: bool = True) -> None:
        """
        Write and index the run's header.

        Args:
            rendered_config_id: The rendered document it names
            layers_id: The layers document it names
            run_type: Its pipeline
            config_id: The configuration it was given
            identity: Whether it recorded the repositories its code lay in
        """
        header = RunHeader(
            run_id=_RUN, start_time=datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc),
            run_type=run_type, run_name='my_run', config_snapshot='my_profile.json', config_id=config_id,
            rendered_config_id=rendered_config_id, rendered_config_layers_id=layers_id,
            code_identity=CodeIdentity(framework=RepositoryState(root=_MACHINE)) if identity else None)
        write_run_header(header, self.directory)
        RunIndex(self._tmp_path / 'index.parquet').register_run(header, self.directory)


@pytest.fixture
def run(tmp_path: Path) -> _PlantedRun:
    """A run to plant. Returns: it."""
    return _PlantedRun(tmp_path)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """The API, reading the tmp tree's index and the session's isolated run-config store."""
    with patch('python.api.endpoints.reports_router.ReportStore',
               lambda: ReportStore(tmp_path / 'index.parquet')):
        yield TestClient(create_app())


def _freeze(document: Dict[str, Any], kind: RunConfigKind) -> str:
    """
    Freeze one document. Args: document: It; kind: What it is. Returns: its id.
    """
    return _store().register_document(document, kind).config_id


def _register_profile(directory: Path, marker: str) -> str:
    """
    Register a profile file the way a session's start does.

    Args:
        directory: Where to write the file
        marker: What makes its content this test's own

    Returns:
        Its content id
    """
    source = directory / 'my_profile.json'
    source.write_text(json.dumps(_rendered(marker)), encoding='utf-8')
    return _store().register(source, RunConfigKind.AUTOTRADER_PROFILE).config_id


def _leaves(node: Any, path: Tuple[str, ...] = ()) -> Iterator[Tuple[Tuple[str, ...], Any]]:
    """
    Every leaf of a tree with its path. Args: node: It; path: Its own. Returns: the pairs.
    """
    if isinstance(node, dict) and node:
        for key, value in node.items():
            yield from _leaves(value, path + (key,))
    else:
        yield path, node


def _served(source: str) -> Dict[str, Any]:
    """
    Start a backtest of a file far enough to record it, and read what the API answers for it.

    Args:
        source: The scenario set or stress variant

    Returns:
        The answer's body
    """
    scenario_set = ScenarioSet(ScenarioConfigLoader().load_config(source), AppConfigManager(),
                               reporting=RunReporting.NONE)
    try:
        response = TestClient(create_app()).get(_url('rendered-config', scenario_set.run_id))
    finally:
        scenario_set.close_loggers()
    assert response.status_code == 200, response.text
    return response.json()


class TestOnePathReachesAValueAndItsLayer:

    def test_every_value_of_a_backtest_has_a_layer(self):
        body = _served(_BASE_SET)

        layers = dict(_leaves(body['rendered_config_layers']))
        assert set(layers.values()) <= {layer.value for layer in ConfigLayer}
        values = [path for path, _ in _leaves(body['rendered_config'])]
        for path in values:
            assert (path == ('kind',)
                    or any(path[:depth] in layers for depth in range(1, len(path) + 1))), path
        for path in layers:
            assert any(value[:len(path)] == path for value in values), path

    def test_an_atomic_value_has_one_layer_for_all_below_it(self):
        body = _served(_BASE_SET)

        name, scenario = next(iter(body['rendered_config']['scenarios'].items()))
        assert isinstance(scenario['trade_simulator_config']['balances'], dict)
        assert isinstance(body['rendered_config_layers']['scenarios'][name]
                          ['trade_simulator_config']['balances'], str)

    def test_a_stress_variant_marks_what_it_set(self, tmp_path):
        variant = tmp_path / 'my_stress_variant.json'
        variant.write_text(json.dumps({
            'base_scenario_set': str(_ROOT / 'configs' / 'scenario_sets' / _BASE_SET),
            'variant_kind': 'stress_variant',
            'stress_test_config': {'reject_open_order': {'enabled': True, 'probability': 0.33}}}),
            encoding='utf-8')

        body = _served(str(variant))

        assert 'variant' in body['rendered_config'] and 'variant' not in body['rendered_config_layers']
        set_by_variant = {path for path, layer in _leaves(body['rendered_config_layers'])
                          if layer == 'variant'}
        assert set_by_variant == {
            ('scenarios', name, 'stress_test_config', 'reject_open_order', key)
            for name in body['rendered_config']['scenarios'] for key in ('enabled', 'probability')}


class TestNoPathOfTheMachineIsServed:

    def test_a_path_is_relative_to_its_repository_or_a_name(self, client, run):
        rendered = _rendered('paths')
        rendered_id = _freeze(rendered, RunConfigKind.AUTOTRADER_RENDERED)
        run.plant(rendered_id, _freeze(layers_document(_LAYERS, rendered_id),
                                       RunConfigKind.RENDERED_CONFIG_LAYERS))

        body = client.get(_url('rendered-config')).json()

        assert body['rendered_config_id'] == rendered_id
        assert body['rendered_config'] == {
            'kind': 'autotrader_rendered',
            'strategy_config': {'decision_logic_type': 'user_algos/my_bot/my_logic.py',
                                'workers': {'fast': 'CORE/rsi', 'own': 'my_worker.py'}},
            'blocks': {'watch': ['state=state', 'data/runtime'], 'folder': 'state',
                       'address': 'https://api.example.com/0/public', 'marker': 'paths', 'limit': 0.33,
                       'nothing': None}}
        assert body['rendered_config_layers']['blocks'] == {
            'watch': 'profile', 'folder': 'app_config_workspace'}
        assert _store().read_frozen(rendered_id, RunConfigKind.AUTOTRADER_RENDERED) == rendered

    def test_a_run_that_recorded_no_repository_serves_names(self, client, run):
        run.plant(_freeze(_rendered('no identity'), RunConfigKind.AUTOTRADER_RENDERED), identity=False)

        body = client.get(_url('rendered-config')).json()

        assert body['rendered_config']['strategy_config']['decision_logic_type'] == 'my_logic.py'

    def test_the_configuration_the_run_was_given_holds_none_either(self, client, run, tmp_path):
        given = _register_profile(tmp_path, 'given')
        run.plant(config_id=given)

        body = client.get(_url('config')).json()

        assert body['config_id'] == given
        assert body['config']['strategy_config']['decision_logic_type'] == 'user_algos/my_bot/my_logic.py'
        assert body['config']['blocks']['folder'] == 'state'

    @pytest.mark.parametrize('damage', ['missing', 'another model', 'not text'])
    def test_the_configuration_is_served_without_its_header(self, client, run, damage, tmp_path):
        run.plant(config_id=_register_profile(tmp_path, 'header gone'))
        header_file = run.directory / RUN_HEADER_ARTIFACT
        if damage == 'missing':
            header_file.unlink()
        elif damage == 'another model':
            header_file.write_text('{"run_id": "x"}', encoding='utf-8')
        else:
            header_file.write_bytes(b'\xff\xfe{}')

        response = client.get(_url('config'))

        assert response.status_code == 200
        assert response.json()['config']['strategy_config']['decision_logic_type'] == 'my_logic.py'


class TestARunWithoutLayersStillServesItsValues:

    def test_a_run_that_recorded_none(self, client, run):
        run.plant(_freeze(_rendered('no layers'), RunConfigKind.AUTOTRADER_RENDERED))

        body = client.get(_url('rendered-config')).json()

        assert body['rendered_config']['blocks']['limit'] == 0.33
        assert body['rendered_config_layers_id'] is None and body['rendered_config_layers'] is None

    def test_a_layers_document_the_store_does_not_hold(self, client, run):
        run.plant(_freeze(_rendered('layers gone'), RunConfigKind.AUTOTRADER_RENDERED), 'f' * 64)

        body = client.get(_url('rendered-config')).json()

        assert body['rendered_config_layers_id'] == 'f' * 64 and body['rendered_config_layers'] is None

    def test_layers_that_describe_another_configuration(self, client, run):
        other = _freeze(layers_document(_LAYERS, 'e' * 64), RunConfigKind.RENDERED_CONFIG_LAYERS)
        run.plant(_freeze(_rendered('other layers'), RunConfigKind.AUTOTRADER_RENDERED), other)

        body = client.get(_url('rendered-config')).json()

        assert body['rendered_config_layers_id'] == other and body['rendered_config_layers'] is None


class TestARefusalNamesItsCause:

    def test_an_unknown_run(self, client, run):
        run.plant()
        response = client.get(_url('rendered-config', '20261229_120000_bbbbbbbb'))
        assert (response.status_code, response.json()['error']) == (404, 'run_not_found')

    def test_a_missing_header_file(self, client, run):
        run.plant('a' * 64)
        (run.directory / RUN_HEADER_ARTIFACT).unlink()
        response = client.get(_url('rendered-config'))
        assert (response.status_code, response.json()['error']) == (404, 'run_header_missing')

    @pytest.mark.parametrize('rendered_config_id', ['', 'd' * 64])
    def test_no_document_on_record(self, client, run, rendered_config_id):
        run.plant(rendered_config_id)
        response = client.get(_url('rendered-config'))
        assert (response.status_code, response.json()['error']) == (404, 'rendered_config_missing')

    @pytest.mark.parametrize('content', [b'{"run_id": "x"}', b'\xff\xfe{}'])
    def test_a_header_that_cannot_be_read(self, client, run, content):
        run.plant('a' * 64)
        (run.directory / RUN_HEADER_ARTIFACT).write_bytes(content)
        response = client.get(_url('rendered-config'))
        assert (response.status_code, response.json()['error']) == (409, 'artifact_unreadable')

    def test_a_document_of_another_kind(self, client, run):
        run.plant(_freeze(_rendered('a profile, not a set'), RunConfigKind.AUTOTRADER_RENDERED),
                  run_type=RUN_TYPE_SIMULATION)
        response = client.get(_url('rendered-config'))
        assert (response.status_code, response.json()['error']) == (409, 'artifact_unreadable')
        assert 'another kind' in response.json()['detail']

    @pytest.mark.parametrize('content', ['{"kind": "/home/someone', '[]', 'null',
                                         '{"kind": "/home/someone"}'])
    @pytest.mark.parametrize('damaged', ['rendered', 'layers', 'given'])
    def test_a_damaged_document_is_refused_and_not_quoted(self, client, run, damaged, content, tmp_path):
        rendered_id = _freeze(_rendered(f'damaged {damaged}'), RunConfigKind.AUTOTRADER_RENDERED)
        layers_id = _freeze(layers_document(_LAYERS, rendered_id), RunConfigKind.RENDERED_CONFIG_LAYERS)
        given_id = _register_profile(tmp_path, 'damaged')
        run.plant(rendered_id, layers_id, config_id=given_id)
        path = _store().frozen_path_of(
            {'rendered': rendered_id, 'layers': layers_id, 'given': given_id}[damaged])
        kept = path.read_text(encoding='utf-8')
        path.write_text(content, encoding='utf-8')
        try:
            response = client.get(_url('config' if damaged == 'given' else 'rendered-config'))
        finally:
            path.write_text(kept, encoding='utf-8')
        assert (response.status_code, response.json()['error']) == (409, 'artifact_unreadable')
        assert '/home/someone' not in response.text and str(path.parent) not in response.text


class TestTheDocumentNamesEveryLayer:

    def test_the_table_and_the_enum_are_one_set(self):
        text = (_ROOT / 'docs' / 'consumer' / 'rendered-config.md').read_text(encoding='utf-8')
        section = text.split('\n## The layers\n')[1].split('\n## ')[0]
        rows = [line.split('|')[1].strip().strip('`') for line in section.splitlines()
                if line.startswith('| `')]
        assert rows == [layer.value for layer in ConfigLayer]
