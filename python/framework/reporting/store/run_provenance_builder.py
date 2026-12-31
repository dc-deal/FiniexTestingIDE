"""
Run-provenance builder (#390) — assembles the ledger's per-run provenance.

Composes `RunProvenance` from a finished run: the `param_hash` (fingerprint of the
effective strategy_config), git state, component versions, the full config snapshot, and the
optional sweep tagging. The sim variant reads the batch + scenario set; the live variant
(`build_run_provenance_from_session`) reads the autotrader profile — its strategy_config has the
same shape, so the param_hash is directly comparable to the backtest (sim/live parity in the
ledger).

The component versions, the dirty flag and the framework commit are READ from the run header's
code identity (#551), never derived here a second time. The header is written at the run's START,
so a session killed before its close still says which code it ran — and one derivation of that
fact cannot disagree with itself. The header is read from the run directory the CALLER holds,
never looked up in the run index: the index is derived and deletable (§44), and a provenance that
depended on it would lose its versions whenever it was rebuilt or removed. Reading is
best-effort: provenance must never crash the report phase (§33), so a header that cannot be read
degrades to unknown, never to an error — and says so in the run's OWN log, not only the global
one, because the ledger row cannot tell that state apart from a dirty tree by itself.
"""

import json
from dataclasses import fields
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.market_config_manager import MarketConfigManager
from python.framework.autotrader.dry_run_resolver import resolve_orders_to
from python.framework.constants.run_layout_constants import RUN_TYPE_AUTOTRADER
from python.framework.logging.abstract_logger import AbstractLogger
from python.framework.store.entry_members.run_dir_reader import RunDirReader
from python.framework.types.api.report_types import WarningsErrorsReport
from python.framework.types.autotrader_types.autotrader_config_types import AutoTraderConfig
from python.framework.types.batch_execution_types import BatchExecutionSummary
from python.framework.types.composite_types import RunAxes
from python.framework.types.config_types.data_origin_config_types import OriginEvidence
from python.framework.types.data_origin_types import joined_distinct
from python.framework.types.git_info_types import GitInfo
from python.framework.types.run_origin_types import (
    FRAMEWORK_REPOSITORY,
    CodeIdentity,
    CodeStand,
    ComponentRole,
    RepositoryStand,
    RepositoryState,
)
from python.framework.types.run_results_types import RunProvenance, SweepContext
from python.framework.types.scenario_types.scenario_set_types import SingleScenario
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint, to_plain
from python.framework.utils.git_info_utils import get_git_info
from python.scenario.scenario_set import ScenarioSet


