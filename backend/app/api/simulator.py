from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.engine.execution_simulator import simulate_code_execution
from app.models.schemas import SimulateRequest

router = APIRouter(tags=["simulator"])


@router.post("/simulate")
def simulate_submission(payload: SimulateRequest) -> dict[str, Any]:
    result = simulate_code_execution(
        source_code=payload.source_code,
        language=payload.language,
    )
    if result["status"] != "ok":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": result["status"],
                "message": result.get("message", "Unable to simulate code."),
                "line": result.get("line"),
            },
        )
    return result
