# Asking the server about itself

Some questions are not about a run or a venue, and every one of them is expensive to guess at. Did
this server restart since you last cached anything? Was your token accepted, or is nothing checking
tokens at all — both of those answer `200`. Which timeframe names will the bar routes take? And a
finding has just handed you a `check` id, which is a label nobody outside this API can read. Which
picture goes beside the account you act for? And
how full is the machine all of this runs on? These routes answer those, and the ones that only
state the server's own declarations need no credentials to ask. What runs on that machine, and what
each activity holds, is [activities](/api/v1/docs/activities).

**Routes**

```
GET /api/v1/health
GET /api/v1/caller
GET /api/v1/timeframes
GET /api/v1/validation-checks
GET /api/v1/pictures
GET /api/v1/pictures/file?picture_id=<id>
GET /api/v1/machine-resources
```

**What is not here:** which contract this server serves and what moved into it. That is
`/api/v1/contract`, and [the contract log](/api/v1/docs/contract-log) explains how to use it. What
a refusal means is in [errors](/api/v1/docs/errors), and what a field is called and means in
[fields](/api/v1/docs/fields).

## Without a grant, the server only describes itself

One rule decides what each route needs. Open, or behind a token alone, are only the routes that say
what this server IS: whether it answers, which contract it serves, the names its routes take, and
who you are to it. Everything about what this installation holds or does — market data, runs,
configurations, the machine and what runs on it — needs a grant.

`/health`, `/timeframes` and `/validation-checks` are open, and so are `/drawing-types`, the schema
of what a drawn series holds ([indicator series](/api/v1/docs/indicator-series)), and `/fields`, the
labels of the served fields ([fields](/api/v1/docs/fields)). A timeframe list, a check vocabulary, a
drawing vocabulary and a field catalog are this server's own static declaration — what a name
*means* — and say nothing about a venue, a run or an account. Gating the timeframe list would make
a market-data grant the precondition for a list that reveals nothing about market data.

`/pictures` and `/pictures/file` are open for the same reason: the pictures are the server's own
marks, shipped with it. They are open also because a browser loads a picture through an image
element, which sends no token.

`/caller` needs a token while gating is on, and takes no grant: a grant required in order to ask
what you hold would be circular.

`/machine-resources` needs the `machine` grant, as [activities](/api/v1/docs/activities) does: how
loaded the machine is and what runs on it say what this installation does. Neither route has a path
parameter, so any grant on the surface reaches both — `machine:*` is the one to issue.

## `/health` — whether it answers, since when, and which installation

```json
{"status": "ok", "version": "1.4.0", "started_at": "2026-10-06T07:11:02+00:00", "uptime_s": 1283.4,
 "host_id": "h_7k2m9q", "host_name": "my server"}
```

`status` is `ok` whenever it answers at all. `version` is the application version.

`started_at` is when **this process** started serving, ISO-8601 UTC. It is new on every restart, so
a consumer that remembers it *sees* a restart instead of inferring one from a failed request.

`uptime_s` is the seconds since then, measured by the server on its own monotonic clock. You need
no clock of your own to tell a fresh server from a long-running one, and no agreement about whose
clock is right.

`host_id` says **which installation** answers: the same value as `origin_host` on
[activities](/api/v1/docs/activities) and [runs](/api/v1/docs/runs), so a row can be compared with the
server it came from. It is minted once per installation and stays when the process restarts, the code
is redeployed or the address changes, so key a server by it, never by its address. It is null where
this server cannot read its identity; `/health` keeps answering.

`host_name` is a name for people to read, from the installation's own configuration, and null where
none is set. Two installations may carry the same one, so it is for display and never a key.

It is open, so it deliberately carries nothing a stranger could use — no commit, no address, no
authentication state; an identity and a name say which installation answers, not what it holds. In
particular it will not tell you whether your token works. That is `/caller`.

## `/caller` — who the server takes you to be

A token says which **client** is calling. The account says on whose **behalf**.

```json
{"enforced": true, "client": "viewer", "account": "acc_ops", "account_kind": "person",
 "display_name": "Operations", "profile_picture": "brand.signet-round",
 "grants": ["bars:*", "reports:*"], "note": "browser client"}
```

| Field | Meaning |
|---|---|
| `enforced` | whether this server is checking tokens at all |
| `client` | the consumer your token authenticates as |
| `account` | the account that client acts for |
| `account_kind` | `person` or `service` |
| `display_name` | the account's human-readable name |
| `profile_picture` | the account's picture: a `picture_id` from `/pictures` (below); null when the account names none |
| `grants` | what your token may reach |
| `note` | the token's own note — who holds it |

