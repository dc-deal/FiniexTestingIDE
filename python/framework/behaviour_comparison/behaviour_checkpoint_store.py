"""
The checkpoints behaviour comparisons leave behind (#641).

A RECORD store of ONE append-only JSONL file at the root of the run tree, laid out like the fixture
productions' record (#576): read whole, a line per deploy, so it needs no index. Its location is
derived from the run index's, never configured a second time — which also puts it under a test
session's isolated run tree.

A checkpoint is looked for by bot and code stand. That is why it is no entry of the divergence
store, which is opened by a report id. Both stands' runs are gone when it is written, so nothing can
derive it again: whoever clears the run tree loses the evidence that a deploy was checked, and every
deploy reads as not checked again.
"""

from pathlib import Path
from typing import List, Optional

from python.configuration.app_config_manager import AppConfigManager
from python.framework.types.behaviour_checkpoint_types import BehaviourCheckpoint
from python.framework.types.behaviour_comparison_types import CheckpointPair, StandCommits
from python.framework.utils.record_line_utils import append_record_line, read_record_lines

BEHAVIOUR_CHECKPOINT_FILE = 'behaviour_checkpoints.jsonl'


class BehaviourCheckpointStore:
    """
    The checkpoints of every deployment.

    Args:
        path: The record file; beside the configured run index when not given
    """

    def __init__(self, path: Optional[Path] = None):
        self._path = path if path is not None else default_checkpoint_path()

    def append(self, checkpoint: BehaviourCheckpoint) -> None:
        """
        Keep one checkpoint.

        Args:
            checkpoint: The checkpoint
        """
        append_record_line(self._path, checkpoint, holds='the behaviour checkpoints')

    def read(self) -> List[Optional[BehaviourCheckpoint]]:
        """
        Every checkpoint, oldest first.

        Returns:
            One entry per line of the record; None for a line that could not be read
        """
        return read_record_lines(self._path, BehaviourCheckpoint)

    def newest_measuring(self, pair: CheckpointPair,
                         stand: StandCommits) -> Optional[BehaviourCheckpoint]:
        """
        The newest checkpoint of a deployment that measured what one code stand computes. A line that
        could not be read is passed over: at worst the old stand is built again.

        Args:
            pair: The deployment
            stand: The code stand

        Returns:
            The checkpoint whose new stand it was and that kept its behaviour; None without one
        """
        found = [checkpoint for checkpoint in self.read()
                 if checkpoint is not None and checkpoint.bot_id == pair.bot_id
                 and checkpoint.symbol == pair.symbol and checkpoint.new == stand and checkpoint.behaviour]
        return found[-1] if found else None


def default_checkpoint_path() -> Path:
    """
    The record's location: the root of the run tree, beside the run index.

    Returns:
        The record file
    """
    run_index = AppConfigManager().get_file_logging_config_object().run_index
    return Path(run_index).parent / BEHAVIOUR_CHECKPOINT_FILE
