"""
Configuration Layers — Every Merge Step Names Its Layer (#674)

A value of a run's configuration comes from one of the layers `ConfigLayer` declares, and each
pipeline lays them in the order its list declares. That holds only while every merge step in the
code says which layer it lays, so this walk reads `python/` and holds the code to the lists: no
merge outside the named steps, every layer named somewhere, the cascade's steps in their block's
order, and the workspace layers exactly the ones a twin read lays.
"""

import ast
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import pytest

from python.framework.types.config_types.config_layer_types import (
    AUTOTRADER_LAYERS,
    BACKTEST_BLOCK_LAYERS,
    BROKER_LAYERS,
    RENDERED_SET_SECTION_LAYERS,
    SESSION_SECTION_LAYERS,
    ConfigLayer,
)
from python.framework.types.config_types.config_variant_types import VariantKind

_PYTHON_ROOT = Path(__file__).resolve().parents[3] / 'python'

# The two modules that may call deep_merge themselves: the merge walk, and the twin reader
# for the files that are no layer of a run's configuration
_MERGE_WALK = 'configuration/cascade/config_merge_walk.py'
_TWIN_READER = 'configuration/workspace_twin_reader.py'

# The steps that lay a layer without the merge walk, each with the layer it lays and why it
# names none of them. The list may only shrink: a new step goes through base_layer, merge_layer,
# fill_layer or record_layer.
_WRITERS_WITHOUT_DEEP_MERGE: Dict[Tuple[str, str], ConfigLayer] = {
    # A worker's or a decision logic's parameter schema fills what its configuration leaves out
    ('framework/validators/parameter_validator.py', 'apply_defaults'): ConfigLayer.CODE_DEFAULT,
}

# The twin reads of files that are no layer of a run's configuration: they read without layers.
# Where a run depends on one, its run header freezes the file's content, the twin's changes
# included (the composite definition's `composite_definition_id`).
_TWIN_READS_WITHOUT_LAYERS: Set[Tuple[str, str]] = {
    # How a run's composite key is classified — frozen in the run header
    ('configuration/composite_definition_manager.py', 'CompositeDefinitionManager._read'),
    # The import's package services
    ('configuration/data_collector_config_manager.py', 'DataCollectorConfigManager._load'),
    ('configuration/sentiment_config_manager.py', 'SentimentConfigManager._load'),
    # Where the archive's data came from
    ('configuration/data_origin_registry.py', 'DataOriginRegistry._read'),
    # The tools beside the runs: discoveries, the scenario generator, the import, the test runner
    ('configuration/discoveries_config_loader.py', 'DiscoveriesConfigLoader._load'),
    ('configuration/generator_config_loader.py', 'GeneratorConfigLoader._load'),
    ('configuration/import_config_loader.py', 'ImportConfigFileLoader._load'),
    ('configuration/test_config_loader.py', 'TestConfigLoader._load'),
}

# The cascade's methods, one per block, and the AutoTrader profile's cascade, whose functions stand
# in the order of the layers they lay
_CASCADE_MODULE = 'configuration/cascade/backtest_cascade.py'
_CASCADE_CLASS = 'BacktestCascade'
_AUTOTRADER_CASCADE = 'configuration/cascade/autotrader_cascade.py'

# Every layer's value: a run's frozen layers document and a carry-over check's origins store them,
# so they never move (#674)
_STORED_VALUES = {
    ConfigLayer.CODE_DEFAULT: 'code_default',
    ConfigLayer.APP_CONFIG: 'app_config',
    ConfigLayer.APP_CONFIG_WORKSPACE: 'app_config_workspace',
    ConfigLayer.MARKET_CONFIG: 'market_config',
    ConfigLayer.MARKET_CONFIG_WORKSPACE: 'market_config_workspace',
    ConfigLayer.SCENARIO_SET: 'scenario_set',
    ConfigLayer.SCENARIO_SET_GLOBAL: 'scenario_set_global',
    ConfigLayer.SCENARIO: 'scenario',
    ConfigLayer.VARIANT: 'variant',
    ConfigLayer.PROFILE: 'profile',
    ConfigLayer.RESOLVED: 'resolved',
    ConfigLayer.COMMAND_LINE: 'command_line',
}


