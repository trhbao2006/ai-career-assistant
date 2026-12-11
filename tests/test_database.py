"""Kiểm thử tầng lưu trữ lịch sử CV-JD và cache kết quả parse LLM bằng SQLite."""

import json
import sqlite3
from pathlib import Path

from app import record_to_view_payload
from core.ats_scorer import evaluate_ats
from core.database import (
    clear_analyses,
    delete_analysis,
    get_analysis_by_id,
    get_cached_payload,
    list_analyses,
    save_analysis,
    set_cached_payload,
)
from core.schemas import (
    ATSParseReport,
    BulletRewriteSuggestion,
    CVCoachingResult,
    EducationItem,
    ExperienceItem,
    JobRequirements,
    ParseCheckItem,
    ParsedResume,
    PersonalInfo,
)


def test_read_missing_db_does_not_create_file(tmp_path: Path) -> None:
    db_file = tmp_path / "missing.db"
    assert list_analyses(db_path=db_file) == []
    assert get_analysis_by_id(1, db_path=db_file) is None
    assert get_cached_payload("resume_v2:abc", db_path=db_file) is None
    assert delete_analysis(1, db_path=db_file) is False
    assert clear_analyses(db_path=db_file) == 0
    assert not db_file.exists()


def test_llm_cache_roundtrip(tmp_path: Path) -> None:
    db_file = tmp_path / "cache.db"
    payload = {"role": "Data Analyst", "required_skills": ["SQL", "Python"]}
    set_cached_payload("jd_v3:123", "jd", payload, model_used="gemini-3.6-flash", db_path=db_file)
    loaded = get_cached_payload("jd_v3:123", db_path=db_file)
    assert loaded == payload
    assert get_cached_payload("jd_v3:not_found", db_path=db_file) is None


def test_save_list_get_and_delete_cv_jd_analysis(tmp_path: Path) -> None:
    db_file = tmp_path / "history.db"
    resume = ParsedResume(
        personal_info=PersonalInfo(name="Phạm Minh Tuấn", headline="Backend Developer", email="tuan@example.com"),
        summary="Xây dựng API với Python và FastAPI.",
        experience=[
            ExperienceItem(
                title="Backend Developer",
                company="TechVN",
                date_range="01/2023 - Hiện tại",
                bullets=["Tối ưu API FastAPI phục vụ 5000 người dùng với PostgreSQL."],
            )
        ],
        education=[EducationItem(school="ĐH Bách khoa", degree="CNTT", date_range="09/2018 - 06/2022")],
        skills=["Python", "FastAPI", "PostgreSQL"],
    )
    jd = JobRequirements(
        role="Backend Developer",
        company="FinTech",
        required_skills=["Python", "FastAPI", "PostgreSQL"],
        keywords=["Python", "FastAPI", "PostgreSQL", "Docker"],
    )
    ats = evaluate_ats(resume, jd)
    parse_rep = ATSParseReport(
        is_parseable=True,
        file_type="pdf",
        page_count=1,
        char_count=850,
        checks=[ParseCheckItem(check_id="text_layer", status="pass", message="OK")],
    )
    coaching = CVCoachingResult(
        improved_summary="Backend Developer chuyên Python, FastAPI và PostgreSQL xây dựng hệ thống API hiệu năng cao.",
        bullet_rewrites=[
            BulletRewriteSuggestion(
                location="Kinh nghiệm 1 (Backend Developer)",
                formula="Google XYZ",
                original_bullet="Tối ưu API FastAPI phục vụ 5000 người dùng với PostgreSQL.",
                improved_bullet="Giảm [điền số liệu: % độ trễ] khi phục vụ 5000 người dùng qua việc tối ưu API FastAPI và PostgreSQL.",
                metric_hint="% độ trễ giảm và số request/giây.",
                target_keywords=["FastAPI", "PostgreSQL"],
                reason="Bổ sung kết quả đo lường hiệu năng theo Google XYZ.",
            )
        ],
    )

    rec_id = save_analysis(
        file_name="tuan_backend.pdf",
        jd_text="Tuyển Backend Developer Python FastAPI PostgreSQL Docker",
        markdown_resume="# Phạm Minh Tuấn\n## Kinh nghiệm\n- Tối ưu API FastAPI",
        parsed_resume=resume,
        jd_requirements=jd,
        ats_result=ats,
        parse_report=parse_rep,
        coaching=coaching,
        model_used="gemini-3.6-flash",
        db_path=db_file,
    )

    items = list_analyses(limit=10, db_path=db_file)
    assert len(items) == 1
    assert items[0]["id"] == rec_id
    assert items[0]["target_role"] == "Backend Developer"

    loaded = get_analysis_by_id(rec_id, db_path=db_file)
    assert loaded is not None
    assert loaded.candidate_name == "Phạm Minh Tuấn"
    assert loaded.overall_score == ats.overall_score
    assert loaded.coaching["improved_summary"] == coaching.improved_summary
    assert len(loaded.coaching["bullet_rewrites"]) == 1
    assert loaded.parsed_resume["skills"] == ["Python", "FastAPI", "PostgreSQL"]

    assert delete_analysis(rec_id, db_path=db_file) is True
    assert list_analyses(db_path=db_file) == []


