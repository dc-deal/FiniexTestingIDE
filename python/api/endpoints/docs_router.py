"""
Documentation API router (#524, #568, #665) — the documents this server carries, a search over them,
and the glossary terms they use.

A consumer of this API cannot read this repository. Until these routes existed, every question
about what a field means was answered by hand, in prose, by somebody who could — and the answer
already existed, written down, in a file the asker had no way to open.

The ORDER of the routes in this file is load-bearing: `/docs/search` and `/docs/terms` are declared
before `/docs/{name}`, because the parameterised route matches a literal one and would quietly answer
with a document called "search". A test pins the order rather than a comment, since the failure
is silent and a reordering looks harmless.

The terms stand behind the `docs` grant like the documents they point into, although the field
catalog, which names them, is open: a row is only half an answer to a reader who may not open the
document it names.

`/docs/{name}` is this API's only route that does not answer with JSON: a document is markdown and
is served as markdown, because turning prose into a JSON string would only make a consumer undo it.

**Not to be confused with the schema browser at `/docs`.** That one is FastAPI's own, it sits at
the application root rather than under `/api/v1`, and it is switched off as soon as a consumer is
configured. These routes are content, carry no interactivity, and are always on.
"""

from typing import Optional

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import PlainTextResponse

from python.api.api_error_catalog import (
    DOCUMENT_NOT_FOUND,
    EMPTY_QUERY,
    INVALID_LIMIT,
    QUERY_TOO_LONG,
    TERM_NOT_FOUND,
    api_error,
)
from python.api.api_route_documents import describes, routes_by_document
from python.framework.docs_articles.doc_article_index import doc_article_index
from python.framework.docs_search.docs_corpus import DOCS_ROOT
from python.framework.docs_search.docs_search_index import docs_search_index
from python.framework.types.api.docs_types import (
    DocListResponse,
    DocRow,
    DocSearchHit,
    DocSearchResponse,
    GlossaryTermListResponse,
    GlossaryTermRow,
)
from python.framework.types.doc_article_types import DocArticle, DocAudience

router = APIRouter()

# The most hits one search answers with. A caller asking for more is asking for a reading list
# rather than an answer, and the ranking's tail is where its confidence runs out.
MAX_DOC_HITS = 50

# How long a query may be. The ranking scores every term against every passage, so a pasted
# paragraph costs a multiple of what it can possibly return — and it returns no more than a few
# well-chosen words would.
MAX_QUERY_CHARS = 200

_DEFAULT_HITS = 8


@router.get('/docs', response_model=DocListResponse, openapi_extra=describes('docs'))
def list_documents(request: Request) -> DocListResponse:
    """
    Every document this server carries, with the routes each one describes.

    Args:
        request: The request, for the mounted routes behind the `routes` field

    Returns:
        One row per document, by name
    """
    index = docs_search_index(DOCS_ROOT)
    by_document = routes_by_document(request.app)
    return DocListResponse(documents=[
        DocRow(name=name, title=title, summary=summary, routes=by_document.get(name, []))
        for name, title, summary in index.get_documents()
    ])


@router.get('/docs/search', response_model=DocSearchResponse, openapi_extra=describes('docs'))
def search_documents(
    q: str = Query(..., description='What to search for — a few words, in your own vocabulary'),
    limit: int = Query(_DEFAULT_HITS, description='Maximum hits to return'),
) -> DocSearchResponse:
    """
    The documentation passages that best answer a query, best first.

    An empty `q` is refused rather than answered with everything or with nothing: one character
    is enough to search, so an empty one is the caller's error and not a stage of typing.

    Args:
        q: The query
        limit: Maximum hits to return, at most MAX_DOC_HITS

    Returns:
        The best passages, each naming its document, its heading and the line it starts at
    """
    query = _checked_query(q)
    if limit < 1 or limit > MAX_DOC_HITS:
        raise api_error(INVALID_LIMIT, maximum=MAX_DOC_HITS, limit=limit)

    index = docs_search_index(DOCS_ROOT)
    ranked, unmatched = index.search(query, limit)
    return DocSearchResponse(
        query=query,
        passages_searched=index.get_passage_count(),
        hits=[DocSearchHit(document=passage.document, heading=passage.heading,
                           line=passage.line, score=round(score, 3),
                           snippet=index.snippet_for(passage, query))
              for score, passage in ranked],
        terms_not_matched=unmatched,
    )


@router.get('/docs/terms', response_model=GlossaryTermListResponse,
            openapi_extra=describes('docs'))
def list_terms(
    q: Optional[str] = Query(None, description='Words that all stand in the term, its qualifier or '
                                               'its definition; without it, every term'),
) -> GlossaryTermListResponse:
    """
    The glossary terms a reader of these answers meets, each explained in one sentence.

    Every word of `q` has to fit, unlike in the search over the documents: a definition is one
    sentence, so a word it does not hold is no weaker match but none.

    Args:
        q: The words looked for

    Returns:
        The terms, those named by the query first
    """
    words = None if q is None else _checked_query(q)
    terms = doc_article_index().find_terms(text=words, audience=DocAudience.CONSUMER,
                                           in_first_sentence=True)
    return GlossaryTermListResponse(terms=[_term_row(term) for term in terms])


@router.get('/docs/terms/{term_id}', response_model=GlossaryTermRow,
            openapi_extra=describes('docs'))
def get_term(term_id: str) -> GlossaryTermRow:
    """
    One glossary term.

    Args:
        term_id: The term's id, as the list and the field catalog name it

    Returns:
        The term
    """
    term = doc_article_index().get_term(term_id, DocAudience.CONSUMER)
    if term is None:
        raise api_error(TERM_NOT_FOUND, term_id=term_id)
    return _term_row(term)


# `Response` and not the text class: the schema takes the media type of every declared answer from
# this class, and a refusal of this route is JSON like any other
@router.get('/docs/{name}', response_class=Response, openapi_extra=describes('docs'),
            responses={200: {'content': {'text/markdown': {}},
                             'description': 'The document, as markdown'}})
def get_document(name: str) -> PlainTextResponse:
    """
    One document in full, as markdown.

    Args:
        name: The document's served name, as the index names it

    Returns:
        Its markdown
    """
    text = docs_search_index(DOCS_ROOT).read_document(name)
    if text is None:
        raise api_error(DOCUMENT_NOT_FOUND, name=name)
    return PlainTextResponse(text, media_type='text/markdown; charset=utf-8')


def _checked_query(q: str) -> str:
    """
    A query without the blanks around it, refused when it is empty or too long.

    Args:
        q: The query as it was sent

    Returns:
        The query
    """
    query = q.strip()
    if not query:
        raise api_error(EMPTY_QUERY)
    if len(query) > MAX_QUERY_CHARS:
        raise api_error(QUERY_TOO_LONG, maximum=MAX_QUERY_CHARS, length=len(query))
    return query


def _term_row(term: DocArticle) -> GlossaryTermRow:
    """
    One glossary term as it is served: its first sentence, never the text below it, which points
    into the repository.

    Args:
        term: The term's article

    Returns:
        The row
    """
    header = term.header
    return GlossaryTermRow(term_id=header.id, term_names=header.get_term_names(),
                           qualifier=header.qualifier, definition=header.short_text,
                           document=header.served_document, heading=header.served_heading)
