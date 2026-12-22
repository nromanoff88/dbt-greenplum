from dataclasses import dataclass

from dbt.adapters.events.logging import AdapterLogger
from dbt.adapters.postgres.connections import (
    PostgresConnectionManager,
    PostgresCredentials,
)

logger = AdapterLogger("Greenplum")


@dataclass
class GreenplumCredentials(PostgresCredentials):
    """Connection credentials for Greenplum 6 (PostgreSQL 9.4)."""

    @property
    def type(self) -> str:
        return "greenplum"


class GreenplumConnectionManager(PostgresConnectionManager):
    """Connection manager for Greenplum 6, inheriting psycopg2 handling from dbt-postgres."""

    TYPE = "greenplum"
