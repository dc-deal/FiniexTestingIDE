# API Endpoint Tests

Tests for all FiniexTestingIDE HTTP API endpoints. Uses `FastAPI TestClient` with mocked data managers — no parquet files or bar index required.

**Suite:** `tests/framework/api/test_api_endpoints.py`
**Runner:** `🧩 Pytest: API Endpoints (All)` or `pytest tests/framework/api/ -v`

## Coverage

| Class | Test | Validates |
|---|---|---|
| `TestTimeframes` | `test_list_timeframes_structure` | Response has `timeframes` list, each entry has `name` and `minutes` |
| `TestTimeframes` | `test_list_timeframes_contains_known_entries` | M1=1min, H1=60min, D1=1440min are present and correct |
| `TestTimeframes` | `test_timeframes_sorted_ascending_by_minutes` | List is sorted from shortest to longest bar duration |
| `TestTimeframes` | `test_the_validation_checks_are_the_catalog` | `/validation-checks` serves exactly the check catalog, keyed on `check` |
| `TestTimeframes` | `test_the_drawing_types_are_the_entry_schema` | `/drawing-types` serves the JSON Schema of a served indicator series entry, the style vocabulary in its definitions (#379) |
| `TestHealth` | `test_health_ok` | Status + version in response |
| `TestHealth` | `test_it_says_which_installation_answers` | `host_id` is the identity a run's rows state, `host_name` null by default |
| `TestHealth` | `test_a_configured_name_is_served` | `host_name` comes from the installation's configuration |
| `TestHealth` | `test_it_keeps_answering_where_the_identity_cannot_be_read` | 200 with `host_id` null |
| `TestBrokers` | `test_list_brokers` | Broker list from mocked index |
| `TestSymbols` | `test_list_symbols` | Symbols with correct `market_type`, and `tick_size` from the broker configuration — null for a symbol it does not name |
| `TestSymbols` | `test_list_symbols_when_the_broker_configuration_cannot_be_read` | 200, every `tick_size` null — the list does not depend on the configuration |
| `TestSymbols` | `test_unknown_broker_returns_404` | 404 + `error: broker_not_found` |
| `TestCoverage` | `test_coverage_ok` | start/end/timeframes fields present |
| `TestCoverage` | `test_unknown_symbol_returns_404` | 404 + `error: symbol_not_found` |
| `TestBars` | `test_bars_ok` | OHLCV shape, correct field names |
| `TestBars` | `test_bars_carry_the_tick_count` | `tc` per bar — how busy the market was, on feeds whose volume is 0.0 |
| `TestBars` | `test_a_bare_number_is_refused_rather_than_read_as_unix_seconds` | `from=2026` and Unix seconds: 400 + `error: invalid_timestamp` |
| `TestBars` | `test_a_cut_response_says_that_it_was_cut` | `X-Bar-Truncated` / `Count` / `Total` / `Limit` on a capped range |
| `TestBars` | `test_a_complete_response_says_it_was_not_cut` | the same headers on an uncut range |
| `TestBars` | `test_every_response_states_its_own_semantics` | `X-Bar-Time-Basis` `open` · `X-Bar-Timezone` `UTC` · `X-Bar-Price-Basis` `order_driven` (the file's stamp) |
| `TestBars` | `test_a_limit_above_the_cap_is_refused_rather_than_clamped` | 400 + `error: invalid_limit` |
| `TestBars` | `test_a_limit_below_one_is_refused` | 400 + `error: invalid_limit` |
| `TestBars` | `test_invalid_timeframe_returns_400` | 400 + `error: invalid_timeframe` |
| `TestBars` | `test_from_after_to_returns_400` | 400 + `error: invalid_range` |
| `TestBars` | `test_unknown_broker_returns_404` | 404 + `error: broker_not_found` |
| `TestReportRuns` | `test_list_runs` | Run index: `count`, newest-first order, `group` + `name` per row |
| `TestReportRuns` | `test_a_row_says_how_many_of_its_units_succeeded` | Each row serves `total_units`, `failed_count` and `succeeded_count` — 3, 1, 2 — and null for a run whose counts nobody recorded (#666) |
| `TestReportRuns` | `test_no_persisted_run_is_not_an_error` | Empty store returns `200` with an empty index, not 404 |

## Authentication (`test_api_auth.py`)

The API answered anyone who could reach it, and CORS is not access control — it is a browser
mechanism that a non-browser client simply does not consult. Two halves are tested, and the second
is the one that gets forgotten.

| Test class | What it pins |
|---|---|
| `TestTheScaffoldStateChangesNothing` | With no consumer configured every route still answers — the rollout's first step has to be byte-identical, or it is not reversible |
| `TestATokenIsRequired` | 401 without a header and for an unknown token; `WWW-Authenticate: Bearer` on the refusal, so a client can tell a dead credential from a transport fault; `/health` stays open |
| `TestHoldingATokenIsNotHoldingAGrant` | The walk over every identity route with a token holding NOTHING (403 required on each); a market-data token reaches its broker and is refused on a report; a grant for one broker does not carry to another |
| `TestTheTokenFileIsRefusedWhenItIsTheTrackedOne` | Against real files at their real paths in a throwaway tree: a live token answering from the committed `inbound/` file refuses the boot, and that refusal comes BEFORE the missing-account one, the parse and the account binding — each of those would tell the operator to edit a file whose only right edit is moving the key out; the consumer is named and its token never is. An entry not declared off counts as live, a value the token model cannot read included; one declared off in any spelling the model reads passes. The workspace file is not mistaken for the tracked one, an inactive entry there is fine, which is what lets the placeholder carry examples, and the path the loader REALLY answers from under isolation is recognised. The earlier version passed a path string of the flat layout, so it stayed green while the check never fired on the real path |
| `TestTheSurfaceVocabularyIsClosed` | An unknown surface fails when the token is parsed, not at request time; and the vocabulary is held to the same set as `api_app.ROUTER_SURFACES`, so a router mounted under a surface no token can name — or a surface no router serves — fails here rather than becoming a denial nobody can explain |
| `TestACollectionRouteIsGatedToo` | The hole the walk cannot see: a route with no path parameter had nothing for a grant to be about, so `/reports/runs`, `/sweeps` and `/deployments` would answer any authenticated token. Refusal and admission are both named by hand — a new collection route needs its own pair or nothing looks at it |
| `TestTheAppLevelRoutesAreADecision` | Without a grant the application only describes itself: `/timeframes`, `/validation-checks`, `/fields`, `/drawing-types` and the two picture routes open beside `/health`; `/brokers` refused without a `brokers` grant and reached with any; `/machine-resources` and `/activities` needing a token, refused without a `machine` grant and reached with one — pinned so none drifts back to being accidental |
| `TestTheCallerRouteSaysWhoIsCalling` | `/caller` (#551): a valid token is answered with its client, account, account kind, display name, profile picture, grants as a list and note; a wrong token is a 401 with `WWW-Authenticate: Bearer`, and so is no header; a token holding NOTHING still reaches it, because it is about the caller and token-only; with gating off it names nobody even for a valid token (`enforced: false`), and the real scaffold boot answers the same; the real boot from files on disk reaches the route; a verified consumer with no account is a 500 `identity_unbound`, not an anonymous caller; the route is on no grant surface; and it answers under contract 4 or later, which catches a forgotten bump |
| `TestTheSchemaSurfaceIsOffWhereItCannotBeGuarded` | `/openapi.json`, `/docs` and `/redoc` are FastAPI's own routes at the APP ROOT — outside `/api/v1`, uncoverable by a router dependency, and outside the walk by construction (it filters on a path parameter). They are tied to the auth posture instead: present while nobody is configured, gone once somebody is, and a token does not bring them back |
| `TestTheCorsPreflightIsNeverGated` | An `OPTIONS` without `Authorization` is not refused, and `WWW-Authenticate` / `Retry-After` are exposed — invisible from every seat but a browser's |
| `TestTheRegistryNeverHoldsAToken` | The in-memory registry stores only digests — the credentials FILE holds the plaintext — and the boot line names consumers and never tokens |

The walk names one identity route per router as `required`: a router dropping out of the app would
otherwise leave it green while the surface it gated went unreachable.

## Accounts (`test_api_accounts.py`)

A token says which client is calling and never said on whose behalf — which the first write
surface needs, because a run started through the API has to record its principal. So every token entry
names an account, switched off or not, and the boot refuses a live token whose account does not
exist or is switched off.
The file-based tests run in a throwaway tree as the working directory, with config isolation
switched off where the case is about the workspace copy.

| Test class | What it pins |
|---|---|
| `TestTheAccountIdIsTheBotIdShape` | For every id in the list, a bot id and an account id agree on whether it is usable — one shared predicate, held behaviourally so a drifted copy would split them |
| `TestTheOperatorIsNotAnAccount` | `operator` is refused as an account, as a token's account, and in an accounts file at parse |
| `TestTheAccountModel` | `person` and `service` are the kinds; an unknown kind and a misspelled field are refused rather than dropped |
| `TestTheAccountsFile` | No file is no account and not an error; the key is the id; an id named twice is refused (JSON keeps the last); the workspace copy takes precedence; the tracked placeholder holds none |
| `TestEveryTokenNamesAnAccount` | Entries without an account are refused ALL AT ONCE with the command and the restart, and a switched-off entry is refused too — off is one flag from on; an unknown and a switched-off account are refused; a switched-off token may name an account that does not exist; a bound consumer carries its account and its grants as a list; the boot line names the account; `setup_api_auth` hands the identities to the bundle |
| `TestTheTokenLoaderHonoursConfigIsolation` | Under isolation only the tracked copy answers, without it the workspace does |
| `TestTheCommandsWriteNothing` | `account` prints the whole file when none exists and only the entry to paste when one does, refuses an existing id and `operator`; `mint` carries its account, refuses an unknown or malformed one, says what the boot needs when no accounts file exists, and is a usage error without `--account`; neither changes a file |

## Contract (`TestTheContractSaysWhatItIs`)

The app version moves every release; the contract moves when a route or a response model does —
or when a field starts to mean something else. Every response carries `X-Api-Contract`, a refusal
included, so a saved fixture is self-describing; `/contract` names both clocks, agrees with the
header and is open like `/health`. And the contract log's newest `## Version N` heading is held to
`API_CONTRACT_VERSION`, newest first: the server serves only the current version's lines, so a bump
that skipped the log would leave a gap no consumer could see. The overview a starting server
prints names the contract, previews each of its changes, and counts the routes it mounted — that
count is held to the OpenAPI schema, so a router the count misses fails here.

## Directory routes (`test_directory_endpoint.py`)

`TestDirectory` pins the router's wiring over a directory double: the list serves its rows and
declares `key = ["configuration_name"]` (a file that never ran is a row with `run_count: 0`), a
variant's row serves its conflicts, its kind and its base, `refresh`
reaches the directory, a known file's detail is served, and an unknown one is
`config_file_not_found`. What a row SAYS is the config directory suite's
([Config Directory Tests](config_directory_tests.md)). Gating: the
collection route has its refused/admitted pair in `TestACollectionRouteIsGatedToo`. The entry route
takes its name as a query parameter, which the auth walk cannot see, so `TestAGrantOnOneConfiguration`
(`test_api_auth.py`) holds it: the list serves and counts only what the caller holds, the entry is
refused without its grant whether or not the file exists, and both are open while gating is off.

## One shape for every refusal (`test_error_answers.py`)

Asked over real requests, because half of these answers are made by the web framework and stand in no
route. Every answer is held to exactly `error` and `detail` and to the contract header.

| Class | What it holds |
|---|---|
| `TestAMalformedRequest` | 422 `invalid_request`: every fault in one sentence, each naming the parameter, what it takes and what was sent; a long value is repeated only in part |
| `TestARequestNoRouteAnswers` | an unknown path is `route_not_found`, a wrong method `method_not_allowed` with its `Allow` header |
| `TestAFaultNobodyNamed` | an unhandled fault is `internal_error` with the contract and the CORS header, its text only in the log; so is any other status the framework raises |
| `TestABarFileThatIsGone` | a bar file the index lists and the disk does not hold is `bar_file_missing`, on both routes that read one |
| `TestARecordThatCannotBeRead` | the 409 of an unreadable record names the run, the record and the failing field; a stored key, a stored value and the server's path stay in the log. Another format version, a file of another stream and a damaged line say so |
| `TestWhatAnUnreadableRecordMaySay` | a field the model does not know is not named, because its name comes out of the record; a failed read is not called damaged content, and a damaged end of a sealed day says which end |
| `TestTheSchemaNamesTheOneShape` | every operation of the schema declares the envelope, and the framework's own error model stands nowhere |

## Error vocabulary (`test_api_error_catalog.py`)

Every error the API answers with is declared once in `python/api/api_error_catalog.py` (a
declaration earns its place only with a test that it is complete). `TestTheCatalogIsOneVocabulary`
holds the constants to `API_ERRORS`, keeps every code unique, refuses a bare `not_found` — a code
that states the status and no cause — and fills every sentence from its own placeholders.
`TestTheRoutesRaiseOnlyFromIt` walks the AST of every API module: no route builds an `ApiException`
with a literal code (the auth error factory is the one exception, its codes are `finiex_auth`'s),
and every entry is raised somewhere. `TestTheDocumentedTableIsTheVocabulary` holds the error table
in `api_server_architecture.md` to the catalog plus `finiex_auth`'s `AuthErrorCode`, both ways.

A missing report section names its cause from the run's index row —
`TestAMissingSectionSaysWhy` in `test_reports_endpoint.py`: `reports_not_commissioned` for a run
started with `reporting: none`, `run_not_completed` for one with no artifact yet,
`artifact_not_produced` for a section the run did not write.

The order-event stream (#362) is served from the run's stream file —
`TestTheOrderEventStream` in `test_reports_endpoint.py`: every step in stream order with the keys
declared for both lists, the served names a consumer keys on (`record_plane`, `lost_request`), a
live session's broker-truth lines in their own list on the same counter and left out when the
stream is narrowed to one order, the unit and order filters, a line cut off mid-write left out and
reported, a damaged stream answered `artifact_unreadable` rather than a server error, and a run
without one naming why. The answer stands behind every route that reads a stored artifact, which
`test_a_route_with_no_guard_of_its_own_answers_409_for_an_unreadable_artifact` pins on one that has
no handling of its own.

Where a fill's fee came from (#508, contract 28) reaches three routes in `test_reports_endpoint.py`:
`test_portfolio_serves_the_fills_by_fee_source` — `fill_fees_by_source` on the unit and the
per-currency row, keyed by the source's name; `test_order_history_serves_where_each_commission_came_from`
— `fee_source` on an executed row, null on a rejected one; and `test_aggregated_portfolio_returns`,
the same split in a block's `headline`.

The venue account (#362) is served from its artifact — `TestTheVenueAccount` in
`test_reports_endpoint.py`: a session's row with its key, a part the venue did not answer for as
null and named rather than empty, where the last reconcile line left the books and the latest
divergence by name; a backtest, which has none, answered `artifact_not_produced`.
`TestTheVenueApiPerformance` serves how the venue's API answered a session (#631): each endpoint
with its calls, latency, slow calls and failed calls under its key, beside the session's totals and the
threshold they were judged by; a backtest, which calls no venue API, answered
`artifact_not_produced`.

## The run header (`test_run_header_route.py`)

`/reports/runs/{run_id}/header` (#582) serves the record every run writes at its start, and the run
list carries who started each run. The header is planted as a run on another machine records it —
absolute paths throughout — so the tests can see what the route makes of them.

| Class | Validates |
|---|---|
| `TestTheHeaderIsServedWhole` | the run and its origin come back as written; every path is relative to a repository the run recorded — `.` for this repository, `user_algos` for one inside it, the patch reference too, a decision's name (its type, a path) relative to this repository, a component's file relative to its own repository, a path in no repository reduced to its name; and no path of the planting machine appears anywhere in the answer |
| `TestAHeaderThatCannotBeServedSaysWhy` | an unknown run is `run_not_found`; a missing header file of a run the index lists is `run_header_missing`, naming the rebuild; a header that no longer matches its model is `artifact_unreadable` and names the failing fields, never a value — Pydantic's own text would quote the input, and a header's input holds paths |
| `TestTheRunListSaysWhoStartedEachRun` | `origin_channel`, `origin_client`, `origin_principal` and `origin_host` on the run's row, from the header's origin block |
| `TestAPathFromAnotherSystemIsServedTheSameWay` | a header written on Windows — drive letter, backslashes — has its paths made relative the same way; the commit's subject and its recent commits hold no path and are served as recorded (#559) |
| `TestTwoOutsideRepositoriesWithOneName` | repositories outside this one never read alike: the directory's name where that is enough, more of the end of the path where two share it, one path that is the end of the other, and a name a directory inside already has; a component names the same one |

## What a run ran with (`test_rendered_config_route.py`)

`/reports/runs/{run_id}/rendered-config` (#674) serves two documents of the run-config store: the
configuration a run ran with and the layer that set each value. The backtest cases start a real set
and a real stress variant; the others plant a run whose header names small documents.

| Class | Validates |
|---|---|
| `TestOnePathReachesAValueAndItsLayer` | every value of a rendered set but `kind` has a layer on its path, and no layer stands where there is no value; an atomic value has one layer for all below it; a stress variant marks exactly the values it set |
| `TestNoPathOfTheMachineIsServed` | a path is served relative to a repository the run recorded, else as its name — alone, in a list or behind a `name=` — while an address, a type string and a relative path stay; the frozen document is unchanged; the same holds for `/config`, which also answers where the header is missing or unreadable |
| `TestARunWithoutLayersStillServesItsValues` | null layers for a run that recorded none, for a document the store does not hold and for one that describes another configuration |
| `TestARefusalNamesItsCause` | each refusal with its code; a damaged document — cut off, of another shape, or not what its id was made over — is refused on both routes without its text or the store's path |
| `TestTheDocumentNamesEveryLayer` | the served table of layers and the enum are one set, in one order |

## A run's files and their routes (`test_run_entry_member_routes.py`)

The run store declares, for each file a run may hold, the route that serves it (#621). This holds
the declaration to the routes the application mounts below `/reports/runs/{run_id}/`, in both
directions: every declared route is served, every route below a run serves a declared file — or
names the other store it serves from, such as the run's configuration — and no two files claim one
route. A unit's timeline and window (#580) are claimed by every stream that declares a recorded-stream
kind: both are served, at least one stream declares a kind, no file claims them as its own route,
and the window carries a list and a row key for every declared kind.

## Machine resources (`test_machine_resources.py`)

What the machine the server runs on has and uses (#595) — the route the viewer polls before
anything else, so its numbers have to be the ones that bind.

| Class / test | What it validates |
|---|---|
| `TestTheLimitThatBinds` | a cgroup v2 memory limit below the machine binds and says `cgroup`; `memory.max` reading `max` — this container's own state — reads the machine and says `machine`; a cgroup limit ABOVE the machine does not bind; cgroup v1 binds the same way, and its "unlimited" value is no limit; a processor quota below the machine binds and may be fractional, none counts the usable processors |
| `TestTheBusyShareHasAWindow` | the processors' busy share is measured since the previous reading and served with that window; no time spent gives no share rather than zero |
| `TestThePressureVerdict` | below the warning it is `ok` and says nothing; from the warning it warns and names the critical mark; from the critical mark it says what is at stake — that the kernel ends a process — and whose limit it is; thresholds that cannot grade are refused at load |
| `test_the_route_serves_the_reading_with_its_verdict_and_thresholds` | the served answer carries the reading, the verdict and both thresholds, from the real machine |

## The activity list (`test_activities_route.py`)

What runs on the machine the server runs on (#603), as served. Each test gives the app a registry
of its own before the app builds its reader.

| Class | What it validates |
|---|---|
| `TestTheListIsWhatRunsNow` | a running activity is served with every field of the row and the answer; an ended one is not; a missing registry is 200 with an empty list; a registry that cannot be read is `500 activity_registry_unreadable`, its detail naming the fault and no path — injected, because the suite runs as root — and so is a directory that cannot be resolved; one entry that is no object does not fail the list; a held entry this server cannot read is named in `unreadable_activity_ids` |
| `TestNoPathOfTheMachineIsServed` | the command line's paths are relative to the code tree and the server's own tree is `.`; a value written with its name (`--config=/…`) is relative too; a console session named by a path leaves by its last part; another code tree is named by its directory |
| `TestTheServerFindsItself` | `server_activity_id` is null when the server is not listed and names the server's own row when it is |
| `TestOneInstant` | the machine's memory is served beside the rows without a full machine reading, so the processor window `/machine-resources` measures over is left as it was |

## The Finiex marks and an account's picture (`test_mascot_pictures.py`)

The server carries a few pictures of the Finiex mascot set, copied unchanged into
`docs/assets/mascot/` with their entries from the set's index, and serves them on two open routes;
an account names one as its `profile_picture`, which `/caller` returns.

| Class | What it validates |
|---|---|
| `TestTheMascotFolder` | every listed picture is the set's file unchanged — its hash and size as the index states them; the folder and the index name the same files both ways; every id is given once; the rights notice and its terms file travel with them; each traced SVG is held to its hash, names a carried picture it was drawn from, and carries the rights line |
| `TestThePictureRoutes` | the list names every picture with `picture_id` as its key and the rights notice; the file route serves the file's bytes as `image/png` with the hash as its `ETag`; a matching `If-None-Match` answers `304`; an unknown id answers `404 picture_not_found`; both routes name the server document |
| `TestTheProfilePicture` | an account names no picture by default; an account naming a carried picture loads; a picture the server does not carry is refused when the accounts are read, the refusal naming the ones it carries; the account block carries a named picture, leaves the key out when none is named, and refuses an unknown one |

## A store index another process is writing (`test_store_index_busy.py`)

What a request answers when the index its route reads is held by another process (#650). The test
holds the session ledger's index lock itself and gives the server a short wait.

| Class | What it validates |
|---|---|
| `TestAHeldIndex` | an index held past the server's wait answers `503 store_index_busy` with `Retry-After` and the contract header, its detail naming the index and never the holder's note — a process and its command line, which stay in the server's log; an ordinary hold that ends within the wait is waited for and answered `200` |

## How a running session stands (`test_state_frames_route.py`)

`/reports/runs/{run_id}/state-frames/latest` (#611) serves the latest state frame of each unit, read
from the two ends of its stream, with its age and whether the session still records. The streams are
written through the same appender a session uses, beside a run registered in a tmp run index.

| Class | Validates |
|---|---|
| `TestARunningSession` | a session reading the venue that wrote on its cadence is `current`, with its age, its unit and cadence from the stream's header and its first frame's memory; silent for three cadences without an end it is `stopped`; a frame from the future of this server's clock has no age and no verdict; a last line cut off mid-write is left out and the frame before it served |
| `TestAnEndedSession` | a last frame written at the end is `ended`, and the run's end classification comes beside it as the warnings-errors section serves it — null until that section was written |
| `TestAReplay` | a session replaying recorded data gets no verdict while it runs, though its age is served, and `ended` once its last frame is written |
| `TestNoFrameNamesItsCause` | an unknown run is `run_not_found`; a run with no stream `state_frames_not_recorded`; a stream holding only its header `state_frame_not_written_yet`; a header naming another schema `artifact_unreadable` |
| `TestTheRunListCarriesTheVerdict` | each run-list row that records state frames carries the route's verdict: `current` on its cadence, `stopped` when its frames stopped; an ended recording is read once and remembered; a replay before its end and a run without frames carry none; a stream that cannot be read costs its row the verdict, never the list |
| `TestTheRunListNamesTheStream` | once the session recorded the stream in the run index, the run list names it under `stream_files`, and never among the report artifacts |

## A unit's recorded streams over time (`test_recorded_streams_routes.py`)

`/reports/runs/{run_id}/units/{unit_name}/recorded-streams` and its `/window` (#580) serve a unit's
timeline and a window of its records a page at a time. The run is written through the session's own
run writer and stream sealer — three trading days of state frames, two sealed and one running —
beside a run registered in a tmp run index; the indicator series tests add a worker's series stream
beside them (#379).

| Class | Validates |
|---|---|
| `TestTheTimeline` | a running unit lists its stream across the sealed days and its file — the count, the first and latest frame time, the cadence, the key and `current`; its verdict is the latest-frame route's (`stopped` for both) and judged on the newest frame — days written long ago and a frame written just now read `current`; a unit before its first seal lists its running file; it lists every kind the store declares, and the window's `keys` name the same; a stream holding only its header counts none with no times; a stream opened before its header names `state_frame_not_written_yet` |
| `TestEveryAbsenceNamesItsCause` | on both routes an unknown run is `run_not_found`, a run recording no stream `streams_not_recorded`, a unit the run does not record `unit_not_found`; a header naming another schema is `artifact_unreadable` |
| `TestTheWindow` | left open it serves the whole stream with `record_no` from 1 and says which instants it covered; walking the pages from `next_from` meets every frame once for several limits; a window across a day boundary serves both sides; seeking with `limit=1` serves the first frame at or after the instant; a bound left out is a record's millisecond, never finer; a window holding no record — one before the stream, one after it, or a stream holding only its header — leaves the bound it was not given null, never an end before its start; a limit outside 1 to the ceiling is `invalid_limit`, a window ending before it starts `invalid_range`, an instant that is not ISO `invalid_timestamp` |
| `TestTheIndicatorSeries` | each drawing worker is a row of the timeline, named for its instance, on `bar_time` and its timeframe's cadence · the window serves one entry per layer with `times` and `data` in parallel arrays · walking the pages meets every record of every stream once, the limit counted over all of them · a worker on two timeframes serves each series its own bars, walked page by page without losing one, in one file and across a sealed trading day, and its latest record is the newest bar, not the last line written (#579) · a unit that records only its series is served, with no recording verdict · a series another unit recorded is not this one's (#379) |
| `TestABacktestsScenarios` | each scenario of a backtest is a unit with streams of its own (#579): the timeline and the window serve each scenario its own frames and series, in a session's shapes; its recording reads `ended` after its last frame and null before; walking the pages meets every frame once; a scenario that recorded nothing is `streams_not_recorded`, a name the run does not know — a path among them — `unit_not_found`; a run from before the windows were recorded still serves what it recorded; the latest-frame route stays a session's |
| `TestFollowingASessionWhileItWrites` | a session writes and seals a trading day on a thread of its own while the timeline and the window are followed the documented way — the window asked from the millisecond of the newest frame held, its pages walked, held frames dropped by `record_no`; the session goes on only once an answer saw the stage it is in, so answers come from before the seal and after it; every answer is whole, the count never goes back, and every frame is met once with the time it keeps in every answer (#380) |

## Polled routes in the access log (`test_polled_route_access_filter.py`)

A route made to be polled stays out of the server's access log while it answers successfully
(#595) — the viewer asks `/machine-resources` every few seconds, and a line per reading buried the
requests that carry meaning.

| Class / test | What it validates |
|---|---|
| `TestOnlyASuccessfulReadingIsDropped` | a successful answer (200, 304) on a polled route is dropped; a failed one (401, 403, 500) stays; another route stays; a query string does not hide the path; a record not shaped like an access line is left alone |
| `TestARouteWithARunIdInItsPath` | a polled path written as mounted, with `{run_id}` in braces, matches any run's id in that segment (#611); a sibling route, a longer path and a missing segment stay in the log; an exact path still matches |
| `TestARouteWithTwoBracedSegments` | a unit's timeline matches any run id and unit name in its two braced segments (#580); its window and a path missing a segment stay in the log |
| `TestTheDeclarationHoldsToTheApp` | every path in `POLLED_PATHS` is a mounted route, so a renamed route cannot leave a declaration that filters nothing; the factory installs one filter however often it runs |

## One meaning for `origin` (`test_origin_names_one_thing.py`)

In what the API serves, `origin` alone means who started a run (#582). The test walks the served schema
and refuses a field or a query parameter named `origin` or `origins`, or one that starts with
`origin_class` or `origin_evidence`: whose data something is has the name `data_origin…`, whether an
outage was injected `disturbance_origin`. The fields that may say it are declared as pairs of model and
field, and a declared pair the API no longer serves fails too.

## Descriptions on the fields (`test_served_field_descriptions.py`)

A docstring under a served field becomes its description in the schema, but only where the class
inherits `ServedModel`. The walk over the mounted routes finds every served model, nested ones
included, and is held against the schema so it cannot come back short.

| Test | What it holds |
|---|---|
| `TestEveryServedModelReadsItsDocstrings` | every served model and every base that declares fields for it inherits `ServedModel` |
| `TestADocstringReachesTheSchema` | over a real route: the description arrives on a field of the class itself, on an inherited one and inside a nested model, and a comment does not |
| `test_how_many_served_fields_carry_a_description` | a measurement without a threshold. It prints how many schema properties are described, per module, and how many more only in the text of their class; read it with `-s`, because the suite runner shows no output of a passing test |

## The field catalog (`test_field_catalog.py`)

`GET /api/v1/fields` serves the label, the tooltip and the value labels of the described keys. The
entries are held to the covered models, and what an entry names is held against the thing itself. The
walk over the served models is shared with the suite above (`tests/shared/served_model_walk.py`).

| Test | What it holds |
|---|---|
| `TestTheCatalogIsComplete` | every field of a covered model has an entry and every entry a field; every covered model is served; every value of a fixed set has a label of its own, and the set is an enum with a `label()`. A model covered in part names fields it serves, and not all of them. A model left out on purpose is served and says why. `test_how_many_served_models_are_covered` prints what is left, without a threshold |
| `TestOneKeyHasOneMeaning` | the covered models say the same first sentence about a key; every served model, covered or not, gives it one type; no two keys share a label, except a key that repeats another one, which says the same as the original; a label table in a served document gives a key the catalog's label. The pairs of model and key with another type or another meaning are declared with their reason, and a pair that is gone fails. The table in the served `fields.md` names the keys of the pairs with another meaning and no others, because only that tells a consumer |
| `TestWhatAnEntryNames` | the hint is one sentence of at most 120 characters; the whole description holds no path, issue or code name; the heading stands in the document; the glossary term is an article; null is explained exactly where some served model can hold it; the example is a value of the field's type |
| `TestTheHint` | the first sentence, on one line, not cut at an abbreviation or a version number |
| `TestTheRoute` | the served rows, keyed on `field_key`, with those of a computed field and of a repeated key; a key keeps the words of its values where one of its fields is plain text |

## Row keys (`test_row_keys.py`)

Every list the API serves says what makes one of its rows unique, and this file is what makes
that declaration more than a comment. The lists are found by walking the MOUNTED routes — an
optional list included — so a route added tomorrow is covered the day it exists.

- `TestEveryServedListSaysWhatMakesARowUnique` — each list declares a key (`key` for a response
  with one list, `keys` with one entry per list otherwise), and every part it names is a field of
  that list's row. An EMPTY key is a declaration too — the row's identity is its position, as for
  the warnings of `warnings-errors`. A run's report sections are exempt until they declare any key; once they do,
  every list they serve needs one.
- `test_a_response_with_several_lists_keys_each_one` — one `key` over two row types is refused.
- `TestTheKeyActuallySeparatesTheRows` — adversarial rows that differ only in the part one would
  be tempted to drop: a deployment's currency, a booking period's run, and a trade's unit and
  closing tick (a partial close books several records of one position, and two scenarios of one
  symbol both count from `pos_<symbol>_1`). Plus the pending-orders unit, keyed by its name
  (contract 19): the run-scoped walk exempts every report route, so that case is what holds the
  declaration. And an activity, keyed by its own id: two activities of one process differ in
  nothing else. And a unit's recorded streams (#580): a frame keyed by its `record_no`, since two
  frames can share an instant, and a stream by its name beside its kind, since a strategy's tables
  are to be one kind with names of their own.

## Mocking Strategy

`BarsIndexManager`, `MarketConfigManager` and `ReportStore` are patched at their import location in
each router module. `pd.read_parquet` is patched for the bars test to return a minimal in-memory
DataFrame. No filesystem access occurs during the test run — except in the authentication and
account tests that read credential files, which write them into pytest's `tmp_path` and never touch
the repository's own copies.

## Sweep routes (`TestSweeps`)

A sweep is a family of runs, so it has its own routes. These pin what the run index must NOT do
and what the sweep view must:

| Test | Description |
|------|-------------|
| `test_lists_recorded_sweeps` | `/sweeps` groups the ledger rows into one row per sweep |
| `test_no_sweep_is_not_an_error` | An empty ledger is a legitimate empty list, never a 404 |
| `test_a_combination_counts_its_units_as_the_run_list_does` | Each combination of the sweep detail serves `total_units`, `failed_count` and `succeeded_count`, the run list's three names (#666) |
| `test_a_sweep_ranks_by_what_its_accounts_hold_at_the_end` | A sweep ranked by `total_final_equity` orders its combinations by the run's summed end equity — the other way round from `net_pnl` here — and each combination serves it with `total_initial_balance` (#32-E) |
| `test_a_sweep_whose_objective_cannot_rank_is_refused_by_name` | A sweep that recorded a figure that cannot order its combinations — unknown, or no number — answers `409 sweep_objective_unrankable` naming it, where it raised a server error; the list still answers and shows that sweep with no best combination (#666) |
| `test_combinations_are_ranked_by_the_sweeps_own_objective` | `/sweeps/{id}` ranks by the objective the spec declared — ranking by anything else answers a question the sweep did not ask |
| `test_each_combination_carries_its_run_id` | The hinge into the report routes; without it a sweep view is a dead end |
| `test_a_combination_without_a_value_for_the_objective_is_counted_not_ranked` | A combination that measured no drawdown is left out of a ranking by drawdown and counted in `unranked` (#476) — a shorter list would otherwise read as the whole sweep |
| `test_unknown_sweep_is_a_404` | An id with no ledger rows |

## Deployment routes (`TestDeployments`)

A deployment is the life of ONE bot across its restarts, and it is not a run: no header, no
directory, no artifacts. Which sessions it holds is the run index's answer, and what they booked
the ledger's: every session registers in the index at its start and books its first ledger row
only at its first seal (#645). By default the class's run index knows no run, so a test reads only
the ledger it hands over.

| Test | Description |
|------|-------------|
| `test_lists_recorded_deployments` | `/deployments` groups the ledger rows into one row per deployment |
| `test_a_deployments_pnl_sums_and_its_drawdown_does_not` | The one arithmetic this view must not get wrong: each AutoTrader row carries the RUNNING decline against the inherited peak, so the reduction is `max()` and a sum counts one decline once per session that was still inside it |
| `test_no_deployment_is_not_an_error` | Nothing declared yet is a state, not a failure |
| `test_sessions_read_forwards` | Oldest first — the opposite order to the console, deliberately |
| `test_a_configuration_change_is_reported_before_the_table` | The advisory rides on the response rather than inside a row, so a client cannot render the table and drop the sentence that says whether the strategy parameters, the operational configuration or the orders' destination changed across the rows |
| `test_a_code_change_alone_is_changed_with_no_advisory` | #559 — the state the contract log names: `changed` true with `advisory` null, `configuration_changed` false, the reason in `code_summary` and `code_changes`, and no path of the machine in any of them |
| `test_a_configuration_change_alone_keeps_its_old_answer` | The same answer as before the code stands, with `code_summary` null |
| `test_a_session_that_never_reached_its_close_is_counted` | The ledger's row of a close is written last, so a killed session stands in the list with no end, or with no figures when it sealed no day; the count tells it from one still running |
| `test_a_deployment_is_listed_from_its_first_sessions_start` | #645 — a deployment only the run index names is listed, with `currency`, `net_pnl` and both drawdowns null, never zero, and `bot`, `orders_to` and `first_started` from the index |
| `test_its_detail_answers_with_the_session_that_booked_nothing` | the detail answers 200 with that session in `sessions`, without figures and without an end, and `unfinished` counts it |
| `test_its_booking_periods_are_an_empty_list_and_not_a_404` | an empty list, and the session counted in `sessions_without_periods` |
| `test_a_new_session_of_a_booked_deployment_is_counted_on_its_row` | before its first seal a session has no currency, so it is counted on the booked USD row (`sessions_without_figures`) rather than standing in an empty row, and last in the detail |
| `test_a_failed_start_serves_no_figure_and_says_why` | #646 — a run that failed before it measured anything serves no figure and no currency, is counted on the deployment's booked row with a session not booked yet (`sessions_without_figures` 2, `sessions_failed` 1), and its `booking_state` reads `failed` |
| `test_a_sweep_naming_the_same_id_is_not_a_session` | the parent's KIND decides, not the shape of its id |
| `test_unknown_deployment_is_a_404_and_not_an_empty_history` | An empty list would read as a deployment that ran and did nothing; the sentence names both stores it asked |
| `test_the_detail_route_filters_in_the_store` | `read_rows(deployment_id=...)`, not a full read followed by a filter |
| `test_the_periods_of_every_session_come_back_in_one_call` | `/deployments/{id}/booking-periods` — the thirty-day picture without walking the sessions |
| `test_every_period_names_the_session_that_booked_it` | `period_no` restarts wherever a session wrote no carry-over floor, so two periods of one deployment can both be #1; `run_id` is what tells them apart |
| `test_a_row_that_books_no_period_is_skipped_and_counted` | Every row written before the booking journal is one of those — skipped, and its session counted, so an incomplete history is not read as a quiet one |
| `test_the_periods_carry_their_own_band_not_the_cumulative_one` | `period_max_drawdown`, not `account_max_drawdown` — the running figure would repeat the same number down the column |
| `test_there_is_no_reconciliation_and_that_is_deliberate` | Pinned as an ABSENCE: across many runs no second, independently derived figure exists, so a check could only compare the rows with themselves |
| `test_periods_of_an_unknown_deployment_are_a_404` | An id that no session and no ledger row names |

## TestGaps — `/brokers/{broker}/symbols/{symbol}/gaps`

| Test | Description |
|------|-------------|
| `test_gaps_ok` | Both categories survive the projection — a weekend closure and a real outage |
| `test_empty_categories_are_not_reported` | A zero count is noise; the reader wants what DID happen |
| `test_missing_report_is_a_404` | No coverage report is a 404, not an empty success |

## TestGapsSayWhoseSilenceTheyAre — `/brokers/{broker}/symbols/{symbol}/gaps` (#599)

A venue's history holds tens of thousands of gaps in which nobody traded; our own collection a few.
The report's gaps carry their origin already, the tick-index read is replaced.

| Test | Description |
|------|-------------|
| `test_every_gap_carries_its_origin_and_the_seam_its_second` | `data_origin_class` and `data_origin_class_after` per gap; they differ only at a seam |
| `test_the_yearly_summary_counts_per_origin_and_declares_its_key` | `gaps_by_year` per year and origin, and `keys` names both lists' keys |
| `test_origin_class_narrows_the_gaps_and_never_the_overview` | The filter cuts `gaps`; `gap_counts` and `gaps_by_year` stay those of the whole archive |
| `test_since_keeps_the_gaps_that_start_at_or_after_it` | A gap starting exactly at `since` is kept, an earlier one dropped |

## TestAtrIndicator — `/brokers/{broker}/symbols/{symbol}/indicators/atr`

| Test | Description |
|------|-------------|
| `test_atr_ok` | A series whose every bar spans exactly 100 smooths to 100, whichever average is used |
| `test_the_response_declares_its_smoothing` | The default is Wilder and the headers say so — a caller cannot tell from the rows |
| `test_a_named_variant_is_reachable_and_declared` | `smoothing=ema` works and is reported back |
| `test_an_unknown_smoothing_is_refused` | An invented name is a 422, not a silent fallback to the default |
| `test_an_out_of_range_period_is_refused_not_clamped` | 400 `invalid_period` — a cap applied behind the caller's back is worse than a refusal |
| `test_an_empty_range_is_a_404` | A range with no bars is a 404, not an empty array |
