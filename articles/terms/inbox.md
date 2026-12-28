---
id: inbox
article_kind: term
title: inbox
audience:
- algo
- code
short_text: >-
  Three different places, so the bare word is not used alone:
---

- **import inbox** — the one folder a producer's files wait in until an import takes them:
  `data/raw/`, flat, for tick exports and signal JSONL alike, loose or in zips; each file goes to
  the import of its kind. An import writes the archive from it, and every import drains it: a file
  the archive took — written, or skipped as a duplicate — moves to `data/finished/`, one it refused
  or failed on to `data/refused/` with its reason beside it; a zip there is unpacked and moves on
  the same way. The import screen's first step scans it. See
  [Data Import Pipeline](../../docs/data_pipeline/data_import_pipeline.md#the-import-screen-its-log-and-its-estimate).
- **signal inbox** (`SignalInbox`) — the buffer between a signal stream's transport thread and the
  loop: it holds the snapshots that arrived until the loop takes them. See
  [Signal Data Source](../../docs/data_pipeline/signal_data_source.md).
- **executor inbox** — where a session's broker answers (acknowledgements, fills, query results)
  wait until the executor drains them, on every pass of the loop, tick and heartbeat alike. See
  [Live Execution](../../docs/architecture/live_execution_architecture.md).
