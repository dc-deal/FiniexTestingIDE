"""
FiniexTestingIDE - AutoTrader Startup Preparation
Pipeline object creation for live AutoTrader sessions.

Mirrors process_startup_preparation.py for backtesting.
"""

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from python.api.api_contract import API_CONTRACT_VERSION
from python.configuration.app_config_manager import AppConfigManager
from python.configuration.config_name_resolver import configuration_name
from python.configuration.market_config_manager import MarketConfigManager
from python.configuration.sentiment_config_manager import SentimentConfigManager
from python.framework.autotrader.dry_run_resolver import resolve_orders_to, session_orders_to
from python.framework.autotrader.live_clipping_monitor import LiveClippingMonitor
from python.framework.autotrader.run_record.session_run_index import write_run_index_for_session
from python.framework.autotrader.startup.autotrader_account_model import AutotraderAccountModel
from python.framework.autotrader.startup.autotrader_broker_config_setup import create_broker_config
from python.framework.autotrader.startup.autotrader_data_preparer import build_scenario_from_config
from python.framework.autotrader.startup.autotrader_logger_bundle import AutotraderLoggerBundle
from python.framework.autotrader.startup.autotrader_pipeline_bundle import AutotraderPipelineBundle
from python.framework.autotrader.startup.autotrader_warmup_preparator import (
    AutotraderWarmupPreparator,
)
from python.framework.bars.bar_rendering_controller import BarRenderingController
from python.framework.constants.run_layout_constants import (
    RUN_SUMMARY_LOG_NAME,
    RUN_TYPE_AUTOTRADER,
    SESSION_GLOBAL_LOG_NAME,
    SESSION_LOG_NAME,
)
from python.framework.decision_logic.abstract_decision_logic import AbstractDecisionLogic
from python.framework.exceptions.file_lock_errors import FileLockHeldError
from python.framework.exceptions.order_feature_errors import OrderFeatureRefusedError
from python.framework.factory.decision_logic_factory import DecisionLogicFactory
from python.framework.factory.live_trade_executor_factory import build_live_executor
from python.framework.factory.worker_factory import WorkerFactory
from python.framework.logging.scenario_logger import ScenarioLogger
from python.framework.process.process_startup_preparation import inject_signal_providers
from python.framework.reporting.io.run_header_io import data_windows_of
from python.framework.signal_data.signal_data_provider import SignalDataProvider
from python.framework.signal_data.signal_source_resolver import SignalSourceResolver
from python.framework.signal_data.transport.signal_boot_resolver import prepare_live_signal_boot
from python.framework.store.abstract_store_index import SESSION_INDEX_LOCK_WAIT_S
from python.framework.store.broker_config_freeze import freeze_broker_config
from python.framework.store.composite_definition_freeze import freeze_composite_definition
from python.framework.store.entry_members.run_entry_members import run_member_folder
from python.framework.store.entry_members.run_entry_writer import RunEntryWriter
from python.framework.store.entry_members.strategy_file_writer import StrategyFileWriter
from python.framework.store.rendered_config_layers_freeze import freeze_rendered_config_layers
from python.framework.store.run_config_store import RunConfigStore
from python.framework.stress_test.stale_data_stress_driver import (
    StaleDataStressDriver,
    build_stale_stress_driver,
)
from python.framework.trading_env.abstract_trade_executor import AbstractTradeExecutor
from python.framework.trading_env.broker_config import BrokerConfig
from python.framework.trading_env.decision_trading_api import DecisionTradingApi
from python.framework.trading_env.live.live_trade_executor import LiveTradeExecutor
from python.framework.types.api.report_types import DataWindow, ParentKind, RunHeader
from python.framework.types.autotrader_types.autotrader_config_types import AutoTraderConfig
from python.framework.types.autotrader_types.display_label_cache import DisplayLabelCache
from python.framework.types.composite_types import CompositeDocument, RunAxes
from python.framework.types.config_types.config_layer_types import ValueLayers
from python.framework.types.config_types.connection_policy_config_types import ConnectionPolicy
from python.framework.types.live_types.live_execution_types import TimeoutConfig
from python.framework.types.market_types.market_data_types import Bar
from python.framework.types.market_types.market_types import TradingContext
from python.framework.types.process_data_types import ProcessDataPackage
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.run_kind_types import TicksFrom
from python.framework.types.run_origin_types import CodeIdentity, RunOrigin
from python.framework.types.twin_pairing_types import TwinPairingRecord
from python.framework.types.signal_data_types import (
    SignalLiveBoot,
    SignalSourceMode,
    SignalSourceResolution,
)
from python.framework.types.store_member_types import RunEntryMemberId
from python.framework.types.trading_env_types.broker_types import BrokerType
from python.framework.types.trading_env_types.order_types import OrderType
from python.framework.types.trading_env_types.stress_test_types import StressTestConfig
from python.framework.utils.account_currency_resolver import resolve_account_currency
from python.framework.utils.file_utils import create_directory
from python.framework.utils.git_info_utils import get_git_commit
from python.framework.utils.run_id_utils import mint_run_id, session_key_from_run_id
from python.framework.validators.adapter_wiring_validator import REPLAY_TICK_SOURCE
from python.framework.validators.capital_validator import (
    check_account_sufficiency,
    describe_missing_reference_price,
)
from python.framework.validators.component_metadata_advisory import (
    surface_decision_logic_version,
)
from python.framework.validators.decision_logic_hook_validator import (
    check_cold_start_hook,
    check_order_feature_declaration,
)
from python.framework.workers.abstract_signal_worker import AbstractSignalWorker
from python.framework.workers.worker_orchestrator import WorkerOrchestrator