def build_run_provenance(
    batch_execution_summary: BatchExecutionSummary,
    scenario_set: ScenarioSet,
    run_id: str,
    sweep_context: Optional[SweepContext] = None,
    warnings_errors_report: Optional[WarningsErrorsReport] = None,
) -> Optional[RunProvenance]:
    """
    Build the run's provenance bundle for the results ledger.

    Args:
        batch_execution_summary: The finished batch (carries the scenarios + their config)
        scenario_set: The run's scenario set (name + run timestamp)
        run_id: The run this provenance describes — the minted id, never derived
            from the directory name: identity is a field, not a path (#475)
        sweep_context: Optional sweep tagging when run as a sweep combination
        warnings_errors_report: The run's warnings/errors report — its canonical outcome decides
            the ledger status/error (a total failure → 'error'); None → 'ok'

    Returns:
        The provenance bundle, or None if the batch has no scenarios
    """
    scenarios = batch_execution_summary.single_scenario_list
    if not scenarios:
        return None

    # param_hash spans ALL scenarios so a multi-scenario run with per-scenario param
    # differences is not collapsed to scenario[0]; a uniform run (every sweep) keeps the
    # single fingerprint. Component versions + snapshot read scenario[0]; what every scenario
    # ran with is the rendered document the header names as `rendered_config_id` (#547).
    strategy_config = scenarios[0].strategy_config or {}
    fingerprints = sorted(
        generate_config_fingerprint(s.strategy_config or {}) for s in scenarios)
    param_hash = (fingerprints[0] if len(set(fingerprints)) == 1
                  else generate_config_fingerprint({'per_scenario': fingerprints}))
    # The SIMULATION's operational half, filling the SAME column the live side fills with
    # `_profile_fingerprint` — one question, one field, both pipelines. `param_hash` above
    # covers what the bot DECIDES; this covers what the RUN DOES: the merged execution and
    # trade-simulator blocks, which carry the latency model, the slippage model, the RNG
    # seeds, the heartbeat interval and the tick budget.
    #
    # It must be the MERGED value and not the scenario set's own section. Both blocks cascade
    # THREE levels — app_config → global → scenario (scenario_config_loader.py:176-190) — and
    # the base layer lives in `app_config.json`, whose `user_configs/` override is gitignored.
    # So a change there moves neither `config_id` (which fingerprints the scenario set FILE)
    # nor `git_commit`, and the cycle's parity proof would compare two backtests whose
    # simulator differed with nothing recorded saying so. That is an unrecorded configuration
    # identity, which the goal statement calls a launch blocker rather than a nicety.
    operational = sorted(
        generate_config_fingerprint({
            'execution_config': s.execution_config or {},
            'trade_simulator_config': s.trade_simulator_config or {},
        }) for s in scenarios)
    # Spans ALL scenarios, by the same rule and for the same reason as `param_hash`.
    profile_hash = (operational[0] if len(set(operational)) == 1
                    else generate_config_fingerprint({'per_scenario': operational}))
    # Reported, when unreadable, in the run's summary log — the file an operator opens first,
    # and the same one the live side writes to.
    code_identity, rendered_config_id = _read_header_identity(
        run_id, scenario_set.logger.get_log_dir(), scenario_set.printed_summary_logger)
    decision_version, worker_versions = _versions_from_identity(code_identity, strategy_config)
    # Cheap by now: the code identity captured at the start already paid this repository's
    # `git status`, and the read is cached per process (§42). Only the BRANCH still comes from
    # here — the commit is the header's (`_framework_commit`).
    git = get_git_info()
    git_commit = _framework_commit(code_identity, git)
    status, error = _run_status(warnings_errors_report)

    return RunProvenance(
        param_hash=param_hash,
        profile_hash=profile_hash,
        status=status,
        error=error,
        run_id=run_id,
        run_timestamp=scenario_set.run_timestamp,
        scenario_set_name=scenario_set.scenario_set_name,
        app_version=AppConfigManager().get_version(),
        git_commit=git_commit,
        git_branch=_framework_branch(code_identity, git, git_commit),
        git_dirty=_is_dirty(code_identity),
        decision_logic_type=strategy_config.get('decision_logic_type', ''),
        decision_version=decision_version,
        worker_versions=worker_versions,
        strategy_config_json=json.dumps(strategy_config, sort_keys=True),
        symbols=sorted({s.symbol for s in scenarios}),
        data_broker_type=','.join(sorted({s.data_broker_type for s in scenarios})),
        sweep_id=sweep_context.sweep_id if sweep_context else None,
        sweep_params=sweep_context.sweep_params if sweep_context else None,
        sweep_objective=sweep_context.objective if sweep_context else None,
        sweep_maximize=sweep_context.maximize if sweep_context else None,
        # One when nobody swept this run — the run WAS the only candidate. The live builder
        # below leaves the same default for the same reason, and neither writes an empty value:
        # "not swept" is an answer, "no field" is the absence of one.
        trial_count=sweep_context.trial_count if sweep_context else 1,
        run_type=RunAxes.of_backtest().run_type,
        # A backtest simulates every fill — the header's answer for every simulation run, taken
        # from the one place the header and the composite key take it from.
        orders_to=RunAxes.of_backtest().orders_to,
        # What every scenario ran with, and the broker configurations they traded under — on
        # every row, so a ledger row names its configuration without its run directory (#476)
        rendered_config_id=rendered_config_id,
        broker_config_id=','.join(sorted(
            {info.broker_config.get_frozen_config_id()
             for info in batch_execution_summary.broker_scenario_map.values()} - {''})),
        **consumption_record(scenarios),
        **_run_counts(warnings_errors_report),
    )


