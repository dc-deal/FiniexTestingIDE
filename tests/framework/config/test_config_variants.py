"""
A configuration variant names a scenario set as its base and changes only what its kind allows (#674).

Two kinds exist: the sweep, whose grid writes into each scenario's strategy, and the stress variant,
which lays a stress test over every scenario of its base. These tests hold the kinds to their
declared sections in both directions, hold the stress variant to what it does to its base — laid over
every scenario, the run named by the variant file, the base named by the ids a backtest of it records
— and hold the refusals: a section the kind does not allow, a base that is itself a variant, a base
that is missing or no scenario set. A short backtest of the base and of its variant shows the stress
test reaching the run.

The base is a shipped fixture set; the variant beside the suite's other fixtures, because it is no
scenario set and nothing but these tests runs it. Variants built to be refused are written per test.
"""

import copy
import dataclasses
import json
from pathlib import Path
from typing import Any, Dict, Iterator, Tuple

import pytest

from python.configuration.app_config_manager import AppConfigManager
from python.framework.batch.batch_orchestrator import BatchOrchestrator
from python.framework.config_directory.config_directory_builder import variant_kind_of
from python.framework.constants.scenario_set_constants import (
    SCENARIO_SET_GLOBAL_SECTIONS,
    VARIANT_BASE_CONTENT_KEY,
)
from python.framework.optimization.optimization_runner import OptimizationRunner
from python.framework.optimization.parameter_override import apply_overrides
from python.framework.store.entry_members.run_dir_reader import RunDirReader
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.api.report_types import RunHeader, RunReporting
from python.framework.types.batch_execution_types import BatchExecutionSummary
from python.framework.types.config_types.config_variant_types import StressVariantSpec, VariantKind
from python.framework.types.config_types.optimization_config_types import SweepSpec
from python.framework.types.config_types.robustness_config_types import RobustnessConfig
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.scenario_types.scenario_set_types import (
    LoadedScenarioConfig,
    SingleScenario,
)
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint
from python.scenario.rendered_scenario_set_builder import render_scenario_set
from python.scenario.scenario_config_loader import ScenarioConfigLoader
from python.scenario.scenario_set import ScenarioSet
from python.scenario.scenario_strategy_runner import run_scenario_batch

_ROOT = Path(__file__).resolve().parents[3]
_BASE = 'backtesting/config_variant_base_test.json'
_BASE_FILE = _ROOT / 'configs' / 'scenario_sets' / _BASE
_VARIANT = 'tests/fixtures/config_variants/config_variant_base_test_rejecting.json'
_SWEEP = 'configs/sweeps/trend_channel_reference_grid.json'
_REJECTING = {'reject_open_order': {'enabled': True, 'probability': 1.0}}
# The file model of each kind; a kind added without one fails the test that reads this map
_SPEC_MODELS = {VariantKind.SWEEP: SweepSpec, VariantKind.STRESS_VARIANT: StressVariantSpec}


def _load(path: str) -> LoadedScenarioConfig:
    """
    Load a scenario set or a variant.

    Args:
        path: Its path or name

    Returns:
        The loaded configuration
    """
    return ScenarioConfigLoader().load_config(path)


def _render(loaded: LoadedScenarioConfig) -> Dict[str, Any]:
    """
    Render a loaded configuration the way the run does.

    Args:
        loaded: The loaded configuration

    Returns:
        The rendered document
    """
    return render_scenario_set(loaded.scenarios, loaded.run_purpose, loaded.features_beyond_venue,
                               loaded.robustness or RobustnessConfig(), AppConfigManager(),
                               variant=loaded.variant)


def _store() -> RunConfigStore:
    """The run-config store the run freezes into. Returns: it."""
    return RunConfigStore(Path(AppConfigManager().get_run_configs_path()))


def _changed_sections(before: SingleScenario, after: SingleScenario) -> set:
    """
    The scenario fields a variant changed.

    Args:
        before: A scenario of the base
        after: The same scenario with the variant applied

    Returns:
        The names of the fields whose values differ; a block whose recorded layers or replaced
        values differ counts as that block, since `value_layers` and `replaced_values` only
        describe the blocks
    """
    described_by_block = ('value_layers', 'replaced_values')
    fields = {field.name for field in dataclasses.fields(SingleScenario)
              if field.name not in described_by_block and getattr(before, field.name) != getattr(after, field.name)}
    blocks = {block for name in described_by_block
              for block in getattr(before, name).keys() | getattr(after, name).keys()
              if getattr(before, name).get(block) != getattr(after, name).get(block)}
    return fields | blocks


