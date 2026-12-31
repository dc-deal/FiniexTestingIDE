"""
What the record says before a deploy (#641): whether the code stand to be deployed was compared
with the one that runs now, for this deployment as it is configured.

Answered from the kept checkpoints alone, without running anything. A deployment nobody compared
reads NOT CHECKED with the reason, never as the same. It informs: a start does not ask it, because
the comparison runs where the tick archive lies and the bot runs somewhere else.
"""

from pathlib import Path
from typing import List, Optional

from python.framework.behaviour_comparison.behaviour_checkpoint_store import (
    BehaviourCheckpointStore,
)
from python.framework.behaviour_comparison.checkpoint_pair import resolve_checkpoint_pair
from python.framework.behaviour_comparison.stand_commits_resolver import (
    StandRevisions,
    resolve_stands,
)
from python.framework.types.behaviour_checkpoint_types import (
    BehaviourCheckpoint,
    DeployCheck,
    DeployCheckState,
)
from python.framework.types.behaviour_comparison_types import (
    CheckpointPair,
    ComparisonVerdict,
    StandCommits,
)
from python.framework.utils.git_info_utils import get_framework_root

# What a comparison's result means for the deploy; UNSEEN compared nothing
_STATE_OF_VERDICT = {
    ComparisonVerdict.IDENTICAL: DeployCheckState.CHECKED_SAME,
    ComparisonVerdict.RESHAPED: DeployCheckState.CHECKED_SAME,
    ComparisonVerdict.DIFFERENT: DeployCheckState.CHECKED_DIFFERENT,
    ComparisonVerdict.UNSTABLE: DeployCheckState.CHECKED_UNSTABLE,
    ComparisonVerdict.UNSEEN: DeployCheckState.NOT_CHECKED,
}


def check_deploy(profile: Path, old: StandRevisions, new: StandRevisions,
                 framework_root: Optional[str] = None,
                 strategy_root: Optional[str] = None) -> DeployCheck:
    """
    What the record says about moving a deployment from one code stand to another.

    Args:
        profile: The deployment's AutoTrader profile
        old: The stand that runs now — (framework revision, strategy revision or None)
        new: The stand that is to be deployed, in the same form
        framework_root: The framework repository; None for the repository this code runs from
        strategy_root: The strategy repository; None where the stands name no strategy revision

    Returns:
        The answer, with what it rests on
    """
    refusal, old_stand, new_stand = resolve_stands(framework_root or get_framework_root() or '',
                                                   strategy_root, old, new)
    if refusal or old_stand is None or new_stand is None:
        return DeployCheck(DeployCheckState.NOT_CHECKED, refusal)
    pair, no_pair = resolve_checkpoint_pair(profile)
    if pair is None:
        return DeployCheck(DeployCheckState.NOT_CHECKED, no_pair, old=old_stand, new=new_stand)
    return judge_deploy(pair, old_stand, new_stand, BehaviourCheckpointStore().read())


def judge_deploy(pair: CheckpointPair, old: StandCommits, new: StandCommits,
                 record: List[Optional[BehaviourCheckpoint]]) -> DeployCheck:
    """
    The answer for a deployment and two code stands, from the record given.

    Args:
        pair: The deployment
        old: The stand that runs now
        new: The stand that is to be deployed
        record: The kept checkpoints, oldest first; None for a line that could not be read

    Returns:
        The answer; the newest checkpoint of these two stands decides, and where a later line could
        not be read, nobody knows whether it was a newer one
    """
    found = [index for index, checkpoint in enumerate(record)
             if checkpoint is not None and checkpoint.bot_id == pair.bot_id
             and checkpoint.symbol == pair.symbol
             and checkpoint.old == old and checkpoint.new == new]
    unreadable = record.count(None)
    if not found:
        because = 'no comparison of these two stands is recorded for this deployment'
        if unreadable:
            because += (f'; {unreadable} line(s) of the record could not be read, and one of them '
                        f'may have been it')
        return _answer(DeployCheckState.NOT_CHECKED, because, pair, old, new)
    newest = record[found[-1]]
    if None in record[found[-1]:]:
        return _answer(DeployCheckState.NOT_CHECKED,
                       f'a line of the record later than comparison {newest.checkpoint_id} could not '
                       f'be read and may have been a newer one — compare the two stands again', pair,
                       old, new, newest)
    if (newest.composite_key_version, newest.definition_fingerprint) != (
            pair.composite_key_version, pair.definition_fingerprint):
        return _answer(DeployCheckState.NOT_CHECKED,
                       f'comparison {newest.checkpoint_id} names its strategy under another composite '
                       f'definition, so nobody can say whether it was this one', pair, old, new,
                       newest)
    if newest.strategy_part != pair.strategy_part:
        return _answer(DeployCheckState.NOT_CHECKED,
                       f'comparison {newest.checkpoint_id} was made for other strategy settings than '
                       f'the profile holds now', pair, old, new, newest)
    if newest.verdict is None:
        return _answer(DeployCheckState.CHECKED_SAME, 'no executable path changed', pair, old, new,
                       newest)
    return _answer(_STATE_OF_VERDICT[newest.verdict], newest.verdict.summary(), pair, old, new,
                   newest)


def _answer(state: DeployCheckState, because: str, pair: CheckpointPair, old: StandCommits,
            new: StandCommits, checkpoint: Optional[BehaviourCheckpoint] = None) -> DeployCheck:
    """
    An answer for a deployment that forms a pair.

    Args:
        state: The answer
        because: What it rests on
        pair: The deployment
        old: The stand that runs now
        new: The stand that is to be deployed
        checkpoint: The checkpoint it rests on; None without one

    Returns:
        The answer
    """
    return DeployCheck(state=state, because=because, bot_id=pair.bot_id, symbol=pair.symbol,
                       old=old, new=new, checkpoint=checkpoint,
                       set_moved=_set_moved(pair, checkpoint) if checkpoint is not None else '')


def _set_moved(pair: CheckpointPair, checkpoint: BehaviourCheckpoint) -> str:
    """
    What became of the scenario set since a comparison. A set that was edited does not undo the
    result: the comparison asked whether the code does the same, on the set as it stood.

    Args:
        pair: The deployment as it is configured now
        checkpoint: The comparison's checkpoint

    Returns:
        A sentence; '' where the profile names the same set and its content is the same
    """
    if checkpoint.scenario_set != pair.scenario_set.name:
        return f'the profile names another scenario set now: {pair.scenario_set.name}'
    if checkpoint.set_config_id != pair.set_config_id:
        return 'the scenario set has changed since the comparison'
    return ''
