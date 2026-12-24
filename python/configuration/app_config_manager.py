"""
FiniexTestingIDE - Application Configuration Loader
Centralized app config management
"""

from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from python.configuration.config_file_loader import ConfigFileLoader
from python.configuration.data_home import get_data_home, resolve_in_data_home, workspace_path
from python.framework.types.config_types.app_config_types import AppConfig
from python.framework.types.config_types.backtesting_config_types import DataValidationConfig
from python.framework.types.config_types.config_layer_types import AUTOTRADER_LAYERS, BACKTEST_BLOCK_LAYERS, LayeredValues
from python.framework.types.config_types.console_logging_config_types import ConsoleLoggingConfig
from python.framework.types.config_types.data_origin_config_types import OriginClass
from python.framework.types.config_types.file_logging_config_types import FileLoggingConfig
from python.framework.types.config_types.machine_resources_config_types import (
    MachineResourcesConfig,
)
from python.framework.types.config_types.state_frames_api_config_types import StateFramesApiConfig
from python.framework.utils.config_merge_utils import trace_layers


class AppConfigManager:
    """
    Centralized application configuration loader.

    Loads and provides access to app_config.json settings.
    Singleton pattern ensures config is loaded only once.
    """

    def __init__(self):
        """
        Initialize app config loader.
        """
        # Only load once
        raw_config, was_first_load = ConfigFileLoader.get_config()
        self._app_config = AppConfig(**raw_config)
        if was_first_load:
            self._print_config_status()

    def _print_config_status(self):
        """Print config status (replaces old config.py print)"""
        dev_mode = self.get_dev_mode()
        print(
            f'🔧 Config loaded - DEV_MODE: {dev_mode}')

    def get_console_logging_config_object(self) -> ConsoleLoggingConfig:
        """
        Get structured logging configuration.
        """
        return self._app_config.console_logging

    def get_file_logging_config_object(self) -> FileLoggingConfig:
        """
        Get structured file logging configuration.
            ValueError: If config structure invalid
        """
        file_logging = self._app_config.file_logging
        if get_data_home() is None:
            return file_logging
        # The run tree and the global log belong to the data home (#598).
        run_logs = file_logging.run_logs
        return file_logging.model_copy(update={
            'global_log_dir': resolve_in_data_home(file_logging.global_log_dir),
            'run_logs': run_logs.model_copy(update={
                'simulation': resolve_in_data_home(run_logs.simulation),
                'autotrader': resolve_in_data_home(run_logs.autotrader),
            }),
            'run_index': resolve_in_data_home(file_logging.run_index),
        })

    def get_config(self) -> Dict[str, Any]:
        """
        Get full configuration.

        Returns:
            Complete config dict
        """
        return self._app_config.model_dump()

    def get_execution_config(self) -> Dict[str, Any]:
        """
        Get execution configuration.

        Returns:
            Execution config dict
        """
        return self._app_config.backtesting.execution.model_dump()

    def get_scenario_execution_defaults(self) -> Dict[str, Any]:
        """
        Get default execution_config for scenarios from app_config.

        These defaults are used as the base layer in the 3-level cascade:
            app_config → global → scenario

        execution_config and trade_simulator_config use 3-level cascade.
        strategy_config and stress_test_config use 2-level cascade (global → scenario).

        Returns:
            Default execution config dict for scenarios
        """
        return self._app_config.backtesting.execution.default_scenario_execution_config.model_dump()

    def get_trade_simulator_defaults(self) -> Dict[str, Any]:
        """
        Get default trade_simulator_config from app_config.

        These defaults are used as the base layer in the 3-level cascade:
            app_config → global → scenario

        Returns:
            Default trade simulator config dict (latency ranges, etc.)
        """
        return self._app_config.backtesting.default_trade_simulator_config.model_dump()

    def get_scenario_execution_defaults_layered(self, atomic_keys: Set[str]) -> LayeredValues:
        """
        The scenarios' default execution_config, with the layer each value came from: the shipped
        app_config.json, its workspace twin, or the model's default where neither sets it.

        Args:
            atomic_keys: Keys the scenario cascade replaces entirely — each is one value

        Returns:
            The values of get_scenario_execution_defaults() and their layers
        """
        return trace_layers(self.get_scenario_execution_defaults(), ConfigFileLoader.get_value_layers(),
                            ('backtesting', 'execution', 'default_scenario_execution_config'),
                            BACKTEST_BLOCK_LAYERS['execution_config'], atomic_keys)

    def get_trade_simulator_defaults_layered(self, atomic_keys: Set[str]) -> LayeredValues:
        """
        The default trade_simulator_config, with the layer each value came from: the shipped
        app_config.json, its workspace twin, or the model's default where neither sets it.

        Args:
            atomic_keys: Keys the scenario cascade replaces entirely — each is one value

        Returns:
            The values of get_trade_simulator_defaults() and their layers
        """
        return trace_layers(self.get_trade_simulator_defaults(), ConfigFileLoader.get_value_layers(),
                            ('backtesting', 'default_trade_simulator_config'),
                            BACKTEST_BLOCK_LAYERS['trade_simulator_config'], atomic_keys)

    def get_logging_show_scenario_logging(self) -> bool:
        """
        Check if scenario logging should be shown in console.

        Returns:
            True if scenario logs should be displayed
        """
        logging_config = self.get_console_logging_config_object()
        return logging_config.should_log_scenarios()

    def get_summary_detail(self) -> bool:
        """
        Check if per-scenario detail blocks should be shown in console summary.

        Returns:
            True if per-scenario details should be displayed
        """
        logging_config = self.get_console_logging_config_object()
        return logging_config.summary_detail

    def get_logging_write_system_info(self) -> bool:
        """
        Check if system info should be written for scenarios.

        Returns:
            True if system info should be written
        """
        logging_config = self.get_console_logging_config_object()
        return logging_config.scenario_write_system_info

    def get_event_tape_size(self) -> int:
        """
        Get event tape ring buffer size for strategy events.

        Returns:
            Maximum number of events to retain in the UI ring buffer
        """
        return self._app_config.backtesting.monitoring.event_tape_size

    def get_default_parallel_scenarios(self) -> bool:
        """
        Get default parallel scenarios setting.

        Returns:
            True if scenarios should run in parallel by default
        """
        return self._app_config.backtesting.execution.parallel_scenarios

    def get_default_max_parallel_scenarios(self) -> int:
        """
        Get default max parallel scenarios.

        Returns:
            Max number of scenarios to run in parallel
        """
        return self._app_config.backtesting.execution.max_parallel_scenarios

    def get_optimization_mount_reuse_enabled(self) -> bool:
        """
        Whether a parameter sweep reuses the prepared data mount across combinations (#419).

        Returns:
            True if mount reuse is enabled (default; False falls back to the cold per-combo path)
        """
        return self._app_config.backtesting.parameter_optimization.mount_reuse_enabled

    def get_optimization_villain_abort_enabled(self) -> bool:
        """
        Whether a sweep aborts when its first executed combination crashes data-level (OOM) (#419).

        Returns:
            True if the fail-fast villain abort is enabled (default)
        """
        return self._app_config.backtesting.parameter_optimization.villain_abort_enabled

    def get_default_parallel_workers(self) -> bool:
        """
        Get default parallel workers setting.

        Returns:
            True if workers should run in parallel by default
        """
        return self._app_config.backtesting.execution.default_scenario_execution_config.parallel_workers

    def get_default_tick_loop_profiling(self) -> bool:
        """
        Get default event-loop profiling setting (Layer B).

        Returns:
            True if operation-level timers in the event loop are enabled by default
        """
        return self._app_config.backtesting.execution.default_scenario_execution_config.performance_tracking.tick_loop_profiling

    def get_default_worker_decision_tracking(self) -> bool:
        """
        Get default per-worker / decision tracking setting (Layer A) for Backtesting.

        Returns:
            True if per-component performance trackers are created by default
        """
        return self._app_config.backtesting.execution.default_scenario_execution_config.performance_tracking.worker_decision_tracking

    def should_warn_on_override(self) -> bool:
        """
        Check if parameter override warnings are enabled.

        Returns:
            True if warnings should be shown

        Raises:
            ValueError: If logging config is invalid (no fallback to defaults)
        """
        logging_config = self.get_console_logging_config_object()
        return logging_config.warn_on_parameter_override

    # ============================================
    # Log Level Methods (Validated)
    # ============================================

    def get_version(self) -> str:
        """
        Get the application version.

        Returns:
            Version string from app_config.json (single source — release
            checklist updates it there; never hardcode versions in code)
        """
        return self._app_config.version

    def get_api_require_auth(self) -> bool:
        """
        Whether the HTTP API requires a bearer token.

        Separate from whether any token is configured: a consumer needs its token before it
        can start sending the header, so the rollout needs a window where both are true and
        nothing is gated yet.

        Returns:
            True when gating is enforced
        """
        return self._app_config.api.require_auth

    def get_machine_resources_config(self) -> MachineResourcesConfig:
        """
        The thresholds the machine-resources route grades memory against (#595).

        Returns:
            The `api.machine_resources` block
        """
        return self._app_config.api.machine_resources

    def get_state_frames_api_config(self) -> StateFramesApiConfig:
        """
        When the latest-frame route reads a session's recording as stopped (#611).

        Returns:
            The `api.state_frames` block
        """
        return self._app_config.api.state_frames

    def get_api_host_name(self) -> Optional[str]:
        """
        The name this installation shows on the health route.

        Returns:
            The `api.host_name` value, None where none is set
        """
        return self._app_config.api.host_name

    # ============================================
    # Documentation Search Config
    # ============================================

    def get_docs_search_extra_commands(self) -> List[List[str]]:
        """
        The commands the terminal search runs after the documentation, each with the search
        term appended.

        Returns:
            One command per entry, as its argument list; empty when nothing is set up
        """
        return [list(command) for command in self._app_config.docs_search.extra_commands]

    def get_docs_search_snapshot_stamps(self) -> Dict[str, str]:
        """
        Where a searched folder records when its contents were fetched.

        Returns:
            Folder → '<file>::<key>'; empty when no folder is a snapshot
        """
        return dict(self._app_config.docs_search.snapshot_stamps)

    # ============================================
    # Development Config
    # ============================================

    def get_dev_mode(self) -> bool:
        """
        Get dev mode setting.

        Returns:
            True if dev mode is enabled
        """
        return self._app_config.development.dev_mode

    # ============================================
    # History Config
    # ============================================

    def get_bar_max_history(self) -> int:
        """Get max bars to retain per symbol/timeframe."""
        return self._app_config.history.bar_max_history

    def get_order_history_max(self) -> int:
        """Get max order history entries (0=unlimited)."""
        return self._app_config.history.order_history_max

    def get_trade_history_max(self) -> int:
        """Get max trade history entries (0=unlimited)."""
        return self._app_config.history.trade_history_max

    def get_data_validation_config(self) -> DataValidationConfig:
        """
        Get the backtest's data validation settings as a whole — which gaps and which data origins
        a scenario may read.

        Returns:
            The data validation block
        """
        return self._app_config.backtesting.data_validation

    def get_allowed_gap_categories(self) -> List[str]:
        """
        Get allowed gap categories for validation.

        Returns:
            List of allowed gap category strings (default: ['seamless', 'short'])
        """
        return self._app_config.backtesting.data_validation.allowed_gap_categories

    def get_admitted_origin_classes(self) -> List[OriginClass]:
        """
        Get the data origin classes a scenario may read.

        Returns:
            List of admitted classes; narrowing it arms the gate
        """
        return self._app_config.backtesting.data_validation.admitted_origin_classes

    # ============================================
    # Centralized Path Methods (Validated)
    # ============================================

    def get_user_algo_dirs(self) -> List[str]:
        """
        Get user algo directories scanned for scenario sets, AutoTrader profiles and sweep specs.

        Returns:
            List of directory paths (default: ["user_algos/"]), under the data home
        """
        return [resolve_in_data_home(directory)
                for directory in self._app_config.paths.user_algo_dirs]

    def get_data_processed_path(self) -> str:
        """
        Get data processed path from config.

        Returns:
            Path string for processed data directory

        Raises:
            ValueError: If path not configured
        """
        return resolve_in_data_home(self._app_config.paths.data_processed)

    def get_run_ledger_path(self) -> str:
        """
        Get the persistent run-results ledger directory from config.

        Returns:
            Path string for the run-results ledger directory
        """
        return resolve_in_data_home(self._app_config.paths.run_ledger)

    def get_run_configs_path(self) -> str:
        """
        Get the run-config store directory from config.

        Returns:
            Path string for the run-config store
        """
        return resolve_in_data_home(self._app_config.paths.run_configs)

    def get_run_patches_path(self) -> str:
        """
        Get the run-patch store directory from config.

        Returns:
            Path string for the run-patch store
        """
        return resolve_in_data_home(self._app_config.paths.run_patches)

    def get_activity_registry_path(self) -> Path:
        """
        Get the directory of what runs on this machine (#603).

        Returns:
            The registry directory with `~` expanded; where no home directory can be resolved, as
            configured — a relative path, which the registry's writer and reader refuse to use
        """
        directory = Path(self._app_config.activities.directory)
        try:
            return directory.expanduser()
        except RuntimeError:
            return directory

    def get_activity_session_env_var(self) -> str:
        """
        Get the environment variable that names an activity's console session (#603).

        Returns:
            The variable's name, or '' when the installation names none
        """
        return self._app_config.activities.session_env_var

    def get_config_directory_path(self) -> str:
        """
        Get the config-directory store directory from config (#554).

        Returns:
            Path string for the config-directory cache
        """
        return resolve_in_data_home(self._app_config.paths.config_directory)

    def get_scenario_sets_path(self) -> str:
        """
        Get scenario sets config path from config.

        Returns:
            Path string for scenario sets directory

        Raises:
            ValueError: If path not configured
        """
        return self._app_config.backtesting.paths.scenario_sets

    def get_user_scenario_sets_path(self) -> str:
        """
        Get user override scenario sets path (gitignored, personal configs).

        Returns:
            Path string for user scenario sets directory, in the workspace under the data home
        """
        return str(workspace_path('scenario_sets'))

    def get_autotrader_profiles_path(self) -> str:
        """
        Get the shipped AutoTrader profile root — one sub-folder per purpose (§31).

        Returns:
            Path string for the AutoTrader profiles directory
        """
        return 'configs/autotrader_profiles'

    def get_user_autotrader_profiles_path(self) -> str:
        """
        Get the operator's own AutoTrader profile root (gitignored).

        Returns:
            Path string for the user AutoTrader profiles directory, in the workspace under the
            data home
        """
        return str(workspace_path('autotrader_profiles'))

    def get_generator_template_path(self) -> str:
        """
        Get generator template file path from config.

        Returns:
            Path string for scenario generator template file

        Raises:
            ValueError: If path not configured
        """
        return self._app_config.backtesting.paths.generator_template

    def get_autotrader_defaults(self) -> Dict[str, Any]:
        """
        Get AutoTrader-wide default config from app_config.json.

        Returns:
            autotrader section dict, empty dict if section absent
        """
        return self._app_config.autotrader.model_dump()

    def get_autotrader_defaults_layered(self, atomic_keys: Set[str]) -> LayeredValues:
        """
        The AutoTrader-wide defaults, with the layer each value came from: the shipped
        app_config.json, its workspace twin, or the model's default where neither sets it.

        Args:
            atomic_keys: Keys the profile cascade replaces entirely — each is one value

        Returns:
            The values of get_autotrader_defaults() and their layers
        """
        return trace_layers(self.get_autotrader_defaults(), ConfigFileLoader.get_value_layers(), ('autotrader',),
                            AUTOTRADER_LAYERS, atomic_keys)

    def get_generator_output_path(self) -> str:
        """
        Get generator output path from config.

        Falls back to scenario_sets path if not explicitly configured.

        Returns:
            Path string for generator output directory
        """
        return self._app_config.backtesting.paths.generator_output
