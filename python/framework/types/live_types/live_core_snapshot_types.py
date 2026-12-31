"""
FiniexTestingIDE - Live Telemetry Core Snapshot
Shared core of the live-telemetry frames (simulation batch + AutoTrader session).
"""

from dataclasses import dataclass
from typing import Optional

from python.framework.types.decision_logic_types import DecisionAwareness


@dataclass
class LiveCoreSnapshot:
    """
    The subset both live-telemetry frames share.

    Composed by LiveScenarioStats (simulation batch) and AutoTraderDisplayStats
    (AutoTrader session) so the common identity + portfolio basics live in one place
    and serialize identically for the viewer.

    Args:
        symbol: Trading symbol
        ticks_processed: Total ticks processed so far
        account_currency: The currency every amount here is in, '' before it is known
        balance: Current account balance — settled cash, the quote balance alone at spot
        equity: What the account is worth now: its balance and what it holds. None while it cannot
            be valued — before the first tick — never a zero
        initial_equity: What the account was worth at the first price, on the equity's own scale;
            None before that price. The change on screen is measured against it
        total_trades: Total completed trades
        winning_trades: Number of winning trades
        losing_trades: Number of losing trades
        last_awareness: Ephemeral narration from the decision logic (None until emitted)
    """
    symbol: str
    ticks_processed: int = 0
    account_currency: str = ''
    balance: float = 0.0
    equity: Optional[float] = None
    initial_equity: Optional[float] = None
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    last_awareness: Optional[DecisionAwareness] = None

    def equity_change(self) -> Optional[float]:
        """
        How far the account's value moved since the first price.

        Returns:
            The change in the account currency, or None while either value is missing
        """
        if self.equity is None or self.initial_equity is None:
            return None
        return self.equity - self.initial_equity

    def equity_change_pct(self) -> Optional[float]:
        """
        The same change as a share of the value at the first price.

        Returns:
            The change in percent, or None while it is unknown or there is nothing to divide by
        """
        change = self.equity_change()
        if change is None or not self.initial_equity or self.initial_equity < 0:
            return None
        return change / self.initial_equity * 100
