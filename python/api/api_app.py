"""
FiniexTestingIDE — HTTP API Application

Read-only FastAPI application over the data and the records this project already writes: market
data by venue, a run's persisted report sections, a sweep's ranked combinations, a live bot's
history across its restarts. Entry point: python/cli/api_server_cli.py

The routes are NOT listed here. What each one serves stands in the document it declares
(`describes(...)`, served from docs/consumer/); the architecture document keeps no route table
either, on purpose — a second list would be the copy nobody updates. `ROUTER_SURFACES` below is
the authoritative mount table.
"""

import textwrap
import time
from datetime import datetime, timezone
from typing import Dict, List

from fastapi import Depends, FastAPI, Query, Request, Response, Security
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute

from python.api.api_auth_setup import setup_api_auth
from python.api.api_contract import API_CONTRACT_VERSION, API_PREFIX, CHANGES, CONTRACT_HEADER
from python.api.api_error_catalog import (
    ARTIFACT_UNREADABLE,
    IDENTITY_UNBOUND,
    PICTURE_NOT_FOUND,
    STORE_INDEX_BUSY,
    api_error,
)
from python.api.api_route_documents import describes
from python.api.endpoints import (
    bars_router,
    broker_router,
    deployments_router,
    directory_router,
    docs_router,
    machine_router,
    reports_router,
    sweeps_router,
)
from python.api.head_request_middleware import HeadRequestMiddleware
from python.api.link_header_middleware import LinkHeaderMiddleware
from python.api.polled_route_access_filter import PolledRouteAccessFilter
from python.configuration.app_config_manager import AppConfigManager
from python.configuration.data_home import describe_data_home
from python.configuration.host_identity_manager import HostIdentityManager
from python.framework.activities.activity_registry_reader import ActivityRegistryReader
from python.framework.constants.recorded_stream_constants import UNIT_RECORDED_STREAMS_ROUTE
from python.framework.docs_search.docs_corpus import DOCS_ROOT
from python.framework.docs_search.docs_search_index import docs_search_index
from python.framework.exceptions.api_errors import ApiException
from python.framework.exceptions.file_lock_errors import FileLockHeldError
from python.framework.exceptions.report_artifact_errors import ReportArtifactUnreadableError
from python.framework.logging.bootstrap_logger import get_global_logger
from python.framework.store.abstract_store_index import set_process_lock_wait_s
from python.framework.store.session_store_roots import session_store_roots
from python.framework.types.api.api_identity_types import ApiConsumerIdentity
from python.framework.types.api.api_types import (
    ApiContractResponse,
    CallerResponse,
    DrawingTypesResponse,
    HealthResponse,
    TimeframeInfo,
    TimeframeListResponse,
    ValidationCheckListResponse,
    ValidationCheckRow,
)
from python.framework.types.api.mascot_picture_types import PictureListResponse
from python.framework.types.chart_types.indicator_series_entry_types import IndicatorSeriesEntry
from python.framework.utils.machine_resources_reader import MachineResourcesReader
from python.framework.utils.mascot_picture_catalog import (
    find_mascot_picture,
    load_mascot_index,
    mascot_picture_path,
)
from python.framework.utils.timeframe_config_utils import TimeframeConfig
from python.framework.validators.validation_check_catalog import VALIDATION_CHECKS

# Every gated router and the surface its grants name. The surface is the ROUTER's name, and a
# grant names the thing a route addresses — its first path parameter. So `bars:kraken_spot` is
# one venue's bar data, while a run report is addressed by a generated id nobody would write
# into a token and `reports:*` is the realistic grant there. One route names its thing by a query
# parameter instead, because a configuration's name is a path; it checks the name itself
# (`item_grant`).
#
# Declared at module level rather than inside the factory because it is the half of a PAIR: the
# other half is `ConsumerToken.GRANT_SURFACES`, the closed vocabulary a grant is parsed against.
# A test holds the two to the same set, so a router mounted under a surface no token can name —
# and a surface no router serves — fails there instead of becoming a denial nobody can explain.
ROUTER_SURFACES = (
    (broker_router.router, 'brokers'),
    (bars_router.router, 'bars'),
    (deployments_router.router, 'deployments'),
    (directory_router.router, 'directory'),
    (docs_router.router, 'docs'),
    (machine_router.router, 'machine'),
    (reports_router.router, 'reports'),
    (sweeps_router.router, 'sweeps'),
)

