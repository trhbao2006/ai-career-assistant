"""Kiểm thử End-to-End cho toàn bộ luồng AI Career Assistant v2 và giao diện Streamlit."""

import io
import os
from collections import Counter
from pathlib import Path

import docx
import pytest
from streamlit.testing.v1 import AppTest

import app
from app import record_to_view_payload, run_cv_jd_evaluation
from core.database import get_analysis_by_id, list_analyses
from core.schemas import (
    ATSScoreResult,
    BulletRewriteSuggestion,
    CVCoachingResult,
    EducationItem,
    ExperienceItem,
    JobRequirements,
    ParsedResume,
    PersonalInfo,
    SkillAlias,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_PATH = ROOT_DIR / "app.py"
SAMPLE_PDF = Path(__file__).resolve().parent / "CV Test" / "CV_backend_1.pdf"

_TEST_BACKEND_JD = (
    "Vị trí: Backend Developer (Fresher - Junior)\n"
    "- Thành thạo Python (FastAPI/Django) hoặc Node.js / Java (Spring Boot).\n"
    "- Kinh nghiệm làm việc với cơ sở dữ liệu PostgreSQL / MySQL, Redis và thiết kế RESTful API.\n"
    "- Nắm vững Git, Docker, viết Unit Test và tối ưu hiệu năng truy vấn."
)

_TEST_ACCOUNTING_JD = (
    "Vị trí: Kế toán Tổng hợp\n"
    "- Thực hiện hạch toán chứng từ, kê khai thuế GTGT/TNDN và lập báo cáo tài chính định kỳ.\n"
    "- Thành thạo phần mềm kế toán MISA, Excel nâng cao và nắm vững chuẩn mực kế toán Việt Nam (VAS)."
)


class _MockE2ELLMClient:
    """LLM giả lập đếm số lượt gọi theo từng loại schema."""

    def __init__(self) -> None:
        self.calls: Counter = Counter()
        self.last_used_model = "mock-gemini-flash"

    def generate_structured(self, prompt, system_instruction, response_schema, temperature=0.1):
        self.calls[response_schema.__name__] += 1
        if response_schema is ParsedResume:
            return ParsedResume(
                personal_info=PersonalInfo(
                    name="Tran Van A",
                    headline="Back-end developer",
                    email="abcde@gmail.com",
                    phone="0123456789",
                ),
                summary="Phat trien backend voi Node.js, PostgreSQL va RESTful API.",
                experience=[
                    ExperienceItem(
                        title="Back-end developer",
                        company="Tech Studio",
                        date_range="01/2023 - Hien tai",
                        bullets=["Xay dung RESTful API voi FastAPI va PostgreSQL cho 5000 nguoi dung."],
                    )
                ],
                education=[EducationItem(school="DH Bach khoa", degree="CNTT", date_range="09/2018 - 06/2022")],
                skills=["Node.js", "Python", "PostgreSQL", "Docker"],
            )
        if response_schema is JobRequirements:
            return JobRequirements(
                role="Backend Developer",
                company="Sample Tech",
                required_skills=["Python", "PostgreSQL", "Docker"],
                preferred_skills=["Redis"],
                keywords=["Python", "FastAPI", "PostgreSQL", "Docker", "RESTful API", "Git"],
                skill_aliases=[SkillAlias(canonical="PostgreSQL", aliases=["Postgres"])],
            )
        if response_schema is CVCoachingResult:
            return CVCoachingResult(
                improved_summary="Backend Developer voi kinh nghiem Node.js, FastAPI, PostgreSQL va Docker.",
                bullet_rewrites=[
                    BulletRewriteSuggestion(
                        location="Kinh nghiem 1 (Back-end developer)",
                        formula="Google XYZ",
                        original_bullet="Xay dung RESTful API voi FastAPI va PostgreSQL cho 5000 nguoi dung.",
                        improved_bullet="Thiet ke va van hanh RESTful API bang FastAPI + PostgreSQL phuc vu 5000 nguoi dung, giam [dien so lieu: % thoi gian phan hoi].",
                        metric_hint="Ty le % giam thoi gian phan hoi API.",
                        target_keywords=["FastAPI", "PostgreSQL", "RESTful API"],
                        reason="Nhan manh hieu nang va ket qua do luong theo Google XYZ.",
                    )
                ],
            )
        raise AssertionError(f"Unexpected schema: {response_schema}")


def test_e2e_pipeline_pdf_with_mock_llm_and_cache(tmp_path: Path) -> None:
    assert SAMPLE_PDF.exists()
    db_file = tmp_path / "e2e.db"
    mock_llm = _MockE2ELLMClient()
    pdf_bytes = SAMPLE_PDF.read_bytes()
    jd_text = _TEST_BACKEND_JD

    res1 = run_cv_jd_evaluation(
        file_bytes=pdf_bytes,
        file_name=SAMPLE_PDF.name,
        jd_text=jd_text,
        db_path=db_file,
        llm_client=mock_llm,
        use_cache=True,
    )
    assert res1["ok"] is True
    assert res1["record_id"] is not None
    assert res1["ats_result"]["overall_score"] > 60.0
    assert "# Báo cáo Đánh giá CV theo Job Description" in res1["report_markdown"]
    assert mock_llm.calls["ParsedResume"] == 1
    assert mock_llm.calls["JobRequirements"] == 1
    assert mock_llm.calls["CVCoachingResult"] == 1

    # Kiểm tra đọc lại bản ghi từ SQLite và chuyển sang payload UI
    rec = get_analysis_by_id(res1["record_id"], db_path=db_file)
    assert rec is not None
    view_payload = record_to_view_payload(rec)
    assert view_payload["candidate_name"] == res1["candidate_name"]
    assert view_payload["ats_result"]["overall_score"] == res1["ats_result"]["overall_score"]

    # Chạy lại cùng CV + JD -> ParsedResume & JobRequirements phải dùng cache SQLite
    res2 = run_cv_jd_evaluation(
        file_bytes=pdf_bytes,
        file_name=SAMPLE_PDF.name,
        jd_text=jd_text,
        db_path=db_file,
        llm_client=mock_llm,
        use_cache=True,
    )
    assert res2["ok"] is True
    assert mock_llm.calls["ParsedResume"] == 1
    assert mock_llm.calls["JobRequirements"] == 1
    assert mock_llm.calls["CVCoachingResult"] == 2
    assert len(list_analyses(db_path=db_file)) == 2


def test_e2e_pipeline_docx_support(tmp_path: Path) -> None:
    doc = docx.Document()
    doc.add_heading("Lê Thị Lan", level=1)
    doc.add_paragraph("Kế toán Tổng hợp | lan@example.com | 0987654321")
    doc.add_heading("Kinh nghiệm", level=2)
    doc.add_paragraph("Hạch toán chứng từ trên MISA và lập báo cáo thuế cho 3 công ty con.", style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)

    db_file = tmp_path / "docx_e2e.db"
    mock_llm = _MockE2ELLMClient()
    res = run_cv_jd_evaluation(
        file_bytes=buf.getvalue(),
        file_name="ke_toan_lan.docx",
        jd_text=_TEST_ACCOUNTING_JD,
        db_path=db_file,
        llm_client=mock_llm,
        use_cache=False,
    )
    assert res["ok"] is True
    assert res["parse_report"]["file_type"] == "docx"


def test_e2e_guardrails_missing_jd_invalid_file_missing_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "guardrail.db"
    pdf_bytes = SAMPLE_PDF.read_bytes()

    # 1. Thiếu JD
    r_no_jd = run_cv_jd_evaluation(pdf_bytes, "cv.pdf", "  ", api_key="dummy-key", db_path=db_file)
    assert r_no_jd["ok"] is False

    # 2. Tệp CV hỏng
    r_bad_file = run_cv_jd_evaluation(
        b"not a valid pdf",
        "bad.pdf",
        _TEST_BACKEND_JD,
        api_key="dummy-key",
        db_path=db_file,
    )
    assert r_bad_file["ok"] is False

    # 3. Thiếu GEMINI_API_KEY
    monkeypatch.setenv("GEMINI_API_KEY", "")
    r_no_key = run_cv_jd_evaluation(
        pdf_bytes,
        "cv.pdf",
        _TEST_BACKEND_JD,
        api_key=None,
        db_path=db_file,
    )
    assert r_no_key["ok"] is False
    assert "GEMINI_API_KEY" in r_no_key["error"]
    assert not db_file.exists()


def test_streamlit_app_renders_landing_and_result_view(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    default_db = Path("data/career_assistant.db")
    existed_before = default_db.exists()
    mtime_before = default_db.stat().st_mtime if existed_before else None

    isolated_db = tmp_path / "ui_test.db"
    monkeypatch.setattr("app.DEFAULT_DB_PATH", isolated_db)
    monkeypatch.setattr("core.database.DEFAULT_DB_PATH", isolated_db)

    assert not hasattr(app, "BUILTIN_SAMPLE_JDS")
    assert not hasattr(app, "load_sample_jds")

    at = AppTest.from_file(str(APP_PATH), default_timeout=20)
    at.run()
    assert not at.exception
    assert len(at.title) == 1
    assert len(at.selectbox) == 0
    landing_md = "\n".join(el.value for el in at.markdown)
    assert "JD mẫu" not in landing_md

    # Kiểm tra render trạng thái sau khi đã đánh giá xong (3 Tabs + biểu đồ + nút tải)
    mock_llm = _MockE2ELLMClient()
    result = run_cv_jd_evaluation(
        file_bytes=SAMPLE_PDF.read_bytes(),
        file_name=SAMPLE_PDF.name,
        jd_text=_TEST_BACKEND_JD,
        db_path=isolated_db,
        llm_client=mock_llm,
    )
    assert result["ok"] is True

    at.session_state["active_payload"] = result
    at.run()
    assert not at.exception
    assert len(at.metric) >= 7

    rendered_md = "\n".join(el.value for el in at.markdown)
    assert "cv-preview-card" in rendered_md
    for removed_text in (
        "Chuẩn bị cho vòng phỏng vấn",
        "Bảng hành động ưu tiên",
        "Điểm mạnh thực tế",
        "Xem CV đã chuyển sang Markdown",
        "Xem JSON CV đã bóc tách",
        "Xem JSON yêu cầu JD đã trích xuất",
    ):
        assert removed_text not in rendered_md

    if not existed_before:
        assert not default_db.exists()
    else:
        assert default_db.stat().st_mtime == mtime_before


def test_legacy_saved_payload_backwards_compatible() -> None:
    legacy_ats = {
        "overall_score": 55.0,
        "match_level": "Needs Improvement",
        "sub_scores": {
            "keyword_match": 40.0,
            "skills_coverage": 50.0,
            "title_match": 20.0,
            "section_completeness": 100.0,
            "date_consistency": 100.0,
        },
        "recommendations": ["Khuyến nghị cũ"],
        "writing_quality": {"score": 85.0, "total_bullets": 4, "quantified_bullets": 1, "issues": []},
    }
    legacy_coaching = {
        "verdict_summary": "Tổng quan cũ",
        "strengths": ["Java"],
        "weaknesses": ["Thiếu số liệu"],
        "score_explanation": "Giải thích cũ",
        "priority_actions": [{"category": "Kỹ năng & Từ khóa", "priority": "Cao", "action": "Bổ sung kỹ năng"}],
        "bullet_rewrites": [
            {
                "location": "Dự án 1",
                "original_bullet": "Viết API",
                "improved_bullet": "Viết API đạt [điền số liệu]",
                "target_keywords": ["API"],
                "reason": "Thuyết phục hơn",
            }
        ],
        "interview_focus_notes": ["Ôn System Design"],
    }

    ats_obj = ATSScoreResult.model_validate(legacy_ats)
    coach_obj = CVCoachingResult.model_validate(legacy_coaching)
    assert ats_obj.sub_scores.writing_quality is None
    assert ats_obj.score_improvements == []
    assert set(coach_obj.model_dump().keys()) == {"improved_summary", "bullet_rewrites"}
    assert coach_obj.improved_summary == ""
    assert len(coach_obj.bullet_rewrites) == 1
    assert coach_obj.bullet_rewrites[0].metric_hint == ""
    assert coach_obj.bullet_rewrites[0].formula == "Google XYZ"


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM_TEST") != "true",
    reason="Chỉ chạy khi bật RUN_LIVE_LLM_TEST=true",
)
def test_e2e_live_gemini_optional(tmp_path: Path) -> None:
    db_file = tmp_path / "live_gemini.db"
    res = run_cv_jd_evaluation(
        file_bytes=SAMPLE_PDF.read_bytes(),
        file_name=SAMPLE_PDF.name,
        jd_text=_TEST_BACKEND_JD,
        db_path=db_file,
        use_cache=False,
    )
    assert res["ok"] is True, res.get("error")
    assert 0.0 < res["ats_result"]["overall_score"] <= 100.0
    assert set(res["coaching"].keys()) == {"improved_summary", "bullet_rewrites"}
    assert len(res["coaching"]["bullet_rewrites"]) >= 1
    print(
        f"\n[LIVE GEMINI] role={res['target_role']} | model={res['model_used']} | "
        f"score={res['ats_result']['overall_score']}/100 ({res['ats_result']['match_level']}) | "
        f"rewrites={len(res['coaching']['bullet_rewrites'])}"
    )