def _write_variant(tmp_path: Path, name: str, document: Dict[str, Any]) -> str:
    """
    Write a variant file for one test.

    Args:
        tmp_path: Where it is written
        name: Its file name
        document: Its JSON

    Returns:
        Its path
    """
    path = tmp_path / name
    path.write_text(json.dumps(document))
    return str(path)


def _stress_variant(base: str, **extras: Any) -> Dict[str, Any]:
    """
    A stress variant of a base, rejecting every open.

    Args:
        base: The base as the variant names it
        extras: Keys that replace or add to the document

    Returns:
        The variant's JSON
    """
    return {'base_scenario_set': base, 'variant_kind': 'stress_variant',
            'stress_test_config': copy.deepcopy(_REJECTING), **extras}


class TestEveryKindDeclaresItsSections:

    def test_every_kind_names_sections_a_scenario_set_cascades(self):
        for kind in VariantKind:
            assert kind.allowed_blocks(), f'{kind} declares no section'
            assert kind.allowed_blocks() <= SCENARIO_SET_GLOBAL_SECTIONS, kind

    def test_every_kind_has_its_file_model(self):
        assert set(_SPEC_MODELS) == set(VariantKind)

    def test_a_stress_variant_file_holds_only_its_sections(self):
        assert (set(StressVariantSpec.model_fields) & SCENARIO_SET_GLOBAL_SECTIONS
                == VariantKind.STRESS_VARIANT.allowed_blocks())

    def test_a_sweep_spec_names_no_section_and_writes_its_grid_into_its_own(self):
        # A sweep's sections are reached through its grid paths, never named at its top level
        assert not set(SweepSpec.model_fields) & SCENARIO_SET_GLOBAL_SECTIONS

    def test_a_stress_variant_changes_only_its_sections(self):
        base, variant = _load(_BASE), _load(_VARIANT)

        for before, after in zip(base.scenarios, variant.scenarios, strict=True):
            changed = _changed_sections(before, after)
            assert changed, 'the variant changed nothing'
            assert changed <= VariantKind.STRESS_VARIANT.allowed_blocks()

    def test_a_sweep_changes_only_its_sections(self):
        base = _load(_BASE)
        combination = apply_overrides(base, {'decision_logic_config.lot_size': 0.02}, '_c0')

        for before, after in zip(base.scenarios, combination.scenarios, strict=True):
            changed = _changed_sections(before, after)
            assert changed, 'the combination changed nothing'
            assert changed <= VariantKind.SWEEP.allowed_blocks()

    def test_a_kind_run_as_one_backtest_changes_no_strategy(self):
        # Such a run is registered with its base, and its row carries the base's param_hash; a kind
        # that changed the strategy would need its own. A sweep runs as one backtest per combination,
        # each naming its base alone
        for kind in (k for k in VariantKind if k is not VariantKind.SWEEP):
            assert 'strategy_config' not in kind.allowed_blocks(), kind

    def test_a_file_is_read_as_the_kind_it_is(self):
        assert variant_kind_of(_ROOT / _VARIANT) is VariantKind.STRESS_VARIANT
        assert variant_kind_of(_ROOT / _SWEEP) is VariantKind.SWEEP, 'a sweep spec declares no kind'
        assert variant_kind_of(_BASE_FILE) is None


