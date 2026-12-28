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

1. Edit `articles/terms/<id>.md`, or create it — the header below is the whole form.
2. Run `python python/cli/docs_build_cli.py build`.
3. Commit the article and the built page together.

A test compares every built page with its articles, so a page edited by hand, or an article changed
without a build, turns the suite red and names the command.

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
| `qualifier` | Optional, for a term: what stands in brackets behind it — its name in the code, or which of several meanings this entry is |
| `audience` | Who it is written for, one or more: `algo` writes an algorithm · `consumer` calls the API from outside · `code` develops this project |
| `short_text` | For a term: its first sentence. It is shown alone where there is room for one sentence, so it has to be true and complete without the rest |

The first sentence stands in the header and the rest below it; the page joins the two. A term needs
nothing below the header when one sentence says it all.

**Two entries for one word** each need a `qualifier`: `seq` *on a loop event* and `seq` *on an order
event*. Without one the build refuses the second.

**Quote a value that contains ` #` or starts with a backtick.** Unquoted, YAML reads everything from
the `#` on as a comment and drops it. The build refuses such a header, a key given twice and a key it
does not know, and names the file. Text under `short_text: >-` needs no quotes.

## Links

Write a link from where the article lies — `../../docs/…` from a term — so the editor and GitHub
follow it. The build rewrites it for the page. An address (`https://…`), a served route (`/api/v1/…`)
and a heading of the same page (`#…`) stay as written.

## What the build does to the text

It sorts the terms, wraps prose at 100 characters without breaking a link or inline code, and leaves
tables, headings, quotes and code blocks alone. A document that holds the line `<!-- terms -->` gets
the terms at that place.
