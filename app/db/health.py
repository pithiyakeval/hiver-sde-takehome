"""Check that the connected database has every table and column this code reads."""

from sqlalchemy import Engine, select

from app.db.models import AnalysisRequestModel, CaseEventModel, CaseMessageModel, CaseModel, CaseRetrievalModel


def check_schema(engine: Engine) -> None:
    """Raise if the database is unreachable or behind the current migrations."""
    with engine.connect() as connection:
        for model in (CaseModel, CaseRetrievalModel, CaseEventModel, CaseMessageModel, AnalysisRequestModel):
            connection.execute(select(model.__table__).limit(1))
