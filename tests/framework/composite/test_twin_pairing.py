"""
A start holds its strategy against the backtest its profile names (#628): the scenario set in
`deployment.tested_by`, loaded and rendered like a sweep's base set, compared by strategy part.

The documents are real renderings: a mock profile, and its own strategy written into a scenario set
the test loads by path. Nothing here starts a session; every mock session the suite runs passes the
same call with no backtest named.
"""

import copy
import dataclasses
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

import pytest

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.framework.autotrader.run_record.rendered_profile_builder import (
    render_autotrader_profile,
)
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.composite_types import TwinPairingState
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.run_purpose_types import RunPurpose
from python.framework.types.twin_pairing_types import TwinPairingRecord
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint
from python.framework.validators.twin_pairing_validator import (
    compare_twin,
    pair_with_twin,
    report_twin_pairing,
)

_PROFILE = 'configs/autotrader_profiles/mock/minimal_warmup_test.json'
_SWEEP = 'configs/sweeps/trend_channel_reference_grid.json'
_STRESS = {'stress_test_config': {'reject_open_order': {'enabled': True, 'probability': 0.5,
                                                        'seed': 7}}}


@pytest.fixture(scope='module')
def config():
    return load_autotrader_config(_PROFILE)


@pytest.fixture(scope='module')
def rendered(config) -> Dict[str, Any]:
    return render_autotrader_profile(config)


def _set_file(tmp_path: Path, config, strategies: List[Dict[str, Any]],
              scenario_extras: Optional[List[Dict[str, Any]]] = None,
              set_extras: Optional[Dict[str, Any]] = None) -> str:
    """
    A scenario set running the given strategies, one scenario each, on the profile's symbol.

    Args:
        tmp_path: Where it is written
        config: The profile whose symbol and broker the scenarios take
        strategies: One strategy configuration per scenario
        scenario_extras: Per scenario, keys that replace or add to its block
        set_extras: Top-level keys of the set

    Returns:
        Its path
    """
    extras = scenario_extras or [{} for _ in strategies]
    path = tmp_path / 'my_confirmation_set.json'
    path.write_text(json.dumps({
        'scenario_set_name': 'my_confirmation_set',
        'run_purpose': 'fixture',
        **(set_extras or {}),
        'global': {'trade_simulator_config': {'balances': {'USD': 10000.0}}},
        'scenarios': [{
            'scenario_name': f'window_{index}',
            'symbol': config.symbol,
            'data_broker_type': config.broker_type,
            'start_date': '2026-01-05T00:00:00+00:00',
            'end_date': '2026-01-06T00:00:00+00:00',
            'strategy_config': strategy,
            **extra,
        } for index, (strategy, extra) in enumerate(zip(strategies, extras))],
    }))
    return str(path)


def _tuned(config, **params) -> Dict[str, Any]:
    strategy = copy.deepcopy(config.strategy_config)
    strategy.setdefault('decision_logic_config', {}).update(params)
    return strategy


