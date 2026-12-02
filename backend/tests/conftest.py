"""Fixtures: MySQL real (contêiner de dev) em um banco separado, limpo a cada teste."""

import os

import pymysql
import pytest

ADMIN_URL = os.environ.get("TEST_ADMIN_URL", "mysql://root:root@127.0.0.1:53306/mysql")
TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "mysql://projeta:projeta@127.0.0.1:53306/projeta_test"
)

os.environ["DATABASE_URL"] = TEST_URL
os.environ["ASSISTANT_PROVIDER"] = "mock"
os.environ["OPENAI_API_KEY"] = ""


def _ensure_db() -> None:
    from urllib.parse import urlsplit

    u = urlsplit(ADMIN_URL)
    c = pymysql.connect(
        host=u.hostname, port=u.port or 3306, user=u.username, password=u.password, autocommit=True
    )
    try:
        with c.cursor() as cur:
            cur.execute(
                "CREATE DATABASE IF NOT EXISTS projeta_test "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_ci"
            )
            cur.execute("GRANT ALL ON projeta_test.* TO 'projeta'@'%'")
    finally:
        c.close()


@pytest.fixture(scope="session", autouse=True)
def _database():
    from projeta import db

    _ensure_db()
    db.migrate()
    yield
    db.close_pool()


@pytest.fixture(autouse=True)
def _clean(_database):
    from projeta import db

    with db.transaction() as conn:
        # Raízes de tudo; o resto sai por ON DELETE CASCADE. O organograma (org_units) é referência.
        conn.execute("DELETE FROM workspaces")
        conn.execute("DELETE FROM users")
    yield