def build_run_provenance_from_session(
    config: AutoTraderConfig,
    run_id: str,
    run_timestamp: datetime,
    warnings_errors_report: Optional[WarningsErrorsReport] = None,
    deployment_id: str = '',
    *,
    run_dir: Optional[Path],
    logger: AbstractLogger,
    replayed_scenario: Optional[SingleScenario] = None,
    broker_config_id: str = '',
    exclusivity_violated_at: Optional[str] = None,
) -> RunProvenance:
    """
    Build an AutoTrader session's provenance bundle for the results ledger.

    The AutoTrader counterpart to build_run_provenance: the profile's strategy_config has the same
    shape as a sim scenario's, so the param_hash + component versions are directly comparable
    to the backtest. An AutoTrader session is never swept (sweep tagging stays None); an emergency
    (total failure) → ledger status 'error'.

    Args:
        config: The autotrader profile config (strategy_config + name + symbol + broker)
        run_id: The session this provenance describes — the minted id, never
            derived from the directory name: identity is a field, not a path (#475)
        run_timestamp: The session start (UTC)
        warnings_errors_report: The session's warnings/errors report — a total failure
            (emergency) decides status 'error'; None → 'ok'
        deployment_id: The resolved deployment, '' when the session stands alone (#497)
        run_dir: The session's run directory, where its header was written at the start —
            required, because the run index that could also name it is derived and
            deletable (§44); None when the session has no run directory, which reads as unknown
        logger: The session's own logger — where an unreadable header is reported, so the
            operator finds it beside the session instead of only in the global log
        replayed_scenario: A mock session's scenario after the mount filled what it read. Its
            consumption is recorded exactly as a backtest's; None for a live-adapter session
        broker_config_id: The run-config store id the session froze its broker configuration
            under at its start (#547); '' where it was not frozen
        exclusivity_violated_at: When the session's start found the account's declared
            exclusivity false on its instrument (#499); None when it found nothing

    Returns:
        The provenance bundle
    """
    strategy_config = config.strategy_config or {}
    code_identity, rendered_config_id = _read_header_identity(run_id, run_dir, logger)
    decision_version, worker_versions = _versions_from_identity(code_identity, strategy_config)
    git = get_git_info()
    git_commit = _framework_commit(code_identity, git)
    status, error = _run_status(warnings_errors_report)

    return RunProvenance(
        param_hash=generate_config_fingerprint(strategy_config),
        status=status,
        error=error,
        run_id=run_id,
        run_timestamp=run_timestamp,
        scenario_set_name=config.get_unit_name(),
        app_version=AppConfigManager().get_version(),
        git_commit=git_commit,
        git_branch=_framework_branch(code_identity, git, git_commit),
        git_dirty=_is_dirty(code_identity),
        decision_logic_type=strategy_config.get('decision_logic_type', ''),
        decision_version=decision_version,
        worker_versions=worker_versions,
        strategy_config_json=json.dumps(strategy_config, sort_keys=True),
        symbols=[config.symbol],
        data_broker_type=config.get_data_broker_type(),
        # A mock session REPLAYS the archive, so it records what it read exactly as a backtest
        # does. It used to be stamped as a stream like every AutoTrader session, which recorded
        # "a socket, nothing read" for sessions that had read tick files. Its `price_bases` is
        # therefore MEASURED like a backtest's: the stamps of the bar files the shared mount
        # read for its workers' warmup. Empty means no worker needed bars — never "not
        # recorded", because the warmup bars travel through the same mount as a backtest's
        # (`AutotraderWarmupPreparator._bars_from_package`), not past it.
        **(consumption_record([replayed_scenario]) if replayed_scenario is not None else {
            # A live-adapter session consumes a socket, not an archive, so the consumption
            # record is empty and `input_plane` is what says that on purpose rather than by
            # omission.
            'input_plane': 'stream',
            # The ONE exception to that emptiness, and the one place config is the right
            # source: such a session renders its bars at runtime from `tick.price`, so there is
            # no file to carry a stamp and nothing can be out of date with the declaration.
            # Leaving it blank would defeat the field — the parity proof has to compare the
            # live session's price basis against the backtest's, and `input_plane='stream'` is
            # what tells a reader this one is DECLARED rather than measured.
            'price_bases': MarketConfigManager().get_price_formation(config.broker_type).value,
        }),
        deployment_id=deployment_id,
        bot_id=config.bot_id,
        profile_hash=_profile_fingerprint(config),
        run_type=RUN_TYPE_AUTOTRADER,
        # The same resolution the header was stamped with at the start, so the two agree.
        orders_to=resolve_orders_to(config),
        exclusivity_violated_at=exclusivity_violated_at,
        # What the session runs with, and the broker configuration it froze at its start — on
        # every row, so a session killed on day 29 still names both in the rows it left (#476)
        rendered_config_id=rendered_config_id,
        broker_config_id=broker_config_id,
        # Which code the session started on, so that its deployment can compare two sessions; a
        # backtest leaves it None, because it has no sessions to compare
        code_stand=_code_stand(code_identity),
        **_run_counts(warnings_errors_report),
    )


