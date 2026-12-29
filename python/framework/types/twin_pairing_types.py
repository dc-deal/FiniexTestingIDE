"""
The twin pairing as a run records and serves it (#628): which backtest the session was held against
and what the start found, as it stood when the session started — written once, on the run header.
"""

from pathlib import Path
from typing import Any, List, Optional

from python.framework.types.composite_types import TwinPairing, TwinPairingState
from python.framework.types.served_model import ServedModel


class StrategyChange(ServedModel):
    """One strategy setting the named set and the session hold differently."""

    setting: str
    """The strategy setting the two sides hold differently, by its path in the configuration."""

    set_value: Optional[Any] = None
    """What the setting holds in the scenario set the profile names."""

    session_value: Optional[Any] = None
    """What the setting holds in the session."""


class TwinPairingRecord(ServedModel):
    """What a session's start found when it held its strategy against the backtest its profile names."""

    state: TwinPairingState
    """What the comparison with the named backtest found."""

    tested_by: Optional[str] = None
    """
    The scenario set the profile names as the test of its strategy. Its file name, never a path. Null
    where the profile names no backtest.
    """

    set_config_id: Optional[str] = None
    """
    The identity of the content of the named scenario set. It is the id a backtest of that set records
    as `config_id`, so join the backtests on it. Null where the profile names no backtest, and where
    the set was not read.
    """

    set_rendered_config_id: Optional[str] = None
    """
    The identity of the rendered scenario set the session was held against. It was rendered with this
    machine's settings, so do not join on it. Null where `set_config_id` is, and where the set could
    not be rendered or kept.
    """

    set_composite_strategy: Optional[str] = None
    """The strategy part of the scenario set's composite key. Null unless the comparison was made."""

    session_composite_strategy: Optional[str] = None
    """
    The strategy part of the session's composite key. Null where the profile names no backtest, and
    where the session's own could not be made.
    """

    reason: Optional[str] = None
    """
    The reason for what the row states. Here it says in a sentence why the comparison could not be made,
    without an error's text or a path, which only the session's log holds. Null where it was made, and
    where the profile names no backtest.
    """

    left_out: Optional[List[str]] = None
    """
    The scenarios of the set that cannot be compared, each with why. Empty where none was left out,
    null where the set was not read.
    """

    strategy_changes: List[StrategyChange] = []
    """The strategy settings that differ. Empty unless `state` is `different`."""

    @classmethod
    def of(cls, pairing: TwinPairing) -> 'TwinPairingRecord':
        """
        The record of a comparison, as the header serves it.

        Args:
            pairing: The comparison

        Returns:
            Its record
        """
        read = pairing.set_path is not None
        return cls(
            state=pairing.state,
            tested_by=(Path(pairing.set_path or pairing.tested_by).name if pairing.tested_by
                       else None),
            set_config_id=pairing.set_config_id,
            set_rendered_config_id=pairing.set_rendered_config_id,
            set_composite_strategy=pairing.set_strategy,
            session_composite_strategy=pairing.session_strategy,
            reason=pairing.reason or None,
            left_out=list(pairing.left_out) if read else None,
            strategy_changes=[StrategyChange(setting=change.setting, set_value=change.before,
                                             session_value=change.after)
                              for change in pairing.changes])
