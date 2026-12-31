"""
The API's error vocabulary — every answer that is not a success, declared once.

Each entry pairs an HTTP status with the CAUSE a consumer renders and the sentence it reads. The
code is for a program to branch on; the sentence is written for the PERSON reading the answer, so
a consumer may show it as it comes — it names what happened and, where the remedy is a setting,
the setting, never a field of a response or the code behind it. One declared exception: an
unreadable record names the fields that no longer match, because they are the fault. Before
this catalog the codes were string literals at the raising line: the same `run_not_found` sentence
stood in two routes, the same `invalid_limit` in two more, and eight different absences on the
bars and broker routes shared one bare `not_found` — a code that tells a consumer a status it
already has and nothing it can act on (contract 6).

A route raises `api_error(KIND, **values)`, never an `ApiException` with a literal code. The
authentication answers are the one exception, and a deliberate one: their codes belong to the
shared `finiex_auth` package and reach the API through the error factory in `api_auth_setup.py`.

Held by `tests/framework/api/test_api_error_catalog.py`: every code is unique, every entry is
raised somewhere, no route raises a literal, and the error table in `docs/consumer/errors.md`
lists exactly these codes.
"""

from typing import Dict, Optional, Tuple

from python.framework.exceptions.api_errors import ApiException
from python.framework.types.api.api_error_types import ApiErrorKind

# --- Reports: a run and its sections ---------------------------------------------------------

RUN_NOT_FOUND = ApiErrorKind(404, 'run_not_found', "No run '{run_id}' in the run index")
REPORTS_NOT_COMMISSIONED = ApiErrorKind(
    404, 'reports_not_commissioned',
    "Run '{run_id}' was started without report artifacts (reporting: none)")
RUN_NOT_COMPLETED = ApiErrorKind(
    404, 'run_not_completed',
    "Run '{run_id}' has no report artifacts yet — it is still running, or it ended before its "
    "report phase; from here the two look the same")
ARTIFACT_NOT_PRODUCED = ApiErrorKind(
    404, 'artifact_not_produced',
    "Run '{run_id}' has {artifact_count} report section(s), but not {section}: this kind of run "
    "does not produce it, or it ended without anything to put in it. The run list shows which "
    "sections it has")
ARTIFACT_UNREADABLE = ApiErrorKind(
    409, 'artifact_unreadable',
    "The record '{artifact}'{run} cannot be read by this server — it was most likely written by an "
    "older schema. A backtest can be run again; a session's record cannot, and stays as it was "
    'written. Cause: {cause}')
CONFIG_SNAPSHOT_MISSING = ApiErrorKind(
    404, 'config_snapshot_missing',
    "Run '{run_id}' declares a configuration snapshot that was never filed")
RENDERED_CONFIG_MISSING = ApiErrorKind(
    404, 'rendered_config_missing',
    "Run '{run_id}' has no rendered configuration on record — it is older than the record, or the "
    "document could not be kept or is gone; the configuration it was given may still be served")
RUN_HEADER_MISSING = ApiErrorKind(
    404, 'run_header_missing',
    "Run '{run_id}' is listed in the run index, but its header file is missing — if the run is "
    "gone, a rebuild of the run index drops its row")
INVALID_TIMESTAMP = ApiErrorKind(
    400, 'invalid_timestamp', "'{field}' must be ISO-8601, got '{value}'")
STATE_FRAMES_NOT_RECORDED = ApiErrorKind(
    404, 'state_frames_not_recorded',
    "Run '{run_id}' records no state frames — a session from before they were recorded, one with "
    "the recording switched off (state_frames.enabled in its profile), or a backtest, whose "
    "scenarios' frames their units' recorded streams serve")
STATE_FRAME_NOT_WRITTEN_YET = ApiErrorKind(
    404, 'state_frame_not_written_yet',
    "Run '{run_id}' has opened its streams and not written their first lines yet — its first "
    "state frame, or an indicator series' header — ask again after one cadence")
