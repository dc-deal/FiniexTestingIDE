"""
FiniexTestingIDE - Config File Errors

ConfigFileReadError: a configuration file exists and cannot be read — its JSON is broken, or the
file cannot be opened. Both a RuntimeError and a ValueError, because the loaders it replaces raised
one or the other and their callers catch what they raised.
"""

from python.framework.exceptions.finiex_error import FiniexError


class ConfigFileReadError(FiniexError, RuntimeError, ValueError):
    """A configuration file exists and cannot be read."""
