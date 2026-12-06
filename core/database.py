"""Tầng lưu trữ lịch sử phân tích CV bằng SQLite (chỉ dùng thư viện chuẩn)."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional


DEFAULT_DB_PATH = Path("data/analysis_history.db")


@dataclass
class AnalysisRecord:
    id: int
    file_name: str
    candidate_name: str
    detected_domain: str
    is_cross_domain: bool
    total_score: float
    foundation_score: float
    it_readiness_score: float
    match_level: str
    used_experience_fallback: bool
    has_jd: bool
    advice_mode: str
    json_resume: Dict[str, Any]
    markdown_resume: str
    advice_data: Optional[Dict[str, Any]]
    created_at: str


def _get_field(obj: Any, name: str, default: Any = None) -> Any:
    """Đọc thuộc tính từ dataclass/object hoặc dictionary."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _serialize_advice(advice_result: Optional[Any]) -> Optional[str]:
    """Chuyển kết quả tư vấn AI (Pydantic hoặc dict) sang chuỗi JSON."""
    if advice_result is None:
        return None
    if isinstance(advice_result, dict):
        data = advice_result
    elif hasattr(advice_result, "model_dump"):
        data = advice_result.model_dump()
    elif hasattr(advice_result, "dict"):
        data = advice_result.dict()
    else:
        raise TypeError("advice_result phai la dict hoac Pydantic BaseModel")
    return json.dumps(data, ensure_ascii=False)


