---
id: divergence-report
article_kind: term
title: divergence report
audience:
- algo
- code
short_text: >-
  A live deployment held against backtests of exactly its windows, each built from what its sessions
  recorded (#512): a gate that refuses an incomparable backtest, the measures — each day's decision,
  each order, the account values — and a verdict by bounds fixed before the run.
---

Each measure ends *passed*, *failed* or *not checked*; "passed" reads "no divergence beyond the
bounds over the compared days", never "parity proven". Kept under `runs/divergence/<report_id>/`.
