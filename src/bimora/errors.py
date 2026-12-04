"""Exception hierarchy. Every error raised on purpose by the toolkit derives from :class:`BimoraError`."""

from __future__ import annotations


class BimoraError(Exception):
    """Base class for toolkit errors."""


class InputError(BimoraError):
    """The input path or file is not usable (missing, a directory, wrong type, too large)."""


class UnsupportedFormatError(InputError):
    """The file is not a supported format (for example ifcXML, a ZIP without exactly one model, or a non-IFC file)."""


class UnsupportedSchemaError(InputError):
    """The IFC schema has not been verified with this release."""


class FileTooLargeError(InputError):
    """The file exceeds the configured size limit."""


class ParseError(InputError):
    """The file looks like IFC but could not be parsed."""


class ConfigError(BimoraError):
    """A configuration file (validation rules, field mapping) is invalid."""
