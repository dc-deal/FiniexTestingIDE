"""
FiniexTestingIDE - Config Variant Validator (#674)

A variant names a scenario set as its base and changes only the sections its kind allows. Three
refusals hold that, once per load, for every kind — the sweep's base is checked by the same rules
as a stress variant's:
- C4: a variant changes a section its kind does not allow;
- C5: a variant's base is itself a variant — one level only, so the one base a run records covers
  its whole lineage (overlay systems such as Kustomize allow chains; this project chooses not to);
- C6: a variant's base is missing, or is not a scenario set.
"""

from pathlib import Path
from typing import Any, Callable, Dict

from python.configuration.optimization_config_loader import OptimizationConfigLoader
from python.framework.config_directory.config_directory_builder import config_kind_of, names_a_base
from python.framework.constants.scenario_set_constants import (
    SCENARIO_SET_GLOBAL_SECTIONS,
    VARIANT_KIND_KEY,
)
from python.framework.exceptions.config_name_errors import AmbiguousConfigNameError
from python.framework.types.config_directory_types import ConfigKind
from python.framework.types.config_types.config_variant_types import VariantKind


def declared_variant_kind(document: Dict[str, Any], file_name: str) -> VariantKind:
    """
    The kind a variant file declares — a sweep where it declares none, as a sweep spec never did.

    Args:
        document: The variant file's JSON
        file_name: Its name, for the refusal

    Returns:
        The declared kind
    """
    declared = document.get(VARIANT_KIND_KEY)
    if declared is None:
        return VariantKind.SWEEP
    try:
        return VariantKind(declared)
    except ValueError:
        raise ValueError(
            f"{file_name}: {VARIANT_KIND_KEY} '{declared}' is not one of: "
            f'{[kind.value for kind in VariantKind]}') from None


def refuse_disallowed_blocks(file_name: str, kind: VariantKind, document: Dict[str, Any]) -> None:
    """
    Refuse a variant that changes a section its kind does not allow (C4).

    Only the sections a scenario set cascades are judged here; any other unknown key is the unknown-
    key check's to refuse.

    Args:
        file_name: The variant file's name
        kind: Its kind
        document: Its JSON
    """
    allowed = kind.allowed_blocks()
    changed = sorted(key for key in document
                     if key in SCENARIO_SET_GLOBAL_SECTIONS and key not in allowed)
    if changed:
        raise ValueError(
            f'{file_name} ({kind.value}) changes {", ".join(changed)} — a {kind.spoken_name()} may '
            f'change {", ".join(sorted(allowed))} only')


def resolve_variant_base(file_name: str, base_name: str, resolve_set: Callable[[str], Path]) -> Path:
    """
    Find a variant's base scenario set, refusing a base that is a variant (C5) or no scenario set
    (C6).

    Args:
        file_name: The variant file's name
        base_name: The base as the variant names it
        resolve_set: The scenario-set resolver the loader uses for any set a run is given

    Returns:
        The base file's path
    """
    try:
        path = resolve_set(base_name)
        # A sweep spec is found where sweep specs are, not where scenario sets are: asked there too,
        # so a sweep named as a base is refused for what it is rather than as missing
        is_sweep = not path.exists() and names_a_base(
            OptimizationConfigLoader().resolve_spec_path(base_name))
    except AmbiguousConfigNameError as error:
        raise ValueError(_refusal(file_name, base_name, str(error))) from error
    if not path.exists():
        if is_sweep:
            raise ValueError(_refusal(file_name, base_name,
                                      "a variant's base is a scenario set, never another variant"))
        raise ValueError(_refusal(file_name, base_name, 'no scenario set of that name was found'))
    if names_a_base(path):
        raise ValueError(_refusal(file_name, base_name,
                                  "a variant's base is a scenario set, never another variant"))
    if config_kind_of(path) is not ConfigKind.SCENARIO_SET:
        raise ValueError(_refusal(file_name, base_name, 'it is not a scenario set'))
    return path


def _refusal(file_name: str, base_name: str, reason: str) -> str:
    """
    A refusal of a variant's base, in one form for every reason.

    Args:
        file_name: The variant file's name
        base_name: The base as the variant names it
        reason: Why the base is refused

    Returns:
        The refusal's text
    """
    return f'{file_name} names {base_name} as its base — {reason}'
