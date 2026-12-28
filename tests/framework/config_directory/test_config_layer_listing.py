"""
The listing on request (#674): every value of a configuration file the directory lists, with the
layer that set it, without a run. The values are the rendered document's, by its paths — what a run
of the file would freeze in its layer document — and the listing writes nothing a run writes.

Each test copies a shipped scenario set and profile into its own tree under tmp and points the
directory at it, so the operator's files are neither read nor touched.
"""

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from python.cli.config_directory_cli import ConfigDirectoryCli
from python.configuration.app_config_manager import AppConfigManager
from python.configuration.data_home import DATA_HOME_ENV
from python.framework.config_directory.config_directory import (
    ConfigDirectory,
    clear_config_directory_memo,
)
from python.framework.config_directory.config_layer_listing import config_layer_listing
from python.framework.reporting.console.config_layer_display import config_layer_listing_lines
from python.framework.types.config_types.config_layer_types import ConfigLayer
from python.framework.types.config_types.robustness_config_types import RobustnessConfig
from python.scenario.rendered_scenario_set_builder import (
    render_scenario_set,
    render_scenario_set_layers,
)
from python.scenario.scenario_config_loader import ScenarioConfigLoader

_ROOT = Path(__file__).resolve().parents[3]
_SET = 'backtesting_validation_test.json'
_TWO_SCENARIOS = 'BTCUSD_sandbox.json'
_PROFILE = 'mock_session_test.json'


class _Roots:
    """The getters the directory reads, answered from one tmp tree."""

    def __init__(self, root: Path):
        self._root = root

    def get_user_scenario_sets_path(self) -> str:
        return str(self._root / 'user_configs' / 'scenario_sets')

    def get_user_autotrader_profiles_path(self) -> str:
        return str(self._root / 'user_configs' / 'autotrader_profiles')

    def get_user_algo_dirs(self) -> list:
        return [str(self._root / 'user_algos')]

    def get_scenario_sets_path(self) -> str:
        return str(self._root / 'configs' / 'scenario_sets')

    def get_autotrader_profiles_path(self) -> str:
        return str(self._root / 'configs' / 'autotrader_profiles')

    def get_config_directory_path(self) -> str:
        return str(self._root / 'cache')

    def get_file_logging_config_object(self):
        return SimpleNamespace(run_index=self._root / 'runs' / 'runs_index.parquet')

    def get_run_ledger_path(self) -> str:
        return str(self._root / 'runs' / 'ledger')


@pytest.fixture
def directory(tmp_path, monkeypatch):
    """A directory over a tmp tree holding copies of two shipped sets and a shipped profile."""
    monkeypatch.setenv(DATA_HOME_ENV, str(tmp_path))
    clear_config_directory_memo()
    sets = tmp_path / 'configs' / 'scenario_sets'
    profiles = tmp_path / 'configs' / 'autotrader_profiles'
    sets.mkdir(parents=True)
    profiles.mkdir(parents=True)
    for name in (_SET, _TWO_SCENARIOS):
        shutil.copy(next((_ROOT / 'configs' / 'scenario_sets').rglob(name)), sets / name)
    shutil.copy(next((_ROOT / 'configs' / 'autotrader_profiles').rglob(_PROFILE)), profiles / _PROFILE)
    yield ConfigDirectory(_Roots(tmp_path))
    clear_config_directory_memo()


