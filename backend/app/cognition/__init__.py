"""Framework-neutral cognition layer."""

from contextvars import ContextVar

# Set only for an explicitly opted-in, isolated town host.
town_ai = ContextVar("town_ai", default=None)