STREAMS_NOT_RECORDED = ApiErrorKind(
    404, 'streams_not_recorded',
    "This unit of run '{run_id}' has recorded no stream over time — neither state frames nor an "
    "indicator series. A backtest records them only where its scenario asks for them, and while it "
    "runs, a scenario whose turn has not come has none yet; a session from before its streams were "
    "recorded or with the recording switched off has none")
UNIT_NOT_FOUND = ApiErrorKind(
    404, 'unit_not_found', "Run '{run_id}' records no unit named '{unit_name}'")

# --- Market data: brokers, symbols, bars, coverage -------------------------------------------

BROKER_NOT_FOUND = ApiErrorKind(404, 'broker_not_found', "No broker '{broker}' in the bar index")
SYMBOL_NOT_FOUND = ApiErrorKind(
    404, 'symbol_not_found', "No symbol '{symbol}' for broker '{broker}' in the bar index")
NO_BARS_INDEXED = ApiErrorKind(
    404, 'no_bars_indexed', "The bar index lists '{broker}/{symbol}' but holds no bars for it")
TIMEFRAME_NOT_RENDERED = ApiErrorKind(
    404, 'timeframe_not_rendered', "No bars for '{broker}/{symbol}' at timeframe '{timeframe}'")
COVERAGE_REPORT_UNAVAILABLE = ApiErrorKind(
    404, 'coverage_report_unavailable',
    "No coverage report for '{broker}/{symbol}' — the coverage cache holds none for it yet")
NO_BARS_IN_RANGE = ApiErrorKind(
    404, 'no_bars_in_range', "No bars for '{broker}/{symbol}' in the requested range")
BAR_FILE_MISSING = ApiErrorKind(
    404, 'bar_file_missing',
    "The bar index lists '{broker}/{symbol}' at timeframe '{timeframe}', but its bar file is "
    'missing — rendering the bars again, or a rebuild of the bar index, sets it right')
INVALID_TIMEFRAME = ApiErrorKind(
    400, 'invalid_timeframe', "Timeframe '{timeframe}' is not valid. Valid: {valid}")
INVALID_LIMIT = ApiErrorKind(
    400, 'invalid_limit', "'limit' must be between 1 and {maximum}, got {limit}.")
INVALID_PERIOD = ApiErrorKind(
    400, 'invalid_period', "'period' must be between 1 and {maximum}, got {period}.")
INVALID_RANGE = ApiErrorKind(400, 'invalid_range', "'from' must be earlier than 'to'.")
MARKET_TYPE_NOT_CONFIGURED = ApiErrorKind(
    500, 'market_type_not_configured', "No market_type configured for broker '{broker}'")

# --- Ledger: deployments and sweeps ----------------------------------------------------------

DEPLOYMENT_NOT_FOUND = ApiErrorKind(
    404, 'deployment_not_found',
    "No deployment '{deployment_id}': no session in the run index and no row in the run-results "
    'ledger names it')
SWEEP_NOT_FOUND = ApiErrorKind(
    404, 'sweep_not_found', "No sweep '{sweep_id}' in the run-results ledger")
SWEEP_OBJECTIVE_UNRANKABLE = ApiErrorKind(
    409, 'sweep_objective_unrankable',
    "Sweep '{sweep_id}' recorded '{objective}' as the figure to rank by, and that figure cannot "
    "order its combinations: it is not a number, or a run can leave it undefined")

# --- Directory: every configuration that can start a run --------------------------------------

CONFIG_FILE_NOT_FOUND = ApiErrorKind(
    404, 'config_file_not_found', "No configuration '{configuration_name}' in the directory")

# --- Documentation: the served documents and the search over them -----------------------------

DOCUMENT_NOT_FOUND = ApiErrorKind(
    404, 'document_not_found',
    "No document '{name}' on this server. GET /api/v1/docs lists the ones it carries")
EMPTY_QUERY = ApiErrorKind(
    400, 'empty_query', "'q' must not be empty — it is what gets searched for")
QUERY_TOO_LONG = ApiErrorKind(
    400, 'query_too_long',
    "'q' must be at most {maximum} characters, got {length} — a search is a few words, and a "
    'longer one is scored against every section for nothing')
TERM_NOT_FOUND = ApiErrorKind(
    404, 'term_not_found',
    "No glossary term '{term_id}' on this server. GET /api/v1/docs/terms lists the ones it serves")