class TestEveryValueWithItsLayer:

    def test_a_set_lists_every_value_with_its_layer_and_what_a_step_replaced(self, directory):
        listing = config_layer_listing(directory, _SET)
        by_path = {row.path: row for row in listing.rows}
        scenario = ('scenarios', listing.scenario_names[0])

        workers = by_path[scenario + ('execution_config', 'parallel_workers')]
        assert workers.layer is ConfigLayer.SCENARIO_SET_GLOBAL
        assert workers.replaced is not None and workers.replaced.layer is ConfigLayer.APP_CONFIG
        assert any(row.layer is ConfigLayer.CODE_DEFAULT for row in listing.rows)
        assert ('backtesting', 'history', 'bar_max_history') in by_path

    def test_every_value_the_run_would_record_has_its_line(self, directory):
        # The rows are the layer map a run of the file freezes (#674-E), one per value
        path = directory.path_of(f'configs/scenario_sets/{_SET}')
        loaded = ScenarioConfigLoader().load_config(str(path))
        document = render_scenario_set(loaded.scenarios, loaded.run_purpose, loaded.features_beyond_venue,
                                       loaded.robustness or RobustnessConfig(), AppConfigManager(),
                                       variant=loaded.variant)
        layers = render_scenario_set_layers(loaded.scenarios, document, loaded.declaration_layers)

        listing = config_layer_listing(directory, _SET)

        assert [row.path for row in listing.rows] == list(layers)
        assert all(row.layer is layers[row.path] for row in listing.rows)

    def test_a_value_repeating_the_layer_below_reads_as_a_repeat(self, directory):
        listing = config_layer_listing(directory, _SET)
        repeats = [row for row in listing.rows if row.replaced is not None and row.value == row.replaced.value]

        assert repeats
        assert any('repeats app_config.json as shipped' in line for line in config_layer_listing_lines(listing))

    def test_a_scenario_narrows_the_set_and_keeps_its_own_values(self, directory):
        full = config_layer_listing(directory, _TWO_SCENARIOS)
        one = config_layer_listing(directory, _TWO_SCENARIOS, scenario=full.scenario_names[0])

        assert one.scenario_names == full.scenario_names[:1]
        assert {row.path[1] for row in one.rows if row.path[0] == 'scenarios'} == {full.scenario_names[0]}
        assert [row for row in full.rows if row.path[0] != 'scenarios'] == \
            [row for row in one.rows if row.path[0] != 'scenarios']

    def test_a_profile_lists_its_blocks_strategy_and_broker_entry(self, directory):
        listing = config_layer_listing(directory, _PROFILE)
        display = next(row for row in listing.rows if row.path == ('blocks', 'display', 'enabled'))

        assert listing.scenario_names == []
        assert {row.path[0] for row in listing.rows} == {'blocks', 'strategy_config', 'market_entry'}
        assert display.layer is ConfigLayer.PROFILE and display.replaced.layer is ConfigLayer.APP_CONFIG

    def test_nothing_a_run_writes_is_written(self, directory):
        run_logs = AppConfigManager().get_file_logging_config_object().run_logs
        roots = [Path(AppConfigManager().get_run_configs_path()), Path(run_logs.simulation), Path(run_logs.autotrader)]
        before = [sorted(root.rglob('*')) if root.exists() else [] for root in roots]

        config_layer_listing(directory, _SET)
        config_layer_listing(directory, _PROFILE)

        assert [sorted(root.rglob('*')) if root.exists() else [] for root in roots] == before


class TestTheListingReads:

    def test_what_every_scenario_shares_stands_once(self, directory):
        lines = config_layer_listing_lines(config_layer_listing(directory, _TWO_SCENARIOS))

        assert any('every scenario of the set (2)' in line for line in lines)
        assert sum(line.lstrip().startswith('execution_config.tick_processing_budget_ms ')
                   for line in lines) == 1

    def test_an_override_and_a_code_default_read_as_such(self, directory):
        lines = config_layer_listing_lines(config_layer_listing(directory, _PROFILE))

        assert any('display.enabled' in line and 'overrides app_config.json as shipped (true)' in line
                   for line in lines)
        assert any('← code default — set in no file' in line for line in lines)


class TestTheCommand:

    def test_a_listed_file_prints_and_exits_0(self, directory, capsys, monkeypatch):
        monkeypatch.setattr('python.cli.config_directory_cli.ConfigDirectory', lambda: directory)

        assert ConfigDirectoryCli().cmd_layers(_PROFILE) == 0
        assert f'🧾 configs/autotrader_profiles/{_PROFILE}' in capsys.readouterr().out

    def test_a_file_the_directory_cannot_read_exits_1_with_its_reason(self, directory, capsys, monkeypatch,
                                                                      tmp_path):
        (tmp_path / 'configs' / 'scenario_sets' / 'broken.json').write_text('{"scenario_set_name": ', encoding='utf-8')
        clear_config_directory_memo()
        monkeypatch.setattr('python.cli.config_directory_cli.ConfigDirectory', lambda: directory)

        assert ConfigDirectoryCli().cmd_layers('broken.json') == 1
        assert "'configs/scenario_sets/broken.json' cannot be read" in capsys.readouterr().out

    def test_a_defect_is_not_turned_into_a_refusal(self, directory, monkeypatch):
        # Only the listing's and the loader's refusals (ValueErrors) end as exit 1; a fault in the
        # code propagates so it shows where it broke
        def broken(*args, **kwargs):
            raise KeyError('scenarios')
        monkeypatch.setattr('python.cli.config_directory_cli.ConfigDirectory', lambda: directory)
        monkeypatch.setattr('python.cli.config_directory_cli.config_layer_listing', broken)

        with pytest.raises(KeyError):
            ConfigDirectoryCli().cmd_layers(_PROFILE)

    @pytest.mark.parametrize('file, scenario, message', [
        ('nope.json', None, "No configuration file 'nope.json'"),
        (_PROFILE, 'x', 'only a scenario set has scenarios'),
        (_SET, 'no_such_scenario', "holds no scenario 'no_such_scenario'"),
    ])
    def test_an_unknown_file_or_scenario_exits_1_saying_so(self, directory, capsys, monkeypatch, file, scenario,
                                                            message):
        monkeypatch.setattr('python.cli.config_directory_cli.ConfigDirectory', lambda: directory)

        assert ConfigDirectoryCli().cmd_layers(file, scenario=scenario) == 1
        assert message in capsys.readouterr().out
