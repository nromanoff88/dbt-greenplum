import pytest
from dbt.adapters.base import ConstraintSupport
from dbt_common.contracts.constraints import ConstraintType
from dbt_common.exceptions import DbtRuntimeError

from dbt.adapters.greenplum import (
    GreenplumAdapter,
    GreenplumColumn,
    GreenplumConfig,
    GreenplumConnectionManager,
    GreenplumCredentials,
    GreenplumRelation,
    Plugin,
)
from dbt.adapters.greenplum.impl import (
    build_distribution_clause,
    build_partition_clause,
    build_storage_parameters,
)


def test_plugin_registration():
    assert Plugin.adapter.type() == "greenplum"
    assert Plugin.project_name == "dbt_greenplum"
    assert Plugin.dependencies == ["postgres"]
    assert Plugin.adapter is GreenplumAdapter
    assert Plugin.credentials is GreenplumCredentials
    assert Plugin.include_path is not None


def test_credentials_type_and_aliases():
    creds = GreenplumCredentials(
        host="gp-master.local",
        port=5432,
        user="gpadmin",
        password="secret",
        database="dwh",
        schema="analytics",
    )
    assert creds.type == "greenplum"
    assert creds.unique_field == "gp-master.local"
    assert creds.database == "dwh"
    assert creds.schema == "analytics"
    assert GreenplumConnectionManager.TYPE == "greenplum"


def test_relation_and_column_classes():
    rel = GreenplumRelation.create(
        database="dwh", schema="analytics", identifier="fct_orders", type="table"
    )
    assert rel.relation_max_name_length() == 63

    with pytest.raises(DbtRuntimeError, match="longer than 63 characters"):
        GreenplumRelation.create(
            database="dwh", schema="analytics", identifier="a" * 64, type="table"
        )

    col = GreenplumColumn(column="payload", dtype="text")
    assert col.data_type == "text"
    varchar_col = GreenplumColumn(column="name", dtype="character varying")
    assert varchar_col.data_type == "character varying"


def test_adapter_constraints_and_strategies():
    assert GreenplumAdapter.CONSTRAINT_SUPPORT[ConstraintType.check] == ConstraintSupport.ENFORCED
    assert (
        GreenplumAdapter.CONSTRAINT_SUPPORT[ConstraintType.not_null] == ConstraintSupport.ENFORCED
    )
    assert (
        GreenplumAdapter.CONSTRAINT_SUPPORT[ConstraintType.unique]
        == ConstraintSupport.NOT_ENFORCED
    )
    assert (
        GreenplumAdapter.CONSTRAINT_SUPPORT[ConstraintType.primary_key]
        == ConstraintSupport.NOT_ENFORCED
    )
    assert (
        GreenplumAdapter.CONSTRAINT_SUPPORT[ConstraintType.foreign_key]
        == ConstraintSupport.NOT_ENFORCED
    )

    strategies = GreenplumAdapter.valid_incremental_strategies(None)  # type: ignore[arg-type]
    assert strategies == ["append", "delete+insert", "microbatch"]
    assert "merge" not in strategies


def test_greenplum_config_defaults():
    cfg = GreenplumConfig()
    assert cfg.distributed_by is None
    assert cfg.distributed_replicated is None
    assert cfg.appendoptimized is None
    assert cfg.orientation is None
    assert cfg.compresstype is None
    assert cfg.compresslevel is None
    assert cfg.blocksize is None
    assert cfg.fields_string is None
    assert cfg.raw_partition is None
    assert cfg.analyze_after_load is None


class TestDistributionClause:
    def test_default_randomly(self):
        assert build_distribution_clause() == "DISTRIBUTED RANDOMLY"
        assert build_distribution_clause("") == "DISTRIBUTED RANDOMLY"
        assert build_distribution_clause("RANDOMLY") == "DISTRIBUTED RANDOMLY"

    def test_replicated(self):
        assert build_distribution_clause(distributed_replicated=True) == "DISTRIBUTED REPLICATED"
        assert build_distribution_clause("replicated") == "DISTRIBUTED REPLICATED"

    def test_single_and_multiple_columns(self):
        assert build_distribution_clause("customer_id") == "DISTRIBUTED BY (customer_id)"
        assert (
            build_distribution_clause("tenant_id, order_id")
            == "DISTRIBUTED BY (tenant_id, order_id)"
        )
        assert (
            build_distribution_clause(["tenant_id", "order_id"])
            == "DISTRIBUTED BY (tenant_id, order_id)"
        )

    def test_mutually_exclusive_error(self):
        with pytest.raises(DbtRuntimeError, match="mutually exclusive"):
            build_distribution_clause(distributed_by="id", distributed_replicated=True)