def _profile_fingerprint(config: AutoTraderConfig) -> str:
    """
    Fingerprint the OPERATIONAL half of a live profile — everything `param_hash` does not cover.

    Two hashes rather than one wide one, because they answer two questions and a value that
    answers both answers neither. `param_hash` covers `strategy_config` and is what #512
    compares a backtest against — widening it would make a raised stop level read as a
    different strategy and put the run beyond comparison for no reason. This one covers the
    rest: the safety thresholds, the order guard, the execution and tick-source settings, the
    capital declaration. Those change what a session DOES without changing what it decides,
    and a reader asking "why did the breaker not fire on day 19" is asking about exactly them.

    Derived from the loaded config rather than the file, so a value the loader resolved is
    fingerprinted as resolved. Where the configuration came from is excluded before anything is
    projected (`AutoTraderConfig.SOURCE_PROVENANCE`): where the profile sits on disk, or which
    layer set a value, is not a property of the run.

    Args:
        config: The loaded profile

    Returns:
        SHA256 hex digest over the operational sections
    """
    blocks = {field.name: to_plain(getattr(config, field.name)) for field in fields(config)
              if field.name not in AutoTraderConfig.SOURCE_PROVENANCE}
    return generate_config_fingerprint(operational_blocks(blocks))


def operational_blocks(blocks: Dict[str, Any]) -> Dict[str, Any]:
    """
    The operational half of a profile's blocks — the one projection `profile_hash` is made over, so
    the hash a run recorded can be recomputed from the blocks of the document it froze.

    Args:
        blocks: A profile's blocks by name, as plain values

    Returns:
        The blocks `profile_hash` covers, a deployment's named backtest left out
    """
    operational = {name: value for name, value in blocks.items()
                   if name not in _NON_OPERATIONAL_FIELDS}
    deployment = operational.get('deployment')
    if isinstance(deployment, dict):
        operational['deployment'] = {name: value for name, value in deployment.items()
                                     if name not in _NON_OPERATIONAL_DEPLOYMENT_FIELDS}
    return operational


# What `profile_hash` deliberately leaves out. `strategy_config` belongs to `param_hash`
# and must not be counted twice — that is the whole point of having two. The rest are the
# run's own identity rather than its configuration: a renamed profile or a moved file is not
# an operational change, and neither is what the session is for (#576) or whose carry-over it
# continues (#358) — declaring either would otherwise mark a deployment's next session
# `operation_changed`.
_NON_OPERATIONAL_FIELDS = AutoTraderConfig.SOURCE_PROVENANCE | frozenset({
    'strategy_config', 'profile_name', 'symbol', 'broker_type', 'scenario_settings',
    'run_purpose', 'carry_over_from',
})

# The same inside the deployment block: the backtest a profile names (#628) changes nothing its
# sessions do, so naming another must not mark the deployment `operation_changed`, and a profile
# that names none hashes as it did before the field existed.
_NON_OPERATIONAL_DEPLOYMENT_FIELDS = frozenset({'tested_by'})


