"""
Test Configuration Loader
Simple loader for test_config.json
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

from python.configuration.data_home import workspace_path
from python.configuration.workspace_twin_reader import read_with_workspace_twin
from python.framework.logging.bootstrap_logger import get_global_logger
from python.framework.types.config_types.suite_runner_config_types import SuiteRunnerConfig

vLog = get_global_logger()


class TestConfigLoader:
    """
    Simple loader for test runner configuration.

    Loads configs/test_config.json without caching.
    Supports user overrides from user_configs/test_config.json.

    The merged section is handed to the model as a whole, so a default exists once — on the
    model — and a key this loader does not know about is a hard error rather than a silent drop.
    """

    def __init__(self,
                 config_path: str = 'configs/test_config.json',
                 user_config_path: Optional[str] = None):
        """
        Initialize test config loader.

        Args:
            config_path: Path to base test config
            user_config_path: Path to user override config; the workspace copy under the data
                home when omitted
        """
        self.config_path = Path(config_path)
        self.user_config_path = (Path(user_config_path) if user_config_path is not None
                                 else workspace_path('test_config.json'))
        self.config = SuiteRunnerConfig(**self._load())

    def get_excluded(self) -> List[str]:
        """
        Get list of excluded test suite directories.

        Returns:
            List of directory names to exclude from test runs
        """
        return self.config.excluded

    def get_ignored(self) -> List[str]:
        """
        Get list of ignored directories (not test suites).

        Returns:
            List of directory names to ignore silently
        """
        return self.config.ignored

    def is_fail_fast(self) -> bool:
        """
        Check if fail-fast mode is enabled.

        Returns:
            True if runner should abort on first suite failure
        """
        return self.config.fail_fast

    def get_lanes(self) -> int:
        """
        Get the ceiling on suites running side by side.

        Returns:
            The configured ceiling; the runner starts the smaller of this and what the machine
            has free
        """
        return self.config.lanes

    def get_suite_timeout_seconds(self) -> int:
        """
        Get how long one suite may run before the runner gives up on it.

        Returns:
            The timeout in seconds
        """
        return self.config.suite_timeout_seconds

    def _load(self) -> Dict[str, Any]:
        """
        Load test configuration with user override support.

        Returns:
            Merged config dict, or empty dict if base config not found
        """
        # The workspace copy is read whether or not the configuration is isolated, as this loader
        # always has: the suites the runner starts run isolated, its own settings are the operator's.
        read = read_with_workspace_twin(self.config_path, twin_path=self.user_config_path,
                                        honours_isolation=False)
        if read.shipped is None:
            return {}
        if read.twin_path is not None:
            vLog.debug(f'Merged user test config from {read.twin_path}')
        return read.merged

