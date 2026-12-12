"""Kiểm thử nghiệm thu (Acceptance Criteria) cho hệ thống phản hồi CV 3 lớp."""

import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from google.genai import types
from streamlit.testing.v1 import AppTest

from app import record_to_view_payload, run_cv_jd_evaluation
from core.ats_scorer import evaluate_ats
from core.cv_highlighter import build_cv_highlight_report, render_cv_highlight_html
from core.database import get_analysis_by_id, save_analysis
from core.llm_advisor import format_coaching_markdown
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
    ProjectItem,
    WritingQualityReport,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_PATH = ROOT_DIR / "app.py"
SAMPLE_PDF = Path(__file__).resolve().parent / "CV Test" / "CV_backend_1.pdf"


def _sample_cv_from_backend_1_structure() -> ParsedResume:
    long_bullet = "Tham gia thiết kế và vận hành hệ thống microservices bằng Node.js cùng Redis Queue " + ("mở rộng " * 38)
    return ParsedResume(
        personal_info=PersonalInfo(
            name="Tran Van A",
            headline="Back-end developer",
            email="abcde@gmail.com",
            phone="0123456789",
            location="Hanoi",
        ),
        summary="Tôi đang tìm kiếm một môi trường ổn định để phát triển chuyên môn back-end.",
        experience=[
            ExperienceItem(
                title="Back-end developer",
                company="CoreStack Solutions",
                date_range="08/2021 - Nay",
                bullets=[
                    "Phát triển hệ thống quản lý đơn hàng xử lý trung bình 10.000 request/ngày.",
                    "Thiết kế và triển khai RESTful API, có kiểm thử bằng Postman và Jest.",
                ],
            ),
            ExperienceItem(
                title="Junior Back-end Developer",
                company="Bitverse Technologies",
                date_range="Jun 2019 - Jul 2021",
                bullets=[long_bullet],
            ),
        ],
        projects=[
            ProjectItem(
                name="Warehouse Management",
                role="Developer",
                date_range="2019",
                bullets=["Xây dựng hệ thống quản lý kho hàng sử dụng Node.js và MongoDB."],
            )
        ],
        education=[
            EducationItem(
                school="Đại học Công nghệ Đông Á",
                degree="Kỹ thuật phần mềm",
                date_range="2015 - 2019",
                details="GPA: 3.3 / 4.0",
            )
        ],
        skills=["Node.js", "Express.js", "MongoDB", "Redis", "PostgreSQL"],
    )


def _sample_jd() -> JobRequirements:
    return JobRequirements(
        role="Backend Developer",
        company="TechCorp",
        required_skills=["Python", "PostgreSQL", "Docker", "RESTful API"],
        preferred_skills=["Redis"],
        keywords=["Backend Developer", "Python", "PostgreSQL", "Docker", "RESTful API", "Unit Test"],
    )


def test_ac_layer1_breakdown_and_score_improvements() -> None:
    resume = _sample_cv_from_backend_1_structure()
    jd = _sample_jd()

    res1 = evaluate_ats(resume, jd)
    res2 = evaluate_ats(resume, jd)

    # Tính tất định: chạy lặp lại cho kết quả giống hệt nhau
    assert res1.model_dump() == res2.model_dump()

    # Tách rõ 3 điểm thành phần: ATS, Nội dung, Khớp JD
    assert res1.breakdown.jd_match_score is not None
    assert res1.breakdown.ats_score is not None
    assert res1.breakdown.content_score is not None
    assert 0.0 <= res1.breakdown.jd_match_score <= 100.0
    assert 0.0 <= res1.breakdown.ats_score <= 100.0
    assert res1.breakdown.content_score == res1.writing_quality.score

    # Dự báo mức tăng điểm (+X.X điểm) gắn với Lớp 1 và không cộng đúp
    assert len(res1.score_improvements) >= 3
    total_gain = sum(item.estimated_gain for item in res1.score_improvements)
    assert abs(total_gain - (100.0 - res1.overall_score)) <= 0.5


def test_ac_layer2_cv_preview_highlights_match_deterministic_issues() -> None:
    resume = _sample_cv_from_backend_1_structure()
    jd = _sample_jd()
    ats = evaluate_ats(resume, jd)
    parse_rep = ATSParseReport(
        is_parseable=True,
        file_type="pdf",
        page_count=2,
        char_count=2500,
        has_two_columns=True,
        checks=[ParseCheckItem(check_id="layout_complexity", status="warn", message="Bố cục 2 cột.")],
    )

    highlight_report = build_cv_highlight_report(resume, ats.writing_quality, parse_rep)
    assert highlight_report.total_issues == len(ats.writing_quality.issues)
    assert highlight_report.matched_issues == len(ats.writing_quality.issues)
    assert highlight_report.unmatched_issues == []
    assert highlight_report.category_counts["too_long"] >= 1
    assert highlight_report.category_counts["missing_metric"] >= 2
    assert highlight_report.category_counts["format_issue"] >= 2

    html_preview = render_cv_highlight_html(highlight_report)
    assert "hl-too-long" in html_preview
    assert "hl-missing-metric" in html_preview
    assert "hl-format-issue" in html_preview


