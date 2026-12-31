"""
Collector Tick Exports for the Import Tests.

Builds a minimal valid JSON tick export as the collector writes it, writes it into a test
directory, and finds the tick Parquet files an import produced from it. Shared by the import
pipeline's tests and the parity tests that send the same ticks through the import.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from python.configuration.market_config_manager import MarketConfigManager
from python.data_management.index.tick_index_manager import TickIndexManager
from python.framework.utils.time_utils import server_clock_to_utc_ms


def build_minimal_tick_json(
    symbol: str = 'TESTUSD',
    broker: str = 'TestBroker',
    broker_type: str = 'kraken_spot',
    start_time: str = '2026.01.15 10:00:00',
    tick_count: int = 5,
    bid_start: float = 1.10000,
    ask_start: float = 1.10010,
    data_format_version: str = '1.2.0',
    broker_utc_offset_hours: int = 0,
    extra_metadata: Optional[Dict[str, Any]] = None,
    custom_ticks: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Build a minimal valid MQL5 JSON tick export for testing.

    Args:
        symbol: Symbol name
        broker: Broker display name
        broker_type: Broker type identifier (must exist in market_config.json)
        start_time: Start timestamp string
        tick_count: Number of synthetic ticks to generate
        bid_start: Starting bid price
        ask_start: Starting ask price
        data_format_version: MQL5 data format version
        broker_utc_offset_hours: Broker UTC offset
        extra_metadata: Additional metadata fields to merge
        custom_ticks: Override auto-generated ticks with custom list

    Returns:
        Dict matching ImportJsonSchema structure
    """
    metadata = {
        'symbol': symbol,
        'broker': broker,
        'broker_type': broker_type,
        'start_time': start_time,
        'data_format_version': data_format_version,
        'broker_utc_offset_hours': broker_utc_offset_hours,
        'data_collector': broker_type,
        'collected_msc_timebase': 'utc',
        'server': 'test_server',
        'collection_purpose': 'testing',
        'operator': 'automated',
        'symbol_info': {
            'point_value': 0.00001,
            'digits': 5,
            'tick_size': 0.00001,
            'tick_value': 1.0
        },
        'collection_settings': {
            'max_ticks_per_file': 50000,
            'max_errors_per_file': 1000,
            'include_real_volume': True,
            'include_tick_flags': True,
            'stop_on_fatal_errors': False
        },
        'error_tracking': {
            'enabled': True,
            'log_negligible': True,
            'log_serious': True,
            'log_fatal': True,
            'max_spread_percent': 5.0,
            'max_price_jump_percent': 10.0,
            'max_data_gap_seconds': 300
        }
    }

    if extra_metadata:
        metadata.update(extra_metadata)

    if custom_ticks is not None:
        ticks = custom_ticks
    else:
        # timestamp and time_msc must describe the same moment — the collector
        # derives both from one MqlTick, and the import validator checks it.
        base_msc = int(datetime.strptime(
            start_time, '%Y.%m.%d %H:%M:%S').replace(tzinfo=timezone.utc).timestamp() * 1000)

        # time_msc is the server's wall clock; collected_msc is UTC (post-restoration and
        # from collector 1.5.0 onwards). The broker's server clock rule is what separates
        # them, so a fixture models a healthy file for any broker_type and either season.
        clock = MarketConfigManager().get_server_clock(broker_type)
        server_msc = np.array([base_msc + i * 1000 for i in range(tick_count)], dtype=np.int64)
        collected_msc = server_clock_to_utc_ms(server_msc, clock.timezone, clock.hours_ahead)

        ticks = []
        for i in range(tick_count):
            bid = bid_start + (i * 0.00001)
            ask = ask_start + (i * 0.00001)
            tick_msc = base_msc + (i * 1000)
            ts = datetime.fromtimestamp(
                tick_msc / 1000, timezone.utc).strftime('%Y.%m.%d %H:%M:%S')
            ticks.append({
                'timestamp': ts,
                'time_msc': tick_msc,
                'bid': round(bid, 5),
                'ask': round(ask, 5),
                'last': round(bid, 5),
                'tick_volume': 0,
                'real_volume': 100.0 + i,
                'chart_tick_volume': 1,
                'spread_points': 1,
                'spread_pct': 0.01,
                'tick_flags': 'BUY',
                'session': '24h',
                'collected_msc': int(collected_msc[i])
            })

    return {'metadata': metadata, 'ticks': ticks}


def find_tick_parquets(target_dir: Path) -> List[Path]:
    """
    Find tick Parquet files in target directory, excluding the index.

    The exclusion NAMES the index instead of testing for a leading dot. The dot was doing this
    job implicitly, and it stopped the moment the index naming rule dropped it (#486) — an
    implicit convention fails silently the first time the thing it depends on changes, and here
    it turned the index file into the first "tick file" the metadata tests examined.

    Args:
        target_dir: Target directory to search

    Returns:
        List of tick Parquet file paths
    """
    return [f for f in target_dir.glob('**/*.parquet')
            if f.name != TickIndexManager.INDEX_FILE_PARQUET]


def write_json_fixture(directory: Path, filename: str, data: Dict[str, Any]) -> Path:
    """
    Write a JSON dict to a file in the given directory.

    Args:
        directory: Target directory
        filename: File name (should end with _ticks.json)
        data: JSON-serializable dict

    Returns:
        Path to written file
    """
    directory.mkdir(parents=True, exist_ok=True)
    filepath = directory / filename
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)
    return filepath
