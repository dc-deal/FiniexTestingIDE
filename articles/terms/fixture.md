---
id: fixture
article_kind: term
title: fixture
audience:
- algo
- code
short_text: >-
  Never used alone.
---

*Fixture run* (`run_purpose: fixture`): a run constructed to show something — every run a test
starts, and every run a consumer pins; its numbers are built, not earned. *Test fixture*: the data a
test reads from `tests/fixtures/`, or a pytest fixture in a `conftest.py`. A consumer's *fixtures*
are the answers it captured from this API to test against. A *current fixture* is the run a catalog
entry's newest verified production made — see
[Fixture Catalog](../../docs/architecture/fixture_catalog.md); a *superseded* one
(`fixture_superseded: true`) was made by an older or a failed production. See *run purpose*.
