---
id: deficiency
article_kind: term
title: deficiency
qualifier: '`DataDeficiency`; `deficiencies` in the tick index'
audience:
- algo
- code
code: python/framework/types/data_deficiency_types.py::DataDeficiency
short_text: >-
  What an archived file LACKS: `no_quote`, `no_arrival_time`, `arrival_time_reconstructed`,
  `arrival_time_offset`, `missing_trades`, `synthetic`.
---

Measured from the data, never inferred from a format version, and counted once per run. Not a gap in
time, and not a property of the venue. See
[Data Provenance](../../docs/architecture/data_provenance.md).