class TestAStressVariantRunsItsBase:

    def test_its_stress_test_is_laid_over_every_scenario(self):
        variant = _load(_VARIANT)

        first, second = variant.scenarios
        assert first.stress_test_config == _REJECTING, 'a scenario with no stress block of its own'
        # The base's scenario block keeps its seed; the variant wins on the keys it names
        assert second.stress_test_config == {
            'reject_open_order': {'enabled': True, 'seed': 7, 'probability': 1.0}}

    def test_the_run_is_named_by_the_variant_and_keeps_its_bases_purpose(self):
        variant = _load(_VARIANT)

        assert variant.scenario_set_name == 'config_variant_base_test_rejecting'
        assert Path(variant.config_path).name == 'config_variant_base_test_rejecting.json'
        assert variant.run_purpose is RunPurpose.FIXTURE

    def test_the_variant_names_its_base_by_the_ids_a_backtest_of_it_records(self):
        variant = _load(_VARIANT)
        base = _load(_BASE)

        assert variant.variant.variant_kind is VariantKind.STRESS_VARIANT
        assert variant.variant.base_scenario_set == 'config_variant_base_test.json'
        assert variant.variant.base_config_id == generate_config_fingerprint(
            json.loads(_BASE_FILE.read_text(encoding='utf-8')))
        assert variant.variant.base_rendered_config_id == generate_config_fingerprint(_render(base))
        assert variant.variant.freeze_failure == ''

    def test_its_base_is_frozen_beside_it(self):
        variant = _load(_VARIANT)

        store = _store()
        assert store.frozen_path_of(variant.variant.base_config_id).is_file()
        assert store.frozen_path_of(variant.variant.base_rendered_config_id).is_file()

    def test_its_rendered_document_names_the_base(self):
        variant = _load(_VARIANT)

        assert _render(variant)['variant'] == {
            'variant_kind': 'stress_variant',
            'base_scenario_set': 'config_variant_base_test.json',
            'base_config_id': variant.variant.base_config_id,
            'base_rendered_config_id': variant.variant.base_rendered_config_id,
        }

    def test_a_set_given_as_it_is_renders_no_variant_block(self):
        assert 'variant' not in _render(_load(_BASE)), (
            "a variant block on a plain set would move every shipped set's rendered_config_id")


