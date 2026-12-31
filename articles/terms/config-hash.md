---
id: config-hash
article_kind: term
title: config hash
qualifier: '`config_hash`'
audience:
- algo
- code
short_text: >-
  Eight characters over two parts of a broker configuration: every symbol's specification in it,
  traded or not, and the fee structure — never when a value was fetched, and not the account terms
  (leverage, margin levels).
---

Two runs with the same hash traded under the same specifications and fees, but the hash cannot give
them back — `broker_config_id` names the copy that can. Where the symbols carry a fetch time, as on
`kraken_spot`, its values shifted once when the fetch time left the digest, so an older run's hash
differs from a newer run's over the same values. See
[Broker Config](../../docs/broker_config_guide.md).
