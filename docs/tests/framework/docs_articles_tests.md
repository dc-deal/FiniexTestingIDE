# Documentation Article Tests

A built page and its articles are both committed, so the two can drift apart without anything
failing: a page corrected by hand looks right until the next build takes the correction away. This
suite is what notices.

**Suite:** `tests/framework/docs_articles/`
**Runner:** `🧩 Pytest: Documentation Articles (All)` or `pytest tests/framework/docs_articles/ -v`

What an article is and how one is written: [Documentation Articles](../../documentation_articles_guide.md).

## Coverage

| File | Validates |
|---|---|
| `test_committed_documents.py` | every built page is what its articles say, and the message names the command · no page is left behind by an article that is gone |
| `test_doc_article_loader.py` | a header is read whole or refused: a value YAML would cut at a ` #`, a key given twice, an unknown key, an id that is not the file's name, a term without its first sentence, or with two sources of it · a term that names a served field opens with the field's sentence, and an undescribed field is refused · one term explained twice · an article in the wrong folder |
| `test_docs_builder.py` | a whole small glossary, character by character · the reader's order · a list stays a list · a link reaches the same place from the page as from the article · the command writes only what changed, and nothing when an article is refused |
| `test_doc_article_index.py` | a term is found by its word, its reader and the class it names, and every meaning of a word is returned · the look-up command says where the entry is edited, and says so when there is none |
| `test_field_terms.py` | a term that is the word for one served field takes its first sentence from it, and the field names the term back · a term that keeps its own is declared with the reason, and the declaration fails once it no longer applies |
| `test_docs_external_links.py` | every linked website is asked once · only an answer that the page is gone fails the command; a refusal or a timeout is printed as not checked — no request leaves the test |
| `test_markdown_wrapper.py` | wrapping moves line breaks and nothing else · wrapping twice changes nothing · a link and inline code stay whole · no line begins a list, a heading or a bold lead the text did not have |

What the documentation points at is held by the
[Documentation Consistency Tests](docs_consistency_tests.md).

The tests that need articles write their own into a temporary folder; only
`test_committed_documents.py` and `test_field_terms.py` read the repository's.