class TestARefusedVariant:

    def test_a_section_its_kind_does_not_allow(self, tmp_path):
        path = _write_variant(tmp_path, 'my_variant_strategy.json', _stress_variant(
            _BASE, strategy_config={'decision_logic_config': {'lot_size': 0.02}}))

        with pytest.raises(ValueError, match=(
                r'changes strategy_config — a stress variant may change stress_test_config only')):
            _load(path)

    def test_a_base_that_is_a_variant(self, tmp_path):
        path = _write_variant(tmp_path, 'my_variant_chained.json', _stress_variant(_VARIANT))

        with pytest.raises(ValueError, match='never another variant'):
            _load(path)

    def test_a_base_that_is_a_sweep_spec(self, tmp_path):
        path = _write_variant(tmp_path, 'my_variant_of_a_sweep.json',
                              _stress_variant('trend_channel_reference_grid.json'))

        with pytest.raises(ValueError, match='never another variant'):
            _load(path)

    def test_a_base_that_does_not_exist(self, tmp_path):
        path = _write_variant(tmp_path, 'my_variant_orphan.json',
                              _stress_variant('my_set_that_is_not_there.json'))

        with pytest.raises(ValueError, match='no scenario set of that name was found'):
            _load(path)

    def test_a_base_whose_name_several_files_have(self, tmp_path, monkeypatch):
        for folder in ('first', 'second'):
            (tmp_path / folder).mkdir()
            (tmp_path / folder / 'my_twice.json').write_text('{}')
        monkeypatch.setattr(AppConfigManager, 'get_user_algo_dirs', lambda self: [str(tmp_path)])
        path = _write_variant(tmp_path, 'my_variant_of_two.json', _stress_variant('my_twice.json'))

        with pytest.raises(ValueError, match=(
                "my_variant_of_two.json names my_twice.json as its base — .* 2 configuration")):
            _load(path)

    def test_a_base_that_is_no_scenario_set(self, tmp_path):
        other = tmp_path / 'my_notes.json'
        other.write_text(json.dumps({'description': 'not a scenario set'}))
        path = _write_variant(tmp_path, 'my_variant_of_notes.json', _stress_variant(str(other)))

        with pytest.raises(ValueError, match='it is not a scenario set'):
            _load(path)

    def test_a_kind_nobody_declared(self, tmp_path):
        path = _write_variant(tmp_path, 'my_variant_unknown_kind.json',
                              _stress_variant(_BASE, variant_kind='shadow_variant'))

        with pytest.raises(ValueError, match="variant_kind 'shadow_variant' is not one of"):
            _load(path)

    def test_a_misspelt_key(self, tmp_path):
        document = _stress_variant(_BASE)
        document['descripton'] = 'a typo'
        path = _write_variant(tmp_path, 'my_variant_typo.json', document)

        with pytest.raises(ValueError, match='descripton'):
            _load(path)

    def test_a_misspelt_stress_test(self, tmp_path):
        path = _write_variant(tmp_path, 'my_variant_stress_typo.json', _stress_variant(
            _BASE, stress_test_config={'reject_open_orders': {'enabled': True}}))

        with pytest.raises(ValueError, match='reject_open_orders'):
            _load(path)

    @pytest.mark.parametrize('field, value', [
        ('stress_test_config', None), ('stress_test_config', []), ('base_scenario_set', 5)])
    def test_a_value_of_the_wrong_shape_is_refused_in_one_line(self, tmp_path, field, value):
        document = {**_stress_variant(_BASE), field: value}
        path = _write_variant(tmp_path, 'my_variant_shape.json', document)

        with pytest.raises(ValueError, match=f'my_variant_shape.json: {field}: ') as refusal:
            _load(path)
        assert '\n' not in str(refusal.value)

    def test_a_sweep_spec_given_to_a_single_run(self):
        with pytest.raises(ValueError, match='is a sweep spec: a sweep runs with optimization_cli.py'):
            _load(_SWEEP)

    def test_a_stress_variant_whose_kind_is_misspelt_is_told_how_to_declare_it(self, tmp_path):
        document = _stress_variant(_BASE)
        document['varient_kind'] = document.pop('variant_kind')
        path = _write_variant(tmp_path, 'my_variant_kind_typo.json', document)

        with pytest.raises(ValueError, match='A stress variant declares "variant_kind": "stress_variant"'):
            _load(path)

    def test_a_base_that_declares_a_kind_nobody_declared(self, tmp_path):
        base = _write_variant(tmp_path, 'my_unknown_kind.json',
                              _stress_variant(_BASE, variant_kind='shadow_variant'))
        path = _write_variant(tmp_path, 'my_variant_of_an_unknown_kind.json', _stress_variant(base))

        with pytest.raises(ValueError, match='never another variant'):
            _load(path)

    def test_a_variant_given_to_a_profile_run(self):
        with pytest.raises(ValueError, match='is a variant: a Profile Run reads its global'):
            ScenarioConfigLoader().load_from_profiles([], _VARIANT)

    @pytest.mark.parametrize('base, reason', [
        ('my_set_that_is_not_there.json', 'no scenario set of that name was found'),
        ('NOTES', 'it is not a scenario set'),
    ])
    def test_a_sweep_whose_base_is_missing_or_no_scenario_set(self, tmp_path, base, reason):
        if base == 'NOTES':
            notes = tmp_path / 'my_sweep_notes.json'
            notes.write_text(json.dumps({'description': 'not a scenario set'}))
            base = str(notes)
        spec = tmp_path / 'my_grid_over_nothing.json'
        spec.write_text(json.dumps({
            'base_scenario_set': base, 'objective': 'net_pnl', 'maximize': True,
            'grid': {'decision_logic_config.lot_size': [0.01, 0.02]}}))

        with pytest.raises(ValueError, match=f'my_grid_over_nothing.json names .* as its base — {reason}'):
            OptimizationRunner().run(str(spec))

    def test_a_sweep_whose_base_is_a_variant(self, tmp_path):
        spec = tmp_path / 'my_grid_over_a_variant.json'
        spec.write_text(json.dumps({
            'base_scenario_set': _VARIANT, 'objective': 'net_pnl', 'maximize': True,
            'grid': {'decision_logic_config.lot_size': [0.01, 0.02]}}))

        with pytest.raises(ValueError, match=(
                r"my_grid_over_a_variant.json names .* as its base — a variant's base is a scenario "
                r'set, never another variant')):
            OptimizationRunner().run(str(spec))


