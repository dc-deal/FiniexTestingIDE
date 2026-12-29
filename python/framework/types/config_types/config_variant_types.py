"""
Configuration variant types (#674).

A variant is a configuration file that names a scenario set as its base and changes only the blocks
its kind allows. The sweep is one kind: its grid writes into each scenario's strategy. The stress
variant is the other: it lays a stress test over every scenario of its base and changes nothing
else. A variant's base is a scenario set, never another variant, so the one base a run records
covers its whole lineage.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Dict, FrozenSet, Literal, Optional

from pydantic import BaseModel, ConfigDict


class VariantKind(StrEnum):
    """What kind of variant a file is, and so which sections of its base it may change."""
    # A parameter sweep: its grid writes into each scenario's strategy
    SWEEP = 'sweep'
    # One backtest of its base under a stress test laid over every scenario
    STRESS_VARIANT = 'stress_variant'

    def allowed_blocks(self) -> FrozenSet[str]:
        """
        The sections of a scenario set a variant of this kind may change.

        Returns:
            Section names of a scenario set's `global` block
        """
        return _ALLOWED_BLOCKS[self]

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return VARIANT_KIND_LABELS[self]

    def spoken_name(self) -> str:
        """
        The kind as a refusal names it.

        Returns:
            The kind in words, e.g. 'stress variant'
        """
        return self.value.replace('_', ' ')


VARIANT_KIND_LABELS: Dict[VariantKind, str] = {
    VariantKind.SWEEP: 'Sweep',
    VariantKind.STRESS_VARIANT: 'Stress variant',
}

# Beside the members they describe, held complete in both directions — every kind declares its
# sections, and the code that applies a kind writes into those sections only — by
# tests/framework/config/test_config_variants.py
_ALLOWED_BLOCKS: Dict[VariantKind, FrozenSet[str]] = {
    VariantKind.SWEEP: frozenset({'strategy_config'}),
    VariantKind.STRESS_VARIANT: frozenset({'stress_test_config'}),
}


class StressVariantSpec(BaseModel):
    """A stress variant file: the scenario set it derives from, and the stress test laid over it."""
    model_config = ConfigDict(extra='forbid')

    variant_kind: Literal[VariantKind.STRESS_VARIANT]
    base_scenario_set: str              # resolved like any scenario set a run is given
    stress_test_config: Dict[str, Any]  # laid over every scenario, above every layer of the base
    description: str = ''


@dataclass(frozen=True)
class VariantBase:
    """The base a variant run derives from, as its rendered document records it."""
    variant_kind: VariantKind
    # The base's file name — never a path, so the record names nothing of one machine
    base_scenario_set: str
    # The base file's content id: the `config_id` a backtest of the base records. None where the
    # file could not be read again
    base_config_id: Optional[str]
    # The id of the base's own rendered document: the `rendered_config_id` a backtest of the base
    # records. None where the base could not be rendered
    base_rendered_config_id: Optional[str]
    # What of the base could not be frozen in the run-config store, and why; empty where all was.
    # The ids above are computed before the store is touched, so a store failure leaves them named
    freeze_failure: str = ''

    def to_document(self) -> Dict[str, Any]:
        """
        The block a rendered document carries for this base.

        Returns:
            Kind, base name and the base's two ids; the freeze failure goes to the run's log only
        """
        return {
            'variant_kind': self.variant_kind.value,
            'base_scenario_set': self.base_scenario_set,
            'base_config_id': self.base_config_id,
            'base_rendered_config_id': self.base_rendered_config_id,
        }
