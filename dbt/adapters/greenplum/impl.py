from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from dbt.adapters.base import ConstraintSupport, available
from dbt.adapters.postgres.impl import PostgresAdapter, PostgresConfig
from dbt_common.contracts.constraints import ConstraintType
from dbt_common.exceptions import DbtRuntimeError

from dbt.adapters.greenplum.column import GreenplumColumn
from dbt.adapters.greenplum.connections import GreenplumConnectionManager
from dbt.adapters.greenplum.relation import GreenplumRelation

VALID_ORIENTATIONS = ("row", "column")
VALID_COMPRESS_TYPES = ("zlib", "zstd", "rle_type", "quicklz", "none")
COMPRESS_LEVEL_LIMITS: dict[str, tuple[int, int]] = {
    "zlib": (1, 9),
    "zstd": (1, 19),
    "rle_type": (1, 4),
    "quicklz": (1, 1),
}
BLOCKSIZE_MIN = 8192
BLOCKSIZE_MAX = 2097152
BLOCKSIZE_STEP = 8192

DEFAULT_ORIENTATION = "row"
DEFAULT_COMPRESS_TYPE = "ZLIB"
DEFAULT_COMPRESS_LEVEL = 1
DEFAULT_BLOCKSIZE = 32768
DEFAULT_PARTITION_NAME = "other"


def build_distribution_clause(
    distributed_by: str | Sequence[str] | None = None,
    distributed_replicated: bool | None = False,
) -> str:
    """Build a Greenplum 6 DISTRIBUTED clause from model configuration."""
    if distributed_replicated and distributed_by:
        raise DbtRuntimeError(
            "Invalid Greenplum config: 'distributed_replicated=true' and "
            "'distributed_by' are mutually exclusive."
        )

    if distributed_replicated:
        return "DISTRIBUTED REPLICATED"

    if distributed_by is None:
        return "DISTRIBUTED RANDOMLY"

    if isinstance(distributed_by, str):
        cleaned = distributed_by.strip()
        if not cleaned or cleaned.lower() == "randomly":
            return "DISTRIBUTED RANDOMLY"
        if cleaned.lower() == "replicated":
            return "DISTRIBUTED REPLICATED"
        columns = [col.strip() for col in cleaned.split(",") if col.strip()]
    else:
        columns = [str(col).strip() for col in distributed_by if str(col).strip()]

    if not columns:
        return "DISTRIBUTED RANDOMLY"

    return f"DISTRIBUTED BY ({', '.join(columns)})"


def _format_storage_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return str(value)


