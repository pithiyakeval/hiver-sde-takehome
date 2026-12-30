from fastapi import APIRouter, Depends

from app.auth import Operator, get_operator

router = APIRouter(prefix="/operator", tags=["Operator"])


@router.get("/me")
def current_operator(operator: Operator = Depends(get_operator)) -> dict[str, str]:
    return {"id": operator.id, "workspace_id": operator.workspace_id, "role": operator.role}
