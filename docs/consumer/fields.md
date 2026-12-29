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
| `glossary_term` | the id of the project's glossary term behind the field, null where it has none. No route serves the terms yet |

## The label is the term

Show the label as it is written. Translate it if you translate, but do not coin another one: it is
how a reader finds the field in these documents.

**One key has one label, in every response that serves it**, because it means the same thing in each.
No two keys share a label either. So a label needs no word saying which list it came from, and a
table over several sections can use the labels as its headings as they are. The one case of two keys
with one label is one fact under two keys: a flat row repeats a nested field, as `origin_channel` on
the run list repeats `origin.channel` of the run header.

Three things to know when you look a key up:

- **A row that stands for several runs serves a list.** `orders_to` holds one value on a run and a list
  on a deployment, the values of its sessions. The label and the words for each value are the same.
- **`group` has no `value_labels` yet.** It holds `simulation` or `autotrader`, but is served as plain
  text.
- **`error_count` on a [sweep](/api/v1/docs/sweeps) is another figure:** how many of its combinations
  gave no usable data. The row here describes the logged errors of a run.

## A field without a row

Not every field is described yet: the catalog grows block by block. It holds every field of a row of
the [run list](/api/v1/docs/runs), and of a [run header](/api/v1/docs/run-header) the origin, the
data windows and the settings that differ in a twin pairing. The keys around a list — `key`, `runs`,
`count` — get no row: they are the answer's frame, and the document of the list explains them. New
rows do not raise the contract, so fetch the list again when the server was updated. For a key that
is not in the list, use the label its document gives, as [run header](/api/v1/docs/run-header) does
for every key of a run's header. Where no document gives one, show the key itself rather than a
label of your own.