# How far back the archive is read when the producer could not be asked for its own
# replay window at boot (#473, degraded start). Wide enough that a session restarted
# after a night still mounts something; the staleness contract judges whether it is
# usable, which is not this number's job.
_DEGRADED_REPLAY_WINDOW_HOURS: float = 24.0



def _ticks_from(config: AutoTraderConfig) -> TicksFrom:
    """
    Where this session's ticks come from.

    Args:
        config: The resolved AutoTrader configuration

    Returns:
        ARCHIVE for the replaying tick source, VENUE for every other
    """
    return TicksFrom.ARCHIVE if config.tick_source.type == REPLAY_TICK_SOURCE else TicksFrom.VENUE


def _data_windows(config: AutoTraderConfig, run_timestamp: datetime) -> List[DataWindow]:
    """
    The market window this session covers.

    Args:
        config: The resolved AutoTrader configuration
        run_timestamp: The session start (UTC)

    Returns:
        A mock session's replayed window, by the same rule a backtest's scenarios use; a venue
        session's own start with an open end
    """
    if config.scenario_settings is not None:
        return data_windows_of([build_scenario_from_config(config)])
    return [DataWindow(unit_name=config.get_unit_name(), start_date=run_timestamp.isoformat())]


def _register_profile_config(source: Optional[Path], session_logger: ScenarioLogger) -> str:
    """
    Record which profile content this session is starting from, and return its identity.

    Never fatal, and never a reason not to trade: a store that cannot be written costs the run a
    join key, and the session itself is unaffected. The failure is said in the session's log,
    because an empty id read afterwards cannot tell a store that failed from one never asked.

    Args:
        source: The profile file this session was commissioned with, or None
        session_logger: Where a failed registration is reported

    Returns:
        The registered content id, or an empty string
    """
    if source is None:
        return ''
    try:
        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        store.set_index_lock_wait_s(SESSION_INDEX_LOCK_WAIT_S)
        entry = store.register(Path(source), RunConfigKind.AUTOTRADER_PROFILE)
        # Registration says the content exists; this says a RUN used it. Two steps on
        # purpose — a config listed by the finder is registered without being run.
        store.note_run(entry.config_id)
        return entry.config_id
    except (OSError, ValueError, KeyError, FileLockHeldError) as error:
        session_logger.warning(
            f'Run-config store: the profile {Path(source).name} was not registered '
            f'({type(error).__name__}: {error}). This session carries no config_id, so the run '
            f'index cannot join it to its profile; trading is not affected.')
        return ''


def _register_rendered_profile(
    rendered_profile: Optional[Dict[str, Any]],
    session_logger: ScenarioLogger,
) -> str:
    """
    Freeze what this session RUNS with, and return its identity (#547).

    Never fatal, for the same reason as the profile itself: the header and the session survive a
    store that cannot be written, and the header then says nothing rather than something untrue.

    Args:
        rendered_profile: The rendered document, or None when it could not be rendered
        session_logger: Where a failed registration is reported

    Returns:
        The registered content id, or an empty string
    """
    if rendered_profile is None:
        return ''
    try:
        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        store.set_index_lock_wait_s(SESSION_INDEX_LOCK_WAIT_S)
        entry = store.register_document(rendered_profile, RunConfigKind.AUTOTRADER_RENDERED)
        store.note_run(entry.config_id)
        return entry.config_id
    except (OSError, ValueError, KeyError, FileLockHeldError) as error:
        session_logger.warning(
            f'Run-config store: the rendered configuration was not frozen '
            f'({type(error).__name__}: {error}). This session carries no rendered_config_id, so '
            f'a backtest of its window cannot read what it ran with; trading is not affected.')
        return ''


