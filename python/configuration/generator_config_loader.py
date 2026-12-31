"""
Generator Configuration Loader
Loader for generator_config.json (strategy configurations for scenario generation).
"""

from pathlib import Path
from typing import Any, Dict, Optional

from python.configuration.data_home import workspace_path
from python.configuration.workspace_twin_reader import read_with_workspace_twin
from python.framework.logging.bootstrap_logger import get_global_logger
from python.framework.types.scenario_types.scenario_generator_types import GeneratorConfig

vLog = get_global_logger()


class GeneratorConfigLoader:
    """
    Loader for generator configuration.

    Loads strategy configs from configs/generator/generator_config.json.
    """

    def __init__(
        self,
        config_path: str = 'configs/generator/generator_config.json',
        user_config_path: Optional[str] = None
    ):
        """
        Initialize generator config loader.

        Args:
            config_path: Path to base generator config
            user_config_path: Path to user override config; the workspace copy under the data
                home when omitted
        """
        self._config_path = Path(config_path)
        self._user_config_path = (Path(user_config_path) if user_config_path is not None
                                  else workspace_path('generator_config.json'))

    def get_generator_config(self) -> GeneratorConfig:
        """
        Load and return GeneratorConfig.

        Returns:
            GeneratorConfig instance
        """
        generator_data = self._load()
        return GeneratorConfig.from_dict(generator_data)

    def _load(self) -> Dict[str, Any]:
        """
        Load generator configuration with user override support.

        Returns:
            Merged config dict
        """
        # Tests run with FINIEX_CONFIG_ISOLATION=1 (see tests/conftest.py) — the
        # user workspace must never bleed into the test suite (non-determinism).
        read = read_with_workspace_twin(self._config_path, twin_path=self._user_config_path)
        if read.shipped is None:
            raise FileNotFoundError(
                f'Generator config not found: {self._config_path}\n'
                f'Expected at configs/generator/generator_config.json'
            )
        if read.twin_path is not None:
            vLog.debug(f'Merged user generator config from {read.twin_path}')
        return read.merged
