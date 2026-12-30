"""Keep regression tests self-contained when the private retrieval corpus is absent."""

from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
import app.db.models  # noqa: F401
from app.db.session import get_db
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def retrieval_corpus_for_tests(tmp_path_factory):
    from os import environ

    configured = environ.get("RETRIEVAL_DATA_PATH")
    default = Path(__file__).resolve().parents[1] / "data/processed/retrieval_pairs_safe.csv"
    if (configured and Path(configured).is_file()) or default.is_file():
        yield
        return

    source = Path(__file__).resolve().parents[1] / "evaluation/results/retrieval_candidates_safe.csv"
    candidates = pd.read_csv(source)
    corpus = candidates[["conversation_id", "retrieved_customer_text", "historical_response"]].rename(
        columns={"retrieved_customer_text": "customer_text", "historical_response": "amazonhelp_text"}
    ).dropna().drop_duplicates(subset=["conversation_id", "customer_text"])
    path = tmp_path_factory.mktemp("retrieval") / "test_corpus.csv"
    corpus.to_csv(path, index=False)
    previous = environ.get("RETRIEVAL_DATA_PATH")
    environ["RETRIEVAL_DATA_PATH"] = str(path)
    yield
    if previous is None:
        environ.pop("RETRIEVAL_DATA_PATH", None)
    else:
        environ["RETRIEVAL_DATA_PATH"] = previous


@pytest.fixture(scope="session")
def test_database_engine(tmp_path_factory):
    path = tmp_path_factory.mktemp("database") / "support.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def isolated_api_database(test_database_engine):
    def session():
        with Session(test_database_engine) as db:
            yield db

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = session
    yield
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous
