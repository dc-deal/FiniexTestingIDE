"""
FiniexTestingIDE - Documentation Article Errors

DocArticleError: a documentation article cannot be read, or the articles cannot be built into the
documents they are the source of. The message names the file and what to change in it.
"""

from python.framework.exceptions.finiex_error import FiniexError


class DocArticleError(FiniexError, ValueError):
    """A documentation article is malformed, or the set of articles does not build."""
