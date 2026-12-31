"""
The checkpoint a behaviour comparison leaves behind for a deployment (#641), and what the record
says about a deploy: which two code stands were compared for which bot, on which inputs, with which
result — and what the new stand computed, as one digest per kind of record.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from python.framework.types.behaviour_comparison_types import (
    ComparisonEnding,
    ComparisonVerdict,
    ResultLine,
    StandCommits,
)
from python.framework.types.store_member_types import RunEntryMemberId


class RecordDigest(BaseModel):
    """
    One kind of record of one run, as a digest.

    Args:
        member_id: The entry member that holds it
        digest: SHA-256 over its content without the fields a comparison ignores; None where the run
            wrote none
        empty: Whether nothing of its kind happened in the run
    """
    member_id: RunEntryMemberId
    digest: Optional[str] = None
    empty: bool = False


class ScenarioFigures(BaseModel):
    """
    What one scenario of the new stand's run came to, copied from that run's portfolio record.

    Args:
        scenario_name: The scenario
        currency: The currency of its account
        total_trades: How many positions it closed
        net_profit: What they made, in that currency
    """
    scenario_name: str
    currency: str
    total_trades: int
    net_profit: float


class BehaviourCheckpoint(BaseModel):
    """
    One comparison of two code stands, kept for the deployment it was made for.

    Args:
        checkpoint_id: The comparison's id
        compared_at: When it was made, UTC
        bot_id: The bot it was made for
        symbol: The symbol it trades
        profile: The deployment profile's file name
        scenario_set: The scenario set's file name
        set_config_id: The content id of that file as the comparison ran it
        strategy_part: The strategy part of the composite key profile and set shared
        definition_fingerprint: The composite definition that strategy part was made under
        composite_key_version: The version of the projection that made it
        old: The stand that ran then
        new: The stand that was to be deployed
        ending: How the comparison ended — only an intended ending is kept
        verdict: Its result; None where no executable path changed and nothing ran
        result_lines: The result, one line per verdict and kind of record
        digest_method: Identifies how the digests were made — which kinds of record, without which
            fields; digests made two ways are never held against each other
        inputs: Each input the runs read → its digest, None where it could not be determined; empty
            where nothing ran
        rendered_config_id: The id of the scenario set as rendered; None where nothing ran or it could
            not be rendered. It moves with a shipped default too, so it is no input of its own
        behaviour: What the new stand's run computed, one digest per kind of record; empty where
            nothing ran, or where the new stand does not reproduce itself
        figures: What each scenario of that run came to
    """
    checkpoint_id: str
    compared_at: datetime
    bot_id: str
    symbol: str
    profile: str
    scenario_set: str
    set_config_id: str
    strategy_part: str
    definition_fingerprint: str
    composite_key_version: int
    old: StandCommits
    new: StandCommits
    ending: ComparisonEnding
    verdict: Optional[ComparisonVerdict] = None
    result_lines: List[ResultLine] = Field(default_factory=list)
    digest_method: str
    inputs: Dict[str, Optional[str]] = Field(default_factory=dict)
    rendered_config_id: Optional[str] = None
    behaviour: List[RecordDigest] = Field(default_factory=list)
    figures: List[ScenarioFigures] = Field(default_factory=list)


class DeployCheckState(StrEnum):
    """
    What the record says about moving a deployment from one code stand to another.

    CHECKED_SAME: a comparison found the same values, or no executable change
    CHECKED_DIFFERENT: a comparison found a value that differs
    CHECKED_UNSTABLE: a comparison found that the new stand does not reproduce itself
    NOT_CHECKED: nobody compared these two stands for this deployment as it is configured — never
        read as the same
    """
    CHECKED_SAME = 'checked_same'
    CHECKED_DIFFERENT = 'checked_different'
    CHECKED_UNSTABLE = 'checked_unstable'
    NOT_CHECKED = 'not_checked'

    def exit_code(self) -> int:
        """
        The exit code the check ends the command with — a comparison's own codes.

        Returns:
            0 checked and the same · 3 checked, to be read before the deploy · 2 not checked
        """
        if self is DeployCheckState.CHECKED_SAME:
            return 0
        return 2 if self is DeployCheckState.NOT_CHECKED else 3


@dataclass(frozen=True)
class DeployCheck:
    """
    The record's answer for one deployment and two code stands.

    Args:
        state: The answer
        because: What it rests on, in a sentence
        bot_id: The bot; '' where the profile names no pair
        symbol: The symbol; '' where the profile names no pair
        old: The stand that runs now; None where a revision names no commit
        new: The stand that is to be deployed, the same way
        checkpoint: The checkpoint the answer rests on; None where there is none
        set_moved: What became of the scenario set since that comparison; '' where it is the same.
            The answer stands, and its reader learns what it rests on
    """
    state: DeployCheckState
    because: str
    bot_id: str = ''
    symbol: str = ''
    old: Optional[StandCommits] = None
    new: Optional[StandCommits] = None
    checkpoint: Optional[BehaviourCheckpoint] = None
    set_moved: str = ''
