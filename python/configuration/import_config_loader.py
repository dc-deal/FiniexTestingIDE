"""
Import Configuration File Loader.

Singleton pattern for loading import_config.json with user override support.
"""

from pathlib import Path
from threading import Lock
from typing import Any, Dict, Optional, Tuple

from python.configuration.data_home import workspace_path
from python.configuration.workspace_twin_reader import read_with_workspace_twin


class ImportConfigFileLoader:
    """
    Singleton loader for import_config.json.

    Thread-safe, loads config only once and caches it.
    Supports user overrides from user_configs/import_config.json.
    """

    _config: Optional[Dict[str, Any]] = None
    _config_path: str = 'configs/import_config.json'
    _user_config_name: str = 'import_config.json'
    _lock = Lock()

    @staticmethod
    def initialize(config_path: str) -> None:
        """
        Initialize the loader with a custom path.

        Args:
            config_path: Path to import_config.json
        """
        ImportConfigFileLoader._config_path = config_path

    @staticmethod
    def get_config() -> Tuple[Dict[str, Any], bool]:
        """
        Get cached configuration or load if not yet loaded.

        Returns:
            Tuple of (config_dict, was_first_load)
        """
        with ImportConfigFileLoader._lock:
            was_first_load = False

            if ImportConfigFileLoader._config is None:
                ImportConfigFileLoader._config = ImportConfigFileLoader._load()
                was_first_load = True

            return ImportConfigFileLoader._config, was_first_load

    @staticmethod
    def reload() -> Dict[str, Any]:
        """
        Force reload of configuration.

        Returns:
            Reloaded config dict
        """
        with ImportConfigFileLoader._lock:
            ImportConfigFileLoader._config = ImportConfigFileLoader._load()
            return ImportConfigFileLoader._config

    @staticmethod
    def _load() -> Dict[str, Any]:
        """
        Load import configuration with user override support.

        Loads base config from configs/import_config.json and optionally
        merges user overrides from user_configs/import_config.json.

        Returns:
            Merged configuration dictionary
        """
        config_path = Path(ImportConfigFileLoader._config_path)

        # Tests run with FINIEX_CONFIG_ISOLATION=1 (see tests/conftest.py) — the
        # user workspace must never bleed into the test suite (non-determinism).
        read = read_with_workspace_twin(
            config_path, twin_path=workspace_path(ImportConfigFileLoader._user_config_name))
        if read.shipped is None:
            raise FileNotFoundError(
                f'❌ Import config not found: {config_path}\n'
                f'   Please create {config_path} with import pipeline settings.'
            )

        print(f'📋 Loaded import config: {config_path}')
        if read.twin_path is not None:
            print(f'✅ Merged {read.twin_path}')
        return read.merged
