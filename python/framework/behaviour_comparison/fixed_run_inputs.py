"""
What a fixed backtest reads apart from the code of its stand, each as a digest (#641) — so a
checkpoint can say whether a run made today would read what the measured one read.

A file that comes with a commit belongs to the stand and is no input: a shipped default or a shipped
broker seed moves with the code that is being compared. An input is what the data home and the
machine hold beside it — the scenario set, the operator's overrides, the archive, the runtime broker
document, the interpreter and its packages. Data is digested by its ROWS: a file also says when it
was imported, and a comparison never decides on such a stamp.

An input that cannot be determined is None, never a digest of nothing: an index that cannot be read
answers with an empty selection, and an empty selection would equal the next one. A None counts as
moved, so what this list cannot say costs a rebuild and never a wrong answer. What it does not name
at all is caught one step later: a checkpoint alone never says that something differs, and says the
same only where every record of the new stand carries its digest.
"""

import hashlib
import json
import platform
from dataclasses import dataclass, field
from datetime import datetime
from importlib import metadata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import pandas as pd
import pyarrow.parquet as pq

from python.configuration.autotrader.kraken_config_fetcher import load_runtime_cache
from python.configuration.data_home import resolve_in_data_home, workspace_path
from python.configuration.market_config_manager import MarketConfigManager
from python.data_management.index.bars_index_manager import BarsIndexManager
from python.data_management.index.signal_index_manager import SignalIndexManager
from python.data_management.index.tick_index_manager import TickIndexManager
from python.framework.discoveries.spread_estimate.spread_estimate_cache import SpreadEstimateCache
from python.framework.types.config_types.market_config_types import ConfigMode
from python.framework.types.scenario_types.scenario_set_types import (
    LoadedScenarioConfig,
    SingleScenario,
)
from python.framework.utils.broker_document_utils import trading_content
from python.framework.utils.config_check_utils import without_meta_keys
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint
from python.framework.utils.time_utils import ensure_utc_aware
from python.scenario.scenario_config_loader import ScenarioConfigLoader
from python.scenario.scenario_set_freezer import freeze_named_set

# Where the shipped configuration lies in a code tree: a broker document below it comes with a commit
_SHIPPED_CONFIG_DIR = 'configs'

# One scenario's window; None where it ends after a number of ticks instead of at an instant
_Window = Optional[Tuple[datetime, datetime]]


@dataclass
class FixedRunInputs:
    """
    The inputs of one fixed backtest at one moment.

    Args:
        digests: Each input, as a sentence names it → its digest; None where it could not be determined
        rendered_config_id: The id of the scenario set as this tree renders it. A shipped default
            moves it too, so it is an identity to read, and never decides
    """
    digests: Dict[str, Optional[str]] = field(default_factory=dict)
    rendered_config_id: Optional[str] = None


def measure_fixed_run_inputs(scenario_set: Path) -> FixedRunInputs:
    """
    Every input a backtest of a scenario set reads, as it stands now. Reads only; no store is
    written.

    Args:
        scenario_set: The scenario set

    Returns:
        The inputs
    """
    loaded = ScenarioConfigLoader().load_config(str(scenario_set), freeze_base=False)
    frozen = freeze_named_set(loaded, write=False)
    digests: Dict[str, Optional[str]] = {'the scenario set': frozen.config_id}
    if loaded.variant is not None:
        digests['the base of the scenario set'] = loaded.variant.base_config_id
    digests.update(_overrides())
    digests.update(_market_data(loaded))
    digests.update(_broker_documents(loaded.scenarios))
    digests['the interpreter'] = platform.python_version()
    digests['the installed packages'] = generate_config_fingerprint({
        str(package.metadata['Name']): package.version for package in metadata.distributions()})
    return FixedRunInputs(digests=digests, rendered_config_id=frozen.rendered_config_id)


