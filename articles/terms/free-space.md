---
id: free-space
article_kind: term
title: free space
qualifier: '`free_bytes` in the machine view''s `disks`, `storage.min_free_gb_to_start`, `storage.warn_free_gb`'
audience:
- algo
- code
short_text: >-
  The room on a filesystem that a process which is not root may still write.
---

Not the filesystem's whole free space: the last few percent are reserved for root, and a session
running as root would write into them until the very last byte. See
[Unattended Operation](../../docs/autotrader/unattended_operation.md#the-disk-under-the-records).
