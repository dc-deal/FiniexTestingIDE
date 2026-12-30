"""
The behaviour comparison (#641): the same fixed backtest run on two code stands — what runs now
and what is to be deployed — step by step, and everything it built removed again.

1 paths    which paths changed between the stands; only documents, tests and comments → nothing
           to run
2 build    per stand a tree at its framework commit and a scratch data home holding its strategy
           repository at its strategy commit
3 run      old, then new, each a process of its own; each run's header proves which code it loaded
4 compare  the two runs' records, kind by kind, value by value; where a value differs, the new
           stand runs once more, and what its two runs disagree on is not judged
6 result   a verdict for each kind of record, and the whole
7 clean    the scratch folder removed, whatever happened before
8 record   for a deployment, a checkpoint: the result, and what the new stand computed on which
           inputs. The next comparison starts from that new stand and need not build it again where
           the inputs are the same; a checkpoint alone never says that something differs

The reach of the runs — which changed lines no run executed — is a later part of the issue. A
commit says that code changed; only the runs say whether what the strategy does changed.
"""

import json
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.data_home import relative_in_data_home
from python.framework.behaviour_comparison.behaviour_checkpoint_store import (
    BehaviourCheckpointStore,
)
from python.framework.behaviour_comparison.changed_path_classifier import (
    classify_changed_paths,
    same_python_code,
)
from python.framework.behaviour_comparison.fixed_run_inputs import (
    FixedRunInputs,
    measure_fixed_run_inputs,
    moved_inputs,
)
from python.framework.behaviour_comparison.run_record_comparison import (
    compare_record_digests,
    compare_run_records,
    digest_method,
    digest_run_records,
    disagreeing_paths,
    read_scenario_figures,
)
from python.framework.behaviour_comparison.stand_commits_resolver import (
    StandRevisions,
    resolve_stands,
)
from python.framework.behaviour_comparison.stand_home_builder import StandHomeBuilder
from python.framework.constants.behaviour_comparison_constants import (
    COMPARISON_ID_FORMAT,
    SCENARIO_SET_NAME_PATTERN,
    SCRATCH_DIR_PATTERN,
    SECOND_RUN_LABEL,
)
from python.framework.reporting.divergence_report_coordinator import newest_run_named
from python.framework.store.entry_members.run_entry_reader import RunEntryReader
from python.framework.types.behaviour_checkpoint_types import BehaviourCheckpoint
from python.framework.types.behaviour_comparison_types import (
    BehaviourComparison,
    ChangedPaths,
    CheckpointPair,
    CheckpointUse,
    ComparedRepository,
    ComparisonEnding,
    ComparisonStand,
    ComparisonStandRun,
    ComparisonStep,
    StandCommits,
)
from python.framework.utils.file_utils import create_directory
from python.framework.utils.git_info_utils import (
    changed_paths_between,
    get_framework_root,
    read_files_at_commits,
)
from python.framework.utils.tree_backtest_utils import (
    RAN_EXIT_CODES,
    error_lines,
    run_backtest_in_tree,
)
from python.framework.validators.behaviour_comparison_validator import (
    judge_loaded_code,
    judge_result,
)

# What every stand's backtest runs with: no bytecode written into its trees, so the strategy
# repository reads as committed to the run's own code identity
_STAND_ENVIRONMENT = {'PYTHONDONTWRITEBYTECODE': '1'}


