"""
FiniexTestingIDE - Config Variant Validator (#674)

A variant names a scenario set as its base. Two refusals hold that, for every kind — the sweep's base
is checked by the same rules as a stress variant's — at each load and where the configuration
directory lists a variant:
- C5: a variant's base is itself a variant — one level only, so the one base a run records covers
  its whole lineage (overlay systems such as Kustomize allow chains; this project chooses not to);
- C6: a variant's base is missing, or is not a scenario set.

What a variant's own file may say, C4 among it, stands in `config_file_validator`.
"""

from pathlib import Path
from typing import Callable, Optional

from python.configuration.config_name_resolver import configuration_name
from python.configuration.optimization_config_loader import OptimizationConfigLoader
from python.framework.config_directory.config_directory_builder import config_kind_of, names_a_base
from python.framework.exceptions.config_conflict_errors import ConfigConflictError
from python.framework.exceptions.config_name_errors import AmbiguousConfigNameError
from python.framework.types.config_directory_types import ConfigConflictId, ConfigKind


def resolve_variant_base(file_name: str, base_name: str, resolve_set: Callable[[str], Path],
                         resolve_sweep: Optional[Callable[[str], Path]] = None) -> Path:
    """
    Find a variant's base scenario set, refusing a base that is a variant (C5) or no scenario set
    (C6).

    Args:
        file_name: The variant file's name
        base_name: The base as the variant names it
        resolve_set: The scenario-set resolver the loader uses for any set a run is given
        resolve_sweep: The sweep-spec resolver, the sweep loader's own when none is given

    Returns:
        The base file's path
    """
    resolve_sweep = resolve_sweep or OptimizationConfigLoader().resolve_spec_path
    try:
        path = resolve_set(base_name)
        # A sweep spec is found where sweep specs are, not where scenario sets are: asked there too,
        # so a sweep named as a base is refused for what it is rather than as missing
        exists = path.exists()
        is_sweep = not exists and names_a_base(resolve_sweep(base_name))
    except AmbiguousConfigNameError as error:
        # By their names, never by the resolver's own text: that gives a file outside the project by
        # its absolute path, and this refusal is served
        names = ', '.join(sorted(configuration_name(match) for match in error.matches))
        raise _refusal(ConfigConflictId.BASE_NAME_AMBIGUOUS, file_name, base_name,
                       f'that is the name of {len(error.matches)} configuration files: {names}. Name '
                       f'the one you mean by its path') from error
    except (OSError, ValueError) as error:
        # A name no file system takes: too long, or with a null byte in it
        raise _refusal(ConfigConflictId.BASE_NOT_FOUND, file_name, base_name,
                       'that cannot be the name of a file') from error
    if is_sweep or names_a_base(path):
        raise _refusal(ConfigConflictId.BASE_IS_A_VARIANT, file_name, base_name,
                       "a variant's base is a scenario set, never another variant")
    if not exists:
        raise _refusal(ConfigConflictId.BASE_NOT_FOUND, file_name, base_name,
                       'no scenario set of that name was found')
    if config_kind_of(path) is not ConfigKind.SCENARIO_SET:
        raise _refusal(ConfigConflictId.BASE_NOT_A_SCENARIO_SET, file_name, base_name,
                       'it is not a scenario set, or cannot be read')
    return path


def _refusal(conflict_id: ConfigConflictId, file_name: str, base_name: str,
             reason: str) -> ConfigConflictError:
    """
    A refusal of a variant's base, in one form for every reason.

    Args:
        conflict_id: Which kind of refusal it is
        file_name: The variant file's name
        base_name: The base as the variant names it
        reason: Why the base is refused

    Returns:
        The refusal
    """
    # A base written as an absolute path is named the way the directory names it
    shown = configuration_name(base_name) if Path(base_name).is_absolute() else base_name
    return ConfigConflictError(conflict_id, f'{file_name} names {shown} as its base — {reason}')
