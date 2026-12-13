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
from core.ats_scorer import evaluate_ats
from core.database import get_analysis_by_id, list_analyses
from core.schemas import (
    ATSParseReport,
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
from tests.pdf_fixtures import load_sample_cv_pdf

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_PATH = ROOT_DIR / "app.py"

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
    db_file = tmp_path / "e2e.db"
    mock_llm = _MockE2ELLMClient()
    pdf_bytes, pdf_name = load_sample_cv_pdf()
    jd_text = _TEST_BACKEND_JD

    res1 = run_cv_jd_evaluation(
        file_bytes=pdf_bytes,
        file_name=pdf_name,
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
        file_name=pdf_name,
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
    pdf_bytes, _ = load_sample_cv_pdf()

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
    pdf_bytes, pdf_name = load_sample_cv_pdf()
    result = run_cv_jd_evaluation(
        file_bytes=pdf_bytes,
        file_name=pdf_name,
        jd_text=_TEST_BACKEND_JD,
        db_path=isolated_db,
        llm_client=mock_llm,
    )
    assert result["ok"] is True

    at.session_state["active_payload"] = result
    at.run()
    assert not at.exception
    assert len(at.metric) >= 7
    subheader_texts = [el.value for el in at.subheader]
    assert "3 nhóm điểm" in subheader_texts
    assert "6 trụ cột ATS" in subheader_texts

    rendered_md = "\n".join(el.value for el in at.markdown)
    assert "cv-preview-card" in rendered_md
    assert "roadmap-table" in rendered_md
    assert "Kiểm tra đọc file" not in rendered_md
    assert "[Google XYZ]" not in rendered_md
    assert "[STAR]" not in rendered_md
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


def test_breakdown_static_horizontal_charts_spec() -> None:
    sample_rows = [
        {"label": "Từ khóa", "full_name": "Khớp từ khóa (40%)", "score": 75.0},
        {"label": "Kỹ năng", "full_name": "Độ phủ kỹ năng (20%)", "score": 80.0},
        {"label": "Chức danh", "full_name": "Khớp chức danh (15%)", "score": 50.0},
        {"label": "Cấu trúc", "full_name": "Đầy đủ cấu trúc (10%)", "score": 100.0},
        {"label": "Ngày tháng", "full_name": "Đồng nhất ngày tháng (5%)", "score": 100.0},
        {"label": "Hành văn", "full_name": "Hành văn & Số liệu (10%)", "score": 65.0},
    ]
    chart = app._build_static_score_chart(sample_rows, padding_inner=0.32)
    spec = chart.to_dict()

    assert "params" not in spec
    assert spec["height"] == 250
    assert spec["usermeta"] == {"embedOptions": {"actions": False}}
    assert all(len(r["label"]) <= 10 for r in sample_rows)

    for layer in spec["layer"]:
        enc = layer["encoding"]
        x_axis = enc["x"]["axis"]
        y_axis = enc["y"]["axis"]
        assert x_axis["labelAngle"] == 0
        assert x_axis["title"] is None
        assert y_axis["title"] is None
        assert enc["y"]["scale"]["domain"] == [0, 100]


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


def test_format_score_step_summary() -> None:
    before = {
        "overall_score": 40.0,
        "breakdown": {"jd_match_score": 25.0, "ats_score": 86.7, "content_score": 60.0},
    }
    after = {
        "overall_score": 50.0,
        "breakdown": {"jd_match_score": 38.3, "ats_score": 86.7, "content_score": 65.0},
    }
    msg_up = app._format_score_step_summary("Vừa áp dụng #1", before, after)
    assert "Tổng 40.0 -> 50.0 (+10.0 điểm)" in msg_up
    assert "Khớp JD +13.3" in msg_up
    assert "Nội dung +5.0" in msg_up
    assert "ATS" not in msg_up

    msg_placeholder = app._format_score_step_summary(
        "Vừa áp dụng #2",
        before,
        dict(before),
        unfilled_placeholder=True,
    )
    assert "[điền số liệu: ...]" in msg_placeholder
    assert "40.0/100" in msg_placeholder

    msg_same = app._format_score_step_summary(
        "Vừa áp dụng #3",
        before,
        dict(before),
        unfilled_placeholder=False,
    )
    assert "Điểm tổng giữ nguyên" in msg_same
    assert "40.0/100" in msg_same


def test_streamlit_interactive_editor_apply_undo_and_save(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    isolated_db = tmp_path / "editor_ui.db"
    monkeypatch.setattr("app.DEFAULT_DB_PATH", isolated_db)
    monkeypatch.setattr("core.database.DEFAULT_DB_PATH", isolated_db)

    mock_llm = _MockE2ELLMClient()
    pdf_bytes, pdf_name = load_sample_cv_pdf()
    result = run_cv_jd_evaluation(
        file_bytes=pdf_bytes,
        file_name=pdf_name,
        jd_text=_TEST_BACKEND_JD,
        db_path=isolated_db,
        llm_client=mock_llm,
    )
    assert result["ok"] is True
    base_score = float(result["ats_result"]["overall_score"])

    at = AppTest.from_file(str(APP_PATH), default_timeout=20)
    at.session_state["active_payload"] = result
    at.run()
    assert not at.exception
    assert len(at.tabs) == 3
    assert "2. Lỗi & Sửa CV" in [t.label for t in at.tabs]
    preview_md = "\n".join(el.value for el in at.markdown)
    assert "hl-badge" in preview_md
    assert ">#1<" in preview_md
    assert ".st-key-sticky_score_bar" in preview_md
    assert "position: sticky" in preview_md
    assert "**#1 " in preview_md
    for removed_prefix in ("[Lớp 1", "[Lớp 2", "[Lớp 3"):
        assert removed_prefix not in preview_md
    assert preview_md.count("*Gốc:*") == len(result["coaching"]["bullet_rewrites"])

    bullet_area = next(
        ta for ta in at.text_area
        if str(ta.key).endswith("_rewrite_bullet_1")
    )
    bullet_area.set_value(
        "Thiet ke RESTful API bang FastAPI + PostgreSQL + Docker + Git + Redis cho 5000 nguoi dung, giam 35% thoi gian phan hoi."
    )
    apply_btn = next(
        btn for btn in at.button
        if str(btn.key).endswith("_rewrite_bullet_1") and "btn_apply_" in str(btn.key)
    )
    apply_btn.click()
    at.run()
    assert not at.exception

    new_score_text = at.metric[0].value
    new_score = float(str(new_score_text).split("/")[0].strip())
    assert new_score > base_score
    toast_texts = "\n".join(str(t.value) for t in at.toast)
    assert "Vừa áp dụng #" in toast_texts
    caption_texts = "\n".join(str(c.value) for c in at.caption)
    assert "Bản nháp đã sửa" in caption_texts
    assert "Vừa áp dụng #" in caption_texts

    save_btn = next(btn for btn in at.button if str(btn.key).startswith("btn_save_draft_"))
    save_btn.click()
    at.run()
    assert not at.exception

    rows = list_analyses(db_path=isolated_db)
    assert len(rows) == 2
    saved_edited = next(r for r in rows if "(Da sua)" in r["file_name"])
    saved_orig = next(r for r in rows if "(Da sua)" not in r["file_name"])
    assert saved_edited["overall_score"] > saved_orig["overall_score"]
    assert saved_orig["overall_score"] == base_score

    undo_btn = next(btn for btn in at.button if str(btn.key).startswith("btn_undo_"))
    undo_btn.click()
    at.run()
    assert not at.exception
    undo_toasts = "\n".join(str(t.value) for t in at.toast)
    assert "Vừa hoàn tác" in undo_toasts
    reverted_score = float(str(at.metric[0].value).split("/")[0].strip())
    assert reverted_score == base_score


def test_streamlit_tab2_has_no_language_mismatch_warning_and_separate_scroll_panes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    isolated_db = tmp_path / "tab2_scroll_ui.db"
    monkeypatch.setattr("app.DEFAULT_DB_PATH", isolated_db)
    monkeypatch.setattr("core.database.DEFAULT_DB_PATH", isolated_db)

    en_resume = ParsedResume(
        personal_info=PersonalInfo(
            name="Le Van Minh",
            headline="Java Developer Intern",
            email="minh@example.com",
        ),
        summary=(
            "IT student with knowledge of ReactJS, Java Spring, and MySQL. "
            "Experienced in developing basic front-end interfaces and backend APIs."
        ),
        experience=[
            ExperienceItem(
                title="Java Intern",
                company="SoftTech",
                date_range="06/2023 - 12/2023",
                bullets=["Built RESTful APIs with Java Spring Boot and MySQL for web apps."],
            )
        ],
        education=[EducationItem(school="HCMUT", degree="IT", date_range="09/2020 - 06/2024")],
        skills=["Java", "Spring Boot", "ReactJS", "MySQL"],
    )
    jd_req = JobRequirements(
        role="Java Developer Intern",
        required_skills=["Java", "Spring Boot", "MySQL"],
        keywords=["Java", "Spring Boot", "MySQL", "RESTful API"],
    )
    ats_res = evaluate_ats(en_resume, jd_req)
    parse_rep = ATSParseReport(is_parseable=True, file_type="pdf", page_count=1, char_count=900, checks=[])
    mismatched_coaching = CVCoachingResult(
        improved_summary="Java Developer Intern có kinh nghiệm thực tế trong việc phát triển backend và frontend.",
        bullet_rewrites=[],
    )
    payload = {
        "ok": True,
        "record_id": None,
        "file_name": "cv_en.pdf",
        "candidate_name": "Le Van Minh",
        "target_role": "Java Developer Intern",
        "target_company": "",
        "model_used": "mock-gemini",
        "jd_text": _TEST_BACKEND_JD,
        "markdown_resume": "# Le Van Minh",
        "parsed_resume": en_resume.model_dump(),
        "jd_requirements": jd_req.model_dump(),
        "ats_result": ats_res.model_dump(),
        "parse_report": parse_rep.model_dump(),
        "coaching": mismatched_coaching.model_dump(),
        "report_markdown": "# Report",
        "created_at": "",
    }

    at = AppTest.from_file(str(APP_PATH), default_timeout=20)
    at.session_state["active_payload"] = payload
    at.run()
    assert not at.exception

    warning_texts = "\n".join(str(w.value) for w in at.warning)
    assert "Lệch ngôn ngữ" not in warning_texts
    assert not any(str(btn.key).startswith("btn_regen_lang_") for btn in at.button)

    def _iter_nodes(node):
        yield node
        for child in getattr(node, "children", {}).values():
            yield from _iter_nodes(child)

    block_keys = [
        str(getattr(n, "key", "") or "")
        for n in _iter_nodes(at._tree[0])
    ]
    assert any(k.startswith("tab2_actions_scroll_") for k in block_keys)
    assert any(k.startswith("tab2_preview_scroll_") for k in block_keys)


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM_TEST") != "true",
    reason="Chỉ chạy khi bật RUN_LIVE_LLM_TEST=true",
)
def test_e2e_live_gemini_optional(tmp_path: Path) -> None:
    db_file = tmp_path / "live_gemini.db"
    pdf_bytes, pdf_name = load_sample_cv_pdf()
    res = run_cv_jd_evaluation(
        file_bytes=pdf_bytes,
        file_name=pdf_name,
        jd_text=_TEST_BACKEND_JD,
        db_path=db_file,
        use_cache=False,
    )
    assert res["ok"] is True, res.get("error")
    assert 0.0 < res["ats_result"]["overall_score"] <= 100.0
    assert set(res["coaching"].keys()) == {"improved_summary", "bullet_rewrites"}
    assert len(res["coaching"]["bullet_rewrites"]) >= 1
    print(
        f"\nLive Gemini: role={res['target_role']}, model={res['model_used']}, "
        f"score={res['ats_result']['overall_score']}/100 ({res['ats_result']['match_level']}), "
        f"rewrites={len(res['coaching']['bullet_rewrites'])}"
    )
