"""Functional test configuration template for Greenplum 6.

Run when a Greenplum 6 instance is available:
    $env:GP_HOST="localhost"
    $env:GP_PORT="5432"
    $env:GP_USER="gpadmin"
    $env:GP_PASSWORD="password"
    $env:GP_DB="dbt_test"
    pytest tests/functional -v
"""

import os

import pytest


@pytest.fixture(scope="class")
def dbt_profile_target():
    host = os.getenv("GP_HOST")
    if not host:
        pytest.skip("Set GP_HOST (and GP_PORT/GP_USER/GP_PASSWORD/GP_DB) to run functional tests.")
    return {
        "type": "greenplum",
        "threads": int(os.getenv("GP_THREADS", "4")),
        "host": host,
        "port": int(os.getenv("GP_PORT", "5432")),
        "user": os.getenv("GP_USER", "gpadmin"),
        "pass": os.getenv("GP_PASSWORD", ""),
        "dbname": os.getenv("GP_DB", "postgres"),
        "connect_timeout": 10,
    }