class BehaviourComparisonCoordinator:
    """
    Runs one behaviour comparison.

    Args:
        scenario_set: The scenario set both stands run
        old_revisions: The stand that runs now — (framework revision, strategy revision or None)
        new_revisions: The stand that is to be deployed, in the same form
        framework_root: The framework repository; None for the repository this code runs from
        strategy_root: The strategy repository; None where the stands name no strategy revision
        extra_environment: Variables added to each stand's backtest, such as a scratch HOME in a
            test; None adds nothing
        pair: The deployment it is made for, whose set is the scenario set; None compares code alone
            and keeps no checkpoint
    """

    def __init__(self, scenario_set: Path,
                 old_revisions: StandRevisions, new_revisions: StandRevisions,
                 framework_root: Optional[str] = None, strategy_root: Optional[str] = None,
                 extra_environment: Optional[Dict[str, str]] = None,
                 pair: Optional[CheckpointPair] = None):
        self._scenario_set = scenario_set
        self._old_revisions = old_revisions
        self._new_revisions = new_revisions
        self._framework_root = framework_root or get_framework_root() or ''
        self._strategy_root = strategy_root
        self._pair = pair
        self._store = BehaviourCheckpointStore()
        self._inputs: Optional[FixedRunInputs] = None
        self._reference: Optional[BehaviourCheckpoint] = None
        self._environment = {**_STAND_ENVIRONMENT, **(extra_environment or {})}

    def run(self) -> BehaviourComparison:
        """
        The comparison, from the revisions to its clean-up.

        Returns:
            What each step found, and where and why it ended
        """
        comparison_id = datetime.now(timezone.utc).strftime(COMPARISON_ID_FORMAT)
        refusal, old, new = self._resolve()
        comparison = BehaviourComparison(
            comparison_id=comparison_id, scenario_set=str(self._scenario_set),
            old=old or StandCommits(self._old_revisions[0]),
            new=new or StandCommits(self._new_revisions[0]), pair=self._pair)
        if refusal:
            return _ended(comparison, ComparisonStep.PATHS, ComparisonEnding.REFUSED, refusal,
                          cleaned_up=True)
        refusal = self._paths(comparison)
        if refusal:
            return _ended(comparison, ComparisonStep.PATHS, ComparisonEnding.REFUSED, refusal,
                          cleaned_up=True)
        if not any(paths.executable for paths in comparison.changed_paths):
            _ended(comparison, ComparisonStep.PATHS, ComparisonEnding.NO_EXECUTABLE_CHANGE,
                   'no executable path changed — nothing to run', cleaned_up=True)
            self._keep_checkpoint(comparison)
            return comparison
        scratch = Path(tempfile.gettempdir()) / SCRATCH_DIR_PATTERN.format(
            comparison_id=comparison_id)
        try:
            self._build_and_run(comparison, scratch)
            self._keep_checkpoint(comparison)
            return comparison
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
            comparison.cleaned_up = not scratch.exists()

    def _resolve(self) -> Tuple[str, Optional[StandCommits], Optional[StandCommits]]:
        """
        Both stands' revisions as full commits, and the scenario set checked.

        Returns:
            (why the comparison cannot start, '' where it can; the old stand; the new stand)
        """
        if not self._scenario_set.is_file():
            return f'there is no scenario set at {self._scenario_set}', None, None
        if _configured_run_index().is_absolute():
            return ('the configured run index is an absolute path, so a stand\'s scratch home '
                    'cannot hold one of its own'), None, None
        return resolve_stands(self._framework_root, self._strategy_root, self._old_revisions,
                              self._new_revisions)

    def _paths(self, comparison: BehaviourComparison) -> str:
        """
        Step 1: each taking-part repository's changed paths, classified.

        Args:
            comparison: The comparison, its stands resolved

        Returns:
            Why the paths could not be read; '' where they were
        """
        pairs = [(ComparedRepository.FRAMEWORK, self._framework_root,
                  comparison.old.framework_commit, comparison.new.framework_commit)]
        if comparison.old.strategy_commit is not None and self._strategy_root is not None:
            pairs.append((ComparedRepository.STRATEGY, self._strategy_root,
                          comparison.old.strategy_commit, comparison.new.strategy_commit or ''))
        changed: List[ChangedPaths] = []
        for repository, root, old_commit, new_commit in pairs:
            paths = changed_paths_between(root, old_commit, new_commit)
            if paths is None:
                return f'git could not say which paths of the {repository.value} repository changed'
            comment_only = _comment_only(root, old_commit, new_commit, paths)
            if comment_only is None:
                return (f'git could not read the changed Python files of the {repository.value} '
                        f'repository')
            changed.append(classify_changed_paths(repository, paths, comment_only))
        comparison.changed_paths = changed
        return ''

    def _build_and_run(self, comparison: BehaviourComparison,
                       scratch: Path) -> BehaviourComparison:
        """
        Steps 2 to 6: the stands built and run, old first, and held against each other. Where a
        checkpoint measured the old stand on the same inputs, only the new one is built and run
        first, and the old one follows only if a digest differs.

        Args:
            comparison: The comparison, its paths read
            scratch: Its scratch folder

        Returns:
            The comparison as it ended
        """
        builder = StandHomeBuilder(self._framework_root, self._strategy_root)
        if comparison.pair is not None:
            self._inputs = measure_fixed_run_inputs(self._scenario_set)
            self._reference = self._store.newest_measuring(comparison.pair, comparison.old)
            comparison.checkpoint_use = _use_of(self._reference, self._inputs.digests)
        use = comparison.checkpoint_use
        if use is None or not use.may_stand_in() or self._reference is None:
            if self._run_stands(comparison, builder, scratch,
                                (ComparisonStand.OLD, ComparisonStand.NEW)):
                return self._compare(comparison)
            return comparison
        if not self._run_stands(comparison, builder, scratch, (ComparisonStand.NEW,)):
            return comparison
        new = comparison.run_of(ComparisonStand.NEW)
        new_dir = _run_dir(new) if new is not None else None
        if new_dir is None:
            return _no_run_directory(comparison)
        agreeing, use.differing_records = compare_record_digests(
            self._reference.behaviour, digest_run_records(new_dir))
        if use.stands_in():
            comparison.records = agreeing
            return self._judge(comparison)
        if not self._run_stands(comparison, builder, scratch, (ComparisonStand.OLD,)):
            return comparison
        old = comparison.run_of(ComparisonStand.OLD)
        old_dir = _run_dir(old) if old is not None else None
        if old_dir is None:
            return _no_run_directory(comparison)
        use.not_reproduced = compare_record_digests(
            self._reference.behaviour, digest_run_records(old_dir))[1]
        return self._compare(comparison)

    def _run_stands(self, comparison: BehaviourComparison, builder: StandHomeBuilder,
                    scratch: Path, stands: Tuple[ComparisonStand, ...]) -> bool:
        """
        Steps 2 and 3 for some stands: all of them built, then run in their order.

        Args:
            comparison: The comparison; the stands join its runs, old first, and it ends here where
                one of them fails
            builder: What builds a stand
            scratch: The comparison's scratch folder
            stands: The stands

        Returns:
            Whether every one of them ran on its own code
        """
        started = time.monotonic()
        built_runs: List[ComparisonStandRun] = []
        for stand in stands:
            commits = comparison.old if stand is ComparisonStand.OLD else comparison.new
            stand_dir = create_directory(scratch / stand.value,
                                         'a behaviour comparison stand\'s scratch folder')
            built = builder.build(ComparisonStandRun(stand=stand, commits=commits), stand_dir)
            built_runs.append(built)
            if built.failed_because:
                comparison.runs = _old_first(comparison.runs + built_runs)
                _ended(comparison, ComparisonStep.BUILD, ComparisonEnding.REFUSED,
                       f'the {stand.value} stand could not be built: {built.failed_because}')
                return False
        comparison.build_seconds = (comparison.build_seconds or 0.0) + time.monotonic() - started
        ran = [self._run_stand(comparison.comparison_id, run) for run in built_runs]
        comparison.runs = _old_first(comparison.runs + ran)
        failed = [run for run in ran if run.failed_because]
        if failed:
            _ended(comparison, ComparisonStep.RUN, ComparisonEnding.STAND_FAILED,
                   f'the {failed[0].stand.value} stand {failed[0].failed_because}')
        return not failed

    def _compare(self, comparison: BehaviourComparison) -> BehaviourComparison:
        """
        Step 4: the two runs' records held against each other, the new stand run once more where a
        value differs.

        Args:
            comparison: The comparison, both stands run on their own code

        Returns:
            The comparison as it ended
        """
        old, new = comparison.runs
        old_dir, new_dir = _run_dir(old), _run_dir(new)
        if old_dir is None or new_dir is None:
            return _no_run_directory(comparison)
        comparison.records = compare_run_records(old_dir, new_dir)
        if any(record.differences for record in comparison.records):
            again = self._run_stand(comparison.comparison_id,
                                    ComparisonStandRun(stand=ComparisonStand.NEW,
                                                       commits=new.commits, tree=new.tree,
                                                       home=new.home),
                                    label=SECOND_RUN_LABEL)
            comparison.second_run = again
            again_dir = _run_dir(again) if not again.failed_because else None
            if again_dir is None:
                return _ended(comparison, ComparisonStep.COMPARE, ComparisonEnding.STAND_FAILED,
                              f'the new stand\'s second run '
                              f'{again.failed_because or "left no run directory"}')
            comparison.second_run_disagrees = compare_run_records(new_dir, again_dir)
        return self._judge(comparison)

    def _judge(self, comparison: BehaviourComparison) -> BehaviourComparison:
        """
        Step 6: the result — unless an input moved while the stands ran, because then the two did
        not read the same.

        Args:
            comparison: The comparison, its records held against each other

        Returns:
            The comparison as it ended
        """
        if self._inputs is not None:
            moved = moved_inputs(self._inputs.digests,
                                 measure_fixed_run_inputs(self._scenario_set).digests)
            # An input nobody could determine did not move here; it only keeps the checkpoint from
            # standing in later
            moved = [name for name in moved if self._inputs.digests.get(name) is not None]
            if moved:
                return _ended(comparison, ComparisonStep.COMPARE, ComparisonEnding.INPUTS_MOVED,
                              f'{" and ".join(moved)} moved while the stands ran, so the two may '
                              f'not have read the same — run it again')
        comparison.verdict, comparison.result_lines = judge_result(
            comparison.records, comparison.second_run_disagrees)
        return _ended(comparison, ComparisonStep.RESULT, ComparisonEnding.COMPARED,
                      comparison.verdict.summary())

    def _keep_checkpoint(self, comparison: BehaviourComparison) -> None:
        """
        Step 8: what a comparison that ended as intended leaves behind for its deployment. Runs
        before the scratch folder goes, because it reads the new stand's run.

        A new stand that does not reproduce itself leaves its result and no behaviour: one of its
        two runs is no measure of what it computes.

        Args:
            comparison: The comparison as it ended
        """
        pair = comparison.pair
        if pair is None or not comparison.ending.is_intended():
            return
        new = comparison.run_of(ComparisonStand.NEW)
        new_dir = _run_dir(new) if new is not None else None
        reproduces = not disagreeing_paths(comparison.second_run_disagrees)
        try:
            self._store.append(BehaviourCheckpoint(
                checkpoint_id=comparison.comparison_id,
                compared_at=datetime.now(timezone.utc), bot_id=pair.bot_id, symbol=pair.symbol,
                profile=pair.profile, scenario_set=pair.scenario_set.name,
                set_config_id=pair.set_config_id, strategy_part=pair.strategy_part,
                definition_fingerprint=pair.definition_fingerprint,
                composite_key_version=pair.composite_key_version, old=comparison.old,
                new=comparison.new, ending=comparison.ending, verdict=comparison.verdict,
                result_lines=comparison.result_lines, digest_method=digest_method(),
                inputs=self._inputs.digests if self._inputs is not None else {},
                rendered_config_id=(self._inputs.rendered_config_id if self._inputs is not None
                                    else None),
                behaviour=(digest_run_records(new_dir) if new_dir is not None and reproduces
                           else []),
                figures=read_scenario_figures(new_dir) if new_dir is not None else []))
        except OSError as error:
            comparison.checkpoint_failure = f'{type(error).__name__}: {error}'
            return
        comparison.checkpoint_kept = True

    def _run_stand(self, comparison_id: str, run: ComparisonStandRun,
                   label: Optional[str] = None) -> ComparisonStandRun:
        """
        Step 3 for one stand: its backtest, its run found, the code it loaded judged.

        Args:
            comparison_id: The comparison's id
            run: The stand, built; changed in place
            label: What its scenario set's name carries in place of the stand; None for the stand

        Returns:
            The stand as it ran
        """
        home = Path(run.home)
        set_name = SCENARIO_SET_NAME_PATTERN.format(comparison_id=comparison_id,
                                                    stand=label or run.stand.value)
        set_path = self._stand_set(home, set_name)
        started = time.monotonic()
        completed = run_backtest_in_tree(Path(run.tree), home, set_path, self._environment)
        run.run_seconds = time.monotonic() - started
        if completed.returncode not in RAN_EXIT_CODES:
            run.failed_because = (f'ended its backtest with exit code {completed.returncode}: '
                                  f'{error_lines(completed.stdout + completed.stderr)}')
            return run
        index_path = home / _configured_run_index()
        run.run_id = newest_run_named(set_name, index_path=index_path)
        if run.run_id is None:
            run.failed_because = f'wrote no run named {set_name} into its run index'
            return run
        header = RunEntryReader(run_index_path=index_path).read_header(run.run_id)
        return judge_loaded_code(header.code_identity if header is not None else None, run,
                                 self._strategy_clone(home, run))

    def _stand_set(self, home: Path, set_name: str) -> Path:
        """
        The scenario set as one stand runs it: the given set, renamed so its run is found by name.

        Args:
            home: The stand's home, where the copy is written
            set_name: The name the copy carries

        Returns:
            The copy's path
        """
        document = json.loads(self._scenario_set.read_text(encoding='utf-8'))
        document['scenario_set_name'] = set_name
        path = home / f'{set_name}.json'
        path.write_text(json.dumps(document, indent=2), encoding='utf-8')
        return path

    def _strategy_clone(self, home: Path, run: ComparisonStandRun) -> Optional[Path]:
        """
        Where the stand's strategy repository was cloned.

        Args:
            home: The stand's home
            run: The stand

        Returns:
            The clone's directory; None where no strategy repository takes part
        """
        if run.commits.strategy_commit is None or self._strategy_root is None:
            return None
        relative = relative_in_data_home(self._strategy_root)
        return home / relative if relative is not None else None