def consumption_record(scenarios: List[SingleScenario]) -> Dict[str, Any]:
    """
    What the scenarios of one run actually read, flattened to a ledger row.

    Public because the benchmark certificate needs the same answer: a certificate records
    which CODE produced it and had no way to say which DATA it read, so one over development
    ticks looked identical to one over production ticks. Two derivations of that would be the
    pair §19 exists to prevent — and the second one would be the copy nobody updates.

    Reads the per-scenario lists the mount already fills — the same seam
    `data_format_version` has travelled since #520 — rather than resolving anything again.
    Resolving here would report today's registry against files imported under an older one,
    which is the mistake the whole provenance contract is built to avoid.

    The distinct values say WHAT was read; the two counts say how much, which the joined
    strings cannot because they collapse multiplicity. Both are needed: "this run read
    production data" and "this run read 3 development files out of 41" are different answers.

    `unstamped_input_files` counts the files whose origin no stamp attests — evidence grade
    other than `stamped` — whatever their class (decision 5 of #561, built with #647). Ledger
    rows of logic version 21 and older counted files that were not production-and-stamped,
    so every stamped external file counted there; the row's `logic_version` says which.

    Args:
        scenarios: The run's scenarios, after the mount filled their input lists

    Returns:
        The consumption fields of `RunProvenance`, ready to splat into its constructor
    """
    versions: List[str] = []
    clock_rules: List[str] = []
    classes: List[str] = []
    grades: List[str] = []
    bases: List[str] = []
    warmup_timeframes: List[str] = []
    for scenario in scenarios:
        versions.extend(scenario.data_format_versions)
        # A file whose header states no rule adds nothing: an empty joined value then means
        # "no file read stated a rule", never a rule of its own
        clock_rules.extend(rule for rule in scenario.server_clock_rules if rule)
        classes.extend(scenario.origin_classes)
        grades.extend(scenario.origin_evidence_grades)
        bases.extend(scenario.price_bases)
        warmup_timeframes.extend(scenario.external_warmup_timeframes)

    unstamped = sum(1 for evidence in grades if evidence != OriginEvidence.STAMPED.value)

    return {
        'input_plane': 'archive',
        'data_format_versions': joined_distinct(versions),
        'server_clock_rules': joined_distinct(clock_rules),
        'data_origin_classes': joined_distinct(classes),
        'data_origin_evidence_grades': joined_distinct(grades),
        'input_files': len(classes),
        'unstamped_input_files': unstamped,
        # Counted separately from `input_files` on purpose: the basis comes from the BAR
        # files and the file count from ticks plus signals, so one is not a subset of the
        # other and a shared count would describe neither.
        'price_bases': joined_distinct(bases),
        'features_beyond_venue': joined_distinct(
            [feature.value for scenario in scenarios
             for feature in scenario.features_beyond_venue]),
        # Counted over the bar files like the price basis, not over the input files: a warmup
        # reaches back through bars, and the ticks a run trades on are what admission guards
        'external_warmup_timeframes': joined_distinct(warmup_timeframes),
    }


def _run_counts(report: Optional[WarningsErrorsReport]) -> Dict[str, Any]:
    """
    The run's outcome and channel counts, as the warnings-errors report counted them.

    Read from the outcome rather than re-counted from the rows: the two pipelines shape their
    warning rows differently, and the report is where both were counted the same way.

    Args:
        report: The run's warnings/errors report (None → nothing counted)

    Returns:
        The four RunProvenance fields, None throughout when there is no report
    """
    if report is None:
        return {'run_outcome': None, 'error_count': None,
                'warning_count': None, 'log_warning_count': None,
                'total_units': None, 'failed_count': None}
    outcome = report.outcome
    return {'run_outcome': outcome.run_outcome,
            'error_count': outcome.error_count,
            'warning_count': outcome.warning_count,
            'log_warning_count': outcome.log_warning_count,
            'total_units': outcome.total_units,
            'failed_count': outcome.failed_count}


