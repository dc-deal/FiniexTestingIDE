from pathlib import Path
from threading import Lock
from typing import Any, Dict, Optional, Tuple

from python.configuration.cascade.app_config_cascade import MERGE_RULES
from python.configuration.data_home import workspace_path
from python.configuration.workspace_twin_reader import read_with_workspace_twin
from python.framework.types.config_types.config_layer_types import (
    ConfigLayer,
    ReplacedValues,
    ValueLayers,
    WorkspaceTwinRead,
)


class ConfigFileLoader:
    """
    Simple loader for program main configuration: app_config.json
    """

    _config: Optional[Dict[str, Any]] = None
    _value_layers: ValueLayers = {}
    _replaced_values: ReplacedValues = {}
    _config_path: Optional[str] = 'configs/app_config.json'
    _user_config_name: str = 'app_config.json'
    _lock = Lock()

    @staticmethod
    def initialize(config_path: str):
        """Init the loader with a path (only once)."""
        ConfigFileLoader._config_path = config_path

    @staticmethod
    def get_config() -> Tuple[Dict[str, Any], bool]:
        """
        Returns the configuration and whether it was loaded during this call.

        Loads the config once and caches it. The boolean indicates if the config
        was freshly loaded (`True`) or returned from cache (`False`).

        Returns:
            Tuple[Dict[str, Any], bool]: (config_dict, was_first_load)
        """
        with ConfigFileLoader._lock:
            was_first_load = False

            if ConfigFileLoader._config is None:
                ConfigFileLoader._config = ConfigFileLoader._load()
                was_first_load = True

            return ConfigFileLoader._config, was_first_load

    @staticmethod
    def reload() -> Dict[str, Any]:
        """Force reload of config."""
        with ConfigFileLoader._lock:
            ConfigFileLoader._config = ConfigFileLoader._load()
            return ConfigFileLoader._config

    @staticmethod
    def _load() -> Dict[str, Any]:
        """
        Load configuration with user override support.

        Loads base config from configs/app_config.json and optionally
        merges user overrides from user_configs/app_config.json.

        Returns:
            Merged configuration dictionary
        """
        if ConfigFileLoader._config_path is None:
            raise RuntimeError(
                'ConfigFileLoader not initialized. Call initialize(path).')

        # Tests run with FINIEX_CONFIG_ISOLATION=1 (see tests/conftest.py) — the
        # user workspace must never bleed into the test suite (non-determinism).
        read = ConfigFileLoader._read()
        if read.shipped is None:
            raise FileNotFoundError(
                f'❌ Config file not found: {ConfigFileLoader._config_path}\n'
                f'   Please ensure configs/app_config.json exists.'
            )
        print(f'📋 Loaded config: {ConfigFileLoader._config_path}')
        if read.twin_path is not None:
            print(f'✅ Merged {read.twin_path}')
        # Kept from the same read as the configuration, so the two never describe different files
        ConfigFileLoader._value_layers = read.value_layers or {}
        ConfigFileLoader._replaced_values = read.replaced
        return read.merged

    @staticmethod
    def get_value_layers() -> ValueLayers:
        """
        Which file set each value of the loaded configuration — the shipped one or the workspace
        twin — from the read the configuration was loaded from.

        Returns:
            The layer of each value, by its path in the file
        """
        ConfigFileLoader.get_config()
        return ConfigFileLoader._value_layers

    @staticmethod
    def get_replaced_values() -> ReplacedValues:
        """
        The shipped value each value of the workspace twin wrote over, from the read the
        configuration was loaded from (#674).

        Returns:
            The replaced value and its layer, by the path in the file; empty when no twin was read
        """
        ConfigFileLoader.get_config()
        return ConfigFileLoader._replaced_values

    @staticmethod
    def _read() -> WorkspaceTwinRead:
        """
        The shipped configuration with its workspace twin laid over it.

        Returns:
            The read
        """
        return read_with_workspace_twin(
            Path(ConfigFileLoader._config_path),
            layers=(ConfigLayer.APP_CONFIG, ConfigLayer.APP_CONFIG_WORKSPACE),
            twin_path=workspace_path(ConfigFileLoader._user_config_name),
            rules=MERGE_RULES)