# --- Pictures: the Finiex marks the server carries --------------------------------------------

PICTURE_NOT_FOUND = ApiErrorKind(
    404, 'picture_not_found',
    "No picture '{picture_id}' on this server. GET /api/v1/pictures lists the ones it carries")

# --- The machine: what runs on it --------------------------------------------------------------

ACTIVITY_REGISTRY_UNREADABLE = ApiErrorKind(
    500, 'activity_registry_unreadable',
    'The list of what runs on this machine could not be read ({reason}) — the server cannot say '
    'what runs, which is not the same as nothing running')

# --- Stores: an index another process is writing ----------------------------------------------

STORE_INDEX_BUSY = ApiErrorKind(
    503, 'store_index_busy',
    'The {index} is being written by another process and did not come free in time; try again in '
    'a few seconds')

# --- Requests no route answered, and faults no route named ------------------------------------

INVALID_REQUEST = ApiErrorKind(422, 'invalid_request', '{faults}')
ROUTE_NOT_FOUND = ApiErrorKind(
    404, 'route_not_found',
    "This server has no route '{path}'. GET /api/v1/docs lists the documents that describe its "
    'routes')
METHOD_NOT_ALLOWED = ApiErrorKind(
    405, 'method_not_allowed', "The route '{path}' does not answer {method}; the Allow header "
    'names what it answers')
INTERNAL_ERROR = ApiErrorKind(
    500, 'internal_error',
    'A fault on this side ended the request; the server has logged it. The same request may meet '
    'it again')

# --- Identity ---------------------------------------------------------------------------------

IDENTITY_UNBOUND = ApiErrorKind(
    500, 'identity_unbound',
    'Consumer {consumer!r} was authenticated but is bound to no account.')

# Every entry above, for the completeness test and the documentation table.
API_ERRORS: Tuple[ApiErrorKind, ...] = (
    RUN_NOT_FOUND, REPORTS_NOT_COMMISSIONED, RUN_NOT_COMPLETED, ARTIFACT_NOT_PRODUCED,
    ARTIFACT_UNREADABLE, CONFIG_SNAPSHOT_MISSING, RENDERED_CONFIG_MISSING,
    RUN_HEADER_MISSING, INVALID_TIMESTAMP,
    STATE_FRAMES_NOT_RECORDED, STATE_FRAME_NOT_WRITTEN_YET, STREAMS_NOT_RECORDED, UNIT_NOT_FOUND,
    BROKER_NOT_FOUND, SYMBOL_NOT_FOUND, NO_BARS_INDEXED, TIMEFRAME_NOT_RENDERED,
    COVERAGE_REPORT_UNAVAILABLE, NO_BARS_IN_RANGE, BAR_FILE_MISSING, INVALID_TIMEFRAME, INVALID_LIMIT,
    INVALID_PERIOD, INVALID_RANGE, MARKET_TYPE_NOT_CONFIGURED,
    DEPLOYMENT_NOT_FOUND, SWEEP_NOT_FOUND, SWEEP_OBJECTIVE_UNRANKABLE,
    CONFIG_FILE_NOT_FOUND,
    DOCUMENT_NOT_FOUND, EMPTY_QUERY, QUERY_TOO_LONG, TERM_NOT_FOUND,
    PICTURE_NOT_FOUND,
    ACTIVITY_REGISTRY_UNREADABLE,
    STORE_INDEX_BUSY,
    INVALID_REQUEST, ROUTE_NOT_FOUND, METHOD_NOT_ALLOWED, INTERNAL_ERROR,
    IDENTITY_UNBOUND,
)


def api_error(kind: ApiErrorKind, headers: Optional[Dict[str, str]] = None,
              **values: object) -> ApiException:
    """
    The exception a route raises for one catalog entry.

    Args:
        kind: The catalog entry
        headers: Response headers the answer needs to be actionable, such as `Retry-After`
        values: The placeholders its message names

    Returns:
        The ApiException carrying the entry's status, code and filled sentence
    """
    return ApiException(kind.status, kind.code, kind.message.format(**values), headers=headers)
