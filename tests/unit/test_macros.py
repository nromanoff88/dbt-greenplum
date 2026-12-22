from pathlib import Path
from types import SimpleNamespace
from typing import Any

import jinja2
import pytest
from dbt_common.exceptions import DbtRuntimeError

from dbt.adapters.greenplum.impl import (
    build_distribution_clause,
    build_partition_clause,
    build_storage_parameters,
)

MACRO_DIR = Path(__file__).resolve().parents[2] / "dbt" / "include" / "greenplum" / "macros"


class MockExceptions:
    @staticmethod
    def raise_compiler_error(msg: str) -> None:
        raise DbtRuntimeError(msg)


class MockIndexConfig:
    def __init__(self, index_dict: dict[str, Any]) -> None:
        self.columns = index_dict["columns"]
        self.unique = index_dict.get("unique", False)
        self.type = index_dict.get("type")

    def render(self, relation: str) -> str:
        return "idx_test_hash"


class MockAdapter:
    def get_distribution_clause(self, distributed_by=None, distributed_replicated=False):
        return build_distribution_clause(distributed_by, distributed_replicated)

    def get_storage_parameters(self, **kwargs):
        return build_storage_parameters(**kwargs)

    def get_partition_clause(self, **kwargs):
        return build_partition_clause(**kwargs)

    def parse_index(self, index_dict):
        return MockIndexConfig(index_dict)

    def verify_database(self, database):
        return ""

    def dispatch(self, macro_name: str, package_name: str | None = None):
        if macro_name == "get_distribution_clause":
            return self._macros["greenplum__get_distribution_clause"]
        if macro_name == "get_storage_parameters":
            return self._macros["greenplum__get_storage_parameters"]
        if macro_name == "get_partition_clause":
            return self._macros["greenplum__get_partition_clause"]
        if macro_name == "get_column_names":
            return lambda: "id, event_date"
        raise KeyError(f"Unexpected dispatch: {macro_name}")

    def attach_macros(self, macros: dict[str, Any]) -> None:
        self._macros = macros


class _MacroReturn(BaseException):
    def __init__(self, value: Any) -> None:
        self.value = value


def _macro_return(val: Any = "") -> None:
    raise _MacroReturn(val)


def _wrap_macro(fn):
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except _MacroReturn as ret:
            return ret.value

    return wrapper


def _load_macro_module(config_dict: dict[str, Any], resource_type: str = "model"):
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(MACRO_DIR)),
        extensions=["jinja2.ext.do"],
    )

    class MockConfig:
        def get(self, key: str, default: Any = None) -> Any:
            return config_dict.get(key, default)

    adapter = MockAdapter()
    captured: dict[str, Any] = {}

    def statement(name=None, fetch_result=False, auto_begin=True):
        return None

    env.globals.update(
        {
            "config": MockConfig(),
            "adapter": adapter,
            "exceptions": MockExceptions(),
            "model": SimpleNamespace(resource_type=resource_type),
            "return": _macro_return,
            "load_result": lambda name: SimpleNamespace(table=[]),
            "get_assert_columns_equivalent": lambda sql: "",
            "get_table_columns_and_constraints": lambda: "(id int, event_date date)",
            "get_select_subquery": lambda sql: f"select id, event_date from ({sql}) _sub",
            "get_quoted_csv": lambda cols: ", ".join(cols),
            "get_incremental_delete_insert_sql": lambda arg_dict: "DELETE_INSERT_SQL",
            "get_incremental_append_sql": lambda arg_dict: "APPEND_SQL",
            "postgres__snapshot_merge_sql": lambda t, s, c: f"SNAPSHOT_MERGE({t}, {s})",
        }
    )

    # Jinja2 macros cannot use `call` without a block; replace statement calls in tests
    # by compiling individual template files for DDL rendering tests.
    templates = {}
    for rel in [
        "utils/distribution.sql",
        "utils/storage.sql",
        "utils/partitions.sql",
        "materializations/incremental_strategies.sql",
        "materializations/snapshot_merge.sql",
    ]:
        mod = env.get_template(rel).module
        for name in dir(mod):
            if name.startswith("greenplum"):
                captured[name] = _wrap_macro(getattr(mod, name))
        templates[rel] = mod

    adapter.attach_macros(captured)
    env.globals.update(captured)

    # Load adapters.sql without executing statement macros (we test those via source inspection)
    adapters_source = (MACRO_DIR / "adapters.sql").read_text(encoding="utf-8")
    adapters_mod = env.from_string(adapters_source).module
    for name in dir(adapters_mod):
        if name.startswith("greenplum"):
            captured[name] = _wrap_macro(getattr(adapters_mod, name))
    env.globals.update(captured)
    return captured


def test_create_table_as_default_ao_randomly():
    macros = _load_macro_module({})
    sql = macros["greenplum__create_table_as"](False, '"analytics"."fct_sales"', "select 1 as id")
    assert 'create table "analytics"."fct_sales"' in sql
    assert "with (appendoptimized=true, orientation=row, blocksize=32768" in sql
    assert "compresstype=ZLIB, compresslevel=1)" in sql
    assert "DISTRIBUTED RANDOMLY;" in sql
    assert "analyze" not in sql.lower()


def test_create_table_as_custom_ao_column_zstd_and_analyze():
    macros = _load_macro_module(
        {
            "distributed_by": "customer_id, order_date",
            "appendoptimized": True,
            "orientation": "column",
            "compresstype": "zstd",
            "compresslevel": 3,
            "blocksize": 65536,
            "analyze_after_load": True,
        }
    )
    sql = macros["greenplum__create_table_as"](False, '"dwh"."orders"', "select * from src")
    assert "orientation=column" in sql
    assert "compresstype=ZSTD, compresslevel=3" in sql
    assert "blocksize=65536" in sql
    assert "DISTRIBUTED BY (customer_id, order_date);" in sql
    assert 'analyze "dwh"."orders";' in sql