Until a login exists, presenting a token **is** acting as its account, so this is also what a run
started through the API would record as its principal — `origin_principal` on the run list.

`account_kind: service` is a sibling service, not a person who happens to be named after one: a
record saying a run was started for a service must not read as though somebody by that name asked
for it.

### `enforced` is the server's state, never yours

This is the field the route exists for. Two situations look identical from a request, and only this
tells them apart:

- `enforced: false` — nothing verifies a presented token. Every identity field is null **even when
  you sent a valid one**, and `grants` is empty. A `200` here is not your token being accepted.
- `enforced: true` — a caller without a valid token never reaches this answer at all. It is refused
  with `401 unauthenticated`, which carries `WWW-Authenticate: Bearer`.

So a null `client` means *not checked*, never *not recognised*. Read `enforced` first and branch on
it; see [nulls](/api/v1/docs/nulls) for the general rule these nulls follow.

`500 identity_unbound` means a verified consumer is bound to no account. That is a defect on this
side and never an anonymous caller — the server refuses that state when it starts, so reaching it
should not be possible.

## What a grant is made of

A grant is `<surface>:<name>`. The **surface** is a group of routes; the **name** is the route's
first path parameter. So `bars:kraken_spot` is one venue's bar data and
`deployments:deploy_20260918_091413_a1b2c3d4` is one deployment.

Where that first parameter is a generated id nobody would write into a token — a run id, for
instance — the realistic grant is `<surface>:*`. The model degrades to surface level there by
design rather than by accident.

A **list** route has no path parameter for a grant to be about. Those require at least one grant on
their surface instead — one `deployments:<id>` is enough to reach `/api/v1/deployments`, which
names no deployment in its path.

The vocabulary is closed. A grant naming a surface this server does not have is refused when the
credentials are read, at start-up — rather than becoming a request-time denial nobody can explain.
A route you hold no grant for answers `403 forbidden`.

Grants are read when the server starts, so a newly issued grant takes effect on a **restart** —
which is exactly what a changed `started_at` on `/health` tells you.

Each group of routes names the grant that reaches it in its own document;
[market data](/api/v1/docs/market-data) and [deployments](/api/v1/docs/deployments) are two.

## `/timeframes` — the names the bar routes take

```json
{"key": ["name"], "timeframes": [{"name": "M1", "minutes": 1}, {"name": "M5", "minutes": 5}]}
```

In ascending order by bar duration. `minutes` is there so you can sort, compare or label without a
table of your own — and so a name you have never seen before is still usable the moment it appears.

This list is the authority: a timeframe that is not in it is refused by the bar routes with
`400 invalid_timeframe`, and the refusal names the valid ones. It grows when this server's
configuration does, so read it rather than hard-coding a list.

One thing it does **not** govern: which timeframes exist for a given symbol. That is coverage, in
[market data](/api/v1/docs/market-data) — and coverage lists them alphabetically, so pair its names
with this list's `minutes` when you need them in duration order.

## `/validation-checks` — the vocabulary behind a `check` id

A finding names the assertion that produced it by a stable id. The id is what turns *which units
did warmup cost me* into a filter rather than a text search — and on its own it is a label nobody
outside this API can read.

```json
{"key": ["check"],
 "checks": [{"check": "scenario_boundary", "title": "No end to the scenario",
             "description": "The scenario sets neither an end date nor a tick limit, so nothing says where it stops."}]}
```

`check` is the id exactly as it is served elsewhere — in `run-summary.units_absent[].checks` and in
`warnings-errors.warnings[].check`. `title` is short enough for a label or a filter facet.
`description` is one sentence saying what the check asserts.

The list is complete in both directions: every id a finding can carry is declared in it, and every
entry in it is an id something emits. So an id you receive that is missing from **your** copy means
your copy is older than the server, not that the id was never declared.

## `/machine-resources` — how full the machine is

The machine this server runs on is the one the backtests and the live sessions run on too. When
many scenarios run in parallel they fill it, and memory that runs out is the moment a process is
ended by the operating system — nothing refuses politely before that. This route says how close
that moment is; [activities](/api/v1/docs/activities) says who holds the memory. It needs the
`machine` grant.

```json
{"measured_at": "2026-10-14T12:00:05+00:00",
 "cpu": {"count": 16.0, "count_source": "machine", "used_pct": 63.2, "window_s": 5.0},
 "memory": {"limit_bytes": 32495570944, "used_bytes": 13323186176, "used_pct": 41.0,
            "limit_source": "machine", "warn_at_pct": 80.0, "critical_at_pct": 90.0},
 "pressure_level": "ok",
 "pressure_reasons": [],
 "disks": [{"stores": ["cold_start_state", "global_log", "run_configs", "run_ledger", "runs"],
            "free_bytes": 318000000000, "total_bytes": 1022800000000, "free_pct": 31.1}],
 "keys": {"disks": ["stores"]}}
```