def init_db(db_path: Path = DEFAULT_DB_PATH) -> Path:
    """Khởi tạo tệp SQLite và bảng analysis_history nếu chưa tồn tại."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(path))) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS analysis_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_name TEXT NOT NULL,
                    candidate_name TEXT NOT NULL DEFAULT '',
                    detected_domain TEXT NOT NULL DEFAULT 'it',
                    is_cross_domain INTEGER NOT NULL DEFAULT 0,
                    total_score REAL NOT NULL DEFAULT 0.0,
                    foundation_score REAL NOT NULL DEFAULT 0.0,
                    it_readiness_score REAL NOT NULL DEFAULT 0.0,
                    match_level TEXT NOT NULL DEFAULT '',
                    used_experience_fallback INTEGER NOT NULL DEFAULT 0,
                    has_jd INTEGER NOT NULL DEFAULT 0,
                    advice_mode TEXT NOT NULL DEFAULT 'it',
                    json_resume TEXT NOT NULL,
                    markdown_resume TEXT NOT NULL DEFAULT '',
                    advice_data TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
    return path


def save_analysis(
    file_name: str,
    candidate_name: str,
    ats_result: Any,
    json_resume: Dict[str, Any],
    markdown_resume: str = "",
    advice_result: Optional[Any] = None,
    has_jd: bool = False,
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Lưu kết quả phân tích CV vào SQLite và trả về ID bản ghi."""
    path = init_db(db_path)
    detected_domain = str(_get_field(ats_result, "detected_domain", "it") or "it")
    is_cross = bool(_get_field(ats_result, "is_cross_domain", False))
    total_score = float(_get_field(ats_result, "total_score", 0.0) or 0.0)
    foundation_score = float(_get_field(ats_result, "foundation_score", 0.0) or 0.0)
    it_readiness_score = float(_get_field(ats_result, "it_readiness_score", 0.0) or 0.0)
    match_level = str(_get_field(ats_result, "match_level", "") or "")
    used_fallback = bool(_get_field(ats_result, "used_experience_fallback", False))

    advice_mode = "cross_domain" if is_cross else "it"
    json_str = json.dumps(json_resume or {}, ensure_ascii=False)
    advice_str = _serialize_advice(advice_result)
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")

    with closing(sqlite3.connect(str(path))) as conn:
        with conn:
            cur = conn.execute(
                """
                INSERT INTO analysis_history (
                    file_name, candidate_name, detected_domain, is_cross_domain,
                    total_score, foundation_score, it_readiness_score, match_level,
                    used_experience_fallback, has_jd, advice_mode,
                    json_resume, markdown_resume, advice_data, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    file_name,
                    candidate_name or "",
                    detected_domain,
                    int(is_cross),
                    total_score,
                    foundation_score,
                    it_readiness_score,
                    match_level,
                    int(used_fallback),
                    int(bool(has_jd)),
                    advice_mode,
                    json_str,
                    markdown_resume or "",
                    advice_str,
                    created_at,
                ),
            )
            return int(cur.lastrowid)


def list_analyses(limit: int = 30, db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    """Trả về danh sách tóm tắt các phiên phân tích gần nhất (không tự tạo tệp DB nếu chưa có)."""
    path = Path(db_path)
    if not path.exists():
        return []

    with closing(sqlite3.connect(str(path))) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, file_name, candidate_name, detected_domain, is_cross_domain,
                   total_score, foundation_score, it_readiness_score, match_level,
                   used_experience_fallback, has_jd, advice_mode, created_at
            FROM analysis_history
            ORDER BY id DESC
            LIMIT ?
            """,
            (max(1, int(limit)),),
        ).fetchall()

    return [
        {
            "id": row["id"],
            "file_name": row["file_name"],
            "candidate_name": row["candidate_name"],
            "detected_domain": row["detected_domain"],
            "is_cross_domain": bool(row["is_cross_domain"]),
            "total_score": float(row["total_score"]),
            "foundation_score": float(row["foundation_score"]),
            "it_readiness_score": float(row["it_readiness_score"]),
            "match_level": row["match_level"],
            "used_experience_fallback": bool(row["used_experience_fallback"]),
            "has_jd": bool(row["has_jd"]),
            "advice_mode": row["advice_mode"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_analysis_by_id(record_id: int, db_path: Path = DEFAULT_DB_PATH) -> Optional[AnalysisRecord]:
    """Đọc chi tiết một phiên phân tích theo ID."""
    path = Path(db_path)
    if not path.exists():
        return None

    with closing(sqlite3.connect(str(path))) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM analysis_history WHERE id = ?",
            (int(record_id),),
        ).fetchone()

    if row is None:
        return None

    return AnalysisRecord(
        id=int(row["id"]),
        file_name=row["file_name"],
        candidate_name=row["candidate_name"],
        detected_domain=row["detected_domain"],
        is_cross_domain=bool(row["is_cross_domain"]),
        total_score=float(row["total_score"]),
        foundation_score=float(row["foundation_score"]),
        it_readiness_score=float(row["it_readiness_score"]),
        match_level=row["match_level"],
        used_experience_fallback=bool(row["used_experience_fallback"]),
        has_jd=bool(row["has_jd"]),
        advice_mode=row["advice_mode"],
        json_resume=json.loads(row["json_resume"]) if row["json_resume"] else {},
        markdown_resume=row["markdown_resume"] or "",
        advice_data=json.loads(row["advice_data"]) if row["advice_data"] else None,
        created_at=row["created_at"],
    )


def delete_analysis(record_id: int, db_path: Path = DEFAULT_DB_PATH) -> bool:
    """Xóa một bản ghi lịch sử theo ID, trả về True nếu xóa thành công."""
    path = Path(db_path)
    if not path.exists():
        return False

    with closing(sqlite3.connect(str(path))) as conn:
        with conn:
            cur = conn.execute("DELETE FROM analysis_history WHERE id = ?", (int(record_id),))
            return cur.rowcount > 0


def clear_analyses(db_path: Path = DEFAULT_DB_PATH) -> int:
    """Xóa toàn bộ bản ghi lịch sử và trả về số dòng đã xóa."""
    path = Path(db_path)
    if not path.exists():
        return 0

    with closing(sqlite3.connect(str(path))) as conn:
        with conn:
            cur = conn.execute("DELETE FROM analysis_history")
            return int(cur.rowcount)
