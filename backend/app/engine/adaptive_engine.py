import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from app.analyzers.concept_detector import extract_code_evidence
from app.engine.counterfactual import _load_templates, generate_grounded_question
from app.engine.evaluator import evaluate_response
from app.services.llm_service import RubricEvaluationOutput

CONCEPTS_PATH: Final[Path] = (
    Path(__file__).resolve().parent.parent / "data" / "concepts.json"
)
MAX_SESSION_TURNS: Final[int] = 5
MAX_QUESTIONS_PER_CONCEPT: Final[int] = 2


@lru_cache(maxsize=1)
def _load_concept_metadata() -> dict[str, dict[str, Any]]:
    raw = json.loads(CONCEPTS_PATH.read_text(encoding="utf-8"))
    return {item["id"]: item for item in raw if item.get("enabled") is True}


@dataclass
class ConceptState:
    """Per-concept adaptive state tracked across an assessment session."""

    concept_id: str
    importance: float
    relevance: float
    uncertainty: float = 1.0
    question_count: int = 0
    status: str = "UNTESTED"

    @property
    def priority_score(self) -> float:
        return round(self.uncertainty * self.importance * self.relevance, 6)


def _compute_relevance(evidence_items: list[dict[str, Any]]) -> float:
    """Derive relevance R(c) in [0.0, 1.0] from detector confidence and evidence count."""
    if not evidence_items:
        return 0.0
    max_conf = max(float(item.get("confidence", 0.85)) for item in evidence_items)
    count_bonus = min(0.05 * (len(evidence_items) - 1), 0.10)
    return round(min(1.0, max(0.0, max_conf + count_bonus)), 4)


def apply_evaluation_to_state(
    state: ConceptState,
    eval_result: dict[str, Any],
    max_questions_per_concept: int = MAX_QUESTIONS_PER_CONCEPT,
) -> ConceptState:
    """Update a ConceptState in place from an evaluation result."""
    state.uncertainty = float(eval_result["updated_uncertainty"])
    if state.question_count >= max_questions_per_concept:
        state.status = "RESOLVED"
    else:
        state.status = str(eval_result["concept_status"])
    return state


