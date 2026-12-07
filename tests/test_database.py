"""Kiểm thử tầng lưu trữ lịch sử CV-JD và cache LLM bằng SQLite."""

from pathlib import Path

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
    CVCoachingResult,
    EducationItem,
    ExperienceItem,
    JobRequirements,
    ParseCheckItem,
    ParsedResume,
    PersonalInfo,
    PriorityAction,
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
    set_cached_payload("jd_v2:123", "jd", payload, model_used="gemini-flash-latest", db_path=db_file)
    loaded = get_cached_payload("jd_v2:123", db_path=db_file)
    assert loaded == payload
    assert get_cached_payload("jd_v2:not_found", db_path=db_file) is None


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
        verdict_summary="Hồ sơ khớp tốt với vị trí Backend Developer.",
        strengths=["Thành thạo Python, FastAPI và PostgreSQL."],
        weaknesses=["Chưa có từ khóa Docker."],
        score_explanation="Điểm đạt cao nhờ khớp 3/4 từ khóa.",
        priority_actions=[PriorityAction(category="Kỹ năng & Từ khóa", priority="Cao", action="Bổ sung kinh nghiệm Docker.")],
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
        model_used="gemini-flash-latest",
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
    assert loaded.coaching["verdict_summary"] == coaching.verdict_summary
    assert loaded.parsed_resume["skills"] == ["Python", "FastAPI", "PostgreSQL"]

    assert delete_analysis(rec_id, db_path=db_file) is True
    assert list_analyses(db_path=db_file) == []
