import os
from uuid import uuid4
from sqlalchemy.engine import make_url
from src.db import database
import pytest
from src.web import create_app


@pytest.fixture
def app(tmp_path):
    url = "sqlite:///" + str(tmp_path / "db")
    postgres = os.getenv("TEST_POSTGRES_URL")
    if postgres:
        admin = database(postgres)
        schema = "test_" + uuid4().hex
        with admin.begin() as c:
            c.exec_driver_sql("CREATE SCHEMA " + schema)
        url = (
            make_url(postgres)
            .update_query_dict({"options": "-csearch_path=" + schema})
            .render_as_string(hide_password=False)
        )
    instance = create_app(
        {
            "TESTING": True,
            "PUBLIC_ORIGIN": "",
            "DATABASE_URL": url,
            "SECRET_KEY": "unit-tests-only",
            "GOOGLE_CLIENT_ID": "",
            "GOOGLE_CLIENT_SECRET": "",
        }
    )
    yield instance
    instance.extensions["db"].dispose()
    if postgres:
        with admin.begin() as c:
            c.exec_driver_sql("DROP SCHEMA " + schema + " CASCADE")
        admin.dispose()


@pytest.fixture
def people(app):
    clients = [app.test_client(), app.test_client()]
    for client, name in zip(clients, ["owner", "member"]):
        assert (
            client.post(
                "/api/auth/register",
                json={"email": name + "@example.org", "password": "a test password"},
            ).status_code
            == 200
        )
    return clients