def create_autotrader_loggers(
    config: AutoTraderConfig,
    run_timestamp: datetime,
    origin: RunOrigin,
    code_identity: Optional[CodeIdentity],
    deployment_id: str = '',
    rendered_profile: Optional[Dict[str, Any]] = None,
    rendered_profile_layers: Optional[ValueLayers] = None,
    twin_pairing: Optional[TwinPairingRecord] = None,
) -> AutotraderLoggerBundle:
    """
    Create all loggers for an AutoTrader session.

    Three separate loggers with distinct purposes:
    - global: Startup phases, shutdown, errors (file + direct console print)
    - session: Per-tick processing, daily rotated in session_logs/ subdir
    - summary: Post-session summary (file + console flush)

    Log directory layout:
        runs/autotrader/<name>/<run_id>/
            autotrader_global.log
            autotrader_summary.log
            session_logs/
                autotrader_session_YYYYMMDD.log
            events.csv

    Args:
        config: AutoTrader configuration
        run_timestamp: Session start timestamp (UTC)
        origin: Who or what started the session, for whom, on which installation (#551)
        code_identity: Which code the session runs, captured before this call (#551) — by the
            caller, because the startup guard needs it too and must not depend on a header
            being written; None when the capture failed, which the header then records as
            unknown before the session refuses to start
        deployment_id: The continuous deployment this session joins; empty for a one-off
        rendered_profile: What the session runs with, rendered before this call (#547) — frozen
            here and named by the header; None when it could not be rendered
        rendered_profile_layers: Which layer set each value of the rendered profile (#674), traced
            before this call — frozen beside it and named by the header; None when it could not be
            traced
        twin_pairing: What the start found when it held its strategy against the backtest its
            profile names (#628), made before this call; written on the header

    Returns:
        (global_logger, session_logger, summary_logger, run_dir, run_id)
    """
    # The unit name, by the one rule every report uses — the run directory once had a rule of
    # its own (`<symbol>_<adapter>`) for a profile without a name, and that profile is refused now.
    session_name = config.get_unit_name()
    # From config (file_logging.run_logs.autotrader) — the same source the API reads,
    # so a moved log root cannot make a session invisible to the run index.
    log_root = AppConfigManager().get_file_logging_config_object().run_logs.autotrader

    # Minted ONCE for all three loggers. Deriving it per logger would give three ids and
    # therefore three directories for one session — the trap this threading exists to avoid.
    run_id = mint_run_id(run_timestamp, log_root / session_name)

    # Global logger — startup/shutdown/errors
    global_logger = ScenarioLogger(
        scenario_set_name=session_name,
        scenario_name=SESSION_GLOBAL_LOG_NAME,
        run_timestamp=run_timestamp,
        run_id=run_id,
        log_root_override=log_root,
        log_member=RunEntryMemberId.SESSION_GLOBAL_LOG,
        run_type=RUN_TYPE_AUTOTRADER
    )

    run_dir = global_logger.get_log_dir()

    # Summary logger — post-session report (shares run_dir with global)
    summary_logger = ScenarioLogger(
        scenario_set_name=session_name,
        scenario_name=RUN_SUMMARY_LOG_NAME,
        run_timestamp=run_timestamp,
        run_id=run_id,
        log_root_override=log_root,
        log_member=RunEntryMemberId.SESSION_SUMMARY_LOG,
        run_type=RUN_TYPE_AUTOTRADER
    )

    # Session logger — event loop, daily rotated in session_logs/ subdir
    # Initial file logger is a placeholder — the event loop swaps it on
    # the first tick to match the tick's date (avoids wallclock vs replay mismatch).
    session_logger = ScenarioLogger(
        scenario_set_name=session_name,
        scenario_name=SESSION_LOG_NAME,
        run_timestamp=run_timestamp,
        run_id=run_id,
        log_root_override=log_root,
        log_member=RunEntryMemberId.SESSION_BOOT_LOG,
        run_type=RUN_TYPE_AUTOTRADER,
        # The tick-by-tick record of the session — every line carries the run's own time.
        # global and summary do not: they describe the session from outside a moment in it.
        event_time_column=True
    )

    rendered_config_id = ''
    # The run header goes down FIRST, before the session can fail — a crashed session is
    # exactly the one somebody needs to identify afterwards.
    # Only the COMMIT is needed here — `get_git_commit()` costs 68 ms where the full read
    # costs ~2.0 s, and the header has no use for branch / dirty (§42). The dirty state
    # arrives with the code identity, which the caller has already paid for (#551).
    if run_dir:
        rendered_config_id = _register_rendered_profile(rendered_profile, session_logger)
        # Which layer set each of its values (#674), frozen beside it: a document of its own, so the
        # rendered profile's id stays what the session ran with
        rendered_config_layers_id = freeze_rendered_config_layers(
            rendered_profile_layers, rendered_config_id, session_logger,
            index_lock_wait_s=SESSION_INDEX_LOCK_WAIT_S)
        # Which rules its composite keys are made under (#615), frozen beside what it runs with
        composite = freeze_composite_definition(CompositeDocument.SESSION, session_logger,
                                                index_lock_wait_s=SESSION_INDEX_LOCK_WAIT_S)
        header = RunHeader(
            run_id=run_id,
            start_time=run_timestamp,
            run_type=RUN_TYPE_AUTOTRADER,
            run_name=session_name,
            # Only a backtest can declare an exception: a session is what the venue holds
            features_beyond_venue=[],
            # Which continuous DEPLOYMENT this session belongs to (#497). The same field a
            # sweep's combination uses for its sweep, and the same KIND of parent: an identity
            # that groups runs without being one, defined by the runs that name it. Written
            # here because the header has a write and a read and no update path — a join key
            # missing from the run that produced it cannot be added afterwards, and nothing
            # else left behind says which sessions belonged together.
            parent_id=deployment_id or None,
            parent_kind=ParentKind.DEPLOYMENT if deployment_id else None,
            # The SOURCE file this session started from — no longer a file inside the run
            # directory: the copy was retired once the run-config store began freezing the
            # same content under `config_id` below, which is what a reader resolves.
            config_snapshot=Path(config.config_path).name,
            configuration_name=configuration_name(config.config_path),
            # Which profile content this session started from (#538). Registered at the start,
            # like the header itself, and never fatal: a profile the store cannot record is a
            # profile the session can still trade with.
            config_id=_register_profile_config(config.config_path, session_logger),
            # What the session RUNS with (#547): the profile above with the app_config layer
            # merged in and every schema default filled. Frozen here, at the start, because
            # this header has no update path and a session that dies at its first tick is the
            # one whose configuration somebody will want to read.
            rendered_config_id=rendered_config_id,
            rendered_config_layers_id=rendered_config_layers_id,
            composite_definition_id=composite.definition_id,
            composite_definition_fingerprint=composite.definition_fingerprint,
            composite_key_version=composite.key_version,
            twin_pairing=twin_pairing,
            app_version=AppConfigManager().get_version(),
            git_commit=get_git_commit(),
            # Always both (#551): an AutoTrader session always reports, so its code identity is
            # always captured, and a session killed before its close still says which code it ran.
            origin=origin,
            code_identity=code_identity,
            # Which KIND of session this is, from the resolved configuration rather than the
            # file: where the ticks come from and where the orders go (contract 12).
            ticks_from=_ticks_from(config),
            orders_to=resolve_orders_to(config),
            data_windows=_data_windows(config, run_timestamp),
            # What the session is FOR, as the profile declares it (#576).
            run_purpose=config.run_purpose,
            report_contract=API_CONTRACT_VERSION,
        )
        write_run_index_for_session(
            lambda index: index.register_run(header, run_dir), session_logger, 'this session')

    # Create session_logs/ subdir (event loop will create files there) — only when log files are
    # written: the run directory exists either way, the daily logs only with the switch on (#621)
    if run_dir and AppConfigManager().get_file_logging_config_object().scenario_enabled:
        create_directory(run_dir / run_member_folder(RunEntryMemberId.SESSION_DAY_LOG),
                         holds="the session's daily logs")

    return AutotraderLoggerBundle(
        global_logger=global_logger,
        session_logger=session_logger,
        summary_logger=summary_logger,
        run_dir=run_dir,
        run_id=run_id,
        rendered_config_id=rendered_config_id,
    )


