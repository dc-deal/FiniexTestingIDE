# What a refusal says

A status code alone tells you what you already have. One absence usually has several causes, and
each needs a different thing from you — retry, re-authenticate, pick another run, or stop and
report a defect. So every refusal names its **cause**, and there is no bare `not_found` anywhere
in this API.

```json
{"error": "symbol_not_found", "detail": "No symbol 'XYZ' for broker 'mt5' in the bar index"}
```

Every refusal has this shape, also one the web framework makes before a route is reached and a fault
nobody foresaw. A traceback never reaches you. The two answers that are not JSON are listed at the
end.

## `error` is for a program, `detail` is for a person

Branch on `error`. It is a stable, closed vocabulary: the table below is the whole of it.

`detail` you may show as it comes. It is written for whoever reads the answer — it names what
happened and, where the remedy is a setting, the setting. It never names a field of a response or
the code behind it, which is what would make it a sentence for a developer rather than for a
reader. The one exception is `artifact_unreadable`: it names the fields of the record that no longer
match, because they are the fault. It never holds a path of the server or a stored value.

These refusals carry a header you need:

- `401 unauthenticated` carries `WWW-Authenticate: Bearer`
- `429 rate_limited` and `503 store_index_busy` carry `Retry-After`

If you call from a browser, they are visible cross-origin — a browser hides every response header
that is not safelisted, so they are published deliberately.

## The vocabulary

| HTTP | `error` | Cause |
|---|---|---|
| 400 | `invalid_timestamp` | a timestamp filter is not ISO-8601 |
| 400 | `invalid_timeframe` | the timeframe is not one this server carries — `/api/v1/timeframes` lists them |
| 400 | `invalid_limit` | `limit` is outside the route's range — refused, never clamped |
| 400 | `invalid_period` | an indicator period is outside its range |
| 400 | `invalid_range` | `from` is not earlier than `to` |
| 400 | `empty_query` | a documentation or glossary search was asked for with nothing to search for |
| 400 | `query_too_long` | a documentation search is longer than the cap |
| 401 | `unauthenticated` | no token, or one this server does not know — carries `WWW-Authenticate: Bearer` |
| 403 | `forbidden` | the token holds no grant for this surface or this name |
| 404 | `run_not_found` | no such run in the run index |
| 404 | `reports_not_commissioned` | the run was started without report artifacts |
| 404 | `run_not_completed` | the run has no report artifact yet — still running, or it ended before its report phase |
| 404 | `artifact_not_produced` | the run persisted other sections but not this one |
| 404 | `config_snapshot_missing` | the run declares a configuration snapshot that was never filed |
| 404 | `rendered_config_missing` | the run has no rendered configuration on record — it is older than the record, or the document could not be kept or is gone |
| 404 | `run_header_missing` | the run index lists the run, but its header file is missing |
| 404 | `state_frames_not_recorded` | the run records no state frames — from before they were recorded, switched off, or a backtest, whose scenarios' frames are on their units' recorded streams |
| 404 | `state_frame_not_written_yet` | the unit has opened its streams and not written their first lines yet — its first state frame, or an indicator series' header |
| 404 | `streams_not_recorded` | the unit has recorded no stream over time — neither state frames nor an indicator series; a backtest's scenario records them only where its configuration switches them on |
| 404 | `unit_not_found` | the run records no unit of that name |
| 404 | `broker_not_found` | the broker is not in the bar index |
| 404 | `symbol_not_found` | the broker has no such symbol in the bar index |
| 404 | `no_bars_indexed` | the symbol is indexed but holds no bars |
| 404 | `timeframe_not_rendered` | no bars exist for that timeframe |
| 404 | `bar_file_missing` | the bar index lists the timeframe, but its bar file is gone |
| 404 | `coverage_report_unavailable` | the coverage cache holds no report for the symbol yet |
| 404 | `no_bars_in_range` | bars exist, but none in the requested window |
| 404 | `deployment_not_found` | no session in the run index and no row in the run-results ledger names that deployment |
| 404 | `sweep_not_found` | no such sweep in the run-results ledger |
| 409 | `sweep_objective_unrankable` | the sweep recorded a figure to rank by that cannot order its combinations — not a number, or one a run can leave undefined — so they cannot be ranked |
| 404 | `config_file_not_found` | the configuration directory lists no configuration of that name; it takes the whole `configuration_name`, never a file name alone |
| 404 | `document_not_found` | no document goes by that name — `/api/v1/docs` lists them |
| 404 | `term_not_found` | no served glossary term has that id — `/api/v1/docs/terms` lists them |
| 404 | `picture_not_found` | the server carries no picture by that id — `/api/v1/pictures` lists them |
| 404 | `route_not_found` | this server has no such path — not a missing run or symbol |
| 405 | `method_not_allowed` | the path exists and does not take this method; `Allow` names the ones it does |
| 409 | `artifact_unreadable` | a record of a run exists but no longer matches its model, usually its age |
| 422 | `invalid_request` | a parameter is missing or of the wrong kind; the sentence names each one, what it takes and what was sent, a long value only its beginning |
| 429 | `rate_limited` | too many attempts — carries `Retry-After` |
| 500 | `internal_error` | a fault on this side that no other cause names |
| 500 | `market_type_not_configured` | a broker in the bar index has no market type configured — a defect on this side |
| 500 | `identity_unbound` | a verified token is bound to no account — a defect on this side |
| 500 | `activity_registry_unreadable` | the list of what runs on the machine could not be read — not the same as nothing running |
| 503 | `store_index_busy` | another process is writing the index the route reads and it did not come free within a few seconds — carries `Retry-After`; ask again then |

## The four 404s of one run, and why they are four

Ask a run for a report section it does not have and the answer could mean four different things.
Each is a different code, because each needs something different from you:

```
run_not_found           → the id is wrong, or the run was pruned.      Check the run index.
reports_not_commissioned→ the run was never meant to write reports.    Nothing to wait for.
run_not_completed       → it is still running, or it died first.       Retry later, or give up.
artifact_not_produced   → it wrote others, not this one.               Read `artifacts` first.
```

The last one is the one to design against: the two pipelines produce **different** sets of
sections, so a client that assumes a fixed list gets a 404 for the difference. The run index
carries `artifacts` for exactly this reason — read it, then ask only for what is there. See
[runs](/api/v1/docs/runs).

## A 500 is never your doing

`internal_error`, `market_type_not_configured`, `identity_unbound` and `activity_registry_unreadable`
are `500`s: a defect or a fault on this side. None of them is reachable by sending a different request. If you
see one, it is worth reporting.

## A malformed request

A request with a parameter that is missing or of the wrong kind never reaches the route. It answers
`422`, and one sentence holds every fault, so you can correct them in one go:

```json
{"error": "invalid_request",
 "detail": "'from' is required. 'smoothing' must be 'sma', 'ema' or 'rma', got 'wilder'."}
```

The `400`s are the other half: there the parameter was well-formed and the route refused its value.

## The two answers that are not JSON

- **A preflight your browser sends and this server refuses**, because the page's origin or the method
  is not on its list, is plain text with `400`. Your code never sees it: the browser reports a
  network error instead.
- **A malformed `Range` header on a picture's file** is plain text with `400`, or `416` where the
  range lies outside the file. Send no `Range`; a picture is small.
