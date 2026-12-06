"""
FiniexTestingIDE - Shared Data Preparator (UTC-FIXED)
Loads and prepares data for all scenarios (SERIAL, Main Process)

PHASE 1: Data Preparation (Serial, Main Process)

UTC-FIX:
- All timestamp comparisons are UTC-aware
- Converts parquet timestamps to UTC-aware before filtering
- Prevents timezone comparison errors
"""

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

from python.configuration.market_config_manager import MarketConfigManager
from python.data_management.index.bars_index_manager import BarsIndexManager
from python.data_management.index.index_entry_times import entry_time_bounds
from python.data_management.index.signal_index_manager import SignalIndexManager
from python.data_management.index.tick_index_manager import TickIndexManager
from python.framework.data_preparation.modelled_quote import (
    day_digest,
    median_spread_bps,
    modelled_quote,
    modelled_runs,
    usable_days,
)
from python.framework.data_preparation.tick_parquet_reader import read_tick_parquet
from python.framework.data_preparation.tick_price_check import refuse_unusable_price
from python.framework.discoveries.spread_estimate.spread_estimate_cache import (
    SpreadEstimateCache,
)
from python.framework.discoveries.spread_estimate.spread_estimator import ESTIMATOR_VERSION
from python.framework.exceptions.data_quality_errors import (
    TickPriceUnusableError,
    TradedPriceMissingException,
)
from python.framework.exceptions.signal_data_errors import SignalDataUnavailableError
from python.framework.logging.scenario_logger import ScenarioLogger
from python.framework.signal_data.signal_jsonl_loader import load_signal_series
from python.framework.signal_data.signal_parquet_reader import load_signal_series_from_parquet
from python.framework.stress_test.stale_data_slicer import StaleDataSlicer
from python.framework.types.config_types.data_origin_config_types import OriginClass
from python.framework.types.config_types.market_config_types import PriceFormation
from python.framework.types.data_deficiency_types import DataDeficiency
from python.framework.types.process_data_types import (
    BarRequirement,
    ClippingStats,
    DataLoadTimings,
    ProcessDataPackage,
    RequirementsMap,
    TickRequirement,
)
from python.framework.types.scenario_types.scenario_set_types import SingleScenario
from python.framework.types.signal_data_types import SignalSeries
from python.framework.types.spread_estimate_types import ModelledSpreadSummary
from python.framework.types.trading_env_types.stress_test_types import (
    StressTestConfig,
    StressTestStaleDataConfig,
)
from python.framework.types.validation_types import (
    Severity,
    ValidationDomain,
    ValidationFinding,
    ValidationResult,
)
from python.framework.utils.bar_period import last_complete_frame
from python.framework.utils.process_serialization_utils import (
    serialize_ticks_for_transport,
    time_range_from_transport_ticks,
)
from python.framework.utils.time_utils import ensure_utc_aware

# The temporary column that marks a row from a file without a quote — never transported
_WITHOUT_QUOTE = '_without_quote'


