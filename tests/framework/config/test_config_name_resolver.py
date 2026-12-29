"""
What a configuration file is called, and which file a name means (#674).

A name is the file's path below the data home or the project root. A caller may write less — a file
name, or its last folders with it — and gets the one file that fits; several are refused, because
taking the first would run a file the command did not name.
"""

import json
import os
from pathlib import Path

import pytest

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.config_name_resolver import configuration_name, find_configuration
from python.configuration.data_home import DATA_HOME_ENV
from python.configuration.optimization_config_loader import OptimizationConfigLoader
from python.framework.config_directory.config_directory_discovery import json_files_under
from python.framework.exceptions.config_name_errors import AmbiguousConfigNameError
from python.scenario.scenario_config_loader import ScenarioConfigLoader


def _write(path: Path) -> Path:
    """An empty JSON file with its folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{}', encoding='utf-8')
    return path


@pytest.fixture
def project(tmp_path, monkeypatch) -> Path:
    """A project root of its own as the working directory, without a data home."""
    root = tmp_path / 'project'
    root.mkdir()
    monkeypatch.delenv(DATA_HOME_ENV, raising=False)
    monkeypatch.chdir(root)
    return root


class TestTheNameOfAFile:

    @pytest.mark.parametrize('written', [
        'configs/scenario_sets/my_set.json',
        './configs/scenario_sets/my_set.json',
        'configs/sweeps/../scenario_sets/my_set.json',
    ])
    def test_every_way_to_write_a_path_gives_one_name(self, project, written):
        for path in (written, str(project / written)):
            assert configuration_name(path) == 'configs/scenario_sets/my_set.json'

    def test_two_files_of_one_file_name_have_two_names(self, project):
        assert configuration_name('configs/a/my_set.json') != configuration_name(
            'configs/b/my_set.json')

    def test_a_file_in_the_data_home_is_named_below_it(self, project, tmp_path, monkeypatch):
        monkeypatch.setenv(DATA_HOME_ENV, str(tmp_path))

        assert configuration_name(
            tmp_path / 'user_algos/my_algo/my_set.json') == 'user_algos/my_algo/my_set.json'

    def test_a_code_tree_inside_the_home_keeps_its_names_after_a_deploy(self, project, tmp_path,
                                                                        monkeypatch):
        """Named from the home, a shipped file's name would carry the folder of its release."""
        monkeypatch.setenv(DATA_HOME_ENV, str(tmp_path))

        assert configuration_name(project / 'configs/my_set.json') == 'configs/my_set.json'

    def test_a_linked_folder_keeps_the_name_it_has_in_the_project(self, project, tmp_path):
        _write(tmp_path / 'elsewhere/my_algo/my_set.json')
        (project / 'user_algos').mkdir()
        (project / 'user_algos/my_algo').symlink_to(tmp_path / 'elsewhere/my_algo')

        assert configuration_name(
            project / 'user_algos/my_algo/my_set.json') == 'user_algos/my_algo/my_set.json'

    def test_a_file_outside_both_is_named_by_its_file_name(self, project, tmp_path):
        assert configuration_name(tmp_path / 'elsewhere/my_set.json') == 'my_set.json'


