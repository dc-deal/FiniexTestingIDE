"""
Market Configuration File Loader
Singleton pattern for loading market_config.json
"""

from pathlib import Path
from threading import Lock
from typing import Any, Dict, Optional, Tuple

from python.configuration.data_home import workspace_path
from python.configuration.workspace_twin_reader import read_with_workspace_twin
from python.framework.types.config_types.config_layer_types import ConfigLayer, WorkspaceTwinRead


class MarketConfigFileLoader:
    """
    Singleton loader for market_config.json.

    Thread-safe, loads config only once and caches it.
    Supports user overrides from user_configs/market_config.json.
    """

    _config: Optional[Dict[str, Any]] = None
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
        return read.merged

    @staticmethod
    def get_layers() -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """
        The shipped market configuration and the workspace override as each file holds them,
        unmerged — for a reader that has to say which of the two a value came from (#626).

        Returns:
            (shipped, override); the override is empty when there is none to merge
        """
        read = MarketConfigFileLoader._read()
        if read.shipped is None:
            raise FileNotFoundError(f'Market config not found: {MarketConfigFileLoader._config_path}')
        return read.shipped, read.override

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
            list_merge_keys={'brokers': 'broker_type'})