class TestTheFourStates:

    def test_the_same_strategy_is_the_same(self, tmp_path, config, rendered):
        pairing = compare_twin(_set_file(tmp_path, config, [config.strategy_config]), rendered)

        assert pairing.state is TwinPairingState.SAME
        assert pairing.session_strategy == pairing.set_strategy
        assert pairing.set_path.endswith('my_confirmation_set.json')

    def test_a_changed_parameter_is_different_and_named(self, tmp_path, config, rendered):
        logic = config.strategy_config.get('decision_logic_config', {})
        name = next(key for key, value in logic.items()
                    if isinstance(value, (int, float)) and not isinstance(value, bool))
        pairing = compare_twin(_set_file(
            tmp_path, config, [_tuned(config, **{name: logic[name] + 1})]), rendered)

        assert pairing.state is TwinPairingState.DIFFERENT
        assert [change.setting for change in pairing.changes] == [
            f'strategy_config.decision_logic_config.{name}']
        assert pairing.changes[0].after == logic[name]

    def test_no_backtest_named_is_not_declared(self, rendered):
        assert compare_twin(None, rendered).state is TwinPairingState.NOT_DECLARED

    def test_a_missing_file_is_not_checked_with_its_reason(self, rendered):
        pairing = compare_twin('my_missing_set.json', rendered)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert 'could not be read' in pairing.reason

    @pytest.mark.parametrize('named', [_SWEEP, Path(_SWEEP).name])
    def test_a_sweep_is_not_checked_and_the_confirmation_set_asked_for(self, rendered, named):
        pairing = compare_twin(named, rendered)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert 'names a sweep' in pairing.reason and 'confirmation backtest' in pairing.reason

    def test_a_name_several_files_have_is_not_checked(self, tmp_path, rendered, monkeypatch):
        for folder in ('first', 'second'):
            (tmp_path / folder).mkdir()
            (tmp_path / folder / 'my_twice.json').write_text('{}')
        monkeypatch.setattr(AppConfigManager, 'get_user_algo_dirs', lambda self: [str(tmp_path)])

        pairing = compare_twin('my_twice.json', rendered)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert 'several files have the name' in pairing.reason
        assert str(tmp_path) not in pairing.reason

    def test_a_sweep_whose_name_a_second_sweep_has_is_not_checked(self, tmp_path, rendered,
                                                                  monkeypatch):
        """A scenario set is looked for beside one of the two only, a sweep beside both."""
        (tmp_path / Path(_SWEEP).name).write_text(Path(_SWEEP).read_text(encoding='utf-8'))
        monkeypatch.setattr(AppConfigManager, 'get_user_algo_dirs', lambda self: [str(tmp_path)])

        pairing = compare_twin(Path(_SWEEP).name, rendered)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert 'several files have the name' in pairing.reason

    def test_a_set_running_two_strategies_is_not_checked(self, tmp_path, config, rendered):
        logic = config.strategy_config.get('decision_logic_config', {})
        name = next(key for key, value in logic.items()
                    if isinstance(value, (int, float)) and not isinstance(value, bool))
        pairing = compare_twin(_set_file(tmp_path, config, [
            config.strategy_config, _tuned(config, **{name: logic[name] + 1})]), rendered)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert 'runs 2 strategies' in pairing.reason

    def test_a_session_whose_configuration_was_not_rendered_is_not_checked(self, tmp_path,
                                                                           config):
        pairing = compare_twin(_set_file(tmp_path, config, [config.strategy_config]), None)

        assert pairing.state is TwinPairingState.NOT_CHECKED


@pytest.mark.parametrize('spot_mode', [False, True])
def test_a_set_of_the_same_market_pairs_in_both_account_models(tmp_path, config, rendered,
                                                               spot_mode):
    """Both account models: a session and a set on one market model pair, spot as margin."""
    document = copy.deepcopy(rendered)
    extras = None
    if not spot_mode:
        document['market_entry'].update(
            {'market_type': 'forex', 'trading_model': 'margin', 'price_formation': 'quote_driven'})
        extras = [{'symbol': 'EURUSD', 'data_broker_type': 'mt5'}]

    pairing = compare_twin(_set_file(tmp_path, config, [config.strategy_config],
                                     scenario_extras=extras), document)

    assert pairing.state is TwinPairingState.SAME


