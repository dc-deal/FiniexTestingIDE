---
id: audience
article_kind: term
title: audience
audience:
- algo
- code
short_text: >-
  Who a *documentation article* is written for, declared in its header: `algo`, whoever writes an
  algorithm; `consumer`, whoever calls the API from outside and cannot open the repository; `code`,
  whoever develops this project itself.
---

An article can name several. Not a permission: what a caller of the API may read is decided by the
grants of its token, never by who a text was written for. See
[Documentation Articles](../../docs/documentation_articles_guide.md#the-header).