class _Call:
    """
    One call the walk found.

    Args:
        module: The module's path under python/
        scope: The enclosing function, qualified by its class
        line: The call's line
        name: The called function's name
        node: The call
    """

    def __init__(self, module: str, scope: str, line: int, name: str, node: ast.Call):
        self.module = module
        self.scope = scope
        self.line = line
        self.name = name
        self.node = node

    def where(self) -> str:
        """
        The call's place, for a failure message.

        Returns:
            module:line in scope
        """
        return f'python/{self.module}:{self.line} in {self.scope or "the module"}'


def _called_name(node: ast.Call) -> Optional[str]:
    """
    The name a call calls, bare or as an attribute.

    Args:
        node: The call

    Returns:
        The name, or None for a call of anything else
    """
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _walk_calls() -> Tuple[List[_Call], Dict[str, Set[str]]]:
    """
    Every call in python/, with its enclosing function, and the functions each module defines.

    Returns:
        The calls, and per module the qualified names of its functions
    """
    calls: List[_Call] = []
    defined: Dict[str, Set[str]] = {}

    def visit(node: ast.AST, module: str, stack: List[str]) -> None:
        for child in ast.iter_child_nodes(node):
            scope = stack
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                scope = stack + [child.name]
                if not isinstance(child, ast.ClassDef):
                    defined.setdefault(module, set()).add('.'.join(scope))
            if isinstance(child, ast.Call):
                name = _called_name(child)
                if name is not None:
                    calls.append(_Call(module, '.'.join(stack), child.lineno, name, child))
            visit(child, module, scope)

    for path in sorted(_PYTHON_ROOT.rglob('*.py')):
        module = path.relative_to(_PYTHON_ROOT).as_posix()
        visit(ast.parse(path.read_text(encoding='utf-8')), module, [])
    return calls, defined


_CALLS, _DEFINED = _walk_calls()


def _argument(call: _Call, position: int, keyword: str) -> Optional[ast.AST]:
    """
    One argument of a call, given by position or by keyword.

    Args:
        call: The call
        position: Its position
        keyword: Its keyword

    Returns:
        The argument's expression, or None when the call does not pass it
    """
    if len(call.node.args) > position:
        return call.node.args[position]
    for passed in call.node.keywords:
        if passed.arg == keyword:
            return passed.value
    return None


def _layer_named(node: Optional[ast.AST]) -> Optional[ConfigLayer]:
    """
    The layer an expression names as `ConfigLayer.<MEMBER>`.

    Args:
        node: The expression

    Returns:
        The member, or None for any other expression
    """
    if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == 'ConfigLayer' and node.attr in ConfigLayer.__members__):
        return ConfigLayer[node.attr]
    return None


# The merge walk's steps that name a layer, with the position of their `layer` argument
_STEP_LAYER_POSITION: Dict[str, int] = {'base_layer': 1, 'merge_layer': 2, 'fill_layer': 2, 'record_layer': 3}


def _layer_steps() -> List[Tuple[_Call, ConfigLayer]]:
    """
    Every call of a step that names its layer, outside the twin reader, with the layer it names.

    Returns:
        The calls and their layers
    """
    steps = []
    for call in _CALLS:
        if call.name not in _STEP_LAYER_POSITION or call.module == _TWIN_READER:
            continue
        if call.module == _MERGE_WALK and call.scope in _STEP_LAYER_POSITION:
            continue
        layer = _layer_named(_argument(call, _STEP_LAYER_POSITION[call.name], 'layer'))
        assert layer is not None, (
            f'{call.where()}: {call.name} names its layer as ConfigLayer.<MEMBER>, so this walk can '
            f'read it')
        steps.append((call, layer))
    return steps


def _twin_reads() -> List[Tuple[_Call, Optional[Tuple[ConfigLayer, ConfigLayer]]]]:
    """
    Every read_with_workspace_twin call, with the two layers it names or None.

    Returns:
        The calls and their layers
    """
    reads = []
    for call in _CALLS:
        if call.name != 'read_with_workspace_twin':
            continue
        argument = _argument(call, 1, 'layers')
        if argument is None:
            reads.append((call, None))
            continue
        assert isinstance(argument, ast.Tuple) and len(argument.elts) == 2, (
            f'{call.where()}: layers is a pair written out, so this walk can read it')
        pair = tuple(_layer_named(element) for element in argument.elts)
        assert None not in pair, f'{call.where()}: each layer is named as ConfigLayer.<MEMBER>'
        reads.append((call, pair))
    return reads


