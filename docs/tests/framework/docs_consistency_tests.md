# Documentation Consistency Tests

A page that names a moved file or a renamed class still reads well, so nobody notices until a reader
follows the link. In the page on session ends, most links into the code named a line, and most of
those lines had moved on to unrelated functions while every link still opened. This suite holds every
reference in the documentation to what is there. It builds nothing and changes nothing.

**Suite:** `tests/framework/docs_consistency/`
**Runner:** `🧩 Pytest: Documentation Consistency (All)` or `pytest tests/framework/docs_consistency/ -v`

What is checked, and how to write a reference that passes:
[Documentation Articles](../../documentation_articles_guide.md#what-is-held-to-the-repository). The
built pages held to their articles are the [Documentation Article Tests](docs_articles_tests.md).

## Coverage

| File | Validates |
|---|---|
| `test_documentation_consistency.py` | this repository's pages: one test per kind of reference, each listing every fault as `file:line` |
| `test_documentation_checks.py` | the checks themselves, over a page of their own: each refuses the fault it is for and passes a good reference |

The checks are in `tests/shared/documentation_checks.py`. The files they compare with are the ones git
lists, new and uncommitted ones included; without git the suite fails instead of passing unchecked.

## Not checked

Paths inside code blocks, where an example may name files that do not exist, and websites, which a
command asks instead: `python python/cli/docs_build_cli.py check-external-links`.