def session_run_axes(config: AutoTraderConfig) -> RunAxes:
    """
    The resolved axes of this session's kind of run — the run part of its composite key (#626).

    Args:
        config: The resolved AutoTrader configuration

    Returns:
        The axes — raises DryRunConflictError for a profile the dry-run rule refuses
    """
    return RunAxes(run_type=RUN_TYPE_AUTOTRADER, ticks_from=_ticks_from(config),
                   orders_to=session_orders_to(config))


def _newest_bar_close(bar_controller: BarRenderingController, symbol: str) -> Optional[float]:
    """
    The most recent close across whatever timeframes carry bars, or None.

    Read from the warmup bars rather than from a tick: at boot no tick has arrived, and the
    adapter contract has no price read at all. Any timeframe will do — the newest close of
    each is the same last traded price, so the highest one wins only by arriving latest.

    Args:
        bar_controller: The controller, after warmup injection
        symbol: The instrument

    Returns:
        The close, or None when warmup produced no bars (a strategy with no bar workers)
    """
    newest: Optional[Bar] = None
    for bars in bar_controller.get_all_bar_history(symbol).values():
        if not bars:
            continue
        candidate = bars[-1]
        if newest is None or candidate.timestamp > newest.timestamp:
            newest = candidate
    return newest.close if newest is not None else None


