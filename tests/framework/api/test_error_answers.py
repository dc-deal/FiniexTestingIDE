"""
Every answer that is not a success has one shape, whoever raised it (#572).

`{"error": <cause>, "detail": <sentence>}` held for what a route raised. The web framework answered a
malformed request, an unknown path and a wrong method in shapes of its own, a fault nobody named came
as plain text, and the one answer that did have the envelope said too much: an unreadable record's 409
served an absolute path and the stored values the parser had quoted. These tests ask over real
requests, because the framework's part is not visible in any route.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.exceptions import HTTPException

import python.framework.reporting.io.run_stream_union_reader as union_module
from python.api.api_app import create_app
from python.api.api_contract import API_CONTRACT_VERSION, CONTRACT_HEADER
from python.framework.constants.run_layout_constants import (
    IO_SUBDIR,
    RUN_TYPE_AUTOTRADER,
    STATE_FRAMES_FILE,
    STATE_FRAMES_SCHEMA_VERSION,
    STATE_FRAMES_STREAM,
)
from python.framework.exceptions.report_artifact_errors import ReportArtifactUnreadableError
from python.framework.reporting.io.run_stream_appender import RunStreamAppender
from python.framework.reporting.store.report_store import ReportStore
from python.framework.reporting.store.run_index import RunIndex
from python.framework.types.api.report_types import RunHeader
from python.framework.types.api.state_frame_types import StateFrame, StateFrameCause
from python.framework.types.run_kind_types import TicksFrom

_ORIGIN = {'Origin': 'http://localhost:5173'}
_RUN = '20261228_000012_4c7e19a2'
_FRAMES_URL = f'/api/v1/reports/runs/{_RUN}/state-frames/latest'
_ATR_URL = '/api/v1/brokers/kraken_spot/symbols/BTCUSD/indicators/atr'
_BARS_URL = '/api/v1/brokers/kraken_spot/symbols/BTCUSD/bars'
_WINDOW = {'from': '2026-01-03T00:00:00Z', 'to': '2026-01-04T00:00:00Z'}


def _index(root: Path) -> Path:
    return root / 'index.parquet'


@pytest.fixture
def client(tmp_path: Path):
    """The application with three faulty routes of the test's own, its errors answered, not raised."""
    app = create_app()

    @app.get('/api/v1/test-fault')
    def fault() -> None:
        raise RuntimeError('the password is in /home/someone/secret')

    @app.get('/api/v1/test-framework-refusal')
    def framework_refusal() -> None:
        raise HTTPException(418, detail='a stored value')

    with patch('python.api.endpoints.reports_router.ReportStore',
               lambda: ReportStore(_index(tmp_path))):
        yield TestClient(app, raise_server_exceptions=False)


def _assert_envelope(response, status: int, error: str) -> str:
    """
    Hold one answer to the envelope and to the headers every answer carries.

    Args:
        response: The answer
        status: The expected HTTP status
        error: The expected cause

    Returns:
        The sentence
    """
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {'error', 'detail'}
    assert body['error'] == error
    assert response.headers[CONTRACT_HEADER] == str(API_CONTRACT_VERSION)
    return body['detail']


class TestAMalformedRequest:

    def test_every_fault_stands_in_the_sentence(self, client):
        response = client.get(_ATR_URL, params={'timeframe': 'H1', 'smoothing': 'wilder',
                                                'limit': 'abc', 'to': '2026-01-04T00:00:00Z'})
        assert _assert_envelope(response, 422, 'invalid_request') == (
            "'from' is required. 'smoothing' must be 'sma', 'ema' or 'rma', got 'wilder'. "
            "'limit' must be a valid integer, got 'abc'.")

    def test_a_long_value_is_repeated_only_in_part(self, client):
        response = client.get(_BARS_URL, params={'timeframe': 'H1', 'limit': 'x' * 500, **_WINDOW})
        detail = _assert_envelope(response, 422, 'invalid_request')
        assert 'x' * 60 + '…' in detail and 'x' * 61 not in detail


class TestARequestNoRouteAnswers:

    def test_an_unknown_path_is_not_a_missing_run(self, client):
        detail = _assert_envelope(
            client.get('/api/v1/reports/runs/x/robustness'), 404, 'route_not_found')
        assert '/api/v1/reports/runs/x/robustness' in detail

    def test_a_wrong_method_keeps_the_allow_header(self, client):
        response = client.post('/api/v1/health')
        assert 'POST' in _assert_envelope(response, 405, 'method_not_allowed')
        assert response.headers['Allow'] == 'GET'


