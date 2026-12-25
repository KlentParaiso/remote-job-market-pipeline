"""Shared by all tests that need a database.

They run on a real PostgreSQL. Set TEST_DATABASE_URL to an EMPTY test database:
everything in it is deleted before each test.
"""

import os

import psycopg
import pytest

from pipeline import load

URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def db():
    if not URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    with psycopg.connect(URL) as connection:
        for schema in ("warehouse", "clean", "rules", "raw", "ops"):
            connection.execute(f"drop schema if exists {schema} cascade")
        load.create_tables(connection)
        yield connection