def setup_pipeline(
    config: AutoTraderConfig,
    logger: ScenarioLogger,
    run_id: str,
    package: Optional[ProcessDataPackage] = None,
    run_dir: Optional[Path] = None,
) -> AutotraderPipelineBundle:
    """
    Create all pipeline objects for AutoTrader session.

    Reads as the boot order itself: each phase builds one part and hands it to the next.
    Every phase longer than a few lines has its own function below this one, so the order
    stays visible here and the construction detail sits one level down.

    Mirrors process_startup_preparation phases.

    Args:
        config: AutoTrader configuration
        logger: ScenarioLogger instance
        run_id: This session's run id — its random half becomes the client-order-id
            discriminator every order carries to the venue (#473)
        package: Prepared scenario data package (#438, mock) — its signal series is injected
            into SIGNAL workers and its warmup bars into the bar controller; None for a
            live-adapter session
        run_dir: The session's run directory, where it records the warmup history it started
            from; None records nothing

    Returns:
        The pipeline bundle — every object the session needs, wired
    """
    # === Phase 1: Broker Config ===
    balances, explicit_account_currency, broker_config = _resolve_broker_and_balances(
        config, logger)

    # === Phase 2: DecisionLogic Requirements ===
    decision_logic_factory, required_order_types = _resolve_order_requirements(
        config, logger)

    # === Phase 3: Resolve trading model ===
    account = _resolve_account_model(
        config, broker_config, balances, explicit_account_currency, logger)

    # === Phase 4: LiveTradeExecutor ===
    executor, connection_policy = _build_executor(
        config, logger, run_id, broker_config, balances, account)

    # === Phase 5: TradingContext ===
    adapter = broker_config.adapter
    volume_min = adapter.get_symbol_specification(config.symbol).volume_min
    trading_context = TradingContext(
        broker_type=BrokerType(config.broker_type),
        market_type=account.market_type,
        symbol=config.symbol,
        volume_min=volume_min,
        trading_model=account.trading_model,
        pip_size=adapter.get_pip_size(config.symbol),
    )

    # === Phase 6 + 6b: Workers and the source their signals come from ===
    workers, signal_source, live_boot = _build_workers(
        config, logger, package, trading_context)

    # === Phase 7 + 8: DecisionLogic, orchestrator, DecisionTradingApi ===
    decision_logic, worker_orchestrator = _build_decision_layer(
        config, logger, decision_logic_factory, trading_context, workers,
        signal_source, live_boot, executor, required_order_types)
    # The strategy's own files (#621): written at once, into the session's folder of the run
    run_writer = RunEntryWriter(run_dir, RUN_TYPE_AUTOTRADER) if run_dir else None
    decision_logic.set_strategy_file_writer(StrategyFileWriter(
        run_writer, RunEntryMemberId.SESSION_STRATEGY_FILE, logger))

    # === Phase 8: BarRenderingController ===
    bar_controller = BarRenderingController(
        logger=logger,
        max_history=config.execution.bar_max_history
    )
    bar_controller.register_workers(workers)
    logger.debug('✅ BarRenderingController created')

    # === Phase 9: Warmup + Display Label Cache ===
    display_label_cache = _run_warmup(
        config, logger, workers, bar_controller, connection_policy,
        decision_logic, balances, account, package, run_writer=run_writer)

    # === Phase 10: LiveClippingMonitor ===
    clipping_monitor = LiveClippingMonitor(
        report_interval_s=config.clipping_monitor.report_interval_s,
    )
    logger.debug(
        f'✅ ClippingMonitor: report_interval={config.clipping_monitor.report_interval_s}s'
    )

    # === Phase 11: Planned tick-plane stale windows (#444) ===
    stale_stress_driver = _build_stale_stress_driver(
        config, logger, package, executor, decision_logic)

    return AutotraderPipelineBundle(
        executor=executor,
        bar_controller=bar_controller,
        worker_orchestrator=worker_orchestrator,
        decision_logic=decision_logic,
        clipping_monitor=clipping_monitor,
        trading_model=account.trading_model,
        display_label_cache=display_label_cache,
        stale_stress_driver=stale_stress_driver,
    )


def _build_stale_stress_driver(
    config: AutoTraderConfig,
    logger: ScenarioLogger,
    package: Optional[ProcessDataPackage],
    executor: AbstractTradeExecutor,
    decision_logic: AbstractDecisionLogic,
) -> Optional[StaleDataStressDriver]:
    """
    Phase 11 — the planned TICK-plane stale windows, through the shared builder (#444).

    Structurally mock-only: the windows live in `scenario_settings`, which a LIVE profile
    does not carry at all (it streams from the broker and has no scenario to replay). So a
    deliberate outage cannot be injected against a real feed by configuration — the block
    is simply absent there. The SIGNAL plane needs nothing here: its windows are already
    carved out of the series by the shared MountPreparer.

    Args:
        config: AutoTrader configuration
        logger: ScenarioLogger instance (warnings → §35 pot)
        package: The prepared mock package, or None for live
        executor: The session's executor (where the market-data status lives)
        decision_logic: The decision notified on the window edges

    Returns:
        The driver, or None when the profile declares no window on its tick source
    """
    settings = config.scenario_settings
    if settings is None or package is None:
        return None
    # The data source the events name is the one the ticks came FROM, which is what
    # build_scenario_from_config resolved — not the execution broker, which can differ.
    return build_stale_stress_driver(
        StressTestConfig.from_dict(settings.stress_test_config),
        config.get_data_broker_type(),
        package.tick_ranges.get(config.symbol),
        executor, decision_logic, logger)


def _resolve_broker_and_balances(
    config: AutoTraderConfig,
    logger: ScenarioLogger,
) -> Tuple[Dict[str, float], Optional[str], BrokerConfig]:
    """
    Phase 1 — the broker config, and where this session's starting capital comes from.

    Args:
        config: AutoTrader configuration
        logger: ScenarioLogger instance

    Returns:
        The balances, the profile's explicit account currency if it declared one, and the
        broker config
    """
    # Balances source (#438): the mock replays a scenario → its scenario_settings.balances
    # (starting capital); live is filled from the broker inside create_broker_config (the
    # profile declares no balances).
    if config.scenario_settings is not None:
        balances = dict(config.scenario_settings.balances)
        explicit_account_currency = config.scenario_settings.account_currency
    else:
        balances = {}
        explicit_account_currency = None
    broker_config = create_broker_config(config, logger, balances)
    freeze_broker_config(broker_config, logger)
    return balances, explicit_account_currency, broker_config