def _declared_writer_calls() -> List[Tuple[_Call, ConfigLayer]]:
    """
    Every call of a declared writer without deep_merge, with the layer it lays.

    Returns:
        The calls and their layers
    """
    by_name = {name: layer for (_, name), layer in _WRITERS_WITHOUT_DEEP_MERGE.items()}
    writer_modules = {module for module, _ in _WRITERS_WITHOUT_DEEP_MERGE}
    found = []
    for call in _CALLS:
        if call.name not in by_name:
            continue
        # A private name is a common name: only the declaring module's own call counts
        if call.name.startswith('_') and call.module not in writer_modules:
            continue
        found.append((call, by_name[call.name]))
    return found


def _all_listed() -> Set[ConfigLayer]:
    """
    Every layer some pipeline's list holds.

    Returns:
        The members
    """
    listed = set(AUTOTRADER_LAYERS) | set(BROKER_LAYERS)
    for layers in [*BACKTEST_BLOCK_LAYERS.values(), *RENDERED_SET_SECTION_LAYERS.values()]:
        listed |= set(layers)
    return listed


class TestTheWalk:

    def test_the_walk_found_every_kind_of_step(self):
        assert {call.name for call, _ in _layer_steps()} == set(_STEP_LAYER_POSITION)
        reads = _twin_reads()
        assert any(pair is not None for _, pair in reads), 'no twin read with layers found'
        assert any(pair is None for _, pair in reads), 'no twin read without layers found'
        assert _declared_writer_calls(), 'no declared writer called'


class TestEveryMergeStepNamesItsLayer:

    def test_deep_merge_is_called_only_by_the_merge_walk_and_the_twin_reader(self):
        stray = [call.where() for call in _CALLS
                 if call.name == 'deep_merge' and call.module not in (_MERGE_WALK, _TWIN_READER)]
        assert not stray, (
            'a merge step goes through base_layer, merge_layer, fill_layer or record_layer and names '
            'its ConfigLayer: '
            + '; '.join(stray))

    def test_every_merge_of_a_layer_is_given_the_merge_rules(self):
        steps = [call for call, _ in _layer_steps() if call.name in ('base_layer', 'merge_layer')]
        reads = [call for call, pair in _twin_reads() if pair is not None]
        without = [call.where() for call in steps + reads
                   if not any(passed.arg == 'rules' for passed in call.node.keywords)]
        assert not without, 'a merge that names no rules merges every key deep: ' + '; '.join(without)

    def test_the_twin_reader_calls_deep_merge_once_for_the_reads_without_layers(self):
        in_reader = [call for call in _CALLS if call.name == 'deep_merge' and call.module == _TWIN_READER]
        assert [call.scope for call in in_reader] == ['read_with_workspace_twin']

    def test_the_reads_without_layers_are_exactly_the_declared_ones(self):
        found = {(call.module, call.scope) for call, pair in _twin_reads() if pair is None}
        assert found == _TWIN_READS_WITHOUT_LAYERS, (
            'a file that is a layer of a run\'s configuration names its two layers; a file that is '
            'none is declared with its reason')

    def test_every_declared_writer_exists_and_is_called(self):
        called = {call.name for call, _ in _declared_writer_calls()}
        for (module, name), layer in _WRITERS_WITHOUT_DEEP_MERGE.items():
            assert name in _DEFINED.get(module, set()), f'{name} is no longer defined in python/{module}'
            assert name in called, f'{name} ({layer}) is declared but nothing calls it'