def moved_inputs(before: Dict[str, Optional[str]], now: Dict[str, Optional[str]]) -> List[str]:
    """
    The inputs two measurements do not agree on.

    Args:
        before: The earlier measurement
        now: The later one

    Returns:
        Their names: a digest that differs, an input only one of the two has, and one that either
        could not determine
    """
    names = list(before) + [name for name in now if name not in before]
    return [name for name in names
            if before.get(name) is None or before.get(name) != now.get(name)]


def _overrides() -> Dict[str, Optional[str]]:
    """
    The operator's configuration overrides, comments left out.

    Returns:
        One entry per JSON file that lies directly in the workspace; its credentials lie in a
        directory of their own and are never opened
    """
    workspace = Path(workspace_path())
    if not workspace.is_dir():
        return {}
    return {f'the override {path.name}': _json_digest(path)
            for path in sorted(workspace.glob('*.json'))}


def _market_data(loaded: LoadedScenarioConfig) -> Dict[str, Optional[str]]:
    """
    The archive rows the scenarios read: ticks, bars, signals and spread estimates.

    Args:
        loaded: The scenario set

    Returns:
        One entry per kind of data and source
    """
    windows: Dict[Tuple[str, str], List[_Window]] = {}
    signal_windows: Dict[Tuple[str, str], List[_Window]] = {}
    for scenario in loaded.scenarios:
        window = _window(scenario)
        windows.setdefault((scenario.data_broker_type, scenario.symbol), []).append(window)
        if scenario.data_sentiment_type:
            signal_windows.setdefault((scenario.data_sentiment_type, scenario.symbol),
                                      []).append(window)
    ticks = TickIndexManager()
    ticks.load_index()
    bars = BarsIndexManager()
    bars.load_index()
    spreads = SpreadEstimateCache(tick_index=ticks)
    found: Dict[str, Optional[str]] = {}
    for (broker_type, symbol), of_source in windows.items():
        source = f'{broker_type} {symbol}'
        found[f'the ticks of {source}'] = _files_digest(
            None if window is None else ticks.get_relevant_files(broker_type, symbol, *window)
            for window in of_source)
        found[f'the bars of {source}'] = _bars_digest(bars, broker_type, symbol, of_source)
        if spreads.has_source(broker_type, symbol):
            found[f'the spread estimates of {source}'] = _spread_digest(spreads, broker_type, symbol)
    if signal_windows:
        signals = SignalIndexManager()
        signals.load_index()
        for (sentiment_type, symbol), of_source in signal_windows.items():
            found[f'the signals of {sentiment_type} {symbol}'] = _files_digest(
                None if window is None
                else signals.get_relevant_files(sentiment_type, symbol, *window)
                for window in of_source)
    return found


def _window(scenario: SingleScenario) -> _Window:
    """
    The span a scenario reads.

    Args:
        scenario: The scenario

    Returns:
        Its start and end; None where it names no end — it ends after a number of ticks, and where
        that is only its run knows
    """
    if scenario.end_date is None:
        return None
    return ensure_utc_aware(scenario.start_date), ensure_utc_aware(scenario.end_date)


def _files_digest(selections: Iterable[Optional[List[Path]]]) -> Optional[str]:
    """
    The rows of the files several windows select.

    Args:
        selections: Each window's files; None for a window that names no end

    Returns:
        One digest over every selected file's rows, in path order; None where a window selects no
        file or names no end
    """
    paths: Set[Path] = set()
    for selection in selections:
        if not selection:
            return None
        paths.update(selection)
    digest = hashlib.sha256()
    for path in sorted(paths):
        if not _add_rows(digest, path, until=None):
            return None
    return digest.hexdigest()


