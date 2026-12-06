"""
FiniexTestingIDE - Twin Pairing Validator

A start holds its strategy against the backtest its profile names (#628): the scenario set in
`deployment.tested_by` is loaded and rendered the way a sweep loads its base set, and its strategy
part compared with the session's. It informs and never refuses — a start whose twin differs, or
cannot be checked, says so in its log. What the run keeps of it comes with the record (#628-B).

Strategy parts are compared, not whole composite keys: a confirmation backtest runs other
windows and other balances than the session, and still tested the same strategy.
What makes a scenario no twin is left out with its reason: a scenario under a stress test, which
belongs to no composite, and one of another market model — its market type, account model or price
formation. A set allowing order features beyond its venue is not checked at all, and neither is a
session that runs under a stress test itself. The symbol is not compared: the composite definition
holds it neutral.
"""

import json
from typing import Any, Dict, List, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.composite_definition_manager import CompositeDefinitionManager
from python.configuration.market_config_manager import MarketConfigManager
from python.configuration.optimization_config_loader import OptimizationConfigLoader
from python.framework.constants.composite_constants import MARKET_MODEL_PATHS
from python.framework.logging.scenario_logger import ScenarioLogger
from python.framework.types.autotrader_types.autotrader_config_types import AutoTraderConfig
from python.framework.types.composite_types import (
    CompositeDocument,
    ConfigChange,
    TwinPairing,
    TwinPairingState,
)
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.utils.composite_key_builder import (
    document_leaves,
    is_excluded_member,
    leaf_changes,
    strategy_part_of,
)
from python.framework.validators.carry_over_configuration_validator import shown_value
from python.scenario.rendered_scenario_set_builder import render_scenario
from python.scenario.scenario_config_loader import ScenarioConfigLoader

# Where a profile names its backtest — said in every line that asks for one
_DECLARATION = 'deployment.tested_by'

# A missing declaration is loud only on a profile that runs for real: a test's fixtures and a
# release study's stages name no backtest, and would otherwise warn in every session they start
_QUIET_WITHOUT_DECLARATION = frozenset({RunPurpose.FIXTURE, RunPurpose.CERTIFICATE})


def check_twin_pairing(
    config: AutoTraderConfig,
    rendered_profile: Optional[Dict[str, Any]],
    logger: ScenarioLogger,
) -> TwinPairing:
    """
    Compare a starting session's strategy with the backtest its profile names, and say what was found.

    Args:
        config: The session's loaded profile
        rendered_profile: What the session runs with; None where it could not be rendered
        logger: The session log

    Returns:
        The comparison
    """
    pairing = compare_twin(config.deployment.tested_by, rendered_profile)
    _log_pairing(pairing, config.run_purpose, logger)
    return pairing


def compare_twin(tested_by: Optional[str], rendered_profile: Optional[Dict[str, Any]]) -> TwinPairing:
    """
    Compare a session's strategy part with the strategy part of the scenario set its profile names.

    A failure to read the named set is held, never raised, like the session's own rendering: the
    check informs a start and must not end one.

    Args:
        tested_by: The scenario set as the profile names it
        rendered_profile: What the session runs with; None where it could not be rendered

    Returns:
        The comparison
    """
    if not tested_by:
        return TwinPairing(state=TwinPairingState.NOT_DECLARED)
    if rendered_profile is None:
        return _not_checked(tested_by, "this session's configuration was not rendered")
    try:
        manager = CompositeDefinitionManager()
        session_rules = manager.get_rules(CompositeDocument.SESSION)
        set_rules = manager.get_rules(CompositeDocument.SCENARIO)
    except (OSError, ValueError, KeyError) as error:
        return _not_checked(tested_by, f'the composite definition could not be loaded '
                                       f'({type(error).__name__}: {error})')
    session_strategy, session_values = strategy_part_of(
        rendered_profile, CompositeDocument.SESSION, session_rules)
    if is_excluded_member(rendered_profile, CompositeDocument.SESSION, session_rules):
        return _not_checked(tested_by, 'this session runs under a stress test, and a session under '
                                       'injected faults is no run a twin can stand beside',
                            session_strategy=session_strategy)
    try:
        loaded = ScenarioConfigLoader().load_config(tested_by)
        execution_defaults = AppConfigManager().get_scenario_execution_defaults()
        market_config = MarketConfigManager()
        documents = [render_scenario(scenario, execution_defaults, market_config)
                     for scenario in loaded.scenarios]
    except Exception as error:
        return _not_checked(tested_by, _unreadable_reason(tested_by, error),
                            session_strategy=session_strategy)
    set_path = str(loaded.config_path)
    if loaded.features_beyond_venue:
        features = ', '.join(feature.value for feature in loaded.features_beyond_venue)
        return _not_checked(tested_by, f'the named set allows order features beyond its venue '
                                       f'({features}), so its fills are not the ones the venue '
                                       f'would give', set_path=set_path,
                            session_strategy=session_strategy)
    session_market = _market_model(rendered_profile, CompositeDocument.SESSION)
    parts: Dict[str, Dict[str, Any]] = {}
    left_out: List[str] = []
    for scenario, document in zip(loaded.scenarios, documents):
        if is_excluded_member(document, CompositeDocument.SCENARIO, set_rules):
            left_out.append(f'{scenario.name} (under a stress test)')
            continue
        market = _market_model(document, CompositeDocument.SCENARIO)
        if market != session_market:
            left_out.append(f'{scenario.name} (another market model: {"/".join(market)} where '
                            f'this session trades {"/".join(session_market)})')
            continue
        fingerprint, values = strategy_part_of(document, CompositeDocument.SCENARIO, set_rules)
        parts.setdefault(fingerprint, values)
    if len(parts) != 1:
        if parts:
            reason = f'the named set runs {len(parts)} strategies — a twin runs one'
        elif left_out:
            reason = ('no scenario of the named set can stand beside this session: '
                      + '; '.join(left_out))
        else:
            reason = 'the named set has no enabled scenario'
        return _not_checked(tested_by, reason, set_path=set_path, session_strategy=session_strategy,
                            left_out=tuple(left_out))
    set_strategy, set_values = next(iter(parts.items()))
    if set_strategy == session_strategy:
        return TwinPairing(state=TwinPairingState.SAME, tested_by=tested_by, set_path=set_path,
                           session_strategy=session_strategy, set_strategy=set_strategy,
                           left_out=tuple(left_out))
    return TwinPairing(state=TwinPairingState.DIFFERENT, tested_by=tested_by, set_path=set_path,
                       session_strategy=session_strategy, set_strategy=set_strategy,
                       changes=tuple(leaf_changes(set_values, session_values, session_rules)),
                       left_out=tuple(left_out))


