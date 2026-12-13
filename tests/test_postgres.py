"""Arranque concurrente del esquema en PostgreSQL. Se omite sin `WARRANT_TEST_POSTGRES_URL`."""
import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from warrant.store import Store, make_engine

URL = os.environ.get("WARRANT_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not URL, reason="sin PostgreSQL")


def test_services_can_create_the_schema_at_the_same_time():
    with make_engine(URL).begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    stores = [Store(make_engine(URL)) for _ in range(8)]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda s: s.init_schema(), stores))