def build_storage_parameters(
    appendoptimized: bool | None = True,
    orientation: str | None = None,
    compresstype: str | None = None,
    compresslevel: int | None = None,
    blocksize: int | None = None,
    storage_parameters: dict[str, Any] | None = None,
    is_temporary: bool = False,
) -> str:
    """Validate and render Greenplum 6 WITH (...) storage parameters."""
    params: dict[str, Any] = {}

    if appendoptimized is None:
        use_ao = not is_temporary
    else:
        use_ao = bool(appendoptimized)

    if not use_ao:
        if orientation is not None and orientation.lower() == "column":
            raise DbtRuntimeError(
                "Invalid Greenplum config: orientation='column' requires appendoptimized=true."
            )
        if compresstype is not None or compresslevel is not None or blocksize is not None:
            raise DbtRuntimeError(
                "Invalid Greenplum config: compresstype, compresslevel, and blocksize "
                "require appendoptimized=true."
            )
        if storage_parameters:
            params.update(storage_parameters)
        else:
            params["appendoptimized"] = False
        if "appendoptimized" not in params and "appendonly" not in params:
            params["appendoptimized"] = False
    else:
        resolved_orientation = (
            orientation.strip().lower() if orientation is not None else DEFAULT_ORIENTATION
        )
        if resolved_orientation not in VALID_ORIENTATIONS:
            raise DbtRuntimeError(
                f"Invalid Greenplum config: orientation={orientation!r}. "
                f"Expected one of {VALID_ORIENTATIONS}."
            )

        resolved_compresstype: str | None
        if compresstype is None:
            resolved_compresstype = DEFAULT_COMPRESS_TYPE if not is_temporary else None
        else:
            ct = compresstype.strip().lower()
            if ct not in VALID_COMPRESS_TYPES:
                raise DbtRuntimeError(
                    f"Invalid Greenplum config: compresstype={compresstype!r}. "
                    f"Expected one of {VALID_COMPRESS_TYPES}."
                )
            resolved_compresstype = None if ct == "none" else ct.upper()

        if resolved_compresstype == "RLE_TYPE" and resolved_orientation != "column":
            raise DbtRuntimeError(
                "Invalid Greenplum config: compresstype='RLE_TYPE' requires orientation='column'."
            )

        resolved_compresslevel: int | None = None
        if resolved_compresstype is not None:
            resolved_compresslevel = (
                compresslevel if compresslevel is not None else DEFAULT_COMPRESS_LEVEL
            )
            min_lvl, max_lvl = COMPRESS_LEVEL_LIMITS[resolved_compresstype.lower()]
            if not (min_lvl <= int(resolved_compresslevel) <= max_lvl):
                raise DbtRuntimeError(
                    f"Invalid Greenplum config: compresslevel={resolved_compresslevel!r} "
                    f"is out of range [{min_lvl}, {max_lvl}] for "
                    f"compresstype={resolved_compresstype!r}."
                )
            resolved_compresslevel = int(resolved_compresslevel)
        elif compresslevel is not None:
            raise DbtRuntimeError(
                "Invalid Greenplum config: compresslevel cannot be set when compresstype is none."
            )

        resolved_blocksize: int | None = None
        if blocksize is not None:
            resolved_blocksize = int(blocksize)
        elif not is_temporary:
            resolved_blocksize = DEFAULT_BLOCKSIZE

        if resolved_blocksize is not None:
            if (
                resolved_blocksize < BLOCKSIZE_MIN
                or resolved_blocksize > BLOCKSIZE_MAX
                or resolved_blocksize % BLOCKSIZE_STEP != 0
            ):
                raise DbtRuntimeError(
                    f"Invalid Greenplum config: blocksize={resolved_blocksize} must be a "
                    f"multiple of {BLOCKSIZE_STEP} between {BLOCKSIZE_MIN} and {BLOCKSIZE_MAX}."
                )

        params["appendoptimized"] = True
        params["orientation"] = resolved_orientation
        if resolved_blocksize is not None:
            params["blocksize"] = resolved_blocksize
        if resolved_compresstype is not None:
            params["compresstype"] = resolved_compresstype
            params["compresslevel"] = resolved_compresslevel

        if storage_parameters:
            params.update(storage_parameters)

    return ", ".join(f"{k}={_format_storage_value(v)}" for k, v in params.items())


def build_partition_clause(
    raw_partition: str | None = None,
    partition_type: str | None = None,
    partition_column: str | None = None,
    partition_spec: str | None = None,
    partition_start: str | None = None,
    partition_end: str | None = None,
    partition_every: str | None = None,
    partition_values: Sequence[str] | None = None,
    default_partition_name: str | None = None,
) -> str:
    """Build a Greenplum 6 PARTITION BY clause from raw or structured config."""
    if raw_partition is not None and raw_partition.strip():
        return raw_partition.strip().rstrip(";")

    if not partition_type and not partition_column:
        return ""

    if not partition_type or not partition_column:
        raise DbtRuntimeError(
            "Invalid Greenplum partition config: both 'partition_type' and "
            "'partition_column' are required."
        )

    ptype = partition_type.strip().upper()
    if ptype not in ("RANGE", "LIST"):
        raise DbtRuntimeError(
            f"Invalid Greenplum partition config: partition_type={partition_type!r}. "
            "Expected 'RANGE' or 'LIST'."
        )

    default_name = (
        default_partition_name.strip()
        if default_partition_name and default_partition_name.strip()
        else DEFAULT_PARTITION_NAME
    )

    if partition_spec is not None and partition_spec.strip():
        spec = partition_spec.strip().rstrip(";")
        if spec.startswith("("):
            return f"PARTITION BY {ptype} ({partition_column.strip()})\n{spec}"
        return f"PARTITION BY {ptype} ({partition_column.strip()})\n(\n    {spec}\n)"

    parts: list[str] = []
    if ptype == "RANGE":
        range_parts: list[str] = []
        if partition_start is not None:
            range_parts.append(f"START ({partition_start}) INCLUSIVE")
        if partition_end is not None:
            range_parts.append(f"END ({partition_end}) EXCLUSIVE")
        if partition_every is not None:
            range_parts.append(f"EVERY ({partition_every})")
        if range_parts:
            parts.append(" ".join(range_parts))
    else:
        if partition_values:
            for idx, val in enumerate(partition_values, start=1):
                parts.append(f"PARTITION p{idx} VALUES ({val})")

    parts.append(f"DEFAULT PARTITION {default_name}")
    body = ",\n    ".join(parts)
    return f"PARTITION BY {ptype} ({partition_column.strip()})\n(\n    {body}\n)"


