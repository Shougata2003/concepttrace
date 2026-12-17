from typing import Any, Literal

from pydantic import BaseModel, Field


class SubmissionCreateRequest(BaseModel):
    student_ref: str = Field(min_length=1, max_length=128)
    language: str = Field(default="python")
    source_code: str
    stdin_input: str = Field(default="", max_length=4000)


class SubmissionResponse(BaseModel):
    id: int
    student_ref: str
    language: str
    source_code: str
    created_at: str
    diagnostics: dict[str, Any] | None = None
    simulation_summary: dict[str, Any] | None = None
    complexity_and_optimization: dict[str, Any] | None = None


class DiagnosticsRequest(BaseModel):
    source_code: str
    language: str = "python"


class EvidenceItemResponse(BaseModel):
    id: int
    submission_id: int
    concept: str
    evidence_type: str
    start_line: int
    end_line: int
    snippet: str
    detector_confidence: float
    metadata: dict[str, Any]


class AnalyzeSubmissionResponse(BaseModel):
    submission_id: int
    assessment_id: int
    detected_concepts: list[str]
    evidence: list[EvidenceItemResponse]


class QuestionPayloadResponse(BaseModel):
    event_id: int
    question_number: int
    concept: str
    template_id: str
    question: str
    question_type: str
    probe_mode: str
    original_code: str
    mutated_code: str | None = None
    source_span: dict[str, int] | None = None
    visual_trace: dict[str, Any] | None = None


class AnswerRequest(BaseModel):
    event_id: int
    answer: str


class AnswerResponse(BaseModel):
    event_id: int
    assessment_id: int
    evaluation_status: str
    evaluator_confidence: float
    human_review_required: bool
    updated_uncertainty: float
    rationale: str
    checking_trace: list[str] = Field(default_factory=list)
    next_question: QuestionPayloadResponse | None = None
    assessment_completed: bool


class EducatorReviewRequest(BaseModel):
    educator_review_status: Literal["CONFIRMED", "OVERRIDDEN"]


class EducatorReviewResponse(BaseModel):
    event_id: int
    educator_review_status: Literal["CONFIRMED", "OVERRIDDEN"]


class ReportResponse(BaseModel):
    assessment_id: int
    submission_id: int
    status: str
    summary: str
    human_review_required: bool
    concept_outcomes: list[dict[str, Any]]
    events: list[dict[str, Any]]
    evidence_graph: dict[str, Any]


class BenchmarkResponse(BaseModel):
    methodology_note: str
    metrics: dict[str, Any]
    cases: list[dict[str, Any]]


class SignUpRequest(BaseModel):
    full_name: str
    email: str
    password: str
    role: Literal["student", "educator"] = "student"


class AuthConfigResponse(BaseModel):
    google_client_id: str
    google_enabled: bool


class SignInRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class GoogleAuthRequest(BaseModel):
    credential: str = Field(min_length=1)
    role: Literal["student", "educator"] = "student"


class UserProfile(BaseModel):
    id: int
    full_name: str
    email: str
    role: Literal["student", "educator"]
    auth_provider: Literal["local", "google"]
    email_verified: bool


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfile


class SimulateRequest(BaseModel):
    source_code: str
    language: str = "python"
    stdin_input: str = Field(default="", max_length=4000)


class SimulationResponse(BaseModel):
    status: str
    execution_supported: bool = True
    supported_execution_languages: list[str] = Field(default_factory=lambda: ["python"])
    language: str
    status_message: str = ""
    message: str | None = None
    line: int | None = None
    final_output: str = ""
    stdout_snapshot: str = ""
    total_steps: int = 0
    truncated: bool = False
    incomplete_output: bool = False
    partial_trace: bool = False
    needs_input: bool = False
    input_prompts: list[str] = Field(default_factory=list)
    stdin_used: str = ""
    errors_and_hints: list[dict[str, Any]] = Field(default_factory=list)
    steps: list[dict[str, Any]] = Field(default_factory=list)
    detected_topic: str | None = None
    code_structure_report: dict[str, Any] | None = None
    diagnostics: dict[str, Any] | None = None


class OptimizeRequest(BaseModel):
    source_code: str
    language: str = "python"
    stdin_input: str = Field(default="", max_length=4000)
