# Documentation Style Guide

How documentation is written in this project. Each rule carries an example from this tree —
none invented.

The premise: **documentation is read far more often than it is written, and the reader is
usually in a hurry and slightly lost.** Every rule below follows from that.

A page whose first line says it is built from `articles/` is edited there; these rules hold for the
article's text. The form of an article, its header and its links are in
[Documentation Articles](documentation_articles_guide.md).

---

## 1. Open with the problem, not with a label

The first paragraph earns the rest of the document. State what goes wrong without this thing,
then what it does about it. A label tells the reader nothing they could not read off the title.

Label — the reader still does not know why this exists:

> This guide shows you how to create a custom strategy with FiniexTestingIDE.

Problem — `architecture/reporting_pipeline.md`:

> Run statistics used to be derived **and** formatted inside the console print step, so the API
> would have to re-derive them and the two pipelines drifted apart. The reporting pipeline
> separates the three concerns so every consumer renders identical data from one model.

## 2. Say what is *not* here

A reader who is in the wrong document should find that out in the first screen, not the third.
State the boundary and link across it.

From `architecture/live_execution_architecture.md`:

> For shared architecture (AbstractTradeExecutor, fill processing, portfolio, design decisions):
> see `architecture_execution_layer.md`

## 3. Tell the reader what to do, not only what the document contains

A guide that lists its contents leaves the reader to work out the next action.

From `user_guides/adapter/adapter_development_guide.md`, after naming the two reference
implementations:

> Read either alongside this guide.

## 4. Claim first, evidence second

State the rule flat, then prove it. Do not build up to it — the reader who stops halfway should
still have the rule.

Weak: *"There are several considerations when deciding how often to write state to disk,
including performance and durability trade-offs."*

Strong: *"The position book is written on structural change, not on every tick. One write costs
11 ms on this tree, and a trailing stop would otherwise write on nearly every tick of a trend."*

## 5. A number — and what another system offers — carries its date and its source

Measurements age, and so do other systems: a venue adds an order type, a framework changes a default. A
number, or a statement about what a venue, a broker or another framework offers, without a date cannot be
re-checked — and an undated one that has gone stale is worse than none, because it looks verified. Say when
it was checked and where it was read.

> Measured 2026-08-31, `/app` against the container's own ext4: `stat` 616× · `read` 110× ·
> `write` 65× · a directory walk 282×.

## 6. Never state a count that will grow

"The fourteen stores", "Total tests: 87", "three categories" above a table that counts — each
goes stale on the next addition, and the enumeration is directly underneath. What counts at
**runtime** may be printed, because it is derived and cannot drift.

The same holds for a list. A sentence that names the members of a growing set — the families a
cache covers, the stores a command walks — is extended with every addition, so each one grows the
diff by a line that says nothing, and the copy nobody extends goes wrong. Name where the set lives
instead (the command that prints it, the section that has it whole), or mark an example as one
(*such as*). A list stays where the document IS the source, or where it describes a fixed set —
one release's changes, a decision's options.

## 7. One H1 per document

The H1 is the document's identity. A second one means the file is two documents.
Measured 2026-09-12: every document in this tree holds to it.

## 8. Name a heading for what is under it

`## Overview` was the most common heading in this tree when it was last measured — 47
occurrences on 2026-09-11 — and it says nothing a
reader at the top of a document does not already know. `## Why`, `## What breaks without this`,
`## Tick flow, phase by phase` all say something.

And use **one name per concept**, the same rule that governs file and store names. Currently
split on 2026-09-11:

| Same section, two names |
|---|
| `Running` vs `Running the Tests` |
| `Fixtures` vs `Fixtures (conftest.py)` |
| `Architecture` vs `Architecture Notes` |

## 9. Wrap prose at roughly 100 characters

Every commit in this project is reviewed line by line. A one-word change inside an
800-character paragraph produces a diff of the whole paragraph; the same change in a wrapped
paragraph produces a one-line diff.

