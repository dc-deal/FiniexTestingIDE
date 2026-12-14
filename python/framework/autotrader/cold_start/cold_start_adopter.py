"""
FiniexTestingIDE - Cold-Start Adopter (#355 Phase 2)

On boot the executor's shadow state is empty while the venue still holds what an earlier
session left there. A bot that starts anyway trades beside its own open orders without seeing
them. This step rebuilds them — but only what is provably OURS.

**Ownership, not existence, decides what may be adopted.** A resting order carries the client
order id this bot minted (#473), so "mine" is a fact. A spot BALANCE carries no owner tag, so
"mine" would be a guess — balances are therefore not adopted here at all; what a bot may use is
declared capital, which is a different mechanism entirely.

Phase 1 built the classification this reuses, with the verdict inverted: mid-session a foreign
session key is a divergence, at boot it is a CANDIDATE.

The truth pull runs against the adapter directly rather than through the Reconciler. Adoption is
a boot step, not a reconcile cycle, and tying it to `reconciliation.enabled` would make it
disappear exactly where it is cheapest to exercise — a mock session.
"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional, Set, Tuple

from python.framework.autotrader.cold_start.boot_entry_booker import BootEntryBooker
from python.framework.autotrader.cold_start.boot_fill_reader import BootFillReader
from python.framework.decision_logic.abstract_decision_logic import AbstractDecisionLogic
from python.framework.logging.abstract_logger import AbstractLogger
from python.framework.persistence.cold_start_state_store import ColdStartStateStore
from python.framework.trading_env.live.live_trade_executor import LiveTradeExecutor
from python.framework.types.autotrader_types.cold_start_types import (
    AdoptedOrder,
    BootFill,
    BootFillClass,
    BootPremiseViolation,
    BootRead,
    ColdStartSituation,
    ColdStartVerdict,
    ConfigurationComparison,
    ConfigurationVerdict,
    SkippedOrder,
    SkipReason,
)
from python.framework.types.config_types.autotrader_defaults_config_types import ColdStartDefaults
from python.framework.types.live_types.reconciliation_types import BrokerOrder
from python.framework.types.persistence_types import (
    AcceptedForeignOrders,
    ColdStartPayload,
    OpenOrderCarryOver,
    PositionCarryOver,
)
from python.framework.types.trading_env_types.order_types import (
    RESTING_ORDER_TYPES,
    OrderDirection,
    OrderType,
)
from python.framework.types.validation_types import Severity, ValidationDomain, ValidationFinding
from python.framework.utils.broker_asset_utils import normalize_broker_asset
from python.framework.utils.connection_ladder import run_with_ladder
from python.framework.utils.run_id_utils import parse_client_order_id
from python.framework.validators.carry_over_configuration_validator import (
    accepted_notice,
    accepts_composite,
    composite_change_accepted_finding,
    composite_change_refusal,
    configuration_not_compared_finding,
    new_stretch_notice,
    not_compared_notice,
    partner_notice,
)

# Below this, a difference between the book and the venue's balance is float noise rather
# than a fact. One satoshi is the smallest unit any supported venue settles in, so a real
# divergence is always larger and a computed one is always smaller.
_BOOK_DUST = 1e-8

# The finding a start leaves when it books notes closed outside the bot (#627)
_BOOK_CLOSED_EXTERNALLY_CHECK = 'book_closed_externally'

# Skip reasons whose order carries a key of OUR shape, so its counter came from a session of
# THIS bot. A foreign symbol is excluded on purpose: position ids are numbered per bot.
_OUR_SHAPE_REASONS = (SkipReason.UNKNOWN_SESSION, SkipReason.IN_FLIGHT)


def _counter_of(position_id: str) -> int:
    """
    Read the counter out of an internal position id.

    Args:
        position_id: An id of the form pos_<symbol>_<counter>

    Returns:
        The counter, or 0 when the tail is not a number
    """
    tail = position_id.rsplit('_', 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _describe_order(order: BrokerOrder) -> str:
    """
    One resting order as a refusal names it.

    Args:
        order: The order as the venue reports it

    Returns:
        For example 'a sell limit of 0.004 at 71200.0'
    """
    side = 'buy' if order.direction == OrderDirection.LONG else 'sell'
    kind = order.order_type.value.replace('_', ' ')
    price = order.stop_price if order.stop_price is not None else order.price
    return f'a {side} {kind} of {order.lots:g} at {price}'


class ColdStartAdopter:
    """
    Reconstructs this bot's resting orders from broker truth, once, before the event loop.

    Args:
        executor: The live executor — adapter, session key, adoption surface, REST ladder
        store: The framework carry-over (the session keys of earlier runs)
        config: Cold-start defaults — enabled, adoption mode
        symbol: The traded symbol; one profile is one symbol, which is what lets an internal
            order id be rebuilt from a wire key that carries only the counter
        logger: Session logger — the channel that reaches the run outcome (§35)
        dry_run: True when no order of this session will reach the venue
        interactive: True when a human DECLARED they are watching this start (`--attended`)
            AND there is a terminal to answer into. A declaration, not an inference: a TTY
            proves nothing about whether anybody reads it
        decision_logic: Asked to answer for the situation (#493). None means nobody is asked,
            which is how the framework alone decides
        book_closed_externally: The position notes this one start declares closed outside the
            bot (`--book-closed-externally <id>`, #627); empty when none
    """

    def __init__(
        self,
        executor: LiveTradeExecutor,
        store: ColdStartStateStore,
        config: ColdStartDefaults,
        symbol: str,
        logger: AbstractLogger,
        dry_run: bool = False,
        interactive: bool = False,
        decision_logic: Optional[AbstractDecisionLogic] = None,
        session_end_orders: str = 'cancel',
        exclusive_account: bool = False,
        compare_configuration: Optional[
            Callable[[ColdStartPayload], ConfigurationComparison]] = None,
        accept_composite_change: Optional[str] = None,
        book_closed_externally: Optional[List[str]] = None,
    ):
        self._executor = executor
        self._store = store
        self._config = config
        self._symbol = symbol
        self._logger = logger
        self._dry_run = dry_run
        self._interactive = interactive
        self._decision_logic = decision_logic
        # #492: what this session will do with these very orders when it ends. The prompt
        # below is the one interactive, real-money decision the boot asks, so it has to
        # state the policy that will actually run rather than a behaviour that was removed.
        self._session_end_orders = session_end_orders
        # #489: the operator's DECLARATION that this account holds nothing but this bot's.
        # Not an inference — a balance carries no owner tag — and False by default, because
        # the shared account is what every existing profile assumes.
        self._exclusive_account = exclusive_account
        self._situation: Optional[ColdStartSituation] = None
        self._verdict: Optional[ColdStartVerdict] = None
        self._refusal: str = ''
        self._restored_count: int = 0
        # Session halves of every key OF OUR SHAPE the venue reported, whether we could
        # attribute it or not. The carry-over uses this to protect a key that a resting order
        # still depends on from being evicted by newer sessions.
        self._venue_session_keys: Set[str] = set()
        # #626: holds this session's configuration against the one the claims it takes over
        # were made under, and the composite one start accepts (--accept-composite-change <key>)
        self._compare_configuration = compare_configuration
        self._accept_composite_change = accept_composite_change
        self._configuration_comparison: Optional[ConfigurationComparison] = None
        self._configuration_finding: Optional[ValidationFinding] = None
        self._acceptance_notice = ''
        # #499: orders of another owner on this bot's instrument while the account is declared
        # exclusive — the boot holds the session's entries over them
        self._boot_premise_violation: Optional[BootPremiseViolation] = None
        # #627: the notes this start declares closed outside the bot, and those it took out
        self._book_closed_externally = list(book_closed_externally or [])
        self._closed_externally: List[PositionCarryOver] = []
        # #652: what the read of the venue's closed orders since the carry-over found; None where
        # the start read none
        self._boot_read: Optional[BootRead] = None
        # #652-B: the ids of the notes this start booked from the venue's execution
        self._booked_ids: Set[str] = set()
        self._closed_externally_finding: Optional[ValidationFinding] = None
        # #499: orders of another owner on this bot's instrument an operator accepted at an
        # earlier start and that still rest — they hold nothing, and the premise is still false
        self._accepted_foreign_refs: List[str] = []

    def get_configuration_comparison(self) -> Optional[ConfigurationComparison]:
        """
        What the configuration check found (#626).

        Returns:
            The comparison; None when none was made — a dry run, or no comparison wired
        """
        return self._configuration_comparison

    def get_configuration_finding(self) -> Optional[ValidationFinding]:
        """
        The finding the configuration check leaves on the run's record (#626).

        Returns:
            A warning when a change was accepted, or what was taken over could not be compared;
            None otherwise
        """
        return self._configuration_finding

    def get_acceptance_notice(self) -> str:
        """
        The notice of an accepted change, for the console before the first order (#626).

        Returns:
            The notice; '' when no change was accepted
        """
        return self._acceptance_notice

    def get_boot_read(self) -> Optional[BootRead]:
        """
        What the read of the venue's closed orders since the carry-over found (#652).

        Returns:
            The read; None where the start read none — a dry run, a margin session, a first start
        """
        return self._boot_read

    def get_boot_premise_violation(self) -> Optional[BootPremiseViolation]:
        """
        What the exclusivity check found on this bot's instrument (#499).

        Returns:
            The violation the boot holds the entries over; None when the start found none
        """
        return self._boot_premise_violation

    def get_closed_externally(self) -> List[PositionCarryOver]:
        """
        The notes this start took out of the book as closed outside the bot (#627).

        Returns:
            The notes; empty when it closed none
        """
        return list(self._closed_externally)

    def get_closed_externally_finding(self) -> Optional[ValidationFinding]:
        """
        The finding the start leaves on the run's record when it closed notes outside the bot (#627).

        Returns:
            A run-scoped warning; None when it closed none
        """
        return self._closed_externally_finding

    def get_accepted_foreign_refs(self) -> List[str]:
        """
        The orders of another owner on this bot's instrument that an operator accepted at an earlier
        start, and that still rest (#499).

        Returns:
            Their venue references; empty when none rest
        """
        return list(self._accepted_foreign_refs)

    def get_situation(self) -> Optional[ColdStartSituation]:
        """
        The boot situation as it was handed to the decision logic.

        Returns:
            The situation, or None for a dry run / an unreachable venue / before run()
        """
        return self._situation

    def get_refusal(self) -> str:
        """
        Why the boot was refused, as the session log says it — what an operator alert quotes.

        Returns:
            The refusal line, '' when the boot was not refused
        """
        return self._refusal

    def get_verdict(self) -> Optional[ColdStartVerdict]:
        """
        What the decision logic answered about the boot situation.

        Returns:
            The verdict, or None when nobody was asked or the answer was malformed
        """
        return self._verdict

    def get_venue_session_keys(self) -> Set[str]:
        """
        Session discriminators the venue reported on orders of our shape.

        Handed to the carry-over so it never evicts a key a resting order still depends on:
        eviction by recency alone would drop the key that owns an order still at the venue,
        and the successor would then read its own order as a stranger's.

        Returns:
            The session halves seen, attributable or not; empty before run()
        """
        return set(self._venue_session_keys)

    # ============================================
    # The boot step
    # ============================================

    def run(self) -> bool:
        """
        Pull broker truth, decide, adopt — or refuse to start.

        Returns:
            True to continue booting, False to abort the session before it trades
        """
        payload = self._store.load()
        known_keys = set(payload.session_keys)

        if self._dry_run:
            # A dry run cannot ask the venue anything: the adapter short-circuits its private
            # reads behind a sentinel and answers with an empty list. Reporting that as
            # "nothing of ours is resting" would be a statement about a venue we never
            # queried — and it would be made in exactly the mode an operator uses to rehearse.
            # So say what is true: this mode cannot see. Reading in a dry run is harmless and
            # free, and separating "do not WRITE" from "do not LOOK" is #304's job.
            self._logger.info(
                '🧬 Cold start (dry run): the venue was NOT queried — dry run suppresses the '
                'private reads, so nothing can be said about resting orders. The position '
                'book is not restored either: a rehearsal that closes remembered REAL '
                'positions with orders that never leave the process would report a book it '
                'does not have. Both paths are exercised by the cold-start suite and by a '
                'real run, not by a rehearsal.'
            )
            if self._book_closed_externally:
                self._logger.info(
                    f"🧬 Cold start (dry run): --book-closed-externally "
                    f"{' '.join(self._book_closed_externally)} is ignored — a dry run restores no "
                    f'position book, so there is no note to close.')
            # No skipped orders and no book: a dry run queried nothing and restored nothing,
            # so the carry-over's own high-water mark is all there is to go on.
            self._raise_counter_floor([], payload.highest_position_counter)
            return True

        broker_orders = self._pull_broker_orders()
        if broker_orders is None:
            return self._refuse(
                '❌ COLD START ABORTED — broker truth is unreachable, so the session cannot '
                'know what it already has resting at the venue. Starting blind is the one '
                'thing this step exists to prevent.'
            )

        # What the note offers, and whether this session may take it. Nothing is APPLIED in
        # this whole stretch: a boot that goes on to refuse must leave the executor exactly as
        # it found it, or the shutdown cleanup runs over positions the session never accepted
        # — before the first tick, which is where that cleanup dereferences the tick it does
        # not have yet.
        book = self._restorable_book(payload.open_positions)

        # #652: what the venue finished under our keys since the book was written. Read before the
        # balances, because a fill found here is the one reason to read them with an empty book
        self._boot_read = self._read_closed_since_write(payload, book, known_keys)
        found_fill = self._boot_read is not None and bool(self._boot_read.get_holding_fills())

        # Only asked when there is a book to hold against it. The ladder may be configured
        # to ABORT on a give-up (§43), so an unnecessary read is not merely a wasted REST
        # call — it is a way to end a boot over a number nobody needed.
        shortfall = 0.0
        balances: Optional[Dict[str, float]] = None
        if book or found_fill:
            balances = self._pull_broker_balances()
            if balances is None:
                self._logger.error(
                    '❌ Cold start: the venue\'s balances could not be read, so the position '
                    'book was NOT held against them. The orders side was readable, so the '
                    'session may start — but nothing has confirmed that the account still '
                    'covers the book.'
                )
        # #652-B: a buy the read proved joins the book as the note the stopped session would have
        # written — before the external close, the cross-check, the situation and the configuration
        # check, so all of them speak about the book this start will hold
        book = book + self._book_proven_entries(payload, book, broker_orders, balances)
        # #627: before the cross-check, the situation and the configuration check, so all three
        # speak about the book that remains
        book = self._take_out_closed_externally(book, balances)
        if (book or found_fill) and balances is not None:
            shortfall = self._cross_check_book(book, balances)

        ours, skipped = self._split(broker_orders, known_keys)
        self._report_unattributable(skipped)
        # #652 — a market order of ours still working at the venue: its fill may come yet, so it holds
        # the entries beside the fills the book does not hold, and the session never buys it twice
        self._hold_over_in_flight(skipped)
        # #652-D — of those, a market buy this session can follow to its end, decided before anything
        # is applied
        in_flight = self._in_flight_to_adopt(broker_orders, book)

        self._situation = self._build_situation(ours, skipped, book, shortfall)
        verdict = self._consult_algo(self._situation)
        self._verdict = verdict

        # Checked AFTER the situation is filed and the algo has seen it, so a refused boot
        # still leaves a full record — and deliberately WITHOUT consulting the verdict: the
        # hook may only lift the one refusal the framework makes for lack of an ANSWER
        # (#493), and this one is made for lack of exclusivity, which no algo can supply.
        if not self._check_exclusivity(skipped, payload.accepted_foreign_orders):
            return False

        # #626 — here for the same reason as the exclusivity check: the situation is on file and
        # nothing is applied yet, so a refused boot leaves the executor as it found it.
        configured_payload = payload
        if self._closed_externally:
            closed_ids = {note.position_id for note in self._closed_externally}
            configured_payload = payload.model_copy(update={'open_positions': [
                note for note in payload.open_positions if note.position_id not in closed_ids]})
        if not self._check_configuration(configured_payload, ours, book):
            return False

        if ours:
            self._announce(ours, skipped)
            if not self._may_adopt(ours, verdict):
                return False
        else:
            foreign = [o for o in skipped if o.reason == SkipReason.FOREIGN_KEY]
            self._logger.info(
                f'🧬 Cold start: nothing of ours resting at the broker '
                f'({len(foreign)} foreign order(s) left alone)'
            )

        # === From here the session is allowed to start, so state may change ===
        self._situation.applied = True
        self._restore_position_book(book)
        if self._closed_externally:
            self._executor.book_closed_externally(self._closed_externally)
        if ours:
            self._executor.adopt_resting_orders(ours)
            # The consequence is stated, not left to be discovered. An adopted order makes
            # `has_pending_orders()` true from the first tick, and the common algo gate
            # `if self.trading_api.has_pending_orders(): return` then does nothing at all for
            # as long as the order rests — which can be days. The algo can now be told
            # (#493), but the operator still has to be able to read it here.
            self._logger.warning(
                f'🧬 Cold start: {len(ours)} order(s) adopted, polling resumes. NOTE: '
                f'has_pending_orders() is true from the first tick — an algo that gates on it '
                f'will wait until these orders fill or are cancelled.'
            )
        if in_flight:
            self._adopt_in_flight(in_flight)
        # The closed notes count too: their ids were minted by this bot and must never come back
        self._raise_counter_floor(ours, payload.highest_position_counter, skipped,
                                  book + self._closed_externally)
        return True

    # ============================================
    # The algo's say (#493)
    # ============================================

    def _build_situation(
        self,
        ours: List[Tuple[str, BrokerOrder]],
        skipped: List[SkippedOrder],
        book: List[PositionCarryOver],
        shortfall: float,
    ) -> ColdStartSituation:
        """
        Assemble the read-only picture the decision logic gets to see.

        Complete on purpose — the whole account-wide list, including other symbols, because
        they bind capital even where this bot does not trade them. A bot may be able to
        account for an order it did NOT get, and it cannot do that from a count.

        Args:
            ours: The adoption candidates as (recovered order id, broker order) pairs
            skipped: Everything left alone, each with its reason
            book: The notes this session will restore — never the ones it declined
            shortfall: How much the restored book claims beyond what the account holds

        Returns:
            The situation, ready to hand over
        """
        return ColdStartSituation(
            symbol=self._symbol,
            adopted=[
                AdoptedOrder(
                    order_id=order_id,
                    client_order_id=order.client_order_id,
                    broker_ref=order.broker_ref,
                    symbol=order.symbol,
                    direction=order.direction,
                    order_type=order.order_type,
                    lots=order.lots,
                    filled_lots=order.filled_lots,
                    price=order.price,
                )
                for order_id, order in ours
            ],
            skipped=list(skipped),
            # Copies: these very records are handed to the portfolio afterwards, and a
            # situation documented as read-only must not be a handle on the state that is
            # about to be applied.
            restored_positions=[record.model_copy(deep=True) for record in book],
            carry_over_present=self._store.get_saved_at() is not None,
            carry_over_saved_at=self._store.get_saved_at(),
            adoption_mode=self._config.adoption_mode,
            attended=self._interactive,
            book_shortfall=shortfall,
            boot_read=self._boot_read,
        )

    def _consult_algo(self, situation: ColdStartSituation) -> Optional[ColdStartVerdict]:
        """
        Ask the decision logic to answer for the situation — and record what it said.

        Asked whenever the boot found ANYTHING — an order at the venue, a position read back
        from the carry-over, or a book the account no longer covers — and not only where a
        refusal is pending:
        under `adoption_mode='auto'` the framework never refuses, and that is exactly the
        mode an unattended thirty-day run uses — so a hook consulted only at the refusal
        would stay silent in the case it was built for. The verdict is only USED at the
        refusal (it may loosen, never tighten), and it is recorded either way, because the
        situation must not become invisible through a yes (#493).

        Args:
            situation: The picture handed over

        Returns:
            The verdict, or None when there was nothing to ask about
        """
        if self._decision_logic is None:
            return None
        if situation.is_empty():
            return None

        verdict = self._decision_logic.on_cold_start(situation)
        if verdict is None or not isinstance(verdict, ColdStartVerdict):
            # A hook that answers with something else is a defect in the algo, not a licence
            # to guess. Treated as "not accounted for" and said out loud.
            self._logger.error(
                f'❌ Cold start: {type(self._decision_logic).__name__}.on_cold_start() '
                f'returned {type(verdict).__name__} instead of a ColdStartVerdict — read as '
                f'"not accounted for".'
            )
            return None

        self._logger.info(
            f'🧬 Cold start: {type(self._decision_logic).__name__} reports '
            f'{"ACCOUNTED FOR" if verdict.accounted_for else "not accounted for"}'
            + (f' — {verdict.note}' if verdict.note else '')
        )
        return verdict

    # ============================================
    # Internals
    # ============================================

    def _pull_broker_orders(self) -> Optional[List[BrokerOrder]]:
        """
        Read the venue's open orders under the shared REST ladder (§43).

        Returns:
            The venue's resting orders, or None when the ladder gave up
        """
        adapter = self._executor.broker.adapter
        return run_with_ladder(adapter.get_broker_orders, self._executor.get_rest_ladder())

    def _pull_broker_balances(self) -> Optional[Dict[str, float]]:
        """
        Read the venue's balances under the shared REST ladder (§43).

        Delegates rather than re-deriving the (adapter, ladder) pairing: the executor owns
        both, and this was the second copy of the same rule before a third was needed (§19).

        Returns:
            Asset → amount, or None when the ladder gave up
        """
        return self._executor.pull_broker_balances()

    def _restorable_book(self, book: List[PositionCarryOver]) -> List[PositionCarryOver]:
        """
        Decide which stored notes this session may take back — before anything is applied.

        Answered here rather than inside the restore so that everything downstream (the
        cross-check, the situation handed to the algo, the run record) speaks about the SAME
        set. Deciding it in the restore left the margin case claiming a restored book it had
        just declined, complete with a fabricated shortfall in the error pot.

        Margin is not restorable: those positions sit at the venue as real objects carrying
        our tag, and they come back from there (#209). A note over them would be the older of
        two answers.

        Args:
            book: The notes read back from the carry-over

        Returns:
            The notes this session will restore; empty when it may not
        """
        if not book:
            return []

        if not self._executor.portfolio.is_spot_mode():
            self._logger.error(
                f'❌ Cold start: the carry-over holds {len(book)} position note(s) but this '
                f'session is not in spot mode — not restored, and not counted anywhere else '
                f'either. Margin positions are read from the venue (#209); a note over them '
                f'would be the older of two answers.'
            )
            return []

        return list(book)

    def _restore_position_book(self, book: List[PositionCarryOver]) -> None:
        """
        Put the bot's own note about what it holds back into the portfolio.

        This is not adoption from broker truth: a spot holding is a balance, and a balance has
        no entry price and no owner — the venue cannot describe it as a position. It is OUR
        record, derived from our own fills, so it survives a restart only because we wrote it
        down. Nothing is invented here; every value is read back.

        Called only once the boot has been allowed to proceed — see run().

        Args:
            book: The notes this session may restore (already filtered)
        """
        if not book:
            return

        try:
            self._restored_count = self._executor.portfolio.restore_position_book(book)
        except (ValueError, KeyError, TypeError) as e:
            # The payload parses as JSON and as a Pydantic model, and can still be
            # unusable: `direction`, `status` and `entry_type` are STRINGS in the note and
            # enum members in the position, so one corrupt value raises here. This store's
            # contract is that damage degrades rather than stops (an unreadable carry-over is
            # reported and treated as absent), and a boot that dies on its own note is the
            # opposite of that.
            self._logger.error(
                f'❌ Cold start: the position book could not be rebuilt ({e}) — the session '
                f'starts WITHOUT it. The venue still holds whatever the note described, so '
                f'check the account by hand: {self._store.get_state_path()}'
            )
            return
        lines = [
            f'🧬 Cold start: {self._restored_count} position(s) restored from the carry-over '
            f'— entry prices are REMEMBERED, not synthesised',
        ]
        for record in book:
            booked = (' — booked at this start from the venue\'s execution'
                      if record.position_id in self._booked_ids else '')
            lines.append(
                f'   {record.position_id}  {record.direction} {record.lots} {record.symbol} '
                f'@ {record.entry_price}  ({record.status}){booked}'
            )
        self._logger.warning('\n'.join(lines))

    def _take_out_closed_externally(
        self,
        book: List[PositionCarryOver],
        balances: Optional[Dict[str, float]],
    ) -> List[PositionCarryOver]:
        """
        Take the notes this start declares closed outside the bot out of the book (#627).

        An operator sold the holding at the venue while the bot was down; nothing else could end
        its note. The declaration is honoured only where the venue confirms it: the account's
        shortfall against the book's LONG notes has to cover every note named. A note whose coins
        the account still holds stays — closing it would lose a holding that is still there from
        every record. A SHORT note is not checked against the base balance (closing it buys the
        base back, a claim on the shared quote), so it cannot be confirmed and stays too.

        Args:
            book: The notes this session may restore
            balances: Asset → amount as the venue reports it; None when they could not be read

        Returns:
            The notes that remain to be restored
        """
        named = self._book_closed_externally
        if not named:
            return book

        ids_in_book = {note.position_id for note in book}
        unknown = [position_id for position_id in named if position_id not in ids_in_book]
        if unknown:
            where = ('this session is not in spot mode, so it restores no position notes'
                     if not self._executor.portfolio.is_spot_mode()
                     else 'the restored book holds no such note')
            self._logger.info(
                f"🧬 Cold start: --book-closed-externally {', '.join(unknown)} closes nothing — "
                f'{where}.')

        candidates = [note for note in book if note.position_id in named]
        if not candidates:
            return book
        if balances is None:
            self._logger.warning(
                f"⚠️ Cold start: --book-closed-externally {', '.join(n.position_id for n in candidates)} "
                f'is not honoured — the venue\'s balances could not be read, so nothing confirms '
                f'that the holding left the account. The notes are restored as they are.')
            return book

        shorts = [note for note in candidates if note.direction != OrderDirection.LONG.value]
        if shorts:
            self._logger.warning(
                f"⚠️ Cold start: --book-closed-externally {', '.join(n.position_id for n in shorts)} "
                f'is not honoured — a SHORT note cannot be held against the base balance, so '
                f'nothing confirms that it was closed. Restored as it is.')
        longs = [note for note in candidates if note.direction == OrderDirection.LONG.value]
        if not longs:
            return book

        base, held, booked = self._holding_against_book(book, balances)
        named_lots = sum(note.lots * note.contract_size for note in longs)
        if named_lots - (booked - held) > _BOOK_DUST:
            self._logger.warning(
                f"⚠️ Cold start: --book-closed-externally {', '.join(n.position_id for n in longs)} "
                f'is not honoured — the notes claim {named_lots} {base}, but the account holds '
                f'{held} {base} against a book of {booked}, so at most {max(booked - held, 0.0)} '
                f'left it. Closing them would lose a holding that is still there. Restored as '
                f'they are.')
            return book

        self._closed_externally = longs
        lines = [f'⚠️ Cold start: {len(longs)} position note(s) booked as closed outside this bot, '
                 f'as this start declares (--book-closed-externally) — at the entry price, '
                 f'because the exit was not seen here; the account\'s balances are not moved:']
        for note in longs:
            lines.append(f'   {note.position_id}  {note.direction} {note.lots} {note.symbol} '
                         f'@ {note.entry_price}')
        self._logger.warning('\n'.join(lines))
        self._closed_externally_finding = ValidationFinding(
            severity=Severity.WARNING, check=_BOOK_CLOSED_EXTERNALLY_CHECK,
            domain=ValidationDomain.SETUP, scope='run',
            message=(f'This start declared {len(longs)} position note(s) closed outside the bot '
                     f"({', '.join(n.position_id for n in longs)}); each is booked at its entry "
                     f'price with exit_observed false. Its gross P&L is zero by construction, not '
                     f'measured — the sale itself happened outside every record of the bot.'))
        closed_ids = {note.position_id for note in longs}
        return [note for note in book if note.position_id not in closed_ids]

    def _holding_against_book(
        self,
        book: List[PositionCarryOver],
        balances: Dict[str, float],
    ) -> Tuple[str, float, float]:
        """
        The base asset the account holds against what the book's LONG notes claim of it.

        Only a LONG note claims the base: at spot an open SHORT has already spent it.

        Args:
            book: The notes
            balances: Asset → amount as the venue reports it

        Returns:
            (base asset, amount held, amount the LONG notes claim), in base units
        """
        base = self._executor.broker.get_symbol_specification(self._symbol).base_currency
        held = sum(amount for asset, amount in balances.items()
                   if normalize_broker_asset(asset) == base)
        booked = sum(record.lots * record.contract_size for record in book
                     if record.direction == OrderDirection.LONG.value)
        return base, held, booked

    def _cross_check_book(
        self,
        book: List[PositionCarryOver],
        balances: Dict[str, float],
    ) -> float:
        """
        Hold the restored book against the venue's balance — and only report.

        The check is deliberately one-sided, and it stays one-sided under either account
        model. Where the account is shared, coins beyond what our book claims may be the
        operator's or another bot's. Where it is declared exclusive (#489), they are this
        bot's own untraded capital — the bot takes what is there. So holding MORE than we
        booked is normal in both readings and says nothing. Holding LESS is not:
        our note then claims a position the account cannot cover, which happens when someone
        sold by hand between the sessions. Adjusting the book to fit would be inventing a
        number; the divergence is reported and the note stays as written.

        Only LONG positions claim the base asset, and the direction used to be ignored here.
        That is not a rounding error, it is a sign inversion: at spot a SELL SPENDS the base
        currency (`portfolio_manager.open_position_portfolio`, spot branch), so an open SHORT
        means the coin has LEFT the account. Summing it as a claim ON the coin made a bot that
        ended a session holding a sold holding boot into a fabricated shortfall — an ERROR in
        the session pot, on every restart, and the Field Study's short phase produces exactly
        that state.

        A spot SHORT is not cross-checked at all, and cannot be by this measure: closing it
        BUYS the base back, so it is a claim on the QUOTE balance, which is shared with
        everything else in the account and says nothing on its own.

        Args:
            book: The restored notes
            balances: Asset → amount as the venue reports it

        Returns:
            How much the book's LONG positions claim beyond what the account holds, in base
            units; 0.0 when the account covers it
        """
        base, held, booked = self._holding_against_book(book, balances)

        if booked - held > _BOOK_DUST:
            # The way out names only the notes the shortfall could cover: the start honours the
            # flag for no more than the coins that left the account (#627)
            closable = [r.position_id for r in book
                        if r.direction == OrderDirection.LONG.value
                        and r.lots * r.contract_size - (booked - held) <= _BOOK_DUST]
            way_out = (f' If a holding was sold outside this bot, start once with '
                       f"--book-closed-externally and its note: {', '.join(closable)}."
                       if closable else '')
            self._logger.error(
                f'❌ Cold start: the restored book\'s LONG positions claim {booked} {base} '
                f'but the account '
                f'holds {held} — {booked - held} short. Something sold outside this bot '
                f'between the sessions. The book is NOT adjusted: closing against it will '
                f'fail or partially fill. Check the account by hand.{way_out}'
            )
            return booked - held

        self._logger.info(
            f'🧬 Cold start: book {booked} {base} against {held} held at the venue — covered'
            + (f' ({held - booked} beyond the book: untraded capital, or a fill of ours the book '
               f'does not hold — {self._found_fills_phrase()})'
               if held - booked > _BOOK_DUST else '')
        )
        return 0.0

    def _found_fills_phrase(self) -> str:
        """
        What the read of the venue's closed orders said about fills of ours, for the balance line (#652).

        Returns:
            A few words: how many it found, that it found none, or that it did not read
        """
        if self._boot_read is None:
            return 'the venue\'s closed orders were not read'
        holding = len(self._boot_read.get_holding_fills())
        if holding:
            return f'the closed-orders read found {holding} such fill(s)'
        return ('the closed-orders read found none' if self._boot_read.complete
                else 'the closed-orders read did not complete')

    def _hold_over_in_flight(self, skipped: List[SkippedOrder]) -> None:
        """
        File every market order of ours still in flight at the start into the boot read (#652).

        Args:
            skipped: Everything the split left alone, each with its reason
        """
        if self._boot_read is None:
            return
        for order in skipped:
            if order.reason != SkipReason.IN_FLIGHT or not order.key_is_ours:
                continue
            self._boot_read.fills.append(BootFill(
                client_order_id=order.client_order_id or '',
                broker_ref=order.broker_ref,
                symbol=order.symbol,
                direction=order.direction,
                lots=order.lots,
                filled_lots=order.filled_lots,
                closed_at=None,
                fill_class=BootFillClass.IN_FLIGHT,
                reason='still working at the venue at the start — its fill may come yet',
            ))

    def _in_flight_to_adopt(
        self,
        broker_orders: List[BrokerOrder],
        book: List[PositionCarryOver],
    ) -> List[Tuple[str, BrokerOrder]]:
        """
        The market buys of ours in flight at the start that this session follows to their end (#652-D).

        Only where the start read the venue's closed orders, so a hold is weighed at all, and only a
        buy of this session's instrument with nothing executed, whose key names the position it opens.
        Anything else in flight keeps holding the entries for the operator, as #652-A placed it: a
        sell may close part of a restored long or open against it, an executed part is a fill the
        book does not hold, and beside a sell of ours that executed anything or a restored short a
        buy may be a close. A sell of ours still open with nothing executed does not stop it: the
        buy holds nothing that sell could close, and the sell is the exit of another position, such
        as a restored long's protective one.

        Args:
            broker_orders: The venue's open orders as this start read them
            book: The notes this start restores

        Returns:
            (recovered order id, broker order) pairs, in the order read
        """
        if self._boot_read is None:
            return []
        in_flight = [fill for fill in self._boot_read.fills
                     if fill.fill_class == BootFillClass.IN_FLIGHT]
        if not in_flight:
            return []
        # A sell of ours that executed anything — closed in the read, or open with a part executed —
        # or a restored short: a buy beside any of them may close rather than open, and its key no
        # longer says which (#487). A sell still open with nothing executed is no such sign: it has
        # made no short a buy could close
        if (any(order.symbol == self._symbol and order.direction != OrderDirection.LONG
                and order.filled_lots > 0
                and parse_client_order_id(order.client_order_id) is not None
                for order in broker_orders)
                or any(fill.symbol == self._symbol and fill.direction != OrderDirection.LONG
                       and fill.fill_class != BootFillClass.IN_FLIGHT
                       for fill in self._boot_read.fills)
                or any(note.symbol == self._symbol and note.direction != OrderDirection.LONG.value
                       for note in book)):
            return []
        by_ref = {order.broker_ref: order for order in broker_orders}
        taken = {note.position_id for note in book}
        adoptions: List[Tuple[str, BrokerOrder]] = []
        for fill in in_flight:
            order = by_ref.get(fill.broker_ref)
            parsed = parse_client_order_id(fill.client_order_id)
            if (order is None or order.symbol != self._symbol
                    or order.direction != OrderDirection.LONG
                    or order.order_type != OrderType.MARKET or order.filled_lots > 0
                    or parsed is None or not parsed[1].isdigit()):
                continue
            order_id = f'pos_{self._symbol.lower()}_{parsed[1]}'
            if order_id in taken:
                continue
            taken.add(order_id)
            adoptions.append((order_id, order))
        return adoptions

    def _adopt_in_flight(self, adoptions: List[Tuple[str, BrokerOrder]]) -> None:
        """
        Hand the market buys of ours in flight to the executor, and say in the boot read which (#652-D).

        Args:
            adoptions: (recovered order id, broker order) pairs
        """
        self._executor.adopt_in_flight_orders(adoptions)
        adopted = {order.broker_ref: order_id for order_id, order in adoptions}
        self._boot_read.fills = [
            replace(fill, adopted_order_id=adopted[fill.broker_ref])
            if fill.fill_class == BootFillClass.IN_FLIGHT and fill.broker_ref in adopted else fill
            for fill in self._boot_read.fills]
        self._logger.warning(
            f'🧬 Cold start: {len(adoptions)} market buy(s) of ours still in flight adopted — '
            f"{', '.join(adopted.values())}. The poll books each fill as it comes; the entries stay "
            f'held until every one has ended with an outcome the venue reported.')

    def _book_proven_entries(
        self,
        payload: ColdStartPayload,
        book: List[PositionCarryOver],
        broker_orders: List[BrokerOrder],
        balances: Optional[Dict[str, float]],
    ) -> List[PositionCarryOver]:
        """
        Book every buy the boot read proved as the note the stopped session would have written (#652-B).

        Args:
            payload: The carry-over as read
            book: The notes this start restores
            broker_orders: The venue's open orders as this start read them
            balances: Asset → amount as this start read them; None when unread or unreadable

        Returns:
            The booked notes, to join the book
        """
        if self._boot_read is None:
            return []
        booker = BootEntryBooker(self._executor, self._symbol, _BOOK_DUST)
        notes = booker.book(self._boot_read, book, broker_orders, balances,
                            hold_stands=payload.boot_read_hold is not None)
        if not notes:
            return []
        self._booked_ids = {note.position_id for note in notes}
        quote = self._executor.broker.get_symbol_specification(self._symbol).quote_currency
        lines = [f'🧬 Cold start: {len(notes)} entry(ies) booked from the venue\'s execution — a fill '
                 f'of the stopped session, at the venue\'s price and fee; the account\'s balances '
                 f'already hold it, so none is moved:']
        for fill in self._boot_read.get_booked_fills():
            lines.append(
                f'   {fill.booked_position_id}  LONG {fill.filled_lots} {fill.symbol} '
                f'@ {fill.average_fill_price} (fee {fill.reported_fee} {quote}, closed '
                f"{fill.closed_at.strftime('%Y-%m-%d %H:%M:%S UTC')}, "
                f"{fill.order_type.value if fill.order_type else 'order'} {fill.client_order_id})")
        self._logger.warning('\n'.join(lines))
        return notes

    def _read_closed_since_write(
        self,
        payload: ColdStartPayload,
        book: List[PositionCarryOver],
        known_keys: Set[str],
    ) -> Optional[BootRead]:
        """
        Read which orders of ours the venue finished since the book was written, and file each fill (#652).

        Not read on a first start (no carry-over was written, so no order can be ours) and not at
        margin, whose positions come back from the venue itself (#209). While a hold of this kind
        stands from an earlier start, the read measures against the write that start measured
        against, so a restart cannot step past the fill that holds the entries.

        Args:
            payload: The carry-over as read
            book: The notes this start restores
            known_keys: The session keys whose orders are ours

        Returns:
            The read; None where the start reads none
        """
        saved_at = self._store.get_saved_at()
        if saved_at is None or not known_keys:
            return None
        if not self._executor.portfolio.is_spot_mode():
            self._logger.info(
                '🧬 Cold start: the venue\'s closed orders are not read at margin — positions come '
                'back from the venue itself there (#209).')
            return None
        # While a hold of this kind stands, its fills count as open at the write it was measured
        # against, from where that read began: the held session's own writes have replaced the open
        # orders since, and without this the same fill would now read as answered before the write
        hold = payload.boot_read_hold
        written_at = datetime.fromisoformat(hold.written_at_utc if hold is not None else saved_at)
        open_orders = list(payload.open_orders_at_write) + (
            [OpenOrderCarryOver(client_order_id=key, submitted_at_utc=hold.read_from_utc)
             for key in hold.client_order_ids] if hold is not None else [])
        reader = BootFillReader(
            self._executor.broker.adapter,
            self._executor.get_rest_ladder(),
            timedelta(seconds=self._config.boot_read_skew_s),
            _BOOK_DUST,
        )
        # The end of the range is the wall-clock now: the venue's close instants are on its own
        # wall clock, and the canonical clock has not begun at boot
        boot_read = reader.read(written_at, open_orders, book, known_keys, datetime.now(timezone.utc))
        holding = boot_read.get_holding_fills()
        self._logger.info(
            f'🧬 Cold start: the venue\'s closed orders read from '
            f"{boot_read.read_from.strftime('%Y-%m-%d %H:%M:%S UTC')} — "
            f'{len(boot_read.fills)} fill(s) of ours, {len(holding)} the book does not hold'
            + ('' if boot_read.complete else f'; incomplete: {boot_read.incomplete_reason}'))
        return boot_read

    def _split(
        self,
        broker_orders: List[BrokerOrder],
        known_keys: Set[str],
    ) -> Tuple[List[Tuple[str, BrokerOrder]], List[SkippedOrder]]:
        """
        Sort broker truth into what is ours and what is left alone — with the REASON.

        The reason is data, not a log line: the decision logic is handed the whole picture
        (#493) and a bot may well be able to account for an order it did NOT get. It cannot
        do that from a count.

        An order is OURS when its client order id parses into a session discriminator this bot
        has actually SENT under — the carry-over's list. The shape alone is not enough: another
        client using the same format would otherwise be claimed, and claiming a stranger's
        order is the one mistake with an owner on the other side.

        But an order whose key has our SHAPE and whose session we cannot place is neither.
        Reporting it as foreign would state something we do not know, and it is the exact
        shape of a lost or evicted carry-over — so it gets its own group and its own report.

        An order for a DIFFERENT symbol is foreign here whatever its key says: the venue's
        open-order list is account-wide, this bot trades one symbol, and adopting a foreign
        symbol would build an id from OUR symbol and then crash the fill path, which requires
        the tick and the order to agree on the instrument.

        Args:
            broker_orders: Broker truth
            known_keys: Session discriminators this bot has used

        Returns:
            ((recovered order id, order) pairs, everything skipped with its reason)
        """
        ours: List[Tuple[str, BrokerOrder]] = []
        skipped: List[SkippedOrder] = []

        for order in broker_orders:
            parsed = parse_client_order_id(order.client_order_id)
            if parsed is None:
                skipped.append(self._skipped(order, SkipReason.FOREIGN_KEY))
                continue

            self._venue_session_keys.add(parsed[0])
            # Decided HERE, before the type and symbol branches, because those answer a
            # different question and used to consume the order first. The reason a bucket
            # carries is not evidence of ownership; this is.
            key_is_ours = parsed[0] in known_keys

            if order.order_type not in RESTING_ORDER_TYPES:
                # A MARKET order in the venue's open list is IN FLIGHT, not resting — it has
                # been accepted and not yet filled. It never enters the resting-order world, where
                # nothing would trigger it: a buy of ours this session can follow is adopted into
                # the market-order world below (#652-D), and anything else holds the entries.
                # (Its key no longer says whether it opens or closes: before #487 a close carried
                # the key of the position it closed; since then it mints its own.)
                self._logger.warning(
                    f'🧬 Cold start: order {order.broker_ref} carries our key '
                    f'({order.client_order_id}) but is a {order.order_type.value} order — '
                    f'in flight at the venue rather than resting; its fill may come yet.'
                )
                skipped.append(self._skipped(order, SkipReason.IN_FLIGHT, key_is_ours))
                continue

            if order.symbol != self._symbol:
                whose = 'one of OUR OWN sessions' if key_is_ours else 'another session'
                self._logger.warning(
                    f'🧬 Cold start: a key of our shape ({order.client_order_id}) sits on a '
                    f'{order.symbol} order, but this bot trades {self._symbol} — left alone. '
                    f'The key belongs to {whose}.'
                )
                skipped.append(
                    self._skipped(order, SkipReason.OTHER_SYMBOL, key_is_ours))
                continue

            if not key_is_ours:
                skipped.append(
                    self._skipped(order, SkipReason.UNKNOWN_SESSION, key_is_ours))
                continue

            ours.append((f'pos_{self._symbol.lower()}_{parsed[1]}', order))

        return ours, skipped

    @staticmethod
    def _skipped(
        order: BrokerOrder,
        reason: SkipReason,
        key_is_ours: Optional[bool] = None,
    ) -> SkippedOrder:
        """
        Describe one order that was left alone.

        Args:
            order: The venue's order
            reason: Why it was not adopted
            key_is_ours: Whether its key names a session this bot has used; None when it
                carries no key of our shape

        Returns:
            The read-only view handed to the algo and to the report
        """
        return SkippedOrder(
            reason=reason,
            client_order_id=order.client_order_id,
            broker_ref=order.broker_ref,
            symbol=order.symbol,
            direction=order.direction,
            order_type=order.order_type,
            lots=order.lots,
            price=order.price,
            filled_lots=order.filled_lots,
            key_is_ours=key_is_ours,
        )

    def _check_configuration(
        self,
        payload: ColdStartPayload,
        ours: List[Tuple[str, BrokerOrder]],
        book: List[PositionCarryOver],
    ) -> bool:
        """
        Refuse to continue what is open under another composite than the one that opened it (#626).

        A changed configuration with nothing of this bot open begins a new stretch and starts. A
        change while our orders rest or the book holds a position refuses, unless this one start
        names the composite it accepts — `--accept-composite-change <key>`, the key the refusal
        printed; a key that names another composite refuses too. A declared partner's claims, and
        claims that cannot be compared, start with a note — a store that cannot answer must not
        lock the bot out of its own position.

        Args:
            payload: The carry-over this step read
            ours: Our resting orders at the venue
            book: The position notes this session would restore

        Returns:
            False when the start must not go on
        """
        if self._compare_configuration is None:
            return True
        comparison = self._compare_configuration(payload)
        self._configuration_comparison = comparison
        still_open = self._describe_open(ours, book)
        verdict = comparison.verdict
        if verdict is ConfigurationVerdict.CHANGED and still_open:
            if not accepts_composite(self._accept_composite_change, comparison):
                return self._refuse(composite_change_refusal(
                    comparison, still_open, self._accept_composite_change))
            self._acceptance_notice = accepted_notice(comparison, still_open)
            self._logger.info(self._acceptance_notice)
            self._configuration_finding = composite_change_accepted_finding(
                comparison, still_open)
            return True
        if verdict is ConfigurationVerdict.CHANGED:
            self._logger.info(new_stretch_notice(comparison))
            self._note_nothing_to_accept('nothing of this bot is open at the venue')
        elif verdict is ConfigurationVerdict.PARTNER:
            self._logger.info(partner_notice(comparison))
            self._note_nothing_to_accept('a declared continuation is not compared')
        elif verdict is ConfigurationVerdict.NOT_COMPARED:
            self._logger.info(not_compared_notice(comparison))
            if still_open:
                self._configuration_finding = configuration_not_compared_finding(comparison)
            self._note_nothing_to_accept('the configuration could not be compared')
        elif verdict is ConfigurationVerdict.NOTHING_CARRIED:
            self._note_nothing_to_accept('the carry-over holds nothing to compare against')
        else:
            self._note_nothing_to_accept('the configuration defines the same composite')
        return True

    def _note_nothing_to_accept(self, why: str) -> None:
        """
        Say that `--accept-composite-change` was given and changed nothing — the header still
        records that it was typed.

        Args:
            why: Why there was nothing to accept
        """
        if self._accept_composite_change:
            self._logger.info(f'🧬 --accept-composite-change {self._accept_composite_change}: '
                              f'nothing to accept — {why}.')

    def _describe_open(
        self,
        ours: List[Tuple[str, BrokerOrder]],
        book: List[PositionCarryOver],
    ) -> List[str]:
        """
        What this bot still holds at the venue, in the words a refusal shows.

        Args:
            ours: Our resting orders at the venue
            book: The position notes this session would restore

        Returns:
            One line per position, one for the resting orders; empty when nothing is open
        """
        lines: List[str] = []
        if book:
            base = self._executor.broker.get_symbol_specification(self._symbol).base_currency
            for record in book:
                lines.append(
                    f'a {record.direction} position of {record.lots * record.contract_size:g} '
                    f"{base} ({record.position_id}, this bot's position book)")
        if ours:
            orders = ', '.join(_describe_order(order) for _, order in ours)
            lines.append(f'{len(ours)} resting order(s) of ours — {orders}')
        return lines

    def _check_exclusivity(self, skipped: List[SkippedOrder],
                           accepted: Optional[AcceptedForeignOrders]) -> bool:
        """
        Hold a declared-exclusive account against what the venue actually reports (#489, #499).

        Does not refuse: a refusal is not the safe outcome here —

        - It leaves a state that is not "flat and safe" but **exposed and unmanaged**. This
          bot may hold a spot position; a refusal abandons it at the venue with nothing
          reconciling it. Worse than it sounds, because a stop is not enforced venue-side on
          spot — the level lives in the process that just declined to start.
        - It can DEADLOCK. Two sibling bots on one account each see the other's order, both
          refuse, and neither runs. The condition is symmetric and nothing outside resolves
          it.
        - It can LOOP. A refused boot leaves the carry-over untouched and exits non-zero, so
          a supervisor relaunches into the same refusal.

        The graded answer is louder for the case that carries the most consequence — a
        stranger on the instrument this bot TRADES, where at spot the exposures merge into
        one balance no tag can split and the bot cannot size an order against what is
        actually its own. That is an ERROR into the session pot rather than a warning, and
        the boot HOLDS the session's entries over it (#499): it starts, manages and closes
        what is its own, and places nothing new until those orders are gone or an operator
        accepts them. An order the operator accepted at an earlier start holds nothing again,
        but it is still said, as a warning: the account is still not this bot's alone.

        UNKNOWN_SESSION is not judged at all. Its key HAS our shape, and on an account
        declared exclusive nobody else uses our key format, so it is more likely ours rather
        than less — and `_report_unattributable` already argues the rest: refusing forever
        leaves the operator no way out.

        Args:
            skipped: Everything the split left alone, each with its reason and ownership
            accepted: The orders of another owner an operator accepted at an earlier start

        Returns:
            True — the session starts either way; what holds its entries is recorded for the
            boot (`get_boot_premise_violation`)
        """
        if not self._exclusive_account:
            return True

        strangers = [o for o in skipped if o.reason == SkipReason.FOREIGN_KEY]
        on_our_symbol = [o for o in strangers if o.symbol == self._symbol]
        elsewhere = [o for o in skipped if o not in on_our_symbol and o.key_is_ours is not True]

        if elsewhere:
            self._logger.warning(
                f"⚠️ Cold start: {len(elsewhere)} order(s) at the venue are not this bot's, "
                f'and this profile declares capital.exclusive_account=true. The declaration '
                f'is therefore wrong — the account is shared. Every account-level risk limit '
                f"(#356/#314) is measuring a denominator that is not this bot's: "
                f"{', '.join(f'{o.symbol} {o.broker_ref}' for o in elsewhere)}"
            )

        accepted_refs = set(accepted.broker_refs) if accepted is not None else set()
        already_accepted = [o.broker_ref for o in on_our_symbol if o.broker_ref in accepted_refs]
        unaccepted = [o.broker_ref for o in on_our_symbol if o.broker_ref not in accepted_refs]
        self._accepted_foreign_refs = already_accepted
        if already_accepted:
            self._logger.warning(
                f'⚠️ Cold start: {len(already_accepted)} order(s) of another owner on '
                f'{self._symbol} were accepted by the operator at {accepted.accepted_at_utc}, so '
                f'they hold no entries — but they still rest, while this profile declares '
                f'capital.exclusive_account=true. Every account-level risk limit measures a '
                f"denominator that is not this bot's alone: {', '.join(already_accepted)}"
            )

        if unaccepted:
            refs = ', '.join(unaccepted)
            self._logger.error(
                f'❌ Cold start: {len(unaccepted)} order(s) carrying no key of ours rest '
                f'on {self._symbol} — the very instrument this bot trades — while this '
                f'profile declares capital.exclusive_account=true. At spot both exposures '
                f'merge into one balance that no tag can separate, so this bot cannot size '
                f'an order against what is actually its own: {refs}. The session STARTS and '
                f'HOLDS its entries: it manages and closes what is its own and opens nothing '
                f'new, because refusing to start would abandon its exposure at the venue. The '
                f'hold lifts when those orders are gone, or when an operator lifts it at a '
                f'start with --attended; or set capital.exclusive_account=false.'
            )
            self._boot_premise_violation = BootPremiseViolation(
                symbol=self._symbol, foreign_refs=unaccepted, accepted_refs=already_accepted,
                detail=(f'{len(unaccepted)} order(s) of another owner rest on {self._symbol} '
                        f'while the account is declared exclusive ({refs}) — cancel them at the '
                        f'venue, or start with --attended and lift the hold'))

        return True

    def _report_unattributable(self, skipped: List[SkippedOrder]) -> None:
        """
        Say out loud that an order may be ours and cannot be proven so.

        This is an ERROR rather than a note, and the reason is what it usually means: the
        carry-over that would identify the order is gone — lost, corrupt, or evicted — and a
        session that shrugs here goes on to trade beside its own untracked resting order while
        the log says "nothing of ours". It is not a refusal, because the order may genuinely
        belong to somebody else and refusing forever would leave the operator no way out.

        The causes, most likely first, are in `docs/architecture/data_storage_layout.md` —
        an operator who meets this once should not have to derive them.

        Args:
            skipped: Everything left alone; only the unplaceable ones are reported here
        """
        for order in [o for o in skipped if o.reason == SkipReason.UNKNOWN_SESSION]:
            self._logger.error(
                f'❌ Cold start: order {order.broker_ref} carries a client key of OUR shape '
                f'({order.client_order_id}) but a session this bot has no record of. It may be '
                f'ours from a session whose carry-over was lost or evicted, and it is NOT '
                f'adopted — check the account by hand before letting this run continue.'
            )

    def _announce(
        self,
        ours: List[Tuple[str, BrokerOrder]],
        skipped: List[SkippedOrder],
    ) -> None:
        """
        Say what was found, before anything is decided.

        Args:
            ours: The adoption candidates
            skipped: Everything left alone, with its reason
        """
        lines = [
            f'🧬 Cold start: {len(ours)} resting order(s) of ours at the broker'
            + (f', {len(skipped)} left alone' if skipped else ''),
        ]
        for order_id, order in ours:
            lines.append(
                f'   {order_id}  ({order.client_order_id})  {order.direction.value} '
                f'{order.lots} {order.symbol} @ {order.price}  ref={order.broker_ref}'
            )
        self._logger.info('\n'.join(lines))

    def _may_adopt(
        self,
        ours: List[Tuple[str, BrokerOrder]],
        verdict: Optional[ColdStartVerdict] = None,
    ) -> bool:
        """
        Apply the adoption policy — and refuse rather than block when nobody can answer.

        `operator_confirm` without a DECLARED human is the unattended-boot trap: a bot that
        waits for a confirmation at 03:00 has simply stopped. It refuses instead, and stays
        flat, which is a state an operator can find in the morning. Not starting while our own
        orders rest at the venue is deliberate: a bot that does not account for its own open
        orders must not trade beside them.

        `interactive` is a DECLARATION (`--attended`), not an inference. A terminal proves
        nothing about whether anyone is reading it — this project's own container sets
        `tty: true` — so `isatty()` alone would have re-introduced the very hang this guards
        against, in the very environment the bot runs in.

        The algo's verdict may LOOSEN this and nothing else (#493). It lifts exactly one
        refusal — the unattended one below — because that is the only place where the
        framework declines for lack of an answer rather than for lack of knowledge. It does
        not override an operator who answered "no" in person, and it cannot make the
        framework refuse: an algo that could lock itself out of starting would be a failure
        mode invisible from the outside.

        And a yes must be SPECIFIC: `_accounting_is_complete` requires the verdict to name
        every adopted order and to give a reason. Partial accounting is not accounting, and a
        bare True would be the blanket answer a mandatory hook otherwise trains people into.

        Args:
            ours: The adoption candidates as (recovered order id, broker order) pairs
            verdict: What the decision logic answered, when it was asked

        Returns:
            True when adoption may proceed
        """
        count = len(ours)
        if self._config.adoption_mode == 'auto':
            self._logger.warning(
                f'🧬 Cold start: adopting {count} order(s) automatically '
                f"(adoption_mode='auto'). No operator confirmed this."
            )
            return True

        if not self._interactive:
            if verdict is not None and verdict.accounted_for and self._accounting_is_complete(
                    ours, verdict):
                self._logger.warning(
                    f'🧬 Cold start: {count} order(s) adopted although nobody is present — '
                    f'{type(self._decision_logic).__name__} accounted for the situation'
                    + (f' ({verdict.note})' if verdict.note else '')
                    + '. The framework would have refused.'
                )
                return True

            return self._refuse(
                f'❌ COLD START ABORTED — {count} resting order(s) of ours need confirmation '
                f"and nobody declared themselves present (adoption_mode='operator_confirm'). "
                f'The session stays flat and trades nothing. Either start it with --attended '
                f"from a terminal, set adoption_mode='auto' for unattended running, or cancel "
                f'the orders at the broker.'
            )

        # The prompt says what adoption COSTS, not only what it does — and the cost now
        # depends on the session-end policy (#492), so it is read from there rather than
        # asserted. Open positions are no longer touched by the cleanup at all; only the
        # orders axis decides, and both of its values are worth knowing before confirming.
        if self._session_end_orders == 'leave':
            consequence = (
                'this session LEAVES resting orders at the venue when it ENDS '
                '(session_end.orders=leave), so adopting them means they stay live and '
                'unattended until a later session picks them up')
        else:
            consequence = (
                'this session CANCELS every resting order when it ENDS (normally or by '
                'abort, session_end.orders=cancel), so adopting them also puts them under '
                'that cleanup')
        answer = input(
            f'  ▸ Adopt {count} resting order(s) and resume?\n'
            f'    Note: {consequence}. [y/N] '
        ).strip().lower()
        if answer not in ('y', 'yes'):
            return self._refuse(
                '❌ COLD START ABORTED — the operator declined adoption. The session stays '
                'flat; the orders are untouched at the broker.'
            )
        return True

    def _refuse(self, message: str) -> bool:
        """
        Refuse the boot: say why in the session log, and keep the line for the operator alert.

        Args:
            message: The refusal, as the session log shows it

        Returns:
            False — what run() answers for a refused boot
        """
        self._logger.error(message)
        self._refusal = message
        return False

    def _accounting_is_complete(
        self,
        ours: List[Tuple[str, BrokerOrder]],
        verdict: ColdStartVerdict,
    ) -> bool:
        """
        Whether a yes is specific enough to be honoured (#493).

        Two requirements, and both exist to keep the mandatory hook from degenerating into a
        reflex `True`. The verdict has to NAME every adopted order — so the author writes a
        loop over the situation instead of a constant — and it has to give a reason, because
        a bare yes tells the operator reading the run record thirty restarts later nothing at
        all. Naming SOME of the orders is refused on purpose: partial accounting is not
        accounting, and the framework cannot adopt half a book.

        Args:
            ours: The adoption candidates
            verdict: The algo's answer

        Returns:
            True when the yes may be honoured
        """
        expected = {order_id for order_id, _ in ours}
        named = set(verdict.accounted_order_ids)

        if not verdict.note.strip():
            self._logger.error(
                f'❌ Cold start: {type(self._decision_logic).__name__} answered '
                f'accounted_for=True without a reason — not honoured. A yes that cannot be '
                f'read back is not an answer.'
            )
            return False

        missing = expected - named
        if missing:
            self._logger.error(
                f'❌ Cold start: {type(self._decision_logic).__name__} answered '
                f'accounted_for=True but did not account for {sorted(missing)} — not '
                f'honoured. Every adopted order has to be named; partial accounting is not '
                f'accounting.'
            )
            return False

        return True

    def _raise_counter_floor(
        self,
        ours: List[Tuple[str, BrokerOrder]],
        carried_floor: int,
        skipped: Optional[List[SkippedOrder]] = None,
        book: Optional[List[PositionCarryOver]] = None,
    ) -> None:
        """
        Lift the position counter above everything this bot has already minted.

        Four sources, and each covers a case the others miss:

        - ADOPTED orders recover the counters of orders still resting
        - the CARRY-OVER recovers the ones whose orders are already gone
        - the RESTORED BOOK recovers the ones a position still occupies, in case the stored
          high-water mark and the stored book ever disagree
        - SKIPPED orders of our own SHAPE recover the worst case of all: an order carrying our
          key format from a session we cannot place is one WE minted, and it turns up exactly
          when the carry-over was lost — which is the one moment `carried_floor` is 0. Reading
          those counters is what keeps the invariant in the case most likely to break it. An
          order on ANOTHER symbol is deliberately not read: `pos_<symbol>_<n>` is numbered per
          bot, so a foreign symbol's counter says nothing about ours.

        Nothing is at risk from lifting the floor too high — an id is a name, not a quantity.

        Args:
            ours: The adopted (order id, broker order) pairs
            carried_floor: The high-water mark from the carry-over
            skipped: Everything the split left alone, with its reason
            book: The positions restored from the carry-over
        """
        counters = [carried_floor]
        for order_id, _ in ours:
            counters.append(_counter_of(order_id))
        for record in book or []:
            counters.append(_counter_of(record.position_id))
        for order in skipped or []:
            if order.reason in _OUR_SHAPE_REASONS:
                parsed = parse_client_order_id(order.client_order_id)
                if parsed is not None and parsed[1].isdigit():
                    counters.append(int(parsed[1]))

        floor = max(counters)
        if floor > 0:
            self._executor.portfolio.raise_position_counter_floor(floor)
            self._logger.info(
                f'🧬 Cold start: position counter lifted to {floor} so no id is minted twice'
            )