def test_create_table_as_temporary_defaults_to_heap():
    macros = _load_macro_module({"distributed_by": "id"})
    sql = macros["greenplum__create_table_as"](True, '"tmp_orders"', "select 1 as id")
    assert 'create temporary table "tmp_orders"' in sql
    assert "with (appendoptimized=false)" in sql
    assert "DISTRIBUTED BY (id);" in sql
    assert "analyze" not in sql.lower()


def test_create_table_as_snapshot_defaults_to_heap():
    macros = _load_macro_module({"distributed_by": "dbt_scd_id"}, resource_type="snapshot")
    sql = macros["greenplum__create_table_as"](False, '"snapshots"."orders"', "select 1")
    assert "with (appendoptimized=false)" in sql
    assert "DISTRIBUTED BY (dbt_scd_id);" in sql


def test_create_table_as_partitioned_with_fields_string():
    macros = _load_macro_module(
        {
            "distributed_by": "id",
            "fields_string": "id int4, event_date date",
            "raw_partition": (
                "PARTITION BY RANGE (event_date) ("
                "START ('2025-01-01'::date) INCLUSIVE "
                "END ('2026-01-01'::date) EXCLUSIVE "
                "EVERY (INTERVAL '1 month'), "
                "DEFAULT PARTITION other);"
            ),
        }
    )
    sql = macros["greenplum__create_table_as"](
        False, '"dwh"."events"', "select id, event_date from raw"
    )
    assert 'create table "dwh"."events" (' in sql
    assert "id int4, event_date date" in sql
    assert "PARTITION BY RANGE (event_date)" in sql
    assert 'insert into "dwh"."events"' in sql
    assert "select id, event_date from raw" in sql


def test_create_table_as_partition_without_fields_string_errors():
    macros = _load_macro_module(
        {
            "raw_partition": "PARTITION BY RANGE (dt) (DEFAULT PARTITION extra)",
        }
    )
    with pytest.raises(DbtRuntimeError, match="fields_string"):
        macros["greenplum__create_table_as"](False, '"dwh"."events"', "select 1")


def test_create_table_as_unlogged_errors_on_gp6():
    macros = _load_macro_module({"unlogged": True})
    with pytest.raises(DbtRuntimeError, match="UNLOGGED"):
        macros["greenplum__create_table_as"](False, '"dwh"."t"', "select 1")


def test_create_index_sql_omits_if_not_exists():
    macros = _load_macro_module({})
    sql = macros["greenplum__get_create_index_sql"](
        '"dwh"."orders"', {"columns": ["customer_id"], "unique": True, "type": "btree"}
    )
    assert "create unique index" in sql
    assert "if not exists" not in sql.lower()
    assert 'on "dwh"."orders" using btree' in sql
    assert "(customer_id)" in sql


def test_incremental_strategies_avoid_merge():
    macros = _load_macro_module({})
    assert macros["greenplum__get_incremental_default_sql"]({"unique_key": "id"}) == (
        "DELETE_INSERT_SQL"
    )
    assert macros["greenplum__get_incremental_default_sql"]({"unique_key": None}) == "APPEND_SQL"
    assert macros["greenplum__get_incremental_microbatch_sql"]({"unique_key": "id"}) == (
        "DELETE_INSERT_SQL"
    )
    assert macros["greenplum__get_incremental_microbatch_sql"]({"unique_key": None}) == "APPEND_SQL"

    with pytest.raises(DbtRuntimeError, match="does not support the 'merge'"):
        macros["greenplum__get_incremental_merge_sql"]({"unique_key": "id"})


def test_delete_insert_uses_using_join():
    macros = _load_macro_module({})
    cols = [
        SimpleNamespace(name="tenant_id"),
        SimpleNamespace(name="id"),
        SimpleNamespace(name="v"),
    ]
    sql = macros["greenplum__get_delete_insert_merge_sql"](
        '"dwh"."fct"',
        '"tmp_fct"',
        ["tenant_id", "id"],
        cols,
        ["DBT_INTERNAL_DEST.dt >= '2025-01-01'"],
    )
    assert 'delete from "dwh"."fct" as DBT_INTERNAL_DEST' in sql
    assert 'using "tmp_fct" as DBT_INTERNAL_SOURCE' in sql
    assert "DBT_INTERNAL_DEST.tenant_id = DBT_INTERNAL_SOURCE.tenant_id" in sql
    assert "DBT_INTERNAL_DEST.id = DBT_INTERNAL_SOURCE.id" in sql
    assert "and DBT_INTERNAL_DEST.dt >= '2025-01-01'" in sql
    assert "in (" not in sql.lower()
    assert 'insert into "dwh"."fct" (tenant_id, id, v)' in sql


def test_catalog_and_list_relations_pg94_compatible():
    catalog_sql = (MACRO_DIR / "catalog.sql").read_text(encoding="utf-8").lower()
    adapters_sql = (MACRO_DIR / "adapters.sql").read_text(encoding="utf-8").lower()

    for content in (catalog_sql, adapters_sql):
        assert "pg_catalog.pg_partition_rule" in content
        assert "relispartition" not in content
        assert "'p', 'm'" not in content
        assert "create or replace table" not in content or "does not support" in content
        assert "create index if not exists" not in content or "does not support" in content