class TestAFaultNobodyNamed:

    def test_it_is_answered_in_the_envelope_with_every_header(self, client):
        """
        An application-wide exception handler answers outside the middleware, without the CORS and
        the contract header — a browser client then sees a network error and no cause.
        """
        with patch('python.api.unhandled_fault_middleware.get_global_logger') as logger:
            response = client.get('/api/v1/test-fault', headers=_ORIGIN)
        detail = _assert_envelope(response, 500, 'internal_error')
        assert response.headers['access-control-allow-origin'] == _ORIGIN['Origin']
        assert 'secret' not in detail
        logged = logger.return_value.error.call_args[0][0]
        assert 'the password is in' in logged and 'Traceback' in logged

    def test_a_status_the_framework_raises_beyond_the_two_is_a_fault_too(self, client):
        with patch('python.api.api_error_answers.get_global_logger') as logger:
            response = client.get('/api/v1/test-framework-refusal')
        assert 'a stored value' not in _assert_envelope(response, 500, 'internal_error')
        assert '418' in logger.return_value.error.call_args[0][0]


class TestABarFileThatIsGone:

    @pytest.mark.parametrize('url', [_BARS_URL, _ATR_URL])
    def test_the_index_lists_it_and_the_disk_does_not_hold_it(self, client, tmp_path, url):
        index = MagicMock()
        index.list_broker_types.return_value = ['kraken_spot']
        index.list_symbols.return_value = ['BTCUSD']
        index.get_bar_file.return_value = tmp_path / 'gone.parquet'
        with patch('python.api.endpoints.bars_router.BarsIndexManager', return_value=index):
            response = client.get(url, params={'timeframe': 'H1', **_WINDOW})
        detail = _assert_envelope(response, 404, 'bar_file_missing')
        assert 'H1' in detail and str(tmp_path) not in detail


class TestARecordThatCannotBeRead:

    @staticmethod
    def _plant(root: Path, schema_version: int = STATE_FRAMES_SCHEMA_VERSION, **fields) -> Path:
        """
        A session whose one state frame carries the given fields.

        Args:
            root: The test's tmp tree
            schema_version: What the stream's header claims
            fields: Fields written over a sound frame, unchecked

        Returns:
            The stream's file
        """
        run_dir = root / 'autotrader' / 'my_profile' / _RUN
        (run_dir / IO_SUBDIR).mkdir(parents=True)
        RunIndex(_index(root)).register_run(
            RunHeader(run_id=_RUN, start_time=datetime(2026, 12, 28, tzinfo=timezone.utc),
                      run_type=RUN_TYPE_AUTOTRADER, run_name='my_profile',
                      ticks_from=TicksFrom.VENUE), run_dir)
        moment = datetime(2026, 12, 28, 0, 1, tzinfo=timezone.utc)
        frame = StateFrame(frame_time=moment, written_at=moment, written_for=StateFrameCause.CADENCE,
                           ticks_processed=1, symbol='ETHUSD', account_currency='USD',
                           balance=248.10).model_dump(mode='json')
        path = run_dir / IO_SUBDIR / STATE_FRAMES_FILE
        appender = RunStreamAppender(
            path, STATE_FRAMES_STREAM, schema_version, _RUN, None, stops='-',
            header_fields={'unit_name': 'my_unit', 'cadence_timeframe': 'M1', 'cadence_s': 60.0})
        appender.write({**frame, **fields})
        appender.close()
        return path

    def test_a_stored_key_and_a_stored_value_stay_in_the_log(self, client, tmp_path):
        """A worker's name is a key of the record: it stands in the parser's location of the fault."""
        path = self._plant(tmp_path, worker_outputs={'my_secret_worker': 'my_secret_value'})
        with patch('python.api.api_error_answers.get_global_logger') as logger:
            response = client.get(_FRAMES_URL)
        detail = _assert_envelope(response, 409, 'artifact_unreadable')
        assert 'worker_outputs' in detail and _RUN in detail
        assert f'{IO_SUBDIR}/{STATE_FRAMES_FILE}' in detail
        for held_back in ('my_secret_worker', 'my_secret_value', str(tmp_path)):
            assert held_back not in detail
        logged = logger.return_value.warning.call_args[0][0]
        assert str(path) in logged and 'my_secret_worker' in logged

    def test_another_format_version_says_so(self, client, tmp_path):
        self._plant(tmp_path, schema_version=STATE_FRAMES_SCHEMA_VERSION + 1)
        detail = _assert_envelope(client.get(_FRAMES_URL), 409, 'artifact_unreadable')
        assert 'another format version' in detail

    def test_a_file_of_another_stream_is_not_called_an_old_one(self, client, tmp_path):
        path = self._plant(tmp_path)
        text = path.read_text(encoding='utf-8')
        assert text.count(f'"{STATE_FRAMES_STREAM}"') == 1
        path.write_text(text.replace(f'"{STATE_FRAMES_STREAM}"', '"my_stream"'), encoding='utf-8')
        detail = _assert_envelope(client.get(_FRAMES_URL), 409, 'artifact_unreadable')
        assert 'names another stream' in detail and 'my_stream' not in detail

    def test_a_damaged_line_says_which(self, client, tmp_path):
        path = self._plant(tmp_path)
        path.write_text(path.read_text(encoding='utf-8') + 'my_secret_value\n', encoding='utf-8')
        detail = _assert_envelope(client.get(_FRAMES_URL), 409, 'artifact_unreadable')
        assert 'the last complete line is damaged' in detail and 'my_secret_value' not in detail


