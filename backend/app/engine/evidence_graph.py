from collections import defaultdict, deque
from typing import Any


def _infer_evidence_concept(item: dict[str, Any]) -> str | None:
    concept = item.get("concept")
    if isinstance(concept, str) and concept.strip():
        return concept
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    if "pointer_variable" in item or "pointer_variable" in metadata or "next_attribute" in item or "next_attribute" in metadata:
        return "linked_list_traversal"
    if "loop_type" in item or "loop_type" in metadata:
        return "loops"
    if "name" in item or "name" in metadata or "func_name" in item or "func_name" in metadata:
        return "functions"
    return None


def _add_edge(
    edges: list[dict[str, str]],
    reverse_adj: dict[str, list[str]],
    source: str,
    target: str,
    relation: str,
) -> None:
    edges.append({"source": source, "target": target, "relation": relation})
    reverse_adj[target].append(source)


def _extract_rubric_entries(event: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize rubric results from `rubric_results` or `satisfied_invariants`/`missed_invariants`."""
    entries: list[dict[str, str]] = []
    if isinstance(event.get("rubric_results"), list):
        for idx, item in enumerate(event["rubric_results"]):
            if not isinstance(item, dict):
                continue
            raw_status = str(item.get("status", "MISSES")).upper()
            status = "SATISFIED" if raw_status == "SATISFIED" else "MISSES"
            entries.append(
                {
                    "criterion_id": str(item.get("id") or item.get("criterion_id") or f"INV_{idx + 1}"),
                    "status": status,
                    "description": str(item.get("description", "")),
                }
            )
        return entries

    for cid in event.get("satisfied_invariants", []) or []:
        entries.append({"criterion_id": str(cid), "status": "SATISFIED", "description": ""})
    for cid in event.get("missed_invariants", []) or []:
        entries.append({"criterion_id": str(cid), "status": "MISSES", "description": ""})
    return entries


def _can_reach_code_span(
    start_node_id: str,
    reverse_adj: dict[str, list[str]],
    node_types: dict[str, str],
) -> bool:
    """Return True if walking backward from `start_node_id` reaches a `CODE_SPAN` node."""
    visited: set[str] = {start_node_id}
    queue: deque[str] = deque([start_node_id])

    while queue:
        current = queue.popleft()
        if node_types.get(current) == "CODE_SPAN":
            return True
        for parent in reverse_adj.get(current, []):
            if parent not in visited:
                visited.add(parent)
                queue.append(parent)
    return False


def build_evidence_graph(
    submission_id: int,
    evidence: list[dict[str, Any]],
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a traceable DAG connecting code spans through probes and rubric criteria to findings."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    node_types: dict[str, str] = {}
    reverse_adj: dict[str, list[str]] = defaultdict(list)

    concept_node_ids: dict[str, str] = {}
    span_by_concept_and_lines: dict[tuple[str, int, int], str] = {}
    finding_ids: list[str] = []

    for idx, item in enumerate(evidence):
        concept = _infer_evidence_concept(item)
        start_line = item.get("start_line")
        end_line = item.get("end_line")
        snippet = item.get("snippet", "")

        if not concept or not isinstance(start_line, int) or not isinstance(end_line, int):
            continue

        span_id = f"span_{submission_id}_{idx}"
        nodes.append(
            {
                "id": span_id,
                "node_type": "CODE_SPAN",
                "start_line": start_line,
                "end_line": end_line,
                "snippet": snippet,
            }
        )
        node_types[span_id] = "CODE_SPAN"
        span_by_concept_and_lines[(concept, start_line, end_line)] = span_id

        if concept not in concept_node_ids:
            concept_id = f"concept_{submission_id}_{concept}"
            concept_node_ids[concept] = concept_id
            nodes.append(
                {
                    "id": concept_id,
                    "node_type": "CONCEPT",
                    "concept": concept,
                }
            )
            node_types[concept_id] = "CONCEPT"

        _add_edge(edges, reverse_adj, span_id, concept_node_ids[concept], "EVIDENCES")

    for e_idx, event in enumerate(events):
        concept = event.get("concept")
        probe_id = f"probe_{submission_id}_{e_idx}"
        nodes.append(
            {
                "id": probe_id,
                "node_type": "COUNTERFACTUAL_PROBE",
                "template_id": event.get("template_id"),
                "question_type": event.get("question_type"),
                "concept": concept,
                "prompt": event.get("prompt", ""),
            }
        )
        node_types[probe_id] = "COUNTERFACTUAL_PROBE"

        # Link CONCEPT -> COUNTERFACTUAL_PROBE when matching AST evidence exists.
        source_span = event.get("source_span") if isinstance(event.get("source_span"), dict) else {}
        ev_start = source_span.get("start_line", event.get("start_line"))
        ev_end = source_span.get("end_line", event.get("end_line"))

        if isinstance(concept, str) and concept in concept_node_ids:
            if (
                isinstance(ev_start, int)
                and isinstance(ev_end, int)
                and (concept, ev_start, ev_end) not in span_by_concept_and_lines
            ):
                # Event claims a specific span not present in extracted evidence; leave unlinked.
                pass
            else:
                _add_edge(edges, reverse_adj, concept_node_ids[concept], probe_id, "GENERATES")

        upstream_for_finding = probe_id
        if "student_response" in event or event.get("rubric_results") or event.get("satisfied_invariants") or event.get("missed_invariants"):
            response_id = f"response_{submission_id}_{e_idx}"
            nodes.append(
                {
                    "id": response_id,
                    "node_type": "STUDENT_RESPONSE",
                    "response": event.get("student_response", ""),
                }
            )
            node_types[response_id] = "STUDENT_RESPONSE"
            _add_edge(edges, reverse_adj, probe_id, response_id, "ANSWERS")
            upstream_for_finding = response_id

        rubric_entries = _extract_rubric_entries(event)
        rubric_ids: list[str] = []
        for r_idx, entry in enumerate(rubric_entries):
            rubric_id = f"rubric_{submission_id}_{e_idx}_{r_idx}"
            nodes.append(
                {
                    "id": rubric_id,
                    "node_type": "RUBRIC_CRITERION",
                    "criterion_id": entry["criterion_id"],
                    "status": entry["status"],
                    "description": entry["description"],
                }
            )
            node_types[rubric_id] = "RUBRIC_CRITERION"
            _add_edge(edges, reverse_adj, upstream_for_finding, rubric_id, entry["status"])
            rubric_ids.append(rubric_id)

        finding_data = event.get("finding") if isinstance(event.get("finding"), dict) else event
        finding_id = f"finding_{submission_id}_{e_idx}"
        nodes.append(
            {
                "id": finding_id,
                "node_type": "FINDING",
                "evaluation_status": finding_data.get("evaluation_status", "NEEDS_REVIEW"),
                "evaluator_confidence": float(finding_data.get("evaluator_confidence", 0.0)),
                "human_review_required": bool(finding_data.get("human_review_required", False)),
            }
        )
        node_types[finding_id] = "FINDING"
        finding_ids.append(finding_id)

        if rubric_ids:
            for rubric_id in rubric_ids:
                _add_edge(edges, reverse_adj, rubric_id, finding_id, "SUPPORTS")
        else:
            _add_edge(edges, reverse_adj, upstream_for_finding, finding_id, "SUPPORTS")

    traceability_complete = all(
        _can_reach_code_span(finding_id, reverse_adj, node_types)
        for finding_id in finding_ids
    )

    return {
        "submission_id": submission_id,
        "nodes": nodes,
        "edges": edges,
        "traceability_complete": traceability_complete,
    }
