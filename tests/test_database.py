"""Kiểm thử đơn vị tầng lưu trữ lịch sử SQLite (core/database.py)."""

from pathlib import Path

from core.ats_scorer import evaluate_cv_ats
from core.database import (
    clear_analyses,
    delete_analysis,
    get_analysis_by_id,
    list_analyses,
    save_analysis,
)
from core.llm_advisor import LLMAdvisor
from core.resume_schema import build_markdown_resume, build_structured_resume
from core.skills_extractor import analyze_cv_for_it_scale


def test_read_when_db_missing_does_not_create_file(tmp_path: Path):
    db_file = tmp_path / "missing_history.db"
    assert list_analyses(db_path=db_file) == []
    assert get_analysis_by_id(1, db_path=db_file) is None
    assert delete_analysis(1, db_path=db_file) is False
    assert clear_analyses(db_path=db_file) == 0
    assert not db_file.exists()


def test_save_list_get_delete_both_branches(tmp_path: Path):
    db_file = tmp_path / "history.db"
    advisor = LLMAdvisor(
        api_key=None,
        transition_dataset_dir=tmp_path / "no_ct",
        jds_csv_path=tmp_path / "no_jds.csv",
    )

    # 1. Lưu phiên phân tích CV ngành CNTT
    it_sections = {
        "contact": "Nguyen Van A | a@dev.vn | 0912345678 | https://github.com/nguyenvana",
        "education": "Dai hoc Bach Khoa Ha Noi - CNTT",
        "skills": "Python, FastAPI, PostgreSQL, Docker, Git",
        "projects": "- Xay dung RESTful API bang FastAPI va PostgreSQL giam 30% latency cho 1000+ users.",
    }
    it_skills = analyze_cv_for_it_scale(it_sections, detected_domain="IT")
    it_ats = evaluate_cv_ats(
        sections=it_sections,
        all_found_skills=it_skills.all_found_skills,
        explicit_skills=it_skills.explicit_skills,
        implicit_skills=it_skills.implicit_skills,
        domain="it",
        detected_domain="IT",
    )
    it_json = build_structured_resume(it_sections, it_skills, it_ats)
    it_md = build_markdown_resume(it_sections, it_skills, it_ats.missing_skills)
    it_advice = advisor.advise(
        sections=it_sections,
        ats_score_result=it_ats,
        all_found_skills=it_skills.all_found_skills,
        structured_markdown=it_md,
        use_llm=False,
    )

    id_it = save_analysis(
        file_name="cv_it.pdf",
        candidate_name="Nguyen Van A",
        ats_result=it_ats,
        json_resume=it_json,
        markdown_resume=it_md,
        advice_result=it_advice,
        has_jd=False,
        db_path=db_file,
    )

    # 2. Lưu phiên phân tích CV trái ngành
    econ_sections = {
        "contact": "Tran Thi B | b@econ.vn | 0987654321 | linkedin.com/in/tranthib",
        "education": "Dai hoc Kinh te Quoc dan",
        "skills": "Financial Analysis, Excel, Budgeting, Communication",
        "experience": (
            "- Managed monthly budgeting for 20+ accounts and built Excel KPI reports reducing closing time by 25%.\n"
            "- Audited revenue reconciliation across 4 departments."
        ),
    }
    econ_skills = analyze_cv_for_it_scale(econ_sections, detected_domain="ECONOMICS")
    econ_ats = evaluate_cv_ats(
        sections=econ_sections,
        all_found_skills=econ_skills.all_found_skills,
        explicit_skills=econ_skills.explicit_skills,
        implicit_skills=econ_skills.implicit_skills,
        jd_text="Data Analyst with SQL, Excel, Power BI",
        domain="it",
        detected_domain="ECONOMICS",
        origin_domain_skills=econ_skills.origin_domain_skills,
    )
    econ_json = build_structured_resume(econ_sections, econ_skills, econ_ats)
    econ_md = build_markdown_resume(econ_sections, econ_skills, econ_ats.missing_skills)
    econ_advice = advisor.advise(
        sections=econ_sections,
        ats_score_result=econ_ats,
        all_found_skills=econ_skills.all_found_skills,
        structured_markdown=econ_md,
        use_llm=False,
    )

    id_econ = save_analysis(
        file_name="cv_econ.pdf",
        candidate_name="Tran Thi B",
        ats_result=econ_ats,
        json_resume=econ_json,
        markdown_resume=econ_md,
        advice_result=econ_advice,
        has_jd=True,
        db_path=db_file,
    )

    # Kiểm tra thứ tự mới nhất trước
    items = list_analyses(limit=10, db_path=db_file)
    assert len(items) == 2
    assert items[0]["id"] == id_econ
    assert items[1]["id"] == id_it

    # Kiểm tra đọc chi tiết cả 2 nhánh
    rec_it = get_analysis_by_id(id_it, db_path=db_file)
    assert rec_it is not None
    assert rec_it.advice_mode == "it"
    assert rec_it.is_cross_domain is False
    assert rec_it.has_jd is False
    assert rec_it.advice_data is not None
    assert "rewritten_bullets" in rec_it.advice_data

    rec_econ = get_analysis_by_id(id_econ, db_path=db_file)
    assert rec_econ is not None
    assert rec_econ.advice_mode == "cross_domain"
    assert rec_econ.is_cross_domain is True
    assert rec_econ.used_experience_fallback is True
    assert rec_econ.has_jd is True
    assert rec_econ.foundation_score == econ_ats.foundation_score
    assert rec_econ.it_readiness_score == econ_ats.it_readiness_score
    assert rec_econ.advice_data is not None
    assert "recommended_it_lite_roles" in rec_econ.advice_data

    # Kiểm tra xóa theo ID và xóa toàn bộ
    assert delete_analysis(id_it, db_path=db_file) is True
    assert delete_analysis(id_it, db_path=db_file) is False
    assert len(list_analyses(db_path=db_file)) == 1
    assert clear_analyses(db_path=db_file) == 1
    assert list_analyses(db_path=db_file) == []