def test_ac_layer3_rewrite_schema_formulas_and_summary() -> None:
    assert set(CVCoachingResult.model_fields.keys()) == {"improved_summary", "bullet_rewrites"}
    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=CVCoachingResult,
    )
    assert cfg.response_schema is CVCoachingResult

    coaching = CVCoachingResult(
        improved_summary="Backend Developer với kinh nghiệm Node.js, MongoDB và tối ưu RESTful API.",
        bullet_rewrites=[
            BulletRewriteSuggestion(
                location="Kinh nghiệm 1 (Back-end developer)",
                formula="Google XYZ",
                original_bullet="Thiết kế và triển khai RESTful API, có kiểm thử bằng Postman và Jest.",
                improved_bullet=(
                    "Đã đạt được độ phủ kiểm thử [điền số liệu: % test coverage], "
                    "thông qua việc thiết kế [điền số liệu: số API] RESTful API kèm kiểm thử tự động Postman và Jest."
                ),
                metric_hint="Số lượng API đã triển khai và tỷ lệ % test coverage.",
                target_keywords=["RESTful API", "Unit Test"],
                reason="Áp dụng chuẩn Google XYZ và bổ sung gợi ý đo lường.",
            ),
            BulletRewriteSuggestion(
                location="Dự án 1 (Warehouse Management)",
                formula="STAR",
                original_bullet="Xây dựng hệ thống quản lý kho hàng sử dụng Node.js và MongoDB.",
                improved_bullet=(
                    "Để giải quyết bài toán theo dõi tồn kho (S/T), xây dựng backend Node.js + MongoDB (A), "
                    "giúp xử lý [điền số liệu: số đơn hàng/ngày] và giảm [điền số liệu: % thời gian kiểm kê] (R)."
                ),
                metric_hint="Số đơn hàng xử lý hoặc % thời gian kiểm kê giảm được.",
                target_keywords=["Node.js", "MongoDB"],
                reason="Áp dụng chuẩn STAR rõ ràng theo dữ liệu thật.",
            ),
        ],
    )
    assert coaching.bullet_rewrites[0].formula == "Google XYZ"
    assert coaching.bullet_rewrites[1].formula == "STAR"
    assert coaching.improved_summary != ""


def test_ac_removed_extra_and_duplicate_outputs_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    isolated_db = tmp_path / "ac_ui.db"
    monkeypatch.setattr("app.DEFAULT_DB_PATH", isolated_db)
    monkeypatch.setattr("core.database.DEFAULT_DB_PATH", isolated_db)

    class _ACMockLLM:
        last_used_model = "mock-gemini"

        def generate_structured(self, prompt, system_instruction, response_schema, temperature=0.1):
            if response_schema is ParsedResume:
                return _sample_cv_from_backend_1_structure()
            if response_schema is JobRequirements:
                return _sample_jd()
            if response_schema is CVCoachingResult:
                return CVCoachingResult(
                    improved_summary="Backend Developer giàu kinh nghiệm Node.js và Redis.",
                    bullet_rewrites=[
                        BulletRewriteSuggestion(
                            location="Kinh nghiệm 1",
                            formula="Google XYZ",
                            original_bullet="Thiết kế và triển khai RESTful API, có kiểm thử bằng Postman và Jest.",
                            improved_bullet="Đã đạt được [điền số liệu: % test coverage] bằng việc triển khai RESTful API với Jest.",
                            metric_hint="Số lượng API và % test coverage.",
                            target_keywords=["RESTful API"],
                            reason="Chuẩn Google XYZ.",
                        )
                    ],
                )
            raise AssertionError(f"Unexpected schema: {response_schema}")

    pdf_bytes = SAMPLE_PDF.read_bytes()
    result = run_cv_jd_evaluation(
        file_bytes=pdf_bytes,
        file_name=SAMPLE_PDF.name,
        jd_text=(
            "Vị trí: Backend Developer\n"
            "- Thành thạo Python, PostgreSQL, Docker và thiết kế RESTful API.\n"
            "- Kinh nghiệm viết Unit Test và tối ưu truy vấn."
        ),
        db_path=isolated_db,
        llm_client=_ACMockLLM(),
    )
    assert result["ok"] is True

    dropped_fields = {
        "interview_focus_notes",
        "priority_actions",
        "verdict_summary",
        "score_explanation",
        "strengths",
        "weaknesses",
        "summary_feedback",
        "education_feedback",
    }
    assert not (dropped_fields & set(result["coaching"].keys()))

    md = result["report_markdown"]
    assert "## 1. Điểm thành phần (Breakdown Score)" in md
    assert "## 2. Đánh dấu lỗi từng dòng trên CV (Line-by-line Issues)" in md
    assert "## 3. Gợi ý viết lại (AI Rewrite - STAR / Google XYZ)" in md

    at = AppTest.from_file(str(APP_PATH), default_timeout=20)
    at.session_state["active_payload"] = result
    at.run()
    assert not at.exception

    all_ui_text = "\n".join(el.value for el in at.markdown) + "\n" + "\n".join(el.label for el in at.tabs)
    for forbidden_ui in (
        "Chuẩn bị cho vòng phỏng vấn",
        "Bảng hành động ưu tiên",
        "Nhận định tổng quan",
        "Điểm mạnh thực tế",
        "Điểm yếu & Khoảng trống cần bù",
        "Nhận xét Học vấn",
        "Xem CV đã chuyển sang Markdown",
        "Xem JSON CV đã bóc tách",
        "Xem JSON yêu cầu JD đã trích xuất",
    ):
        assert forbidden_ui not in all_ui_text


