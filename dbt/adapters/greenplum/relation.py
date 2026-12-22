from dataclasses import dataclass

from dbt.adapters.postgres.relation import PostgresRelation


@dataclass(frozen=True, eq=False, repr=False)
class GreenplumRelation(PostgresRelation):
    """Relation representation for Greenplum 6 (63-byte identifier limit, PG 9.4 semantics)."""
