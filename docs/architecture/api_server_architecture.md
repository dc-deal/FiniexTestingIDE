# API Server Architecture

The FiniexTestingIDE HTTP API is a read-only FastAPI application that exposes existing tick and bar
data — and the persisted run-report artifacts of both pipelines (#391) — over HTTP. It is the
server-side counterpart of the FiniexViewer companion project and the foundation for any future
remote-monitoring or tooling integrations.

---

## Purpose & Scope

- Thin HTTP wrapper over existing data managers (`BarsIndexManager`, `ParquetTickReader`)
- No new data logic — the API exposes what already exists
- Read-only: no write endpoints, no trade execution, no scenario control
- Does not replace the CLI — complements it for UI and remote-access use cases

## Why FastAPI

| Feature | Value |
|---|---|
| OpenAPI/Swagger UI | At `/docs` while no consumer is configured; switched off once one is (see *Schema surface* below) |
| Pydantic response models | Typed schema, automatic serialization, validated API surface |
| ASGI / uvicorn | Async-capable, low overhead, industry standard for Python APIs |
| Minimal boilerplate | Route definitions stay close to the handler logic |

## Module Layout

```
python/
  api/
    api_app.py          ← FastAPI app factory (create_app())
    endpoints/          ← Router modules, one per domain — the surface table below lists them
  cli/
    api_server_cli.py   ← Entry point (argparse, no logic)
  framework/
    types/
      api/
        api_types.py    ← Pydantic response models (exception to @dataclass rule)
        report_types.py ← Unified report models (#391) served by reports_router
      served_model.py   ← ServedModel, the base of every model a route hands out
```

The `endpoints/` directory holds one `APIRouter` module per domain, well past the three files at which a concern gets its own directory. Each is registered in `create_app()` from `ROUTER_SURFACES` — the mount table that pairs a router with the surface its grants name — via `app.include_router(..., prefix='/api/v1')`.

## Request Lifecycle

```
python cli/api_server_cli.py --reload
  └─ uvicorn.run(create_app(), host, port, reload)
       └─ FastAPI app (CORS middleware applied)
            └─ Route handler
                 └─ BarsIndexManager / ParquetTickReader
                      └─ Pydantic response → JSON
```

Once every router is mounted, the factory prints a short overview beside the authentication boot
line, so a restart shows in its console which contract it serves and what it mounted:

```
📜 API contract 15 · app 1.4.0 · 35 routes under /api/v1
   per surface: brokers 1 · bars 4 · deployments 3 · directory 2 · reports 17 · sweeps 2 · top-level 6
   moved into contract 15 (4), in full at GET /api/v1/contract:
     · reports/runs: every run says what it DID — `results`, one entry per account currency …
```

The routes are counted from the routers `ROUTER_SURFACES` mounts plus the ones the factory mounts
itself; "top-level" is the second group — `/health`, `/contract` and the other app-level reads.

## The access log — a polled route stays out of it

uvicorn writes one line per answered request. A client asking a route every few seconds — the
viewer reads `/machine-resources` every five — would write a line per reading, and the requests
that carry meaning disappear between them. So the routes made to be polled are declared in
`POLLED_PATHS` in `api_app.py`, and `PolledRouteAccessFilter`, put on uvicorn's access logger by
`create_app()`, drops their **successful** answers. A **failed** answer on the same route — a 401,
a 405, a 500 — is still written, because the access log is read when something went wrong:

```
INFO:  127.0.0.1:38750 - "GET /api/v1/caller HTTP/1.1" 200 OK
INFO:  127.0.0.1:38762 - "POST /api/v1/machine-resources HTTP/1.1" 405 Method Not Allowed
```

The three successful readings of `/machine-resources` between those two lines were not written.
A polled route may carry a run id in its path — the check-in on a running session,
`/reports/runs/{run_id}/state-frames/latest` (#611). `POLLED_PATHS` holds it as mounted, and a
segment in braces stands for any one segment of the requested path.
This is how the established servers treat their health and readiness probes (nginx
`access_log off` with a status condition, Envoy's health-check filter); sampling and per-route
counters, the answer at large scale, would add nothing at this one's.

## CORS Configuration

During development the Vite dev server runs on `:5173` and the API on `:8000`. Both localhost origins are explicitly allowed:

```python
allow_origins=[
    'http://localhost:5173',
    'http://127.0.0.1:5173',
    'http://localhost:8000',
    'http://127.0.0.1:8000',
]
```

For production use, restrict `allow_origins` to the actual deployment domain. No additional changes are needed — the CORS list is the only configuration surface.

**`expose_headers` is the half that is easy to forget.** A browser hides every response header
that is not CORS-safelisted, so a header the server sends is invisible to a browser client unless
it is listed. Four groups are published, and three of them carry something the body cannot: the
authentication headers (`WWW-Authenticate`, `Retry-After`), the contract stamp, `Link` — the
document describing the route — and the seven `X-Bar-*` plus three `X-Indicator-*` headers, which
are the only place a bare-array response says what its rows mean. The bar headers were served and
unlisted until contract 22, which made them unreadable by the one consumer that is a browser.

## Authentication

Every route but the deliberately open ones — the routes that only state the server's own
declarations, such as `/api/v1/health` and `/api/v1/timeframes`, each a decision the server's own
document (`docs/consumer/server.md`) explains and `TestTheAppLevelRoutesAreADecision`
(`tests/framework/api/test_api_auth.py`) pins — requires a bearer token, and holding a token is not
the same as being entitled to what it asks for.

`/api/v1/health` also says which installation answers: `host_id` from the identity file, read without
minting, so the open route writes nothing and a broken file costs a null rather than the answer, and
`host_name` from `api.host_name`, null by default. Both show to anyone who reaches the server, so a
name is chosen with that in mind.

**Without a grant, the application only describes itself.** Open, or behind a token alone, are only
the routes that say what the application IS — its health, its version and contract, its static
vocabularies such as the timeframes and the check ids — and who the caller is. Everything about
what this installation HOLDS or DOES — market data, runs, configurations, the venues it has data
for, the machine and what runs on it — sits on a grant surface, and a list route with no path
parameter takes its surface's floor, at least one grant on it. A route that serves data without a
surface is a defect, never a design option, which is why the app-level routes are pinned one by one
in `tests/framework/api/test_api_auth.py`. The rule holds for every service of this family, not
only this one. The model is not this
project's own: it is the shared `finiex_auth` package, installed from a pinned public tag, so the
security vocabulary exists once rather than once per service.

**Two checks, and they fail differently.** The bearer check is mounted on the ROUTER, so a route
added later inherits it by construction — the failure it prevents cannot be reached by forgetting.
The grant check is declared PER router with `Security(..., scopes=['<surface>'])`, so a router
mounted without its scopes is authenticated but ungated, and looks identical to one that is not.
Only a walk over the surface tells them apart, which is why `assert_no_identity_route_is_ungated`
runs in the suite.

**A grant names a thing, not a route:** `<surface>:<name>`, where the surface is the router and the
name is the route's first path parameter. So `bars:kraken_spot` is one venue's bar data. One route
names its thing by a query parameter: a configuration's name is a path
(`/directory/entry?configuration_name=configs/scenario_sets/my_set.json`), and a slash inside a path
segment does not survive every proxy. The shared package reads path parameters only and holds such a
route to the surface alone, so the route checks the name itself, before it looks the file up
(`python/api/item_grant.py`), against the same registry and in the same words. The suite's walk cannot
see it either; its refusals are named by hand (`TestAGrantOnOneConfiguration`). Report
routes are addressed by a generated run id nobody would write into a token, so `reports:*` is the
realistic grant there — the model degrades to surface level by design.

| Surface | Router | Typical grant |
|---|---|---|
| `brokers` | `broker_router` | `brokers:*` |
| `bars` | `bars_router` | `bars:kraken_spot`, `bars:mt5` |
| `deployments` | `deployments_router` | `deployments:*`, `deployments:deploy_20260918_091413_a1b2c3d4` |
| `directory` | `directory_router` | `directory:*`, `directory:configs/scenario_sets/my_set.json` — it names the operator's own configuration files, folders included |
| `docs` | `docs_router` | `docs:*` — the documents and the glossary terms that point into them are one set, and a grant per document would name files rather than data |
| `machine` | `machine_router` | `machine:*` — the machine's load and what runs on it; neither route has a path parameter |
| `reports` | `reports_router` | `reports:*` |
| `sweeps` | `sweeps_router` | `sweeps:*` |

The vocabulary is closed: a grant naming anything else fails when the credentials file is parsed,
at boot, rather than becoming a denial at request time that nobody can explain.

## Every list declares what makes one of its rows unique

An unordered list of objects says nothing about its own identity, and a consumer keying on the
obvious field folds two rows into one — silently, and in the direction that loses data. So every
list response carries a `key`, or `keys` where it serves several lists.

The rule, the shapes, the one-unit-four-names join and the measurement behind the trade key are
in the document the API serves for it, [`consumer/row-keys.md`](../consumer/row-keys.md) — written
for the consumer who has to act on it, and reachable by them at `/api/v1/docs/row-keys`. The gate
that holds every served list to its declaration is `tests/framework/api/test_row_keys.py`.

What belongs HERE is the half a consumer never sees: how the gating around those lists works.


**A COLLECTION route has no path parameter, so a grant has nothing to be about — and that was a
hole.** Measured 2026-09-13 against a token holding only `bars:*` and `brokers:*`:
`/api/v1/reports/runs` answered 200 with the full run index, naming every AutoTrader session, and
`/api/v1/sweeps` answered 200 — while every identity route beside them was correctly refused. The
package closes it with a floor: a collection route requires **at least one** grant on its router's
surface, and a caller entitled to part of a list still reaches the handler, which filters it. The
directory's list does (`permitted_names`); the other lists still serve every row (#614).

**The walk cannot see this.** It calls routes whose path contains a parameter, so a collection route
gives it nothing to call. Those refusals are named by hand in the suite, and a new collection route
needs its own test or nothing looks at it.

**Some routes are declared on the app rather than on a router**, so a dependency given at
`include_router` never reaches them. Each state is chosen rather than inherited:
`/api/v1/timeframes` is **open** beside `/health` — the app's own static configuration, none of the
surfaces a grant can name, and gating it would make a market-data grant the precondition for a list
that reveals nothing about market data. `/api/v1/pictures` and `/api/v1/pictures/file` are open
for the same reason — the pictures are the app's own marks, shipped in `docs/assets/mascot/` — and
because a browser loads a picture through an image element, which sends no token. The file route
takes the id as a query parameter: a path parameter is how a route names something the installation
holds, and the suite's walk holds every such route to a grant. `/api/v1/caller` is token-only: it is
about the caller, and a grant needed to ask what one holds would be circular. Since contract 35 nothing else stands on
the app: `/api/v1/brokers` moved onto the `brokers` surface — which venues this installation holds
data for is something it holds — and `/api/v1/machine-resources` onto the `machine` surface with
`/api/v1/activities`, because a machine's load and the work on it say what the installation does.
Both are collection routes, so both take the floor.

**For a browser client**, `CORSMiddleware` answers the `OPTIONS` preflight before routing, so the
preflight — which carries no `Authorization`, by specification — is never gated. `expose_headers`
lists `WWW-Authenticate` and `Retry-After`, because a browser hides every response header that is
not CORS-safelisted: without it a cross-origin client sees a 401's status and not the scheme to
retry with.

### Schema surface — present in development, gone in production

`/openapi.json`, `/docs` and `/redoc` are FastAPI's own routes, and the framework mounts them at
the **app root** — outside `/api/v1`, where every endpoint of this application lives. Three
consequences follow, and each one alone would make their availability a decision rather than a
default:

- A reverse proxy scoped to the versioned prefix does not forward them either way.
- Authentication is attached per **router** (see above), so it cannot reach a route the framework
  mounts itself.
- The walk that proves no identity route is ungated filters on a path parameter, so a
  parameterless root route is outside it **by construction**. It reported nothing because it never
  looked, which is the worst shape a check can have.

**They are therefore tied to the auth posture: present while no consumer is configured, absent the
moment one is.** Gating them instead was considered and does not work — Swagger UI fetches the
schema from the browser with no bearer, so a gated `/docs` is a broken `/docs`. Absent is also the
stronger answer: holding a credential is not a way back in.

The practical effect is that the schema is a development convenience and never a production
surface. A consumer that needs the contract reads this document and the router modules, which is
what the other two peers already do.

### Who can reach the port at all, and where that is decided

The `reports` surface names every run this installation has ever recorded, and the browser client's
grant on it was issued **on the condition that the API is reachable from the operator's machine
only**. That condition needs a home in a file, or it expires with the conversation that agreed it.

Its home is `docker-compose.yml`: the port is published as `127.0.0.1:8000:8000`. The server itself
binds `0.0.0.0` inside the container, which is correct and says nothing about exposure — a
container's own interface is not a network boundary. **The publish is the boundary**, and that is
why the condition lives there rather than in a startup check: code running inside the container
cannot observe how its port was published, so a check would have to test `--host` instead, where
`0.0.0.0` is the normal and correct value. It would be red on every ordinary start, and a gate that
is red on day one is a gate that gets switched off.

Before this line the port was reachable only because a developer tool happened to forward it, which
made the condition true by accident and invisible to anyone reading the repository. Publishing it
is purely ADDITIVE — a forwarding IDE keeps working — so no consumer's address changes.

**The same holds for every port that FORWARDS to it.** The viewer's Vite server proxies `/api` to
this API, so `docker-compose.finiexviewer.yml` binds its ports — the dev server's and `vite
preview`'s — to `127.0.0.1` too. Published on every interface, either would reach the API from the
network around the loopback binding above.

**What to do instead of a tripwire:** if the bind is ever widened, the `reports` grants are re-asked
for, and the change is announced to the consumers over the bus. That is a review obligation on this
line, and the comment beside it says so.

**Where tokens live.** `user_configs/credentials/inbound/consumer_tokens.json`, with a tracked
placeholder at `configs/credentials/inbound/consumer_tokens.json` whose entries are all switched
off — an example in a template file then cannot gate or grant anything by accident. The in-memory
registry holds only SHA-256 digests, but the **file holds the plaintext token** — a leaked token
file is a leaked credential (see [`credentials_layout.md`](credentials_layout.md)). A live token
answering from the TRACKED file refuses the boot: that is a real key in the repository, which is
the expensive half of the credential rule. It is checked FIRST, on the raw entries, so it is the
refusal the operator sees even when the same entry also lacks an account or would not parse —
every later refusal says to edit the file that answered, and for this file the only right edit is
to move the key out. An entry counts as live unless its `active` is declared false. Under config
isolation only the tracked copy is read.

**Every token acts for an ACCOUNT.** The token says which client is calling; the account, in
`inbound/accounts.json` beside it, says on whose behalf — a `person`, or a `service` for a machine
consumer such as a sibling project. Until a login exists, presenting a token IS acting as its
account. The two rules differ in reach:

- **Every entry names an account**, a switched-off one too — switching it on is one flag, and that
  flip must not produce a token acting for nobody. The boot refuses an entry that names none and
  lists every such consumer at once, with the command that fixes it.
- **Only a LIVE token's account must exist and be active.** A switched-off example in the tracked
  placeholder may therefore name an account the accounts file does not hold.

`operator` is reserved for the console and can never be an account. An account may name a
`profile_picture` — the id of a picture in `docs/assets/mascot/index.json` — and the account loader
refuses an id the server does not carry, at boot rather than as an empty circle in a client. After the boot,
`ApiAuthBundle.identities` maps each live consumer to its account and its grants as a list.

Both commands print a block to paste and write nothing:

```
python python/cli/api_token_cli.py account --id <id> --kind person|service --display-name '<name>' [--profile-picture <picture_id>]
python python/cli/api_token_cli.py mint --consumer <name> --account <id> --grants 'bars:*'
```

`mint` refuses an account the accounts file does not hold, so the account comes first.

**Two switches, not one, and they are separate on purpose.** The bearer dependency is built only
when `api.require_auth` is on AND a consumer is configured. Otherwise nothing places a consumer on
the request, the grant check finds nobody to hold a grant, and behaviour is exactly what it was
before.

Collapsing them would make the first token written into the credentials file gate every route in
the same instant — and a consumer has to HOLD its token before it can start sending the header, so
the rollout needs the window in between. `api.require_auth` defaults to false: the safe direction
is the one that cannot lock out a consumer nobody has told yet.

**What that window can and cannot prove.** With gating off, a request carrying a wrong token — or
nonsense — still answers 200, because nothing verifies it. So the window de-risks the CLIENT (is the
header attached, does anything break by sending it) and not the CREDENTIAL (is this token right, are
its grants right). That is answered the instant gating goes on. Do not read a 200 in this state as
the token being accepted.

The boot line names both conditions, because from a request the two states are indistinguishable:

```
    API authentication: NOT enforced (api.require_auth is off — tokens exist, nothing is gated)
      · 2 consumer(s) [ragengine (ragengine), viewer (analyst)]
      from user_configs/credentials/inbound/consumer_tokens.json
```

Each consumer is named beside the account it acts for.

It is a state to pass through, not one to stay in.

## Endpoints

The route table is not here, and deliberately not anywhere in this repository twice. **Each route
declares the document that describes it**, in its own decorator:

```python
@router.get('/reports/runs/{run_id}/booking-periods', response_model=BookingPeriodsReport,
            openapi_extra=describes('booking-periods'))
```

That declaration does three things. It rides into the published OpenAPI schema, so the whole
mapping is readable in one request. It is what the `Link: <…>; rel="describedby"` header on every
answer is built from. And `tests/framework/api/test_docs_endpoints.py` walks every mounted route
and fails on one that declares nothing, so a new route cannot be added without naming its
document.

The documents themselves are `docs/consumer/`, one per route family, served by this API at
`/api/v1/docs` — they are the reference for what each route answers with and what each field
means. `api_app.ROUTER_SURFACES` remains the authoritative mount table.

Every `GET` route answers `HEAD` as well, the way HTTP expects: the same status and headers,
`X-Api-Contract` included, and no body. FastAPI registers only the methods a route names, so a
small middleware serves `HEAD` as the `GET` it asks about.

### Error responses

Every answer that is not a success is the same structured JSON, whoever raised it — the two
exceptions, a refused preflight and a malformed `Range`, are named in the served document:
```json
{"error": "symbol_not_found", "detail": "No symbol 'XYZ' for broker 'mt5' in the bar index"}
```

**`error` is for a program, `detail` is for a person.** A consumer branches on the code and may
show the sentence as it comes: it names what happened and, where the remedy is a setting, the
setting — never a field of a response or the code behind it (contract 10; a test refuses a
backtick in any of them). An unreadable record names the fields that no longer match, because they
are the fault; what it may say comes from `ReportArtifactUnreadableError.get_served_cause()`, and its
full message, with the path and the quoted record, goes to the server's log.

**`error` names the CAUSE, never only the status.** One absence usually has several causes, and a
consumer renders each differently — so there is no bare `not_found` (contract 6). Every code is
declared once, with its status and its sentence, in `python/api/api_error_catalog.py`; a route
raises `api_error(KIND, …)` and never an `ApiException` with a literal. The authentication codes
are the shared `finiex_auth` package's own closed vocabulary (`AuthErrorCode`).

**What no route raises becomes an entry in one place**, `python/api/api_error_answers.py`: the
framework's own refusals (a malformed request, an unknown path, a wrong method), an unreadable
record, a store index somebody else holds. A fault nobody named is answered by
`UnhandledFaultMiddleware` instead, because an application-wide exception handler runs outside every
middleware and its answer would carry neither the contract header nor the CORS headers.

**The table of codes lives in [`consumer/errors.md`](../consumer/errors.md)**, because the people
who branch on them are the ones who cannot read this repository.
`tests/framework/api/test_api_error_catalog.py` holds that document, the catalog and the routes to
one set, in every direction.


## Extension Guide — Adding a New Endpoint

Routers are split per domain under `python/api/endpoints/`:

1. Create `python/api/endpoints/<domain>_router.py`
2. Define an `APIRouter` instance and add the routes there, each with
   `openapi_extra=describes('<document>')`
3. Add it to `ROUTER_SURFACES` in `api_app.py` with the surface its grants name, and add the
   same surface to `ConsumerToken.GRANT_SURFACES` — a test holds the two to one set.
   `create_app()` mounts every entry under `/api/v1` with the bearer check and the grant check;
   a router included by hand carries neither
4. Write or extend `docs/consumer/<document>.md`. It is SERVED, so it is written for a reader
   with no repository: no file path, no class name, no issue number, nothing about how this
   project is built
5. Raise the contract and record the change (below)
6. A route made to be polled — its document recommends asking it every few seconds — joins
   `POLLED_PATHS` in `api_app.py`, so its successful readings stay out of the access log (see
   *The access log* above); a test holds every entry to a mounted route

A new SURFACE is not finished when it is mounted. The tracked placeholder gains the grant, but
the operator's own token file is theirs — until a consumer's token names the new surface they get
a **403**, which reads exactly like a defect in the route. Say so in the closing report, and say
that the server has to be restarted: the token registry is read at boot.

Response models go in `python/framework/types/api/api_types.py` (or `report_types.py` for
report sections), and follow the next section.

### Describing a served field

Whoever reads the API sees a field's name and type and has to guess the rest, unless the field says
what it is. So its description stands on the field, as a docstring under it, and travels in the
schema with it:

```python
class TradeHistoryRow(ServedModel):
    spread_cost: float = 0.0
    """
    What the fills paid for crossing the spread. It is already inside `gross_pnl`; a negative value
    is a better price.
    """
```

- **A served model inherits `ServedModel`** (`python/framework/types/served_model.py`), nested ones
  and those outside `types/api/` included. The setting that reads the docstrings reaches only the
  fields a class declares itself, so a nested model without it stays silent inside a report that
  speaks. A test walks the routes and names every served model that lacks it; what no route serves
  needs none, though it may inherit it from a shared base.
- **A new field carries its description from the start**, written for a reader without this
  repository: the first sentence is complete in itself, and there is no file path, class name or
  issue number in it.
- **Not as a comment, and not as an `Args:` line of the class.** A comment never leaves the
  repository. An `Args:` line does, but inside the text of the class, where nothing finds it by the
  field. A field that gains its own docstring loses its `Args:` line, so the sentence exists once.
- **`Field(description=…)` wins over the docstring** where a field has both, so use the docstring
  alone. Two served classes of one name in one file can be mixed up before Python 3.13.

How many served fields carry one is measured, not enforced:
`pytest tests/framework/api/test_served_field_descriptions.py -s -k how_many`.

### Naming a field for a screen

A description says what a field holds; a screen also needs a label, words for an enum's values and a
text for null. Those are declared once per KEY in `python/api/field_catalog/`, and `GET /api/v1/fields`
serves them ([`consumer/fields.md`](../consumer/fields.md)). To bring a model in:

1. Give each of its fields a docstring. The first sentence becomes the tooltip, so it holds in every
   model that serves the key; what is particular to one model follows in the second sentence. At
   most 120 characters, with no path, issue number or code name in it. Where the key has a term of
   its own in the glossary, the same sentence opens the entry: the term's article names the field in
   place of a sentence, and a change here needs a build of the glossary
   ([Documentation Articles](../documentation_articles_guide.md#the-header)).
2. Declare one `FieldEntry` per new key in the module of its block, and add the model to
   `COVERED_MODELS`. A `glossary_term` it names is one the API serves
   ([Documentation Articles](../documentation_articles_guide.md#a-term-the-api-serves)). A key that already has an entry needs none. A key that holds the same fact as
   another one, as `origin_channel` repeats `channel` and `group` repeats `run_type`, names it in
   `same_as` and takes its label. The envelope of a list gets no rows; it is named in
   `UNCOVERED_MODELS` with the reason. So is the answer that frames one row and its lists, as the
   directory's detail does, with a reason of its own. Where only single fields of a model get a row, name the model
   with their keys in `PARTLY_COVERED_MODELS`; it moves to `COVERED_MODELS` with its last field.
3. An enum among its fields labels its own members, in a `label()` beside them, as `RunChannel` does.
   Any enum of text values will do, a `StrEnum` or a plain one; a `Literal` has no place for a
   label, so a described field does not use one. Where one model serves the key as plain text, the
   enum of another one gives the words.

New rows are content, not shape, and do not raise the contract.

`tests/framework/api/test_field_catalog.py` holds the rest: one key has one type, one first sentence
and one label, no two keys share a label unless one repeats the other, and null is explained exactly
where any served model can hold it. Where a model serves a key in another type, or means something else
by it, the test names the pair and the reason, and fails once the pair is gone.
[`consumer/fields.md`](../consumer/fields.md) names each pair of the second kind to the consumer, who
would otherwise read the row for the wrong figure.

**There is no label per context**, though tools such as Looker or SAP CDS allow one: where two figures
need telling apart, they are two keys, and the difference stands in their two labels. The label is not
a `title` on the field either, because several models serve one key and each would repeat it.

### Raising the contract

In the same change that moves a route, moves a response model, or changes what a field MEANS — a
change of meaning counts as much as a change of shape, and more, because nothing fails to parse:

1. Raise `API_CONTRACT_VERSION` in `python/api/api_contract.py` by one.
2. Replace `CHANGES` with the new version's lines — one line per change, written for someone who
   cannot read this repository. The old lines are NOT kept in code: the log is the history.
3. Add the new version at the top of [`consumer/contract-log.md`](../consumer/contract-log.md),
   with its date and its issue. A test holds that log's newest heading to the constant, so this
   step cannot be skipped unnoticed.

The log is compressed on the README pattern — the newest five versions in full, older ones one
line each — so it stops growing. Compressing the sixth-newest is part of adding a new one.

## Pydantic Exception Note

Project convention is `@dataclass` for runtime data structures. The `api/` types use Pydantic
`BaseModel` instead because FastAPI's OpenAPI schema generation and response validation depend on
it. The exception covers what the API serves: `python/framework/types/api/`, and the few records
served from below it, such as a run's origin, its twin pairing and the drawn series. Those live outside so that code
under the API never imports it.

## Open Decisions

- **Production deployment**: Options are static hosting of the Vue build embedded in the FastAPI app vs. separate containers. Deferred until FiniexViewer v0.1 is stable (issue #5 there).

## Memory Cache Integration (V1.4 — #21)

The bars endpoint added in #298 reads Parquet files per request. Issue #21 introduces a `FileCache`
with LRU eviction for exactly this pattern. When #21 is implemented, the integration point is the
bar-file read inside the bars endpoint handler — replace `pd.read_parquet(path)` with
`FileCache.get_or_load(broker, symbol, path)`. The `FileCache` class belongs in
`python/framework/data_preparation/` alongside `tick_parquet_reader.py`.
