"""
FiniexTestingIDE - Twin Pairing Validator

A start holds its strategy against the backtest its profile names (#628): the scenario set in
`deployment.tested_by` is loaded and rendered the way a sweep loads its base set, and its strategy
part compared with the session's. It informs and never refuses. The result is written on the run's
header, the named set's file and rendered document are frozen beside it, and a twin that differs or
cannot be checked becomes a finding in the session's validation result.

Strategy parts are compared, not whole composite keys: a confirmation backtest runs other
windows and other balances than the session, and still tested the same strategy.
What makes a scenario no twin is left out with its reason: a scenario under a stress test, which
belongs to no composite, and one of another market model — its market type, account model or price
formation. A set allowing order features beyond its venue is not checked at all, and neither is a
session that runs under a stress test itself. The symbol is not compared: the composite definition
holds it neutral.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.composite_definition_manager import CompositeDefinitionManager
from python.configuration.market_config_manager import MarketConfigManager
from python.configuration.optimization_config_loader import OptimizationConfigLoader
from python.framework.constants.composite_constants import MARKET_MODEL_PATHS
from python.framework.exceptions.file_lock_errors import FileLockHeldError
from python.framework.logging.scenario_logger import ScenarioLogger
from python.framework.store.abstract_store_index import SESSION_INDEX_LOCK_WAIT_S
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.autotrader_types.autotrader_config_types import AutoTraderConfig
from python.framework.types.composite_types import (
    CompositeDocument,
    ConfigChange,
    TwinPairing,
    TwinPairingState,
)
from python.framework.types.config_types.robustness_config_types import RobustnessConfig
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.scenario_types.scenario_set_types import LoadedScenarioConfig
from python.framework.types.validation_types import Severity, ValidationDomain, ValidationFinding
from python.framework.utils.composite_key_builder import (
    document_leaves,
    is_excluded_member,
    leaf_changes,
    strategy_part_of,
)
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint
from python.framework.validators.carry_over_configuration_validator import shown_value
from python.scenario.rendered_scenario_set_builder import render_scenario, render_scenario_set
from python.scenario.scenario_config_loader import ScenarioConfigLoader

# Where a profile names its backtest — said in every line that asks for one
_DECLARATION = 'deployment.tested_by'

# A missing declaration is loud only on a regular profile, a dry run included: a test's fixtures
# and a release study's stages name no backtest, and would otherwise warn in every session they
# start
_QUIET_WITHOUT_DECLARATION = frozenset({RunPurpose.FIXTURE, RunPurpose.CERTIFICATE})

# The check ids of the findings, declared in the validation check catalog
_DIFFERENT_CHECK = 'twin_pairing_different'
_NOT_CHECKED_CHECK = 'twin_pairing_not_checked'
_NOT_DECLARED_CHECK = 'twin_pairing_not_declared'
_RUN_SCOPE = 'run'


def pair_with_twin(config: AutoTraderConfig,
                   rendered_profile: Optional[Dict[str, Any]]) -> TwinPairing:
    """
    Compare a starting session's strategy with the backtest its profile names — before the
    session's header is written, so the header records the result.

    Held like the session's own rendering: whatever the comparison raises becomes *not checked*,
    because an informing check must never end a start, least of all before the start has a record.

    Args:
        config: The session's loaded profile
        rendered_profile: What the session runs with; None where it could not be rendered

    Returns:
        The comparison
    """
    tested_by = config.deployment.tested_by
    try:
        return compare_twin(tested_by, rendered_profile)
    except Exception as error:
        return _not_checked(tested_by or '', 'the comparison failed',
                            reason_detail=_error_text(error))


def report_twin_pairing(pairing: TwinPairing, run_purpose: RunPurpose,
                        logger: ScenarioLogger) -> List[ValidationFinding]:
    """
    Say in the session log what the comparison found, and return the finding the session's
    validation result records for a twin that differs, cannot be checked, or is not named.

    The line is INFO wherever a finding carries the verdict: the finding is the warning, and a
    WARNING line would count the same fact a second time in the report's log pot. A copy of the
    named set that could not be frozen is a WARNING of its own, with its cause: no finding carries
    it, and without it a store that failed reads like a set that was never read.

    Args:
        pairing: The comparison
        run_purpose: What the session is for — a missing declaration is quiet for a fixture and a
            certificate
        logger: The session log

    Returns:
        The findings, none for the same strategy or a quiet missing declaration
    """
    line, finding = _line_and_finding(pairing, run_purpose)
    logger.info(line)
    if pairing.freeze_failure:
        logger.warning(f'⚠️  Twin pairing: the copy of {pairing.tested_by} the run header names is '
                       f'incomplete — {pairing.freeze_failure}. The header still names the set by '
                       f'its content id; trading is not affected.')
    return [finding] if finding is not None else []


def compare_twin(tested_by: Optional[str],
                 rendered_profile: Optional[Dict[str, Any]]) -> TwinPairing:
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
        return _not_checked(tested_by, 'the composite definition could not be loaded',
                            reason_detail=_error_text(error))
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
        return _not_checked(tested_by, _unreadable_reason(tested_by),
                            reason_detail=_error_text(error), session_strategy=session_strategy)
    set_path = str(loaded.config_path)
    set_config_id, set_rendered_config_id, freeze_failure = _frozen_set_ids(loaded)
    read = {'set_path': set_path, 'session_strategy': session_strategy,
            'set_config_id': set_config_id, 'set_rendered_config_id': set_rendered_config_id,
            'freeze_failure': freeze_failure}
    if loaded.features_beyond_venue:
        features = ', '.join(feature.value for feature in loaded.features_beyond_venue)
        return _not_checked(tested_by, f'the named set allows order features beyond its venue '
                                       f'({features}), so its fills are not the ones the venue '
                                       f'would give', **read)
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
        return _not_checked(tested_by, reason, left_out=tuple(left_out), **read)
    set_strategy, set_values = next(iter(parts.items()))
    if set_strategy == session_strategy:
        return TwinPairing(state=TwinPairingState.SAME, tested_by=tested_by,
                           set_strategy=set_strategy, left_out=tuple(left_out), **read)
    return TwinPairing(state=TwinPairingState.DIFFERENT, tested_by=tested_by,
                       set_strategy=set_strategy,
                       changes=tuple(leaf_changes(set_values, session_values, session_rules)),
                       left_out=tuple(left_out), **read)


def _frozen_set_ids(loaded: LoadedScenarioConfig) -> Tuple[Optional[str], Optional[str], str]:
    """
    Name the named set by its content, and freeze its file and its rendered document in the
    run-config store.

    The content id is computed from the file before the store is touched — the same fingerprint a
    backtest of the set records — so the join key survives a store that cannot be written. Registered
    without counting a run: no backtest of the set ran here, and its run count is the number of
    backtests that did. A store that cannot be written, or a set that cannot be rendered, leaves
    the rendered id unnamed, says why, and never fails the start.

    Args:
        loaded: The named set, loaded

    Returns:
        The set file's content id (None where the file could not be read again), its rendered
        document's id (None where not frozen), and what could not be frozen and why (empty where
        everything was)
    """
    set_file = Path(loaded.config_path)
    try:
        set_config_id = generate_config_fingerprint(json.loads(set_file.read_text(encoding='utf-8')))
    except (OSError, ValueError) as error:
        return None, None, f'its file could not be read again ({_error_text(error)})'
    try:
        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        store.set_index_lock_wait_s(SESSION_INDEX_LOCK_WAIT_S)
    except (OSError, ValueError, KeyError) as error:
        return set_config_id, None, (f'the run-config store could not be opened '
                                     f'({_error_text(error)})')
    failures: List[str] = []
    try:
        set_config_id = store.register(set_file, RunConfigKind.SCENARIO_SET).config_id
    except (OSError, ValueError, KeyError, FileLockHeldError) as error:
        failures.append(f'its file was not frozen ({_error_text(error)})')
    try:
        document = render_scenario_set(loaded.scenarios, loaded.run_purpose,
                                       loaded.features_beyond_venue,
                                       loaded.robustness or RobustnessConfig(), AppConfigManager())
        set_rendered_config_id = store.register_document(
            document, RunConfigKind.SCENARIO_SET_RENDERED).config_id
    except Exception as error:
        set_rendered_config_id = None
        failures.append(f'its rendered document was not frozen ({_error_text(error)})')
    return set_config_id, set_rendered_config_id, '; '.join(failures)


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


def _unreadable_reason(tested_by: str) -> str:
    """
    Why the named file could not be read as a scenario set — and whether it is a sweep instead.

    Args:
        tested_by: The file as the profile names it

    Returns:
        The reason, as the run header serves it; the error itself goes to the log line only
    """
    if _is_sweep_spec(tested_by):
        return ('it names a sweep: a sweep chooses a combination, and what tested that combination '
                'is its confirmation backtest over a window the sweep did not see; name that '
                'scenario set')
    return 'the named set could not be read'


def _error_text(error: Exception) -> str:
    """
    An error as the session log names it — its type and its message, a path included where the
    message carries one.

    Args:
        error: The error

    Returns:
        The text
    """
    return f'{type(error).__name__}: {error}'


def _is_sweep_spec(tested_by: str) -> bool:
    """
    Whether a name the scenario loader refused is a sweep spec, found where a sweep spec is
    found — told apart by the base scenario set it names, so a sweep spec with a fault is still a
    sweep.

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
    reason_detail: str = '',
    set_path: Optional[str] = None,
    session_strategy: Optional[str] = None,
    left_out: Tuple[str, ...] = (),
    set_config_id: Optional[str] = None,
    set_rendered_config_id: Optional[str] = None,
    freeze_failure: str = '',
) -> TwinPairing:
    """
    A comparison that could not be made.

    Args:
        tested_by: The scenario set as the profile names it
        reason: Why, as the run header serves it — no error's text, no path
        reason_detail: The error behind it, for the session log only
        set_path: Where the name resolved, where it did
        session_strategy: The session's strategy part, where it was made
        left_out: The set's scenarios no twin can be, each with why
        set_config_id: The set file's content id, where the set was read
        set_rendered_config_id: The set's rendered document's id, where it was frozen
        freeze_failure: What of the set could not be frozen, and why

    Returns:
        The comparison
    """
    return TwinPairing(state=TwinPairingState.NOT_CHECKED, tested_by=tested_by or None,
                       set_path=set_path, session_strategy=session_strategy, reason=reason,
                       reason_detail=reason_detail, left_out=left_out,
                       set_config_id=set_config_id,
                       set_rendered_config_id=set_rendered_config_id,
                       freeze_failure=freeze_failure)


