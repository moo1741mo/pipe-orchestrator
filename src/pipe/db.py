"""Postgres access. Thin helpers over psycopg 3, no ORM."""
from __future__ import annotations

import os
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types import TypeInfo
from psycopg.types.string import TextLoader

DEFAULT_DSN_ENV = "PIPE_DSN"

# psycopg takes positional parameters as a sequence and named ones as a mapping, and
# this codebase uses both, so the helper signature says so.
Params = Sequence[Any] | Mapping[str, Any] | None


def configure(conn: psycopg.Connection[Any]) -> psycopg.Connection[Any]:
    """Load uuid columns as strings.

    Ids in this codebase are strings everywhere (stable_id returns a string); reading
    them back as ``uuid.UUID`` objects would make id comparisons and idempotency keys
    depend on the adapter. One registration per connection keeps the types uniform.
    """
    info = TypeInfo.fetch(conn, "uuid")
    if info is not None:
        conn.adapters.register_loader(info.oid, TextLoader)
    return conn


class Database:
    """A connection factory. Each call opens a connection and closes it on exit."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    @classmethod
    def from_env(cls) -> Database:
        dsn = os.environ.get(DEFAULT_DSN_ENV)
        if not dsn:
            raise RuntimeError(f"{DEFAULT_DSN_ENV} is not set; pass --dsn or export it")
        return cls(dsn)

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection[Any]]:
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            yield configure(conn)

    @contextmanager
    def autocommit(self) -> Iterator[psycopg.Connection[Any]]:
        """A connection where each statement commits.

        Stage runs use this: a run lasts minutes and a crash must leave the work it
        already did, so the resume continues instead of starting over.
        """
        with psycopg.connect(self.dsn, row_factory=dict_row, autocommit=True) as conn:
            yield configure(conn)

    @contextmanager
    def transaction(self) -> Iterator[psycopg.Connection[Any]]:
        """A single transaction: commits on success, rolls back on any exception."""
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            configure(conn)
            with conn.transaction():
                yield conn


def q(conn: psycopg.Connection[Any], sql: str, params: Params = None) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return [dict(row) for row in cur.fetchall()]


def q1(conn: psycopg.Connection[Any], sql: str, params: Params = None) -> dict[str, Any] | None:
    rows = q(conn, sql, params)
    return rows[0] if rows else None


def scalar(conn: psycopg.Connection[Any], sql: str, params: Params = None) -> Any:
    row = q1(conn, sql, params)
    if row is None:
        return None
    return next(iter(row.values()))


def x(conn: psycopg.Connection[Any], sql: str, params: Params = None) -> None:
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
