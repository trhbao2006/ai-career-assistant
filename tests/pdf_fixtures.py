"""Cung cấp tệp PDF CV mẫu cho kiểm thử, tự sinh PDF in-memory khi chạy trên CI."""

from pathlib import Path
from typing import Tuple

import pymupdf

SAMPLE_PDF_PATH = Path(__file__).resolve().parent.parent / "dataset" / "sample_cvs" / "cv_backend_vi_01.pdf"
SAMPLE_PDF_NAME = SAMPLE_PDF_PATH.name


def build_synthetic_cv_pdf_bytes() -> bytes:
    """Sinh PDF CV mẫu 1 trang trong bộ nhớ để bộ test chạy độc lập không cần thư mục dataset/."""
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        lines = [
            (72, 60, "Tran Van A", 18),
            (72, 86, "Back-end Developer | abcde@gmail.com | 0123456789 | Hanoi", 10),
            (72, 122, "SUMMARY", 13),
            (72, 142, "Backend Developer with experience in Python, FastAPI, PostgreSQL and Docker.", 10),
            (72, 178, "EXPERIENCE", 13),
            (72, 198, "Back-end Developer - Tech Studio (01/2023 - Present)", 10),
            (72, 216, "- Built RESTful APIs with FastAPI and PostgreSQL serving 5000 active users.", 10),
            (72, 234, "- Optimized SQL queries and Redis caching to reduce API latency by 35%.", 10),
            (72, 270, "SKILLS", 13),
            (72, 290, "Python, FastAPI, Node.js, PostgreSQL, Redis, Docker, Git, RESTful API", 10),
            (72, 326, "EDUCATION", 13),
            (72, 346, "Hanoi University of Science and Technology - Computer Science (09/2018 - 06/2022)", 10),
        ]
        for x, y, text, size in lines:
            page.insert_text((x, y), text, fontsize=size, fontname="helv")
        return doc.tobytes()
    finally:
        doc.close()


def load_sample_cv_pdf() -> Tuple[bytes, str]:
    """Đọc CV mẫu từ dataset/sample_cvs nếu tồn tại; ngược lại dùng bản PDF tự sinh cho CI."""
    if SAMPLE_PDF_PATH.exists():
        return SAMPLE_PDF_PATH.read_bytes(), SAMPLE_PDF_NAME
    return build_synthetic_cv_pdf_bytes(), SAMPLE_PDF_NAME