class TestStorageParameters:
    def test_default_ao_table(self):
        result = build_storage_parameters()
        assert result == (
            "appendoptimized=true, orientation=row, blocksize=32768, "
            "compresstype=ZLIB, compresslevel=1"
        )

    def test_heap_table(self):
        assert build_storage_parameters(appendoptimized=False) == "appendoptimized=false"

    def test_heap_with_custom_storage_parameters(self):
        result = build_storage_parameters(
            appendoptimized=False,
            storage_parameters={"fillfactor": 80},
        )
        assert result == "fillfactor=80, appendoptimized=false"

    def test_column_zstd_custom_blocksize(self):
        result = build_storage_parameters(
            appendoptimized=True,
            orientation="column",
            compresstype="zstd",
            compresslevel=5,
            blocksize=65536,
        )
        assert result == (
            "appendoptimized=true, orientation=column, blocksize=65536, "
            "compresstype=ZSTD, compresslevel=5"
        )

    def test_rle_type_column_only(self):
        result = build_storage_parameters(
            appendoptimized=True,
            orientation="column",
            compresstype="rle_type",
            compresslevel=2,
        )
        assert "compresstype=RLE_TYPE, compresslevel=2" in result

        with pytest.raises(DbtRuntimeError, match="requires orientation='column'"):
            build_storage_parameters(
                appendoptimized=True,
                orientation="row",
                compresstype="rle_type",
            )

    def test_compresstype_none(self):
        result = build_storage_parameters(appendoptimized=True, compresstype="none")
        assert result == "appendoptimized=true, orientation=row, blocksize=32768"

    def test_temporary_table_defaults_to_heap(self):
        assert build_storage_parameters(appendoptimized=None, is_temporary=True) == (
            "appendoptimized=false"
        )

    def test_invalid_combinations(self):
        with pytest.raises(DbtRuntimeError, match="orientation='column' requires"):
            build_storage_parameters(appendoptimized=False, orientation="column")

        with pytest.raises(DbtRuntimeError, match="require appendoptimized=true"):
            build_storage_parameters(appendoptimized=False, compresstype="zlib")

        with pytest.raises(DbtRuntimeError, match="out of range"):
            build_storage_parameters(appendoptimized=True, compresstype="zlib", compresslevel=10)

        with pytest.raises(DbtRuntimeError, match="out of range"):
            build_storage_parameters(appendoptimized=True, compresstype="zstd", compresslevel=20)

        with pytest.raises(DbtRuntimeError, match="multiple of 8192"):
            build_storage_parameters(appendoptimized=True, blocksize=10000)

        with pytest.raises(DbtRuntimeError, match="compresslevel cannot be set"):
            build_storage_parameters(appendoptimized=True, compresstype="none", compresslevel=1)


class TestPartitionClause:
    def test_empty(self):
        assert build_partition_clause() == ""

    def test_raw_partition_strips_semicolon(self):
        raw = (
            "PARTITION BY RANGE (dt) "
            "(START ('2025-01-01') INCLUSIVE END ('2026-01-01') EXCLUSIVE "
            "EVERY (INTERVAL '1 month'));"
        )
        assert build_partition_clause(raw_partition=raw).endswith(")")
        assert not build_partition_clause(raw_partition=raw).endswith(";")

    def test_structured_range_partition(self):
        sql = build_partition_clause(
            partition_type="range",
            partition_column="event_date",
            partition_start="'2025-01-01'::date",
            partition_end="'2026-01-01'::date",
            partition_every="INTERVAL '1 month'",
            default_partition_name="other_dates",
        )
        assert "PARTITION BY RANGE (event_date)" in sql
        assert "START ('2025-01-01'::date) INCLUSIVE" in sql
        assert "END ('2026-01-01'::date) EXCLUSIVE" in sql
        assert "EVERY (INTERVAL '1 month')" in sql
        assert "DEFAULT PARTITION other_dates" in sql

    def test_structured_list_partition(self):
        sql = build_partition_clause(
            partition_type="list",
            partition_column="region",
            partition_values=["'ru'", "'eu'"],
        )
        assert "PARTITION BY LIST (region)" in sql
        assert "PARTITION p1 VALUES ('ru')" in sql
        assert "PARTITION p2 VALUES ('eu')" in sql
        assert "DEFAULT PARTITION other" in sql

    def test_partition_spec_override(self):
        sql = build_partition_clause(
            partition_type="range",
            partition_column="dt",
            partition_spec="START ('2025-01-01') END ('2025-02-01'), DEFAULT PARTITION extra",
        )
        assert "PARTITION BY RANGE (dt)" in sql
        assert "DEFAULT PARTITION extra" in sql

    def test_invalid_partition_config(self):
        with pytest.raises(DbtRuntimeError, match="both 'partition_type' and 'partition_column'"):
            build_partition_clause(partition_type="range")

        with pytest.raises(DbtRuntimeError, match="Expected 'RANGE' or 'LIST'"):
            build_partition_clause(partition_type="hash", partition_column="id")