def _resolve_order_requirements(
    config: AutoTraderConfig,
    logger: ScenarioLogger,
) -> Tuple[DecisionLogicFactory, List[OrderType]]:
    """
    Phase 2 — what the configured decision logic declares it needs, checked before anything
    is built.

    Args:
        config: AutoTrader configuration
        logger: ScenarioLogger instance

    Returns:
        The factory (reused to build the logic itself in phase 7) and the order types the
        logic declared
    """
    decision_logic_factory = DecisionLogicFactory(logger=logger)
    decision_logic_class, _ = decision_logic_factory.resolve_logic_class(
        config.strategy_config.get('decision_logic_type', '')
    )
    required_order_types = decision_logic_class.get_required_order_types(
        config.strategy_config.get('decision_logic_config', {})
    )
    logger.debug(
        f'📋 Decision logic requires: {[t.value for t in required_order_types]}'
    )
    # #493 — a logic that can leave an order resting at a venue must answer for finding one
    # there after a restart. Checked on the DECLARATION, before anything is built.
    cold_start_hook_error = check_cold_start_hook(decision_logic_class, required_order_types)
    if cold_start_hook_error:
        raise ValueError(cold_start_hook_error)
    # #625 — a logic has to say which order features it uses; whether its venue holds them is
    # asked where the trading API is built, against the adapter that really runs.
    order_feature_declaration_error = check_order_feature_declaration(decision_logic_class)
    if order_feature_declaration_error:
        raise OrderFeatureRefusedError(order_feature_declaration_error)
    return decision_logic_factory, required_order_types


def _resolve_account_model(
    config: AutoTraderConfig,
    broker_config: BrokerConfig,
    balances: Dict[str, float],
    explicit_account_currency: Optional[str],
    logger: ScenarioLogger,
) -> AutotraderAccountModel:
    """
    Phase 3 — what kind of account this session trades, and in which currency.

    Args:
        config: AutoTrader configuration
        broker_config: The broker config from phase 1
        balances: The balances from phase 1
        explicit_account_currency: The profile's override, or None
        logger: ScenarioLogger instance — a currency the rule normalized is logged there

    Returns:
        The resolved account model
    """
    market_config_manager = MarketConfigManager()
    market_type = market_config_manager.get_market_type(config.broker_type)
    trading_model = market_config_manager.get_trading_model(config.broker_type)
    # Validate: balances must be resolved
    if not balances:
        raise ValueError(
            f"Configuration error: AutoTrader profile '{config.profile_name}' resolved no balances.\n"
            f"Mock: set 'scenario_settings.balances' (e.g. {{ \"USD\": 10000.0 }}).\n"
            f"Live: the broker returned no balance for the symbol's currencies."
        )

    # The one rule both pipelines share (#615): explicit override, else derived from the
    # balances and the symbol; spot settles in the quote currency.
    symbol_spec = broker_config.adapter.get_symbol_specification(config.symbol)
    resolution = resolve_account_currency(
        explicit_account_currency, balances,
        symbol_spec.base_currency, symbol_spec.quote_currency, trading_model)
    if resolution.account_currency is None:
        raise ValueError(
            f"Configuration error: AutoTrader profile '{config.profile_name}' declares no account "
            f"currency, and its balances {sorted(balances)} hold neither "
            f"{symbol_spec.base_currency} nor {symbol_spec.quote_currency}.\n"
            f"Set 'scenario_settings.account_currency', or give a balance in one of the two."
        )
    if resolution.normalized_from is not None:
        logger.warning(
            f"💱 account_currency '{resolution.normalized_from}' normalized to quote "
            f"'{resolution.account_currency}' — spot settles in the quote currency, not the base "
            f"asset (base-denominated P&L would mix units)"
        )
    account_currency = resolution.account_currency

    return AutotraderAccountModel(
        market_type=market_type,
        trading_model=trading_model,
        symbol_spec=symbol_spec,
        account_currency=account_currency,
    )


