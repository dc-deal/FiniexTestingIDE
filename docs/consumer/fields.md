# What a field is called, and what it means

A response hands you a key and a value, and a screen needs more than that: a label, a sentence for the
tooltip, the words for `cli` or `sweep`, something better than a blank where the value is null. Coin
those yourself and every consumer coins others, so one figure ends up with three names. This route
serves them, one row per key.

**Not here:** the figures' units and how a figure adds up over several rows, which the documents of
each route say; and the full explanation of a field, which stands in the document its row names.

**Route**

```
GET /api/v1/fields
```

It is open, like the other routes that only state what this server's own names mean
([server](/api/v1/docs/server)). It changes only when the server does: fetch it once and keep it.

## One row

```json
{"key": ["field_key"], "fields": [
  {"field_key": "channel", "label": "Started via", "hint": "How it was started.",
   "document": "run-header", "heading": "Origin — who started the run", "example": "cli",
   "value_labels": [{"value": "cli", "label": "Command line"}, {"value": "sweep", "label": "Sweep"},
                    {"value": "direct", "label": "Direct call"}, {"value": "api", "label": "API"}],
   "null_text": null, "glossary_term": "origin"}
]}
```

| field | what it holds |
|---|---|
| `field_key` | the key as it is served, without the block it stands in: look up `channel` for `origin.channel` |
| `label` | the words to show for the field |
| `hint` | one sentence saying what it holds, short enough for a tooltip |
| `document` · `heading` | where it is explained: the document at `/api/v1/docs/{document}`, and the heading to jump to |
| `example` | a value the field can hold, in the type it is served in |
| `value_labels` | every value of a field that holds one of a fixed set, with the words to show for it; empty for every other field, one that is `true` or `false` included |
| `null_text` | what null means for this field, as a clause to put after a dash; null itself where no response serves the field as null |
| `glossary_term` | the id of the project's glossary term behind the field, null where it has none: `/api/v1/docs/terms/{glossary_term}` explains it ([the words](/api/v1/docs/docs)), on the `docs` grant |

## The label is the term

Show the label as it is written. Translate it if you translate, but do not coin another one: it is
how a reader finds the field in these documents.

**One key has one label, in every response that serves it**, because it means the same thing in each —
except where the table below names a response. No two keys share a label either. So a label needs no
word saying which list it came from, and a table over several sections can use the labels as its
headings as they are. Two keys have one label only where they hold one fact: the run list serves the
header's `run_type` as `group`, and its `origin.channel` as `origin_channel`.

In these responses the key is another figure or another thing, so do not use the row there:

| key | the row describes | not in |
|---|---|---|
| `dirty` | whether a repository's files differed from its commit | the `code_stand` of a session or a [sweep](/api/v1/docs/sweeps)'s combination: also true where nobody could read the state, or no repository holds the code |
| `role` · `type` | a component of the strategy | the drawing of an indicator series: what a drawn series is for, and how a price is written on the axis |
| `kind` | which kind of configuration a file holds | the drawing of an indicator series: how the series is drawn |
| `changes` | the uncommitted changes of a repository | [the contract](/api/v1/docs/server): what a contract moved |
| `direction` | the direction of the position, `long` or `short` | an order in [`venue_orders`](/api/v1/docs/order-events): the order's own side at the venue, so an order that closes a long reads `short` |
| `max_equity` | the highest equity the account reached so far | [booking periods](/api/v1/docs/booking-periods), a unit's total and a deployment's periods included: the highest inside the period or periods of the row |

In these the row fits, and the form differs:

- **A row that stands for several runs serves a list.** `orders_to` holds one value on a run and a list
  on a deployment, the values of its sessions. The label and the words for each value are the same.
- **`event_time` on a log entry is declared as a timestamp**, elsewhere as text; the value reads the same.
- **`symbols` and `workers` hold names on a configuration.** Where a list is about the symbols of an archive
  or a broker, or about the workers of a unit, it holds one object each.
- **`repository` in a `code_stand`** calls the application's own repository `framework`; the run header
  calls it `.`.
- **`features_beyond_venue` on a sweep or a result row is one text**, the names joined by commas.
- **`name`, `version`, `reason`, `message` and `lots` are general words**, and so are `symbol`, `start`,
  `end`, `enabled`, `data_broker_type` and `market_type`. Their label and hint fit every response; the
  document, the example and what null means are those of one.
- **A value can be listed that no answer holds**, because the same set also serves the inside of the
  application: `not_a_config` as a `read_status`, `sweep` as a `variant_kind`.

## A field without a row

Not every field is described yet: the catalog grows block by block. It holds every field of a row of
the [run list](/api/v1/docs/runs), of a [run header](/api/v1/docs/run-header), its blocks included, of the
[run summary](/api/v1/docs/run-summary) and of the [configuration directory](/api/v1/docs/directory),
and single fields of other responses, whose key says least about them: of orders, trades, booking
periods, deployments, scenarios, broker symbols and the warnings and errors, such as `in_flight_ms`
or `gap_between_starts`.
The keys around a list — `key`, `runs`, `count` — get no row: they are the answer's frame, and the
document of the list explains them. The same holds for the three keys around one file of the
[directory](/api/v1/docs/directory). New rows do not raise the contract, so fetch the list again when
the server was updated. For a key that is not in the list, use the label its document gives. Where no
document gives one, show the key itself rather than a label of your own.
