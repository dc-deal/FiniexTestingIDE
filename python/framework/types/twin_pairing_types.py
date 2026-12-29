"""
The twin pairing as a run records and serves it (#628): which backtest the session was held against
and what the start found, as it stood when the session started — written once, on the run header.
"""

from pathlib import Path
from typing import Any, List, Optional

from python.framework.types.composite_types import TwinPairing, TwinPairingState
from python.framework.types.served_model import ServedModel


class StrategyChange(ServedModel):
    """
    One strategy setting the named set and the session hold differently.

    Args:
        setting: The setting's path in the rendered documents
        set_value: The named set's value; null where the set does not hold the setting
        session_value: The session's value; null where the session does not hold it
    """
    setting: str
    set_value: Optional[Any] = None
    session_value: Optional[Any] = None


class TwinPairingRecord(ServedModel):
    """
    What a session's start found when it held its strategy against the backtest its profile names.

    Args:
        state: same · different · not_checked · not_declared
        tested_by: The named set's file name — the name part of what the profile wrote, never a
            path; null where the profile names no backtest
        set_config_id: The content id of the named set's file as it stood at the start — the id
            a backtest of it records, so a reader holding the backtests joins on it; computed from
            the file, so it stands where the store could not freeze a copy; null where the set was
            not read, and where the profile names none
        set_rendered_config_id: The named set's rendered document, frozen at the start — what the
            session was held against; rendered under this machine's application settings, so it is
            no join key. Null where set_config_id is, and where it could not be rendered or frozen
        set_composite_strategy: The strategy part of the named set's composite key; null in every
            not_checked and not_declared state
        session_composite_strategy: The strategy part of the session's composite key; null where
            the session's configuration was not rendered, and where the profile names no backtest
        reason: Why the comparison could not be made, as a sentence — no error's text and no path,
            which only the session log carries; null where it was made
        left_out: The set's scenarios no twin can be, each with why; empty where none was left out,
            null where the set was not read
        strategy_changes: The strategy settings that differ, for different; empty otherwise
    """
    state: TwinPairingState
    tested_by: Optional[str] = None
    set_config_id: Optional[str] = None
    set_rendered_config_id: Optional[str] = None
    set_composite_strategy: Optional[str] = None
    session_composite_strategy: Optional[str] = None
    reason: Optional[str] = None
    left_out: Optional[List[str]] = None
    strategy_changes: List[StrategyChange] = []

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
