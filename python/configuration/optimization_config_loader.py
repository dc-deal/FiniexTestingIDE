"""
Parameter Optimization config loader (#390).

Loads + validates a sweep spec (`configs/sweeps/<name>.json`). A spec is found the way a
scenario set is, under the user algo dirs (private specs live there) and the public
`configs/sweeps/` convention dir. Pydantic (`extra='forbid'`) guards the spec
structure; grid-value validation against the component schemas happens in the runner once
the base scenario set is loaded.
"""

import json
from pathlib import Path

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.config_name_resolver import find_configuration
from python.framework.types.config_types.optimization_config_types import SweepSpec
from python.framework.utils.config_check_utils import without_meta_keys

# Public convention directory for sweep specs (private specs live under user algo dirs).
SWEEPS_DIR = Path('configs/sweeps')


class OptimizationConfigLoader:
    """Loads sweep specs from JSON config files."""

    def __init__(self):
        """Initialize loader with user-algo search dirs from AppConfigManager."""
        self._roots = [*(Path(d) for d in AppConfigManager().get_user_algo_dirs()), SWEEPS_DIR]

    def load_spec(self, spec_file: str) -> SweepSpec:
        """
        Load and structurally validate a sweep spec.

        Args:
            spec_file: Spec filename or path (e.g. 'cautious_macd_grid.json')

        Returns:
            The parsed SweepSpec (sweep_name defaults to the file stem)
        """
        path = self.resolve_spec_path(spec_file)
        if not path.exists():
            raise FileNotFoundError(f'Sweep spec not found: {path}')

        with open(path, 'r') as f:
            data = without_meta_keys(json.load(f))

        spec = SweepSpec(**data)
        if not spec.sweep_name:
            spec = spec.model_copy(update={'sweep_name': path.stem})
        return spec

    def resolve_spec_path(self, filename: str) -> Path:
        """
        Resolve a sweep spec path.

        Args:
            filename: Its path, or its file name where only one spec has it

        Returns:
            Resolved Path, existing or not
        """
        return find_configuration(filename, self._roots) or SWEEPS_DIR / filename