def test_legacy_db_record_with_dropped_fields_loads_cleanly(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy.db"
    resume = ParsedResume(
        personal_info=PersonalInfo(name="Lê Hoàng Nam", headline="Fresher Backend", email="nam@example.org"),
        summary="Phát triển API Java Spring Boot.",
        experience=[
            ExperienceItem(
                title="Intern",
                company="Corp",
                date_range="01/2024 - 05/2024",
                bullets=["Phát triển RESTful API bằng Java Spring Boot."],
            )
        ],
        education=[EducationItem(school="ĐH CNTT", degree="KTPM", date_range="09/2020 - 06/2024")],
        skills=["Java", "Spring Boot"],
    )
    jd = JobRequirements(role="Backend Engineer", required_skills=["Java", "Spring Boot"], keywords=["Java"])
    parse_rep = ATSParseReport(is_parseable=True, file_type="pdf", page_count=1, char_count=500, checks=[])

    # Lưu ban đầu bằng schema hiện tại, rồi ghi đè payload kiểu cũ vào SQLite
    rec_id = save_analysis(
        file_name="legacy_cv.pdf",
        jd_text="Tuyển Backend Engineer Java Spring Boot",
        markdown_resume="# Lê Hoàng Nam",
        parsed_resume=resume,
        jd_requirements=jd,
        ats_result=evaluate_ats(resume, jd),
        parse_report=parse_rep,
        coaching=CVCoachingResult(),
        db_path=db_file,
    )

    legacy_ats = {
        "overall_score": 42.0,
        "match_level": "Needs Improvement",
        "sub_scores": {
            "keyword_match": 25.0,
            "skills_coverage": 20.0,
            "title_match": 20.0,
            "section_completeness": 100.0,
            "date_consistency": 100.0,
        },
        "recommendations": ["Khuyến nghị cũ"],
        "writing_quality": {"score": 85.7, "total_bullets": 1, "quantified_bullets": 0, "issues": []},
    }
    legacy_coaching = {
        "verdict_summary": "Tổng quan cũ",
        "strengths": ["Java"],
        "weaknesses": ["Thiếu số liệu"],
        "score_explanation": "Giải thích cũ",
        "summary_feedback": "Góp ý tóm tắt cũ",
        "improved_summary": "Tóm tắt mới bám sát JD",
        "education_feedback": "Góp ý học vấn cũ",
        "priority_actions": [{"category": "Kỹ năng", "priority": "Cao", "action": "Thêm số liệu"}],
        "bullet_rewrites": [
            {
                "location": "Kinh nghiệm 1",
                "original_bullet": "Phát triển RESTful API bằng Java Spring Boot.",
                "improved_bullet": "Triển khai [điền số liệu: số API] RESTful API bằng Java Spring Boot.",
                "target_keywords": ["Java", "Spring Boot"],
                "reason": "Bổ sung số liệu",
            }
        ],
        "interview_focus_notes": ["Ôn tập System Design"],
    }

    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "UPDATE cv_jd_analyses SET ats_result_json = ?, coaching_json = ? WHERE id = ?",
            (json.dumps(legacy_ats, ensure_ascii=False), json.dumps(legacy_coaching, ensure_ascii=False), rec_id),
        )

    rec = get_analysis_by_id(rec_id, db_path=db_file)
    assert rec is not None
    view_payload = record_to_view_payload(rec)

    assert view_payload["ats_result"]["breakdown"]["jd_match_score"] is not None
    assert view_payload["ats_result"]["breakdown"]["ats_score"] == 100.0
    assert view_payload["ats_result"]["breakdown"]["content_score"] == 85.7
    assert set(view_payload["coaching"].keys()) == {"improved_summary", "bullet_rewrites"}
    assert view_payload["coaching"]["improved_summary"] == "Tóm tắt mới bám sát JD"
    assert len(view_payload["coaching"]["bullet_rewrites"]) == 1
    assert "Chuẩn bị cho vòng phỏng vấn" not in view_payload["report_markdown"]
