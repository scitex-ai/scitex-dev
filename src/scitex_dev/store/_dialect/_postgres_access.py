#!/usr/bin/env python3
"""What the connected PostgreSQL role may do with a store's tables.

Reads of the catalogue ``pg_class``, which shows every table to every role.
``information_schema``, which the column probes read, does not: there a table
without any privilege for the role looks as if it did not exist.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

__all__ = ["TableAccess"]


class TableAccess:
    """Mixin: ownership and visibility of tables in ``current_schema()``."""

    def unalterable_tables(
        self, connection: Any, tables: Sequence[str]
    ) -> list[tuple[str, str]]:
        """Existing tables in ``current_schema()`` whose owner this role is not.

        ``ALTER TABLE`` and ``CREATE INDEX`` require the privileges OF the
        owner: being the owner, a member that inherits it, or a superuser --
        exactly what ``pg_has_role(current_user, owner, 'USAGE')`` answers.
        SELECT/INSERT/UPDATE grants never confer it.
        """
        return self._tables_and_owners(
            connection, tables, "NOT pg_has_role(current_user, c.relowner, 'USAGE')"
        )

    def hidden_tables(
        self, connection: Any, tables: Sequence[str]
    ) -> list[tuple[str, str]]:
        """Existing tables that the column probes do not show to this role.

        The condition is the same view the probes read, so the two answers
        cannot differ: a table is present, hidden or absent, never two of them.
        """
        return self._tables_and_owners(
            connection,
            tables,
            "NOT EXISTS (SELECT 1 FROM information_schema.columns i "
            "WHERE i.table_schema = n.nspname AND i.table_name = c.relname)",
        )

    @staticmethod
    def _tables_and_owners(
        connection: Any, tables: Sequence[str], condition: str
    ) -> list[tuple[str, str]]:
        if not tables:
            return []
        found = connection.execute(
            "SELECT c.relname AS table_name, pg_get_userbyid(c.relowner) AS owner "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p') "
            f"AND c.relname = ANY(%s) AND {condition} ORDER BY c.relname",
            (list(tables),),
        ).fetchall()
        return [(str(row["table_name"]), str(row["owner"])) for row in found]

    def current_role(self, connection: Any) -> str:
        """The role the connection acts as, for error messages only."""
        row = connection.execute("SELECT current_user AS role").fetchone()
        return str(row["role"])


# EOF