def _bars_digest(index: BarsIndexManager, broker_type: str, symbol: str,
                 windows: List[_Window]) -> Optional[str]:
    """
    A symbol's bars up to the end of its last window, every timeframe: the warmup reads bars from
    before a window, and which timeframes it reads is the strategy's business.

    Args:
        index: The bar index
        broker_type: The broker
        symbol: The symbol
        windows: The scenarios' windows

    Returns:
        One digest over the rows; None where a window names no end or there are no bars
    """
    ends = [window[1] for window in windows if window is not None]
    timeframes = index.get_available_timeframes(broker_type, symbol)
    if len(ends) != len(windows) or not timeframes:
        return None
    digest = hashlib.sha256()
    for timeframe in timeframes:
        path = index.get_bar_file(broker_type, symbol, timeframe)
        digest.update(timeframe.encode('utf-8'))
        if path is None or not _add_rows(digest, path, until=max(ends)):
            return None
    return digest.hexdigest()


def _add_rows(digest: Any, path: Path, until: Optional[datetime]) -> bool:
    """
    One parquet file's columns and rows, added to a digest.

    Args:
        digest: The running digest
        path: The file
        until: The last `timestamp` that counts; None counts every row

    Returns:
        Whether the file could be read
    """
    try:
        # One file, not a dataset: partitions read from its directories' names would add columns
        rows = pq.ParquetFile(path).read().to_pandas()
    except (OSError, ValueError):
        return False
    if until is not None:
        rows = rows[pd.to_datetime(rows['timestamp'], utc=True) <= until]
    digest.update(json.dumps([[str(name), str(kind)] for name, kind in rows.dtypes.items()])
                  .encode('utf-8'))
    digest.update(pd.util.hash_pandas_object(rows, index=False).to_numpy().tobytes())
    return True


def _spread_digest(cache: SpreadEstimateCache, broker_type: str, symbol: str) -> Optional[str]:
    """
    The estimates a tick without a quote is priced from — of days before the window, so they are no
    part of the window's ticks.

    Args:
        cache: The estimates' cache
        broker_type: The broker
        symbol: The symbol, one with a file without a quote

    Returns:
        A digest over every day; None where the cache is out of date, because measuring it here
        would write it
    """
    if not cache.is_cache_valid(broker_type, symbol):
        return None
    days = cache.get_day_estimates(broker_type, symbol)
    return generate_config_fingerprint({day.day.isoformat(): repr(day) for day in days})


def _broker_documents(scenarios: List[SingleScenario]) -> Dict[str, Optional[str]]:
    """
    What the brokers' documents outside the commit trade with, the scenarios' symbols only.

    Args:
        scenarios: The scenarios; one that names a frozen document is left out — it names it by
            its content

    Returns:
        One entry per broker and document: a dynamic broker's runtime cache, and a broker file an
        override of the market configuration places outside the shipped configuration
    """
    market = MarketConfigManager()
    symbols: Dict[str, Set[str]] = {}
    for scenario in scenarios:
        if not scenario.broker_config_document:
            symbols.setdefault(scenario.data_broker_type, set()).add(scenario.symbol)
    found: Dict[str, Optional[str]] = {}
    for broker_type, traded in symbols.items():
        if market.get_config_mode(broker_type) is ConfigMode.DYNAMIC:
            try:
                found[f'the runtime broker document of {broker_type}'] = (
                    generate_config_fingerprint(trading_content(load_runtime_cache(broker_type),
                                                                traded)))
            except (OSError, ValueError):
                found[f'the runtime broker document of {broker_type}'] = None
        path = Path(market.get_broker_config_path(broker_type))
        if path.is_absolute() or path.parts[:1] != (_SHIPPED_CONFIG_DIR,):
            found[f'the broker file of {broker_type}'] = _json_digest(resolve_in_data_home(path))
    return found


def _json_digest(path: Path) -> Optional[str]:
    """
    One JSON file's values, its comments left out.

    Args:
        path: The file

    Returns:
        Their fingerprint; None where the file cannot be read
    """
    try:
        return generate_config_fingerprint(
            {'values': without_meta_keys(json.loads(path.read_text(encoding='utf-8')))})
    except (OSError, ValueError):
        return None
