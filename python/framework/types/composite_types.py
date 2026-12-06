"""
Composite types — a run's accounts grouped by what they ran: the key, its parts, a changed value (#615).
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Dict, Optional, Tuple

from python.framework.constants.run_layout_constants import RUN_TYPE_SIMULATION
from python.framework.types.config_types.composite_definition_config_types import CompositeTier
from python.framework.types.run_kind_types import OrdersTo, TicksFrom


class CompositeDocument(StrEnum):
    """
    Which rendered document a composite key is projected from.

    SCENARIO: one scenario of a rendered scenario set — a backtest's account
    SESSION: a rendered AutoTrader profile — a session's account
    """
    SCENARIO = 'scenario'
    SESSION = 'session'

    def same_value_paths(self) -> Dict[str, str]:
        """
        The values this document writes under a path of its own where the other document writes
        them under another — so a backtest and a session that read the same value give one key.

        Returns:
            Path in this document → the one name the key reads the value by; empty where every
            path already is that name
        """
        return dict(_SAME_VALUE_PATHS[self])


# The signal source's one name in both documents — the value the strategy reads its signals from
SIGNAL_SOURCE = 'data_sentiment_type'

# The register behind CompositeDocument.same_value_paths(), held complete by a test: a scenario
# writes its signal source at its top level, a session under its scenario settings
_SAME_VALUE_PATHS: Dict[CompositeDocument, Dict[str, str]] = {
    CompositeDocument.SCENARIO: {},
    CompositeDocument.SESSION: {f'scenario_settings.{SIGNAL_SOURCE}': SIGNAL_SOURCE},
}

# The names whose empty value counts as absent: a scenario without a signal source writes '', a
# session without one writes nothing, and both read no signal
EMPTY_MEANS_ABSENT = frozenset({SIGNAL_SOURCE})


class CompositePart(StrEnum):
    """
    The part of the composite key a value feeds — recorded separately, so two runs can be compared
    on everything except one part.

    STRATEGY: the decision logic, its parameters, its workers and its signal source
    CONDITIONS: the venue model, latency, costs, cadence, the order guard, safety
    ACCOUNT: the resolved account currency and the account model
    RUN_AXES: which pipeline ran, where the ticks came from, where the orders went
    """
    STRATEGY = 'strategy'
    CONDITIONS = 'conditions'
    ACCOUNT = 'account'
    RUN_AXES = 'run_axes'


@dataclass(frozen=True)
class RunAxes:
    """
    The axes that tell a backtest, a mock session, a dry run and real money apart — the resolved
    answers the run header records, never the profile's own words.

    Args:
        run_type: Which pipeline ran the account (the run header's `run_type`)
        ticks_from: Where its ticks came from
        orders_to: Where its orders went; None for a session the dry-run rule refused
    """
    run_type: str
    ticks_from: TicksFrom
    orders_to: Optional[OrdersTo]

    @classmethod
    def of_backtest(cls) -> 'RunAxes':
        """
        A backtest's axes: the same resolved answers for every simulation run — it replays the
        archive and simulates every fill.

        Returns:
            The axes its header records and its keys are made with
        """
        return cls(run_type=RUN_TYPE_SIMULATION, ticks_from=TicksFrom.ARCHIVE,
                   orders_to=OrdersTo.SIMULATED)


@dataclass(frozen=True)
class CompositeDefinitionStamp:
    """
    The composite definition a run's keys are made under, as its header records it at the start.

    Args:
        definition_id: The run-config store's id of the frozen definition; None where the
            definition could not be loaded or the store could not be written
        definition_fingerprint: The fingerprint of the rules for the run's own document; None only
            where the definition could not be loaded
        key_version: The version of the projection the run's keys are made by; None only where the
            definition could not be loaded
    """
    definition_id: Optional[str] = None
    definition_fingerprint: Optional[str] = None
    key_version: Optional[int] = None


@dataclass(frozen=True)
class CompositeKey:
    """
    One account's composite key with its parts, as it is stamped on the run's records.

    Args:
        composite_key: The fingerprint over every part, the definition and the key version
        composite_strategy: The strategy part's fingerprint
        composite_conditions: The conditions part's fingerprint
        composite_account: The account part's fingerprint
        composite_run_axes: The run-axes part's fingerprint
        excluded_member: Whether the account is an excluded member — a stress test switched on
        composite_definition_fingerprint: The fingerprint of the definition section it was made under
        composite_key_version: The version of the projection that made it
    """
    composite_key: str
    composite_strategy: str
    composite_conditions: str
    composite_account: str
    composite_run_axes: str
    excluded_member: bool
    composite_definition_fingerprint: str
    composite_key_version: int


@dataclass(frozen=True)
class ConfigChange:
    """
    One value that differs between two rendered documents.

    Args:
        setting: The value's path in the rendered document (a session's without `blocks.`)
        before: Its value in the first document; None when the first does not hold it
        after: Its value in the second document; None when the second does not hold it
        composite_tier: The value's composite tier
        composite_part: The part of the key it feeds; None for a value outside the key
    """
    setting: str
    before: Any
    after: Any
    composite_tier: CompositeTier
    composite_part: Optional[CompositePart]


class ValueOrigin(StrEnum):
    """
    Where a value of an AutoTrader session's rendered configuration comes from now (#626).

    The layers of the cascade, from the profile down to the code, and RESOLVED for what the start
    works out itself rather than reads from one place — the account currency and the run axes.
    """
    PROFILE = 'profile'                                  # the profile file
    APP_CONFIG = 'app_config'                            # app_config.json as shipped
    APP_CONFIG_WORKSPACE = 'app_config_workspace'        # the workspace override of app_config.json
    MARKET_CONFIG = 'market_config'                      # the broker's entry in market_config.json
    MARKET_CONFIG_WORKSPACE = 'market_config_workspace'  # its workspace override
    CODE_DEFAULT = 'code_default'                        # set in no file — a model or parameter default
    RESOLVED = 'resolved'                                # worked out at the start


class TwinPairingState(StrEnum):
    """
    What a start found when it held its strategy against the backtest its profile names (#628).

    SAME: the named scenario set runs the session's strategy part
    DIFFERENT: it runs another
    NOT_CHECKED: a backtest is named, and the comparison could not be made
    NOT_DECLARED: the profile names no backtest
    """
    SAME = 'same'
    DIFFERENT = 'different'
    NOT_CHECKED = 'not_checked'
    NOT_DECLARED = 'not_declared'


@dataclass(frozen=True)
class TwinPairing:
    """
    A start's comparison of its strategy with the backtest its profile names (#628).

    Args:
        state: What the comparison found
        tested_by: The scenario set as the profile names it; None where it names none
        set_path: Where that name resolved to a scenario set; None where it did not
        session_strategy: The session's strategy part; None where its configuration was not rendered
        set_strategy: The set's strategy part; None where it could not be read or holds several
        reason: Why the comparison could not be made, as a sentence that names no error's text and
            no path — the run header serves it; empty where it was made
        reason_detail: The error behind the reason, with its type and message, for the session log
            only; empty where the reason has none
        changes: The strategy settings that differ, set first and session second, for DIFFERENT
        left_out: The set's scenarios no twin can be — one under a stress test, one of another
            market model — each with why
        set_config_id: The content id of the named set's file as it stood at the start, computed
            from its content whether or not the store could freeze it; None where the set was not
            read
        set_rendered_config_id: The id of the named set's rendered document, frozen at the start;
            None where the set was not read or could not be rendered or registered
        freeze_failure: What of the named set could not be frozen in the run-config store, and why,
            for the session log; empty where everything was frozen or nothing was read
    """
    state: TwinPairingState
    tested_by: Optional[str] = None
    set_path: Optional[str] = None
    session_strategy: Optional[str] = None
    set_strategy: Optional[str] = None
    reason: str = ''
    reason_detail: str = ''
    changes: Tuple[ConfigChange, ...] = ()
    left_out: Tuple[str, ...] = ()
    set_config_id: Optional[str] = None
    set_rendered_config_id: Optional[str] = None
    freeze_failure: str = ''
