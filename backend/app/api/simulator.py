from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.analyzers.comprehensive_diagnostics import run_comprehensive_diagnostics
from app.engine.execution_simulator import simulate_code_execution
from app.models.schemas import SimulateRequest

router = APIRouter(tags=["simulator"])


@router.post("/simulate")
def simulate_submission(payload: SimulateRequest) -> dict[str, Any]:
    diagnostics = run_comprehensive_diagnostics(
        source_code=payload.source_code,
        language=payload.language,
    )
    result = simulate_code_execution(
        source_code=payload.source_code,
        language=payload.language,
        stdin_input=payload.stdin_input,
    )
    if result["status"] != "ok":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": result["status"],
                "message": result.get("message", "Unable to simulate code."),
                "line": result.get("line"),
                "diagnostics": diagnostics,
            },
        )
    return {**result, "diagnostics": diagnostics}
