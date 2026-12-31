"""
FiniexTestingIDE - Config Check Utilities
The checks every configuration loader needs, with or without a cascade: whether the workspace is
isolated, which keys are documentation, unknown keys before a merge and types after it. The merge walk
itself is python/configuration/cascade/config_merge_walk.py.
"""

import dataclasses
import os
from typing import Any, Dict, Type

from pydantic import BaseModel, ValidationError

from python.framework.exceptions.config_conflict_errors import ConfigConflictError
from python.framework.types.config_directory_types import ConfigConflictId

_CONFIG_ISOLATION_ENV: str = 'FINIEX_CONFIG_ISOLATION'


def is_config_isolation_active() -> bool:
    """
    Returns True when user_configs/ overrides must be skipped.

    Tests must be deterministic across developers — the test runner's
    conftest.py sets FINIEX_CONFIG_ISOLATION=1 at session start so no
    loader pulls in personal workspace overrides during pytest.

    Production runs leave the env var unset and the normal cascade
    (base config → user_configs/* override) applies as designed.

    Returns:
        True if the env var FINIEX_CONFIG_ISOLATION is set to a truthy value
    """
    return os.environ.get(_CONFIG_ISOLATION_ENV, '').lower() in ('1', 'true', 'yes')


# Keys allowed in any config section — JSON documentation convention. A PREFIX rather than
# one name, because a section with several settings can explain only one of them with a single
# `_comment`, and the suffixed form (`_comment_render_timeframes`) had already grown twice in
# the tracked configs to work around exactly that. Blessing the shape it took is better than a
# whitelist that two existing keys already fall outside of.
_CONFIG_META_PREFIX = '_comment'


def is_meta_key(key: str) -> bool:
    """
    Whether a config key is documentation rather than a setting.

    Args:
        key: The key as it appears in the JSON

    Returns:
        True for `_comment` and any `_comment_<what>` variant
    """
    return key.startswith(_CONFIG_META_PREFIX)


def allowlist_from(schema: type) -> frozenset:
    """
    The keys a config section may carry: the field names of the schema that holds its defaults.

    Derived rather than listed, so a field added to the schema is accepted in the section
    without a second list to extend.

    Args:
        schema: A Pydantic model or a dataclass

    Returns:
        Its field names
    """
    if hasattr(schema, 'model_fields'):
        return frozenset(schema.model_fields.keys())
    return frozenset(f.name for f in dataclasses.fields(schema))


def check_unknown_keys(
    location: str,
    config: Dict[str, Any],
    known: frozenset,
) -> None:
    """
    Raise if config contains keys absent from the known set.

    Used by config loaders before deep_merge to detect typos with full
    level provenance (global vs. per-scenario, section name).
    Hard fail — unknown keys indicate a structural misconfiguration.
    Meta keys (`_comment`, `_comment_<what>`) are universally allowed.
    A section that is no object is refused too: its characters or entries are not keys.

    Args:
        location: Human-readable path (e.g. 'global.execution_config')
        config: Raw config dict to inspect
        known: Set of valid key names for this section
    """
    if not isinstance(config, dict):
        raise ConfigConflictError(ConfigConflictId.MALFORMED_SECTION, f'{location} is not an object')
    unknown = sorted(key for key in config if key not in known and not is_meta_key(key))
    if unknown:
        raise ConfigConflictError(
            ConfigConflictId.UNKNOWN_KEY,
            f"Unknown keys in {location}: {', '.join(unknown)} — check for typos or add to known keys")


def without_meta_keys(config: Any) -> Any:
    """
    Drop the documentation-only keys a configuration may carry, at every depth and inside lists.

    `_comment` is how a config file explains itself, and it is no value: a strict model refuses
    it, a dataclass raises a bare TypeError on it, and in a rendered configuration it would give
    two runs with equal settings two ids. A loader drops the comments once, right after it read
    the file; the frozen copy of the file keeps them.

    Args:
        config: A raw configuration, one section of it, or one value below it

    Returns:
        A copy of a dict or a list without the meta keys; any other value as it is
    """
    if isinstance(config, dict):
        return {key: without_meta_keys(value) for key, value in config.items() if not is_meta_key(key)}
    if isinstance(config, list):
        return [without_meta_keys(item) for item in config]
    return config


def validate_merged_config(
    model_class: Type[BaseModel],
    config: Dict[str, Any],
    location: str,
) -> None:
    """
    Validate a merged config dict against a Pydantic model.

    Used by config loaders after deep_merge to catch type errors with full
    level provenance. Hard fail — wrong value types indicate misconfiguration.

    Args:
        model_class: Pydantic model class to validate against
        config: Merged config dict
        location: Human-readable path for error messages (e.g. 'execution_config[my_scenario]')
    """
    if not config:
        return
    try:
        model_class.model_validate(config)
    except ValidationError as e:
        raise ValueError(f'Type error in {location}: {e}') from e
