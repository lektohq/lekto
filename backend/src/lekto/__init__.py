"""Lekto: self-hosted, headless document management system.

`__version__` is looked up when it is asked for: a child process never does."""

lazy from lekto._version import __version__

__all__ = ["__version__"]