class TestTheFileOfAReference:

    @pytest.fixture
    def roots(self, project) -> list:
        """Three folders searched; `twice.json` lies in two of them."""
        for file in ('sets/backtesting/my_set.json', 'algos/my_algo/other_set.json',
                     'sets/twice.json', 'algos/my_algo/twice.json'):
            _write(project / file)
        return [Path('sets'), Path('algos'), Path('not_there')]

    @pytest.mark.parametrize('reference', [
        'sets/backtesting/my_set.json', 'backtesting/my_set.json', 'my_set.json'])
    def test_a_name_a_partial_path_and_a_file_name_find_one_file(self, roots, reference):
        assert find_configuration(reference, roots) == Path('sets/backtesting/my_set.json')

    def test_a_name_several_files_fit_is_refused_with_all_of_them(self, roots):
        with pytest.raises(AmbiguousConfigNameError) as refusal:
            find_configuration('twice.json', roots)

        assert 'algos/my_algo/twice.json, sets/twice.json' in str(refusal.value)

    def test_files_outside_the_project_are_listed_by_their_whole_path(self, project, tmp_path):
        """By file name alone the list would read the same name twice."""
        files = [_write(tmp_path / 'external' / folder / 'my_set.json')
                 for folder in ('first', 'second')]

        with pytest.raises(AmbiguousConfigNameError) as refusal:
            find_configuration('my_set.json', [tmp_path / 'external'])

        assert f'{files[0]}, {files[1]}' in str(refusal.value)

    def test_a_longer_reference_tells_the_two_apart(self, roots):
        assert find_configuration('my_algo/twice.json', roots) == Path('algos/my_algo/twice.json')

    def test_only_whole_folder_and_file_names_fit(self, roots):
        assert find_configuration('set.json', roots) is None
        assert find_configuration('testing/my_set.json', roots) is None

    def test_a_file_under_two_of_the_folders_is_one_file(self, roots):
        assert find_configuration(
            'my_set.json', [Path('sets'), Path('sets/backtesting')]) == Path(
                'sets/backtesting/my_set.json')

    def test_a_file_reached_through_a_link_as_well_is_one_file(self, roots, project):
        (project / 'linked').symlink_to(project / 'sets')

        assert find_configuration('my_set.json', [Path('sets'), Path('linked')]) == Path(
            'sets/backtesting/my_set.json')

    def test_an_absolute_path_is_never_searched_for(self, roots, project):
        assert find_configuration(str(project / 'sets/twice.json'), roots) == (
            project / 'sets/twice.json')
        assert find_configuration('/not_there/my_set.json', roots) is None

    def test_a_file_written_or_removed_after_the_search_is_noticed(self, roots, project):
        assert find_configuration('late.json', roots) is None
        late = _write(project / 'sets/late.json')
        assert find_configuration('late.json', roots) == Path('sets/late.json')
        late.unlink()
        assert find_configuration('late.json', roots) is None

    def test_the_data_home_is_asked_before_the_project(self, roots, project, tmp_path,
                                                        monkeypatch):
        home = tmp_path / 'home'
        copy = _write(home / 'sets/twice.json')
        monkeypatch.setenv(DATA_HOME_ENV, str(home))

        assert find_configuration('sets/twice.json', roots) == copy
        assert find_configuration('algos/my_algo/twice.json', roots) == Path(
            'algos/my_algo/twice.json')

    def test_a_caller_that_has_just_walked_hands_its_files_over(self, roots, project):
        """The search remembers a walk; the files handed over are the tree as it is now."""
        assert find_configuration('my_set.json', roots) == Path('sets/backtesting/my_set.json')
        second = _write(project / 'algos/my_set.json').relative_to(project)
        walked = [path for root in roots for path in json_files_under(root)]
        beside = _write(project / 'elsewhere/alone.json').relative_to(project)

        with pytest.raises(AmbiguousConfigNameError) as refusal:
            find_configuration('my_set.json', roots, files=walked)
        assert set(refusal.value.matches) == {Path('sets/backtesting/my_set.json'), second}
        assert find_configuration('alone.json', roots, files=[beside]) is None, 'under no root'


class TestBothLoadersAskIt:

    @pytest.fixture
    def algo_dir(self, tmp_path, monkeypatch) -> Path:
        """A user algo directory holding one file name twice."""
        monkeypatch.setattr(AppConfigManager, 'get_user_algo_dirs', lambda self: [str(tmp_path)])
        for folder in ('first', 'second'):
            _write(tmp_path / folder / 'my_twice.json')
        return tmp_path

    def test_a_scenario_set_named_twice_is_refused(self, algo_dir):
        with pytest.raises(AmbiguousConfigNameError, match='2 configuration files'):
            ScenarioConfigLoader().load_config('my_twice.json')

    def test_a_sweep_named_twice_is_refused(self, algo_dir):
        with pytest.raises(AmbiguousConfigNameError, match='2 configuration files'):
            OptimizationConfigLoader().load_spec('my_twice.json')

    def test_a_shipped_file_is_found_by_its_file_name(self):
        assert OptimizationConfigLoader().resolve_spec_path(
            'trend_channel_reference_grid.json') == Path(
                'configs/sweeps/trend_channel_reference_grid.json')
        assert ScenarioConfigLoader().load_config(
            'multi_position_test.json').scenario_set_name == 'multi_position_test'


class TestTheWalkKeepsItsOrder:

    def test_folders_read_at_once_come_back_in_the_order_of_a_plain_walk(self, tmp_path):
        """Same-named files inside one root are served by the order of this list."""
        for file in ('z.json', 'a/m.json', 'a/deep/b.json', 'b/a.json', 'b/a/c.json', 'a.json',
                     'note.txt', '.git/hidden.json', '__pycache__/skipped.json', 'b/.hidden.json'):
            _write(tmp_path / file)
        (tmp_path / 'linked').symlink_to(tmp_path / 'a')

        plain = []
        for folder, sub_folders, files in os.walk(tmp_path):
            sub_folders[:] = sorted(name for name in sub_folders
                                    if name not in ('.git', '__pycache__'))
            plain += [Path(folder) / name for name in sorted(files)
                      if name.endswith('.json') and not name.startswith('.')]

        assert json_files_under(tmp_path) == plain
        assert len(plain) == 6


def test_every_base_a_shipped_variant_names_is_one_file():
    """A sweep names its base by a partial path; a second file fitting it would stop the sweep."""
    loader = ScenarioConfigLoader()
    specs = sorted(Path('configs/sweeps').glob('*.json'))

    assert specs
    for spec in specs:
        base = json.loads(spec.read_text(encoding='utf-8'))['base_scenario_set']
        assert loader.find_variant_base(spec.name, base).is_file()