def _use_of(reference: Optional[BehaviourCheckpoint],
            inputs: Dict[str, Optional[str]]) -> Optional[CheckpointUse]:
    """
    Whether a checkpoint can stand in for the old stand, before anything runs.

    Args:
        reference: The checkpoint that measured the old stand; None without one
        inputs: The inputs as they stand now

    Returns:
        What keeps it from standing in, if anything; None without a checkpoint
    """
    if reference is None:
        return None
    return CheckpointUse(checkpoint_id=reference.checkpoint_id,
                         moved_inputs=moved_inputs(reference.inputs, inputs),
                         other_method=reference.digest_method != digest_method())


def _old_first(runs: List[ComparisonStandRun]) -> List[ComparisonStandRun]:
    """
    The stands' runs in their order.

    Args:
        runs: The runs

    Returns:
        The old stand's before the new stand's
    """
    return sorted(runs, key=lambda run: run.stand is ComparisonStand.NEW)


def _no_run_directory(comparison: BehaviourComparison) -> BehaviourComparison:
    """
    The comparison, ended because a stand's run cannot be read.

    Args:
        comparison: The comparison

    Returns:
        The comparison
    """
    return _ended(comparison, ComparisonStep.COMPARE, ComparisonEnding.STAND_FAILED,
                  'a stand\'s run directory is not in its run index')


