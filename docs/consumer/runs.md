# The run index

Every report route is addressed by a run id, and a run id is a timestamp and a hash. Without an
index you would be guessing at those, and you would have to open each run in turn to find out what
it was, what it did and whether it even holds the section you want. This is that index: every
recorded run, newest first, each row saying what the run was, which kind of run it was, what it
produced — and, joined into the same request, what it did.

**Routes**

```
GET /api/v1/reports/runs
```

**What is not here:** the sections of a single run. Each one has its own document, and
[`/api/v1/docs`](/api/v1/docs) lists them. A sweep's combinations are in
[sweeps](/api/v1/docs/sweeps), a deployment's sessions in [deployments](/api/v1/docs/deployments);
both are families of runs, and neither is itself a run.

## One row is one run

```json
{ "key": ["run_id"], "results_key": ["currency"], "runs": [ ... ], "count": 3 }
```

A run is indexed from what it records about itself when it **starts**, so a run that crashed still
appears — with nothing in `artifacts`. Every indexed run is listed whether or not it produced a
report; an index with no rows is an ordinary `200`, never a 404. A lookup by `run_id` on any other
route is an exact match against this list.

`results_key` belongs to the nested `results` list further down: a run with two account currencies
has two entries there, and folding them into one loses data. See
[row keys](/api/v1/docs/row-keys).

## What the run was

The words to show a field under, with a sentence for a tooltip and what its null means, are served as
data for every field of a row: [fields](/api/v1/docs/fields).

| Field | Meaning |
|---|---|
| `run_id` | its identity, and its address on every other report route |
| `group` | which of the two pipelines produced it — `simulation` or `autotrader` |
| `name` | the scenario set it ran, or the profile it ran |
| `start_time` | when the run began |
| `parent_id` · `parent_kind` | the sweep or deployment it belongs to, and which of the two that id names |
| `ticks_from` · `orders_to` | which KIND of run this is |
| `data_windows` | the market window each unit was declared to cover, one per unit |
| `app_version` · `git_commit` | the program version and the commit it ran from |
| `configuration_name` · `config_snapshot` · `config_id` | the configuration it was commissioned with: which file, what that file is called, and its content |
| `run_purpose` | what the run is FOR — `regular`, `fixture` or `certificate` |
| `report_contract` | the contract its reports were written under |
| `fixture_superseded` | for a run of the fixture catalog, whether it is no longer its entry's current one |
| `origin_channel` · `origin_client` · `origin_principal` · `origin_host` | who started the run: how, which client, on whose behalf, on which installation — the header's `origin`, see [run header](/api/v1/docs/run-header) |

`group`, the two parent fields, `ticks_from`, `orders_to`, `data_windows` and `run_purpose` are the
subject of [run kinds](/api/v1/docs/run-kinds), and it is worth reading before branching on any of
them. The
trap in one line: **`group` is the pipeline, never the nesting** — a sweep combination is a
`simulation` whose parent names its sweep.

`start_time` is when the run was executed. `data_windows` is what it was asked to **cover**, one
window per unit and never one span over all of them. A date filter asks the second question, not
the first.

`configuration_name` is which **file** the run was started from, by its path in the project — the
same name [the directory](/api/v1/docs/directory) addresses a file by, so this is the key to join on.
It is null on a run recorded before contract 77 whose file is not known any more. `config_snapshot`
is that file's name alone, which several files may share. `config_id` is the registered identity
of that file's **content** as it stood when the run started: two runs naming the same id were given
the same file, and a changed file mints a new one. A stress variant run names the variant file, and
its id covers the variant and its base together, so a changed base mints one too. It is empty on a run that started before that
registry existed, and on one whose configuration could not be registered. The file itself is served
by [config](/api/v1/docs/config).

The same id does not mean the same settings. A parameter sweep's combinations all name the sweep's
base file, because each combination's parameters are applied after the file is read — they are
`sweep_params` on its row in [sweeps](/api/v1/docs/sweeps). And the application's own defaults,
merged in under the file, are in no `config_id`; what came of all of it is on
[rendered config](/api/v1/docs/rendered-config). What a run keeps of each thing it used, and where,
is on [run header](/api/v1/docs/run-header).

`report_contract` is the [contract](/api/v1/docs/contract-log) number of the code that started the
run. A later contract can add a figure that an older run serves as `0` or `null`; when this number
is below the one the server answers with, check the contract log before reading such a figure as a
measurement. `null` on a run recorded before the field.

`fixture_superseded` is about the runs this side produces for consumers to pin — its fixture
catalog. `false`: the run was made by its entry's current catalog production, so it is the one to
pin. `true`: an older catalog production made it, one that failed its check, or a production of an
entry the catalog no longer declares. A replaced run that
passed its check stays until this side releases it, so a pin on it keeps working until you move
it. `null`: no catalog production made the run — every ordinary run and every test run. A list
hiding superseded fixtures filters on `true` alone.

## `artifacts` and `reporting`, read as a pair

`artifacts` names every report file the run persisted, and nothing else the run's folder holds —
never a stream, a record a session writes as it runs, or a file left by an interrupted write.
`has_reports` is derived from that list being non-empty, so the two can never disagree.

**The two pipelines produce different sets of sections.** An AutoTrader session has no scenario
details, no profiling and no aggregated portfolio, so a client that assumes one fixed list of
sections gets a 404 for the difference — `artifact_not_produced`. Read `artifacts` first and ask
only for what is there. [Errors](/api/v1/docs/errors) has the four 404s of one run and what each
one asks of you.

