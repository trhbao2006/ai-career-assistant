"""Kiểm thử tầng đọc CV PDF/DOCX sang Markdown và ATS Parse Check."""

import io
from pathlib import Path

import docx
import pymupdf

from core.intake import clean_raw_text, extract_cv
from tests.pdf_fixtures import SAMPLE_PDF_NAME, SAMPLE_PDF_PATH, build_synthetic_cv_pdf_bytes


def test_clean_raw_text_normalizes_bullets_and_whitespace() -> None:
    raw = "KINH NGHIỆM\r\n\u2022   Xây dựng API\u2013FastAPI\u00a0\n\n\n\u25aa  Tối ưu SQL"
    cleaned = clean_raw_text(raw)
    assert "- Xây dựng API-FastAPI" in cleaned
    assert "- Tối ưu SQL" in cleaned
    assert "\r" not in cleaned
    assert "\n\n\n" not in cleaned


def test_extract_real_pdf_to_markdown_and_parse_report(tmp_path: Path) -> None:
    if SAMPLE_PDF_PATH.exists():
        pdf_path = SAMPLE_PDF_PATH
    else:
        pdf_path = tmp_path / SAMPLE_PDF_NAME
        pdf_path.write_bytes(build_synthetic_cv_pdf_bytes())

    result = extract_cv(pdf_path)
    assert result.is_valid is True
    assert result.file_type == "pdf"
    assert "## " in result.markdown_text
    assert result.parse_report.is_parseable is True
    assert result.parse_report.page_count >= 1
    check_ids = {c.check_id: c.status for c in result.parse_report.checks}
    assert check_ids["text_layer"] == "pass"
    assert check_ids["contact_signals"] == "pass"


def test_extract_synthetic_pdf_fallback_for_ci() -> None:
    result = extract_cv(build_synthetic_cv_pdf_bytes(), file_name=SAMPLE_PDF_NAME)
    assert result.is_valid is True
    assert result.file_type == "pdf"
    assert "## " in result.markdown_text
    assert result.parse_report.is_parseable is True
    check_ids = {c.check_id: c.status for c in result.parse_report.checks}
    assert check_ids["text_layer"] == "pass"
    assert check_ids["contact_signals"] == "pass"


def test_extract_docx_bytes_with_headings_bullets_and_table() -> None:
    doc = docx.Document()
    doc.add_heading("Nguyễn Văn Minh", level=1)
    doc.add_heading("Kinh nghiệm làm việc", level=2)
    doc.add_paragraph("Chuyên viên Phân tích Nghiệp vụ (BA) | 03/2022 - Hiện tại", style="List Bullet")
    doc.add_paragraph("Viết tài liệu SRS và vẽ quy trình BPMN cho 5 dự án ERP.", style="List Bullet")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Email"
    table.cell(0, 1).text = "minh.nguyen@example.com"

    buf = io.BytesIO()
    doc.save(buf)

    result = extract_cv(buf.getvalue(), file_name="cv_ba_mau.docx")
    assert result.is_valid is True
    assert result.file_type == "docx"
    assert "# Nguyễn Văn Minh" in result.markdown_text
    assert "## Kinh nghiệm làm việc" in result.markdown_text
    assert "- Email | minh.nguyen@example.com" in result.markdown_text
    assert result.parse_report.is_parseable is True


def test_extract_cv_guardrails_for_invalid_empty_and_scanned_pdf() -> None:
    # 1. File rỗng
    res_empty = extract_cv(b"", file_name="empty.pdf")
    assert res_empty.is_valid is False
    assert "rỗng" in (res_empty.error_message or "").lower()

    # 2. Định dạng không hỗ trợ
    res_txt = extract_cv(b"plain text content here", file_name="resume.txt")
    assert res_txt.is_valid is False

    # 3. PDF không có lớp text (giả lập file scan)
    pdf_doc = pymupdf.open()
    pdf_doc.new_page()
    blank_pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    res_scan = extract_cv(blank_pdf_bytes, file_name="scan.pdf")
    assert res_scan.is_valid is False
    assert res_scan.parse_report.is_parseable is False
    assert "scan" in (res_scan.error_message or "").lower()
