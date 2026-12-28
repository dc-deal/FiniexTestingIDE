---
id: golden-sample
article_kind: term
title: golden sample
audience:
- algo
- code
short_text: >-
  A fixture-catalog entry's production frozen into `tests/fixtures/golden_samples/` by
  `fixture_catalog_cli.py freeze`: its runs' report sections, ledger and run-index rows and the
  read-time views composed from them, with the code and the time they came from.
---

A suite rebuilds the aggregates from it on every commit and compares field by field, so a change
that moves a number shows which; what cannot be rebuilt from a sample says why. See
[Fixture Catalog](../../docs/architecture/fixture_catalog.md#golden-samples--a-productions-aggregates-frozen).