@dataclass
class GreenplumConfig(PostgresConfig):
    """Greenplum 6 model configuration options (compatible with markporoshin/dbt-greenplum)."""

    distributed_by: str | list[str] | None = None
    distributed_replicated: bool | None = None
    appendoptimized: bool | None = None
    orientation: str | None = None
    compresstype: str | None = None
    compresslevel: int | None = None
    blocksize: int | None = None
    fields_string: str | None = None
    raw_partition: str | None = None
    partition_type: str | None = None
    partition_column: str | None = None
    partition_spec: str | None = None
    partition_start: str | None = None
    partition_end: str | None = None
    partition_every: str | None = None
    partition_values: list[str] | None = None
    default_partition_name: str | None = None
    storage_parameters: dict[str, Any] | None = None
    analyze_after_load: bool | None = None


class GreenplumAdapter(PostgresAdapter):
    """dbt adapter for Greenplum 6 (PostgreSQL 9.4), inheriting from PostgresAdapter."""

    Relation = GreenplumRelation
    ConnectionManager = GreenplumConnectionManager
    Column = GreenplumColumn

    AdapterSpecificConfigs = GreenplumConfig

    CONSTRAINT_SUPPORT = {
        ConstraintType.check: ConstraintSupport.ENFORCED,
        ConstraintType.not_null: ConstraintSupport.ENFORCED,
        # In Greenplum 6, UNIQUE/PRIMARY KEY are disallowed on AO tables and must
        # include the distribution key on heap tables; FOREIGN KEY is not enforced.
        ConstraintType.unique: ConstraintSupport.NOT_ENFORCED,
        ConstraintType.primary_key: ConstraintSupport.NOT_ENFORCED,
        ConstraintType.foreign_key: ConstraintSupport.NOT_ENFORCED,
    }

    def valid_incremental_strategies(self) -> list[str]:
        """Greenplum 6 supports append, delete+insert, and microbatch (no native MERGE)."""
        return ["append", "delete+insert", "microbatch"]

    @available.parse_none
    def get_distribution_clause(
        self,
        distributed_by: str | Sequence[str] | None = None,
        distributed_replicated: bool | None = False,
    ) -> str:
        return build_distribution_clause(
            distributed_by=distributed_by,
            distributed_replicated=distributed_replicated,
        )

    @available.parse_none
    def get_storage_parameters(
        self,
        appendoptimized: bool | None = True,
        orientation: str | None = None,
        compresstype: str | None = None,
        compresslevel: int | None = None,
        blocksize: int | None = None,
        storage_parameters: dict[str, Any] | None = None,
        is_temporary: bool = False,
    ) -> str:
        return build_storage_parameters(
            appendoptimized=appendoptimized,
            orientation=orientation,
            compresstype=compresstype,
            compresslevel=compresslevel,
            blocksize=blocksize,
            storage_parameters=storage_parameters,
            is_temporary=is_temporary,
        )

    @available.parse_none
    def get_partition_clause(
        self,
        raw_partition: str | None = None,
        partition_type: str | None = None,
        partition_column: str | None = None,
        partition_spec: str | None = None,
        partition_start: str | None = None,
        partition_end: str | None = None,
        partition_every: str | None = None,
        partition_values: Sequence[str] | None = None,
        default_partition_name: str | None = None,
    ) -> str:
        return build_partition_clause(
            raw_partition=raw_partition,
            partition_type=partition_type,
            partition_column=partition_column,
            partition_spec=partition_spec,
            partition_start=partition_start,
            partition_end=partition_end,
            partition_every=partition_every,
            partition_values=partition_values,
            default_partition_name=default_partition_name,
        )
