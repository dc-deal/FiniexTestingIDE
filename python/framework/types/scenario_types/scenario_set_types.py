"""
FiniexTestingIDE - Core Domain Types
Complete type system for blackbox framework

PERFORMANCE OPTIMIZED:
- TickData.timestamp is now datetime instead of str
- Eliminates 20,000+ pd.to_datetime() calls in bar rendering
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from python.framework.types.config_types.backtesting_config_types import TradeSimulatorDefaults
from python.framework.types.config_types.config_layer_types import ReplacedValues, ValueLayers
from python.framework.types.config_types.config_variant_types import VariantBase
from python.framework.types.config_types.robustness_config_types import (
    RobustnessConfig,
    RobustnessRole,
)
from python.framework.types.data_deficiency_types import DataDeficiency
from python.framework.types.market_types.warmup_history_types import WarmupHistoryRecord
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.scenario_types.window_set_types import WindowSet
from python.framework.types.spread_estimate_types import ModelledSpreadSummary
from python.framework.types.trading_env_types.broker_types import BrokerType
from python.framework.types.trading_env_types.order_types import OrderFeature
from python.framework.types.validation_types import ValidationResult


@dataclass
class SingleScenario:
    """Test scenario configuration for batch testing"""
    # identification for Scenario, must be unique
    name: str
    # internal index, the only source of truth for scenario picking.
    scenario_index: int
    symbol: str

    # ============================================
    # DATA SOURCE (REQUIRED)
    # ============================================
    # Determines which tick/bar data collection to load from
    # Examples: "mt5", "kraken_spot"
    # A separate FIELD from broker_type, not a separate broker: broker_type is derived from it —
    # the broker config this key names is the one the orders are simulated against
    # (BrokerDataPreparator assigns it)
    data_broker_type: str  # REQUIRED - no default!

    start_date: datetime
    end_date: Optional[datetime] = None
    max_ticks: Optional[int] = None
    enabled: bool = True  # Default: enabled

    # ============================================
    # SIGNAL DATA SOURCE (OPTIONAL, #429)
    # ============================================
    # First-class sentiment/signal source, resolved via the signal index
    # (analogue of data_broker_type for ticks). Keyed by the archive's
    # pipeline_id (e.g. 'crypto_sentiment'); symbol reuses `symbol` above.
    # Empty = scenario has no SIGNAL worker input.
    data_sentiment_type: str = ''

    # ============================================
    # RECORDED INPUTS (OPTIONAL, #512)
    # ============================================
    # A backtest of a session's window reads what the session started with instead of what
    # the archive and the configuration files hold today: the run whose recorded warmup
    # history it starts from, and the frozen broker configuration document the session
    # traded with (its `broker_config_id`). Empty = the archive's warmup selection and the
    # broker's configuration file, as for every other backtest.
    warmup_from_run: str = ''
    broker_config_document: str = ''
    # What the two name, read by the loader before any process starts — the scenario process and
    # the batch's preparation never read a store for them
    warmup_record: Optional[WarmupHistoryRecord] = None
    broker_config_document_content: Optional[Dict[str, Any]] = None

    # ============================================
    # STRATEGY PARAMETERS
    # ============================================
    strategy_config: Dict[str, Any] = field(default_factory=dict)
    execution_config: Optional[Dict[str, Any]] = None

    # TradeSimulator configuration (per scenario)
    # broker_type here is for TRADING simulation, not data source!
    broker_type: BrokerType = None
    trade_simulator_config: Optional[Dict[str, Any]] = None

    # Stress test configuration (per scenario, cascaded from global)
    stress_test_config: Optional[Dict[str, Any]] = None

    # OrderGuard configuration (per scenario, cascaded from global)
    # None = OrderGuardDefaults (60s cooldown, 2 rejections)
    order_guard_config: Optional[Dict[str, Any]] = None

    # Which layer set each value of the five blocks above (#674), keyed by the block names of
    # BACKTEST_BLOCK_LAYERS; filled by the scenario config loader.
    value_layers: Dict[str, ValueLayers] = field(default_factory=dict)

    # What each merge step of those blocks wrote over, keyed the same way: the value and layer
    # directly below the one that won — what the display at a run's start shows (#674).
    replaced_values: Dict[str, ReplacedValues] = field(default_factory=dict)

    # Which layer set each of the scenario's own fields a rendered scenario names beside its blocks —
    # its symbol, its window, its role (#674): the scenario's entry, or the generator for a generated
    # window. A field nobody set is absent, and reads as the model's default.
    field_layers: ValueLayers = field(default_factory=dict)

    # Order features the set declares its venue need not hold (#625) — set-wide, a recorded
    # exception. Empty for every set that declares none.
    features_beyond_venue: List[OrderFeature] = field(default_factory=list)

    account_currency: str = ''

    # === ROBUSTNESS (#367) ===
    # Per-window IS/OOS label (manual config or generator-assigned). Default unassigned.
    role: RobustnessRole = RobustnessRole.UNASSIGNED
    # Volatility regime + trading session of the window — only populated for Profile Runs
    # (copied from the source GeneratedWindow); empty for manual / blocks scenarios.
    regime: str = ''
    session: str = ''

    # === VALIDATION TRACKING ===
    # never init validation_result — its only purpose is to be filled
    # by batch phases to exclude failed scenarios from execution
    validation_result: List[ValidationResult] = field(
        default_factory=list, init=False)

    # === DATA SOURCE METADATA (populated during data loading) ===
    # What this scenario actually READ, per overlapping archive file. Per SCENARIO and not per
    # run on purpose: one set spans symbols, brokers and windows, so a run-level answer would
    # be an aggregate over things that do not share one — and an aggregate is not a description.
    data_format_versions: List[str] = field(default_factory=list)
    # The server clock rule each of those TICK files' times were converted with (#562), in the
    # order of `data_format_versions` — a signal file has no such rule. None where the file's
    # header states none (imported before the rule was written down).
    server_clock_rules: List[Optional[str]] = field(default_factory=list)
    origin_classes: List[str] = field(default_factory=list)
    origin_evidence_grades: List[str] = field(default_factory=list)
    # What each of those files LACKS (#561), in the same order as `origin_classes` — the tick
    # files as the index measured them, the signal files as their producer declared them.
    data_deficiencies: List[List[DataDeficiency]] = field(default_factory=list)
    # One entry per mounted BAR file — the only archive that stamps a price basis. A scenario
    # that mounted none stays EMPTY rather than falling back to the broker's declaration
    # (§31c): 'what was this rendered from' and 'what would a render produce today' are two
    # questions, and they disagree for exactly as long as a re-render is unfinished.
    price_bases: List[str] = field(default_factory=list)
    # The timeframes whose warmup history reached back before our own collection, into bars
    # rendered from a venue's published history (#561). Allowed without admission — the ticks
    # the scenario trades on are what admission guards — and recorded, so a run whose
    # indicators started from external bars is never mistaken for one that did not.
    external_warmup_timeframes: List[str] = field(default_factory=list)
    # What the ticks without a quote were given in place of one (#602); None when the scenario
    # read no file without a quote
    modelled_spread: Optional[ModelledSpreadSummary] = None
    # When the venue's specification of this scenario's symbol — its minimums and steps — was last
    # fetched into the runtime cache a dynamic broker's backtest reads it from (#608). None for a
    # static broker, whose seed is a git-tracked file, and for an entry with no fetch stamp.
    broker_spec_fetched_at: Optional[datetime] = None

    # === PROFILE RUN METADATA (populated from a WindowSet) ===
    is_profile_run: bool = False

    def __post_init__(self):
        if self.name is None:
            raise ValueError(
                'Property name of scenario array Objects must be filled.')

    def resolve_execution_config(self, app_defaults: Dict[str, Any]) -> Dict[str, Any]:
        """
        The execution block this scenario runs with: its own — complete once the loader's cascade
        put the app layer under it — or the app's per-scenario defaults when it has none.

        Args:
            app_defaults: The app's per-scenario execution defaults

        Returns:
            The execution block, as given
        """
        return self.execution_config or app_defaults

    def get_modelled_spread_factor(self) -> float:
        """
        The factor this scenario's ticks without a quote are modelled with.

        The merged simulator configuration always carries it (the app defaults are its base
        layer); a scenario built without one takes the model's own default.

        Returns:
            The factor, 0 for none
        """
        config = self.trade_simulator_config or {}
        if 'modelled_spread_factor' in config:
            return float(config['modelled_spread_factor'])
        return TradeSimulatorDefaults().modelled_spread_factor

    def is_valid(self) -> bool:
        """
        Check if scenario passed validation.

        Returns:
            True if no validation result or validation passed
        """
        if not self.validation_result:
            return True

        # Check all ValidationResult objects
        return all(v.is_valid for v in self.validation_result)


@dataclass
class LoadedScenarioConfig:
    """Result of config loading - raw data before ScenarioSet creation"""
    scenario_set_name: str
    scenarios: List[SingleScenario]
    config_path: Path
    generator_profiles: Optional[List[WindowSet]] = None
    # Set-wide robustness mode (#367); None → disabled (treated as RobustnessConfig()).
    robustness: Optional[RobustnessConfig] = None
    # Scenarios the set switched off (`enabled: false`). The loader drops them before anything
    # else sees them, so this count is the only trace they leave — without it a run's summary
    # cannot say how many it DECLARED, and the console's "(N disabled)" never fired.
    disabled_count: int = 0
    # What the set's runs are FOR (#576) — the top-level `run_purpose`, absent meaning REGULAR.
    run_purpose: RunPurpose = RunPurpose.REGULAR
    # The order features the set declares its venue need not hold (#625).
    features_beyond_venue: List[OrderFeature] = field(default_factory=list)
    # The base a variant file derives from (#674); None for a scenario set given as it is
    variant: Optional[VariantBase] = None
    # Where that base was found: the run registers it with the variant file, as one source (#674).
    # Kept apart from `variant`, whose block the rendered document records and which names no path
    variant_base_path: Optional[Path] = None
    # Which of the set-wide declarations above — `run_purpose`, `features_beyond_venue`,
    # `robustness` — the set's file sets (#674); one it leaves out is absent, and reads as the default
    declaration_layers: ValueLayers = field(default_factory=dict)


@dataclass(frozen=True)
class FrozenSetIds:
    """A named scenario set's two ids, frozen without counting a run (#628, #674)."""
    # The set file's content id — the `config_id` a backtest of it records. None where the file
    # could not be read again
    config_id: Optional[str]
    # Its rendered document's id — the `rendered_config_id` a backtest of it records. None where
    # the set could not be rendered
    rendered_config_id: Optional[str]
    # Whether the rendered document is in the run-config store — its id is computed before the store
    # is touched, so a store that cannot be written leaves it named and unfrozen
    rendered_frozen: bool = False
    # What could not be frozen in the run-config store, and why; empty where everything was
    freeze_failure: str = ''


@dataclass
class SignalScenarioUsage:
    """One scenario's use of a signal source — its data window (#433)."""
    scenario_name: str
    symbol: str
    window_start: datetime
    window_end: Optional[datetime] = None
