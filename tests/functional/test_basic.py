from dbt.tests.adapter.basic.test_base import BaseSimpleMaterializations
from dbt.tests.adapter.basic.test_empty import BaseEmpty
from dbt.tests.adapter.basic.test_ephemeral import BaseEphemeral
from dbt.tests.adapter.basic.test_generic_tests import BaseGenericTests
from dbt.tests.adapter.basic.test_incremental import BaseIncremental
from dbt.tests.adapter.basic.test_singular_tests import BaseSingularTests
from dbt.tests.adapter.basic.test_snapshot_check_cols import BaseSnapshotCheckCols
from dbt.tests.adapter.basic.test_snapshot_timestamp import BaseSnapshotTimestamp
from dbt.tests.adapter.basic.test_table_materialization import BaseTableMaterialization
from dbt.tests.adapter.basic.test_validate_connection import BaseValidateConnection


class TestSimpleMaterializationsGreenplum(BaseSimpleMaterializations):
    pass


class TestSingularTestsGreenplum(BaseSingularTests):
    pass


class TestEmptyGreenplum(BaseEmpty):
    pass


class TestEphemeralGreenplum(BaseEphemeral):
    pass


class TestIncrementalGreenplum(BaseIncremental):
    pass


class TestGenericTestsGreenplum(BaseGenericTests):
    pass


class TestSnapshotCheckColsGreenplum(BaseSnapshotCheckCols):
    pass


class TestSnapshotTimestampGreenplum(BaseSnapshotTimestamp):
    pass


class TestTableMaterializationGreenplum(BaseTableMaterialization):
    pass


class TestValidateConnectionGreenplum(BaseValidateConnection):
    pass