class TestWhatAnUnreadableRecordMaySay:

    class _Closed(BaseModel):
        model_config = ConfigDict(extra='forbid')
        count: int

    @pytest.mark.parametrize(('record', 'cause'), [
        ({'count': 'x', 'my_secret_key': 1}, 'fields that do not match: count'),
        ({'count': 1, 'my_secret_key': 1}, 'it does not match the current model as a whole'),
    ])
    def test_a_field_the_model_does_not_know_is_not_named(self, record, cause):
        """Its name comes out of the record, like a value."""
        with pytest.raises(ReportArtifactUnreadableError) as raised:
            try:
                self._Closed.model_validate(record)
            except ValidationError as e:
                raise ReportArtifactUnreadableError('a.json', '/x/a.json', str(e)) from e
        assert raised.value.get_served_cause() == cause

    def test_a_failed_read_is_not_called_damaged_content(self):
        """The parquet library's error does not say which of the two it was."""
        with pytest.raises(ReportArtifactUnreadableError) as raised:
            try:
                raise PermissionError(13, 'Permission denied', '/x/a.parquet')
            except OSError as e:
                raise ReportArtifactUnreadableError('a.parquet', '/x/a.parquet', str(e)) from e
        assert raised.value.get_served_cause() == (
            'the file could not be read, or its content is damaged')

    @pytest.mark.parametrize('text', ['{"cut', '"my_secret_value"'])
    def test_a_damaged_end_of_a_sealed_day_says_which(self, monkeypatch, tmp_path, text):
        monkeypatch.setattr(union_module, '_cached_end_lines', lambda *key: (text, text))
        day = SimpleNamespace(path=tmp_path / 'a.parquet', size_bytes=1, modified_ns=1)
        for first, which in ((True, 'first'), (False, 'last')):
            with pytest.raises(ReportArtifactUnreadableError) as raised:
                union_module._day_end_record(day, first=first)
            assert raised.value.get_served_cause() == f'its {which} record is damaged'

    def test_a_failure_without_words_of_its_own_names_no_reason(self):
        fault = ReportArtifactUnreadableError('a.parquet', '/x/a.parquet', 'Invalid: /x/a.parquet')
        assert fault.get_served_cause() == 'its content is damaged'


class TestTheSchemaNamesTheOneShape:

    def test_every_operation_declares_the_envelope_and_none_the_frameworks_own(self, client):
        schema = client.get('/openapi.json').json()
        assert 'HTTPValidationError' not in json.dumps(schema)
        operations = [(path, operation) for path, methods in schema['paths'].items()
                      for operation in methods.values()]
        assert operations
        for path, operation in operations:
            declared = operation['responses']['default']['content']['application/json']['schema']
            assert declared['$ref'].endswith('/ApiErrorResponse'), path