class SharedDataPreparator:
    """
    Prepares shared data for all scenarios.

    WORKFLOW:
    1. Load tick/bar indices (via managers)
    2. Process RequirementsMap
    3. Load data from parquet files
    4. Filter and package data
    5. Return ProcessDataPackage

    COW OPTIMIZATION:
    - All data stored as tuples (immutable)
    - Subprocesses share memory (0 copy!)
    - Only writes trigger memory copy

    UTC-FIX:
    - All timestamp comparisons are UTC-aware
    - Prevents pandas datetime comparison errors
    """

    def __init__(self, logger: ScenarioLogger):
        """
        Initialize data preparator with index managers.
        """
        self._logger = logger

        # Cache for pre-converted file timestamps: (broker_type, symbol) →
        # List[Tuple[Timestamp, Timestamp, entry]] (start, end, the index entry itself)
        # Avoids repeated pd.to_datetime calls in _collect_overlapping_files
        # (O(n_scenarios×n_files) → O(n_files)). The entry is held by REFERENCE — it is the
        # same dict the index already keeps resident, so this costs pointers, not rows.
        self._file_ts_cache: Dict[Tuple[str, str],
                                  List[Tuple[Any, Any, Dict[str, Any]]]] = {}

        # Use existing index managers
        self._logger.debug('📚 Initializing index managers...')

        # Tick index manager
        self.tick_index_manager = TickIndexManager(self._logger)
        self.tick_index_manager.build_index()  # Auto-loads or rebuilds

        # Bar index manager
        self.bar_index_manager = BarsIndexManager(self._logger)
        self.bar_index_manager.build_index()  # Auto-loads or rebuilds

        # Signal index manager (#429) — empty when no signals imported
        self.signal_index_manager = SignalIndexManager(self._logger)
        self.signal_index_manager.build_index()  # Auto-loads or rebuilds

        self._logger.info(
            f'✅ Indices loaded: '
            f'{len(self.tick_index_manager.list_symbols())} tick symbols, '
            f'{len(self.bar_index_manager.list_symbols())} bar symbols, '
            f'{len(self.signal_index_manager.list_sentiment_types())} signal sources'
        )

    def prepare_scenario_packages(
        self,
        requirements_map: RequirementsMap,
        scenarios: List[SingleScenario],
        broker_configs: Any
    ) -> Tuple[Dict[int, ProcessDataPackage], Dict[int, ClippingStats], DataLoadTimings]:
        """
        Prepare scenario-specific data packages (OPTIMIZATION).

        Instead of one global package (61 MB), creates individual packages
        per scenario (3-5 MB each). Reduces ProcessPool pickle overhead by 5x.

        Workflow:
        1. Load ALL data once (memory-efficient, no duplication)
        2. Filter data per scenario (symbol + time range)
        3. Apply tick processing budget (clipping simulation)
        4. Package with string interning (symbol deduplication)

        Args:
            requirements_map: Aggregated requirements from all scenarios
            scenarios: List of scenarios to prepare packages for
            broker_configs: Pre-loaded broker configurations

        Returns:
            Tuple of:
            - Dict mapping scenario_index → ProcessDataPackage
            - Dict mapping scenario_index → ClippingStats (empty if budget disabled)
            - DataLoadTimings with per-sub-phase durations
            Invalid scenarios are skipped (no entry in dicts)
        """
        self._logger.info(
            '📦 Phase 1: Preparing scenario-specific data packages...')

        # === STEP 1: Load ALL data once (existing methods) ===
        _t_ticks = time.time()
        all_ticks_dict, all_tick_counts, all_tick_ranges = self.prepare_ticks(
            requirements_map.tick_requirements
        )
        ticks_s = time.time() - _t_ticks

        _t_bars = time.time()
        # Bars load for every scenario, those whose ticks were refused above included: step 2
        # drops them by name, so no result depends on it; the load is spent only in a run that
        # refused a file
        all_bars_dict, all_bar_counts, warmup_references = self.prepare_bars(
            requirements_map.bar_requirements,
            first_tick_times={
                scenario_name: time_range[0]
                for scenario_name, time_range in all_tick_ranges.items()},
        )
        bars_s = time.time() - _t_bars

        # === STEP 2: Create scenario-specific packages ===
        _t_packaging = time.time()
        scenario_packages = {}
        clipping_stats_map = {}

        for idx, scenario in enumerate(scenarios):
            scenario_index = scenario.scenario_index
            # Ticks no bar or price may be built on: refused as a data error, the other
            # scenarios run on
            tick_failure = self.get_tick_data_failure(scenario.name)
            if tick_failure is not None:
                self._logger.error(f'❌ {scenario.name}: {tick_failure}')
                scenario.validation_result.append(ValidationResult(
                    scenario.name, [ValidationFinding(
                        severity=Severity.ERROR, check='tick_data_unusable',
                        domain=ValidationDomain.DATA,
                        message=tick_failure, scope=scenario.name)]))
                continue
            # Ticks without a quote that were to be modelled but could not be: refused as a data
            # error (§33) rather than run silently without a spread
            spread_failure = self.get_modelled_spread_failure(scenario.name)
            if spread_failure is not None:
                self._logger.error(f'❌ {scenario.name}: {spread_failure}')
                scenario.validation_result.append(ValidationResult(
                    scenario.name, [ValidationFinding(
                        severity=Severity.ERROR, check='modelled_spread_unavailable',
                        domain=ValidationDomain.DATA,
                        message=spread_failure, scope=scenario.name)]))
                continue
            # Filter ticks for this scenario
            scenario_ticks = self._filter_ticks_for_scenario(
                scenario, all_ticks_dict, all_tick_counts, all_tick_ranges
            )
            if (scenario_ticks is None):
                continue

            # Apply tick processing budget (clipping simulation)
            budget_ms = scenario.execution_config.get(
                'tick_processing_budget_ms', 0.0
            ) if scenario.execution_config else 0.0

            if budget_ms > 0:
                scenario_ticks, clipping = self._apply_tick_budget(
                    scenario_ticks, scenario.symbol, budget_ms
                )
                clipping_stats_map[scenario_index] = clipping
                if clipping.ticks_clipped > 0:
                    self._logger.info(
                        f'✂️  Budget {budget_ms}ms → {scenario.name}: '
                        f'{clipping.ticks_clipped:,}/{clipping.ticks_total:,} '
                        f'clipped ({clipping.clipping_rate_pct:.1f}%)'
                    )

            # Filter bars for this scenario
            scenario_bars = self._filter_bars_for_scenario(
                scenario, all_bars_dict, all_bar_counts
            )

            # #436 stale_data_stress: every event must reference a data source
            # the scenario binds (§33 — a config error excludes ONLY this
            # scenario); signal-source windows are carved at load time below.
            stale_error, stale_cfg = self._resolve_stale_stress(scenario)
            if stale_error:
                self._logger.error(f'❌ {scenario.name}: {stale_error}')
                scenario.validation_result.append(ValidationResult(
                    scenario.name, [ValidationFinding(
                        severity=Severity.ERROR, check='stale_data_stress_source',
                        domain=ValidationDomain.DATA,
                        message=stale_error, scope=scenario.name)]))
                continue

            # Load SIGNAL data (#429). A config/data problem (source not imported, or the
            # scenario range entirely outside the signal coverage) excludes ONLY this
            # scenario (§33) — never crashes the batch. A partial overlap is fine.
            try:
                signal_series, signal_entries = self._load_signals_for_scenario(
                    scenario, requirements_map, stale_cfg)
            except SignalDataUnavailableError as e:
                self._logger.error(f'❌ {scenario.name}: {e}')
                scenario.validation_result.append(ValidationResult(
                    scenario.name, [ValidationFinding(
                        severity=Severity.ERROR, check='signal_data_load',
                        domain=ValidationDomain.DATA,
                        message=str(e), scope=scenario.name)]))
                continue

            # Create scenario-specific package
            scenario.modelled_spread = self.get_modelled_spread(scenario.name)
            scenario_packages[scenario_index] = ProcessDataPackage(
                ticks=scenario_ticks['ticks'],
                bars=scenario_bars['bars'],
                broker_configs=broker_configs,
                tick_counts=scenario_ticks['counts'],
                tick_ranges=scenario_ticks['ranges'],
                bar_counts=scenario_bars['counts'],
                warmup_reference_time=warmup_references.get(scenario.name),
                signal_series=signal_series,
                modelled_quote_runs=(scenario.modelled_spread.quote_runs
                                     if scenario.modelled_spread else ()),
            )

            # What this scenario actually read, taken from the index entries of the files its
            # loaded range overlaps — one scan, three answers, so the overlap rule exists once.
            tick_range = scenario_ticks['ranges'].get(scenario.symbol)
            overlapping = self._collect_overlapping_files(
                scenario.data_broker_type, scenario.symbol, tick_range
            )
            scenario.data_format_versions = [
                entry.get('data_format_version', 'unknown') for entry in overlapping]
            # Tick files only, like the format version: the rule says how a TICK file's times
            # were converted, and a signal file has none to state
            scenario.server_clock_rules = [
                entry.get('server_clock_rule') for entry in overlapping]
            # Ticks AND signals in one list, because the question the gate asks is about
            # everything this scenario read, not about one archive. A run that consumed
            # development SIGNAL data is exactly as incomparable as one that consumed
            # development ticks, and a per-archive answer would let one of the two through.
            inputs = overlapping + signal_entries
            scenario.origin_classes = [
                entry.get('origin_class', 'unknown') for entry in inputs]
            scenario.origin_evidence_grades = [
                entry.get('origin_evidence', 'unknown') for entry in inputs]
            # What each of those files LACKS (#561), in the same order: the tick files as the
            # index measured them, the signal files from their producer's own data_origin
            signals_synthetic = any(
                snapshot.data_origin == 'synthetic'
                for series in signal_series.values() for snapshot in series.snapshots)
            scenario.data_deficiencies = (
                [list(entry.get('deficiencies', [])) for entry in overlapping]
                + [[DataDeficiency.SYNTHETIC] if signals_synthetic else []
                   for _ in signal_entries])
            # The price basis comes from the BAR index, because the bar files are the only
            # place it is stamped — a tick parquet carries no basis at all. So a scenario
            # that mounted no bar file records NOTHING here rather than the broker's
            # declaration: borrowing config is exactly what the stamp exists to prevent, and
            # during a re-render config describes what a render WOULD produce while half the
            # archive still holds the previous answer (§31c).
            scenario.price_bases = [
                self.bar_index_manager.get_price_basis(
                    scenario.data_broker_type, scenario.symbol, timeframe)
                for timeframe in scenario_bars['bars']
            ]
            scenario.external_warmup_timeframes = [
                timeframe for timeframe, bars in scenario_bars['bars'].items()
                if self._warmup_reaches_external(
                    scenario.data_broker_type, scenario.symbol, timeframe, bars)
            ]

            # Log package size
            tick_count = sum(scenario_ticks['counts'].values())
            bar_count = sum(scenario_bars['counts'].values())
            self._logger.debug(
                f'✅ Package {idx} ({scenario.name}): '
                f'{tick_count:,} ticks, {bar_count} bars'
            )

        packaging_s = time.time() - _t_packaging

        self._logger.info(
            f'✅ Created {len(scenario_packages)} scenario-specific packages'
        )

        return scenario_packages, clipping_stats_map, DataLoadTimings(
            ticks_s=ticks_s,
            bars_s=bars_s,
            packaging_s=packaging_s
        )

    def _resolve_stale_stress(
        self,
        scenario: SingleScenario,
    ) -> Tuple[Optional[str], Optional[StressTestStaleDataConfig]]:
        """
        Parse + source-validate a scenario's stale_data_stress config (#436).

        Every event blocks a DATA SOURCE the scenario binds — its stale_data_source
        must match the scenario's data_broker_type or data_sentiment_type.

        Args:
            scenario: The scenario to validate

        Returns:
            (error_message, stale_cfg) — error set on a config problem (§33),
            stale_cfg set when enabled events exist, both None otherwise
        """
        try:
            cfg = StressTestConfig.from_dict(scenario.stress_test_config)
        except ValueError as e:
            return str(e), None
        stale_cfg = cfg.stale_data_stress
        if stale_cfg is None or not stale_cfg.enabled:
            return None, None
        bound = {scenario.data_broker_type}
        if scenario.data_sentiment_type:
            bound.add(scenario.data_sentiment_type)
        unknown = [
            s for s in stale_cfg.get_referenced_sources() if s not in bound]
        if unknown:
            return (
                f"stale_data_stress: unknown data source(s) "
                f"{', '.join(repr(s) for s in unknown)} — this scenario binds: "
                f"{', '.join(sorted(bound))}"
            ), None
        return None, stale_cfg

    def _load_signals_for_scenario(
        self,
        scenario: SingleScenario,
        requirements_map: RequirementsMap,
        stale_cfg: Optional[StressTestStaleDataConfig] = None,
    ) -> Tuple[Dict[str, SignalSeries], List[Dict[str, Any]]]:
        """
        Load the SIGNAL worker archives for one scenario (#141).

        For each of the scenario's SignalRequirements, loads + validates +
        time-orders the archive for the scenario range into a SignalSeries, keyed
        by source. The SignalDataProvider is built + injected subprocess-side.
        Planned stale windows (#436) are carved out of the refined series here —
        source-level, so every consumer of the source sees the same gap.

        Args:
            scenario: The scenario to load signal data for
            requirements_map: Aggregated requirements (carries the SignalRequirements)
            stale_cfg: Validated stale_data_stress config (None = no stress)

        Returns:
            The series per source, and the index entries they were read from — the
            second is what carries their resolved provenance to the scenario gate
        """
        series_by_kind: Dict[str, SignalSeries] = {}
        # Only the indexed path contributes entries. A `data_path` override reads a raw
        # JSONL that no index describes, so it has no resolved provenance to report —
        # and that is the honest answer for a developer override, not a gap to fill in.
        origin_entries: List[Dict[str, Any]] = []
        for req in requirements_map.signal_requirements:
            if req.scenario_name != scenario.name:
                continue

            # Primary path (#429): resolve the first-class data_sentiment_type via the
            # signal index → projected parquet read. data_path is an explicit dev override.
            if req.data_sentiment_type:
                # No end_date → include everything from start onward; the reader trims.
                lookup_end = ensure_utc_aware(req.end_time) if req.end_time else \
                    datetime(2100, 1, 1, tzinfo=timezone.utc)
                # The index may return one file MORE than the window overlaps: the
                # carrier of the last snapshot at/before start_time (#447). A SIGNAL
                # worker resolves nearest(tick), so the first tick needs a snapshot
                # that already exists — with daily buckets that snapshot lives in the
                # previous file whenever the window opens on a day boundary. The
                # reader's `start` trim then keeps exactly that one and drops the rest.
                files = self.signal_index_manager.get_relevant_files(
                    req.data_sentiment_type, req.symbol,
                    ensure_utc_aware(req.start_time), lookup_end)
                if not files:
                    raise SignalDataUnavailableError(
                        f"SIGNAL source '{req.data_sentiment_type}' has no imported data "
                        f"for symbol '{req.symbol}' in scenario '{scenario.name}' "
                        f"(range {req.start_time} → {req.end_time}). Run the signal import "
                        f"or check the scenario's 'data_sentiment_type'."
                    )
                origin_entries.extend(self.signal_index_manager.get_relevant_entries(
                    req.data_sentiment_type, req.symbol,
                    ensure_utc_aware(req.start_time), lookup_end))
                series = load_signal_series_from_parquet(
                    files, signal_kind=req.signal_kind, symbol=req.symbol,
                    start=req.start_time, end=req.end_time)
            elif req.data_path:
                # Explicit dev override — read the raw JSONL directly (v0).
                path = Path(req.data_path)
                if not path.is_absolute():
                    path = Path.cwd() / path
                series = load_signal_series(
                    path, signal_kind=req.signal_kind,
                    start=req.start_time, end=req.end_time)
            else:
                raise SignalDataUnavailableError(
                    f"SIGNAL kind '{req.signal_kind}' for scenario '{scenario.name}' has "
                    f"neither a 'data_sentiment_type' nor a 'data_path' override configured."
                )

            # #436 stale_data_stress: carve the planned windows out of the
            # refined series (the data-plane cut the #434 chain then reacts to).
            if stale_cfg is not None and req.data_sentiment_type:
                windows = stale_cfg.get_windows_for_source(
                    req.data_sentiment_type)
                if windows:
                    before = len(series.snapshots)
                    series = StaleDataSlicer.carve_signal_series(
                        series, windows)
                    self._logger.info(
                        f"🧪 [STRESS] {len(windows)} stale window(s) carved out "
                        f"of signal source '{req.data_sentiment_type}' for "
                        f"{scenario.name} "
                        f"({before} → {len(series.snapshots)} snapshots)")

            series_by_kind[req.signal_kind] = series
            self._logger.debug(
                f"📡 Loaded signal '{req.signal_kind}' for {scenario.name}: "
                f"{len(series.snapshots)} snapshots"
            )
        return series_by_kind, origin_entries

    def _collect_overlapping_files(
        self,
        broker_type: str,
        symbol: str,
        tick_range: Optional[Tuple[datetime, datetime]] = None
    ) -> List[Dict[str, Any]]:
        """
        Collect the index entries of the Parquet files overlapping the loaded time range.

        It returns the ENTRIES rather than one field of them, because several questions are
        asked of the same overlap — which format versions were read, and which data origins.
        A second method would have to repeat the overlap rule, and two copies of a rule are
        how they come to disagree.

        Args:
            broker_type: Broker type identifier
            symbol: Trading symbol
            tick_range: (first_tick, last_tick) of actually loaded data, None = all files

        Returns:
            Index entries of the matching Parquet files
        """
        if broker_type not in self.tick_index_manager.index:
            return []
        if symbol not in self.tick_index_manager.index[broker_type]:
            return []

        files = self.tick_index_manager.index[broker_type][symbol]

        if tick_range is None:
            return list(files)

        # Pre-convert file timestamps once per (broker_type, symbol).
        # pd.to_datetime on a single string is ~150-200µs — calling it N_scenarios × N_files
        # times blows up to 10-20s for large symbol sets. Cache eliminates all repeated calls,
        # and the one conversion left runs over the whole list at once.
        cache_key = (broker_type, symbol)
        if cache_key not in self._file_ts_cache:
            starts, ends = entry_time_bounds(files)
            self._file_ts_cache[cache_key] = list(zip(starts, ends, files))
        file_ranges = self._file_ts_cache[cache_key]

        # File overlaps if it starts before range ends AND ends after range starts
        range_start, range_end = tick_range
        return [
            entry
            for file_start, file_end, entry in file_ranges
            if file_start <= range_end and file_end >= range_start
        ]

    def _filter_ticks_for_scenario(
        self,
        scenario: SingleScenario,
        all_ticks_dict: Dict[str, Tuple[Any, ...]],
        all_tick_counts: Dict[str, int],
        all_tick_ranges: Dict[str, Tuple[datetime, datetime]]
    ) -> Dict[str, Any]:
        """
        Filter tick data for one scenario.

        OPTIMIZATION: String interning for symbol (all ticks share same reference).

        Args:
            scenario: Scenario to filter for
            all_ticks_dict: All loaded ticks (keyed by scenario_name)
            all_tick_counts: Tick counts per scenario_name
            all_tick_ranges: Time ranges per scenario_name

        Returns:
            Dict with filtered 'ticks', 'counts', 'ranges'
            Structure matches ProcessDataPackage expectations
        """
        scenario_name = scenario.name

        # Get ticks for this scenario (already loaded by scenario_name)
        if scenario_name not in all_ticks_dict:
            error_message = f"No tick data found for scenario '{scenario_name}' " + \
                f'(available: {list(all_ticks_dict.keys())})'
            validation_error = ValidationResult(scenario.name, [ValidationFinding(
                severity=Severity.ERROR, check='tick_data_missing',
                domain=ValidationDomain.DATA,
                message=error_message, scope=scenario.name)])
            scenario.validation_result.append(validation_error)
            return None

        ticks_tuple = all_ticks_dict[scenario_name]

        # Return as dict with single key (scenario symbol)
        # Structure: Dict[str, Tuple] matches ProcessDataPackage.ticks
        # NOTE: symbol is NOT included in TickTransportColumn — deserialization
        # takes symbol from scenario_symbol (scenario config), not from dicts.
        return {
            'ticks': {scenario.symbol: ticks_tuple},
            'counts': {scenario.symbol: all_tick_counts[scenario_name]},
            'ranges': {scenario.symbol: all_tick_ranges[scenario_name]}
        }

    def _apply_tick_budget(
        self,
        scenario_ticks: Dict[str, Any],
        symbol: str,
        budget_ms: float
    ) -> Tuple[Dict[str, Any], ClippingStats]:
        """
        Apply tick processing budget flagging (deterministic clipping simulation).

        Virtual clock advances by budget_ms after each processed tick.
        Ticks arriving before the virtual clock expires are flagged as clipped.
        All ticks are kept — the flag controls whether the algo path processes them.
        The broker path (trade_simulator) always sees every tick.

        Args:
            scenario_ticks: Filtered tick data dict from _filter_ticks_for_scenario
            symbol: Scenario symbol
            budget_ms: Processing budget in milliseconds

        Returns:
            Tuple of (flagged scenario_ticks dict, ClippingStats)
        """
        ticks_tuple = scenario_ticks['ticks'].get(symbol, ())
        ticks_total = len(ticks_tuple)

        if ticks_total == 0:
            return scenario_ticks, ClippingStats(budget_ms=budget_ms)

        # Virtual clock flagging — all ticks kept, clipped ones flagged. The budget is timed on
        # arrival; a tick whose file recorded no usable arrival time — none at all, or one data
        # preparation cleared as reconstructed or offset (#460) — is timed on its event time, the
        # axis the backtest orders it by
        virtual_clock = 0.0
        flagged_ticks = []
        ticks_kept = 0
        timed_on_event = 0

        for tick in ticks_tuple:
            tick_copy = dict(tick)
            arrival_msc = tick_copy.get('collected_msc', 0)
            if not arrival_msc:
                arrival_msc = tick_copy['time_msc']
                timed_on_event += 1
            if arrival_msc >= virtual_clock:
                tick_copy['is_clipped'] = False
                virtual_clock = arrival_msc + budget_ms
                ticks_kept += 1
            else:
                tick_copy['is_clipped'] = True
            flagged_ticks.append(tick_copy)

        ticks_clipped = ticks_total - ticks_kept
        clipping_rate = (ticks_clipped / ticks_total *
                         100) if ticks_total > 0 else 0.0
        if timed_on_event:
            self._logger.info(
                f'⏱️  Budget for {symbol}: {timed_on_event:,} of {ticks_total:,} ticks timed on '
                f'their event time — their files record no usable arrival time'
            )

        # Return all ticks with is_clipped flags — counts reflect full dataset
        flagged_result = {
            'ticks': {symbol: tuple(flagged_ticks)},
            'counts': {symbol: ticks_total},
            'ranges': scenario_ticks['ranges']
        }

        return flagged_result, ClippingStats(
            ticks_total=ticks_total,
            ticks_kept=ticks_kept,
            ticks_clipped=ticks_clipped,
            clipping_rate_pct=round(clipping_rate, 2),
            budget_ms=budget_ms
        )

    def _filter_bars_for_scenario(
        self,
        scenario: SingleScenario,
        all_bars_dict: Dict[Tuple[str, str], Tuple[Any, ...]],
        all_bar_counts: Dict[Tuple[str, str], int]
    ) -> Dict[str, Any]:
        """
        Filter bar data for one scenario.

        OPTIMIZATION: String interning for symbol + timeframe.

        Args:
            scenario: Scenario to filter for
            all_bars_dict: All selected warmup bars, keyed by (scenario name, timeframe)
            all_bar_counts: Bar counts per key

        Returns:
            Dict with filtered 'bars', 'counts', both keyed by timeframe
            Structure matches ProcessDataPackage expectations
        """
        # === STRING INTERNING OPTIMIZATION ===
        symbol_intern = scenario.symbol

        # The selection was made for THIS scenario (its first tick, its requirement), so the
        # scenario name is the whole match — two scenarios sharing a symbol and a start no
        # longer share a key, and so no longer overwrite each other's warmup.
        scenario_bars = {}
        scenario_counts = {}

        for (scenario_name, timeframe), bars_tuple in all_bars_dict.items():
            if scenario_name != scenario.name:
                continue

            # Apply string interning to bar dicts
            bars_list = list(bars_tuple)
            for bar in bars_list:
                bar['symbol'] = symbol_intern
                bar['timeframe'] = timeframe

            scenario_bars[timeframe] = tuple(bars_list)
            scenario_counts[timeframe] = all_bar_counts[(scenario_name, timeframe)]

        return {
            'bars': scenario_bars,
            'counts': scenario_counts
        }

    def _warmup_reaches_external(self, broker_type: str, symbol: str, timeframe: str,
                                 bars: Tuple[Dict[str, Any], ...]) -> bool:
        """
        Whether a selected warmup history holds bars rendered from a venue's published history.

        Asked of the bar file's own stamp (#561): the classes of the ticks it was rendered from
        and the seam where our collection takes over. A bar opening before the seam is external;
        a file holding external history only has no seam, and every bar of it is.

        Args:
            broker_type: Broker the bars belong to
            symbol: Trading symbol
            timeframe: Timeframe key
            bars: The selected warmup bars

        Returns:
            True when at least one selected bar was rendered from external ticks
        """
        if not bars:
            return False
        classes = self.bar_index_manager.get_origin_classes(broker_type, symbol, timeframe)
        if OriginClass.EXTERNAL.value not in classes:
            return False
        seam = self.bar_index_manager.get_collected_from(broker_type, symbol, timeframe)
        if seam is None:
            return True
        return min(bar['timestamp'] for bar in bars) < seam

    def _assert_traded_price_present(
        self,
        broker_type: str,
        symbol: str,
        full_df: pd.DataFrame
    ) -> None:
        """
        Refuse a mount whose ticks lost the traded price a venue is supposed to print.

        The import already refuses such a FILE, so reaching here without one means this
        pipeline dropped the column between the archive and the mount — a column projection
        added for memory (#442) is the change that would do it. The failure is otherwise
        silent: `TickData.price` falls back to the book midpoint and every bar of the run is
        built on a different basis than the archive it came from.

        Once per symbol, never per tick. A quote-driven venue is not checked — it has no
        traded price by construction and writes zeros.

        Args:
            broker_type: Broker the ticks were loaded for
            symbol: Trading symbol, for the message
            full_df: The concatenated tick frame about to be transported

        Returns:
            None
        """
        formation = MarketConfigManager().get_price_formation(broker_type)
        if formation is not PriceFormation.ORDER_DRIVEN:
            return

        has_traded_price = (
            'last' in full_df.columns and bool((full_df['last'] > 0).any()))
        if has_traded_price:
            return

        raise TradedPriceMissingException(
            f'{broker_type}/{symbol}: the venue is declared order_driven, but none of the '
            f'{len(full_df):,} mounted ticks carries a traded price. Bars for this run would '
            f'be built from the book midpoint instead of from what traded, silently and on a '
            f'different basis than the archive. The import refuses such a file, so the column '
            f'was lost between the archive and here.'
        )

    def prepare_ticks(
        self,
        requirements: List[TickRequirement]
    ) -> Tuple[Dict[str, Tuple[Any, ...]], Dict[str, int], Dict[str, Tuple[datetime, datetime]]]:
        """
        Prepare tick data for all requirements.

        OPTIMIZATION: Groups requirements by (broker_type, symbol) and loads each
        symbol's Parquet data once into RAM, then filters per scenario. Replaces
        the previous per-scenario Parquet read (O(n_scenarios) → O(n_symbols) reads).

        NOTE (caching — two layers): This is a run-scoped in-memory load.
        #21 (FileCache) caches the raw Parquet read — replace the
        pd.concat([pd.read_parquet(f)...]) block in STEP 3 with cache lookups (get_or_load).
        #417/#418 (mount layer) reuse the whole prepared per-scenario package across runs
        that share the data identity (sweep / re-run), one level above the file cache.
        The grouping logic (STEP 1+2+4) stays unchanged.

        Args:
            requirements: List of tick requirements

        Returns:
            (ticks_data, tick_counts, tick_ranges)
            Failed scenarios are skipped (not included in dicts)
        """
        ticks_data = {}
        tick_counts = {}
        tick_ranges = {}
        # What each scenario's ticks without a quote were given in place of one (#602), and the
        # scenarios whose day estimates could not be had — read by prepare_scenario_packages
        self._modelled_spread_summaries: Dict[str, ModelledSpreadSummary] = {}
        self._modelled_spread_failures: Dict[str, str] = {}
        # The scenarios whose symbol's ticks could not be built on, and why
        self._tick_data_failures: Dict[str, str] = {}

        # === STEP 1: Group requirements by (broker_type, symbol) ===
        # All scenarios for the same symbol share one Parquet load.
        by_broker_symbol: Dict[Tuple[str, str], List[TickRequirement]] = {}
        for req in requirements:
            key = (req.broker_type, req.symbol)
            if key not in by_broker_symbol:
                by_broker_symbol[key] = []
            by_broker_symbol[key].append(req)

        # === STEP 2+3: Load each symbol once into RAM, filter per scenario ===
        for (broker_type, symbol), reqs in by_broker_symbol.items():
            self._logger.info(
                f'📥 Loading ticks for {broker_type}/{symbol} '
                f'({len(reqs)} scenario(s))...'
            )

            # Validate index entries before doing any IO
            if broker_type not in self.tick_index_manager.index:
                self._logger.error(
                    f"❌ Broker type '{broker_type}' not found in tick index"
                )
                continue
            if symbol not in self.tick_index_manager.index[broker_type]:
                self._logger.error(
                    f"❌ Symbol '{symbol}' not found in tick index for broker_type '{broker_type}'"
                )
                continue

            # Compute union time range across all requirements for this symbol.
            # This is the minimal range that covers every scenario — only relevant
            # Parquet files will be read (tick_index_manager.get_relevant_files).
            union_start = ensure_utc_aware(min(r.start_time for r in reqs))
            end_times = [r.end_time for r in reqs if r.end_time is not None]
            if end_times:
                # At least one timespan-mode requirement — use max end_time
                union_end = ensure_utc_aware(max(end_times))
            else:
                # All requirements are max_ticks mode (no end_time) — bounded by the index's
                # tick counts, not by the archive's last file (#485)
                union_end = self._max_ticks_end(broker_type, symbol, reqs)

            relevant_files = self.tick_index_manager.get_relevant_files(
                broker_type=broker_type,
                symbol=symbol,
                start_date=union_start,
                end_date=union_end
            )
            if not relevant_files:
                self._logger.error(
                    f'❌ No tick files found for {broker_type}/{symbol} '
                    f'in range {union_start} - {union_end}'
                )
                continue

            # Load and concat all relevant files into one in-memory DataFrame. A file without a
            # quote marks its rows, one byte each, so the sort below carries the mark along
            # (#602) — exact where a time range would have to guess at a shared second.
            no_quote_paths = self._no_quote_paths(broker_type, symbol)
            # A backtest orders ticks by when they arrived (#460) — only where the file recorded
            # that. A reconstructed arrival time, or one a drifting clock set off, is read as
            # none, so the tick falls back to its event time everywhere: the order, the due times
            # and the processing budget.
            untrusted_arrival_paths = self._untrusted_arrival_paths(broker_type, symbol)
            # A file whose prices no bar may be built from is a data error: it refuses every
            # scenario of the symbol, and the scenarios of the other symbols run on. A mount
            # without any traded price is not caught here: the import refuses such a file, so
            # it means this pipeline lost the column, and that fault ends the batch
            try:
                dfs = []
                for file_path in relevant_files:
                    df = read_tick_parquet(file_path)
                    refuse_unusable_price(file_path, df)
                    if 'timestamp' in df.columns:
                        df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True)
                    if 'collected_msc' in df.columns and str(Path(file_path)) in untrusted_arrival_paths:
                        df['collected_msc'] = 0
                    if no_quote_paths:
                        df[_WITHOUT_QUOTE] = str(Path(file_path)) in no_quote_paths
                    dfs.append(df)
                # Stable, fine-grained order: 'timestamp' is second-resolution with many
                # duplicates, so a non-stable sort on it alone scrambles the sub-second order
                # (time_msc / collected_msc) → negative inter-tick intervals + spurious clipping.
                # Break ties by the millisecond time_msc to keep the tick stream chronological.
                # see also #385
                full_df = pd.concat(dfs).sort_values(
                    ['timestamp', 'time_msc']).reset_index(drop=True)

                self._assert_traded_price_present(broker_type, symbol, full_df)
            except TickPriceUnusableError as error:
                self._logger.error(f'❌ {broker_type}/{symbol}: {error}')
                for req in reqs:
                    self._tick_data_failures[req.scenario_name] = str(error)
                continue

            self._logger.info(
                f'  ✅ {len(full_df):,} ticks in RAM from {len(relevant_files)} file(s) '
                f'({union_start} → {union_end})'
            )

            # The day estimates the ticks without a quote are priced from — once per symbol,
            # only where a scenario models them (#602)
            spread_days = None
            if (_WITHOUT_QUOTE in full_df.columns and full_df[_WITHOUT_QUOTE].any()
                    and any(req.modelled_spread_factor > 0.0 for req in reqs)):
                try:
                    spread_days = usable_days(SpreadEstimateCache(
                        logger=self._logger, tick_index=self.tick_index_manager
                    ).get_day_estimates(broker_type, symbol))
                except (OSError, ValueError, TickPriceUnusableError) as error:
                    # A tick with no usable price is a fault of the file, which a rebuild would
                    # only read again; any other failure is the estimate's own
                    remedy = ('import the file again from its source'
                              if isinstance(error, TickPriceUnusableError)
                              else f'rebuild it with `spread_estimate_cli.py build {broker_type} {symbol}`')
                    for req in reqs:
                        if req.modelled_spread_factor > 0.0:
                            self._modelled_spread_failures[req.scenario_name] = (
                                f'the spread of its ticks without a quote could not be '
                                f'estimated ({error}) — {remedy}, or set '
                                f'trade_simulator_config.modelled_spread_factor to 0')

            # === STEP 4: Filter per requirement using searchsorted (O(log n)) ===
            # Pre-extract timestamp Series once — searchsorted avoids O(n) boolean scan
            timestamps = full_df['timestamp']

            for req in reqs:
                if req.scenario_name in self._modelled_spread_failures:
                    continue
                req_start = ensure_utc_aware(req.start_time)
                start_idx = timestamps.searchsorted(req_start, side='left')

                if req.max_ticks is not None:
                    # Tick-limited mode: direct iloc slice — no boolean scan
                    filtered_df = full_df.iloc[start_idx:start_idx + req.max_ticks]
                else:
                    # Timespan mode: binary search for end boundary too
                    req_end = ensure_utc_aware(req.end_time)
                    end_idx = timestamps.searchsorted(req_end, side='right')
                    filtered_df = full_df.iloc[start_idx:end_idx]

                quote = None
                if _WITHOUT_QUOTE in filtered_df.columns:
                    quote = self._model_quote(req, filtered_df, spread_days)
                ticks = serialize_ticks_for_transport(filtered_df, quote)

                if not ticks:
                    self._logger.warning(
                        f"⚠️  Skipping scenario '{req.scenario_name}' - no ticks after filtering"
                    )
                    continue

                time_range = time_range_from_transport_ticks(ticks)

                # Store as tuple (immutable, CoW-friendly)
                ticks_data[req.scenario_name] = tuple(ticks)
                tick_counts[req.scenario_name] = len(ticks)
                tick_ranges[req.scenario_name] = time_range

                self._logger.debug(
                    f"  ✅ {len(ticks):,} ticks filtered for '{req.scenario_name}' "
                    f"({time_range[0]} → {time_range[1]})"
                )

        return ticks_data, tick_counts, tick_ranges

    def get_modelled_spread(self, scenario_name: str) -> Optional[ModelledSpreadSummary]:
        """
        What the last `prepare_ticks` gave a scenario's ticks without a quote.

        Args:
            scenario_name: The scenario

        Returns:
            The summary; None when the scenario read no file without a quote
        """
        return self._modelled_spread_summaries.get(scenario_name)

    def get_tick_data_failure(self, scenario_name: str) -> Optional[str]:
        """
        Why the last `prepare_ticks` refused the ticks of a scenario's symbol.

        Args:
            scenario_name: The scenario

        Returns:
            The reason, naming the file; None when its ticks were loaded
        """
        return self._tick_data_failures.get(scenario_name)

    def get_modelled_spread_failure(self, scenario_name: str) -> Optional[str]:
        """
        Why the last `prepare_ticks` could not model a scenario's ticks without a quote.

        Args:
            scenario_name: The scenario

        Returns:
            The reason, written for the operator; None when nothing failed
        """
        return self._modelled_spread_failures.get(scenario_name)

    def _no_quote_paths(self, broker_type: str, symbol: str) -> Set[str]:
        """
        The paths of the symbol's tick files that recorded no quote.

        Args:
            broker_type: Broker type identifier
            symbol: Trading symbol

        Returns:
            Their paths as strings; empty when every file recorded a quote
        """
        return {str(Path(entry['path']))
                for entry in self.tick_index_manager.get_symbol_entries(broker_type, symbol)
                if DataDeficiency.NO_QUOTE in entry.get('deficiencies', [])}

    def _untrusted_arrival_paths(self, broker_type: str, symbol: str) -> Set[str]:
        """
        The paths of the symbol's tick files whose arrival time does not say when a tick arrived.

        Args:
            broker_type: Broker type identifier
            symbol: Trading symbol

        Returns:
            Their paths as strings — every file with a deficiency that leaves its arrival
            untrusted (`DataDeficiency.leaves_arrival_untrusted`)
        """
        return {str(Path(entry['path']))
                for entry in self.tick_index_manager.get_symbol_entries(broker_type, symbol)
                if any(deficiency.leaves_arrival_untrusted()
                       for deficiency in entry.get('deficiencies', []))}

    def _model_quote(
        self,
        req: TickRequirement,
        ticks: pd.DataFrame,
        spread_days: Optional[Tuple[np.ndarray, np.ndarray]]
    ) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        """
        Give one scenario's ticks without a quote the quote their day estimate implies, and
        record what they were given.

        Args:
            req: The scenario's tick requirement, with its factor
            ticks: The scenario's ticks, carrying the without-quote mark
            spread_days: (usable day numbers, half spreads), None when not loaded

        Returns:
            (bid, ask) for every tick, or None when no tick's quote changed
        """
        without_quote = ticks[_WITHOUT_QUOTE].to_numpy(dtype=bool)
        if not without_quote.any():
            return None
        time_msc = ticks['time_msc'].to_numpy(dtype=np.int64)
        days, half_spread = spread_days if spread_days is not None else (
            np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64))
        bid, ask, modelled, used = modelled_quote(
            time_msc, ticks['price'].to_numpy(dtype=np.float64),
            ticks['bid'].to_numpy(dtype=np.float64), ticks['ask'].to_numpy(dtype=np.float64),
            without_quote, days, half_spread, req.modelled_spread_factor)
        any_modelled = bool(modelled.any())
        self._modelled_spread_summaries[req.scenario_name] = ModelledSpreadSummary(
            factor=req.modelled_spread_factor,
            estimator_version=ESTIMATOR_VERSION,
            ticks_without_quote=int(without_quote.sum()),
            ticks_modelled=int(modelled.sum()),
            median_spread_bps=(median_spread_bps(half_spread, used, modelled,
                                                 req.modelled_spread_factor)
                               if any_modelled else None),
            day_digest=day_digest(days, half_spread, used, modelled,
                                  req.modelled_spread_factor, ESTIMATOR_VERSION),
            quote_runs=modelled_runs(time_msc, modelled),
        )
        return (bid, ask) if any_modelled else None

    def _max_ticks_end(
        self,
        broker_type: str,
        symbol: str,
        reqs: List[TickRequirement],
    ) -> datetime:
        """
        Where reading can stop for requirements that ask for a number of ticks, not a span.

        Counted from the index, never read: walking the files in time order from each start,
        the bound is the latest end among the files it takes to reach that requirement's
        max_ticks. A file straddling the start may hold ticks before it, so its ticks are not
        counted — the bound errs towards reading more, never less. Every tick up to the bound
        lies in a file that starts no later than it, so the files read hold the same first
        max_ticks ticks as the whole archive does, ties included; a file left out starts after
        the bound. Without it every such requirement read every file up to the archive's end,
        and the archive grows with every import (measured 2026-10-12: 362 files and a 3.5 s
        sort per AutoTrader mock session, for 15,000 ticks used).

        Args:
            broker_type: Broker type identifier
            symbol: Trading symbol
            reqs: Requirements in max_ticks mode, all for this symbol

        Returns:
            The bound — the archive's end where it holds too few ticks after a start
        """
        files = sorted(self.tick_index_manager.index[broker_type][symbol],
                       key=lambda entry: entry['start_time'])
        archive_end = max(pd.to_datetime(entry['end_time'], utc=True) for entry in files)
        bound: Optional[datetime] = None
        for req in reqs:
            start = ensure_utc_aware(req.start_time)
            counted = 0
            req_end: Optional[datetime] = None
            for entry in files:
                file_end = pd.to_datetime(entry['end_time'], utc=True)
                if file_end < start:
                    continue
                if pd.to_datetime(entry['start_time'], utc=True) >= start:
                    counted += entry['tick_count']
                req_end = file_end if req_end is None else max(req_end, file_end)
                if counted >= req.max_ticks:
                    break
            req_end = req_end or archive_end
            bound = req_end if bound is None else max(bound, req_end)
        return bound or archive_end

    def prepare_bars(
        self,
        requirements: List[BarRequirement],
        first_tick_times: Dict[str, datetime],
    ) -> Tuple[Dict[Tuple[str, str], Tuple[Any, ...]], Dict[Tuple[str, str], int],
               Dict[str, datetime]]:
        """
        Select each scenario's warmup history: the last N bars complete at its first tick.

        A bar is stamped with its period's OPENING instant and known only at its END, so the
        selection asks bar_period whether a bar's period has ended — never whether it opened
        before the start. The instant asked about is the scenario's FIRST TICK, not its
        configured start: nothing reads the history before that tick, and no tick lies between
        the start and it, so every bar complete then was built from ticks before the start. It
        also closes the seam the live path closes at its first tick: a scenario starting at
        12:59:59 whose first tick arrives at 13:00:02 warms up on the 12:00 bar, exactly as a
        live session whose first tick arrives then.

        UTC-FIX: Ensures timestamp comparisons are UTC-aware.

        Args:
            requirements: List of bar requirements
            first_tick_times: Each scenario's first tick, by scenario name; a scenario without
                one (it has no ticks and will not run) is selected at its configured start

        Returns:
            (bars_data, bar_counts) keyed by (scenario name, timeframe), and the instant each
            scenario's history was selected for, by scenario name
        """
        bars_data = {}
        bar_counts = {}
        references: Dict[str, datetime] = {}

        # Load and filter for each (broker_type, symbol, timeframe)
        by_broker_symbol_tf: Dict[Tuple[str,
                                        str, str], List[BarRequirement]] = {}

        for req in requirements:
            key = (req.broker_type, req.symbol, req.timeframe)
            if key not in by_broker_symbol_tf:
                by_broker_symbol_tf[key] = []
            by_broker_symbol_tf[key].append(req)

        # Load and filter for each (broker_type, symbol, timeframe)
        for (broker_type, symbol, timeframe), reqs in by_broker_symbol_tf.items():
            self._logger.info(
                f'📊 Loading bars for {broker_type}/{symbol} {timeframe}...')

            # Use manager's API to get bar file
            bar_file = self.bar_index_manager.get_bar_file(
                broker_type, symbol, timeframe)

            if bar_file is None:
                self._logger.error(
                    f'Bar file not found for {broker_type}/{symbol} {timeframe} - '
                    f'available timeframes: {self.bar_index_manager.get_available_timeframes(broker_type, symbol)}'
                )
                continue

            # Load bar file
            bars_df = pd.read_parquet(bar_file)

            # Ensure timestamp column exists and is UTC-aware
            if 'timestamp' not in bars_df.columns and 'time' in bars_df.columns:
                bars_df['timestamp'] = bars_df['time']

            # UTC-FIX: Convert timestamps to UTC-aware
            if 'timestamp' in bars_df.columns:
                bars_df['timestamp'] = pd.to_datetime(
                    bars_df['timestamp'], utc=True)

            # Select for each scenario
            for req in reqs:
                reference = ensure_utc_aware(
                    first_tick_times.get(req.scenario_name, req.start_time))
                references[req.scenario_name] = reference

                warmup_bars_df = last_complete_frame(
                    bars_df, timeframe, reference, req.warmup_count).copy()

                # Validate count
                if len(warmup_bars_df) < req.warmup_count:
                    self._logger.warning(
                        f'  ⚠️  Only {len(warmup_bars_df)} warmup bars available '
                        f'(requested {req.warmup_count}) for {symbol} {timeframe} '
                        f'complete at {reference}'
                    )

                # Convert to records and tuple
                # Force UTC timezone before serialization
                warmup_bars_df['timestamp'] = warmup_bars_df['timestamp'].dt.tz_convert(
                    'UTC')
                bars_list = warmup_bars_df.to_dict('records')

                key = (req.scenario_name, timeframe)
                bars_data[key] = tuple(bars_list)
                bar_counts[key] = len(bars_list)

                self._logger.debug(
                    f'  ✅ {len(bars_list)} warmup bars selected '
                    f'(complete at {reference})'
                )

        return bars_data, bar_counts, references
