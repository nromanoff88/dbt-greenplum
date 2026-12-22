from dbt.adapters.base import AdapterPlugin

from dbt.adapters.greenplum.column import GreenplumColumn
from dbt.adapters.greenplum.connections import (
    GreenplumConnectionManager,
    GreenplumCredentials,
)
from dbt.adapters.greenplum.impl import GreenplumAdapter, GreenplumConfig
from dbt.adapters.greenplum.relation import GreenplumRelation
from dbt.include import greenplum

Plugin = AdapterPlugin(
    adapter=GreenplumAdapter,  # type: ignore[arg-type]
    credentials=GreenplumCredentials,
    include_path=greenplum.PACKAGE_PATH,
    dependencies=["postgres"],
)

__all__ = [
    "GreenplumAdapter",
    "GreenplumColumn",
    "GreenplumConfig",
    "GreenplumConnectionManager",
    "GreenplumCredentials",
    "GreenplumRelation",
    "Plugin",
]