def _run_status(report: Optional[WarningsErrorsReport]) -> Tuple[str, Optional[str]]:
    """
    Map the canonical run outcome to the ledger (status, error).

    Error-flag only a TOTAL failure (every unit failed — e.g. an out-of-range parameter
    combination); a partial / hybrid run keeps its usable data ('ok'). Reuses the
    `WarningsErrorsOutcome` the executive headline reads — no re-scan.

    Args:
        report: The run's warnings/errors report (None → 'ok')

    Returns:
        (status, error) — ('error', reason) on a total failure, else ('ok', None)
    """
    if report is None:
        return 'ok', None
    outcome = report.outcome
    if outcome.failed_count == 0 or outcome.failed_count < outcome.total_units:
        return 'ok', None
    reasons = [f'{e.name}: {e.error_message or e.error_type}'
               for e in report.errors if e.error_message or e.error_type]
    return 'error', '; '.join(reasons) if reasons else (
        outcome.first_failure_error or 'run produced no usable data')


def _read_header_identity(run_id: str, run_dir: Optional[Path],
                          logger: AbstractLogger) -> Tuple[Optional[CodeIdentity], str]:
    """
    The code identity a run recorded in its header at its start (#551), and the rendered
    configuration the header names (#547) — both from one read of the header.

    Which runs reach the ledger decides what "missing" means here, and it was checked rather than
    assumed: both report coordinators write into the run directory the header was written into,
    a simulation always captures a code identity when it is commissioned to report — and only
    such a run is given a report coordinator — and an AutoTrader session always captures one. So a
    header without one is either a run whose header could not be read, or a caller that built
    provenance for a run nobody started (a unit test). Both are UNKNOWN, and are said to be.

    Said in the run's OWN log, because the ledger row cannot say it: its `git_dirty` then reads
    True and its versions empty, which a reader cannot tell apart from a dirty tree and a
    component that declares no version. The line is what tells them apart.

    Args:
        run_id: The run the provenance describes
        run_dir: Its directory, as the caller holds it; None when the run has none
        logger: The run's own logger

    Returns:
        The recorded code identity — None when the header is missing, unreadable, belongs to
        another run, or carries none — and the rendered configuration's id, '' on the same
        terms or where the header names none
    """
    consequence = ('— the ledger row records it as UNKNOWN: git_dirty True, no component versions '
                   'and a code stand without a commit, which here mean "not recorded", not "dirty" '
                   'or "undeclared"')
    if run_dir is None:
        logger.warning(f'⚠️ Ledger provenance: run {run_id} has no run directory, so no header '
                       f'names its code {consequence}')
        return None, ''
    try:
        header = RunDirReader(Path(run_dir)).read_header()
    except (OSError, ValueError) as error:
        logger.warning(f'⚠️ Ledger provenance: the header of run {run_id} could not be read '
                       f'({error}) {consequence}')
        return None, ''
    if header.run_id != run_id:
        logger.warning(f'⚠️ Ledger provenance: the header in {run_dir} carries no code identity '
                       f'for run {run_id} {consequence}')
        return None, ''
    if header.code_identity is None:
        logger.warning(f'⚠️ Ledger provenance: the header in {run_dir} carries no code identity '
                       f'for run {run_id} {consequence}')
    return header.code_identity, header.rendered_config_id


def _framework_commit(code_identity: Optional[CodeIdentity],
                      git: Optional[GitInfo]) -> Optional[str]:
    """
    The ledger's `git_commit`: this repository's commit as the header's code identity recorded it.

    One derivation of the fact (#551): the header's commit, its code identity and the ledger row
    all name the repository the code is imported FROM (`get_framework_root`), and the ledger
    takes the value the header already holds instead of reading git a second time. The live read
    is only the fallback for a run whose header could not say.

    Args:
        code_identity: The run's recorded code identity, or None when unknown
        git: The process's git read, or None when git could not answer

    Returns:
        The short commit hash, or None when neither source knows it
    """
    if code_identity is not None:
        # A recorded identity is the answer even where its commit is unknown: a missing commit
        # stays missing rather than being filled from a second, later read.
        return code_identity.framework.commit if code_identity.framework is not None else None
    return git.commit if git else None