def _line_and_finding(pairing: TwinPairing,
                      run_purpose: RunPurpose) -> Tuple[str, Optional[ValidationFinding]]:
    """
    The session log's line for a comparison, and the finding that carries its verdict.

    Args:
        pairing: The comparison
        run_purpose: What the session is for — a missing declaration is quiet for a fixture and a
            certificate

    Returns:
        The line, and the finding; None where the strategy is the same or a missing declaration is
        quiet
    """
    if pairing.state is TwinPairingState.SAME:
        return (f'✅ Twin pairing: tested by {pairing.tested_by} — the same strategy part '
                f'({pairing.session_strategy[:12]}){_left_out_note(pairing)}', None)
    if pairing.state is TwinPairingState.DIFFERENT:
        message = (f'Twin pairing DIFFERENT: tested by {pairing.tested_by} — '
                   f"this session's strategy part {pairing.session_strategy[:12]}, "
                   f"the set's {pairing.set_strategy[:12]}; differs in "
                   f'{_described(pairing.changes)}{_left_out_note(pairing)}. The backtest it '
                   f'names did not test what this session runs; name the one that did in '
                   f'{_DECLARATION}.')
        return f'⚠️  {message}', _finding(_DIFFERENT_CHECK, message)
    if pairing.state is TwinPairingState.NOT_CHECKED:
        message = (f'Twin pairing NOT CHECKED: tested by {pairing.tested_by} — {pairing.reason}. '
                   f'The session starts without knowing whether a backtest tested what it runs.')
        # The error behind the reason reaches the log line only: the finding is served, and an
        # error's text can carry a path of this machine
        detail = f' Cause: {pairing.reason_detail}.' if pairing.reason_detail else ''
        return f'⚠️  {message}{detail}', _finding(_NOT_CHECKED_CHECK, message)
    message = (f'Twin pairing: this profile names no backtest that tested its strategy '
               f'({_DECLARATION}), so nothing ties this session to one.')
    if run_purpose in _QUIET_WITHOUT_DECLARATION:
        return f'ℹ️  {message}', None
    return f'ℹ️  {message}', _finding(_NOT_DECLARED_CHECK, message)


def _finding(check: str, message: str) -> ValidationFinding:
    """
    A run-scoped warning in the session's validation result.

    Args:
        check: Its check id, declared in the validation check catalog
        message: What the start found

    Returns:
        The finding
    """
    return ValidationFinding(severity=Severity.WARNING, check=check,
                             domain=ValidationDomain.SETUP, scope=_RUN_SCOPE, message=message)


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