def test_ac_legacy_sqlite_compatibility_without_mutating_user_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_db = ROOT_DIR / "data" / "career_assistant.db"
    existed_before = real_db.exists()
    mtime_before = real_db.stat().st_mtime if existed_before else None

    copy_db = tmp_path / "legacy_copy.db"
    if existed_before:
        shutil.copy2(real_db, copy_db)
    else:
        resume = _sample_cv_from_backend_1_structure()
        jd = _sample_jd()
        parse_rep = ATSParseReport(is_parseable=True, file_type="pdf", page_count=1, char_count=800, checks=[])
        rec_id = save_analysis(
            file_name="legacy_fixture.pdf",
            jd_text="Backend Developer Python PostgreSQL",
            markdown_resume="# Tran Van A",
            parsed_resume=resume,
            jd_requirements=jd,
            ats_result=evaluate_ats(resume, jd),
            parse_report=parse_rep,
            coaching=CVCoachingResult(),
            db_path=copy_db,
        )
        legacy_coaching = {
            "verdict_summary": "Cũ",
            "priority_actions": [{"category": "Kỹ năng", "priority": "Cao", "action": "Cũ"}],
            "interview_focus_notes": ["Cũ"],
            "improved_summary": "Tóm tắt mẫu",
            "bullet_rewrites": [],
        }
        with sqlite3.connect(str(copy_db)) as conn:
            conn.execute(
                "UPDATE cv_jd_analyses SET coaching_json = ? WHERE id = ?",
                (json.dumps(legacy_coaching, ensure_ascii=False), rec_id),
            )

    rec = get_analysis_by_id(1, db_path=copy_db)
    assert rec is not None
    payload = record_to_view_payload(rec)
    assert payload["ats_result"]["breakdown"]["jd_match_score"] is not None
    assert set(payload["coaching"].keys()) == {"improved_summary", "bullet_rewrites"}

    parsed_resume = ParsedResume.model_validate(payload["parsed_resume"])
    writing_rep = WritingQualityReport.model_validate(payload["ats_result"]["writing_quality"])
    parse_rep = ATSParseReport.model_validate(payload["parse_report"])
    hl_report = build_cv_highlight_report(parsed_resume, writing_rep, parse_rep)
    assert "cv-preview-card" in render_cv_highlight_html(hl_report)

    md_text = format_coaching_markdown(
        file_name=rec.file_name,
        resume=parsed_resume,
        jd=JobRequirements.model_validate(payload["jd_requirements"]),
        ats_result=evaluate_ats(parsed_resume, JobRequirements.model_validate(payload["jd_requirements"])),
        parse_report=parse_rep,
        coaching=CVCoachingResult.model_validate(payload["coaching"]),
    )
    assert "## 1. Điểm thành phần (Breakdown Score)" in md_text

    monkeypatch.setattr("app.DEFAULT_DB_PATH", copy_db)
    monkeypatch.setattr("core.database.DEFAULT_DB_PATH", copy_db)
    at = AppTest.from_file(str(APP_PATH), default_timeout=20)
    at.session_state["active_payload"] = payload
    at.run()
    assert not at.exception

    if existed_before:
        assert real_db.stat().st_mtime == mtime_before
    else:
        assert not real_db.exists()