**The limit is the one that binds.** Where the server runs in a container with a memory limit
below the machine's, `limit_bytes` is that limit and `limit_source` is `cgroup`; otherwise it is
the machine's memory and `limit_source` is `machine`. The same for the processors: `count` is a
container's processor quota where one binds — it may be fractional — and `count_source` is then
`cgroup`; otherwise it is the processors the server may run on, and `count_source` is `machine`.

**The processors' busy share has a window.** `used_pct` is how busy the machine's processors were
over the last `window_s` seconds — the time since the previous reading of this route, by ANY
caller. Two clients polling share the readings, so each sees shorter windows; the share stays
correct for the window it states. The very first reading after a restart may have no window yet:
then both are `null`.

**The level is graded on memory alone.** `pressure_level` is `warn` from `warn_at_pct` and
`critical` from `critical_at_pct`; both thresholds travel in the answer, so you can draw them
without knowing this server's configuration. A busy processor is the machine doing its work —
every backtest uses all of them — and is shown, never graded. `pressure_reasons` holds one sentence
per reason, written for a person; show it as it comes. It is empty when the level is `ok`.

**The disks are the room left under a session's records** (since contract 64). One row per
filesystem that holds a store an AutoTrader session writes into — its run directory, the ledger, the
carry-overs and the others, where the store catalog places them — named by those stores, never by a
path on the machine; several stores usually share one, and `keys` says that the stores make a row unique. `free_bytes` is the room a
process that is not root may still use: the last 5 to 10 % of a filesystem is reserved for root, and
a session running as root writes into it, so this is the figure that warns in time. `free_pct` is
null for a filesystem that reports no size. A session alerts its operator below its own warning
floor and refuses to start below another; this route only shows the numbers.

**How often to ask.** Every few seconds is what this route is made for: one reading costs a fraction
of a millisecond on the server (a statfs per filesystem for the disks) and touches no file of the
project. Hold the last answer and show
its `measured_at`, so a reading that has stopped arriving is visibly old rather than silently
current.

## `/pictures` — the Finiex marks, and an account's picture

The server carries a few pictures of the Finiex mascot set: the FINIEX wordmark for a light and a
dark ground, the F signet in four forms, and the mascot Pip's profile picture. An account names one
of them as its `profile_picture`, which `/caller` returns, and a client may show any of them — the
wordmark in a header, the signet as an icon.

```json
{"key": ["picture_id"], "rights_notice": "Pip™ and Pipette™ are the official mascots of the Finiex™ group. …",
 "pictures": [{"picture_id": "brand.signet-round", "file": "brand/signet-round.png",
   "size": [538, 549], "bytes": 150599, "category": "brand", "character": null,
   "use": "the signet on a navy disc — a round avatar or profile picture",
   "reads_on": ["light", "dark"], "sha256": "fc2cf8c4…"}]}
```

| Field | Meaning |
|---|---|
| `picture_id` | the id to ask for, the same as in the mascot set it is copied from |
| `file` | its path in that set — the file route takes the id, not this |
| `size` | width and height in pixels; every picture has a transparent ground |
| `category` | `brand` for a mark, `avatar` for a figure's profile picture |
| `character` | whose figure it is (`pip`); null for a mark |
| `use` | what the picture is for, in the set's own words |
| `reads_on` | the grounds it reads on — the light wordmark disappears on a dark one |
| `sha256` | the file's hash, which is also its `ETag` |

`GET /api/v1/pictures/file?picture_id=brand.signet-round` answers with the PNG itself. Its `ETag` is
the hash, so a request with `If-None-Match` answers `304` until the picture changes, and an id the
server does not carry answers `404 picture_not_found`. A profile picture is square or nearly so;
cut it to a circle on the client — the signets and Pip's picture are drawn for that.

Every picture is all rights reserved, as `rights_notice` says: the server's code license does not
cover them. A client of this server may show them unchanged; anything else needs permission.

## What to cache, and what tells you to drop it

`/timeframes`, `/validation-checks`, `/fields`, `/drawing-types` and `/pictures` change only when the
server does. Fetch each once and keep it; re-fetch when `/health` answers with a `version` or a
`started_at` you have not seen before. A `host_id` you have not seen is another installation: nothing you cached from the last one holds.
`/caller` changes when your token or its account changes, which is also a restart. `/health`,
`/machine-resources` and `/activities` are the ones meant to be asked repeatedly.
