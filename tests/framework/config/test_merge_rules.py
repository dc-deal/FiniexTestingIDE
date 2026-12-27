"""
Merge Rules — How Each Configuration's Keys Are Laid over One Another (#674)

Every cascade unit declares the merge rule of its keys in one table, `MERGE_RULES`. These tests hold
each table to the models behind its configuration in both directions: a free mapping or a list
without a rule fails, and so does a rule that names no such field. The merge finds a key by its name,
so a rule that changes the merge must name a key that stands in one place only.
"""

import dataclasses
import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from types import UnionType
from typing import (
    Any,
    Dict,
    List,
    Literal,
    NamedTuple,
    Optional,
    Tuple,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

import pytest
from pydantic import BaseModel

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.cascade import (
    app_config_cascade,
    autotrader_cascade,
    backtest_cascade,
    market_cascade,
)
from python.configuration.cascade.config_merge_walk import atomic_names, deep_merge
from python.configuration.config_file_loader import ConfigFileLoader
from python.framework.types.autotrader_types.autotrader_config_types import AutoTraderConfig
from python.framework.types.config_types.app_config_types import AppConfig
from python.framework.types.config_types.autotrader_defaults_config_types import OrderGuardDefaults
from python.framework.types.config_types.backtesting_config_types import (
    DefaultScenarioExecutionConfig,
    TradeSimulatorDefaults,
)
from python.framework.types.config_types.config_layer_types import (
    AUTOTRADER_LAYERS,
    BACKTEST_BLOCK_LAYERS,
    BROKER_LAYERS,
    RENDERED_SET_SECTION_LAYERS,
    ConfigLayer,
    ConfigPath,
    MergeByKey,
    MergeRule,
    MergeRules,
)
from python.framework.types.config_types.market_config_types import MarketConfigModel
from python.framework.types.trading_env_types.stress_test_types import StressTestConfig

# The model behind each block of a scenario; a strategy is a free mapping, its parameters are
# declared by its components
_BACKTEST_BLOCKS: Dict[str, Any] = {
    'execution_config': DefaultScenarioExecutionConfig,
    'trade_simulator_config': TradeSimulatorDefaults,
    'strategy_config': Dict[str, Any],
    'stress_test_config': StressTestConfig,
    'order_guard_config': OrderGuardDefaults,
}


# A field of one of these holds one value; the merge replaces it and asks no rule
_SINGLE_VALUES = (str, int, float, bool, date, datetime, Path, Enum)


class _Shape(Enum):
    """What kind of value a field holds, as far as the merge cares."""
    MAPPING = 'mapping'
    LIST = 'list'


class _Field(NamedTuple):
    """One free field: what it holds, and the model of its entries where they have one."""
    shape: _Shape
    entry_model: Optional[type]


def _fields_of(model: Any) -> Optional[Dict[str, Any]]:
    """
    The fields of a pydantic model or a dataclass, with their types.

    Args:
        model: The type

    Returns:
        Field name → annotation; None for a type that is neither
    """
    if isinstance(model, type) and issubclass(model, BaseModel):
        return {name: field.annotation for name, field in model.model_fields.items()}
    if isinstance(model, type) and dataclasses.is_dataclass(model):
        hints = get_type_hints(model)
        return {field.name: hints[field.name] for field in dataclasses.fields(model)}
    return None


def _members(annotation: Any) -> List[Any]:
    """
    A type's alternatives: the members of a union, or the type alone.

    Args:
        annotation: The type

    Returns:
        The alternatives, None left out
    """
    if get_origin(annotation) in (Union, UnionType):
        return [member for arg in get_args(annotation) if arg is not type(None) for member in _members(arg)]
    return [annotation]


def _holds_one_value(annotation: Any) -> bool:
    """
    Whether a field of this type holds one value the merge replaces.

    Args:
        annotation: The type, a union already taken apart

    Returns:
        True for a plain value, an enum or a literal
    """
    if get_origin(annotation) is Literal:
        return True
    return isinstance(annotation, type) and issubclass(annotation, _SINGLE_VALUES)


def _walk(name_types: Dict[str, Any], rules: MergeRules, path: ConfigPath = ()) -> Tuple[
        Dict[ConfigPath, _Field], List[ConfigPath]]:
    """
    The free fields of a configuration, and every key it declares.

    The walk goes where the merge goes: into a model, into the entries of a mapping and of a list
    merged by key. An entry has no key of its own in a path.

    Args:
        name_types: The fields to walk, with their types
        rules: The configuration's table, which says where the merge opens a list
        path: Where they stand

    Returns:
        Each free mapping and list by its path, and the path of every key
    """
    free: Dict[ConfigPath, _Field] = {}
    keys: List[ConfigPath] = []
    for name, annotation in name_types.items():
        here = path + (name,)
        keys.append(here)
        for member in _members(annotation):
            origin, args = get_origin(member) or member, get_args(member)
            inner = member
            if origin is dict:
                inner = args[1] if args else None
                free[here] = _Field(_Shape.MAPPING, inner if _fields_of(inner) else None)
            elif origin in (list, tuple, set, frozenset):
                entry = args[0] if args else None
                free[here] = _Field(_Shape.LIST, entry if _fields_of(entry) else None)
                inner = entry if isinstance(rules.get(here), MergeByKey) else None
            else:
                assert _fields_of(member) or _holds_one_value(member), (
                    f'{here}: the walk cannot tell whether {member} is a free mapping or a list')
            below = _fields_of(inner)
            if below:
                deeper, deeper_keys = _walk(below, rules, here)
                free.update(deeper)
                keys.extend(deeper_keys)
    return free, keys


def _profile_fields() -> Dict[str, Any]:
    """
    The fields a profile may set.

    Returns:
        The session configuration's fields without the ones that record where it came from
    """
    return {name: annotation for name, annotation in _fields_of(AutoTraderConfig).items()
            if name not in AutoTraderConfig.SOURCE_PROVENANCE}


_CONFIGURATIONS = {
    'backtest': (_BACKTEST_BLOCKS, backtest_cascade.MERGE_RULES),
    'profile': (_profile_fields(), autotrader_cascade.MERGE_RULES),
    'market': (_fields_of(MarketConfigModel), market_cascade.MERGE_RULES),
    'app_config': (_fields_of(AppConfig), app_config_cascade.MERGE_RULES),
}
_each_configuration = pytest.mark.parametrize('fields, rules', _CONFIGURATIONS.values(), ids=_CONFIGURATIONS.keys())


class TestEveryTableIsComplete:

    def test_the_backtest_models_cover_every_block(self):
        assert set(_BACKTEST_BLOCKS) == set(BACKTEST_BLOCK_LAYERS)

    @_each_configuration
    def test_every_free_field_has_a_rule_and_every_rule_a_field(self, fields, rules):
        free, _ = _walk(fields, rules)
        assert free, 'the walk found no free field — it is not reading the model'
        assert set(free) - set(rules) == set(), 'a free mapping or a list without a merge rule'
        assert set(rules) - set(free) == set(), 'a merge rule that names no free mapping or list'

    @_each_configuration
    def test_a_rule_fits_what_its_field_holds(self, fields, rules):
        free, _ = _walk(fields, rules)
        for path, rule in rules.items():
            if isinstance(rule, MergeByKey) or rule is MergeRule.WHOLE_LIST:
                assert free[path].shape is _Shape.LIST, path
            else:
                assert free[path].shape is _Shape.MAPPING, path
            if isinstance(rule, MergeByKey):
                assert rule.identifier in _fields_of(free[path].entry_model), path

    @_each_configuration
    def test_a_rule_that_changes_the_merge_names_one_key_only(self, fields, rules):
        _, keys = _walk(fields, rules)
        for path, rule in rules.items():
            if rule is MergeRule.ATOMIC or isinstance(rule, MergeByKey):
                assert [key for key in keys if key[-1] == path[-1]] == [path]

    def test_a_key_in_several_tables_has_one_rule(self):
        by_name: Dict[str, set] = {}
        for _, rules in _CONFIGURATIONS.values():
            for path, rule in rules.items():
                by_name.setdefault(path[-1], set()).add(rule)
        assert {name: found for name, found in by_name.items() if len(found) > 1} == {}

    def test_the_walk_sees_a_new_free_field(self):
        @dataclasses.dataclass
        class Grown:
            names: Optional[List[str]] = None
            limits: Optional[Dict[str, float]] = None

        free, _ = _walk(_fields_of(Grown), {})
        assert free == {('limits',): _Field(_Shape.MAPPING, None), ('names',): _Field(_Shape.LIST, None)}


    @pytest.mark.parametrize('annotation', [Any, Mapping[str, float], Sequence[str], Optional[Any]])
    def test_a_type_the_walk_cannot_place_fails(self, annotation):
        with pytest.raises(AssertionError, match='cannot tell'):
            _walk({'limits': annotation}, {})


class TestTheUnitsNameTheirLayers:

    def test_each_unit_names_the_order_its_records_use(self):
        assert backtest_cascade.LAYERS is BACKTEST_BLOCK_LAYERS
        assert autotrader_cascade.LAYERS is AUTOTRADER_LAYERS
        assert market_cascade.LAYERS is BROKER_LAYERS
        assert app_config_cascade.LAYERS is RENDERED_SET_SECTION_LAYERS['backtesting']


class TestTheRulesReachTheMerge:

    def test_only_a_mapping_replaced_whole_is_matched_by_name(self):
        rules = {('a', 'balances'): MergeRule.ATOMIC, ('b', 'events'): MergeRule.WHOLE_LIST,
                 ('c',): MergeRule.DEEP, ('d',): MergeByKey('id')}
        assert atomic_names(rules) == {'balances'}
        assert atomic_names(None) == frozenset()

    def test_a_list_rule_leaves_a_mapping_of_the_same_name_deep(self):
        rules = {('stress', 'events'): MergeRule.WHOLE_LIST}
        merged = deep_merge({'stress': {'events': [1, 2]}, 'strategy': {'events': {'a': 1, 'b': 2}}},
                            {'stress': {'events': [3]}, 'strategy': {'events': {'b': 9}}}, rules)
        assert merged == {'stress': {'events': [3]}, 'strategy': {'events': {'a': 1, 'b': 9}}}

    def test_workspace_balances_replace_the_shipped_ones(self, tmp_path, monkeypatch):
        shipped = json.loads(Path(ConfigFileLoader._config_path).read_text(encoding='utf-8'))
        shipped['backtesting']['default_trade_simulator_config']['balances'] = {'USD': 100.0}
        (tmp_path / 'shipped.json').write_text(json.dumps(shipped))
        (tmp_path / 'twin.json').write_text(json.dumps(
            {'backtesting': {'default_trade_simulator_config': {'balances': {'EUR': 5.0}}}}))
        monkeypatch.setattr('python.configuration.workspace_twin_reader.is_config_isolation_active', lambda: False)
        monkeypatch.setattr('python.configuration.config_file_loader.workspace_path',
                            lambda _: tmp_path / 'twin.json')
        monkeypatch.setattr(ConfigFileLoader, '_config_path', str(tmp_path / 'shipped.json'))
        monkeypatch.setattr(ConfigFileLoader, '_config', None)
        monkeypatch.setattr(ConfigFileLoader, '_value_layers', {})
        monkeypatch.setattr(ConfigFileLoader, '_replaced_values', {})

        defaults = AppConfigManager().get_trade_simulator_defaults_layered(backtest_cascade.MERGE_RULES)

        assert defaults.values['balances'] == {'EUR': 5.0}
        assert defaults.value_layers[('balances',)] is ConfigLayer.APP_CONFIG_WORKSPACE
        assert defaults.replaced[('balances',)].value == {'USD': 100.0}
