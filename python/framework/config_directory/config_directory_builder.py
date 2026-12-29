"""
FiniexTestingIDE - Config Directory Builder (#554)

Reads ONE configuration file into a directory row — from its raw JSON, never through the loader.

Why not the loader: the loader validates, merges the app-config cascade, creates directories and
logs, and a listing must do none of that — it is read on every page load and a file being edited
is broken for minutes at a time. So this reads what a file DECLARES and says so honestly: a row is
`readable` or `unreadable`, never "valid". Validation stays where it has always been, at run start.

What it shares with the loader it shares by calling the same code rather than by restating it: the
per-scenario strategy cascade (`BacktestCascade.merge_strategy_config`), so the decision logic and the
workers a row names are the ones a run would resolve; and the checks one file can be held to by itself
(`config_file_validator`), so a row names what the loader would refuse (#674).
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from python.configuration.cascade.backtest_cascade import BacktestCascade
from python.configuration.config_name_resolver import configuration_name
from python.configuration.market_config_manager import MarketConfigManager
from python.framework.constants.scenario_set_constants import VARIANT_KIND_KEY, VARIANT_MARKER
from python.framework.exceptions.config_conflict_errors import ConfigConflictError
from python.framework.types.api.directory_types import (
    ConfigConflict,
    DirectoryRow,
    DirectoryScenario,
)
from python.framework.types.autotrader_types.autotrader_config_types import AutoTraderConfig
from python.framework.types.config_directory_types import (
    ConfigKind,
    ConfigOrigin,
    ConfigReadStatus,
    DiscoveredConfigFile,
)
from python.framework.types.config_types.config_variant_types import VariantKind
from python.framework.utils.declared_purpose_utils import read_declared_purpose
from python.framework.validators.config_file_validator import (
    is_sweep_spec,
    profile_conflicts,
    read_stress_variant,
    scenario_set_conflicts,
)

# The key that makes a JSON file a scenario set — the one the scenario-set finder always used.
SCENARIO_SET_MARKER = 'scenario_set_name'
# The keys that make one an AutoTrader profile — the rule the bot-id collision check applies.
PROFILE_MARKERS = frozenset({'symbol', 'broker_type', 'strategy_config'})

# What a broker the market configuration does not know is shown as — a row, never a crash.
UNKNOWN_MARKET_TYPE = 'unknown'

# The adapter a profile runs when it names none — the AutoTrader loader's own default.
_DEFAULT_ADAPTER_TYPE = 'mock'

MarketTypeOf = Callable[[str], str]


class ConfigFileUnreadable(Exception):
    """A file that carries a marker but cannot be read as the configuration it claims to be."""


def market_type_lookup() -> MarketTypeOf:
    """
    A memoized broker → market type lookup that answers `unknown` instead of raising.

    Returns:
        The lookup
    """
    market_config = MarketConfigManager()
    known: Dict[str, str] = {}

    def lookup(broker_type: str) -> str:
        if broker_type not in known:
            try:
                known[broker_type] = market_config.get_market_type(broker_type).value
            except (ValueError, KeyError):
                known[broker_type] = UNKNOWN_MARKET_TYPE
        return known[broker_type]

    return lookup


def read_config_file(candidate: DiscoveredConfigFile, market_type_of: MarketTypeOf) -> DirectoryRow:
    """
    What one file declares, as a directory row without its run figures.

    Args:
        candidate: The file, as the walk found it
        market_type_of: Broker type → market type

    Returns:
        The row; `not_a_config` for JSON carrying no marker and for a sweep spec, `unreadable` with
        the reason for a file that cannot be parsed or has a marker with the wrong shape. A variant's
        row holds what its own file says, its base as the file names it — `config_variant_rows` reads
        the base
    """
    base = dict(configuration_name=configuration_name(candidate.path), config_origin=candidate.origin,
                modified_at=_changed_at(candidate.mtime))
    try:
        data = _load(candidate.path)
        if not isinstance(data, dict):
            return DirectoryRow(read_status=ConfigReadStatus.NOT_A_CONFIG, **base)
        user_owned = candidate.origin is not ConfigOrigin.CONFIGS
        # Asked first, as the loader does: a file naming a base is a variant whatever else it holds
        if VARIANT_MARKER in data:
            # A sweep's runs are runs of its base: its row would count none, ever
            if is_sweep_spec(data):
                return DirectoryRow(read_status=ConfigReadStatus.NOT_A_CONFIG, **base)
            return DirectoryRow(read_status=ConfigReadStatus.READABLE, kind=ConfigKind.SCENARIO_SET,
                                **base, **_variant_fields(data, candidate.path))
        if SCENARIO_SET_MARKER in data:
            return DirectoryRow(read_status=ConfigReadStatus.READABLE, kind=ConfigKind.SCENARIO_SET,
                                **base, **_scenario_set_fields(data, market_type_of),
                                config_conflicts=scenario_set_conflicts(data, candidate.path.name),
                                **_declared_fields(data, candidate.path.name, user_owned))
        if PROFILE_MARKERS <= data.keys():
            return DirectoryRow(read_status=ConfigReadStatus.READABLE,
                                kind=ConfigKind.AUTOTRADER_PROFILE,
                                **base, **_profile_fields(data, market_type_of),
                                config_conflicts=profile_conflicts(data),
                                **_declared_fields(data, candidate.path.name, user_owned))
        return DirectoryRow(read_status=ConfigReadStatus.NOT_A_CONFIG, **base)
    except ConfigFileUnreadable as error:
        return DirectoryRow(read_status=ConfigReadStatus.UNREADABLE, reason=str(error), **base)


def config_kind_of(path: Path) -> Optional[ConfigKind]:
    """
    Whether a file is a scenario set or a profile, by their markers. A variant is neither: it names a
    set, and the directory lists it as one because the scenario-set run starts it.

    Args:
        path: The file

    Returns:
        Its kind, or None for a file that does not parse, carries neither marker or names a base
    """
    try:
        data = _load(path)
    except ConfigFileUnreadable:
        return None
    if not isinstance(data, dict) or VARIANT_MARKER in data:
        return None
    if SCENARIO_SET_MARKER in data:
        return ConfigKind.SCENARIO_SET
    if PROFILE_MARKERS <= data.keys():
        return ConfigKind.AUTOTRADER_PROFILE
    return None


def variant_kind_of(path: Path) -> Optional[VariantKind]:
    """
    Which kind of variant a file is (#674): a file naming a base scenario set is a variant, of the
    kind it declares, and a sweep where it declares none — a sweep spec has always named its base
    and never a kind.

    Args:
        path: The file

    Returns:
        Its kind, or None for a file that does not parse, names no base or declares an unknown kind
    """
    try:
        data = _load(path)
    except ConfigFileUnreadable:
        return None
    if not isinstance(data, dict) or VARIANT_MARKER not in data:
        return None
    declared = data.get(VARIANT_KIND_KEY)
    if declared is None:
        return VariantKind.SWEEP
    try:
        return VariantKind(declared)
    except ValueError:
        return None


def names_a_base(path: Path) -> bool:
    """
    Whether a file names a base scenario set, and so is a variant whatever kind it declares (#674) —
    a kind nobody declared included, which `variant_kind_of` cannot name.

    Args:
        path: The file

    Returns:
        True for a file that parses and carries the variant marker
    """
    try:
        data = _load(path)
    except ConfigFileUnreadable:
        return False
    return isinstance(data, dict) and VARIANT_MARKER in data


def read_scenarios(path: Path, market_type_of: MarketTypeOf) -> List[DirectoryScenario]:
    """
    A scenario set's scenarios, read fresh from its file, each after the strategy cascade.

    Args:
        path: The scenario set file
        market_type_of: Broker type → market type

    Returns:
        One entry per scenario the file names, disabled ones included; empty when the file is
        not a readable scenario set
    """
    try:
        data = _load(path)
        if not isinstance(data, dict) or SCENARIO_SET_MARKER not in data or VARIANT_MARKER in data:
            return []
        global_strategy, scenarios = _scenario_parts(data)
    except ConfigFileUnreadable:
        return []
    entries = []
    for scenario, strategy in ((s, _merged_strategy(global_strategy, s)) for s in scenarios):
        data_broker_type = _text(scenario.get('data_broker_type'))
        max_ticks = scenario.get('max_ticks')
        entries.append(DirectoryScenario(
            name=_text(scenario.get('scenario_name')),
            symbol=_text(scenario.get('symbol')),
            data_broker_type=data_broker_type,
            market_type=market_type_of(data_broker_type) if data_broker_type else None,
            start=_text(scenario.get('start_date')),
            end=_text(scenario.get('end_date')),
            max_ticks=max_ticks if isinstance(max_ticks, int) else None,
            enabled=bool(scenario.get('enabled', True)),
            decision_logic=_text(strategy.get('decision_logic_type')),
        ))
    return entries


def _variant_fields(data: Dict[str, Any], path: Path) -> Dict[str, Any]:
    """
    The row fields a stress variant's own file declares — what it runs is its base's to say.

    Args:
        data: The parsed file
        path: The file

    Returns:
        The fields; for a file the loader would refuse, the refusal and no kind and no base, unless
        the file still names them
    """
    fields: Dict[str, Any] = dict(name=path.stem, config_description=_description(data))
    try:
        fields['variant_kind'] = read_stress_variant(data, path.name).variant_kind
    except ConfigConflictError as error:
        fields['config_conflicts'] = [ConfigConflict(conflict_id=error.conflict_id, message=str(error))]
        if data.get(VARIANT_KIND_KEY) == VariantKind.STRESS_VARIANT.value:
            fields['variant_kind'] = VariantKind.STRESS_VARIANT
    if isinstance(data[VARIANT_MARKER], str):
        fields['base_configuration_name'] = data[VARIANT_MARKER]
    return fields


def _scenario_set_fields(data: Dict[str, Any], market_type_of: MarketTypeOf) -> Dict[str, Any]:
    """
    The row fields a scenario set declares.

    Args:
        data: The parsed file
        market_type_of: Broker type → market type

    Returns:
        The fields, computed over the ENABLED scenarios — the ones a run would execute
    """
    name = data[SCENARIO_SET_MARKER]
    if not isinstance(name, str):
        raise ConfigFileUnreadable(f'`{SCENARIO_SET_MARKER}` is not a string')
    global_strategy, scenarios = _scenario_parts(data)
    enabled = [scenario for scenario in scenarios if scenario.get('enabled', True)]
    strategies = [_merged_strategy(global_strategy, scenario) for scenario in enabled]
    data_broker_types = _distinct(scenario.get('data_broker_type') for scenario in enabled)
    return dict(
        name=_text(name),
        scenarios_declared=len(scenarios),
        scenarios_enabled=len(enabled),
        symbols=_distinct(scenario.get('symbol') for scenario in enabled),
        data_broker_types=data_broker_types,
        market_types=_distinct(market_type_of(broker) for broker in data_broker_types),
        decision_logics=_distinct(strategy.get('decision_logic_type') for strategy in strategies),
        workers=_distinct(worker for strategy in strategies
                          for worker in _worker_types(strategy)),
    )


def _profile_fields(data: Dict[str, Any], market_type_of: MarketTypeOf) -> Dict[str, Any]:
    """
    The row fields an AutoTrader profile declares — one unit, the session.

    Args:
        data: The parsed file
        market_type_of: Broker type → market type

    Returns:
        The fields
    """
    strategy = data['strategy_config']
    if not isinstance(strategy, dict):
        raise ConfigFileUnreadable('`strategy_config` is not an object')
    symbol, broker_type = data['symbol'], data['broker_type']
    if not isinstance(symbol, str) or not isinstance(broker_type, str):
        raise ConfigFileUnreadable('`symbol` and `broker_type` must be strings')
    dry_run = data.get('dry_run')
    settings = data.get('scenario_settings')
    declared = settings.get('data_broker_type') if isinstance(settings, dict) else ''
    data_broker_type = AutoTraderConfig.resolve_data_broker_type(
        broker_type, declared if isinstance(declared, str) else '')
    return dict(
        name=_text(data.get('profile_name')),
        scenarios_declared=1,
        scenarios_enabled=1,
        symbols=[symbol],
        data_broker_types=[data_broker_type],
        market_types=[market_type_of(data_broker_type)],
        decision_logics=_distinct([strategy.get('decision_logic_type')]),
        workers=_distinct(_worker_types(strategy)),
        bot_id=_text(data.get('bot_id')),
        adapter_type=_text(data.get('adapter_type')) or _DEFAULT_ADAPTER_TYPE,
        dry_run_declared=dry_run if isinstance(dry_run, bool) else None,
    )


def _declared_fields(data: Dict[str, Any], file_name: str, user_owned: bool) -> Dict[str, Any]:
    """
    What a file declares about itself (#576), for either kind — read by the loaders' own reader.

    Args:
        data: The parsed file
        file_name: Its name, carried into the reason of a refusal
        user_owned: Whether it lies outside `configs/`, where no purpose may be declared

    Returns:
        The row's `run_purpose` and `config_description`
    """
    try:
        run_purpose = read_declared_purpose(data, file_name, user_owned)
    except ValueError as error:
        # The same refusal a run would meet at its start; here it makes the row unreadable,
        # exactly like a marker with the wrong shape.
        raise ConfigFileUnreadable(str(error)) from None
    return dict(run_purpose=run_purpose, config_description=_description(data))


def _description(data: Dict[str, Any]) -> Optional[str]:
    """
    Why a configuration exists, as its file says.

    Args:
        data: The parsed file

    Returns:
        Its `description`, None when it has none
    """
    description = data.get('description')
    if description is not None and not isinstance(description, str):
        raise ConfigFileUnreadable('`description` is not a string')
    return description


def _scenario_parts(data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    A scenario set's global strategy and its scenarios, shape-checked.

    Args:
        data: The parsed file

    Returns:
        (global strategy_config, scenarios)
    """
    global_block = data.get('global') or {}
    if not isinstance(global_block, dict):
        raise ConfigFileUnreadable('`global` is not an object')
    global_strategy = global_block.get('strategy_config') or {}
    if not isinstance(global_strategy, dict):
        raise ConfigFileUnreadable('`global.strategy_config` is not an object')
    scenarios = data.get('scenarios', [])
    if not isinstance(scenarios, list) or not all(isinstance(s, dict) for s in scenarios):
        raise ConfigFileUnreadable('`scenarios` is not a list of objects')
    return global_strategy, scenarios


def _merged_strategy(global_strategy: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, Any]:
    """
    One scenario's strategy after the loader's own cascade.

    Args:
        global_strategy: The set's global strategy_config
        scenario: The scenario

    Returns:
        The merged strategy_config
    """
    override = scenario.get('strategy_config') or {}
    if not isinstance(override, dict):
        raise ConfigFileUnreadable(f"scenario '{scenario.get('scenario_name')}': `strategy_config` is "
                                   f'not an object')
    return BacktestCascade.merge_strategy_config(global_strategy, override).values


def _worker_types(strategy: Dict[str, Any]) -> List[str]:
    """
    The worker types a strategy instantiates.

    Args:
        strategy: A strategy_config

    Returns:
        The types named in its `worker_instances`
    """
    instances = strategy.get('worker_instances') or {}
    if not isinstance(instances, dict):
        raise ConfigFileUnreadable('`worker_instances` is not an object')
    return [worker for worker in instances.values() if isinstance(worker, str)]


def _load(path: Path) -> Any:
    """
    One file's JSON.

    Args:
        path: The file

    Returns:
        The parsed content
    """
    try:
        text = path.read_text(encoding='utf-8')
        content = json.loads(text)
        # Half of a character pair parses, and then no answer holding it can be sent
        if '\\ud' in text.lower():
            json.dumps(content, ensure_ascii=False).encode('utf-8')
        return content
    except json.JSONDecodeError as error:
        raise ConfigFileUnreadable(f'line {error.lineno}: {error.msg}') from error
    except OSError as error:
        # Its text names the file by its absolute path, and the reason is served
        raise ConfigFileUnreadable(error.strerror or type(error).__name__) from error
    except (ValueError, RecursionError) as error:
        # Bytes that are no text, half a character pair, a number of thousands of digits, brackets nested
        # without end
        raise ConfigFileUnreadable(str(error)) from error


def _distinct(values) -> List[str]:
    """
    The distinct non-empty strings among some values, sorted.

    Args:
        values: Any iterable

    Returns:
        The sorted distinct strings
    """
    return sorted({value for value in values if isinstance(value, str) and value})


def _text(value: Optional[Any]) -> Optional[str]:
    """
    A declared value as text.

    Args:
        value: The value

    Returns:
        Its string form; None when it is absent or an empty text
    """
    return None if value is None or value == '' else str(value)


def _changed_at(mtime: float) -> datetime:
    """
    When a file last changed.

    Args:
        mtime: Seconds since the epoch

    Returns:
        The instant, in UTC
    """
    return datetime.fromtimestamp(mtime, tz=timezone.utc)
