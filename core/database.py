"""Tầng lưu trữ lịch sử đánh giá CV-JD và cache kết quả parse LLM bằng SQLite."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.schemas import (
    ATSParseReport,
    ATSScoreResult,
    CVCoachingResult,
    JobRequirements,
    ParsedResume,
)

DEFAULT_DB_PATH = Path("data/career_assistant.db")


@dataclass
class AnalysisRecord:
    """Bản ghi chi tiết một phiên đánh giá CV theo JD trong SQLite."""

    id: int
    file_name: str
    candidate_name: str
    target_role: str
    target_company: str
    overall_score: float
    match_level: str
    keyword_match: Optional[float]
    skills_coverage: Optional[float]
    title_match: Optional[float]
    section_completeness: Optional[float]
    date_consistency: Optional[float]
    writing_score: float
    jd_text: str
    markdown_resume: str
    parsed_resume: Dict[str, Any]
    jd_requirements: Dict[str, Any]
    ats_result: Dict[str, Any]
    parse_report: Dict[str, Any]
    coaching: Dict[str, Any]
    model_used: str
    created_at: str


def _to_json_str(obj: Any) -> str:
    if isinstance(obj, dict):
        data = obj
    elif hasattr(obj, "model_dump"):
        data = obj.model_dump()
    else:
        raise TypeError("Đối tượng phải là dict hoặc Pydantic BaseModel.")
    return json.dumps(data, ensure_ascii=False)


def init_db(db_path: Path = DEFAULT_DB_PATH) -> Path:
    """Khởi tạo tệp SQLite và 2 bảng cv_jd_analyses, llm_cache nếu chưa tồn tại."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(path))) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cv_jd_analyses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_name TEXT NOT NULL,
                    candidate_name TEXT NOT NULL DEFAULT '',
                    target_role TEXT NOT NULL DEFAULT '',
                    target_company TEXT NOT NULL DEFAULT '',
                    overall_score REAL NOT NULL DEFAULT 0.0,
                    match_level TEXT NOT NULL DEFAULT '',
                    keyword_match REAL,
                    skills_coverage REAL,
                    title_match REAL,
                    section_completeness REAL,
                    date_consistency REAL,
                    writing_score REAL NOT NULL DEFAULT 0.0,
                    jd_text TEXT NOT NULL DEFAULT '',
                    markdown_resume TEXT NOT NULL DEFAULT '',
                    parsed_resume_json TEXT NOT NULL,
                    jd_requirements_json TEXT NOT NULL,
                    ats_result_json TEXT NOT NULL,
                    parse_report_json TEXT NOT NULL,
                    coaching_json TEXT NOT NULL,
                    model_used TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS llm_cache (
                    cache_key TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    model_used TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
    return path


def get_cached_payload(cache_key: str, db_path: Path = DEFAULT_DB_PATH) -> Optional[Dict[str, Any]]:
    """Đọc dữ liệu parse đã cache theo khóa SHA-256 (không tự tạo DB nếu chưa có)."""
    path = Path(db_path)
    if not path.exists():
        return None
    try:
        with closing(sqlite3.connect(str(path))) as conn:
            row = conn.execute(
                "SELECT payload_json FROM llm_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
    except sqlite3.OperationalError:
        return None
    if row is None or not row[0]:
        return None
    return json.loads(row[0])


def set_cached_payload(
    cache_key: str,
    kind: str,
    payload: Dict[str, Any],
    model_used: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Lưu hoặc cập nhật cache kết quả parse CV/JD vào bảng llm_cache."""
    path = init_db(db_path)
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    payload_str = json.dumps(payload, ensure_ascii=False)
    with closing(sqlite3.connect(str(path))) as conn:
        with conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO llm_cache (cache_key, kind, payload_json, model_used, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (cache_key, kind, payload_str, model_used or "", created_at),
            )


def save_analysis(
    file_name: str,
    jd_text: str,
    markdown_resume: str,
    parsed_resume: ParsedResume,
    jd_requirements: JobRequirements,
    ats_result: ATSScoreResult,
    parse_report: ATSParseReport,
    coaching: CVCoachingResult,
    model_used: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Lưu kết quả một phiên đánh giá CV-JD vào SQLite và trả về ID bản ghi."""
    path = init_db(db_path)
    sub = ats_result.sub_scores
    candidate_name = (parsed_resume.personal_info.name or Path(file_name).stem or "").strip()
    target_role = (jd_requirements.role or "").strip()
    target_company = (jd_requirements.company or "").strip()
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")

    with closing(sqlite3.connect(str(path))) as conn:
        with conn:
            cur = conn.execute(
                """
                INSERT INTO cv_jd_analyses (
                    file_name, candidate_name, target_role, target_company,
                    overall_score, match_level, keyword_match, skills_coverage,
                    title_match, section_completeness, date_consistency, writing_score,
                    jd_text, markdown_resume, parsed_resume_json, jd_requirements_json,
                    ats_result_json, parse_report_json, coaching_json, model_used, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    file_name,
                    candidate_name,
                    target_role,
                    target_company,
                    float(ats_result.overall_score),
                    ats_result.match_level,
                    sub.keyword_match,
                    sub.skills_coverage,
                    sub.title_match,
                    sub.section_completeness,
                    sub.date_consistency,
                    float(ats_result.writing_quality.score),
                    jd_text or "",
                    markdown_resume or "",
                    _to_json_str(parsed_resume),
                    _to_json_str(jd_requirements),
                    _to_json_str(ats_result),
                    _to_json_str(parse_report),
                    _to_json_str(coaching),
                    model_used or "",
                    created_at,
                ),
            )
            return int(cur.lastrowid)


def list_analyses(limit: int = 30, db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    """Trả về danh sách tóm tắt các phiên đánh giá gần nhất (không tạo DB nếu chưa có)."""
    path = Path(db_path)
    if not path.exists():
        return []
    try:
        with closing(sqlite3.connect(str(path))) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT id, file_name, candidate_name, target_role, target_company,
                       overall_score, match_level, model_used, created_at
                FROM cv_jd_analyses
                ORDER BY id DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
    except sqlite3.OperationalError:
        return []

    return [
        {
            "id": int(row["id"]),
            "file_name": row["file_name"],
            "candidate_name": row["candidate_name"],
            "target_role": row["target_role"],
            "target_company": row["target_company"],
            "overall_score": float(row["overall_score"]),
            "match_level": row["match_level"],
            "model_used": row["model_used"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_analysis_by_id(record_id: int, db_path: Path = DEFAULT_DB_PATH) -> Optional[AnalysisRecord]:
    """Đọc toàn bộ chi tiết một phiên đánh giá theo ID."""
    path = Path(db_path)
    if not path.exists():
        return None
    try:
        with closing(sqlite3.connect(str(path))) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM cv_jd_analyses WHERE id = ?",
                (int(record_id),),
            ).fetchone()
    except sqlite3.OperationalError:
        return None

    if row is None:
        return None

    return AnalysisRecord(
        id=int(row["id"]),
        file_name=row["file_name"],
        candidate_name=row["candidate_name"],
        target_role=row["target_role"],
        target_company=row["target_company"],
        overall_score=float(row["overall_score"]),
        match_level=row["match_level"],
        keyword_match=row["keyword_match"],
        skills_coverage=row["skills_coverage"],
        title_match=row["title_match"],
        section_completeness=row["section_completeness"],
        date_consistency=row["date_consistency"],
        writing_score=float(row["writing_score"]),
        jd_text=row["jd_text"] or "",
        markdown_resume=row["markdown_resume"] or "",
        parsed_resume=json.loads(row["parsed_resume_json"]),
        jd_requirements=json.loads(row["jd_requirements_json"]),
        ats_result=json.loads(row["ats_result_json"]),
        parse_report=json.loads(row["parse_report_json"]),
        coaching=json.loads(row["coaching_json"]),
        model_used=row["model_used"] or "",
        created_at=row["created_at"],
    )


def delete_analysis(record_id: int, db_path: Path = DEFAULT_DB_PATH) -> bool:
    """Xóa một bản ghi đánh giá theo ID."""
    path = Path(db_path)
    if not path.exists():
        return False
    try:
        with closing(sqlite3.connect(str(path))) as conn:
            with conn:
                cur = conn.execute("DELETE FROM cv_jd_analyses WHERE id = ?", (int(record_id),))
                return cur.rowcount > 0
    except sqlite3.OperationalError:
        return False


def clear_analyses(db_path: Path = DEFAULT_DB_PATH) -> int:
    """Xóa toàn bộ lịch sử đánh giá trong SQLite."""
    path = Path(db_path)
    if not path.exists():
        return 0
    try:
        with closing(sqlite3.connect(str(path))) as conn:
            with conn:
                cur = conn.execute("DELETE FROM cv_jd_analyses")
                return int(cur.rowcount)
    except sqlite3.OperationalError:
        return 0
