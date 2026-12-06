"""
Cold Start — the Boot Wiring (#355 Phase 2)

Properties of `AutotraderMain` that no unit of the adopter or the store can hold on its own.
The first two are refusals to write:

  a REFUSED boot appends no session key. Otherwise a restart loop feeds on itself: the refusal
  grades the run non-zero, a supervisor relaunches, each boot appends its own fresh key, and
  ten aborts later the key that OWNS the order it kept refusing over has been evicted — after
  which the bot stops refusing and trades beside it.

  a DRY RUN appends no session key either. It sent no order to any venue, so its key is not one
  this bot "sent orders under".

And the write itself carries the open position book — but only in SPOT mode, where a holding
is a balance the venue cannot describe as a position. In margin mode the positions sit at the
venue as real objects (#209), so the book is left alone rather than overwritten with a note.

Exercised through `__new__`: the method needs three attributes, and building a real session
would drag in a broker, a tick source and a decision logic without testing any of them.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import List, Optional, Set
from unittest.mock import MagicMock

import pytest

from python.framework.autotrader.autotrader_main import AutotraderMain
from python.framework.autotrader.event_loop.autotrader_cadence_work import AutotraderCadenceWork
from python.framework.autotrader.cold_start.cold_start_setup import (
    ColdStartSetup,
    read_carry_over,
    setup_cold_start,
)
from python.framework.autotrader.safety.risk_baseline_tracker import RiskBaselineTracker
from python.framework.testing.mock_broker_adapter import MockExecutionMode
from python.framework.testing.mock_order_execution import MockOrderExecution
from python.framework.persistence.cold_start_state_store import ColdStartStateStore
from python.framework.persistence.position_book_watcher import PositionBookWatcher
from python.framework.types.autotrader_types.cold_start_types import (
    BootFill,
    BootFillClass,
    BootPremiseViolation,
    BootRead,
)
from python.framework.types.config_types.autotrader_defaults_config_types import SafetyConfig
from python.framework.types.live_types.live_execution_types import BrokerOrderStatus
from python.framework.types.live_types.reconciliation_types import BrokerOrder
from python.framework.types.persistence_types import (
    AcceptedForeignOrders,
    AccountDrawdownCarryOver,
    BaselineKind,
    BootReadHoldCarryOver,
    BaselineOrigin,
    CarryOverLoadOutcome,
    ColdStartPayload,
    ConfigurationCarryOver,
    OpenOrderCarryOver,
    PositionCarryOver,
    ReadingsVerdict,
    RiskBaseline,
)
from python.framework.types.run_kind_types import OrdersTo, TicksFrom
from python.framework.types.trading_env_types.entry_hold_types import EntryHoldLift, EntryHoldReason
from python.framework.types.trading_env_types.order_types import OrderDirection, OrderType
from tests.autotrader.cold_start.conftest import RecordingLogger, make_broker_order

_CLOCK = datetime(2026, 9, 14, 8, 0, tzinfo=timezone.utc)


class SpyStore:
    """Records what would be persisted."""

    def __init__(self, fail: bool = False):
        self.saves: List[dict] = []
        self._fail = fail

    def save(self, session_key: str, highest_position_counter: int,
             highest_period_no: int = 0,
             keys_in_use: Optional[Set[str]] = None,
             open_positions: Optional[List[PositionCarryOver]] = None,
             risk_baseline: Optional[RiskBaseline] = None,
             account_drawdown: Optional[AccountDrawdownCarryOver] = None,
             readings_orders_to: Optional[OrdersTo] = None,
             replace_readings: bool = False,
             venue_claims_configuration: Optional[ConfigurationCarryOver] = None,
             deployment_id: Optional[str] = None,
             accepted_foreign_orders: Optional[AcceptedForeignOrders] = None,
             open_orders_at_write: Optional[List[OpenOrderCarryOver]] = None,
             write_boot_read_hold: bool = False,
             boot_read_hold: Optional[BootReadHoldCarryOver] = None,
             refresh_index: bool = True) -> None:
        if self._fail:
            raise OSError('disk full')
        self.saves.append({
            'session_key': session_key,
            'highest_position_counter': highest_position_counter,
            'highest_period_no': highest_period_no,
            'keys_in_use': set(keys_in_use or ()),
            'open_positions': open_positions,
            'risk_baseline': risk_baseline,
            'account_drawdown': account_drawdown,
            'readings_orders_to': readings_orders_to,
            'replace_readings': replace_readings,
            'venue_claims_configuration': venue_claims_configuration,
            'deployment_id': deployment_id,
            'accepted_foreign_orders': accepted_foreign_orders,
            'open_orders_at_write': open_orders_at_write,
            'write_boot_read_hold': write_boot_read_hold,
            'boot_read_hold': boot_read_hold,
            'refresh_index': refresh_index,
        })

    def load(self):
        """A spy has no stored predecessor — the baseline restore reads an empty payload."""
        return ColdStartPayload()


def _profile(cold_start_config, enabled: bool = True, tmp: str = '/tmp/cold_start_test'):
    """A minimal profile stand-in carrying only what the gating reads."""
    cold_start_config = cold_start_config.model_copy(update={'enabled': enabled, 'path': tmp})
    return SimpleNamespace(
        cold_start=cold_start_config,
        adapter_type='mock',
        name='btcusd_test',
        symbol='BTCUSD',
    )


def _note() -> PositionCarryOver:
    """One remembered spot position, as an earlier session would have written it down."""
    return PositionCarryOver(
        position_id='pos_btcusd_47',
        symbol='BTCUSD',
        direction='long',
        lots=0.01,
        original_lots=0.01,
        entry_price=61200.0,
        entry_time='2026-09-01T12:00:00+00:00',
        entry_type='market',
        contract_size=1,
    )


def _main(executor, store, persist: bool, keys_in_use=None,
          risk_baseline=None, persist_baseline: bool = True,
          persist_venue_claims: bool = True, new_deployment: bool = False) -> AutotraderMain:
    """
    A session object carrying only what the carry-over write reads.

    The list is the point: this helper IS the write's dependency surface, so a new
    attribute the write consults has to appear here or the test stops describing it.

    Args:
        executor: The session's executor
        store: The carry-over store (or a spy)
        persist: Whether this session may write at all
        keys_in_use: Session halves the venue currently shows
        risk_baseline: The baseline tracker (#356), or None for a session that never got
            one — every abort before the cold start decided still reaches the write
        persist_baseline: The switch that governs BOTH carried risk records — the
            denominator (#356) and the reported drawdown curve (#497)
        persist_venue_claims: Whether the half that CLAIMS SOMETHING ABOUT THE VENUE — the
            session key and the open book — may be written. False for a dry run
        new_deployment: Whether the start was told `--new-deployment` (#626 — the readings
            start fresh with it)
    """
    main = AutotraderMain.__new__(AutotraderMain)
    main._executor = executor
    # Only `.safety` is read here, so the stand-in carries only that — the same
    # duck-typing the spy store and the recording logger in this file already use.
    main._config = SimpleNamespace(
        safety=SafetyConfig(persist_baseline=persist_baseline))
    # Minted at the first session of a deployment and carried by every successor; the
    # write puts it on every carry-over so a session that dies early still leaves its
    # membership behind.
    main._deployment_id = 'deploy_20260914_080000'
    # The write promises to swallow its own failures into the session channel (§35), so the
    # channel has to exist for that promise to be testable at all.
    main._session_logger = RecordingLogger()
    main._risk_baseline = risk_baseline
    # None, because the write happens at BOOT too — before the loop exists. The carry-over
    # reads the booking-period high-water mark from it (#537), and the store treats the value
    # as a floor, so a zero here leaves a deployment's period count alone.
    main._event_loop = None
    # #499 — nothing an attended start accepted, the case of every test here
    main._accepted_foreign_orders = None
    # #652 — no hold over a fill the book does not hold, the case of every test here
    main._boot_read_hold = None
    main._cold_start = ColdStartSetup(
        proceed=True,
        store=store,
        persist=persist,
        persist_venue_claims=persist_venue_claims,
        keys_in_use=set(keys_in_use or ()),
    )
    # #626 — what the read of the carried readings decides, as a session that continued them
    # leaves it: its own readings are written under its own kind. `_load_carry_over_records`
    # overwrites all of it for a test that reads a carry-over first.
    main._carried = ColdStartPayload()
    main._new_deployment = new_deployment
    main._readings_verdict = None
    main._readings_note = ''
    main._may_write_readings = True
    main._readings_stamp = OrdersTo.VENUE if persist_venue_claims else OrdersTo.SIMULATED
    main._replace_readings_pending = False
    # #626 — the configuration the claims about the venue are made under, as the boot records it
    main._venue_claims_configuration = ConfigurationCarryOver(
        run_id='20260914_080000_a1b2c3d4', profile_name='btcusd_test', account_currency='USD',
        ticks_from=TicksFrom.VENUE, orders_to=OrdersTo.VENUE, rendered_config_id='3f9c')
    return main


class TestNothingIsWrittenWithoutPermission:
    """The flag is set only after adoption has actually gone through."""

    def test_a_refused_boot_writes_nothing(self, executor):
        """
        Not one field. A restart loop feeds on itself otherwise: the refusal grades the run
        non-zero, a supervisor relaunches, and each boot consumes its own key window.
        """
        store = SpyStore()

        _main(executor, store, persist=False)._persist_cold_start_carry_over()

        assert store.saves == []

    def test_no_store_is_a_no_op(self, executor):
        # A Field Study session, or cold_start disabled: no store was ever built.
        _main(executor, None, persist=True)._persist_cold_start_carry_over()


class TestADryRunWritesOnlyWhatItCanClaim:
    """
    The payload has two halves and a dry run may write one of them (#355/#497).

    The session key and the open position book are CLAIMS ABOUT THE VENUE — this key sent
    orders, this book is open. A dry run sent nothing anywhere, so a successor inheriting
    either would believe in orders and positions that do not exist. The risk baseline, the
    reported drawdown curve and the deployment identity are OUR OWN records: numbers this
    process computed, true whether or not the venue was real.

    Before the split the whole write was refused, which had a consequence nobody wanted: a
    MOCK session is always treated as dry (`_is_dry_run` answers on the adapter type), so
    the deployment identity and the drawdown curve could not be exercised at all without a
    real venue.
    """

    def test_it_claims_no_session_key_and_no_book(self, spot_executor):
        store = SpyStore()

        _main(spot_executor, store, persist=True,
              keys_in_use={'8b3f'},
              persist_venue_claims=False)._persist_cold_start_carry_over()

        assert len(store.saves) == 1
        written = store.saves[0]
        assert written['session_key'] == '', 'a dry run recorded a key it never sent orders under'
        assert written['keys_in_use'] == set(), 'a dry run protected a key it never used'
        assert written['open_positions'] is None, (
            'the successor would inherit a book the venue does not hold')

    def test_it_still_carries_its_own_records(self, executor):
        """The half that is ours: the curve, the denominator and the deployment identity."""
        store = SpyStore()
        tracker = RiskBaselineTracker(
            mode=BaselineKind.SESSION_FIXED, restored=None, spot_mode=False,
            exclusive_account=True, clock_fn=lambda: _CLOCK, logger=RecordingLogger())
        tracker.ensure_taken(10_000.0)

        _main(executor, store, persist=True, risk_baseline=tracker,
              persist_venue_claims=False)._persist_cold_start_carry_over()

        written = store.saves[0]
        assert written['risk_baseline'] is not None
        assert written['deployment_id'] == 'deploy_20260914_080000'


class TestWhatIsWritten:
    """A boot that got through records its key, its counter and what the venue is holding."""

    def test_the_key_counter_and_protected_set_all_reach_the_store(self, executor):
        store = SpyStore()
        executor.portfolio.raise_position_counter_floor(47)

        _main(executor, store, persist=True,
              keys_in_use={'8b3f'})._persist_cold_start_carry_over()

        assert len(store.saves) == 1
        saved = store.saves[0]
        assert saved['highest_position_counter'] == 47
        assert saved['keys_in_use'] == {'8b3f'}
        # The mock executor stamps no wire key, and that is recorded honestly as empty.
        assert saved['session_key'] == executor.get_session_key()

    def test_margin_leaves_the_book_alone_instead_of_erasing_it(self, executor):
        # None, not []: an empty list would be the statement "this bot holds nothing" and
        # would overwrite a stored book. A margin session has nothing to say about it —
        # those positions live at the venue (#209).
        store = SpyStore()

        _main(executor, store, persist=True)._persist_cold_start_carry_over()

        assert store.saves[0]['open_positions'] is None

    def test_a_spot_session_writes_the_book_it_holds(self, spot_executor):
        store = SpyStore()
        spot_executor.portfolio.restore_position_book([_note()])

        _main(spot_executor, store, persist=True)._persist_cold_start_carry_over()

        written = store.saves[0]['open_positions']
        assert [p.position_id for p in written] == ['pos_btcusd_47']
        assert written[0].entry_price == 61200.0

    def test_a_spot_session_with_nothing_open_says_so(self, spot_executor):
        # The empty LIST is a statement and must reach the store: it is how a closed
        # position stops being carried over.
        store = SpyStore()

        _main(spot_executor, store, persist=True)._persist_cold_start_carry_over()

        assert store.saves[0]['open_positions'] == []

    def test_the_orders_open_at_the_write_and_the_held_finding_reach_the_store(self, spot_executor):
        # #652 — the next start reads back to the oldest open order, and a held finding rides along
        store = SpyStore()
        spot_executor.adopt_resting_orders([('pos_btcusd_5', BrokerOrder(
            broker_ref='ORST', symbol='BTCUSD', direction=OrderDirection.LONG,
            order_type=OrderType.LIMIT, lots=0.001, status=BrokerOrderStatus.PENDING,
            price=60000.0, client_order_id='p8b3f_5'))])
        main = _main(spot_executor, store, persist=True)
        spot_executor.get_entry_holds().hold(EntryHoldReason.UNBOOKED_FILL, None, 'a found fill')
        main._boot_read_hold = BootReadHoldCarryOver(
            written_at_utc='2026-09-14T07:59:58+00:00', read_from_utc='2026-09-14T07:59:53+00:00',
            client_order_ids=['p8b3f_8'])

        main._persist_cold_start_carry_over()

        written = store.saves[0]
        assert [o.client_order_id for o in written['open_orders_at_write']] == ['p8b3f_5']
        assert (written['write_boot_read_hold'], written['boot_read_hold']) == (
            True, main._boot_read_hold)

    def test_a_hold_lifted_in_the_session_is_no_longer_written(self, spot_executor):
        # #652-D — the hold over the orders in flight lifts by observation; the next write clears it
        store = SpyStore()
        main = _main(spot_executor, store, persist=True)
        holds = spot_executor.get_entry_holds()
        holds.hold(EntryHoldReason.UNBOOKED_FILL, None, 'an order in flight')
        main._boot_read_hold = BootReadHoldCarryOver(
            written_at_utc='2026-09-14T07:59:58+00:00', read_from_utc='2026-09-14T07:59:53+00:00',
            client_order_ids=['p8b3f_8'])
        holds.lift(EntryHoldReason.UNBOOKED_FILL, EntryHoldLift.OBSERVED, None)

        main._persist_cold_start_carry_over()

        assert (store.saves[0]['write_boot_read_hold'], store.saves[0]['boot_read_hold']) == (
            True, None)

    def test_a_margin_session_writes_no_open_orders(self, executor):
        store = SpyStore()

        _main(executor, store, persist=True)._persist_cold_start_carry_over()

        assert store.saves[0]['open_orders_at_write'] is None


class TestTheReportedDrawdownReachesTheStore:
    """
    The curve is written on the same points as everything else here (#497).

    It has no cadence of its own on purpose: one write plus its index rebuild costs tens of
    milliseconds on this tree (§42) and has no business in an event loop. So the boot write,
    the shutdown write and every structural change of the open book carry it — and if the
    wiring drops it, a thirty-day run reports the drawdown of its last segment while every
    unit test stays green.
    """

    def test_a_measured_curve_is_written_beside_the_book(self, executor):
        store = SpyStore()
        executor.portfolio.sample_equity()

        _main(executor, store, persist=True)._persist_cold_start_carry_over()

        carried = store.saves[0]['account_drawdown']
        assert carried is not None, (
            'the successor starts its curve at its own opening balance and a month of '
            'drawdown is gone')
        assert carried.max_equity == pytest.approx(
            executor.portfolio.get_portfolio_statistics().max_equity)

    def test_the_boot_write_carries_nothing_before_the_first_sample(self, executor):
        """
        The boot write happens BEFORE the first tick, and that is the trap.

        At that moment the peak is only the opening balance. Written as a measurement it
        would hand the successor a high nobody reached — and a funded account opening below
        it would report a drawdown that never happened. None is what the store reads as
        "not supplied", so the predecessor's real record survives the boot instead of being
        replaced by a placeholder.
        """
        store = SpyStore()

        _main(executor, store, persist=True)._persist_cold_start_carry_over()

        assert store.saves[0]['account_drawdown'] is None

    def test_the_switch_decides_at_the_read_not_at_the_write(self, executor):
        """
        `persist_baseline=false` is the deliberate escape for a fresh reference per start.

        It governs BOTH records rather than only the denominator: a session where one
        survives and the other does not produces two drawdown figures that silently describe
        different periods, which is the confusion #497 exists to end. It does so at the READ,
        once for both. The writes always carry the curve, as they carry the denominator and as
        the final figures always did — a write that obeyed the switch on its own made what was
        stored depend on whether the event loop had run.
        """
        store = SpyStore()
        executor.portfolio.sample_equity()
        main = _main(executor, store, persist=True, persist_baseline=False)

        main._persist_cold_start_carry_over()
        written = store.saves[0]['account_drawdown']
        assert written is not None

        main._carried = ColdStartPayload(
            account_drawdown=written, readings_orders_to=OrdersTo.VENUE)
        assert main._load_carry_over_records(OrdersTo.VENUE) == ColdStartPayload(), (
            'the successor of a session with the switch off continued its curve anyway')



class TestTheClosingWriteCarriesTheBookAsReported:
    """
    The open book is written before the cleanup, and its extrema are not final there (#542).

    The third of one shape: the period floor (#537) and the drawdown curve (#497) were written
    before the figures that move them were final, and the closing write carries them again. Each
    position in the book carries its excursion extrema, and `get_portfolio_statistics()` in the
    collection marks the positions once more — so a successor reading the book of the earlier
    write inherits an excursion one mark older than the one this session reported.
    """

    @staticmethod
    def _closing(executor, store, persist_venue_claims: bool = True) -> AutotraderMain:
        """
        A session at its close: the loop has run, so the period floor can be read.

        Args:
            executor: The session's executor
            store: The spy store
            persist_venue_claims: False for a dry run

        Returns:
            The session object the two shutdown writes run on
        """
        main = _main(executor, store, persist=True, persist_venue_claims=persist_venue_claims)
        main._event_loop = SimpleNamespace(get_highest_period_no=lambda: 1)
        return main

    def test_the_extrema_the_session_reported_reach_the_closing_write(self):
        mock = MockOrderExecution(mode=MockExecutionMode.TIMEOUT, spot_mode=True,
                                  initial_balances={'USD': 1000.0, 'BTC': 0.01})
        executor = mock.create_executor()
        executor.portfolio.restore_position_book([_note()])
        # The last tick of the session, 1,200 below the entry: it reaches the position only
        # when somebody marks it
        mock.feed_tick(executor, symbol='BTCUSD', bid=60000.0, ask=60001.0)
        store = SpyStore()
        main = self._closing(executor, store)

        main._persist_cold_start_carry_over()           # the write before the cleanup
        executor.portfolio.get_portfolio_statistics()   # what the collection does
        main._carry_over_final_figures()                # the write that bounds the session

        reported = executor.portfolio.get_open_positions()[0]
        # The shape this class exists for, provable from the mock chain like the period floor:
        # the earlier write still holds the extrema from before the last mark
        assert store.saves[0]['open_positions'][0].mae_pnl > reported.mae_pnl
        closing = store.saves[1]['open_positions']
        assert closing is not None, (
            'the closing write left the book of the earlier write, so the successor inherits '
            'the extrema as they stood before the last mark')
        assert closing[0].mae_pnl == pytest.approx(reported.mae_pnl)
        assert closing[0].mae_price == pytest.approx(reported.mae_price)
        assert closing[0].mfe_pnl == pytest.approx(reported.mfe_pnl)

    def test_a_flat_spot_session_says_so_at_the_close(self, spot_executor):
        """The empty list, as the write after the cleanup gives it: nothing is carried on."""
        store = SpyStore()

        self._closing(spot_executor, store)._carry_over_final_figures()

        assert store.saves[0]['open_positions'] == []

    def test_a_dry_run_claims_no_book_at_the_close_either(self, spot_executor):
        store = SpyStore()
        spot_executor.portfolio.restore_position_book([_note()])

        self._closing(spot_executor, store,
                      persist_venue_claims=False)._carry_over_final_figures()

        assert store.saves[0]['open_positions'] is None, (
            'the successor would inherit a book the venue does not hold')

    def test_margin_leaves_the_book_alone_at_the_close(self, executor):
        store = SpyStore()

        self._closing(executor, store)._carry_over_final_figures()

        assert store.saves[0]['open_positions'] is None


class TestTheConfigurationRidesWithTheVenueClaims:
    """
    What the session key and the book were written under travels with them, and only with them
    (#626) — a dry run, which writes neither, leaves the configuration of the last session that
    did as it was, so a rehearsal between two real sessions cannot hide or invent a change.
    """

    def test_a_real_session_records_its_configuration(self, executor):
        store = SpyStore()

        _main(executor, store, persist=True)._persist_cold_start_carry_over()

        written = store.saves[0]['venue_claims_configuration']
        assert written is not None and written.rendered_config_id == '3f9c'

    def test_a_dry_run_leaves_it_alone(self, executor):
        store = SpyStore()

        _main(executor, store, persist=True,
              persist_venue_claims=False)._persist_cold_start_carry_over()

        assert store.saves[0]['venue_claims_configuration'] is None


class TestTheDeploymentIdentityReachesTheStore:
    """
    The join key that turns N session records into one history (#497).

    It rides EVERY carry-over write rather than only the boot one, and the reason is the
    failure this store exists for: a session killed hard (SIGKILL, OOM, power) before its
    first structural write would otherwise leave a ledger row with no membership, and nothing
    afterwards can say which deployment it belonged to. The profile name cannot stand in — the
    same bot stopped for a month and restarted is a second deployment, and from outside the
    two are identical.
    """

    def test_every_write_carries_it(self, executor):
        store = SpyStore()

        _main(executor, store, persist=True)._persist_cold_start_carry_over()

        assert store.saves[0]['deployment_id'] == 'deploy_20260914_080000', (
            'a session that dies before its first structural write leaves a ledger row that '
            'can never be attached to its deployment')


class TestTheWriteNeverEndsTheSession:
    """A carry-over problem is a note in the session channel, never a stopped bot (§35)."""

    def test_a_failing_store_is_logged_and_swallowed(self, executor):
        main = _main(executor, SpyStore(fail=True), persist=True)

        main._persist_cold_start_carry_over()

        assert any('carry-over save failed' in message
                   for message in main._session_logger.errors)


class TestWhoIsEligible:
    """
    The gating that moved out of `run()` into `setup_cold_start`.

    Three sessions have no cold start at all, and each for its own reason — so each is
    asserted, rather than trusting one branch to stand for the others.
    """

    def test_disabled_by_config_does_nothing(self, executor, config, logger):
        setup = setup_cold_start(
            config=_profile(config, enabled=False), executor=executor,
            decision_logic=None, logger=logger, run_id='r1', attended=False,
            adoption_skipped_by=None, dry_run=True)

        assert setup.proceed is True
        assert setup.store is None
        assert setup.persist is False

    def test_the_field_study_is_skipped_and_said_out_loud(self, executor, config, logger):
        # It funds both sides on purpose and asserts its own flat order book (#332).
        setup = setup_cold_start(
            config=_profile(config), executor=executor, decision_logic=None, logger=logger,
            run_id='r1', attended=False, adoption_skipped_by='Field Study', dry_run=False)

        assert setup.store is None
        assert any('Field Study' in i for i in logger.infos)

    def test_a_simulation_executor_has_no_broker_truth(self, config, logger):
        setup = setup_cold_start(
            config=_profile(config), executor=object(), decision_logic=None, logger=logger,
            run_id='r1', attended=False, adoption_skipped_by=None, dry_run=False)

        assert setup.proceed is True
        assert setup.store is None


class TestAHeldStartStillWrites:
    """
    A start that holds its entries (#499) is a start that went through: it runs, and it writes its
    carry-over. A held session that wrote none would leave its session key unrecorded beside the
    orders it manages, and the next start would no longer know them as its own.
    """

    def test_it_persists_and_hands_on_what_it_holds_over(self, executor, config, logger, tmp_path):
        executor.broker.adapter.set_broker_orders([
            make_broker_order('OQ7X2A-HUMAN', 'somebody-elses-format', symbol='BTCUSD'),
        ])
        profile = SimpleNamespace(
            cold_start=config.model_copy(update={'enabled': True, 'path': str(tmp_path)}),
            adapter_type='mock', symbol='BTCUSD', bot_id='held01', carry_over_from=None,
            get_unit_name=lambda: 'btcusd_held', capital=SimpleNamespace(exclusive_account=True))

        setup = setup_cold_start(
            config=profile, executor=executor, decision_logic=None, logger=logger,
            run_id='r1', attended=False, adoption_skipped_by=None, dry_run=False)

        assert (setup.proceed, setup.persist, setup.persist_venue_claims) == (True, True, True)
        assert setup.boot_premise_violation.foreign_refs == ['OQ7X2A-HUMAN']


class TestTheHoldAtTheStart:
    """
    What the start does with what the cold start found (#499): whether it holds, whether it stamps
    the money records, and whether anything but the operator can lift the hold. Without a reconcile
    nothing observes the orders going, so only an attended start lifts it.
    """

    _VIOLATION = BootPremiseViolation(
        symbol='BTCUSD', foreign_refs=['OQ5A1-HUMAN'],
        detail='1 order(s) of another owner rest on BTCUSD while the account is declared exclusive')

    @staticmethod
    def _main(executor, setup: ColdStartSetup, reconciler=None) -> AutotraderMain:
        """A session object carrying only what the hold at the start reads."""
        main = AutotraderMain.__new__(AutotraderMain)
        main._executor = executor
        main._cold_start = setup
        main._run_timestamp = _CLOCK
        main._reconciler = reconciler
        main._operator_alerts = MagicMock()
        main._session_logger = RecordingLogger()
        main._exclusivity_violated_at = None
        main._accepted_foreign_orders = None
        # #652 — no hold over a fill the book does not hold, the case of every test here
        main._boot_read_hold = None
        main._boot_premise_lifter = None
        return main

    def test_without_a_reconcile_nothing_lifts_it_by_itself(self, executor):
        main = self._main(executor, ColdStartSetup(boot_premise_violation=self._VIOLATION))

        main._hold_entries_at_boot(attended=False)

        assert executor.get_entry_holds().is_held(EntryHoldReason.BOOT_PREMISE)
        assert main._boot_premise_lifter is None
        assert main._exclusivity_violated_at == _CLOCK.isoformat()

    def test_with_a_reconcile_its_cycles_may_lift_it(self, executor):
        main = self._main(executor, ColdStartSetup(boot_premise_violation=self._VIOLATION),
                          reconciler=object())

        main._hold_entries_at_boot(attended=False)

        assert main._boot_premise_lifter is not None

    def test_an_accepted_order_still_resting_holds_nothing_and_is_stamped(self, executor):
        """The operator accepted it, so nothing is held; the account is still not the bot's alone."""
        main = self._main(executor, ColdStartSetup(accepted_foreign_refs=['OQ5A1-HUMAN']),
                          reconciler=object())

        main._hold_entries_at_boot(attended=False)

        assert not executor.get_entry_holds().is_held(EntryHoldReason.BOOT_PREMISE)
        assert main._boot_premise_lifter is None
        assert main._exclusivity_violated_at == _CLOCK.isoformat()

    def test_a_clean_start_stamps_nothing(self, executor):
        main = self._main(executor, ColdStartSetup(), reconciler=object())

        main._hold_entries_at_boot(attended=False)

        assert main._exclusivity_violated_at is None
        assert not executor.get_entry_holds().get_all()

    def test_a_fill_the_book_does_not_hold_holds_and_is_carried(self, spot_executor):
        # #652 — the boot read found an entry of ours the book does not hold
        written = datetime(2026, 9, 14, 7, 59, 58, tzinfo=timezone.utc)
        boot_read = BootRead(
            written_at=written, read_from=written - timedelta(seconds=5), read_to=_CLOCK,
            complete=True, fills=[BootFill(
                client_order_id='p8b3f_8', broker_ref='OQX3', symbol='BTCUSD',
                direction=OrderDirection.LONG, lots=0.001, filled_lots=0.001,
                closed_at=written + timedelta(seconds=1), fill_class=BootFillClass.UNBOOKED_ENTRY,
                reason='it opens a position the book does not hold')])
        main = self._main(spot_executor, ColdStartSetup(boot_read=boot_read))

        main._hold_entries_over_unbooked_fills(attended=False)

        assert spot_executor.get_entry_holds().is_held(EntryHoldReason.UNBOOKED_FILL)
        assert main._boot_read_hold == BootReadHoldCarryOver(
            written_at_utc=written.isoformat(),
            read_from_utc=(written - timedelta(seconds=5)).isoformat(),
            client_order_ids=['p8b3f_8'])

    def test_a_clean_boot_read_holds_nothing(self, spot_executor):
        boot_read = BootRead(written_at=_CLOCK, read_from=_CLOCK, read_to=_CLOCK, complete=True)
        main = self._main(spot_executor, ColdStartSetup(boot_read=boot_read))

        main._hold_entries_over_unbooked_fills(attended=False)

        assert not spot_executor.get_entry_holds().get_all()
        assert main._boot_read_hold is None

    def test_a_read_whose_every_fill_was_booked_holds_nothing_and_carries_nothing(self, spot_executor):
        # #652-B — the start booked the buy it found, so nothing is left to hold or to hand on
        written = datetime(2026, 9, 14, 7, 59, 58, tzinfo=timezone.utc)
        boot_read = BootRead(
            written_at=written, read_from=written - timedelta(seconds=5), read_to=_CLOCK,
            complete=True, fills=[BootFill(
                client_order_id='p8b3f_8', broker_ref='OQX3', symbol='BTCUSD',
                direction=OrderDirection.LONG, lots=0.001, filled_lots=0.001,
                closed_at=written + timedelta(seconds=1), fill_class=BootFillClass.UNBOOKED_ENTRY,
                reason='it opens a position the book does not hold',
                booked_position_id='pos_btcusd_8')])
        main = self._main(spot_executor, ColdStartSetup(boot_read=boot_read))

        main._hold_entries_over_unbooked_fills(attended=False)

        assert not spot_executor.get_entry_holds().get_all()
        assert main._boot_read_hold is None, 'no hold of this kind reaches the next start'


class TestBothReadsHonourADeclaredContinuation:
    """
    The boot reads a bot's carry-over twice, and a declared continuation (#358) has to hold for
    both: the EARLY read hands the baseline, the drawdown curve and the deployment to the session,
    the cold-start step reads the document again for the keys and the book. One recipe builds the
    store for both — a continuation honoured by only one would adopt the book and miss the
    baseline, and a restart stage would then trade with no risk limit armed.
    """

    @staticmethod
    def _later_stage(cold_start_config, root):
        """The restart stage, declaring that it continues 'cert_soft'."""
        return SimpleNamespace(
            cold_start=cold_start_config.model_copy(update={'enabled': True, 'path': str(root)}),
            adapter_type='mock', symbol='BTCUSD', bot_id='cert01',
            carry_over_from='cert_soft', get_unit_name=lambda: 'cert_restart',
            capital=SimpleNamespace(exclusive_account=False))

    def test_the_early_read_and_the_adoption_accept_the_same_document(
            self, executor, config, logger, tmp_path):
        baseline = RiskBaseline(kind=BaselineKind.SESSION_FIXED, value=23.72,
                                taken_at_utc='2026-10-14T11:00:01+00:00',
                                origin=BaselineOrigin.FIRST_TICK)
        ColdStartStateStore(root=tmp_path, profile='cert_soft', symbol='BTCUSD', logger=logger,
                            run_id='run_soft', bot_id='cert01').save(
            session_key='', highest_position_counter=2, risk_baseline=baseline)
        later = self._later_stage(config, tmp_path)

        early = read_carry_over(later)
        setup = setup_cold_start(
            config=later, executor=executor, decision_logic=None, logger=logger,
            run_id='run_restart', attended=False, adoption_skipped_by=None, dry_run=True)

        assert early.payload.risk_baseline == baseline
        assert early.load.outcome == CarryOverLoadOutcome.ACCEPTED
        adopted = setup.store.get_last_load()
        assert (adopted.outcome, adopted.writer_profile) == (
            CarryOverLoadOutcome.ACCEPTED, 'cert_soft')


class TestTheEventLoopSeam:
    """
    The seam that decides whether a pass writes the carry-over (#355 / #356).

    Exercised through `__new__` for the same reason the rest of this file is: the method needs
    four attributes of the event loop's cadence work, and building a real one would drag in a
    store, a reconciler and a decision logic without testing any of them.
    """

    @staticmethod
    def _loop(executor, writes, drift_ticks=500, risk_baseline=None):
        """The event loop's cadence work carrying only what the carry-over seam reads."""
        loop = AutotraderCadenceWork.__new__(AutotraderCadenceWork)
        loop._executor = executor
        loop._persist_carry_over = lambda: writes.append(True) or True
        loop._book_watcher = PositionBookWatcher(executor.portfolio.get_open_positions())
        loop._book_drift_interval_ticks = drift_ticks
        loop._last_book_drift_tick = 0
        # #356 — the baseline half of the same document. None/None is "no tracker", which is
        # every case in this class except the baseline tests below.
        loop._risk_baseline = risk_baseline
        loop._persisted_baseline = (
            risk_baseline.get_baseline() if risk_baseline is not None else None)
        # #652-D — the boot write carried the hold over a found fill as it stood
        loop._persisted_boot_read_hold = loop._boot_read_hold_stands()
        return loop

    def test_a_hold_over_a_found_fill_lifted_in_the_session_is_written_once(self, spot_executor):
        # #652-D — a venue that cancelled the order in flight moves no position, so only the lifted
        # hold can make the carry-over fall behind
        holds = spot_executor.get_entry_holds()
        holds.hold(EntryHoldReason.UNBOOKED_FILL, None, 'an order in flight')
        writes = []
        loop = self._loop(spot_executor, writes)
        loop.persist_carry_over_if_needed(ticks_processed=1)
        assert writes == []

        holds.lift(EntryHoldReason.UNBOOKED_FILL, EntryHoldLift.OBSERVED, None)
        loop.persist_carry_over_if_needed(ticks_processed=2)
        loop.persist_carry_over_if_needed(ticks_processed=3)

        assert len(writes) == 1

    def test_a_structural_change_writes_once_and_then_stays_quiet(self, spot_executor):
        writes = []
        loop = self._loop(spot_executor, writes)
        # The watcher is seeded on the book as it stood at construction, so the position
        # appearing afterwards is the change this pass sees.
        spot_executor.portfolio.restore_position_book([_note()])

        loop.persist_carry_over_if_needed()
        loop.persist_carry_over_if_needed()

        assert len(writes) == 1

    def test_a_failed_write_is_retried_on_the_next_pass(self, spot_executor):
        # The watcher must not advance on a write that did not go through: the change would
        # be reported once, to a caller that could not act on it, and the position would be
        # missing from the note until something else happened to move the book.
        attempts = []
        loop = self._loop(spot_executor, [])
        loop._persist_carry_over = lambda: attempts.append(False) or False
        spot_executor.portfolio.restore_position_book([_note()])

        loop.persist_carry_over_if_needed()
        loop.persist_carry_over_if_needed()
        loop.persist_carry_over_if_needed()

        assert len(attempts) == 3

    def test_a_moved_stop_waits_for_the_tick_cadence(self, spot_executor):
        # 11 ms per write on this tree, and a trailing stop moves on nearly every tick of a
        # trend — so the frequent half is bounded by ticks instead of firing immediately.
        writes = []
        loop = self._loop(spot_executor, writes, drift_ticks=500)
        spot_executor.portfolio.restore_position_book([_note()])
        loop.persist_carry_over_if_needed(ticks_processed=1)
        assert len(writes) == 1

        spot_executor.get_open_positions()[0].stop_loss = 60000.0

        loop.persist_carry_over_if_needed(ticks_processed=2)
        assert len(writes) == 1

        loop.persist_carry_over_if_needed(ticks_processed=600)
        assert len(writes) == 2

    def test_the_cadence_needs_no_clock(self, spot_executor):
        # The first passes happen before the canonical clock is injected — a cadence that
        # asked for the time would raise ClockNotInjectedError inside the event loop.
        writes = []
        loop = self._loop(spot_executor, writes)
        spot_executor.portfolio.restore_position_book([_note()])

        loop.persist_carry_over_if_needed(ticks_processed=0)

        assert len(writes) == 1

    def test_nothing_wired_is_a_no_op(self, spot_executor):
        loop = self._loop(spot_executor, [])
        loop._persist_carry_over = None

        loop.persist_carry_over_if_needed()


class TestTheBaselineReachesTheDiskBeforeAHardKill:
    """
    The one write the position book cannot carry (#356).

    The carry-over used to be written in-run only when the open BOOK changed structurally,
    and only in spot mode. That left three sessions writing their risk baseline for the
    first time at SHUTDOWN: a margin session (no book is written at all), a spot session
    that never opens a position, and any session killed before its first trade. A hard kill
    — OOM, power, `kill -9` — is precisely the moment a shutdown write does not happen, and
    the successor then re-anchors its baseline at the drawn-down value. That is the drift
    #356 exists to remove, surviving in the case it was written for.

    The boot write cannot cover it either: it runs BEFORE the first tick, when no baseline
    has been taken yet.
    """

    @staticmethod
    def _tracker(value: float, kind: BaselineKind = BaselineKind.SESSION_FIXED):
        """A tracker that has already taken its baseline, as the first tick leaves it."""
        tracker = RiskBaselineTracker(
            mode=kind, restored=None, spot_mode=False, exclusive_account=False,
            clock_fn=lambda: _CLOCK, logger=RecordingLogger())
        tracker.ensure_taken(value)
        return tracker

    @staticmethod
    def _loop(executor, writes, tracker, drift_ticks=500, seeded=None):
        """The cadence work of a loop whose book is quiet, so only the baseline can trigger a write."""
        loop = AutotraderCadenceWork.__new__(AutotraderCadenceWork)
        loop._executor = executor
        loop._persist_carry_over = lambda: writes.append(True) or True
        loop._book_watcher = PositionBookWatcher(executor.portfolio.get_open_positions())
        loop._book_drift_interval_ticks = drift_ticks
        loop._last_book_drift_tick = 0
        loop._risk_baseline = tracker
        loop._persisted_baseline = seeded
        loop._persisted_boot_read_hold = False
        return loop

    def test_a_baseline_taken_this_session_is_written_without_a_book_change(
            self, spot_executor):
        writes = []
        loop = self._loop(spot_executor, writes, self._tracker(10_000.0))

        loop.persist_carry_over_if_needed(ticks_processed=1)

        assert len(writes) == 1, (
            'the baseline reaches the disk for the first time at shutdown — a hard kill '
            'loses it, and the successor re-anchors at the drawn-down value')

    def test_and_then_it_stays_quiet(self, spot_executor):
        """A fixed baseline never changes again, so one write is the whole cost."""
        writes = []
        loop = self._loop(spot_executor, writes, self._tracker(10_000.0))

        loop.persist_carry_over_if_needed(ticks_processed=1)
        loop.persist_carry_over_if_needed(ticks_processed=2)
        loop.persist_carry_over_if_needed(ticks_processed=600)

        assert len(writes) == 1

    def test_a_restored_baseline_is_not_written_again(self, spot_executor):
        """
        It came FROM the disk and the boot write already carried it.

        Seeded at construction rather than assumed: a tracker holding a record before the
        first tick restored it, and re-writing it would spend 11 ms proving what is already
        on disk.
        """
        tracker = self._tracker(10_000.0)
        writes = []
        loop = self._loop(spot_executor, writes, tracker,
                          seeded=tracker.get_baseline())

        loop.persist_carry_over_if_needed(ticks_processed=1)

        assert writes == []

    def test_a_new_peak_waits_for_the_cadence(self, spot_executor):
        """
        A high-water mark advances on a great many ticks of a trend, at 11 ms a write.

        Writing a peak late is safe in a way writing the FIRST baseline late is not: a
        stale, lower peak is a looser limit, never a tighter one.
        """
        tracker = self._tracker(10_000.0, BaselineKind.HIGH_WATER_MARK)
        writes = []
        loop = self._loop(spot_executor, writes, tracker, drift_ticks=500,
                          seeded=tracker.get_baseline())

        tracker.observe(10_500.0)
        loop.persist_carry_over_if_needed(ticks_processed=2)
        assert writes == [], 'a write per new peak, on every tick of a trend'

        loop.persist_carry_over_if_needed(ticks_processed=600)
        assert len(writes) == 1

    def test_a_session_without_a_tracker_is_unaffected(self, spot_executor):
        """The negative control — nothing here may start writing on its own."""
        writes = []
        loop = self._loop(spot_executor, writes, None)

        loop.persist_carry_over_if_needed(ticks_processed=1)

        assert writes == []


def _fixed_baseline(value: float, kind: BaselineKind = BaselineKind.SESSION_FIXED):
    """A tracker that has taken its baseline, as the first tick leaves it."""
    tracker = RiskBaselineTracker(
        mode=kind, restored=None, spot_mode=False, exclusive_account=False,
        clock_fn=lambda: _CLOCK, logger=RecordingLogger())
    tracker.ensure_taken(value)
    return tracker


def _readings(value: float, orders_to: Optional[OrdersTo]) -> ColdStartPayload:
    """A carry-over holding a denominator and a curve, written by a session of the given kind."""
    return ColdStartPayload(
        risk_baseline=RiskBaseline(
            kind=BaselineKind.HIGH_WATER_MARK, value=value,
            taken_at_utc=_CLOCK.isoformat(), origin=BaselineOrigin.HWM_UPDATE),
        account_drawdown=AccountDrawdownCarryOver(
            max_equity=value, max_drawdown=0.0, max_drawdown_pct=0.0,
            taken_at_utc=_CLOCK.isoformat()),
        readings_orders_to=orders_to)


class TestTheReadingsFollowTheRunKind:
    """
    The drawdown curve and the risk baseline are readings of ONE account (#626).

    A rehearsal's account is simulated. Continued by the real-money session after it, its peak
    and its denominator would measure real money — the breaker blocking entries from the first
    tick, or loosening every limit, depending on which side of the real account the simulated
    one stood. So a session continues the readings only when a session of its own kind wrote
    them, and a rehearsal never writes over what real money wrote.
    """

    @pytest.mark.parametrize('model', ['executor', 'spot_executor'])
    def test_real_money_after_a_rehearsal_starts_fresh_and_replaces_its_readings(
            self, model, request, tmp_path):
        executor = request.getfixturevalue(model)
        store = ColdStartStateStore(tmp_path, 'btcusd_test', 'BTCUSD', RecordingLogger())
        rehearsal = _main(executor, store, persist=True, persist_venue_claims=False,
                          risk_baseline=_fixed_baseline(10_400.0, BaselineKind.HIGH_WATER_MARK))
        rehearsal._load_carry_over_records(OrdersTo.SIMULATED)
        rehearsal._persist_cold_start_carry_over(refresh_index=False)
        assert store.load().readings_orders_to is OrdersTo.SIMULATED

        # The boot write comes before the first tick: no baseline of its own yet
        real = _main(executor, store, persist=True)
        real._carried = store.load()
        assert real._load_carry_over_records(OrdersTo.VENUE) == ColdStartPayload(), (
            "a real-money session continued a rehearsal's peak and denominator")
        assert real._readings_verdict is ReadingsVerdict.RUN_KIND_CHANGED
        assert 'rehearsal' in real._readings_note
        assert any('start fresh' in line for line in real._session_logger.infos)

        real._persist_cold_start_carry_over(refresh_index=False)
        stored = store.load()
        assert stored.risk_baseline is None and stored.account_drawdown is None, (
            "the rehearsal's readings outlived the boot write under a real-money stamp")
        assert stored.readings_orders_to is OrdersTo.VENUE

    @pytest.mark.parametrize('model', ['executor', 'spot_executor'])
    def test_real_money_continues_its_own_readings_across_a_rehearsal(
            self, model, request, tmp_path):
        executor = request.getfixturevalue(model)
        store = ColdStartStateStore(tmp_path, 'btcusd_test', 'BTCUSD', RecordingLogger())
        first = _main(executor, store, persist=True, risk_baseline=_fixed_baseline(10_000.0))
        first._load_carry_over_records(OrdersTo.VENUE)
        first._persist_cold_start_carry_over(refresh_index=False)

        rehearsal = _main(executor, store, persist=True, persist_venue_claims=False,
                          risk_baseline=_fixed_baseline(7_777.0))
        rehearsal._carried = store.load()
        assert rehearsal._load_carry_over_records(OrdersTo.SIMULATED) == ColdStartPayload()
        rehearsal._persist_cold_start_carry_over(refresh_index=False)
        assert store.load().risk_baseline.value == 10_000.0, (
            "a rehearsal wrote over real money's denominator")

        again = _main(executor, store, persist=True)
        again._carried = store.load()
        carried = again._load_carry_over_records(OrdersTo.VENUE)
        assert again._readings_verdict is ReadingsVerdict.CONTINUED
        assert carried.risk_baseline.value == 10_000.0
        assert again._readings_note == ''

    def test_a_rehearsal_continues_a_rehearsal(self, executor):
        """The mechanism stays rehearsable: mock sessions and dry runs carry their own."""
        main = _main(executor, SpyStore(), persist=True, persist_venue_claims=False)
        main._carried = _readings(10_400.0, OrdersTo.SIMULATED)

        carried = main._load_carry_over_records(OrdersTo.SIMULATED)

        assert carried.risk_baseline.value == 10_400.0
        assert main._readings_verdict is ReadingsVerdict.CONTINUED

    def test_a_rehearsal_after_real_money_writes_none_of_its_own(self, executor):
        store = SpyStore()
        executor.portfolio.sample_equity()
        main = _main(executor, store, persist=True, persist_venue_claims=False,
                     risk_baseline=_fixed_baseline(7_777.0))
        main._carried = _readings(10_000.0, OrdersTo.VENUE)

        assert main._load_carry_over_records(OrdersTo.SIMULATED) == ColdStartPayload()
        main._persist_cold_start_carry_over()

        written = store.saves[0]
        assert written['risk_baseline'] is None and written['account_drawdown'] is None
        assert written['readings_orders_to'] is None and written['replace_readings'] is False
        assert 'next session that places real orders' in main._readings_note

    def test_an_unrecorded_carry_over_is_not_continued(self, executor):
        """Written before the kind was recorded: it may be a rehearsal's, so it is not trusted."""
        main = _main(executor, SpyStore(), persist=True)
        main._carried = _readings(10_000.0, None)

        assert main._load_carry_over_records(OrdersTo.VENUE) == ColdStartPayload()
        assert main._readings_verdict is ReadingsVerdict.NOT_RECORDED
        assert 'does not say' in main._readings_note

    def test_a_new_deployment_starts_fresh_and_is_only_said(self, executor):
        store = SpyStore()
        main = _main(executor, store, persist=True, new_deployment=True)
        main._carried = _readings(10_000.0, OrdersTo.VENUE)

        assert main._load_carry_over_records(OrdersTo.VENUE) == ColdStartPayload()
        assert main._readings_verdict is ReadingsVerdict.NEW_DEPLOYMENT
        assert main._readings_note == '', 'a fresh start the operator asked for is no finding'
        assert any('new deployment' in line for line in main._session_logger.infos)

        main._persist_cold_start_carry_over()
        assert store.saves[0]['replace_readings'] is True

    def test_the_final_figures_follow_the_same_rule(self, executor):
        """The closing write carries the curve on its own, so it needs the rule as well."""
        store = SpyStore()
        executor.portfolio.sample_equity()
        main = _main(executor, store, persist=True, persist_venue_claims=False)
        main._event_loop = SimpleNamespace(get_highest_period_no=lambda: 3)
        main._carried = _readings(10_000.0, OrdersTo.VENUE)
        main._load_carry_over_records(OrdersTo.SIMULATED)

        main._carry_over_final_figures()

        assert store.saves[0]['account_drawdown'] is None
        assert store.saves[0]['highest_period_no'] == 3

    def test_a_replacement_still_pending_at_the_close_keeps_the_baseline(self, executor):
        """No earlier write went through: replacing the readings must not erase the baseline."""
        store = SpyStore()
        main = _main(executor, store, persist=True,
                     risk_baseline=_fixed_baseline(10_000.0))
        main._event_loop = SimpleNamespace(get_highest_period_no=lambda: 1)
        main._carried = _readings(10_400.0, OrdersTo.SIMULATED)
        main._load_carry_over_records(OrdersTo.VENUE)

        main._carry_over_final_figures()

        written = store.saves[0]
        assert written['replace_readings'] is True
        assert written['risk_baseline'].value == 10_000.0
        assert main._replace_readings_pending is False
