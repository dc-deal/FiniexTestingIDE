# Documentation Articles

A document that is edited in place can only be read as the page it is. The glossary explains one
term per entry, and an API answer, a search or a website could use the single entry — but to a
program it was one long file. So a text is kept as an **article**: one file under `articles/` with a
short header saying what it is. The page under `docs/` is built from the articles and is never
edited by hand.

Built this way today: the [Glossary](glossary.md). Every other document is still its own source, and
a built one says so in its first line. How to write the text itself is in the
[Documentation Style Guide](documentation_style_guide.md).

```
articles/terms/tick.md ─────────┐
articles/terms/bar.md  ─────────┼─► docs_build_cli.py build ─► docs/glossary.md
articles/documents/glossary.md ─┘        (the text around the terms)
```

## Change or add a term

1. Edit `articles/terms/<id>.md`, or create it — the header below is the whole form. Where the header
   names a `field_key`, the first sentence is the field's and is edited in the field's docstring.
2. Run `python python/cli/docs_build_cli.py build`.
3. Commit the article, or the field, and the built page together.

A test compares every built page with its articles, so a page edited by hand, or an article or a
field's first sentence changed without a build, turns the suite red and names the command.

To find the entry first, ask for it — by words that all stand in the term or its qualifier, or by the
class or function it is about:

```bash
python python/cli/docs_build_cli.py find-term drawdown
python python/cli/docs_build_cli.py find-term --code BookingPeriod
```

After a merge conflict in a built page, resolve the articles and build again; the page itself is
never merged by hand.

## The header

```markdown
---
id: account-model
article_kind: term
title: account model
audience:
- algo
- code
short_text: >-
  How an account holds value: `spot` (an inventory of assets) or `margin` (a balance plus margin
  arithmetic).
---

Configured as `trading_model`, read at runtime as `spot_mode`. See
[Market Model](../../docs/architecture/market_model.md).
```

| Key | What it holds |
|---|---|
| `id` | The file's name without `.md`: lower-case letters and digits, joined by hyphens |
| `article_kind` | `term` — one glossary entry, under `articles/terms/` · `document` — a whole page, under `articles/documents/` at the path it has under `docs/` |
| `title` | The term, or the page's heading. Two terms explained together are joined: `undefined · unmeasured` |
| `qualifier` | Optional, for a term: what stands in brackets behind it — its name in the code, or which of several meanings this entry is. Left out with `field_key`, which stands there itself |
| `audience` | Who it is written for, one or more: `algo` writes an algorithm · `consumer` calls the API from outside · `code` develops this project. A term for a `consumer` is served, see [below](#a-term-the-api-serves) |
| `short_text` | For a term: its first sentence. It is shown alone where there is room for one sentence, so it has to be true and complete without the rest. Left out with `field_key` |
| `field_key` | For a term that is the word for one served field, in place of `short_text`: the field's key |
| `served_document`, `served_heading` | Only for a term with the audience `consumer`: the document under `docs/consumer/`, by its name without `.md`, that explains it, and the heading there. Left out with `field_key`, whose field brings them |
| `code` | Optional, for a term: the one class or function it is about, as `python/…/module.py::Symbol`. Left out where a term is about several, or none |

The first sentence stands in the header and the rest below it; the page joins the two. A term needs
nothing below the header when one sentence says it all.

**A term that is one served field does not explain it a second time.** `error count` is the field
`error_count`, and the field's docstring already opens with a sentence, the one `GET /api/v1/fields`
serves as a tooltip. So the article names the field, and the build sets the sentence:

```markdown
---
id: error-count
article_kind: term
title: error count
audience:
- algo
- code
field_key: error_count
---

These are the ERROR records in its error pot. …
```

The text below goes on where that sentence ends: the values, what the word is kept apart from, where
to read on. The field has to be described in the field catalog and name the term back as its
`glossary_term`. A term that means more than its field keeps its own `short_text`, and the test names
it with the reason: `origin` covers every activity on the machine, the field only a run.

### A term the API serves

A term with the audience `consumer` is answered by `GET /api/v1/docs/terms`, so a screen can explain
its own label. Of the entry only the `qualifier` and the first sentence leave this repository, and
their reader has nothing else at hand:

```markdown
---
id: pane
article_kind: term
title: pane
qualifier: '`pane` on an *indicator series*'
audience:
- algo
- code
- consumer
short_text: >-
  One stacked area of a run's chart with its own scale: `price`, the candles' pane, or one under it
  named for the series drawn there.
served_document: indicator-series
served_heading: 'What the fields hold'
---
```

- Both do without a path, a class, a constant or an issue number. What only a developer needs goes
  below the header.
- A word in italics there is a promise that it can be looked up, so it is a served term itself.
- The heading exists in the document and explains the word. Where no served document does, the
  explanation is written there first.

A term is served when a reader of the answers meets it: a field, a label, a word the served documents
use. A term a label names is served, or `test_served_terms.py` lists it with the reason.

**Two entries for one word** each need a `qualifier`: `seq` *on a loop event* and `seq` *on an order
event*. Without one the build refuses the second.

**Quote a value that contains ` #` or starts with a backtick.** Unquoted, YAML reads everything from
the `#` on as a comment and drops it. The build refuses such a header, a key given twice and a key it
does not know, and names the file. Text under `short_text: >-` needs no quotes.

## Links

Write a link from where the article lies — `../../docs/…` from a term — so the editor and GitHub
follow it. The build rewrites it for the page. An address (`https://…`), a served route (`/api/v1/…`)
and a heading of the same page (`#…`) stay as written.

## What is held to the repository

Links are the first thing to break when a file moves, and a broken one is often a sign that the text
around it is out of date too. A test reads every page under `docs/`, every article, the readme and
the contributor guide, and fails with a list of the places where

- a link leads to a file, a heading or a served document that does not exist;
- a link names a line (`…py#L120`). The next edit above that line moves it, and the link still opens
  — on something else. Name the class or function instead:
  ``[`TickLoop.run`](../python/…/tick_loop.py)``, which is checked too;
- a path of this repository names no file, written as inline code or not. A pattern
  (`docs/<name>.md`) and an example whose name starts with `my_` are left alone, and so are `data/`
  and `user_configs/`, whose content differs per installation;
- the route of a served document is written out and no such document is served;
- a name in italics after "See" is neither a term of the glossary nor a heading or bold lead of the
  same page;
- an article's `code` names a class or function that is gone.

Code blocks are not read, because an example in one may name files that do not exist. Links to
websites are asked by a command rather than a test, since the answer depends on other people's
servers: `python python/cli/docs_build_cli.py check-external-links`.

## What the build does to the text

It sorts the terms, wraps prose at 100 characters without breaking a link or inline code, and leaves
tables, headings, quotes and code blocks alone. A document that holds the line `<!-- terms -->` gets
the terms at that place.
