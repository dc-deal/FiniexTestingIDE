"""
The checkpoint a behaviour comparison leaves for a deployment (#641), on run directories and records
written in the test: what is kept and when, when the next comparison may start from it, and what the
record says before a deploy. The stands are not built here — the end-to-end module does that.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

import python.framework.behaviour_comparison.behaviour_comparison_coordinator as coordinator_module
from python.framework.behaviour_comparison.behaviour_checkpoint_store import (
    BehaviourCheckpointStore,
    default_checkpoint_path,
)
from python.framework.behaviour_comparison.deploy_check import judge_deploy
from python.framework.behaviour_comparison.fixed_run_inputs import FixedRunInputs, moved_inputs
from python.framework.behaviour_comparison.run_record_comparison import (
    compare_record_digests,
    digest_method,
    digest_run_records,
)
from python.framework.reporting.console.behaviour_comparison_console import (
    render_behaviour_comparison,
    render_deploy_check,
)
from python.framework.types.behaviour_checkpoint_types import BehaviourCheckpoint, DeployCheckState
from python.framework.types.behaviour_comparison_types import (
    BehaviourComparison,
    CheckpointPair,
    ComparisonEnding,
    ComparisonStand,
    ComparisonStandRun,
    ComparisonVerdict,
    StandCommits,
)
from python.framework.validators.behaviour_comparison_validator import comparison_exit_code
from tests.shared.git_test_repos import commit_all, make_repo, run_git, write_files

_INPUTS = {'the scenario set': 'a', 'the bars of kraken_spot BTCUSD': 'b'}


@pytest.fixture(autouse=True)
def _empty_record(tmp_path, monkeypatch):
    """Each test starts on a record of its own, and builds its scratch folders below its own directory."""
    monkeypatch.setattr(coordinator_module, 'BehaviourCheckpointStore',
                        lambda: BehaviourCheckpointStore(tmp_path / 'checkpoints.jsonl'))
    scratch = tmp_path / 'tmp'
    scratch.mkdir()
    monkeypatch.setattr('tempfile.tempdir', str(scratch))


@pytest.fixture
def store(tmp_path) -> BehaviourCheckpointStore:
    return BehaviourCheckpointStore(tmp_path / 'checkpoints.jsonl')


@pytest.fixture
def framework(tmp_path) -> Path:
    """Three commits of executable code."""
    repo = make_repo(tmp_path / 'framework', {'python/x.py': 'x = 1\n'})
    for value in (2, 3):
        write_files(repo, {'python/x.py': f'x = {value}\n'})
        commit_all(repo, f'x is {value}')
    return repo


def _pair(tmp_path: Path, **changed: Any) -> CheckpointPair:
    scenario_set = tmp_path / 'my_check_set.json'
    scenario_set.write_text(json.dumps({'scenario_set_name': 'x'}), encoding='utf-8')
    fields = {'bot_id': 'mybot01', 'symbol': 'BTCUSD', 'profile': 'my_bot_btcusd.json',
              'scenario_set': scenario_set, 'set_config_id': 'c' * 64, 'strategy_part': 's' * 64,
              'definition_fingerprint': 'd' * 64, 'composite_key_version': 1, **changed}
    return CheckpointPair(**fields)


def _run_directory(path: Path, lots: Optional[float], run_id: str = 'r') -> Path:
    """A run that placed one order of the given size, or none at all."""
    orders = [] if lots is None else [{'lots': lots, 'run_id': run_id}]
    (path / 'io').mkdir(parents=True, exist_ok=True)
    (path / 'io' / 'order_history.json').write_text(
        json.dumps({'run_id': run_id, 'orders': orders}), encoding='utf-8')
    (path / 'io' / 'portfolio.json').write_text(json.dumps({'run_id': run_id, 'units': [
        {'name': 'window_1', 'currency': 'USD', 'total_trades': 2, 'net_profit': 12.5}]}),
        encoding='utf-8')
    return path


class _Stands:
    """The stands of one comparison, played: what each run computes, and which stands were built."""

    def __init__(self, monkeypatch, root: Path):
        self.lots: Dict[str, List[Optional[float]]] = {}
        self.inputs: List[Dict[str, Optional[str]]] = [dict(_INPUTS)]
        self.fails: Dict[str, str] = {}
        self.built: List[str] = []
        self._root = root
        self._runs = 0
        monkeypatch.setattr(coordinator_module, 'measure_fixed_run_inputs', self._measure)
        monkeypatch.setattr(coordinator_module.StandHomeBuilder, 'build', self._build)
        monkeypatch.setattr(coordinator_module.BehaviourComparisonCoordinator, '_run_stand',
                            self._run)
        monkeypatch.setattr(coordinator_module, '_run_dir', lambda run: Path(run.home))

    def _measure(self, scenario_set: Path) -> FixedRunInputs:
        return FixedRunInputs(self.inputs.pop(0) if len(self.inputs) > 1 else self.inputs[0], 'r1')

    def _build(self, run: ComparisonStandRun, stand_dir: Path) -> ComparisonStandRun:
        self.built.append(run.stand.value)
        return run

    def _run(self, comparison_id: str, run: ComparisonStandRun,
             label: Optional[str] = None) -> ComparisonStandRun:
        self._runs += 1
        played = self.lots[run.stand.value]
        lots = played.pop(0) if len(played) > 1 else played[0]
        run = ComparisonStandRun(stand=run.stand, commits=run.commits, run_id=f'run_{self._runs}',
                                 run_seconds=1.0, failed_because=self.fails.get(run.stand.value, ''))
        run.home = str(_run_directory(self._root / f'run_{self._runs}', lots, f'run_{self._runs}'))
        return run


@pytest.fixture
def stands(monkeypatch, tmp_path) -> _Stands:
    return _Stands(monkeypatch, tmp_path / 'runs')


def _compare(framework: Path, pair: CheckpointPair, old: str, new: str) -> BehaviourComparison:
    return coordinator_module.BehaviourComparisonCoordinator(
        pair.scenario_set, (old, None), (new, None), str(framework), pair=pair).run()


class TestWhatIsKept:

    def test_a_comparison_for_a_deployment_keeps_its_result_and_what_the_new_stand_computed(
            self, tmp_path, framework, stands, store):
        stands.lots = {'old': [1.0], 'new': [1.0]}
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~2', 'HEAD~1')
        assert comparison.verdict is ComparisonVerdict.IDENTICAL and comparison.checkpoint_kept
        checkpoint, = store.read()
        assert (checkpoint.bot_id, checkpoint.symbol) == ('mybot01', 'BTCUSD')
        assert checkpoint.new.framework_commit == run_git(framework, 'rev-parse', 'HEAD~1')
        assert checkpoint.inputs == _INPUTS and checkpoint.behaviour
        assert [(figure.scenario_name, figure.total_trades, figure.net_profit)
                for figure in checkpoint.figures] == [('window_1', 2, 12.5)]
        assert 'kept for mybot01 · BTCUSD' in render_behaviour_comparison(comparison)

    def test_a_comparison_of_code_alone_keeps_none(self, tmp_path, framework, stands, store):
        stands.lots = {'old': [1.0], 'new': [1.0]}
        coordinator_module.BehaviourComparisonCoordinator(
            _pair(tmp_path).scenario_set, ('HEAD~1', None), ('HEAD', None), str(framework)).run()
        assert store.read() == []

    def test_a_failed_stand_keeps_none(self, tmp_path, framework, stands, store):
        stands.lots, stands.fails = {'old': [1.0], 'new': [1.0]}, {'new': 'ran no backtest'}
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~1', 'HEAD')
        assert comparison.ending is ComparisonEnding.STAND_FAILED
        assert store.read() == []
        assert 'reads as not checked' in render_behaviour_comparison(comparison)

    def test_an_input_that_moved_while_the_stands_ran_ends_it_without_a_result(
            self, tmp_path, framework, stands, store):
        stands.lots = {'old': [1.0], 'new': [2.0]}
        stands.inputs = [dict(_INPUTS), {**_INPUTS, 'the scenario set': 'z'}]
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~1', 'HEAD')
        assert comparison.ending is ComparisonEnding.INPUTS_MOVED and comparison.verdict is None
        assert 'the scenario set moved' in comparison.ended_because
        assert comparison_exit_code(comparison) == 2 and store.read() == []

    def test_an_input_nobody_can_determine_does_not_end_it(self, tmp_path, framework, stands):
        stands.lots = {'old': [1.0], 'new': [1.0]}
        stands.inputs = [{**_INPUTS, 'the ticks of kraken_spot BTCUSD': None}]
        assert _compare(framework, _pair(tmp_path), 'HEAD~1',
                        'HEAD').ending is ComparisonEnding.COMPARED

    def test_a_stand_that_does_not_reproduce_itself_keeps_its_result_and_no_behaviour(
            self, tmp_path, framework, stands, store):
        stands.lots = {'old': [1.0], 'new': [2.0, 3.0]}
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~2', 'HEAD~1')
        assert comparison.verdict is ComparisonVerdict.UNSTABLE
        assert store.read()[0].behaviour == []
        assert store.newest_measuring(_pair(tmp_path), comparison.new) is None

    def test_no_executable_change_is_kept_without_a_run(self, tmp_path, framework, stands, store):
        write_files(framework, {'docs/x.md': 'a\n'})
        commit_all(framework, 'a document')
        _compare(framework, _pair(tmp_path), 'HEAD~1', 'HEAD')
        checkpoint, = store.read()
        assert checkpoint.verdict is None and checkpoint.behaviour == [] and stands.built == []

    @pytest.mark.parametrize('new_lots, verdict, exit_code', [
        (1.0, ComparisonVerdict.IDENTICAL, 2), (2.0, ComparisonVerdict.DIFFERENT, 3)])
    def test_a_record_that_cannot_be_written_is_said_and_never_ends_with_zero(
            self, tmp_path, framework, stands, monkeypatch, new_lots, verdict, exit_code):
        def _full(self, checkpoint):
            raise OSError('no space left')
        monkeypatch.setattr(BehaviourCheckpointStore, 'append', _full)
        stands.lots = {'old': [1.0], 'new': [new_lots]}
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~1', 'HEAD')
        assert comparison.verdict is verdict and comparison_exit_code(comparison) == exit_code
        assert 'no space left' in render_behaviour_comparison(comparison)


class TestTheNextComparison:

    @pytest.fixture
    def first(self, tmp_path, framework, stands) -> BehaviourComparison:
        stands.lots = {'old': [1.0], 'new': [1.0]}
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~2', 'HEAD~1')
        stands.built.clear()
        return comparison

    def test_on_the_same_inputs_the_old_stand_is_not_built(self, tmp_path, framework, stands, first):
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~1', 'HEAD')
        assert stands.built == ['new'] and comparison.verdict is ComparisonVerdict.IDENTICAL
        assert comparison.run_of(ComparisonStand.OLD) is None
        assert (f'old not built: checkpoint {first.comparison_id} measured it on the same inputs'
                in render_behaviour_comparison(comparison))

    def test_an_input_that_moved_builds_it_again_and_is_named(self, tmp_path, framework, stands,
                                                              first):
        stands.inputs = [{**_INPUTS, 'the bars of kraken_spot BTCUSD': 'moved'}]
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~1', 'HEAD')
        assert stands.built == ['old', 'new'] and comparison.verdict is ComparisonVerdict.IDENTICAL
        assert 'the bars of kraken_spot BTCUSD' in render_behaviour_comparison(comparison)

    def test_a_differing_digest_builds_it_again_and_the_fields_decide(self, tmp_path, framework,
                                                                      stands, first):
        stands.lots = {'old': [1.0], 'new': [0.5]}
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~1', 'HEAD')
        assert stands.built == ['new', 'old'] and comparison.verdict is ComparisonVerdict.DIFFERENT
        assert [run.stand for run in comparison.runs] == [ComparisonStand.OLD, ComparisonStand.NEW]
        assert comparison.checkpoint_use.differing_records == ['orders']
        assert comparison.checkpoint_use.not_reproduced == []
        assert comparison.result_lines[0].differing_fields[0].first.old_value == '1.0'

    def test_an_old_stand_that_computes_something_else_now_is_said(self, tmp_path, framework,
                                                                   stands, first):
        stands.lots = {'old': [0.5], 'new': [0.5]}
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~1', 'HEAD')
        assert comparison.verdict is ComparisonVerdict.IDENTICAL
        assert comparison.checkpoint_use.not_reproduced == ['orders']
        assert 'the old stand no longer computes' in render_behaviour_comparison(comparison)

    def test_digests_made_another_way_are_not_used(self, tmp_path, framework, stands, first,
                                                   monkeypatch):
        monkeypatch.setattr(coordinator_module, 'digest_method', lambda: 'another')
        comparison = _compare(framework, _pair(tmp_path), 'HEAD~1', 'HEAD')
        assert stands.built == ['old', 'new'] and comparison.checkpoint_use.other_method

    def test_another_deployment_s_checkpoint_is_not_used(self, tmp_path, framework, stands, first):
        comparison = _compare(framework, _pair(tmp_path, bot_id='mybot02'), 'HEAD~1', 'HEAD')
        assert stands.built == ['old', 'new'] and comparison.checkpoint_use is None


    def test_an_old_stand_that_cannot_be_built_afterwards_is_not_named_as_built(self):
        old, new = StandCommits('1' * 40), StandCommits('2' * 40)
        comparison = BehaviourComparison(
            comparison_id='c1', scenario_set='my_check_set.json', old=old, new=new, build_seconds=1.0,
            runs=[ComparisonStandRun(stand=ComparisonStand.OLD, commits=old, failed_because='no'),
                  ComparisonStandRun(stand=ComparisonStand.NEW, commits=new, run_seconds=1.0)])
        assert '2 build   new in 1.0 s' in render_behaviour_comparison(comparison)


class TestDigests:

    def test_the_run_id_does_not_move_them(self, tmp_path):
        first, second = (digest_run_records(_run_directory(tmp_path / name, 1.0, name))
                         for name in ('a', 'b'))
        assert first == second and compare_record_digests(first, second)[1] == []

    def test_a_value_moves_its_own_kind_of_record_only(self, tmp_path):
        old, new = (digest_run_records(_run_directory(tmp_path / str(lots), lots))
                    for lots in (1.0, 1.0000000000000002))
        assert compare_record_digests(old, new)[1] == ['orders']

    def test_a_kind_neither_run_wrote_and_an_empty_one_agree_as_nothing_happened(self, tmp_path):
        old, new = (digest_run_records(_run_directory(tmp_path / name, None)) for name in 'ab')
        agreeing, _ = compare_record_digests(old, new)
        by_words = {record.record.words: record for record in agreeing}
        assert by_words['orders'].empty_in_both and by_words['orders'].present_in_new
        assert by_words['trades'].empty_in_both and not by_words['trades'].present_in_new

    def test_a_kind_one_side_does_not_know_disagrees(self, tmp_path):
        digests = digest_run_records(_run_directory(tmp_path, 1.0))
        assert len(compare_record_digests(digests[1:], digests)[1]) == 1


class TestTheInputs:

    def test_what_moved_is_named(self):
        assert moved_inputs({'a': '1', 'b': '1', 'c': '1'}, {'a': '1', 'b': '2', 'd': '1'}) == [
            'b', 'c', 'd']

    def test_an_input_nobody_could_determine_counts_as_moved(self):
        assert moved_inputs({'a': None}, {'a': None}) == ['a']


_OLD, _NEW = StandCommits('1' * 40), StandCommits('2' * 40)


def _checkpoint(pair: CheckpointPair, **changed: Any) -> BehaviourCheckpoint:
    fields = {'checkpoint_id': '20261230_150000', 'compared_at': '2026-12-30T15:00:00Z',
              'bot_id': pair.bot_id, 'symbol': pair.symbol, 'profile': pair.profile,
              'scenario_set': pair.scenario_set.name, 'set_config_id': pair.set_config_id,
              'strategy_part': pair.strategy_part,
              'definition_fingerprint': pair.definition_fingerprint,
              'composite_key_version': pair.composite_key_version, 'old': _OLD, 'new': _NEW,
              'ending': ComparisonEnding.COMPARED, 'verdict': ComparisonVerdict.IDENTICAL,
              'digest_method': digest_method(), **changed}
    return BehaviourCheckpoint(**fields)


class TestBeforeADeploy:

    @pytest.mark.parametrize('verdict, state, exit_code', [
        (ComparisonVerdict.IDENTICAL, DeployCheckState.CHECKED_SAME, 0),
        (ComparisonVerdict.RESHAPED, DeployCheckState.CHECKED_SAME, 0),
        (ComparisonVerdict.DIFFERENT, DeployCheckState.CHECKED_DIFFERENT, 3),
        (ComparisonVerdict.UNSTABLE, DeployCheckState.CHECKED_UNSTABLE, 3),
        (ComparisonVerdict.UNSEEN, DeployCheckState.NOT_CHECKED, 2),
        (None, DeployCheckState.CHECKED_SAME, 0),
    ])
    def test_every_result_has_its_answer(self, tmp_path, verdict, state, exit_code):
        pair = _pair(tmp_path)
        check = judge_deploy(pair, _OLD, _NEW, [_checkpoint(pair, verdict=verdict)])
        assert (check.state, check.state.exit_code()) == (state, exit_code)

    def test_no_result_is_left_without_an_answer(self, tmp_path):
        pair = _pair(tmp_path)
        for verdict in ComparisonVerdict:
            assert judge_deploy(pair, _OLD, _NEW, [_checkpoint(pair, verdict=verdict)]).because

    def test_a_deploy_nobody_compared_is_not_checked(self, tmp_path):
        pair = _pair(tmp_path)
        back = judge_deploy(pair, _NEW, _OLD, [_checkpoint(pair)])
        other_bot = judge_deploy(_pair(tmp_path, bot_id='mybot02'), _OLD, _NEW, [_checkpoint(pair)])
        strategy = judge_deploy(pair, _OLD, StandCommits('2' * 40, 'a' * 40), [_checkpoint(pair)])
        for check in (back, other_bot, strategy):
            assert check.state is DeployCheckState.NOT_CHECKED
            assert render_deploy_check(check).startswith('NOT CHECKED')

    def test_a_line_that_could_not_be_read_is_said(self, tmp_path):
        assert '1 line(s)' in judge_deploy(_pair(tmp_path), _OLD, _NEW, [None]).because

    def test_a_later_line_that_could_not_be_read_may_have_been_a_newer_comparison(self, tmp_path):
        pair = _pair(tmp_path)
        kept = _checkpoint(pair)
        check = judge_deploy(pair, _OLD, _NEW, [kept, None])
        assert check.state is DeployCheckState.NOT_CHECKED and 'could not be read' in check.because
        assert judge_deploy(pair, _OLD, _NEW, [None, kept]).state is DeployCheckState.CHECKED_SAME
        assert (judge_deploy(pair, _OLD, _NEW, [kept, None, kept]).state
                is DeployCheckState.CHECKED_SAME)

    def test_a_scenario_set_that_moved_since_is_said_and_the_answer_stands(self, tmp_path):
        kept = _checkpoint(_pair(tmp_path))
        same = judge_deploy(_pair(tmp_path), _OLD, _NEW, [kept])
        edited = judge_deploy(_pair(tmp_path, set_config_id='e' * 64), _OLD, _NEW, [kept])
        other = judge_deploy(_pair(tmp_path, scenario_set=tmp_path / 'my_other_set.json'),
                             _OLD, _NEW, [kept])
        assert {check.state for check in (same, edited, other)} == {DeployCheckState.CHECKED_SAME}
        assert same.set_moved == '' and '⚠️' not in render_deploy_check(same)
        assert 'the scenario set has changed since' in render_deploy_check(edited)
        assert 'names another scenario set now: my_other_set.json' in render_deploy_check(other)

    def test_settings_moved_since_are_not_checked(self, tmp_path):
        kept = _checkpoint(_pair(tmp_path))
        check = judge_deploy(_pair(tmp_path, strategy_part='t' * 64), _OLD, _NEW, [kept])
        assert check.state is DeployCheckState.NOT_CHECKED and 'settings' in check.because

    @pytest.mark.parametrize('moved', [{'definition_fingerprint': 'e' * 64},
                                       {'composite_key_version': 2}])
    def test_another_composite_definition_is_not_called_moved_settings(self, tmp_path, moved):
        kept = _checkpoint(_pair(tmp_path))
        check = judge_deploy(_pair(tmp_path, strategy_part='t' * 64, **moved), _OLD, _NEW, [kept])
        assert check.state is DeployCheckState.NOT_CHECKED
        assert 'another composite definition' in check.because

    def test_the_newest_comparison_of_the_two_stands_decides(self, tmp_path):
        pair = _pair(tmp_path)
        check = judge_deploy(pair, _OLD, _NEW, [
            _checkpoint(pair, verdict=ComparisonVerdict.DIFFERENT), _checkpoint(pair)])
        assert check.state is DeployCheckState.CHECKED_SAME


class TestTheRecord:

    def test_a_checkpoint_reads_back_as_it_was_kept(self, tmp_path, store):
        checkpoint = _checkpoint(_pair(tmp_path))
        store.append(checkpoint)
        assert store.read() == [checkpoint]

    def test_a_line_cut_off_is_said_and_costs_only_itself(self, tmp_path, store):
        checkpoint = _checkpoint(_pair(tmp_path))
        store.append(checkpoint)
        # Cut off inside a character of two bytes
        with (tmp_path / 'checkpoints.jsonl').open('ab') as stream:
            stream.write('{"checkpoint_id": "·'.encode('utf-8')[:-1])
        assert store.read() == [checkpoint, None]
        store.append(checkpoint)
        assert store.read() == [checkpoint, None, checkpoint]

    def test_it_lies_beside_the_configured_run_index(self):
        assert default_checkpoint_path().name == 'behaviour_checkpoints.jsonl'
