"""
Workspace Twin Reader — a Shipped File and the Operator's Copy, Read in One Place (#674)

A configuration file the application ships may have a twin of the same name in the operator's
workspace. The reader reads both, leaves the twin out while the configuration is isolated, refuses
broken JSON with the file's path, and lays the twin over the shipped file. These tests hold each of
those, and the two loaders that hand both files on unmerged.
"""

import json
from pathlib import Path
from typing import Any, Dict

import pytest

from python.configuration.config_file_loader import ConfigFileLoader
from python.configuration.market_config_loader import MarketConfigFileLoader
from python.configuration.workspace_twin_reader import read_with_workspace_twin
from python.framework.exceptions.config_file_errors import ConfigFileReadError
from python.framework.types.config_types.config_layer_types import ConfigLayer, MergeByKey

_ISOLATION = 'python.configuration.workspace_twin_reader.is_config_isolation_active'
_APP_LAYERS = (ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE)


def _write(path: Path, content: Dict[str, Any]) -> Path:
    """
    Write one configuration file.

    Args:
        path: Where
        content: What it holds

    Returns:
        The path
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content), encoding='utf-8')
    return path


@pytest.fixture
def workspace_read(monkeypatch):
    """
    The twin is read: the test session's isolation is lifted for the reader alone.
    """
    monkeypatch.setattr(_ISOLATION, lambda: False)


class TestTheRead:

    def test_without_a_twin_the_shipped_file_stands_alone(self, tmp_path, workspace_read):
        shipped = _write(tmp_path / 'shipped' / 'x.json', {'a': 1, 'b': {'c': 2}})
        read = read_with_workspace_twin(shipped, layers=_APP_LAYERS, twin_path=tmp_path / 'none.json')
        assert (read.shipped, read.override, read.merged) == ({'a': 1, 'b': {'c': 2}}, {}, {'a': 1, 'b': {'c': 2}})
        assert read.twin_path is None
        assert read.layers == _APP_LAYERS

    def test_the_merge_is_a_copy_of_the_shipped_file(self, tmp_path, workspace_read):
        shipped = _write(tmp_path / 'x.json', {'b': {'c': 2}})
        read = read_with_workspace_twin(shipped, twin_path=tmp_path / 'none.json')
        read.merged['b']['c'] = 3
        assert read.shipped == {'b': {'c': 2}}

    def test_the_twin_is_laid_over_the_shipped_file(self, tmp_path, workspace_read):
        shipped = _write(tmp_path / 'shipped' / 'x.json', {'a': 1, 'b': {'c': 2, 'd': 3}})
        twin = _write(tmp_path / 'workspace' / 'x.json', {'b': {'c': 20}})
        read = read_with_workspace_twin(shipped, layers=_APP_LAYERS, twin_path=twin)
        assert read.merged == {'a': 1, 'b': {'c': 20, 'd': 3}}
        assert read.shipped == {'a': 1, 'b': {'c': 2, 'd': 3}}
        assert read.override == {'b': {'c': 20}}
        assert read.twin_path == twin

    def test_a_file_that_is_no_layer_merges_its_twin_the_same_way(self, tmp_path, workspace_read):
        shipped = _write(tmp_path / 'shipped' / 'x.json', {'a': 1, 'b': 2})
        twin = _write(tmp_path / 'workspace' / 'x.json', {'b': 20})
        read = read_with_workspace_twin(shipped, twin_path=twin)
        assert (read.merged, read.layers) == ({'a': 1, 'b': 20}, None)

    def test_the_twin_defaults_to_the_workspace_copy_of_the_same_name(self, tmp_path, monkeypatch,
                                                                     workspace_read):
        workspace = tmp_path / 'workspace'
        monkeypatch.setattr('python.configuration.workspace_twin_reader.workspace_path',
                            lambda name: workspace / name)
        shipped = _write(tmp_path / 'shipped' / 'x.json', {'a': 1})
        _write(workspace / 'x.json', {'a': 2})
        read = read_with_workspace_twin(shipped)
        assert (read.merged, read.twin_path) == ({'a': 2}, workspace / 'x.json')

    def test_lists_named_by_key_are_merged_element_by_element(self, tmp_path, workspace_read):
        shipped = _write(tmp_path / 'shipped' / 'm.json', {'brokers': [
            {'broker_type': 'one', 'fee': 1, 'spot': True}, {'broker_type': 'two', 'fee': 2}]})
        twin = _write(tmp_path / 'workspace' / 'm.json', {'brokers': [{'broker_type': 'one', 'fee': 10}]})
        read = read_with_workspace_twin(shipped, twin_path=twin, rules={('brokers',): MergeByKey('broker_type')})
        assert read.merged == {'brokers': [
            {'broker_type': 'one', 'fee': 10, 'spot': True}, {'broker_type': 'two', 'fee': 2}]}


class TestIsolation:

    def test_an_isolated_configuration_leaves_the_twin_out(self, tmp_path, monkeypatch):
        monkeypatch.setattr(_ISOLATION, lambda: True)
        shipped = _write(tmp_path / 'shipped' / 'x.json', {'a': 1})
        twin = _write(tmp_path / 'workspace' / 'x.json', {'a': 2})
        read = read_with_workspace_twin(shipped, layers=_APP_LAYERS, twin_path=twin)
        assert (read.merged, read.override, read.twin_path) == ({'a': 1}, {}, None)

    def test_a_loader_that_does_not_honour_isolation_reads_its_twin_anyway(self, tmp_path, monkeypatch):
        monkeypatch.setattr(_ISOLATION, lambda: True)
        shipped = _write(tmp_path / 'shipped' / 'x.json', {'a': 1})
        twin = _write(tmp_path / 'workspace' / 'x.json', {'a': 2})
        read = read_with_workspace_twin(shipped, twin_path=twin, honours_isolation=False)
        assert (read.merged, read.twin_path) == ({'a': 2}, twin)


class TestAMissingOrBrokenFile:

    def test_a_missing_shipped_file_reads_nothing_further(self, tmp_path, workspace_read):
        twin = _write(tmp_path / 'workspace' / 'x.json', {'a': 2})
        read = read_with_workspace_twin(tmp_path / 'shipped' / 'x.json', layers=_APP_LAYERS, twin_path=twin)
        assert (read.shipped, read.override, read.merged, read.twin_path) == (None, {}, {}, None)
        assert read.layers == _APP_LAYERS

    def test_a_missing_shipped_file_may_read_as_empty_under_its_twin(self, tmp_path, workspace_read):
        twin = _write(tmp_path / 'workspace' / 'x.json', {'a': 2})
        read = read_with_workspace_twin(tmp_path / 'shipped' / 'x.json', twin_path=twin,
                                        missing_shipped_reads_empty=True)
        assert (read.shipped, read.merged, read.twin_path) == (None, {'a': 2}, twin)

    @pytest.mark.parametrize('broken', ['shipped', 'twin'])
    def test_broken_json_is_refused_with_the_file_it_is_in(self, tmp_path, workspace_read, broken):
        shipped = _write(tmp_path / 'shipped' / 'x.json', {'a': 1})
        twin = _write(tmp_path / 'workspace' / 'x.json', {'a': 2})
        bad = shipped if broken == 'shipped' else twin
        bad.write_text('{"a": ', encoding='utf-8')
        with pytest.raises(ConfigFileReadError, match='Invalid JSON in') as raised:
            read_with_workspace_twin(shipped, twin_path=twin)
        assert str(bad) in str(raised.value)
        # A caller that catches ValueError around a configuration read still catches it
        assert isinstance(raised.value, ValueError)


class TestTheLoadersKeepTheLayersOfTheirRead:

    @pytest.mark.parametrize('loader, name, layers', [
        (ConfigFileLoader, 'config_file_loader', (ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE)),
        (MarketConfigFileLoader, 'market_config_loader',
         (ConfigLayer.MARKET_CONFIG, ConfigLayer.MARKET_CONFIG_WORKSPACE)),
    ])
    def test_get_value_layers_names_the_file_each_loaded_value_came_from(self, tmp_path, monkeypatch,
                                                                        workspace_read, loader, name, layers):
        workspace = tmp_path / 'workspace'
        monkeypatch.setattr(f'python.configuration.{name}.workspace_path', lambda file: workspace / file)
        shipped = _write(tmp_path / 'shipped.json', {'a': 1, 'b': 2})
        _write(workspace / loader._user_config_name, {'b': 20})
        monkeypatch.setattr(loader, '_config_path', str(shipped))
        monkeypatch.setattr(loader, '_config', None)
        monkeypatch.setattr(loader, '_value_layers', {})
        assert loader.get_value_layers() == {('a',): layers[0], ('b',): layers[1]}
        # The map and the configuration come from one read
        assert loader.get_config()[0] == {'a': 1, 'b': 20}

    @pytest.mark.parametrize('loader', [ConfigFileLoader, MarketConfigFileLoader])
    def test_get_value_layers_without_a_twin_names_the_shipped_file(self, tmp_path, monkeypatch, loader):
        monkeypatch.setattr(_ISOLATION, lambda: True)
        shipped = _write(tmp_path / 'shipped.json', {'a': 1})
        monkeypatch.setattr(loader, '_config_path', str(shipped))
        monkeypatch.setattr(loader, '_config', None)
        monkeypatch.setattr(loader, '_value_layers', {})
        assert set(loader.get_value_layers()) == {('a',)}

    @pytest.mark.parametrize('loader', [ConfigFileLoader, MarketConfigFileLoader])
    def test_get_value_layers_refuses_a_missing_shipped_file(self, tmp_path, monkeypatch, loader):
        monkeypatch.setattr(loader, '_config_path', str(tmp_path / 'missing.json'))
        monkeypatch.setattr(loader, '_config', None)
        monkeypatch.setattr(loader, '_value_layers', {})
        with pytest.raises(FileNotFoundError, match='missing.json'):
            loader.get_value_layers()