*Measured 2026-09-12: 64 documents wrapped, 45 did not, and the longest single prose line
ran to 717 characters.* Tables, code blocks and diagrams are exempt.

## 10. Draw the flow, write the rest

An ASCII diagram earns its place when the subject is a **flow, a stage split, or a boundary** —
something the reader would otherwise have to hold in their head while reading three paragraphs.
It does not earn its place as decoration for something a sentence already says.

```
CAPTURE  (source-specific, raw)      DERIVE (shared, pure)        PRESENT (thin renderers)
  sim:  List[TradeRecord]  ──┐                                      ┌─► console
        per scenario         ├─► postprocessor → ReportModel ──────┼─► CSV
  live: List[TradeRecord]  ──┘      (off the hot loop)              └─► API → frontend
```

## 11. Link instead of restating

A fact restated in a second document goes wrong the day the first one changes, and the copy
nobody edits is the one that decays. Link to the owner of the fact. This holds for
configuration defaults, thresholds, file paths and counts alike.

A link into the code names the class or function and never a line: the line moves with the next edit
above it, and the link goes on opening the wrong place. A test holds both, and every other link, to
what exists — see [Documentation Articles](documentation_articles_guide.md#what-is-held-to-the-repository).

## 12. Explain a convention in words, never by a rule number

"The error pot (§35)" tells a reader nothing: there is no numbered rulebook in this repository for
them to open, so the reference answers no question and makes the sentence look as if it had. Where
a document leans on a convention, it states the convention's reason in a sentence of its own — or
links to the document that explains it, by that document's heading.

## 13. Show the one key, link the whole configuration

An inline example shows the few lines a paragraph is about — the key, its value, and what it
does — and nothing around them:

```json
"scenario_settings": { "start_date": "2026-01-25T16:00:00+00:00", "max_ticks": 5000 }
```

A complete scenario set or profile never lives in a document. It is copied once, drifts from the
schema the day a key is renamed, and nothing notices, because no program reads it. Link to a file
the suite loads instead (`configs/scenario_sets/backtesting/…`, `configs/autotrader_profiles/mock/…`,
`tests/fixtures/…`): a renamed key then turns a test red rather than a reader's run. The large
documentation projects settle it the same way — code examples that are compiled or run as tests,
or kept as files in the repository beside the page that shows an excerpt.

---

## Who is reading, and how deep

Documentation here serves readers at different depths, and mixing them serves none of them:

| Layer | Reader | Wants |
|---|---|---|
| **Quickstart** (`docs/user_guides/`) | writing their first algorithm | the contract their code sees, and a worked example. No internals. |
| **Architecture** (`docs/architecture/`, `docs/autotrader/`) | debugging, optimising, or contributing | what happens between the call and the broker — classes, threads, queues, storages |
| **Integration** (`docs/user_guides/adapter/`) | building a broker adapter | the contract to satisfy, the reference implementation, the pitfalls |
| **Consumer** (`docs/consumer/`) | calling the HTTP API from outside | what a field means, what a null means, which refusal to branch on. **No repository at all.** |

The cross-layer rule: a quickstart never explains internals. If it has to, the API has a leaky
abstraction and that is the bug to fix.

The consumer layer has a sharper version of that rule, because the API **serves these documents**
(`/api/v1/docs`) to readers who cannot open this repository. A file path, a class name, an issue
number or a rule number in one of them points at something the reader has no way to reach, so it
answers nothing and makes the sentence look as though it had. Say the thing instead, or link to
another served document by its route.

---

## Before publishing

- Does the first paragraph say what breaks without this?
- Would a reader in the wrong document know within one screen?
- Is every number, and every statement about another system, dated — and does every count refer to something that cannot grow?
- One H1, headings named for their content, prose wrapped?
- Is anything restated here that another document owns?
- Does any sentence lean on a rule number (`§…`) instead of saying the rule?
- Is every example either a few lines about one key, or a link to a file the suite loads?
