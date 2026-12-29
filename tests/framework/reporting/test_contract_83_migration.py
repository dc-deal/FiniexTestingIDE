"""
The one-time migration of the stored reports to contract 83 (#582).

Two of the moved keys keep their old name elsewhere: `max_drawdown` is the account's on a deployment and a
session, `error_count` a run's logged errors. What can go wrong is therefore a key renamed one block too
far, which would read like a figure nobody measured.
"""

import json

import pytest

from python.experiments.migrate_contract_83_records.migrate_contract_83_records import (
    _REPORT_REWRITES,
    _SAMPLE_REWRITES,
    migrate_documents,
)

_PERIODS = {'periods': [{'max_drawdown': 40.0, 'account_max_drawdown': 55.0}],
            'units': [{'deepest_period_drawdown': 40.0}]}
_VIEWS = {
    'deployment_summaries': [{'max_drawdown': 55.0}],
    'deployment_booking_periods': {'deploy_1': [{'max_drawdown': 40.0, 'account_max_drawdown': 55.0}]},
    'run_list_figures': [{'error_count': 3}],
    'sweeps': [{'run_count': 6, 'ok_count': 4, 'error_count': 2}],
}


def _written(path, document) -> None:
    """
    A stored document, indented the way the application writes it.

    Args:
        path: Where it goes
        document: Its content
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2), encoding='utf-8')


def test_a_period_is_renamed_and_the_accounts_drawdown_beside_it_is_not(tmp_path):
    file = tmp_path / 'run_1' / 'booking_periods.json'
    _written(file, _PERIODS)

    changed = migrate_documents(tmp_path, _REPORT_REWRITES, preview=False)

    assert changed['booking_periods.json'] == 1
    assert json.loads(file.read_text())['periods'] == [
        {'period_max_drawdown': 40.0, 'account_max_drawdown': 55.0}]


@pytest.mark.parametrize(('stored', 'migrated'), [
    ('', None), ('normal', 'normal'), ('emergency', 'emergency')])
def test_only_an_empty_text_of_the_outcome_becomes_null(tmp_path, stored, migrated):
    file = tmp_path / 'run_1' / 'warnings_errors.json'
    row = {'check': '', 'message': 'the field "emergency_reason": "" was empty'}
    _written(file, {'warnings': [row], 'outcome': {
        'shutdown_mode': stored, 'emergency_reason': '', 'first_failure_name': 'a'}})

    migrate_documents(tmp_path, _REPORT_REWRITES, preview=False)

    assert json.loads(file.read_text()) == {'warnings': [row], 'outcome': {
        'shutdown_mode': migrated, 'emergency_reason': None, 'first_failure_name': 'a'}}


def test_a_samples_views_change_inside_their_own_block_only(tmp_path):
    file = tmp_path / 'sample' / 'views.json'
    _written(file, _VIEWS)

    migrate_documents(tmp_path, _SAMPLE_REWRITES, preview=False)

    views = json.loads(file.read_text())
    assert views['deployment_booking_periods'] == {
        'deploy_1': [{'period_max_drawdown': 40.0, 'account_max_drawdown': 55.0}]}
    assert views['sweeps'] == [
        {'run_count': 6, 'ok_run_count': 4, 'errored_run_count': 2}]
    assert views['deployment_summaries'] == _VIEWS['deployment_summaries']
    assert views['run_list_figures'] == _VIEWS['run_list_figures']


def test_a_preview_changes_nothing_and_a_second_pass_finds_nothing(tmp_path):
    file = tmp_path / 'run_1' / 'booking_periods.json'
    _written(file, _PERIODS)
    before = file.read_text()

    assert migrate_documents(tmp_path, _REPORT_REWRITES, preview=True)['booking_periods.json'] == 1
    assert file.read_text() == before

    migrate_documents(tmp_path, _REPORT_REWRITES, preview=False)
    assert set(migrate_documents(tmp_path, _REPORT_REWRITES, preview=False).values()) == {0}
