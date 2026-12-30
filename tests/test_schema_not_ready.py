from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.main import app


def test_unmigrated_database_returns_clear_setup_error(tmp_path):
    empty = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")

    def session():
        with Session(empty) as db:
            yield db

    app.dependency_overrides[get_db] = session
    try:
        with patch("app.main.engine", empty), TestClient(app, raise_server_exceptions=False) as client:
            cases = client.get("/api/v1/support/cases")
            assert cases.status_code == 503
            assert cases.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
            assert client.get("/health/ready").status_code == 503
    finally:
        empty.dispose()
