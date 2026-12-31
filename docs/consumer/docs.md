# Reading the documentation from the API

You are holding a response and do not know what one of its fields means. The explanation exists
and is written down — in a repository you may not have. Over three conversations on 2026-09-17
the meaning of a data origin, the gap categories and the difference between coverage and gaps
were each explained by hand, in prose, to somebody who had no way to look them up. These routes
replace that: the same documents, served by the same server that serves the data.

Every route also names its own document. The answer carries a header:

```
Link: </api/v1/docs/booking-periods>; rel="describedby"
```

`describedby` is a registered relation meaning exactly that — the resource that describes this
one — so following it needs no agreement with us beyond the HTTP specification.

**What is not here:** anything about how this project is built. These documents describe what
the API answers with. They are written for somebody integrating against it, not for somebody
changing it.

## The routes

| Route | Answers with |
|---|---|
| `GET /api/v1/docs` | every document this server carries, with the routes each one describes |
| `GET /api/v1/docs/search?q=…` | the passages that best answer a question, best first |
| `GET /api/v1/docs/{name}` | one document in full, as `text/markdown` |
| `GET /api/v1/docs/terms` | the glossary terms these documents and a screen use, each in one sentence; `?q=…` narrows them |
| `GET /api/v1/docs/terms/{term_id}` | one of those terms |

The document route is this API's only answer that is not JSON. A document is markdown and is
served as markdown — wrapping prose in a JSON string would only make you unwrap it.

## Search, when you do not know the document's name

You know what you want to understand; you do not know what the document is called. The search
answers in **passages** rather than documents — a passage being the text under one heading — so a
hit names the heading that carries the answer and the line it starts at:

```json
{ "document": "gaps", "heading": "Why a weekend is not a gap in the data",
  "line": 34, "score": 9.214, "snippet": "a weekend is `weekend` on forex and never appears …" }
```

Fetch `/api/v1/docs/gaps` and start reading at that line.

`terms_not_matched` lists the words of your query that appear in **no** document. That is the
field to read when an answer looks wrong: a word that is not our vocabulary contributes nothing
to the ranking, and from the outside that is invisible. If `origin` matched and `provenance` did
not, the documents call it something else.

`passages_searched` says how large the corpus behind the answer was, which is what makes an empty
`hits` readable — nothing matched, rather than nothing was searched.

A *passage* is deliberately not a *section*: in this API a section is one section of a run report,
and one word carrying two contracts is how a reader comes to hold the wrong one.

## What the ranking does and does not promise

It is Okapi BM25 over the passages, which weighs a rare word far above a common one. That is what
makes a query of ordinary words land on the one passage using an unusual one — and it is also why
a good hit often does **not** contain every word you typed. Do not read a missing word
as a bad match.

`score` is comparable within one answer and meaningless between two: it depends on how rare your
words are, so the best hit for one query may score three times the best hit for another without
being three times better.

## The words, one sentence each

A label such as *Drawdown* or *Dry run* is a word with a fixed meaning in this project, and a guess
from the word alone is often wrong. The terms route explains it in place, without a document to read:

```json
{"key": ["term_id"], "terms": [
  {"term_id": "pane", "term_names": ["pane"], "qualifier": "`pane` on an *indicator series*",
   "definition": "One stacked area of a run's chart with its own scale: `price`, the candles' pane, or one under it named for the series drawn there.",
   "document": "indicator-series", "heading": "What the fields hold"}
]}
```

| field | what it holds |
|---|---|
| `term_id` | the term's id: what `/docs/terms/{term_id}` takes, and what `glossary_term` in [fields](/api/v1/docs/fields) holds |
| `term_names` | the word; several where one entry explains words that belong together, such as *stale* and *blind* |
| `qualifier` | where the word stands, or which of its meanings this is; null where it needs no telling apart. One word can have two terms, so show the qualifier beside it |
| `definition` | one sentence, complete on its own |
| `document` · `heading` | where it is explained: the document at `/api/v1/docs/{document}`, and the heading to jump to |

`qualifier` and `definition` are inline Markdown: code in backticks, and a word in italics is itself a
term of this list, so it can be a link — look it up by its name in `term_names`.

**`q` narrows the list, it does not rank it.** Every word of it has to stand in the name, the qualifier
or the definition, in any case and as part of a longer word too; `dry_run` and `dry-run` find *dry
run*. That is stricter than the search above, because one sentence is all there is to match. Terms
whose own name holds the query come first, the rest in alphabetical order. No match is an empty list,
never an error.

**Served are the terms a reader of these answers meets, not the project's whole glossary.** The rest is
written for people who develop this project or write an algorithm for it. Such a term answers
`404 term_not_found` like an id nobody uses. Every `glossary_term` that `/fields` names is served.

The routes stand on the `docs` grant with the documents they point into, while `/fields` is open: a
caller without that grant reads a field's own sentence there and cannot look its term up. On
`/docs/terms/{term_id}` the name of a grant is the term's id, so `docs:pane` opens that term — and a
document called `pane`, were there one. In practice the grant is `docs:*`.

## Errors

An empty `q` is refused with `400 empty_query` rather than answered with everything or with
nothing. One character is enough to search, so an empty query is an error and not a stage of
typing. A query longer than the cap is `400 query_too_long`; a name no document goes by is
`404 document_not_found`, and an id no served term has is `404 term_not_found`. On the terms route `q`
may be left out, and is refused in the same two cases when it is sent. The full vocabulary is in [errors](/api/v1/docs/errors).