# The routes made to be polled. A client asks them every few seconds, so a successful answer stays
# out of the server's access log, which would otherwise write a line per reading and bury the
# requests that carry meaning; a failed answer is still logged. A route joins when its document
# recommends asking it in a steady rhythm (#595); a path is written as mounted, so a segment in
# braces stands for any run id (#611).
POLLED_PATHS = frozenset({
    '/api/v1/activities',
    '/api/v1/machine-resources',
    '/api/v1/reports/runs/{run_id}/state-frames/latest',
    f'/api/v1/reports/runs/{{run_id}}/{UNIT_RECORDED_STREAMS_ROUTE}',
})

# The bar routes answer with a bare array, so everything a consumer needs ABOUT the rows travels
# as a header. A browser hides every response header that is not CORS-safelisted, which made all
# seven invisible to the one consumer that is a browser — including the three that cannot be
# inferred from the rows at all (the time basis, the timezone and the price basis).
_BAR_HEADERS = ('X-Bar-Count', 'X-Bar-Total', 'X-Bar-Limit', 'X-Bar-Truncated',
                'X-Bar-Time-Basis', 'X-Bar-Timezone', 'X-Bar-Price-Basis')
_INDICATOR_HEADERS = ('X-Indicator-Smoothing', 'X-Indicator-Period', 'X-Indicator-Timeframe')

# How much of one CHANGES line the boot overview shows: the route and the gist. The full
# sentence is what `/api/v1/contract` serves.
_CHANGE_PREVIEW_CHARS = 96


def _describe_caller(request: Request, enforced: bool,
                     identities: Dict[str, ApiConsumerIdentity]) -> CallerResponse:
    """
    Say who the server takes this request's caller to be.

    The bearer check puts the verified consumer's name on `request.state.consumer`. While gating
    is off that check is not mounted, so nothing is there, and the answer names nobody, even
    when the caller sent a valid token.

    Args:
        request: The request being answered
        enforced: Whether the bearer check is mounted
        identities: Consumer name → identity, as the boot bound them

    Returns:
        The caller's client, account and grants, or just the gating state while it is off
    """
    consumer = getattr(request.state, 'consumer', None)
    if consumer is None:
        return CallerResponse(enforced=enforced)
    identity = identities.get(consumer)
    if identity is None:
        # The boot refuses a live token without an account, so a verified consumer with no
        # identity is a defect on this side. Answering it as an anonymous caller would hide it.
        raise api_error(IDENTITY_UNBOUND, consumer=consumer)
    return CallerResponse(
        enforced=enforced,
        client=identity.consumer,
        account=identity.account.account_id,
        account_kind=identity.account.kind,
        display_name=identity.account.display_name,
        profile_picture=identity.account.profile_picture,
        grants=list(identity.grants),
        note=identity.note,
    )


def _describe_the_api(app: FastAPI, app_version: str) -> List[str]:
    """
    The console overview printed once every route is mounted: which contract this process
    serves, what moved into it, and how many routes each surface carries.

    Args:
        app: The fully mounted application
        app_version: The app version from the configuration

    Returns:
        The lines to print — the routes COUNTED from the app, never taken from a list
    """
    # Counted from the ROUTERS the mount loop includes, not from `app.routes`: FastAPI keeps an
    # included router there as one wrapper object, so `app.routes` lists only the routes the
    # factory mounts itself — health, contract and the other app-level reads.
    top_level = sum(isinstance(route, APIRoute) and route.path.startswith('/api/v1')
                    for route in app.routes)
    per_surface = [(surface, sum(isinstance(route, APIRoute) for route in router.routes))
                   for router, surface in ROUTER_SURFACES]
    total = top_level + sum(count for _, count in per_surface)
    surfaces = ' · '.join(f'{surface} {count}' for surface, count in per_surface)

    lines = [
        f'📜 API contract {API_CONTRACT_VERSION} · app {app_version} · '
        f'{total} routes under /api/v1',
        f'   per surface: {surfaces} · top-level {top_level}',
        f'   moved into contract {API_CONTRACT_VERSION} ({len(CHANGES)}), '
        f'in full at GET /api/v1/contract:',
    ]
    lines.extend(
        f'     · {textwrap.shorten(change, width=_CHANGE_PREVIEW_CHARS, placeholder=" …")}'
        for change in CHANGES)
    return lines