`reporting` is `expected` or `none` and says whether the run was ever **commissioned** to report.
Read it together with `artifacts`: without the pair, a run that crashed before its report phase
and a run that was never meant to write one look identical. [Run kinds](/api/v1/docs/run-kinds)
has the three cases side by side.

A run with no artifacts at all exists as logs only, which is a legitimate state and not an
omission. A backtest stopped while it wrote its report is the exception: the sections written
before the stop are on disk and served, though `artifacts` names none of them and its `results`
stay null.

## `stream_files` — the run's streams

`stream_files` names the run's streams: today the [order events](/api/v1/docs/order-events) and,
for an AutoTrader session, its [state frames](/api/v1/docs/state-frames) and one
[indicator series](/api/v1/docs/indicator-series) file per drawing worker. A live session writes them
as it runs, a backtest its order events with its report. They are kept out of `artifacts` on
purpose. A live session writes its order events from its first order and its state frames from its
first pass, so a session that ended without its report still has them — counted as artifacts, it
would read as reported. Ask for a stream whenever it is listed, whatever `artifacts` says.

A backtest's state frames and indicator series are not listed here: this list names the files of the run,
and those are one per scenario, recorded only where switched on. Ask the scenario's
[recorded streams](/api/v1/docs/recorded-streams).

## `recording` — whether a session still records

A session that is running and one that died before its report look alike everywhere else on a row:
both have a start, and both have the ledger rows of the days they sealed but not the row of a
close. A row whose `stream_files` names
`state_frames.jsonl` therefore carries `recording`, the verdict the
[state frames](/api/v1/docs/state-frames) route gives for the same stream at the same moment —
`current` while it writes on its cadence, `stopped` when its frames stopped without an end, `ended`
once its last frame is the one written at its end. It is null on every other row, before a
session's first frame, for a session replaying recorded data before its end, and where the stream
cannot be read. The frame itself, its age and how the session ended are that route's.

## What the run did

The figures come from the run-results ledger, joined into this same request — so listing runs
costs one call rather than one call per run.

`results` is one entry per account currency: `currency`, `net_pnl`, `total_trades`, folded from
that run's booking periods. It has three states and they are not interchangeable — null, `[]`, and
a list. Null means the ledger holds nothing for this run (it has sealed no trading day yet, it died
before it sealed one, or it was never commissioned to report); `[]` means it closed with no figures
to record. [Nulls](/api/v1/docs/nulls) has the general rule.

An AutoTrader session books each trading day as it closes, so a session still running — or one that
died before its end — has `results` already: the days it sealed so far. Its `run_outcome` and the
counts below stay null until its close is booked.

**Nothing here is summed across currencies, and nothing should be.** The entries are folded per
currency precisely because a P&L column added over two currencies is not a number.

`run_outcome` is how the run ended:

| Value | Meaning |
|---|---|
| `success` | every unit completed and nothing logged an error |
| `finished_with_errors` | the run completed, but errors were logged |
| `failed` | units failed, or a session ended in an emergency shutdown |
| `crashed` | the process did not complete |

Three counts stand beside it: `error_count`, `warning_count` — findings a validator produced —
and `log_warning_count`, warnings the run itself logged. The two warning channels are
deliberately separate; [warnings and errors](/api/v1/docs/warnings-errors) explains them. All
four are null where they were not recorded, and **not recorded is not the same as clean**.

`total_units`, `failed_count` and `succeeded_count` say how many units the run had — its
scenarios in a backtest, the session in live — and how many of them failed or did not, so a row
can read "2 of 3" without opening the run. They are the run's
[warnings-errors](/api/v1/docs/warnings-errors) outcome counts, the same three names with the same
meaning. A scenario refused before it ran counts as a failed unit. All three are null where they
are not known: on a run recorded before contract 56, while a session still runs — its sealed days
carry no count until its close — and on a run that died before its close.

`tick_timespan_seconds` is the **market** time the run's units processed, covered together so a
stretch two scenarios share counts once. It is neither wall-clock time nor a sum over the units,
and it is null where it was not recorded — the figure arrived in contract 17.

## `size_bytes` is zero for two different reasons

Bytes on disk, stamped once when the run finished rather than measured when you ask. It reads
`0` both on a run indexed before the figure existed **and** on a run still in flight —
indistinguishable on purpose, because both mean "no figure was recorded". Render it as unknown;
an empty run is the one thing it does not mean.

## Four lists, four counts, and they differ on purpose

A simulation run's scenarios appear in four places, and the four counts are not meant to agree.
Each route answers a different question, so four correct answers read as a contradiction unless
you know which question you asked:

| Stage | What it is | Where |
|---|---|---|
| **declared** | every scenario the configuration names, switched-off ones included | [config](/api/v1/docs/config) |
| **attempted** | every enabled scenario the engine tried, each with its outcome | [scenario details](/api/v1/docs/scenario-details) |
| **produced** | every scenario that ran and wrote results | [portfolio](/api/v1/docs/portfolio) and the other per-unit sections |
| **counted** | what the run's own KPIs are summed over | [run summary](/api/v1/docs/run-summary) |

The run summary states that difference itself — which units are missing from its figures, and why
— so you never have to compare two routes to learn what a number leaves out.

**Scenario details is the authority for "which scenarios does this run have".** It is the one
section built from the batch rather than from the results, so a scenario that produced nothing is
still a row there rather than an absence.

An AutoTrader session has no scenario grid at all: a session is one unit. The list of one bot's
sessions is [deployments](/api/v1/docs/deployments).
