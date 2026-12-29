"""
The configuration folders and stores of one tree under tmp, answered through the getters the
configuration directory reads — so a test points the directory at its own files and never reads the
operator's.
"""

from pathlib import Path
from types import SimpleNamespace


class ConfigTreeRoots:
    """
    The getters the configuration directory reads, answered from one tree.

    Args:
        root: The tree, standing for the project
    """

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

    def get_file_logging_config_object(self) -> SimpleNamespace:
        return SimpleNamespace(run_index=self._root / 'runs' / 'runs_index.parquet')

    def get_run_ledger_path(self) -> str:
        return str(self._root / 'runs' / 'ledger')
