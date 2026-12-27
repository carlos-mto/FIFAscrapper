import os

import pytest
from psycopg.conninfo import conninfo_to_dict

from store import COLUMNS, Store


@pytest.fixture
def store():
    """Base de pruebas ya migrada y vacía."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("sin DATABASE_URL")
    if not conninfo_to_dict(url).get("dbname", "").endswith("_test"):
        pytest.exit("DATABASE_URL debe apuntar a una base cuyo nombre acabe en _test", 1)
    database = Store(url)
    database.check_schema()
    database.connection.execute(f"TRUNCATE {', '.join(COLUMNS)} RESTART IDENTITY CASCADE")
    yield database
    database.close()
