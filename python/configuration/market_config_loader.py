"""
Market Configuration File Loader
Singleton pattern for loading market_config.json
"""

from pathlib import Path
from threading import Lock
from typing import Any, Dict, Optional, Tuple

from python.configuration.cascade.market_cascade import MERGE_RULES
from python.configuration.data_home import workspace_path
from python.configuration.workspace_twin_reader import read_with_workspace_twin
from python.framework.types.config_types.config_layer_types import (
    ConfigLayer,
    ReplacedValues,
    ValueLayers,
    WorkspaceTwinRead,
)


class MarketConfigFileLoader:
    """
    Singleton loader for market_config.json.

    Thread-safe, loads config only once and caches it.
    Supports user overrides from user_configs/market_config.json.
    """

    _config: Optional[Dict[str, Any]] = None
    _value_layers: ValueLayers = {}
    _replaced_values: ReplacedValues = {}
    _config_path: str = 'configs/market_config.json'
    _user_config_name: str = 'market_config.json'
    _lock = Lock()

    @staticmethod
    def initialize(config_path: str) -> None:
        """
        Initialize the loader with a custom path.

        Args:
            config_path: Path to market_config.json
        """
        MarketConfigFileLoader._config_path = config_path

    @staticmethod
    def get_config() -> Tuple[Dict[str, Any], bool]:
        """
        Get cached configuration or load if not yet loaded.

        Returns:
            Tuple of (config_dict, was_first_load)
        """
        with MarketConfigFileLoader._lock:
            was_first_load = False

            if MarketConfigFileLoader._config is None:
                MarketConfigFileLoader._config = MarketConfigFileLoader._load()
                was_first_load = True

            return MarketConfigFileLoader._config, was_first_load

    @staticmethod
    def reload() -> Dict[str, Any]:
        """
        Force reload of configuration.

        Returns:
            Reloaded config dict
        """
        with MarketConfigFileLoader._lock:
            MarketConfigFileLoader._config = MarketConfigFileLoader._load()
            return MarketConfigFileLoader._config

    @staticmethod
    def _load() -> Dict[str, Any]:
        """
        Load market configuration with user override support.

        Loads base config from configs/market_config.json and optionally
        merges user overrides from user_configs/market_config.json.

        Returns:
            Merged configuration dictionary
        """
        config_path = Path(MarketConfigFileLoader._config_path)

        # Tests run with FINIEX_CONFIG_ISOLATION=1 (see tests/conftest.py) — the
        # user workspace must never bleed into the test suite (non-determinism).
        read = MarketConfigFileLoader._read()
        if read.shipped is None:
            raise FileNotFoundError(
                f'❌ Market config not found: {config_path}\n'
                f'   Please create {config_path} with broker and market type mappings.'
            )

        print(f'📋 Loaded market config: {config_path}')
        if read.twin_path is not None:
            print(f'✅ Merged {read.twin_path}')
        # Kept from the same read as the configuration, so the two never describe different files
        MarketConfigFileLoader._value_layers = read.value_layers or {}
        MarketConfigFileLoader._replaced_values = read.replaced
        return read.merged

    @staticmethod
    def get_value_layers() -> ValueLayers:
        """
        Which file set each value of the loaded market configuration — the shipped one or the
        workspace twin — from the read the configuration was loaded from. A broker's entry is
        addressed by its `broker_type`: `('brokers', 'kraken_spot', 'market_type')`.

        Returns:
            The layer of each value, by its path in the file
        """
        MarketConfigFileLoader.get_config()
        return MarketConfigFileLoader._value_layers

    @staticmethod
    def get_replaced_values() -> ReplacedValues:
        """
        The shipped value each value of the workspace twin wrote over, from the read the
        configuration was loaded from (#674). A broker's entry is
        addressed by its `broker_type`.

        Returns:
            The replaced value and its layer, by the path in the file; empty when no twin was read
        """
        MarketConfigFileLoader.get_config()
        return MarketConfigFileLoader._replaced_values

    @staticmethod
    def _read() -> WorkspaceTwinRead:
        """
        The shipped market configuration with its workspace twin laid over it.

        The 'brokers' list is matched per 'broker_type' identifier via the shared list-merge
        mechanism — base brokers stay intact unless explicitly overridden.

        Returns:
            The read
        """
        return read_with_workspace_twin(
            Path(MarketConfigFileLoader._config_path),
            layers=(ConfigLayer.MARKET_CONFIG, ConfigLayer.MARKET_CONFIG_WORKSPACE),
            twin_path=workspace_path(MarketConfigFileLoader._user_config_name),
            rules=MERGE_RULES)
