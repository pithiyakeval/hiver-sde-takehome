"""Database-backed reservations that prevent duplicate inference and case creation."""

import hashlib
import re
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import AnalysisRequestModel

# A reservation this old belongs to a process that stopped before it could finish or release it.
ABANDONED_AFTER = timedelta(minutes=10)
KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")


def reserve_analysis(db: Session, workspace_id: str, key: str, message: str) -> str | None:
    """Return an existing case ID or reserve the key for one new analysis."""
    if not KEY_PATTERN.fullmatch(key):
        raise HTTPException(400, "Invalid Idempotency-Key")
    fingerprint = hashlib.sha256(message.encode("utf-8")).hexdigest()
    db.add(AnalysisRequestModel(
        workspace_id=workspace_id, request_key=key, fingerprint=fingerprint,
        created_at=datetime.now(timezone.utc),
    ))
    try:
        db.commit()
        return None
    except IntegrityError:
        db.rollback()
    existing = db.scalar(select(AnalysisRequestModel).where(
        AnalysisRequestModel.workspace_id == workspace_id,
        AnalysisRequestModel.request_key == key,
    ))
    if existing is None:
        raise HTTPException(409, "Analysis request could not be reserved")
    if existing.fingerprint != fingerprint:
        raise HTTPException(409, {"code": "IDEMPOTENCY_KEY_REUSED", "message": "This request key was already used for a different message."})
    if existing.case_id is None:
        now = datetime.now(timezone.utc)
        reclaimed = db.execute(update(AnalysisRequestModel).where(
            AnalysisRequestModel.id == existing.id, AnalysisRequestModel.case_id.is_(None),
            AnalysisRequestModel.created_at < now - ABANDONED_AFTER,
        ).values(created_at=now).execution_options(synchronize_session=False))
        claimed = reclaimed.rowcount == 1
        db.commit()
        if claimed:
            return None
        raise HTTPException(409, {"code": "ANALYSIS_IN_PROGRESS", "message": "This message is already being analyzed."}, headers={"Retry-After": "2"})
    return existing.case_id


def release_failed_analysis(db: Session, workspace_id: str, key: str) -> None:
    """Allow retry after failure without deleting an already completed case."""
    db.execute(delete(AnalysisRequestModel).where(
        AnalysisRequestModel.workspace_id == workspace_id,
        AnalysisRequestModel.request_key == key,
        AnalysisRequestModel.case_id.is_(None),
    ))
    db.commit()
