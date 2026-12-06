"""Kiểm thử End-to-End (E2E) cho quy trình phân tích CV, SQLite và giao diện Streamlit."""

import os
from pathlib import Path

import pymupdf
import pytest
from streamlit.testing.v1 import AppTest

from app import record_to_view_payload, run_cv_analysis_pipeline
from core.database import DEFAULT_DB_PATH, get_analysis_by_id, list_analyses


def _make_pdf_bytes(text: str) -> bytes:
    """Tạo tệp PDF hợp lệ trong bộ nhớ phục vụ kiểm thử E2E độc lập trên CI."""
    doc = pymupdf.open()
    page = doc.new_page()
    rect = pymupdf.Rect(50, 50, 545, 790)
    page.insert_textbox(rect, text, fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_e2e_pipeline_it_pdf_and_sqlite_history(tmp_path: Path):
    db_file = tmp_path / "e2e_it.db"
    sample_pdf = Path("tests/CV Test/CV_backend_1.pdf")
    if sample_pdf.exists():
        pdf_bytes = sample_pdf.read_bytes()
        file_name = sample_pdf.name
    else:
        pdf_bytes = _make_pdf_bytes(
            "NGUYEN VAN AN\n"
            "Email: an@dev.vn | Phone: 0912345678 | https://github.com/nguyenvanan\n\n"
            "EDUCATION\n"
            "Hanoi University of Science and Technology - Computer Science\n\n"
            "SKILLS\n"
            "Python, FastAPI, PostgreSQL, Docker, Git, RESTful API, Unit Testing\n\n"
            "PROJECTS\n"
            "- Built RESTful API booking backend using Python FastAPI and PostgreSQL.\n"
            "- Added Redis caching and unit tests, reducing latency by 35% to 20ms for 2000+ users.\n"
        )
        file_name = "sample_it.pdf"

    res = run_cv_analysis_pipeline(
        pdf_bytes=pdf_bytes,
        file_name=file_name,
        use_llm=False,
        db_path=db_file,
    )
    assert res["ok"] is True
    assert res["advice_mode"] == "it"
    assert res["record_id"] is not None
    assert res["ats_evaluation"]["domain"] == "it"
    assert res["advice_data"] is not None
    assert len(res["advice_data"].get("rewritten_bullets", [])) >= 1

    rec = get_analysis_by_id(res["record_id"], db_path=db_file)
    assert rec is not None
    restored = record_to_view_payload(rec)
    assert restored["advice_mode"] == "it"
    assert restored["ats_evaluation"]["total_score"] == res["ats_evaluation"]["total_score"]


def test_e2e_pipeline_non_it_pdf_experience_fallback(tmp_path: Path):
    db_file = tmp_path / "e2e_non_it.db"
    econ_pdf = _make_pdf_bytes(
        "TRAN THI BINH\n"
        "Email: binh.tran@gmail.com | Phone: 0987654321 | linkedin.com/in/binhtran\n\n"
        "EDUCATION\n"
        "National Economics University - Finance and Accounting\n\n"
        "SKILLS\n"
        "Financial Analysis, Accounting, Budgeting, Microsoft Excel, SAP, Communication\n\n"
        "EXPERIENCE\n"
        "- Managed monthly financial statements and general ledger reconciliation for 25+ clients.\n"
        "- Built automated Excel KPI dashboards, cutting month-end closing time by 30%.\n"
        "- Audited revenue reports across 4 departments with 99% accuracy.\n"
    )

    res = run_cv_analysis_pipeline(
        pdf_bytes=econ_pdf,
        file_name="econ_cv.pdf",
        use_llm=False,
        db_path=db_file,
    )
    assert res["ok"] is True
    assert res["ats_evaluation"]["is_cross_domain"] is True
    assert res["ats_evaluation"]["used_experience_fallback"] is True
    assert res["ats_evaluation"]["detected_domain"] == "economics"
    assert res["advice_mode"] == "cross_domain"

    advice = res["advice_data"] or {}
    roles = advice.get("recommended_it_lite_roles") or []
    assert len(roles) >= 2
    assert any(r.get("esco_code") for r in roles)
    assert "ESCO" in (advice.get("dataset_evidence_summary") or "")
    assert "LinkedIn" in (advice.get("dataset_evidence_summary") or "")

    history = list_analyses(db_path=db_file)
    assert len(history) == 1
    assert history[0]["advice_mode"] == "cross_domain"


def test_e2e_pipeline_invalid_pdf_guardrail(tmp_path: Path):
    db_file = tmp_path / "e2e_invalid.db"
    res = run_cv_analysis_pipeline(
        pdf_bytes=b"not-a-valid-pdf",
        file_name="broken.pdf",
        use_llm=False,
        db_path=db_file,
    )
    assert res["ok"] is False
    assert res.get("error")
    assert list_analyses(db_path=db_file) == []


def test_streamlit_app_renders_without_exception():
    db_existed_before = DEFAULT_DB_PATH.exists()
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(app_path, default_timeout=20)
    at.run()

    assert not at.exception
    assert len(at.title) >= 1
    assert "AI Career Assistant" in at.title[0].value
    if not db_existed_before:
        assert not DEFAULT_DB_PATH.exists()


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM_TEST") != "true",
    reason="Bo qua goi live Gemini API khi chay pytest mac dinh. Bat RUN_LIVE_LLM_TEST=true de kiem tra.",
)
def test_e2e_live_gemini_optional(tmp_path: Path):
    db_file = tmp_path / "e2e_live.db"
    econ_pdf = _make_pdf_bytes(
        "LE HOANG ANH\n"
        "Email: anh.le@gmail.com | Phone: 0911223344\n\n"
        "EDUCATION\n"
        "University of Economics - Business Administration\n\n"
        "SKILLS\n"
        "Financial Analysis, Excel, Budgeting, Process Improvement, Communication\n\n"
        "EXPERIENCE\n"
        "- Managed sales KPI reporting and customer data reconciliation for 30+ accounts.\n"
        "- Automated weekly spreadsheet workflows, reducing manual effort by 25%.\n"
    )
    res = run_cv_analysis_pipeline(
        pdf_bytes=econ_pdf,
        file_name="live_econ.pdf",
        use_llm=True,
        db_path=db_file,
    )
    assert res["ok"] is True
    assert res["advice_mode"] == "cross_domain"
    assert res["advice_data"] is not None