def _framework_branch(code_identity: Optional[CodeIdentity], git: Optional[GitInfo],
                      git_commit: Optional[str]) -> Optional[str]:
    """
    The ledger's `git_branch` — the branch checked out at CAPTURE, beside the commit it belongs to.

    Taken from the header's code identity, which read it in the same breath as the commit. A live
    session writes this row at its END; a branch read then would describe whatever is checked out
    after thirty days, paired with the commit the session started from. Only a run without a
    recorded identity falls back to the process's read, and only where that read names the same
    commit the row records.

    Args:
        code_identity: The run's recorded code identity, or None when unknown
        git: The process's git read, or None when git could not answer
        git_commit: The commit the row records

    Returns:
        The branch name, or None
    """
    if code_identity is not None:
        return code_identity.framework.branch if code_identity.framework is not None else None
    if git is None or git.commit != git_commit:
        return None
    return git.branch


def _versions_from_identity(code_identity: Optional[CodeIdentity],
                            strategy_config: Dict) -> Tuple[str, Dict[str, str]]:
    """
    The decision and worker versions of ONE strategy_config, as its components were resolved.

    Filtered to the given config because the code identity spans every scenario of a run while
    the ledger's version columns describe the config its snapshot records. A component the
    factories could not resolve carries no source path and is left out, exactly as a failed
    resolution used to leave it out.

    Args:
        code_identity: The run's recorded code identity, or None when unknown
        strategy_config: The strategy_config the ledger row's snapshot records

    Returns:
        (decision version, worker instance name → version); empty when unknown
    """
    if code_identity is None:
        return '', {}
    decision_type = strategy_config.get('decision_logic_type', '')
    worker_types = strategy_config.get('worker_instances', {})
    decision_version = ''
    worker_versions: Dict[str, str] = {}
    for component in code_identity.components:
        if component.source_path is None:
            continue
        if component.role is ComponentRole.DECISION and component.type == decision_type:
            decision_version = component.version
        elif (component.role is ComponentRole.WORKER
              and worker_types.get(component.name) == component.type):
            worker_versions[component.name] = component.version
    return decision_version, worker_versions


def _is_dirty(code_identity: Optional[CodeIdentity]) -> bool:
    """
    The ledger's `git_dirty`: whether the code that ran cannot be reproduced from commits alone.

    Wider than it used to be (#551), and on purpose. It covered only this repository, so a run of
    a strategy living in an uncommitted algo repository read as clean. It now covers every
    repository a component came from, and an UNKNOWN state counts as dirty, because nothing says
    it was clean — the old default of `False` for "git could not answer" claimed exactly that.

    Args:
        code_identity: The run's recorded code identity, or None when unknown

    Returns:
        True when any repository was dirty, unversioned or unreadable, or nothing was recorded
    """
    if code_identity is None:
        return True
    return code_identity.is_dirty()


def _code_stand(code_identity: Optional[CodeIdentity]) -> CodeStand:
    """
    The ledger's `code_stand`: which code a session started on, from its header's code identity.

    Never from git, not even as the fallback `git_commit` has: this row is written long after the
    start, and what is checked out by then is not what ran. A session whose identity nobody can
    read still gets a stand, this repository with no commit: an EMPTY column means the row
    predates it, and a session whose code nobody can name must not read as no change.

    Args:
        code_identity: The run's recorded code identity, or None when unknown

    Returns:
        This repository's stand first, then every other repository's
    """
    if code_identity is None:
        return CodeStand(repositories=[_repository_stand(FRAMEWORK_REPOSITORY, None)])
    return CodeStand(repositories=[
        _repository_stand(FRAMEWORK_REPOSITORY, code_identity.framework),
        *(_repository_stand(state.root, state) for state in code_identity.repositories),
    ])


def _repository_stand(repository: str, state: Optional[RepositoryState]) -> RepositoryStand:
    """
    One repository's entry in a code stand.

    Args:
        repository: How the stand names it
        state: Its recorded state, None when nothing was recorded

    Returns:
        The entry; its commit is the history's prefix where the history was read, the recorded
        short hash otherwise, None when unreadable. Dirty unless it is exactly one known commit
    """
    if state is None:
        return RepositoryStand(repository=repository, dirty=True)
    return RepositoryStand(
        repository=repository,
        commit=state.recent_commits[0] if state.recent_commits else state.commit,
        dirty=not state.is_committed(),
        diff_hash=state.diff_hash,
        subject=state.commit_subject,
        recent_commits=state.recent_commits,
    )
