"""Checks for SQL identifiers that must be interpolated into DDL.

Role and table names cannot be bound parameters in CREATE ROLE, GRANT, or
ALTER TABLE. Callers interpolate only names that pass require_ident.
"""

import re

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


def require_ident(name: str) -> str:
    if not isinstance(name, str) or _IDENT.fullmatch(name) is None:
        raise ValueError(
            "expected a SQL identifier: a letter or underscore, then letters, digits, "
            "or underscores, at most 63 characters"
        )
    return name