def _market_model(document: Dict[str, Any], document_kind: CompositeDocument) -> Tuple[str, ...]:
    """
    The market a document trades: its market type, account model and price formation.

    Args:
        document: One scenario of a rendered scenario set, or a rendered AutoTrader profile
        document_kind: Which of the two it is

    Returns:
        The three values, in the order the paths are declared
    """
    leaves = document_leaves(document, document_kind)
    return tuple(str(leaves.get(path)) for path in MARKET_MODEL_PATHS)


def _unreadable_reason(tested_by: str, error: Exception) -> str:
    """
    Why the named file could not be read as a scenario set — and whether it is a sweep instead.

    Args:
        tested_by: The file as the profile names it
        error: What reading it as a scenario set raised

    Returns:
        The reason, for the log line
    """
    if _is_sweep_spec(tested_by):
        return ('it names a sweep: a sweep chooses a combination, and what tested that combination '
                'is its confirmation backtest over a window the sweep did not see; name that '
                'scenario set')
    return f'the named set could not be read ({type(error).__name__}: {error})'


def _is_sweep_spec(tested_by: str) -> bool:
    """
    Whether a name the scenario loader refused is a sweep spec, found where a sweep spec is found —
    told apart by the base scenario set it names, so a sweep spec with a fault is still a sweep.

    Args:
        tested_by: The file as the profile names it

    Returns:
        True for a sweep spec
    """
    path = OptimizationConfigLoader().resolve_spec_path(tested_by)
    try:
        document = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    return isinstance(document, dict) and 'base_scenario_set' in document


def _not_checked(
    tested_by: str,
    reason: str,
    set_path: Optional[str] = None,
    session_strategy: Optional[str] = None,
    left_out: Tuple[str, ...] = (),
) -> TwinPairing:
    """
    A comparison that could not be made.

    Args:
        tested_by: The scenario set as the profile names it
        reason: Why
        set_path: Where the name resolved, where it did
        session_strategy: The session's strategy part, where it was made
        left_out: The set's scenarios no twin can be, each with why

    Returns:
        The comparison
    """
    return TwinPairing(state=TwinPairingState.NOT_CHECKED, tested_by=tested_by, set_path=set_path,
                       session_strategy=session_strategy, reason=reason, left_out=left_out)


def _log_pairing(pairing: TwinPairing, run_purpose: RunPurpose, logger: ScenarioLogger) -> None:
    """
    Say at the start what the comparison found.

    Args:
        pairing: The comparison
        run_purpose: What the session is for — a missing declaration is quiet for a fixture and a
            certificate
        logger: The session log
    """
    if pairing.state is TwinPairingState.SAME:
        logger.info(f'✅ Twin pairing: tested by {pairing.tested_by} — the same strategy part '
                    f'({pairing.session_strategy[:12]}){_left_out_note(pairing)}')
        return
    if pairing.state is TwinPairingState.DIFFERENT:
        logger.warning(
            f"⚠️  Twin pairing DIFFERENT: tested by {pairing.tested_by} — this session's strategy "
            f"part {pairing.session_strategy[:12]}, the set's {pairing.set_strategy[:12]}; "
            f'differs in {_described(pairing.changes)}{_left_out_note(pairing)}. The backtest it '
            f'names did not test what this session runs; name the one that did in {_DECLARATION}.')
        return
    if pairing.state is TwinPairingState.NOT_CHECKED:
        logger.warning(f'⚠️  Twin pairing NOT CHECKED: tested by {pairing.tested_by} — '
                       f'{pairing.reason}. The session starts without knowing whether a backtest '
                       f'tested what it runs.')
        return
    message = (f'ℹ️  Twin pairing: this profile names no backtest that tested its strategy '
               f'({_DECLARATION}), so nothing ties this session to one.')
    if run_purpose in _QUIET_WITHOUT_DECLARATION:
        logger.info(message)
        return
    logger.warning(message)


def _left_out_note(pairing: TwinPairing) -> str:
    """
    The set's scenarios the comparison left out, for a line that compared the rest.

    Args:
        pairing: The comparison

    Returns:
        The note, or an empty string where nothing was left out
    """
    if not pairing.left_out:
        return ''
    return f'; left out: {"; ".join(pairing.left_out)}'


def _described(changes: Tuple[ConfigChange, ...]) -> str:
    """
    The differing strategy settings, the set's value first.

    Args:
        changes: The differing settings

    Returns:
        One phrase per setting, joined
    """
    phrases: List[str] = [f'{change.setting} ({shown_value(change.before)} → '
                          f'{shown_value(change.after)})' for change in changes]
    return ', '.join(phrases)
