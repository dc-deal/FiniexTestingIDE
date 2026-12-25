"""
Import Pipeline Test Fixtures.

Provides session-scoped temp directories for isolated import
pipeline testing; the synthetic JSON builders stand in
tests/shared/tick_export_fixtures.py.
Does NOT depend on real imported data.

Persistent test output: After each session, reference Parquets
are written to data/test/import/processed/ (from import_config.json
test_paths). These persist for inspection and as input for future
bar renderer tests. The processed directory is cleaned at session
start to avoid duplicate detection conflicts.
"""

import json
import shutil
from pathlib import Path
from typing import Any, Dict

import pytest

from python.configuration.data_origin_registry import DataOriginRegistry
from python.configuration.import_config_manager import ImportConfigManager
from python.data_management.importers.tick_data_importer import TickDataImporter
from tests.shared.tick_export_fixtures import build_minimal_tick_json, write_json_fixture

# =============================================================================
# SESSION-SCOPED FIXTURES
# =============================================================================

@pytest.fixture(scope='session')
def import_test_dirs(tmp_path_factory) -> Dict[str, Path]:
    """
    Create temporary source, target, and finished directories for import tests.

    Returns:
        Dict with 'source', 'target', and 'finished' Path objects
    """
    source = tmp_path_factory.mktemp('import_source')
    target = tmp_path_factory.mktemp('import_target')
    finished = tmp_path_factory.mktemp('import_finished')
    return {'source': source, 'target': target, 'finished': finished}


@pytest.fixture(scope='session', autouse=True)
def populate_persistent_test_output():
    """
    Write reference Parquets to persistent test directories.

    Uses test_paths from import_config.json. Cleans processed/
    before import to avoid duplicate detection conflicts.
    Output persists after test run for inspection and as input
    for future bar renderer tests.
    """
    config = ImportConfigManager()
    raw_dir = Path(config.get_test_data_raw_path())
    processed_dir = Path(config.get_test_import_output_path())
    finished_dir = Path(config.get_test_data_finished_path())

    # Clean all directories (avoid duplicate conflicts, fresh start)
    for dir_path in [raw_dir, processed_dir, finished_dir]:
        if dir_path.exists():
            for item in dir_path.iterdir():
                if item.is_dir():
                    shutil.rmtree(item)
                elif item.name != '.gitkeep':
                    item.unlink()

    # Create dirs
    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    finished_dir.mkdir(parents=True, exist_ok=True)

    # Generate reference data into raw/ (authentic pipeline: raw → processed)
    fixtures = [
        ('BTCUSD', 'kraken_spot'),
        ('ETHUSD', 'kraken_spot'),
        ('EURUSD', 'mt5'),
        ('GBPUSD', 'mt5'),
    ]

    for symbol, broker_type in fixtures:
        data = build_minimal_tick_json(
            symbol=symbol,
            broker_type=broker_type,
            tick_count=20,
        )
        write_json_fixture(raw_dir, f'{symbol}_ticks.json', data)

    # Import: raw/ → processed/, move JSONs to finished/
    importer = TickDataImporter(
        source_dir=str(raw_dir),
        target_dir=str(processed_dir),
        move_processed_files=True,
        finished_dir=str(finished_dir),
        auto_render_bars=False,
    )
    importer.process_all_exports()

    # After import:
    #   raw/       → empty (JSONs moved)
    #   processed/ → 4 Parquets (reference output)
    #   finished/  → 4 JSONs (raw files for inspection)

    yield


@pytest.fixture
def registry_at(tmp_path, monkeypatch):
    """
    Point the registry at a temporary file for the duration of one test.

    The paths are module constants resolved at call time, so redirecting them reaches every
    `DataOriginRegistry()` the importer builds without handing one in.
    """
    def _install(origins: dict, attestations: list = None) -> Path:
        path = tmp_path / 'registry.json'
        path.write_text(json.dumps({'origins': origins,
                                    'attestations': attestations or []}), encoding='utf-8')
        monkeypatch.setattr(
            'python.configuration.data_origin_registry._CONFIG_PATH', str(path))
        monkeypatch.setattr(
            'python.configuration.data_origin_registry._USER_CONFIG_PATH',
            str(tmp_path / 'absent.json'))
        DataOriginRegistry.reload()
        return path

    yield _install
    DataOriginRegistry.reload()


@pytest.fixture
def import_one():
    """
    Import ONE synthetic tick file into a scratch archive and hand back its parquet.

    A fixture rather than a module function because three suites need it and §34 keeps
    code-level helpers in one place — a second copy is the one that stops matching the
    importer's signature.

    Returns:
        A callable (tmp_path, metadata_extra, version) -> the written tick parquet
    """
    def _run(tmp_path: Path, metadata_extra: Dict[str, Any], version: str) -> Path:
        source = tmp_path / 'raw'
        target = tmp_path / 'out'
        source.mkdir(exist_ok=True)
        data = build_minimal_tick_json(symbol='BTCUSD', broker_type='kraken_spot',
                                       data_format_version=version,
                                       extra_metadata=metadata_extra)
        write_json_fixture(source, 'BTCUSD_ticks.json', data)
        TickDataImporter(source_dir=str(source),
                         target_dir=str(target)).process_all_exports()
        return next((target / 'kraken_spot' / 'ticks' / 'BTCUSD').glob('*.parquet'))

    return _run