# How long the server's readers wait for a store index another process is writing. Above the
# longest ordinary hold — a ledger rebuild, 3.5-6.4 s on the development container's bridged
# drive — and short of tying up a worker thread every route needs (#650)
API_INDEX_LOCK_WAIT_S = 10.0

# What a busy index answer tells a client to wait before it asks again
STORE_INDEX_RETRY_AFTER_S = 5


def create_app() -> FastAPI:
    """
    Create and configure the FastAPI application.

    Returns:
        Configured FastAPI instance with CORS, error handler, and routes registered.
    """
    set_process_lock_wait_s(API_INDEX_LOCK_WAIT_S)
    app_version = AppConfigManager().get_version()
    # When THIS process started serving — a provenance stamp, so the wall clock is right for it
    # (§9) — and the monotonic reading the uptime is measured from, so a clock step cannot make
    # the server look younger or older than it is.
    started_at = datetime.now(timezone.utc)
    started_monotonic = time.monotonic()
    # Built here, so its first processor sample is the server's start and the first reading
    # already has a window to measure over (#595)
    machine_reader = MachineResourcesReader()
    machine_thresholds = AppConfigManager().get_machine_resources_config()
    state_frames_thresholds = AppConfigManager().get_state_frames_api_config()
    host_name = AppConfigManager().get_api_host_name()
    auth = setup_api_auth()
    print(auth.boot_line)
    # Which data home this server reads its stores from — the one its sessions write (#598)
    print(describe_data_home())
    # Which installation this server answers for, the two names /health serves
    host_id_at_start = HostIdentityManager().read_host_id()
    print(f"🆔 Installation: {host_id_at_start or 'no identity to read'} · {host_name or 'no name set'}")

    # Every protected router carries the bearer check, and it is mounted on the ROUTER rather
    # than on its routes: a route added later inherits it by construction, so the failure this
    # exists to prevent — an endpoint shipped unprotected because somebody forgot — cannot be
    # reached by forgetting. Empty while no consumer is configured (the scaffold state).
    guarded = [Depends(auth.bearer)] if auth.bearer is not None else []

    # The schema and its two browsers are DEVELOPMENT surfaces, and they are switched off the
    # moment a consumer is configured. Three properties make this the seam rather than a
    # nicety. FastAPI mounts them at the APP ROOT, outside `/api/v1`, so a reverse proxy
    # scoped to the versioned prefix does not reach them either way. Authentication is
    # attached per ROUTER (below), which cannot cover a route the framework mounts itself.
    # And the walk that proves no identity route is ungated filters on a path parameter, so a
    # parameterless root route is outside it BY CONSTRUCTION — it reports nothing because it
    # never looks. Gating them instead of removing them would not work: Swagger UI fetches the
    # schema from the browser with no bearer, so a gated `/docs` is a broken `/docs`.
    interactive = auth.bearer is None
    app = FastAPI(
        title='FiniexTestingIDE API',
        version=app_version,
        description='Read-only HTTP interface for tick and bar data.',
        openapi_url='/openapi.json' if interactive else None,
        docs_url='/docs' if interactive else None,
        redoc_url='/redoc' if interactive else None,
    )
    # What the machine routes read, built once per application (#595, #603)
    app.state.machine_reader = machine_reader
    app.state.machine_thresholds = machine_thresholds
    # The roots a session writes into, whose filesystems the machine view measures (#632)
    app.state.session_store_roots = session_store_roots()
    # When the latest-frame route reads a session's recording as stopped (#611)
    app.state.state_frames_thresholds = state_frames_thresholds
    # The runs the run list has read as ended: an ended recording cannot change, so their streams
    # are not read again while the application runs (#611)
    app.state.ended_recordings = set()
    app.state.activity_reader = ActivityRegistryReader()
    # What each caller holds, for the routes that name a thing by a query parameter (#674)
    app.state.token_registry = auth.registry

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            'http://localhost:5173',
            'http://127.0.0.1:5173',
            'http://localhost:8000',
            'http://127.0.0.1:8000',
        ],
        allow_methods=['GET', 'HEAD'],
        allow_headers=['*'],
        # A browser hides every response header that is not CORS-safelisted, so without this
        # a cross-origin client sees the STATUS of a 401 or 429 and neither the scheme to
        # retry with nor how long to wait. Measured by the package's author against their own
        # client; invisible from here, because our other consumer is server-side.
        expose_headers=['WWW-Authenticate', 'Retry-After', 'Link', CONTRACT_HEADER,
                        *_BAR_HEADERS, *_INDICATOR_HEADERS],
    )
    # Added BEFORE the HEAD middleware so it ends up INSIDE it: the outermost middleware is the
    # one added last, and the HEAD middleware passes a copy of the scope, so anything wrapped
    # around it would find no matched route on a HEAD request.
    app.add_middleware(LinkHeaderMiddleware)
    # Every GET route answers HEAD too, the way HTTP expects — a consumer reading only the
    # contract header asks with HEAD, and FastAPI alone refuses that with a 405.
    app.add_middleware(HeadRequestMiddleware)

    @app.middleware('http')
    async def stamp_the_contract(request: Request, call_next):
        """
        Put the contract version on EVERY response, including the refusals.

        On every response because that is what makes a saved fixture self-describing: a
        consumer records our answer as a mock, and the number it was captured under travels
        with it. Their test then asserts locally, with no connection — which is the whole
        reason this is a header rather than only a route.
        """
        response = await call_next(request)
        response.headers[CONTRACT_HEADER] = str(API_CONTRACT_VERSION)
        return response

    @app.exception_handler(ApiException)
    async def api_exception_handler(request: Request, exc: ApiException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={'error': exc.error, 'detail': exc.detail},
            headers=exc.headers,
        )

    @app.exception_handler(ReportArtifactUnreadableError)
    async def artifact_unreadable_handler(
        request: Request, exc: ReportArtifactUnreadableError,
    ) -> JSONResponse:
        # One answer for every route that reads a stored artifact: a record that no longer matches
        # its model is a known condition, never an unexplained server error
        return await api_exception_handler(request, api_error(ARTIFACT_UNREADABLE, reason=str(exc)))

    @app.exception_handler(FileLockHeldError)
    async def store_index_busy_handler(request: Request, exc: FileLockHeldError) -> JSONResponse:
        # A store index another process held past the server's wait (#650). The holder's note names a
        # process and its command line: it stays in this server's log and is never served
        get_global_logger().warning(f'⚠️ {request.url.path} answered 503: {exc}')
        index = exc.path.stem.replace('_', ' ')
        return await api_exception_handler(request, api_error(
            STORE_INDEX_BUSY, headers={'Retry-After': str(STORE_INDEX_RETRY_AFTER_S)}, index=index))

    @app.get('/api/v1/health', response_model=HealthResponse,
             openapi_extra=describes('server'))
    def health() -> HealthResponse:
        return HealthResponse(status='ok', version=app_version,
                              started_at=started_at.isoformat(),
                              uptime_s=round(time.monotonic() - started_monotonic, 1),
                              host_id=HostIdentityManager().read_host_id(),
                              host_name=host_name)

    # Open beside /health, decided rather than inherited: a timeframe list is the app's own
    # static configuration, not data about a venue or a run, and it is none of the
    # surfaces a grant can name. Gating it would make a market-data grant the precondition for
    # a list that reveals nothing about market data.
    # Open beside /health for the same reason: a consumer has to be able to ask which contract
    # they are talking to BEFORE they hold a token, or a version mismatch and a credential
    # failure look alike from outside.
    @app.get('/api/v1/contract', response_model=ApiContractResponse,
             openapi_extra=describes('contract-log'))
    def api_contract() -> ApiContractResponse:
        return ApiContractResponse(
            contract=API_CONTRACT_VERSION, app_version=app_version, changes=CHANGES)

    @app.get('/api/v1/timeframes', response_model=TimeframeListResponse,
             openapi_extra=describes('server'))
    def list_timeframes() -> TimeframeListResponse:
        return TimeframeListResponse(timeframes=[
            TimeframeInfo(name=tf, minutes=TimeframeConfig.get_minutes(tf))
            for tf in TimeframeConfig.sorted()
        ])

    # Open beside /timeframes for the same reason: the check vocabulary is the app's own static
    # declaration — what an id MEANS — and says nothing about a venue, a run or an account.
    @app.get('/api/v1/validation-checks', response_model=ValidationCheckListResponse,
             openapi_extra=describes('server'))
    def list_validation_checks() -> ValidationCheckListResponse:
        return ValidationCheckListResponse(checks=[
            ValidationCheckRow(check=info.check, title=info.title, description=info.description)
            for info in VALIDATION_CHECKS
        ])

    # Open beside /timeframes for the same reason: the drawing vocabulary is the app's own static
    # declaration — what a served drawing's fields MEAN — and says nothing about a venue, a run or
    # an account (#379)
    @app.get('/api/v1/drawing-types', response_model=DrawingTypesResponse,
             openapi_extra=describes('indicator-series'))
    def describe_drawing_types() -> DrawingTypesResponse:
        return DrawingTypesResponse(
            indicator_series=IndicatorSeriesEntry.model_json_schema(mode='serialization'))

    # Open beside /timeframes for the same reason: the pictures are the app's own marks, shipped
    # with it, and say nothing about a venue, a run or an account. Open also because a browser
    # loads a picture through an image element, which sends no bearer token. The file route takes
    # the id as a query parameter, as the mascot set's own route does: a path parameter is how a
    # route names something the installation HOLDS, and every such route sits on a grant surface
    @app.get('/api/v1/pictures', response_model=PictureListResponse,
             openapi_extra=describes('server'))
    def list_pictures() -> PictureListResponse:
        index = load_mascot_index()
        return PictureListResponse(pictures=index.pictures, rights_notice=index.rights.notice)

    @app.get('/api/v1/pictures/file', response_class=FileResponse,
             responses={200: {'content': {'image/png': {}}}},
             openapi_extra=describes('server'))
    def serve_picture(
        request: Request,
        picture_id: str = Query(..., description='The id GET /api/v1/pictures lists'),
    ) -> Response:
        picture = find_mascot_picture(picture_id)
        if picture is None:
            raise api_error(PICTURE_NOT_FOUND, picture_id=picture_id)
        # The set's hash is the tag: it moves only when the picture does, on every server alike
        headers = {'ETag': f'"{picture.sha256}"', 'Cache-Control': 'public, max-age=3600'}
        if request.headers.get('if-none-match') == headers['ETag']:
            return Response(status_code=304, headers=headers)
        return FileResponse(mascot_picture_path(picture), headers=headers)

    # Token-only, and it takes no grant: it is about the CALLER — what the application says
    # about whoever asks — and there is no path parameter for a grant to name. Deliberately not
    # in ROUTER_SURFACES — a surface here would be a grant a token needs in order to ask what it
    # holds.
    @app.get('/api/v1/caller', response_model=CallerResponse, dependencies=guarded,
             openapi_extra=describes('server'))
    def caller(request: Request) -> CallerResponse:
        return _describe_caller(request, auth.bearer is not None, auth.identities)

    PolledRouteAccessFilter.install(POLLED_PATHS)

    for router, surface in ROUTER_SURFACES:
        app.include_router(
            router,
            prefix=API_PREFIX,
            dependencies=guarded + [Security(auth.grant, scopes=[surface])],
        )

    # Read the served documents HERE rather than on the first request that asks for one.
    # Building the index is almost entirely file reading, and these documents ship with the
    # server: a change to them is a deployment, and a deployment restarts this process.
    documents = docs_search_index(DOCS_ROOT)
    # Generate the schema here for the same reason. It is the only enumeration that descends
    # into the included routers, so the document index reads which routes name each document
    # from it — 323 ms on the first call and nothing on every later one, measured 2026-10-06.
    app.openapi()

    print('\n'.join(_describe_the_api(app, app_version)))
    print(f'   {len(documents.get_names())} document(s) served, '
          f'{documents.get_passage_count()} passage(s) searchable')
    return app