class TestEveryLayerIsListedAndNamed:

    def test_every_member_stands_in_a_pipeline_list(self):
        assert set(ConfigLayer) == _all_listed()

    def test_every_listed_member_is_named_by_a_step(self):
        named = {layer for _, layer in _layer_steps()}
        named |= {layer for _, layer in _declared_writer_calls()}
        for _, pair in _twin_reads():
            if pair is not None:
                named |= set(pair)
        assert _all_listed() <= named, f'listed but laid by no step: {sorted(_all_listed() - named)}'

    def test_the_stored_values_never_move(self):
        assert set(_STORED_VALUES) == set(ConfigLayer)
        for member, value in _STORED_VALUES.items():
            assert member.value == value

    def test_every_layer_has_words_of_its_own(self):
        words = [member.words() for member in ConfigLayer]
        assert all(words) and len(set(words)) == len(words)

    def test_a_file_layer_is_one_a_file_sets(self):
        # Every layer a twin read names is a file's; the bottom of every pipeline's order, what the
        # start works out and a flag are not — the display at a run's start compares file layers only
        for _, pair in _twin_reads():
            if pair is not None:
                assert all(layer.is_file_layer() for layer in pair), pair
        orders = [*BACKTEST_BLOCK_LAYERS.values(), AUTOTRADER_LAYERS, BROKER_LAYERS,
                  *SESSION_SECTION_LAYERS.values(), *RENDERED_SET_SECTION_LAYERS.values()]
        assert not any(order[0].is_file_layer() for order in orders)
        assert not ConfigLayer.RESOLVED.is_file_layer() and not ConfigLayer.COMMAND_LINE.is_file_layer()


class TestTheStepsFollowTheirOrder:

    def test_every_block_has_its_cascade_method_and_every_method_its_block(self):
        methods = {name.split('.', 1)[1][len('merge_'):]
                   for name in _DEFINED[_CASCADE_MODULE]
                   if name.startswith(f'{_CASCADE_CLASS}.merge_')}
        assert methods == set(BACKTEST_BLOCK_LAYERS)

    @pytest.mark.parametrize('block', sorted(BACKTEST_BLOCK_LAYERS))
    def test_a_cascade_method_lays_its_layers_in_its_block_order(self, block):
        order = BACKTEST_BLOCK_LAYERS[block]
        scope = f'{_CASCADE_CLASS}.merge_{block}'
        named = [layer for call, layer in sorted(_layer_steps(), key=lambda step: step[0].line)
                 if call.module == _CASCADE_MODULE and call.scope == scope]
        assert named, f'{scope} names no layer'
        assert all(layer in order for layer in named), f'{scope} names a layer its block does not list'
        positions = [order.index(layer) for layer in named]
        assert positions == sorted(set(positions)), (
            f'{scope} names {[layer.name for layer in named]}; its block\'s layers are '
            f'{" → ".join(layer.name for layer in order)}')

    def test_the_autotrader_cascade_lays_its_layers_in_order(self):
        steps = [(call.line, layer) for call, layer in _layer_steps() + _declared_writer_calls()
                 if call.module == _AUTOTRADER_CASCADE]
        named = [layer for _, layer in sorted(steps)]
        assert {ConfigLayer.PROFILE, ConfigLayer.RESOLVED, ConfigLayer.COMMAND_LINE} <= set(named)
        positions = [AUTOTRADER_LAYERS.index(layer) for layer in named]
        assert positions == sorted(positions), (
            f'the cascade names {[layer.name for layer in named]}; the AutoTrader layers are '
            f'{" → ".join(layer.name for layer in AUTOTRADER_LAYERS)}')

    @pytest.mark.parametrize('block', sorted(BACKTEST_BLOCK_LAYERS))
    def test_variant_stands_exactly_under_the_blocks_a_variant_kind_may_change(self, block):
        changeable = set().union(*(kind.allowed_blocks() for kind in VariantKind))
        assert (ConfigLayer.VARIANT in BACKTEST_BLOCK_LAYERS[block]) == (block in changeable)

    def test_a_twin_read_lays_its_twin_directly_over_its_shipped_file(self):
        lists = [AUTOTRADER_LAYERS, BROKER_LAYERS, *BACKTEST_BLOCK_LAYERS.values()]
        for call, pair in _twin_reads():
            if pair is None:
                continue
            shipped, twin = pair
            assert any(shipped in order and order.index(twin) == order.index(shipped) + 1
                       for order in lists if twin in order), (
                f'{call.where()}: {twin.name} follows {shipped.name} directly in no list')


class TestTheWorkspaceLayers:

    def test_is_workspace_holds_exactly_the_layers_a_twin_lays(self):
        twins = {pair[1] for _, pair in _twin_reads() if pair is not None}
        assert {member for member in ConfigLayer if member.is_workspace()} == twins

    def test_no_shipped_file_reads_as_a_workspace_layer(self):
        for call, pair in _twin_reads():
            if pair is not None:
                assert not pair[0].is_workspace(), call.where()