class TestWhatTheStartSays:
    """
    The line goes to the session log at INFO, and a twin that differs, cannot be checked or is not
    named on a regular profile becomes a finding: the finding is the warning.
    """

    @staticmethod
    def _reported(config, rendered, tested_by=None, run_purpose=RunPurpose.REGULAR):
        named = dataclasses.replace(
            config, run_purpose=run_purpose,
            deployment=dataclasses.replace(config.deployment, tested_by=tested_by))
        logger = MagicMock()
        findings = report_twin_pairing(pair_with_twin(named, rendered), run_purpose, logger)
        return logger, findings

    @pytest.mark.parametrize('run_purpose,loud', [(RunPurpose.REGULAR, True),
                                                  (RunPurpose.FIXTURE, False),
                                                  (RunPurpose.CERTIFICATE, False)])
    def test_a_missing_declaration_is_a_finding_only_where_the_profile_runs_for_real(
            self, config, rendered, run_purpose, loud):
        logger, findings = self._reported(config, rendered, run_purpose=run_purpose)

        assert [finding.check for finding in findings] == (
            ['twin_pairing_not_declared'] if loud else [])
        logger.warning.assert_not_called()
        assert 'names no backtest' in logger.info.call_args.args[0]

    def test_the_same_strategy_is_said_and_no_finding(self, tmp_path, config, rendered):
        logger, findings = self._reported(
            config, rendered, _set_file(tmp_path, config, [config.strategy_config]))

        assert findings == []
        assert '✅ Twin pairing' in logger.info.call_args.args[0]
        logger.warning.assert_not_called()

    def test_a_different_strategy_is_a_finding(self, tmp_path, config, rendered):
        logic = config.strategy_config.get('decision_logic_config', {})
        name = next(key for key, value in logic.items()
                    if isinstance(value, (int, float)) and not isinstance(value, bool))
        logger, findings = self._reported(config, rendered, _set_file(
            tmp_path, config, [_tuned(config, **{name: logic[name] + 1})]))

        [finding] = findings
        assert finding.check == 'twin_pairing_different'
        assert name in finding.message
        logger.warning.assert_not_called()

    def test_a_named_backtest_that_cannot_be_checked_is_a_finding_even_for_a_fixture(
            self, config, rendered):
        _, findings = self._reported(config, rendered, _SWEEP, run_purpose=RunPurpose.FIXTURE)

        assert [finding.check for finding in findings] == ['twin_pairing_not_checked']

    def test_the_error_behind_a_reason_reaches_the_log_line_only(self, config, rendered):
        logger, findings = self._reported(config, rendered, 'my_missing_set.json')

        [finding] = findings
        line = logger.info.call_args.args[0]
        assert 'the named set could not be read' in line and 'Cause: ' in line
        assert 'Cause: ' not in finding.message

    def test_a_comparison_that_raises_is_held_as_not_checked(self, config, rendered, monkeypatch):
        def boom(*args):
            raise RuntimeError('an unforeseen fault')
        monkeypatch.setattr('python.framework.validators.twin_pairing_validator.compare_twin', boom)
        named = dataclasses.replace(config, deployment=dataclasses.replace(
            config.deployment, tested_by='my_confirmation_set.json'))

        pairing = pair_with_twin(named, rendered)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert pairing.reason == 'the comparison failed'
        assert pairing.reason_detail == 'RuntimeError: an unforeseen fault'


class TestWhatTheRunKeeps:
    """
    The named set's file and rendered document are frozen without counting a run, and the record
    the header serves names the set by its file name, never by a path.
    """

    def test_the_set_is_frozen_and_named_without_counting_a_run(self, tmp_path, config, rendered):
        pairing = compare_twin(_set_file(tmp_path, config, [config.strategy_config]), rendered)

        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        frozen = json.loads(store.frozen_path_of(pairing.set_rendered_config_id).read_text())
        assert frozen['kind'] == RunConfigKind.SCENARIO_SET_RENDERED.value
        assert store.frozen_path_of(pairing.set_config_id).exists()
        assert store.get_index().by_id(pairing.set_config_id).run_count == 0

    def test_a_store_that_cannot_be_written_keeps_the_content_id_and_says_why(
            self, tmp_path, config, rendered, monkeypatch):
        def refuse(*args):
            raise OSError('read-only volume')
        monkeypatch.setattr(RunConfigStore, 'register', refuse)
        monkeypatch.setattr(RunConfigStore, 'register_document', refuse)
        set_file = _set_file(tmp_path, config, [config.strategy_config])

        pairing = compare_twin(set_file, rendered)
        logger = MagicMock()
        report_twin_pairing(pairing, RunPurpose.REGULAR, logger)

        assert pairing.state is TwinPairingState.SAME
        assert pairing.set_config_id == generate_config_fingerprint(
            json.loads(Path(set_file).read_text(encoding='utf-8')))
        assert pairing.set_rendered_config_id is None
        assert 'read-only volume' in logger.warning.call_args.args[0]

    def test_the_record_names_the_set_by_its_file_name(self, tmp_path, config, rendered):
        record = TwinPairingRecord.of(
            compare_twin(_set_file(tmp_path, config, [config.strategy_config]), rendered))

        assert record.state is TwinPairingState.SAME
        assert record.tested_by == 'my_confirmation_set.json'
        assert record.reason is None and record.left_out == []
        assert record.set_composite_strategy == record.session_composite_strategy

    def test_a_different_record_names_each_setting_with_both_values(self, tmp_path, config,
                                                                     rendered):
        logic = config.strategy_config.get('decision_logic_config', {})
        name = next(key for key, value in logic.items()
                    if isinstance(value, (int, float)) and not isinstance(value, bool))
        record = TwinPairingRecord.of(compare_twin(_set_file(
            tmp_path, config, [_tuned(config, **{name: logic[name] + 1})]), rendered))

        assert record.state is TwinPairingState.DIFFERENT
        assert record.set_composite_strategy != record.session_composite_strategy
        [change] = record.strategy_changes
        assert change.setting.endswith(name)
        assert (change.set_value, change.session_value) == (logic[name] + 1, logic[name])

    def test_a_served_reason_carries_no_error_text(self, rendered):
        record = TwinPairingRecord.of(compare_twin('my_missing_set.json', rendered))

        assert record.reason == 'the named set could not be read'

    def test_what_was_not_determined_is_null(self, rendered):
        not_declared = TwinPairingRecord.of(compare_twin(None, rendered))
        unread = TwinPairingRecord.of(compare_twin('my_missing_set.json', rendered))

        assert (not_declared.tested_by, not_declared.left_out) == (None, None)
        assert unread.tested_by == 'my_missing_set.json'
        assert (unread.set_config_id, unread.left_out, unread.set_composite_strategy) == (
            None, None, None)