def _build_executor(
    config: AutoTraderConfig,
    logger: ScenarioLogger,
    run_id: str,
    broker_config: BrokerConfig,
    balances: Dict[str, float],
    account: AutotraderAccountModel,
) -> Tuple[LiveTradeExecutor, ConnectionPolicy]:
    """
    Phase 4 — the executor every order goes through, and the connection policy behind it.

    Args:
        config: AutoTrader configuration
        logger: ScenarioLogger instance
        run_id: This session's run id
        broker_config: The broker config from phase 1
        balances: The balances from phase 1
        account: The account model from phase 3

    Returns:
        The wired executor and the broker's connection policy (phase 9 warms up over it)
    """
    broker_entry = MarketConfigManager().get_broker_entry(config.broker_type)
    connection_policy = broker_entry.broker_transport.connection
    # Every read and write a live session sends to its venue goes through this ladder, and a
    # budget of 0 never gives up — right for a stream whose whole job is to come back, wrong
    # for a request: the session-end broker-truth read (#362) and the boot reads would wait
    # through an outage for as long as it lasts. The model's default is 0, so a broker with no
    # transport block of its own would inherit it. A mock session reaches no venue.
    if config.adapter_type == 'live' and connection_policy.attempt_budget <= 0:
        raise ValueError(
            f"Configuration error: broker '{config.broker_type}' never gives up on a REST "
            f"request — in market_config.json, the brokers entry for '{config.broker_type}' "
            f"has broker_transport.connection.attempt_budget = "
            f"{connection_policy.attempt_budget}, and 0 means retry for ever.\n"
            f"Set a finite attempt_budget (the shipped Kraken entry uses 3), so that an outage "
            f"ends a read instead of holding the session's start or its end."
        )
    executor = build_live_executor(
        broker_config=broker_config,
        balances=balances,
        account_currency=account.account_currency,
        logger=logger,
        spot_mode=account.spot_mode,
        poll_interval_ms=broker_entry.broker_transport.poll_interval_ms,
        connection_policy=connection_policy,
        socket_timeout_s=broker_entry.broker_transport.request_timeout_s,
        # #473 — four characters of the run id's random half. The SESSION owns it, derived here
        # once and never re-derived downstream: a key that changed mid-session would leave the
        # orders sent under the old one looking like a stranger's.
        session_key=session_key_from_run_id(run_id),
        # #487 — the fill timeout and the resolution window are one decision read together,
        # which is why both now come from the same config block instead of one of them
        # being a runtime default no file could reach.
        timeout_config=TimeoutConfig(
            order_timeout_seconds=config.execution.order_timeout_seconds),
        resolution_config=config.execution.unresolved_resolution,
        venue_read_settle_seconds=config.execution.venue_read_settle_seconds,
        shutdown_config=config.shutdown,
        # The history caps are the app's, not the profile's — the simulation reads the same
        # block, and a live session that silently kept its constructor defaults would cap
        # at a number no file states.
        order_history_max=AppConfigManager().get_order_history_max(),
        trade_history_max=AppConfigManager().get_trade_history_max(),
        # #653 — the reference mode a verification run compares the lazy marking against
        portfolio_cache=config.execution.verification.portfolio_cache,
    )
    # The session log's event-time column pulls from the canonical clock. Attachable only
    # HERE: the logger goes INTO build_live_executor above, so it necessarily exists first.
    logger.attach_clock(executor.get_current_time_if_set)
    logger.info(
        f'💱 LiveTradeExecutor created: balances={balances}'
    )
    return executor, connection_policy


def _build_workers(
    config: AutoTraderConfig,
    logger: ScenarioLogger,
    package: Optional[ProcessDataPackage],
    trading_context: TradingContext,
) -> Tuple[List, SignalSourceResolution, Optional[SignalLiveBoot]]:
    """
    Phases 6 and 6b — the workers, and the source their signal snapshots come from.

    Args:
        config: AutoTrader configuration
        logger: ScenarioLogger instance
        package: Prepared scenario data package (mock) or None (live)
        trading_context: The trading context from phase 5

    Returns:
        The workers, the resolved signal source, and the live boot state when the source is
        LIVE (None otherwise)
    """
    worker_factory = WorkerFactory(logger=logger)
    workers_dict = worker_factory.create_workers_from_config(
        strategy_config=config.strategy_config,
        trading_context=trading_context
    )
    workers = list(workers_dict.values())
    logger.debug(f'✅ Created {len(workers)} workers')

    # A SIGNAL worker resolves against exactly one collaborator and never learns where its
    # snapshots came from. Two ways to give it one:
    #   mounted  — the mock's prepared series, injected exactly as the sim subprocess does;
    #   live     — an EMPTY provider that the signal transport fills as envelopes arrive.
    # The empty case is not a degenerate mount: a live-adapter session legitimately starts knowing
    # nothing, and its first decision waits for the first arrival (the worker reports BLIND
    # until then, which the staleness contract already handles).
    # The mode is resolved ONCE here and carried on the orchestrator, because every later
    # site that acts on it (the transport setup, the inbox drain) used to derive it again
    # and disagreed with this one.
    signal_source = SignalSourceResolver.resolve(
        workers=workers,
        package=package,
        sentiment_config=SentimentConfigManager().get_config())

    live_boot = None
    if signal_source.mode is SignalSourceMode.MOUNTED:
        inject_signal_providers(workers, package, logger)
    elif signal_source.mode is SignalSourceMode.LIVE:
        live_boot = prepare_live_signal_boot(config, signal_source, logger)
        # ONE provider per source, shared by every worker reading it. Not one each: the
        # arrival merge extends one provider per signal kind, so per-worker providers would
        # leave every worker after the first permanently blind.
        provider = SignalDataProvider(live_boot.mount.series)
        for worker in [w for w in workers if isinstance(w, AbstractSignalWorker)]:
            worker.set_signal_provider(provider)
    logger.info(f'📡 {signal_source.reason}')
    return workers, signal_source, live_boot