class AdaptiveEngine:
    """Deterministic Python assessment controller for ConceptTrace."""

    def __init__(
        self,
        source_code: str,
        max_turns: int = MAX_SESSION_TURNS,
        max_questions_per_concept: int = MAX_QUESTIONS_PER_CONCEPT,
        language: str = "python",
    ) -> None:
        self.source_code = source_code
        self.language = language.strip().lower()
        self.max_turns = max_turns
        self.max_questions_per_concept = max_questions_per_concept

        evidence_report = extract_code_evidence(source_code, language=self.language)
        if evidence_report["status"] != "ok":
            raise ValueError(f"Cannot initialize session: {evidence_report['message']}")

        self.evidence_by_concept: dict[str, list[dict[str, Any]]] = evidence_report["evidence"]
        concept_meta = _load_concept_metadata()

        self.concept_states: dict[str, ConceptState] = {}
        for concept_id, items in self.evidence_by_concept.items():
            if not items or concept_id not in concept_meta:
                continue
            self.concept_states[concept_id] = ConceptState(
                concept_id=concept_id,
                importance=float(concept_meta[concept_id]["importance"]),
                relevance=_compute_relevance(items),
                uncertainty=1.0,
                question_count=0,
                status="UNTESTED",
            )

        self.turn_index: int = 0
        self.used_template_ids: list[str] = []
        self.active_concept: str | None = None
        self.last_probe: dict[str, Any] | None = None
        self.history: list[dict[str, Any]] = []

    @classmethod
    def from_state(
        cls,
        source_code: str,
        concept_states: dict[str, ConceptState],
        used_template_ids: list[str] | None = None,
        last_probe: dict[str, Any] | None = None,
        active_concept: str | None = None,
        turn_index: int = 0,
        evidence_by_concept: dict[str, list[dict[str, Any]]] | None = None,
        max_turns: int = MAX_SESSION_TURNS,
        max_questions_per_concept: int = MAX_QUESTIONS_PER_CONCEPT,
        language: str = "python",
    ) -> "AdaptiveEngine":
        """Rehydrate an AdaptiveEngine from persisted database state."""
        instance = cls.__new__(cls)
        instance.source_code = source_code
        instance.language = language.strip().lower()
        instance.max_turns = max_turns
        instance.max_questions_per_concept = max_questions_per_concept
        if evidence_by_concept is not None:
            instance.evidence_by_concept = evidence_by_concept
        else:
            report = extract_code_evidence(source_code, language=instance.language)
            instance.evidence_by_concept = report["evidence"] if report["status"] == "ok" else {}
        instance.concept_states = concept_states
        instance.turn_index = turn_index
        instance.used_template_ids = list(used_template_ids or [])
        instance.active_concept = active_concept
        instance.last_probe = last_probe
        instance.history = []
        return instance

    def _build_followup_question(self, concept_id: str) -> dict[str, Any] | None:
        """Build a concrete execution trace follow-up for the active concept."""
        if self.last_probe is not None and self.last_probe.get("concept") == concept_id:
            followup_prompt = self.last_probe.get("followup_trace_prompt")
            if isinstance(followup_prompt, str) and followup_prompt.strip():
                return {
                    **self.last_probe,
                    "prompt": followup_prompt,
                    "probe_mode": "FOLLOWUP_TRACE",
                }

        generated = self._generate_for_concept(concept_id)
        if generated is not None:
            return {
                **generated,
                "probe_mode": "FOLLOWUP_TRACE",
            }
        return None

    def _generate_for_concept(self, concept_id: str) -> dict[str, Any] | None:
        """Try unused templates for `concept_id` against its AST evidence items."""
        used = set(self.used_template_ids)
        candidate_templates = [
            tmpl
            for tmpl in _load_templates()
            if tmpl["concept"] == concept_id
            and tmpl["template_id"] not in used
            and (tmpl.get("language", "python") is None or tmpl.get("language", "python") == self.language)
        ]
        evidence_items = self.evidence_by_concept.get(concept_id, [])

        for tmpl in candidate_templates:
            for item in evidence_items:
                try:
                    return generate_grounded_question(
                        source_code=self.source_code,
                        evidence_item=item,
                        template_id=tmpl["template_id"],
                        previous_template_ids=self.used_template_ids,
                        language=self.language,
                    )
                except ValueError:
                    continue
        return None

    def select_next_question(self) -> dict[str, Any]:
        """Select the next probe or stop when budget or eligible concepts are exhausted."""
        if self.turn_index >= self.max_turns:
            return {
                "should_stop": True,
                "stop_reason": "MAX_TURNS_REACHED",
                "turn_index": self.turn_index,
                "concept": None,
                "probe_mode": None,
                "priority_score": 0.0,
                "decision_reason": (
                    f"Session stopped: hard question budget of {self.max_turns} reached."
                ),
                "question": None,
            }

        # Escalation rule: stay on active concept when FOLLOWUP_REQUIRED and count < 2.
        if self.active_concept is not None and self.active_concept in self.concept_states:
            active_state = self.concept_states[self.active_concept]
            if (
                active_state.status == "FOLLOWUP_REQUIRED"
                and active_state.question_count < self.max_questions_per_concept
            ):
                followup_q = self._build_followup_question(self.active_concept)
                if followup_q is not None:
                    if followup_q["template_id"] not in self.used_template_ids:
                        self.used_template_ids.append(followup_q["template_id"])
                    active_state.question_count += 1
                    self.turn_index += 1
                    self.last_probe = followup_q
                    return {
                        "should_stop": False,
                        "stop_reason": None,
                        "turn_index": self.turn_index,
                        "concept": self.active_concept,
                        "probe_mode": "FOLLOWUP_TRACE",
                        "priority_score": active_state.priority_score,
                        "decision_reason": (
                            f"Escalating '{self.active_concept}' (FOLLOWUP_REQUIRED, "
                            f"U={active_state.uncertainty:.2f}) to concrete trace follow-up."
                        ),
                        "question": followup_q,
                    }

        # Concept selection rule: maximize P(c) = U(c) * I(c) * R(c).
        eligible = sorted(
            (
                state
                for state in self.concept_states.values()
                if state.question_count < self.max_questions_per_concept
                and state.status != "RESOLVED"
            ),
            key=lambda s: s.priority_score,
            reverse=True,
        )

        for state in eligible:
            question = self._generate_for_concept(state.concept_id)
            if question is None:
                continue

            question_with_mode = {**question, "probe_mode": "COUNTERFACTUAL"}
            self.used_template_ids.append(question["template_id"])
            state.question_count += 1
            self.turn_index += 1
            self.active_concept = state.concept_id
            self.last_probe = question_with_mode

            return {
                "should_stop": False,
                "stop_reason": None,
                "turn_index": self.turn_index,
                "concept": state.concept_id,
                "probe_mode": "COUNTERFACTUAL",
                "priority_score": state.priority_score,
                "decision_reason": (
                    f"Selected '{state.concept_id}' with highest priority "
                    f"P={state.priority_score:.4f} (U={state.uncertainty:.2f} * "
                    f"I={state.importance:.2f} * R={state.relevance:.2f})."
                ),
                "question": question_with_mode,
            }

        return {
            "should_stop": True,
            "stop_reason": "NO_ELIGIBLE_CONCEPTS",
            "turn_index": self.turn_index,
            "concept": None,
            "probe_mode": None,
            "priority_score": 0.0,
            "decision_reason": "No eligible concepts or unused templates remain.",
            "question": None,
        }

    def submit_response(
        self,
        student_response: str,
        rubric_override: RubricEvaluationOutput | None = None,
    ) -> dict[str, Any]:
        """Evaluate the student's response to the latest probe and update concept state."""
        if self.last_probe is None or self.active_concept is None:
            raise ValueError("No active probe has been issued yet.")

        eval_result = evaluate_response(
            student_response=student_response,
            question_payload=self.last_probe,
            rubric_override=rubric_override,
        )

        state = self.concept_states[self.active_concept]
        apply_evaluation_to_state(
            state=state,
            eval_result=eval_result,
            max_questions_per_concept=self.max_questions_per_concept,
        )

        rubric_results = [
            {"id": inv_id, "status": "SATISFIED"}
            for inv_id in eval_result["matched_invariant_ids"]
        ] + [
            {"id": inv_id, "status": "MISSES"}
            for inv_id in eval_result["missing_invariant_ids"]
        ]
        self.history.append(
            {
                "turn_index": self.turn_index,
                "template_id": self.last_probe["template_id"],
                "concept": self.active_concept,
                "question_type": self.last_probe["question_type"],
                "probe_mode": self.last_probe.get("probe_mode", "COUNTERFACTUAL"),
                "prompt": self.last_probe["prompt"],
                "source_span": self.last_probe["source_span"],
                "student_response": student_response,
                "rubric_results": rubric_results,
                "evaluation_status": eval_result["evaluation_status"],
                "evaluator_confidence": eval_result["evaluator_confidence"],
                "human_review_required": eval_result["human_review_required"],
            }
        )

        return eval_result

    def select_next_probe(self) -> dict[str, Any]:
        """Alias for `select_next_question`."""
        return self.select_next_question()


def select_next_probe(
    source_code: str,
    concept_states: dict[str, ConceptState],
    evidence_by_concept: dict[str, list[dict[str, Any]]],
    used_template_ids: list[str],
    last_probe: dict[str, Any] | None = None,
    active_concept: str | None = None,
    turn_index: int = 0,
    language: str = "python",
) -> tuple[dict[str, Any], AdaptiveEngine]:
    """Select the next probe from persisted state and return `(decision, updated_engine)`."""
    engine = AdaptiveEngine.from_state(
        source_code=source_code,
        concept_states=concept_states,
        evidence_by_concept=evidence_by_concept,
        used_template_ids=used_template_ids,
        last_probe=last_probe,
        active_concept=active_concept,
        turn_index=turn_index,
        language=language,
    )
    decision = engine.select_next_question()
    return decision, engine