def test_a_sweep_spec_with_a_fault_is_still_named_a_sweep(tmp_path, rendered):
    """A sweep is told apart by the base scenario set it names, not by being free of faults."""
    spec = tmp_path / 'my_broken_grid.json'
    spec.write_text(json.dumps({'base_scenario_set': 'my_base_set.json', 'grid': 'not a grid'}))

    pairing = compare_twin(str(spec), rendered)

    assert pairing.state is TwinPairingState.NOT_CHECKED
    assert 'names a sweep' in pairing.reason


class TestWhatIsNoTwin:
    """
    A scenario under a stress test belongs to no composite and one of another market model tested
    another market; both are left out with their reason. A set allowing order features beyond its
    venue, and a session under a stress test itself, are not checked at all.
    """

    def test_a_scenario_under_a_stress_test_is_left_out_and_named(self, tmp_path, config,
                                                                  rendered):
        pairing = compare_twin(_set_file(tmp_path, config,
                                         [config.strategy_config, config.strategy_config],
                                         scenario_extras=[{}, _STRESS]), rendered)

        assert pairing.state is TwinPairingState.SAME
        assert pairing.left_out == ('window_1 (under a stress test)',)

    def test_a_set_run_only_under_stress_is_not_checked(self, tmp_path, config, rendered):
        pairing = compare_twin(_set_file(tmp_path, config, [config.strategy_config],
                                         scenario_extras=[_STRESS]), rendered)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert 'under a stress test' in pairing.reason

    def test_a_session_under_a_stress_test_is_not_checked(self, tmp_path, config, rendered):
        stressed = copy.deepcopy(rendered)
        stressed['blocks'].setdefault('scenario_settings', {}).update(_STRESS)

        pairing = compare_twin(_set_file(tmp_path, config, [config.strategy_config]), stressed)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert 'this session runs under a stress test' in pairing.reason

    def test_a_scenario_of_another_market_model_is_left_out_and_named(self, tmp_path, config,
                                                                      rendered):
        pairing = compare_twin(_set_file(tmp_path, config, [config.strategy_config],
                                         scenario_extras=[{'symbol': 'EURUSD',
                                                           'data_broker_type': 'mt5'}]), rendered)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert ('another market model: forex/margin/quote_driven where this session trades '
                'crypto/spot/order_driven') in pairing.reason

    def test_a_set_allowing_features_beyond_its_venue_is_not_checked(self, tmp_path, config,
                                                                     rendered):
        pairing = compare_twin(_set_file(tmp_path, config, [config.strategy_config],
                                         set_extras={'features_beyond_venue': ['stop_loss']}),
                               rendered)

        assert pairing.state is TwinPairingState.NOT_CHECKED
        assert 'order features beyond its venue (stop_loss)' in pairing.reason

    def test_the_left_out_scenarios_stand_in_the_line(self, tmp_path, config, rendered):
        named = dataclasses.replace(config, deployment=dataclasses.replace(
            config.deployment, tested_by=_set_file(
                tmp_path, config, [config.strategy_config, config.strategy_config],
                scenario_extras=[{}, _STRESS])))
        logger = MagicMock()

        report_twin_pairing(pair_with_twin(named, rendered), named.run_purpose, logger)

        assert 'left out: window_1 (under a stress test)' in logger.info.call_args.args[0]
