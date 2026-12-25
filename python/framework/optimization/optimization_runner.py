"""
Optimization runner (#390) — drives a parameter sweep.

Loads the sweep spec + base scenario set, validates the grid STRUCTURE (fail-fast),
expands the grid, and runs each combination as one normal batch through the existing
pipeline. Parameter existence / range are validated per combination inside the run
(Phase 0), so a bad value fails only its own combination. Every combination self-records
its KPIs in the run-results ledger (tagged with the sweep id), so ranking happens
afterwards by reading the ledger — the runner itself collects nothing in memory.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.optimization_config_loader import OptimizationConfigLoader
from python.framework.activities.activity_registry import ActivityRegistry
from python.framework.batch.batch_orchestrator import BatchOrchestrator
from python.framework.logging.bootstrap_logger import get_global_logger
from python.framework.optimization.grid_expander import expand_grid
from python.framework.optimization.parameter_override import apply_overrides
from python.framework.reporting.console.config_layer_display import scenario_set_override_lines
from python.framework.types.activity_registry_types import ActivityKind
from python.framework.types.batch_execution_types import BatchExecutionSummary
from python.framework.types.config_types.optimization_config_types import SweepSpec
from python.framework.types.run_origin_types import RunChannel
from python.framework.types.run_results_types import SweepContext
from python.framework.types.scenario_types.scenario_set_types import LoadedScenarioConfig
from python.framework.utils.run_id_utils import mint_run_id
from python.framework.validators.sweep_grid_validator import (
    validate_sweep_grid,
    validate_sweep_objective,
)
from python.scenario.scenario_config_loader import ScenarioConfigLoader
from python.scenario.scenario_set import ScenarioSet
from python.scenario.scenario_strategy_runner import initialize_batch_and_run

vLog = get_global_logger()


class OptimizationRunner:
    """Runs a grid sweep: expand → run each combination → ledger records the results."""

    def __init__(self):
        """Initialize the runner with the spec, scenario, and app config loaders."""
        self._spec_loader = OptimizationConfigLoader()
        self._scenario_loader = ScenarioConfigLoader()
        self._app_config = AppConfigManager()
        self._nothing_ran = False

    def get_nothing_ran(self) -> bool:
        """
        Whether the last sweep aborted before any combination ran.

        Returns:
            True when its base set had no scenario left to run
        """
        return self._nothing_ran

    def run(self, spec_file: str, channel: RunChannel = RunChannel.DIRECT) -> str:
        """
        Run a full parameter sweep.

        Args:
            spec_file: Sweep spec filename or path
            channel: How the sweep was started, as its entry point declares it (#603)

        Returns:
            The sweep id (group the ledger rows of this sweep by it)
        """
        spec = self._spec_loader.load_spec(spec_file)
        # Fail-fast: an objective the ranking refuses would only show once every combination ran
        validate_sweep_objective(spec.objective)
        # A sweep is a variant of its base, and a variant's base is a scenario set — never a stress
        # variant or another sweep (#674)
        self._scenario_loader.find_variant_base(Path(spec_file).name, spec.base_scenario_set)
        base = self._scenario_loader.load_config(spec.base_scenario_set)
        if not base.scenarios:
            raise ValueError(
                f"Base scenario set '{spec.base_scenario_set}' has no enabled scenarios")

        # Fail-fast: validate the grid STRUCTURE (path shape + non-empty lists).
        # Param existence / range is validated per combination inside the run (Phase 0).
        validate_sweep_grid(spec.grid, vLog)

        combos = expand_grid(spec.grid)
        # A random half, minted the way a run id's is: the sweep's runs share a directory and a
        # ranking under this key, so two sweeps started in the same second would merge
        sweep_id = f'sweep_{mint_run_id(datetime.now(timezone.utc))}'
        vLog.info(
            f"🎛 Sweep {sweep_id}: {len(combos)} combination(s) over "
            f"'{spec.base_scenario_set}' (objective: {spec.objective})")
        # Which values one file layer sets over another in the base (#674) — once for the sweep,
        # since every combination shares the base and only its grid values differ
        for line in scenario_set_override_lines(base.scenarios):
            vLog.info(line)

        # Listed as running for as long as it runs (#603); each combination's backtest is listed
        # under it while that combination runs.
        with ActivityRegistry().running(ActivityKind.SWEEP, Path(spec_file).stem,
                                        sweep_id=sweep_id, channel=channel):
            return self._run_combinations(spec, base, combos, sweep_id)

    def _run_combinations(self, spec: SweepSpec, base: LoadedScenarioConfig,
                          combos: List[Dict[str, Any]], sweep_id: str) -> str:
        """
        Build the shared mount and run every combination, while the sweep is listed.

        Args:
            spec: The sweep spec
            base: The base scenario set the combinations override
            combos: The expanded grid, one parameter set per combination
            sweep_id: The sweep's id

        Returns:
            The sweep id
        """
        # All of this sweep's runs (the base mount build + every combination) nest under one
        # grouping dir so the log root stays tidy (#419).
        # Mount reuse (#419): load the data ONCE from the base and reuse it across every
        # combination (the grid varies only strategy_config → constant data identity).
        mount = None
        if self._app_config.get_optimization_mount_reuse_enabled():
            # mount_only: this set builds the shared data, it does not run. Its record
            # goes flat into the sweep directory instead of leaving a run-shaped one.
            base_set = ScenarioSet(base, self._app_config, sweep_id=sweep_id,
                                   mount_only=True, channel=RunChannel.SWEEP)
            try:
                mount = BatchOrchestrator(base_set, self._app_config).build_mount()
            finally:
                # The build is the base set's only work: nothing writes to its log after it.
                base_set.close_loggers()
            if not mount.scenario_packages:
                # Every scenario of the base set was refused or has no data, and every combination
                # shares them → abort the whole sweep, nothing ran.
                self._nothing_ran = True
                reasons = [error for scenario in base_set.get_failed_scenarios()
                           for result in scenario.validation_result for error in result.errors]
                vLog.error(
                    f'🛑 Sweep {sweep_id} aborted: no scenario of its base set could be prepared '
                    f'(invalid window, missing data or a refused configuration), and every '
                    f'combination shares them — nothing was run.'
                    + ''.join(f'\n  {reason}' for reason in reasons))
                return sweep_id

        villain_abort = self._app_config.get_optimization_villain_abort_enabled()
        runs = 0
        for index, combo in enumerate(combos):
            label = f'__{sweep_id}_c{index:03d}'
            cfg = apply_overrides(base, combo, label)
            sweep_context = SweepContext(
                sweep_id=sweep_id, sweep_params=combo,
                objective=spec.objective, maximize=spec.maximize,
                # The size of the WHOLE search, not this combination's position in it: the
                # figure exists to say how many candidates the winner beat (#32). It is written
                # onto every row of the sweep, so it survives even when the sweep is abandoned
                # part-way — the rows that made it can then be counted against it.
                trial_count=len(combos))
            vLog.info(f'  [{index + 1}/{len(combos)}] {combo}')
            # Every combination states the channel that started it (#551): a sweep, whoever
            # started the sweep.
            summary = initialize_batch_and_run(
                cfg, self._app_config, sweep_context=sweep_context, mount=mount,
                sweep_id=sweep_id, channel=RunChannel.SWEEP)
            runs += 1

            # Fail-fast OOM-villain abort: if the FIRST executed combination crashed data-level
            # (a worker subprocess was OOM-killed), every combination would crash identically.
            if villain_abort and index == 0 and self._has_subprocess_oom(summary):
                vLog.error(
                    f'🛑 Sweep {sweep_id} aborted after the first combination: a worker '
                    f'subprocess was terminated (out-of-memory). Every combination shares this '
                    f'data + parallelism → the remaining {len(combos) - 1} would fail '
                    f'identically. Lower max_parallel_scenarios or use smaller windows.')
                break

        vLog.info(f'✅ Sweep {sweep_id} complete — {runs} run(s) recorded in the ledger')
        return sweep_id

    @staticmethod
    def _has_subprocess_oom(summary: Optional[BatchExecutionSummary]) -> bool:
        """
        Whether a run's results carry a subprocess-pool (OOM) crash signature (#419 villain abort).

        Args:
            summary: The combination's BatchExecutionSummary (None if it failed at startup)

        Returns:
            True if any scenario failed with a BrokenProcessPool / SubprocessPoolMemoryError (#416)
        """
        if summary is None:
            return False
        oom_markers = ('BrokenProcessPool', 'SubprocessPoolMemoryError')
        return any(
            (result.error_type or '') in oom_markers
            or any(marker in (result.error_message or '') for marker in oom_markers)
            for result in summary.process_result_list
        )
