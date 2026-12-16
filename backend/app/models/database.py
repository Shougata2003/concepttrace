import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Final

DEFAULT_DB_PATH: Final[Path] = Path(__file__).resolve().parents[2] / "concepttrace.db"


def get_db_path() -> Path:
    """Resolve SQLite database path dynamically so CONCEPTTRACE_DB_PATH overrides work."""
    override = os.environ.get("CONCEPTTRACE_DB_PATH", "").strip()
    return Path(override) if override else DEFAULT_DB_PATH


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Open a configured SQLite connection with WAL mode, busy timeout, and foreign keys."""
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create all ConceptTrace SQLite tables if they do not already exist."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_ref TEXT NOT NULL,
                language TEXT NOT NULL,
                source_code TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                concept TEXT NOT NULL,
                evidence_type TEXT NOT NULL,
                start_line INTEGER NOT NULL,
                end_line INTEGER NOT NULL,
                snippet TEXT NOT NULL,
                detector_confidence REAL NOT NULL,
                metadata_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                status TEXT NOT NULL,
                concept_states_json TEXT NOT NULL,
                used_template_ids_json TEXT NOT NULL,
                last_probe_json TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS assessment_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
                submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                question_number INTEGER NOT NULL,
                concept TEXT NOT NULL,
                template_id TEXT NOT NULL,
                question TEXT NOT NULL,
                question_type TEXT NOT NULL,
                probe_mode TEXT NOT NULL,
                original_code TEXT NOT NULL,
                mutated_code TEXT,
                visual_trace_json TEXT,
                rubric_json TEXT NOT NULL,
                answer TEXT,
                evaluation_status TEXT,
                evaluator_confidence REAL,
                human_review_required INTEGER NOT NULL DEFAULT 0,
                educator_review_status TEXT,
                rationale TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS assessment_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assessment_id INTEGER NOT NULL UNIQUE REFERENCES assessments(id) ON DELETE CASCADE,
                submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                summary TEXT NOT NULL,
                report_json TEXT NOT NULL,
                human_review_required INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT,
                auth_provider TEXT NOT NULL,
                google_sub TEXT,
                role TEXT NOT NULL,
                email_verified INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            """
        )