def _build_decision_layer(
    config: AutoTraderConfig,
    logger: ScenarioLogger,
    decision_logic_factory: DecisionLogicFactory,
    trading_context: TradingContext,
    workers: List,
    signal_source: SignalSourceResolution,
    live_boot: Optional[SignalLiveBoot],
    executor: LiveTradeExecutor,
    required_order_types: List[OrderType],
) -> Tuple[AbstractDecisionLogic, WorkerOrchestrator]:
    """
    Phases 7 and 8 — the strategy, the orchestrator that runs its workers, and the API it
    places orders through.

    Args:
        config: AutoTrader configuration
        logger: ScenarioLogger instance
        decision_logic_factory: The factory from phase 2
        trading_context: The trading context from phase 5
        workers: The workers from phase 6
        signal_source: The resolved signal source from phase 6b
        live_boot: The live boot state from phase 6b, or None
        executor: The executor from phase 4
        required_order_types: What the logic declared in phase 2

    Returns:
        The decision logic and the orchestrator, both wired
    """
    decision_logic = decision_logic_factory.create_logic(
        logic_type=config.strategy_config.get('decision_logic_type', ''),
        logic_config=config.strategy_config.get('decision_logic_config', {}),
        logger=logger,
        trading_context=trading_context
    )
    logger.debug(
        f"✅ Created decision logic: "
        f"{config.strategy_config.get('decision_logic_type', '')}"
    )

    # Provenance for this session log (#118 Stage 0) — logged where the logic is built, the
    # same place the sim does it (process_startup_preparation). The market-fit VERDICT stays
    # in AutotraderMain: it is a finding, not a log line, and it needs the session's
    # validation channel.
    surface_decision_logic_version(decision_logic, logger)

    worker_orchestrator = WorkerOrchestrator(
        decision_logic=decision_logic,
        strategy_config=config.strategy_config,
        workers=workers,
        parallel_workers=config.execution.parallel_workers,
        worker_decision_tracking=config.execution.performance_tracking.worker_decision_tracking,
        signal_source=signal_source,
        signal_boot=live_boot,
    )
    worker_orchestrator.initialize()
    logger.debug(f'✅ Orchestrator initialized: {len(workers)} workers')

    trading_api = DecisionTradingApi(
        executor=executor,
        required_order_types=required_order_types,
        order_guard_config=config.order_guard,
        required_order_features=type(decision_logic).get_required_order_features(
            config.strategy_config.get('decision_logic_config', {})),
        logic_name=config.strategy_config.get('decision_logic_type', ''),
    )
    decision_logic.set_trading_api(trading_api)
    logger.debug('✅ DecisionTradingApi injected')
    return decision_logic, worker_orchestrator


def _run_warmup(
    config: AutoTraderConfig,
    logger: ScenarioLogger,
    workers: List,
    bar_controller: BarRenderingController,
    connection_policy: ConnectionPolicy,
    decision_logic: AbstractDecisionLogic,
    balances: Dict[str, float],
    account: AutotraderAccountModel,
    package: Optional[ProcessDataPackage],
    run_writer: Optional[RunEntryWriter] = None,
) -> DisplayLabelCache:
    """
    Phase 9 — fill the workers' history, build the display labels, and refuse a session that
    could fund no order at all.

    Args:
        config: AutoTrader configuration
        logger: ScenarioLogger instance
        workers: The workers from phase 6
        bar_controller: The bar controller from phase 8
        connection_policy: The connection policy from phase 4
        decision_logic: The decision logic from phase 7
        balances: The balances from phase 1
        account: The account model from phase 3
        package: A mock session's prepared data, whose warmup bars fill the history; None
            for a live-adapter session, which fetches them from the venue
        run_writer: The session's writer, which records the warmup history it started from;
            None records nothing

    Returns:
        The pre-resolved display labels
    """
    warmup_preparator = AutotraderWarmupPreparator(logger=logger)
    warmup_preparator.prepare_and_inject(
        config=config,
        workers=workers,
        bar_controller=bar_controller,
        connection_policy=connection_policy,
        package=package,
        run_writer=run_writer,
    )
    display_label_cache = warmup_preparator.build_display_label_cache(
        decision_logic=decision_logic,
        workers=workers,
        data_sentiment_type=config.get_data_sentiment_type(),
    )

    # #489 — a bot that can fund no order at all has nothing to do, and the boot is where
    # it should say so rather than the first signal. Placed HERE because the check needs a
    # price and this is the first point one exists: no tick has arrived yet and the adapter
    # contract carries no price read. When warmup produced none the buy side stays unjudged,
    # and that is SAID rather than swallowed — a check that silently does not run reads
    # exactly like one that ran and passed.
    reference_price = _newest_bar_close(bar_controller, config.symbol)
    sufficiency_error = check_account_sufficiency(
        balances, account.symbol_spec, reference_price)
    if sufficiency_error:
        raise ValueError(sufficiency_error)
    if reference_price is None:
        logger.warning(describe_missing_reference_price(config.symbol))
    return display_label_cache
