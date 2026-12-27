"""
FiniexTestingIDE - Config Merge Utilities
Shared deep merge helper for all configuration loaders.
"""

import copy
import dataclasses
import os
from typing import Any, Dict, Optional, Set, Tuple, Type

from pydantic import BaseModel, ValidationError

from python.framework.types.config_types.config_layer_types import (
    ConfigLayer,
    ConfigPath,
    LayeredValues,
    ReplacedValue,
    ReplacedValues,
    ValueLayers,
)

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


def deep_merge(
    base: Dict[str, Any],
    override: Dict[str, Any],
    atomic_keys: Optional[Set[str]] = None,
    list_merge_keys: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Recursively merge override dict into base dict.

    Nested dicts are merged deeply. Atomic keys are replaced entirely. Lists
    whose containing key appears in list_merge_keys are merged element-wise via
    an identifier field (matching entries deep-merged, base-only kept,
    override-only appended). All other values (primitives, plain lists) are
    replaced by override.

    Args:
        base: Base configuration dict
        override: Override dict — takes precedence over base
        atomic_keys: Keys replaced entirely, never deep-merged (e.g. {'balances'})
        list_merge_keys: Maps list-field name → identifier key for element-wise
            merge (e.g. {'brokers': 'broker_type'}). Each override entry in such
            a list must declare its identifier field.

    Returns:
        New merged dict — inputs are not mutated
    """
    result = copy.deepcopy(base)
    _merge_into(result, override, atomic_keys or set(), list_merge_keys or {}, None, None, (), None)
    return result


def base_layer(
    values: Dict[str, Any],
    layer: ConfigLayer,
    atomic_keys: Optional[Set[str]] = None,
    list_merge_keys: Optional[Dict[str, str]] = None,
) -> LayeredValues:
    """
    The bottom layer of a cascade: every value it holds comes from it.

    Args:
        values: What the bottom layer holds
        layer: Which layer it is
        atomic_keys: Keys the cascade replaces entirely — each is one value
        list_merge_keys: Maps list-field name → identifier key for element-wise merge

    Returns:
        A copy of the values, each named with `layer`
    """
    layers: ValueLayers = {}
    _record_leaves(layers, (), values, layer, atomic_keys or set(), list_merge_keys or {})
    return LayeredValues(values=copy.deepcopy(values), value_layers=layers)


def merge_layer(
    base: LayeredValues,
    override: Dict[str, Any],
    layer: ConfigLayer,
    atomic_keys: Optional[Set[str]] = None,
    list_merge_keys: Optional[Dict[str, str]] = None,
) -> LayeredValues:
    """
    Lay one configuration layer over the ones below it — the merge step every loader takes.

    The layer is named so that each merge step says which source it lays; the order of the
    layers per pipeline is declared beside `ConfigLayer`. Every value the override sets is
    recorded as coming from `layer`; a value it replaces loses what it held below, and the value and
    layer it replaced are kept in `replaced`.

    Args:
        base: What the layers below hold, merged, with the layer of each value
        override: The layer laid on top — it wins
        layer: Which layer `override` is
        atomic_keys: Keys replaced entirely, never deep-merged
        list_merge_keys: Maps list-field name → identifier key for element-wise merge

    Returns:
        New merged values and layers — inputs are not mutated
    """
    values = copy.deepcopy(base.values)
    layers = dict(base.value_layers)
    replaced = dict(base.replaced)
    _merge_into(values, override, atomic_keys or set(), list_merge_keys or {}, layers, layer, (), replaced)
    return LayeredValues(values=values, value_layers=layers, replaced=replaced)


def fill_layer(values: Dict[str, Any], defaults: Dict[str, Any], layer: ConfigLayer) -> Dict[str, Any]:
    """
    Fill a layer in UNDER values already merged — the defaults where no file sets a value.

    Args:
        values: The merged values; they win
        defaults: The layer filled in underneath
        layer: Which layer `defaults` is

    Returns:
        New merged dict — inputs are not mutated
    """
    return deep_merge(defaults, values)


def record_layer(
    layers: ValueLayers,
    path: ConfigPath,
    value: Any,
    layer: ConfigLayer,
    atomic_keys: Optional[Set[str]] = None,
    list_merge_keys: Optional[Dict[str, str]] = None,
    replaced: Optional[ReplacedValues] = None,
) -> None:
    """
    Record a value written outside a merge — a sweep's grid value, a seeded default.

    Whatever was recorded at or under `path` is replaced by the leaves of `value`, and so is a
    value recorded above it: a writer that sets a nested path turns what stood on the way into a
    dict. The map is changed in place, so it must be the caller's own — never one several blocks
    share (`merge_layer` always returns a new one).

    Args:
        layers: The block's layers, updated in place
        path: Where the value was written
        value: The value written there
        layer: Which layer wrote it
        atomic_keys: Keys the cascade replaces entirely — each is one value
        list_merge_keys: Maps list-field name → identifier key for element-wise merge
        replaced: The block's replaced values, updated in place where given: a value written
            outside a merge replaced nothing a merge step could name, so what was kept at or
            under `path` goes
    """
    for depth in range(1, len(path)):
        layers.pop(path[:depth], None)
        if replaced is not None:
            replaced.pop(path[:depth], None)
    _forget_under(layers, path)
    if replaced is not None:
        _forget_under(replaced, path)
    _record_leaves(layers, path, value, layer, atomic_keys or set(), list_merge_keys or {})


def trace_layers(
    values: Dict[str, Any],
    file_layers: ValueLayers,
    prefix: ConfigPath,
    order: Tuple[ConfigLayer, ...],
    atomic_keys: Optional[Set[str]] = None,
    file_replaced: Optional[ReplacedValues] = None,
) -> LayeredValues:
    """
    Name the layer of each value of a block that a model built from a configuration file.

    The model holds a value for every field; a value the file sets under `prefix` takes the file's
    layer, one the file does not set takes the bottom layer of `order` — the model's default. An
    atomic key takes the highest layer of anything the file sets under it. An empty dict the file
    sets above a value the model fills in claims none of it: the file set nothing there.

    Args:
        values: The block as the model dumps it
        file_layers: Which layer set each value of the whole file
        prefix: Where the block stands in the file
        order: The block's layers, bottom up; the first is the model's default
        atomic_keys: Keys the cascade replaces entirely — each is one value
        file_replaced: What a merge step replaced under the file's values — the workspace twin
            over the shipped file, or a cascade's steps — by the path in the whole file; kept for
            the block's values it names

    Returns:
        A copy of the values with the layer of each, and what the file's read replaced under them
    """
    in_block = {path[len(prefix):]: layer for path, layer in file_layers.items()
                if path[:len(prefix)] == prefix}
    leaves: ValueLayers = {}
    _record_leaves(leaves, (), values, order[0], atomic_keys or set(), {})
    layers: ValueLayers = {}
    for path in leaves:
        found = [layer for file_path, layer in in_block.items() if file_path[:len(path)] == path]
        layers[path] = max(found, key=order.index) if found else order[0]
    replaced = {path[len(prefix):]: entry for path, entry in (file_replaced or {}).items()
                if path[:len(prefix)] == prefix and path[len(prefix):] in layers}
    return LayeredValues(values=copy.deepcopy(values), value_layers=layers, replaced=replaced)


def _merge_into(
    result: Dict[str, Any],
    override: Dict[str, Any],
    atomic_keys: Set[str],
    list_merge_keys: Dict[str, str],
    layers: Optional[ValueLayers],
    layer: Optional[ConfigLayer],
    path: ConfigPath,
    replaced: Optional[ReplacedValues],
) -> None:
    """
    The one merge walk: lay override into result in place, and record the layer of every value it
    sets, and the value and layer each one wrote over, when a layer map is given.

    Args:
        result: The merged values so far — a copy the walk may change
        override: The layer laid on top
        atomic_keys: Keys replaced entirely
        list_merge_keys: Maps list-field name → identifier key for element-wise merge
        layers: The layer map to record into; None to merge values only
        layer: Which layer `override` is; None with `layers` None
        path: Where `result` stands in its block
        replaced: The replaced values to record into; None with `layers` None
    """
    for key, override_value in override.items():
        key_path = path + (key,)
        if key in atomic_keys:
            previous = result.get(key)
            result[key] = copy.deepcopy(override_value)
            _replaced(layers, key_path, override_value, layer, atomic_keys, list_merge_keys, replaced, previous)
        elif (
            key in list_merge_keys
            and key in result
            and isinstance(result[key], list)
            and isinstance(override_value, list)
        ):
            result[key] = _merge_lists_by_key(
                result[key], override_value, list_merge_keys[key], atomic_keys, list_merge_keys,
                layers, layer, key_path, replaced
            )
        elif key in result and isinstance(result[key], dict) and isinstance(override_value, dict):
            if layers is not None and override_value:
                # A dict that was empty was one value of its own; it now holds values
                layers.pop(key_path, None)
                replaced.pop(key_path, None)
            _merge_into(result[key], override_value, atomic_keys, list_merge_keys, layers, layer, key_path,
                        replaced)
        else:
            previous = result.get(key)
            result[key] = copy.deepcopy(override_value)
            _replaced(layers, key_path, override_value, layer, atomic_keys, list_merge_keys, replaced, previous)


def _merge_lists_by_key(
    base_list: list,
    override_list: list,
    id_key: str,
    atomic_keys: Set[str],
    list_merge_keys: Dict[str, str],
    layers: Optional[ValueLayers],
    layer: Optional[ConfigLayer],
    path: ConfigPath,
    replaced: Optional[ReplacedValues],
) -> list:
    """
    Merge two lists of dicts element-wise by an identifier field.

    Entries are matched by id_key value. Matching entries are deep-merged,
    base-only entries are preserved in their original order, override-only
    entries are appended at the end.

    Args:
        base_list: List from base config
        override_list: List from override
        id_key: Field name used to match entries (e.g. 'broker_type')
        atomic_keys: Forwarded to nested merges
        list_merge_keys: Forwarded to nested merges
        layers: The layer map to record into; None to merge values only
        layer: Which layer the override list is
        path: Where the list stands in its block
        replaced: The replaced values to record into; None with `layers` None

    Returns:
        New merged list of dicts
    """
    by_id: Dict[Any, Dict[str, Any]] = {entry[id_key]: copy.deepcopy(entry) for entry in base_list}

    for override_entry in override_list:
        if id_key not in override_entry:
            raise ValueError(
                f"List-merge override entry missing required '{id_key}' identifier — "
                f"each entry in a list-merge field must declare its identifier"
            )
        entry_id = override_entry[id_key]
        entry_path = path + (str(entry_id),)
        if entry_id in by_id:
            _merge_into(by_id[entry_id], override_entry, atomic_keys, list_merge_keys, layers, layer, entry_path,
                        replaced)
            if replaced is not None:
                # The identifier names the entry; laying it again replaces nothing
                replaced.pop(entry_path + (id_key,), None)
        else:
            by_id[entry_id] = copy.deepcopy(override_entry)
            _replaced(layers, entry_path, override_entry, layer, atomic_keys, list_merge_keys, replaced, None)

    return list(by_id.values())


def _replaced(
    layers: Optional[ValueLayers],
    path: ConfigPath,
    value: Any,
    layer: Optional[ConfigLayer],
    atomic_keys: Set[str],
    list_merge_keys: Dict[str, str],
    replaced: Optional[ReplacedValues],
    previous: Any,
) -> None:
    """
    Record a value the walk wrote whole: what stood at or under its path is gone. Where one value
    replaced one value, the value and layer it wrote over are kept.

    Args:
        layers: The layer map; None when the walk merges values only
        path: Where the value was written
        value: The value written
        layer: Which layer wrote it
        atomic_keys: Keys replaced entirely
        list_merge_keys: Maps list-field name → identifier key
        replaced: The replaced values; None when the walk merges values only
        previous: What stood at the path before the write; ignored where no one value stood there
    """
    if layers is None:
        return
    previous_layer = layers.get(path)
    _forget_under(layers, path)
    _forget_under(replaced, path)
    _record_leaves(layers, path, value, layer, atomic_keys, list_merge_keys)
    if previous_layer is not None and path in layers:
        replaced[path] = ReplacedValue(layer=previous_layer, value=copy.deepcopy(previous))


def _forget_under(layers: Dict[ConfigPath, Any], path: ConfigPath) -> None:
    """
    Drop what is recorded at a path and under it.

    Args:
        layers: A map by path — the layer map or the replaced values — changed in place
        path: The path whose subtree is replaced
    """
    for recorded in [p for p in layers if p[:len(path)] == path]:
        del layers[recorded]


def _record_leaves(
    layers: ValueLayers,
    path: ConfigPath,
    value: Any,
    layer: ConfigLayer,
    atomic_keys: Set[str],
    list_merge_keys: Dict[str, str],
) -> None:
    """
    Record one layer for every value under a path, by the leaf rule.

    A leaf is a value that is no dict, a list, an empty dict, or the whole value of an atomic key;
    an entry of a list merged by an identifier is addressed by that identifier.

    Args:
        layers: The layer map, changed in place
        path: Where `value` stands
        value: The value to record
        layer: The layer that set it
        atomic_keys: Keys replaced entirely — each is one leaf
        list_merge_keys: Maps list-field name → identifier key
    """
    key = path[-1] if path else None
    if key in atomic_keys:
        layers[path] = layer
    elif isinstance(value, dict) and (value or not path):
        # An empty dict is one value; an empty block holds none
        for child_key, child in value.items():
            _record_leaves(layers, path + (child_key,), child, layer, atomic_keys, list_merge_keys)
    elif (
        key in list_merge_keys
        and isinstance(value, list)
        and value
        and all(isinstance(entry, dict) and list_merge_keys[key] in entry for entry in value)
    ):
        for entry in value:
            _record_leaves(layers, path + (str(entry[list_merge_keys[key]]),), entry, layer,
                           atomic_keys, list_merge_keys)
    else:
        layers[path] = layer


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

    Args:
        location: Human-readable path (e.g. 'global.execution_config')
        config: Raw config dict to inspect
        known: Set of valid key names for this section
    """
    unknown = {key for key in config if key not in known and not is_meta_key(key)}
    if unknown:
        raise ValueError(f'Unknown keys in {location}: {unknown} — check for typos or add to known keys')


def without_meta_keys(config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Drop the documentation-only keys a config section is allowed to carry.

    `check_unknown_keys` deliberately lets `_comment` through — it is how a config file
    explains itself. A loader that then hands the raw dict to a model must not pass it on:
    a Pydantic model ignores the extra key, but a DATACLASS raises a bare TypeError naming
    an argument the operator never thinks of as one.

    Args:
        config: A raw config section

    Returns:
        A copy without the meta keys
    """
    return {k: v for k, v in config.items() if not is_meta_key(k)}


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
