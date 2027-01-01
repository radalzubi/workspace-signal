from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("DRY_RUN", "true")
os.environ.setdefault("AUTO_PUBLISH", "false")
# Forced, not defaulted: the tests authenticate with this exact token, and CI exports
# its own ADMIN_API_KEY for the job, which used to win and turn admin calls into 401s.
os.environ["ADMIN_API_KEY"] = "test-admin-token"
os.environ["MEDIA_ROOT"] = "media/test-generated"

from apps.api.db import models  # noqa: E402,F401
from apps.api.db.session import Base  # noqa: E402


def postgres_session() -> Iterator[Session]:
    """Run each test in its own empty schema on the CI runner's disposable database."""
    url = make_url(os.environ["DATABASE_URL"])
    if (
        url.get_backend_name() != "postgresql"
        or url.host not in {"localhost", "127.0.0.1"}
        or url.database != "dealforge_test"
    ):
        raise RuntimeError("Only a local dealforge_test PostgreSQL service is supported")
    schema = f"delivery_{uuid4().hex}"
    engine = create_engine(url, execution_options={"schema_translate_map": {None: schema}})
    with engine.begin() as conn:
        conn.execute(CreateSchema(schema))
    try:
        Base.metadata.create_all(engine)
        with Session(engine, expire_on_commit=False) as session:
            yield session
    finally:
        with engine.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        engine.dispose()


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Session]:
    if os.getenv("PUBLICATION_TEST_POSTGRES") == "1":
        yield from postgres_session()
        return
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection: object, _: object) -> None:
        cursor = connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()
