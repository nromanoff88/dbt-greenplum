from dbt.adapters.postgres.column import PostgresColumn


class GreenplumColumn(PostgresColumn):
    """Column representation for Greenplum 6 (PostgreSQL 9.4)."""
