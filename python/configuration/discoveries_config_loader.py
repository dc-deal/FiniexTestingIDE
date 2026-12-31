"""
Discoveries Configuration Loader
Simple loader for discoveries_config.json with typed accessors.
"""

from pathlib import Path
from typing import Any, Dict, Optional

from python.configuration.data_home import workspace_path
from python.configuration.workspace_twin_reader import read_with_workspace_twin
from python.framework.logging.bootstrap_logger import get_global_logger
from python.framework.types.market_types.market_volatility_profile_types import (
    CrossInstrumentRankingConfig,
    VolatilityProfileConfig,
)

vLog = get_global_logger()


class DiscoveriesConfigLoader:
    """
    Simple loader for discoveries configuration.

    Loads configs/discoveries/discoveries_config.json without caching.
    Supports user overrides from user_configs/discoveries_config.json.
    """

    def __init__(self,
                 config_path: str = 'configs/discoveries/discoveries_config.json',
                 user_config_path: Optional[str] = None):
        """
        Initialize discoveries config loader.

        Args:
            config_path: Path to base discoveries config
            user_config_path: Path to user override config; the workspace copy under the data
                home when omitted
        """
        self.config_path = Path(config_path)
        self.user_config_path = (Path(user_config_path) if user_config_path is not None
                                 else workspace_path('discoveries_config.json'))
        self.config = self._load()

    def get_config_raw(self) -> Dict[str, Any]:
        """
        Load Config
        """
        return self._load()

    def get_volatility_profile_config(self) -> VolatilityProfileConfig:
        """
        Get typed volatility profile configuration.

        Returns:
            VolatilityProfileConfig instance
        """
        data = self.config.get('volatility_profile', {})
        return VolatilityProfileConfig(
            timeframe=data.get('timeframe', 'M5'),
            atr_period=data.get('atr_period', 14),
            regime_granularity_hours=data.get('regime_granularity_hours', 1),
            regime_thresholds=data.get(
                'regime_thresholds', [0.5, 0.8, 1.2, 1.8]
            ),
        )

    def get_cross_instrument_ranking_config(self) -> CrossInstrumentRankingConfig:
        """
        Get typed cross-instrument ranking configuration.

        Returns:
            CrossInstrumentRankingConfig instance
        """
        data = self.config.get('cross_instrument_ranking', {})
        return CrossInstrumentRankingConfig(
            top_count=data.get('top_count', 3)
        )

    def _load(self) -> Dict[str, Any]:
        """
        Load discoveries configuration with user override support.

        Loads base config from configs/discoveries/discoveries_config.json and
        optionally merges user overrides from user_configs/discoveries_config.json.

        Returns:
            Merged config dict, or empty dict if base config not found
        """
        # Tests run with FINIEX_CONFIG_ISOLATION=1 (see tests/conftest.py) — the
        # user workspace must never bleed into the test suite (non-determinism).
        read = read_with_workspace_twin(self.config_path, twin_path=self.user_config_path)
        if read.shipped is None:
            return {}
        if read.twin_path is not None:
            vLog.debug(f'Merged user discoveries config from {read.twin_path}')
        return read.merged