def _comment_only(root: str, old_commit: str, new_commit: str,
                  paths: List[str]) -> Optional[List[str]]:
    """
    The changed Python files whose syntax tree both commits share.

    Args:
        root: The repository
        old_commit: The old stand's commit
        new_commit: The new stand's commit
        paths: The changed paths

    Returns:
        Those files, in the order given; None where git could not read them
    """
    python_paths = [path for path in paths if path.endswith('.py')]
    texts = read_files_at_commits(root, [(commit, path) for path in python_paths
                                         for commit in (old_commit, new_commit)])
    if texts is None:
        return None
    return [path for path in python_paths
            if same_python_code(texts[(old_commit, path)], texts[(new_commit, path)])]


def _run_dir(run: ComparisonStandRun) -> Optional[Path]:
    """
    Where a stand's run wrote its records.

    Args:
        run: The stand as it ran

    Returns:
        The run's directory; None where its run is not in its home's run index
    """
    if not run.run_id:
        return None
    return RunEntryReader(run_index_path=Path(run.home) / _configured_run_index()).run_dir(
        run.run_id)


def _configured_run_index() -> Path:
    """
    The run index as the configuration writes it, before any home resolves it.

    Read from the configuration as written, not from the resolved logging block: a stand's
    process resolves that value under ITS home, while this process resolves it under its own — or,
    in the test session, has it redirected.

    Returns:
        The configured path — relative to a data home, unless the configuration names an
        absolute one
    """
    return Path(str(AppConfigManager().get_config()['file_logging']['run_index']))


def _ended(comparison: BehaviourComparison, step: ComparisonStep, ending: ComparisonEnding,
           because: str, cleaned_up: bool = False) -> BehaviourComparison:
    """
    The comparison, ended.

    Args:
        comparison: The comparison
        step: The step it ended in
        ending: How
        because: Why, in a sentence
        cleaned_up: Whether nothing of it is left — True where it built nothing

    Returns:
        The comparison
    """
    comparison.ended_in_step = step
    comparison.ending = ending
    comparison.ended_because = because
    comparison.cleaned_up = cleaned_up
    return comparison