@pytest.fixture(scope='module')
def runs() -> Iterator[Dict[str, Tuple[ScenarioSet, BatchExecutionSummary]]]:
    """
    The base and its stress variant, each run as a short backtest.

    Returns:
        By name, the run's scenario set and its summary
    """
    app_config = AppConfigManager()
    result = {}
    for name, path in (('base', _BASE), ('variant', _VARIANT)):
        scenario_set = ScenarioSet(_load(path), app_config, reporting=RunReporting.NONE)
        result[name] = (scenario_set, BatchOrchestrator(scenario_set, app_config).run())
    yield result
    for scenario_set, _ in result.values():
        scenario_set.close_loggers()


def _header(scenario_set: ScenarioSet) -> RunHeader:
    """
    The header a run wrote.

    Args:
        scenario_set: The run's scenario set

    Returns:
        Its run header
    """
    return RunDirReader(Path(scenario_set.logger.get_log_dir())).read_header()


class TestAStressVariantRun:

    def test_the_base_trades_and_its_variant_has_every_open_rejected(self, runs):
        for name in ('base', 'variant'):
            assert len(runs[name][1].process_result_list) == 2, name
        for base_result, variant_result in zip(runs['base'][1].process_result_list,
                                               runs['variant'][1].process_result_list, strict=True):
            base_stats = base_result.event_loop_results.execution_stats
            variant_stats = variant_result.event_loop_results.execution_stats
            assert base_stats.orders_executed > 0 and base_stats.orders_rejected == 0
            assert variant_stats.orders_executed == 0
            assert variant_stats.orders_rejected > 0

    def test_the_scenario_set_runner_runs_a_variant_file(self):
        summary = run_scenario_batch(_VARIANT)

        assert summary is not None
        assert [result.event_loop_results.execution_stats.orders_executed
                for result in summary.process_result_list] == [0, 0]

    def test_the_header_names_the_variant_file_and_the_source_with_its_base(self, runs):
        header = _header(runs['variant'][0])
        source = {**json.loads((_ROOT / _VARIANT).read_text(encoding='utf-8')),
                  VARIANT_BASE_CONTENT_KEY: json.loads(_BASE_FILE.read_text(encoding='utf-8'))}

        assert header.config_snapshot == 'config_variant_base_test_rejecting.json'
        assert header.config_id == generate_config_fingerprint(source)
        assert _store().read_frozen(header.config_id, RunConfigKind.SCENARIO_SET) == source

    def test_its_source_says_what_its_base_decides_and_which_data_it_runs(self, runs):
        index = _store().get_index()
        base_row = index.by_id(_header(runs['base'][0]).config_id)
        variant_row = index.by_id(_header(runs['variant'][0]).config_id)

        assert (variant_row.param_hash, variant_row.scope_hash) == (
            base_row.param_hash, base_row.scope_hash)

    def test_the_variant_names_the_base_its_own_backtest_named(self, runs):
        base_header, variant_header = _header(runs['base'][0]), _header(runs['variant'][0])
        frozen = json.loads(_store().frozen_path_of(variant_header.rendered_config_id).read_text())

        assert frozen['variant']['base_config_id'] == base_header.config_id
        assert frozen['variant']['base_rendered_config_id'] == base_header.rendered_config_id
        assert variant_header.rendered_config_id != base_header.rendered_config_id


class TestASearchRegistersNothing:

    def test_a_set_and_a_variant_found_by_name_leave_no_record(self, tmp_path, monkeypatch):
        """Only a run enters the history — a variant with its base, never on its own."""
        base = json.loads(_BASE_FILE.read_text(encoding='utf-8'))
        del base['run_purpose']   # a set in a user algo directory declares none
        (tmp_path / 'my_set.json').write_text(json.dumps(base))
        (tmp_path / 'my_set_rejecting.json').write_text(
            json.dumps(_stress_variant('my_set.json')))
        monkeypatch.setattr(AppConfigManager, 'get_user_algo_dirs', lambda self: [str(tmp_path)])
        registered = []
        monkeypatch.setattr(RunConfigStore, 'register',
                            lambda self, *args, **kwargs: registered.append(args))

        loader = ScenarioConfigLoader()

        assert loader.find_variant_base('my_set_rejecting.json', 'my_set.json') == (
            tmp_path / 'my_set.json')
        assert loader.load_config('my_set.json').config_path == tmp_path / 'my_set.json'
        assert registered == []