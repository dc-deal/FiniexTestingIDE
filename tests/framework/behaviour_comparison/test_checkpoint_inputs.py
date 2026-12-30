"""
Which deployment a checkpoint is kept for, and what a fixed run reads (#641): the pair a profile
forms with the scenario set it names, and the inputs measured as digests — on the shipped
configuration, and on parquet files written in the test.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import python.framework.behaviour_comparison.fixed_run_inputs as inputs_module
from python.configuration.app_config_manager import AppConfigManager
from python.framework.behaviour_comparison.checkpoint_pair import resolve_checkpoint_pair
from python.framework.behaviour_comparison.fixed_run_inputs import measure_fixed_run_inputs

_PROFILE = Path('configs/autotrader_profiles/observation/'
                'trend_channel_reference_ethusd_dry_run.json')
_SET = Path('configs/scenario_sets/backtesting/margin_validation_test.json')
_START = datetime(2026, 1, 5, tzinfo=timezone.utc)
_TICKS = 'the ticks of mt5 USDJPY'
_BARS = 'the bars of mt5 USDJPY'


def _profile(tmp_path: Path, **deployment) -> Path:
    document = json.loads(_PROFILE.read_text(encoding='utf-8'))
    document['deployment'].update(deployment)
    path = tmp_path / 'my_bot.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    return path


class TestThePair:

    def test_a_shipped_profile_and_the_set_it_names(self):
        pair, refusal = resolve_checkpoint_pair(_PROFILE.absolute())
        assert refusal == '' and pair.bot_id and pair.symbol == 'ETHUSD'
        assert pair.scenario_set.is_absolute() and pair.scenario_set.is_file()

    def test_looking_writes_nothing_into_the_run_config_store(self):
        store = Path(AppConfigManager().get_run_configs_path())
        before = {str(path) for path in store.rglob('*')} if store.exists() else set()
        resolve_checkpoint_pair(_PROFILE.absolute())
        measure_fixed_run_inputs(_SET)
        after = {str(path) for path in store.rglob('*')} if store.exists() else set()
        assert after == before

    @pytest.mark.parametrize('tested_by, said', [
        (None, 'names no backtest'), ('my_missing_set.json', 'could not be held against'),
        (str(_SET), 'could not be held against')])
    def test_a_profile_without_its_backtest_is_no_pair(self, tmp_path, tested_by, said):
        pair, refusal = resolve_checkpoint_pair(_profile(tmp_path, tested_by=tested_by))
        assert pair is None and said in refusal

    def test_another_strategy_is_no_pair_and_names_what_differs(self, tmp_path):
        path = _profile(tmp_path)
        document = json.loads(path.read_text(encoding='utf-8'))
        document['strategy_config']['decision_logic_config'] = {
            **document['strategy_config'].get('decision_logic_config', {}), 'lot_size': 0.123}
        path.write_text(json.dumps(document), encoding='utf-8')
        pair, refusal = resolve_checkpoint_pair(path)
        assert pair is None and 'tested another strategy' in refusal and 'lot_size' in refusal

    def test_a_missing_profile_is_said(self, tmp_path):
        assert 'there is no profile' in resolve_checkpoint_pair(tmp_path / 'none.json')[1]


def _parquet(path: Path, closes: List[float], imported_at: str = 'monday') -> Path:
    frame = pd.DataFrame({'timestamp': [_START + timedelta(days=day) for day in range(len(closes))],
                          'close': closes})
    table = pa.Table.from_pandas(frame, preserve_index=False)
    pq.write_table(table.replace_schema_metadata({'processed_at': imported_at}), path)
    return path


@pytest.fixture
def archive(tmp_path, monkeypatch) -> Dict[str, Optional[List[Path]]]:
    """The archive the indexes answer from: one tick file, one bar file."""
    files = {'ticks': [_parquet(tmp_path / 'ticks.parquet', [1.0, 2.0])],
             'bars': [_parquet(tmp_path / 'bars.parquet', [1.0, 2.0])]}
    monkeypatch.setattr(inputs_module.TickIndexManager, 'get_relevant_files',
                        lambda self, *args: files['ticks'])
    monkeypatch.setattr(inputs_module.BarsIndexManager, 'get_available_timeframes',
                        lambda self, *args: ['D1'] if files['bars'] else [])
    monkeypatch.setattr(inputs_module.BarsIndexManager, 'get_bar_file',
                        lambda self, *args: files['bars'][0])
    return files


def _set_ending(tmp_path: Path, end: Optional[datetime]) -> Path:
    document = json.loads(_SET.read_text(encoding='utf-8'))
    scenario = document['scenarios'][0]
    scenario['start_date'] = _START.isoformat()
    scenario.pop('end_date', None)
    scenario.pop('max_ticks', None)
    scenario.update({'end_date': end.isoformat()} if end else {'max_ticks': 100})
    document['scenarios'] = [scenario]
    path = tmp_path / 'my_set.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    return path


class TestTheInputsOfARun:

    def test_every_input_of_a_shipped_set_is_determined_and_stays(self):
        first, second = (measure_fixed_run_inputs(_SET) for _ in range(2))
        assert first == second and first.rendered_config_id
        assert None not in first.digests.values()
        assert {_TICKS, _BARS, 'the scenario set', 'the interpreter',
                'the installed packages'} <= set(first.digests)

    def test_rows_decide_and_an_import_stamp_does_not(self, tmp_path, archive):
        scenario_set = _set_ending(tmp_path, _START + timedelta(days=1))
        before = measure_fixed_run_inputs(scenario_set).digests[_TICKS]
        _parquet(archive['ticks'][0], [1.0, 2.0], imported_at='tuesday')
        assert measure_fixed_run_inputs(scenario_set).digests[_TICKS] == before
        _parquet(archive['ticks'][0], [1.0, 2.5])
        assert measure_fixed_run_inputs(scenario_set).digests[_TICKS] != before

    def test_a_bar_after_the_last_window_does_not_count(self, tmp_path, archive):
        scenario_set = _set_ending(tmp_path, _START + timedelta(days=1))
        before = measure_fixed_run_inputs(scenario_set).digests[_BARS]
        _parquet(archive['bars'][0], [1.0, 2.0, 3.0])
        assert measure_fixed_run_inputs(scenario_set).digests[_BARS] == before
        _parquet(archive['bars'][0], [1.0, 9.0, 3.0])
        assert measure_fixed_run_inputs(scenario_set).digests[_BARS] != before

    def test_no_file_and_an_unreadable_one_are_not_determined(self, tmp_path, archive):
        scenario_set = _set_ending(tmp_path, _START + timedelta(days=1))
        archive['ticks'][0].write_bytes(b'cut off')
        archive['bars'] = []
        digests = measure_fixed_run_inputs(scenario_set).digests
        assert digests[_TICKS] is None and digests[_BARS] is None
        archive['ticks'] = []
        assert measure_fixed_run_inputs(scenario_set).digests[_TICKS] is None

    def test_a_scenario_that_ends_after_a_number_of_ticks_names_no_window(self, tmp_path, archive):
        digests = measure_fixed_run_inputs(_set_ending(tmp_path, None)).digests
        assert digests[_TICKS] is None and digests[_BARS] is None
