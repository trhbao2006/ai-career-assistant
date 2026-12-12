"""Kịch bản thực nghiệm định lượng tái lập 3 nhóm số liệu cho AI Career Assistant v2 (3 lớp)."""

import argparse
import csv
import json
import math
import random
import re
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.ats_scorer import evaluate_ats
from core.cv_highlighter import build_cv_highlight_report
from core.database import get_cached_payload, set_cached_payload
from core.intake import clean_raw_text, extract_cv
from core.llm_advisor import generate_cv_coaching
from core.llm_client import GeminiClient
from core.parsers import extract_jd_requirements, parse_resume_markdown
from core.schemas import (
    EducationItem,
    ExperienceItem,
    JobRequirements,
    ParsedResume,
    PersonalInfo,
    ProjectItem,
    SkillAlias,
)

VN_PDF_DIR = ROOT_DIR / "dataset" / "vn_real_pdfs"
ATS_BENCHMARK_TEST_CSV = ROOT_DIR / "dataset" / "ats_fit_benchmark" / "test.csv"
DEFAULT_OUTPUT_PATH = ROOT_DIR / "docs" / "benchmark_v2_results.json"

_PLACEHOLDER_RE = re.compile(r"\[[^\]]*điền số liệu[^\]]*\]", re.IGNORECASE)
_TECH_NUM_TOKENS = re.compile(
    r"\b(?:html5|css3|es5|es6|es\d{4}|python\s*3|oauth2?|s3|ec2|r2|b2b|b2c|c2c|"
    r"http/?2|ipv[46]|utf-?8|sha-?256|v[1-9]\d*|web3|[23]d|[345]g|24/7|top\s*cv)\b",
    re.IGNORECASE,
)
_NUMBER_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)?")
_FIRST_PERSON_CHECK_RE = re.compile(r"\b(?:tôi|mình|bản thân tôi|I|me|my|mine|myself)\b", re.IGNORECASE)
_WEAK_OPENER_CHECK_RE = re.compile(
    r"^\s*(?:chịu trách nhiệm|tham gia|hỗ trợ|phụ trách|responsible for|helped|assisted|worked on)\b",
    re.IGNORECASE,
)


def _mean(vals: List[float]) -> float:
    return round(statistics.mean(vals), 2) if vals else 0.0


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    pos = (len(sorted_vals) - 1) * pct
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return round(sorted_vals[lo], 2)
    frac = pos - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 2)


# =====================================================================
# NHÓM 1: THỰC NGHIỆM TẦNG INTAKE TRÊN TOÀN BỘ 934 PDF VIỆT NAM
# =====================================================================

def _measure_pdf_folder(pdf_files: List[Path]) -> List[Dict[str, Any]]:
    """Đo hiệu năng và ATS Parse Check từng tệp PDF đúng một lượt."""
    records: List[Dict[str, Any]] = []
    for pdf_path in pdf_files:
        t0 = time.perf_counter()
        res = extract_cv(pdf_path)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        rep = res.parse_report
        checks = {c.check_id: c.status for c in rep.checks}
        reason = None if res.is_valid else (res.error_message or "unknown").split(":")[0].strip()

        records.append({
            "elapsed_ms": elapsed_ms,
            "is_valid": bool(res.is_valid),
            "markdown_chars": len(res.markdown_text) if res.is_valid else None,
            "error_reason": reason,
            "page_count": rep.page_count,
            "is_parseable": bool(rep.is_parseable),
            "has_two_columns": bool(rep.has_two_columns),
            "garbled_any": rep.garbled_count > 0,
            "garbled_alert": checks.get("garbled_glyphs") in ("warn", "fail"),
            "long_page_warn": checks.get("page_count") == "warn",
            "contact_pass": checks.get("contact_signals") == "pass",
        })
    return records


def _summarize_pdf_records(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Tổng hợp số liệu tầng Intake từ danh sách bản ghi đã đo."""
    latencies_ms = [float(r["elapsed_ms"]) for r in records]
    char_counts = [float(r["markdown_chars"]) for r in records if r["markdown_chars"] is not None]
    page_counts = [float(r["page_count"]) for r in records]

    valid_count = sum(1 for r in records if r["is_valid"])
    parseable_count = sum(1 for r in records if r["is_parseable"])
    two_col_count = sum(1 for r in records if r["has_two_columns"])
    garbled_any_count = sum(1 for r in records if r["garbled_any"])
    garbled_alert_count = sum(1 for r in records if r["garbled_alert"])
    long_page_warn_count = sum(1 for r in records if r["long_page_warn"])
    contact_pass_count = sum(1 for r in records if r["contact_pass"])

    error_reasons: Dict[str, int] = {}
    for r in records:
        if r["error_reason"]:
            error_reasons[r["error_reason"]] = error_reasons.get(r["error_reason"], 0) + 1

    total = len(records)
    sorted_lat = sorted(latencies_ms)
    return {
        "total_pdfs": total,
        "valid_count": valid_count,
        "valid_pct": round((valid_count / total) * 100.0, 2) if total else 0.0,
        "parseable_count": parseable_count,
        "parseable_pct": round((parseable_count / total) * 100.0, 2) if total else 0.0,
        "two_column_count": two_col_count,
        "two_column_pct": round((two_col_count / total) * 100.0, 2) if total else 0.0,
        "garbled_any_count": garbled_any_count,
        "garbled_any_pct": round((garbled_any_count / total) * 100.0, 2) if total else 0.0,
        "garbled_alert_count": garbled_alert_count,
        "garbled_alert_pct": round((garbled_alert_count / total) * 100.0, 2) if total else 0.0,
        "long_page_warn_count": long_page_warn_count,
        "long_page_warn_pct": round((long_page_warn_count / total) * 100.0, 2) if total else 0.0,
        "contact_pass_count": contact_pass_count,
        "contact_pass_pct": round((contact_pass_count / total) * 100.0, 2) if total else 0.0,
        "mean_pages": _mean(page_counts),
        "mean_markdown_chars": _mean(char_counts),
        "latency_ms_mean": _mean(latencies_ms),
        "latency_ms_p50": _percentile(sorted_lat, 0.50),
        "latency_ms_p95": _percentile(sorted_lat, 0.95),
        "latency_ms_max": round(max(latencies_ms), 2) if latencies_ms else 0.0,
        "error_reasons": error_reasons,
    }


def run_group_1_intake() -> Dict[str, Any]:
    """Đo tầng Intake một lượt trên toàn bộ 934 PDF Việt Nam (515 IT + 419 Non-IT)."""
    it_pdfs = sorted((VN_PDF_DIR / "it_domain").glob("*.pdf"))
    non_it_pdfs = sorted((VN_PDF_DIR / "non_it_domain").glob("*.pdf"))
    it_records = _measure_pdf_folder(it_pdfs)
    non_it_records = _measure_pdf_folder(non_it_pdfs)
    return {
        "dataset_path": str(VN_PDF_DIR.relative_to(ROOT_DIR)),
        "it_domain": _summarize_pdf_records(it_records),
        "non_it_domain": _summarize_pdf_records(non_it_records),
        "all_pdfs": _summarize_pdf_records(it_records + non_it_records),
    }


# =====================================================================
# NHÓM 2: THỰC NGHIỆM ATS SCORER (LỚP 1) + HIGHLIGHT (LỚP 2)
# =====================================================================

def _build_controlled_jds() -> Dict[str, JobRequirements]:
    return {
        "backend": JobRequirements(
            role="Backend Developer",
            company="TechCorp",
            required_skills=["Python", "FastAPI", "PostgreSQL", "Docker", "RESTful API"],
            preferred_skills=["Redis", "Unit Testing"],
            keywords=["Python", "FastAPI", "PostgreSQL", "Docker", "RESTful API", "Git", "Redis", "Unit Testing"],
            skill_aliases=[
                SkillAlias(canonical="PostgreSQL", aliases=["Postgres"]),
                SkillAlias(canonical="Unit Testing", aliases=["Unit Test", "Pytest"]),
            ],
        ),
        "data_analyst": JobRequirements(
            role="Data Analyst",
            company="FinBank",
            required_skills=["SQL", "Power BI", "Python", "Data Analysis"],
            preferred_skills=["Tableau", "Excel"],
            keywords=["SQL", "Power BI", "Python", "Data Analysis", "KPI", "Dashboard", "ETL", "Excel"],
            skill_aliases=[
                SkillAlias(canonical="Data Analysis", aliases=["Phân tích dữ liệu"]),
                SkillAlias(canonical="Excel", aliases=["Microsoft Excel"]),
            ],
        ),
        "marketing": JobRequirements(
            role="Digital Marketing Executive",
            company="RetailCo",
            required_skills=["Facebook Ads", "Google Ads", "SEO", "Google Analytics"],
            preferred_skills=["Content Marketing", "Landing Page"],
            keywords=["Facebook Ads", "Google Ads", "SEO", "Google Analytics", "ROI", "ROAS", "Content Marketing"],
            skill_aliases=[
                SkillAlias(canonical="Google Analytics", aliases=["GA4"]),
            ],
        ),
    }


def _build_controlled_scenarios() -> List[Tuple[str, str, ParsedResume, JobRequirements]]:
    """Tạo 12 cặp CV-JD kiểm soát thuộc 4 nhóm (3 ngành x 4 kịch bản)."""
    jds = _build_controlled_jds()
    scenarios: List[Tuple[str, str, ParsedResume, JobRequirements]] = []

    # --- Nhóm 1: Strong Match (Đúng ngành mạnh, đủ số liệu và cấu trúc) ---
    scenarios.append((
        "strong_match",
        "backend_strong",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên BE1", headline="Backend Developer", email="be1@ex.com", phone="0901112223"),
            summary="Backend Developer 2 năm kinh nghiệm thiết kế RESTful API hiệu năng cao với Python, FastAPI và PostgreSQL.",
            experience=[
                ExperienceItem(
                    title="Backend Developer",
                    company="Cloud VN",
                    date_range="01/2023 - Hiện tại",
                    bullets=[
                        "Thiết kế 18 RESTful API bằng Python và FastAPI kết nối Postgres phục vụ 12000 người dùng.",
                        "Tối ưu truy vấn PostgreSQL kết hợp Redis cache giúp giảm 42% độ trễ phản hồi API.",
                        "Đóng gói dịch vụ qua Docker, triển khai CI/CD với Git và viết Pytest đạt 85% coverage.",
                    ],
                )
            ],
            education=[EducationItem(school="ĐH Bách khoa", degree="CNTT", date_range="09/2018 - 06/2022", details="GPA 3.4/4.0")],
            skills=["Python", "FastAPI", "PostgreSQL", "Docker", "RESTful API", "Redis", "Git", "Unit Testing"],
        ),
        jds["backend"],
    ))
    scenarios.append((
        "strong_match",
        "da_strong",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên DA1", headline="Data Analyst", email="da1@ex.com", phone="0902223334"),
            summary="Data Analyst thành thạo SQL, Power BI và Python, chuyên xây dựng hệ thống KPI và Dashboard tự động.",
            experience=[
                ExperienceItem(
                    title="Data Analyst",
                    company="Retail Data",
                    date_range="03/2022 - Hiện tại",
                    bullets=[
                        "Phân tích dữ liệu 500000 đơn hàng bằng SQL và Python giúp tăng 18% tỷ lệ giữ chân khách hàng.",
                        "Xây dựng 10 Dashboard trên Power BI và quy trình ETL rút ngắn 60% thời gian lập báo cáo KPI.",
                        "Chuẩn hóa báo cáo Excel tự động cho 6 phòng ban kinh doanh.",
                    ],
                )
            ],
            education=[EducationItem(school="ĐH Kinh tế Quốc dân", degree="Hệ thống thông tin", date_range="09/2017 - 06/2021", details="GPA 3.5/4.0")],
            skills=["SQL", "Power BI", "Python", "Data Analysis", "KPI", "Dashboard", "ETL", "Excel"],
        ),
        jds["data_analyst"],
    ))
    scenarios.append((
        "strong_match",
        "mkt_strong",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên MKT1", headline="Digital Marketing Executive", email="mkt1@ex.com", phone="0903334445"),
            summary="Digital Marketing Executive 3 năm triển khai Facebook Ads, Google Ads và SEO tối ưu chỉ số ROI/ROAS.",
            experience=[
                ExperienceItem(
                    title="Digital Marketing Executive",
                    company="MediaPro",
                    date_range="02/2022 - Hiện tại",
                    bullets=[
                        "Quản lý ngân sách 300 triệu/tháng cho Facebook Ads và Google Ads, nâng ROAS từ 2.4x lên 3.8x.",
                        "Tối ưu SEO và Content Marketing trên GA4 giúp tăng 55% traffic tự nhiên cho 12 trang đích.",
                    ],
                )
            ],
            education=[EducationItem(school="ĐH Ngoại thương", degree="Marketing", date_range="09/2017 - 06/2021", details="Tốt nghiệp loại Giỏi")],
            skills=["Facebook Ads", "Google Ads", "SEO", "Google Analytics", "Content Marketing", "ROI", "ROAS"],
        ),
        jds["marketing"],
    ))

    # --- Nhóm 2: Đúng ngành nhưng thiếu metrics, hành văn thụ động, ngày tháng lẫn lộn ---
    scenarios.append((
        "missing_metrics_weak_writing",
        "backend_weak",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên BE2", headline="Lập trình viên", email="be2@ex.com"),
            summary="Tôi muốn tìm kiếm một môi trường ổn định để phát triển bản thân trong lĩnh vực phần mềm.",
            experience=[
                ExperienceItem(
                    title="Junior Developer",
                    company="Soft A",
                    date_range="Jan 2023 - Hiện tại",
                    bullets=[
                        "Chịu trách nhiệm phát triển RESTful API bằng Python và FastAPI.",
                        "Tham gia xử lý dữ liệu PostgreSQL và hỗ trợ cấu hình Docker cho dự án.",
                        "Hỗ trợ viết tài liệu và sửa lỗi theo yêu cầu của quản lý dự án.",
                    ],
                )
            ],
            education=[EducationItem(school="ĐH CNTT", degree="Kỹ thuật phần mềm", date_range="2018 - 2022", details="")],
            skills=["Python", "FastAPI", "PostgreSQL", "Docker", "Git"],
        ),
        jds["backend"],
    ))
    scenarios.append((
        "missing_metrics_weak_writing",
        "da_weak",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên DA2", headline="Nhân viên phân tích", email="da2@ex.com"),
            summary="Mình đang tìm kiếm môi trường năng động để học hỏi thêm kinh nghiệm về dữ liệu.",
            experience=[
                ExperienceItem(
                    title="Junior Data Analyst",
                    company="Shop B",
                    date_range="Tháng 5/2023 - Hiện tại",
                    bullets=[
                        "Chịu trách nhiệm truy vấn SQL và vẽ biểu đồ trên Power BI.",
                        "Tham gia làm sạch dữ liệu bằng Python và Excel cho các phòng ban.",
                        "Hỗ trợ tổng hợp báo cáo tuần và theo dõi chỉ số KPI định kỳ.",
                    ],
                )
            ],
            education=[EducationItem(school="ĐH Kinh tế", degree="Thống kê", date_range="2019 - 2023", details="")],
            skills=["SQL", "Power BI", "Python", "Excel"],
        ),
        jds["data_analyst"],
    ))
    scenarios.append((
        "missing_metrics_weak_writing",
        "mkt_weak",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên MKT2", headline="Nhân viên Marketing", email="mkt2@ex.com"),
            summary="Tìm kiếm cơ hội làm việc chuyên nghiệp trong ngành truyền thông và quảng cáo số.",
            experience=[
                ExperienceItem(
                    title="Marketing Staff",
                    company="Brand C",
                    date_range="01/2023 - Hiện tại",
                    bullets=[
                        "Phụ trách chạy quảng cáo Facebook Ads và Google Ads hàng tháng.",
                        "Tham gia viết bài SEO và theo dõi Google Analytics cho website công ty.",
                        "Hỗ trợ đội thiết kế chỉnh sửa nội dung Content Marketing.",
                    ],
                )
            ],
            education=[EducationItem(school="Học viện Báo chí", degree="Truyền thông", date_range="2018 - 2022", details="")],
            skills=["Facebook Ads", "Google Ads", "SEO", "Google Analytics", "Content Marketing"],
        ),
        jds["marketing"],
    ))

    # --- Nhóm 3: Keyword Stuffing (Nhồi toàn bộ kỹ năng vào Skills nhưng Kinh nghiệm không có bằng chứng) ---
    scenarios.append((
        "keyword_stuffing",
        "backend_stuffing",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên BE3", headline="Backend Developer", email="be3@ex.com"),
            summary="Kỹ sư phần mềm am hiểu nhiều công nghệ hiện đại.",
            experience=[
                ExperienceItem(
                    title="IT Support",
                    company="Cty D",
                    date_range="01/2022 - 12/2023",
                    bullets=[
                        "Cài đặt máy tính và khắc phục sự cố mạng nội bộ cho 40 nhân viên.",
                        "Hỗ trợ cập nhật nội dung văn bản trên trang web tin tức.",
                    ],
                )
            ],
            education=[EducationItem(school="CĐ Kỹ thuật", degree="Tin học", date_range="09/2018 - 06/2021", details="Tốt nghiệp loại Khá")],
            skills=["Python", "FastAPI", "PostgreSQL", "Docker", "RESTful API", "Redis", "Git", "Unit Testing"],
        ),
        jds["backend"],
    ))
    scenarios.append((
        "keyword_stuffing",
        "da_stuffing",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên DA3", headline="Data Analyst", email="da3@ex.com"),
            summary="Chuyên viên dữ liệu thành thạo công cụ phân tích.",
            experience=[
                ExperienceItem(
                    title="Nhân viên hành chính",
                    company="Cty E",
                    date_range="02/2022 - 10/2023",
                    bullets=[
                        "Lưu trữ hồ sơ nhân sự và chấm công định kỳ cho 60 nhân viên.",
                        "Đặt văn phòng phẩm và tổ chức 4 buổi họp nội bộ mỗi tháng.",
                    ],
                )
            ],
            education=[EducationItem(school="ĐH Mở", degree="Quản trị văn phòng", date_range="09/2017 - 06/2021", details="")],
            skills=["SQL", "Power BI", "Python", "Data Analysis", "Tableau", "Excel", "ETL", "KPI", "Dashboard"],
        ),
        jds["data_analyst"],
    ))
    scenarios.append((
        "keyword_stuffing",
        "mkt_stuffing",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên MKT3", headline="Digital Marketing Executive", email="mkt3@ex.com"),
            summary="Nhân viên sáng tạo nội dung đa kênh.",
            experience=[
                ExperienceItem(
                    title="Thu ngân cửa hàng",
                    company="Cửa hàng F",
                    date_range="03/2022 - 09/2023",
                    bullets=[
                        "Thu tiền, xuất hóa đơn cho trung bình 80 lượt khách mỗi ngày.",
                        "Kiểm kê hàng tồn kho cuối ca và bàn giao tiền mặt chính xác 100%.",
                    ],
                )
            ],
            education=[EducationItem(school="CĐ Thương mại", degree="Bán lẻ", date_range="09/2018 - 06/2021", details="")],
            skills=["Facebook Ads", "Google Ads", "SEO", "Google Analytics", "Content Marketing", "ROI", "ROAS"],
        ),
        jds["marketing"],
    ))

    # --- Nhóm 4: Cross-domain Mismatch (Trái ngành hoàn toàn) ---
    scenarios.append((
        "cross_domain_mismatch",
        "ketoan_to_backend",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên KT", headline="Kế toán Tổng hợp", email="kt@ex.com", phone="0911223344"),
            summary="Kế toán tổng hợp 3 năm kinh nghiệm hạch toán chứng từ và quyết toán thuế.",
            experience=[
                ExperienceItem(
                    title="Kế toán Tổng hợp",
                    company="Cty Sản xuất G",
                    date_range="01/2021 - Hiện tại",
                    bullets=[
                        "Hạch toán 500 chứng từ/tháng trên phần mềm MISA và lập báo cáo thuế GTGT/TNDN.",
                        "Đối chiếu công nợ phải thu, phải trả trị giá 15 tỷ đồng cho 30 nhà cung cấp.",
                    ],
                )
            ],
            education=[EducationItem(school="Học viện Tài chính", degree="Kế toán", date_range="09/2016 - 06/2020", details="GPA 3.3/4.0")],
            skills=["MISA", "Khai báo thuế", "Báo cáo tài chính", "VAS"],
        ),
        jds["backend"],
    ))
    scenarios.append((
        "cross_domain_mismatch",
        "hr_to_da",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên HR", headline="Chuyên viên Tuyển dụng", email="hr@ex.com", phone="0912334455"),
            summary="Chuyên viên Nhân sự 3 năm kinh nghiệm tuyển dụng và phỏng vấn ứng viên.",
            experience=[
                ExperienceItem(
                    title="Talent Acquisition",
                    company="Cty Dịch vụ H",
                    date_range="02/2021 - Hiện tại",
                    bullets=[
                        "Sàng lọc 1200 hồ sơ và tuyển thành công 45 nhân sự khối văn phòng trong năm 2023.",
                        "Tổ chức quy trình onboarding cho 100% nhân viên mới.",
                    ],
                )
            ],
            education=[EducationItem(school="ĐH Lao động Xã hội", degree="Quản trị nhân lực", date_range="09/2016 - 06/2020", details="GPA 3.2/4.0")],
            skills=["Tuyển dụng", "LinkedIn Recruiter", "Phỏng vấn", "Onboarding"],
        ),
        jds["data_analyst"],
    ))
    scenarios.append((
        "cross_domain_mismatch",
        "nurse_to_mkt",
        ParsedResume(
            personal_info=PersonalInfo(name="Ứng viên YT", headline="Điều dưỡng Đa khoa", email="yt@ex.com", phone="0913445566"),
            summary="Điều dưỡng 4 năm kinh nghiệm chăm sóc bệnh nhân và quản lý hồ sơ bệnh án.",
            experience=[
                ExperienceItem(
                    title="Điều dưỡng viên",
                    company="Bệnh viện K",
                    date_range="01/2020 - Hiện tại",
                    bullets=[
                        "Chăm sóc và theo dõi sinh hiệu cho trung bình 25 bệnh nhân nội trú mỗi ca.",
                        "Chuẩn bị dụng cụ y tế và hỗ trợ bác sĩ thực hiện 200 thủ thuật an toàn 100%.",
                    ],
                )
            ],
            education=[EducationItem(school="ĐH Y Dược", degree="Điều dưỡng", date_range="09/2015 - 06/2019", details="Tốt nghiệp loại Khá")],
            skills=["Chăm sóc bệnh nhân", "Tiêm truyền", "Sơ cứu", "Quản lý bệnh án"],
        ),
        jds["marketing"],
    ))
    return scenarios


def _score_pair_record(group_name: str, case_id: str, resume: ParsedResume, jd: JobRequirements) -> Dict[str, Any]:
    ats = evaluate_ats(resume, jd)
    hl = build_cv_highlight_report(resume, ats.writing_quality, parse_report=None)
    # Kiểm tra tính tất định 10 lần liên tiếp
    repeated_scores = [evaluate_ats(resume, jd).overall_score for _ in range(10)]
    max_dev = round(max(abs(s - repeated_scores[0]) for s in repeated_scores), 6)
    total_gain = round(sum(item.estimated_gain for item in ats.score_improvements), 1)
    map_rate = round((hl.matched_issues / hl.total_issues) * 100.0, 2) if hl.total_issues > 0 else 100.0
    return {
        "group": group_name,
        "case_id": case_id,
        "overall_score": ats.overall_score,
        "match_level": ats.match_level,
        "jd_match_score": ats.breakdown.jd_match_score,
        "ats_score": ats.breakdown.ats_score,
        "content_score": ats.breakdown.content_score,
        "keyword_match": ats.sub_scores.keyword_match,
        "skills_coverage": ats.sub_scores.skills_coverage,
        "title_match": ats.sub_scores.title_match,
        "section_completeness": ats.sub_scores.section_completeness,
        "date_consistency": ats.sub_scores.date_consistency,
        "writing_quality": ats.sub_scores.writing_quality,
        "unverified_skills_count": len(ats.unverified_skills),
        "missing_required_count": len(ats.missing_required_skills),
        "estimated_total_gain": total_gain,
        "hl_total_issues": hl.total_issues,
        "hl_matched_issues": hl.matched_issues,
        "hl_map_rate_pct": map_rate,
        "max_repeat_deviation": max_dev,
    }


def _aggregate_score_records(records: List[Dict[str, Any]], group_order: List[str]) -> Dict[str, Any]:
    grouped: Dict[str, List[Dict[str, Any]]] = {g: [] for g in group_order}
    for r in records:
        grouped.setdefault(r["group"], []).append(r)

    summary: Dict[str, Any] = {}
    for g in group_order:
        items = grouped.get(g, [])
        if not items:
            continue
        overalls = [float(x["overall_score"]) for x in items]
        total_hl = sum(int(x["hl_total_issues"]) for x in items)
        matched_hl = sum(int(x["hl_matched_issues"]) for x in items)
        summary[g] = {
            "count": len(items),
            "mean_overall": _mean(overalls),
            "min_overall": round(min(overalls), 1),
            "max_overall": round(max(overalls), 1),
            "mean_jd_match": _mean([float(x["jd_match_score"]) for x in items if x["jd_match_score"] is not None]),
            "mean_ats_score": _mean([float(x["ats_score"]) for x in items if x["ats_score"] is not None]),
            "mean_content_score": _mean([float(x["content_score"]) for x in items if x["content_score"] is not None]),
            "mean_keyword_match": _mean([float(x["keyword_match"]) for x in items if x["keyword_match"] is not None]),
            "mean_skills_coverage": _mean([float(x["skills_coverage"]) for x in items if x["skills_coverage"] is not None]),
            "mean_unverified_skills": _mean([float(x["unverified_skills_count"]) for x in items]),
            "mean_estimated_gain": _mean([float(x["estimated_total_gain"]) for x in items]),
            "hl_total_issues": total_hl,
            "hl_matched_issues": matched_hl,
            "hl_match_rate_pct": round((matched_hl / total_hl) * 100.0, 2) if total_hl else 100.0,
            "max_repeat_deviation": max(float(x["max_repeat_deviation"]) for x in items),
        }
    return summary


def _select_stratified_ats_fit_samples(per_label: int = 4, seed: int = 42) -> List[Dict[str, str]]:
    """Chọn mẫu phân tầng cố định theo nhãn từ ats_fit_benchmark/test.csv."""
    rng = random.Random(seed)
    with ATS_BENCHMARK_TEST_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    selected: List[Dict[str, str]] = []
    for label in ("No Fit", "Potential Fit", "Good Fit"):
        candidates = [
            r for r in rows
            if r.get("label") == label
            and 400 <= len(r.get("resume_text_clean", "")) <= 6500
            and 300 <= len(r.get("job_description_text_clean", "")) <= 4000
        ]
        chosen = rng.sample(candidates, min(per_label, len(candidates)))
        selected.extend(chosen)
    return selected


def run_group_2_scorer(cache_db: Optional[Path] = None) -> Dict[str, Any]:
    """Đo phân tách điểm ATS Scorer, Highlight Lớp 2 và độ lệch lặp trên 24 cặp CV-JD."""
    # Phần 2A: 12 kịch bản kiểm soát (thuần tất định)
    controlled_records = [
        _score_pair_record(group, cid, resume, jd)
        for group, cid, resume, jd in _build_controlled_scenarios()
    ]
    controlled_summary = _aggregate_score_records(
        controlled_records,
        ["strong_match", "missing_metrics_weak_writing", "keyword_stuffing", "cross_domain_mismatch"],
    )

    # Phần 2B: 12 cặp thực tế từ ats_fit_benchmark/test.csv (parse cấu trúc qua GeminiClient)
    samples = _select_stratified_ats_fit_samples(per_label=4, seed=42)
    client = GeminiClient()
    if cache_db is None:
        cache_db = Path(tempfile.gettempdir()) / "bench_v2_cache.db"

    def cache_get(key: str) -> Optional[Dict[str, Any]]:
        return get_cached_payload(key, db_path=cache_db)

    def cache_set(key: str, kind: str, payload: Dict[str, Any], model_used: str) -> None:
        set_cached_payload(key, kind, payload, model_used=model_used, db_path=cache_db)

    benchmark_records: List[Dict[str, Any]] = []
    for idx, row in enumerate(samples, 1):
        cv_clean = clean_raw_text(row["resume_text_clean"])
        jd_clean = clean_raw_text(row["job_description_text_clean"])
        parsed_cv = parse_resume_markdown(cv_clean, client, cache_get=cache_get, cache_set=cache_set)
        parsed_jd = extract_jd_requirements(jd_clean, client, cache_get=cache_get, cache_set=cache_set)
        rec = _score_pair_record(
            row["label"],
            f"{row.get('resume_id', idx)}_{row.get('jd_id', idx)}",
            parsed_cv,
            parsed_jd,
        )
        rec["model_used"] = client.last_used_model
        benchmark_records.append(rec)
        print(
            f"[Group 2B {idx}/{len(samples)}] label={row['label']} | score={rec['overall_score']} | "
            f"jd_match={rec['jd_match_score']} | hl={rec['hl_matched_issues']}/{rec['hl_total_issues']}"
        )

    benchmark_summary = _aggregate_score_records(
        benchmark_records,
        ["No Fit", "Potential Fit", "Good Fit"],
    )
    all_recs = controlled_records + benchmark_records
    max_dev_overall = max(float(r["max_repeat_deviation"]) for r in all_recs) if all_recs else 0.0

    return {
        "controlled_12": {
            "summary": controlled_summary,
            "details": controlled_records,
        },
        "ats_fit_benchmark_12": {
            "seed": 42,
            "summary": benchmark_summary,
            "details": benchmark_records,
        },
        "determinism_check": {
            "total_pairs": len(all_recs),
            "repeats_per_pair": 10,
            "total_evaluations": len(all_recs) * 10,
            "max_abs_deviation": max_dev_overall,
        },
    }


# =====================================================================
# NHÓM 3: HIỆU NĂNG CACHE (MISS vs HIT) & CHẤT LƯỢNG AI REWRITE (LỚP 3)
# =====================================================================

def _get_real_pdf_cases() -> List[Dict[str, str]]:
    return [
        {
            "case_id": "cv1_backend_vi",
            "pdf_path": "tests/CV Test/CV_backend_1.pdf",
            "lang": "vi",
            "domain": "IT - Backend",
            "jd_text": (
                "Vị trí: Backend Developer (Fresher - Junior)\n"
                "- Thành thạo Python (FastAPI/Django) hoặc Node.js / Java (Spring Boot).\n"
                "- Kinh nghiệm làm việc với cơ sở dữ liệu PostgreSQL / MySQL, Redis và thiết kế RESTful API.\n"
                "- Nắm vững Git, Docker, viết Unit Test và tối ưu hiệu năng truy vấn."
            ),
        },
        {
            "case_id": "cv2_fullstack_en",
            "pdf_path": "tests/CV Test/CV_Fullstack_Developer.pdf",
            "lang": "en",
            "domain": "IT - Fullstack",
            "jd_text": (
                "Vị trí: Fullstack Software Engineer\n"
                "- Phát triển web với React / TypeScript / JavaScript và Node.js hoặc Python.\n"
                "- Thiết kế RESTful API, làm việc với PostgreSQL / MongoDB và Docker.\n"
                "- Có kinh nghiệm tối ưu hiệu năng giao diện và kiểm thử tự động."
            ),
        },
        {
            "case_id": "cv3_java_backend_en",
            "pdf_path": "tests/CV Test/CV_Java_Backend_Developer.pdf",
            "lang": "en",
            "domain": "IT - Java Backend",
            "jd_text": (
                "Vị trí: Java Backend Developer\n"
                "- Thành thạo Java (Spring Boot), thiết kế Microservices và RESTful API.\n"
                "- Kinh nghiệm làm việc với MySQL / PostgreSQL, Redis, Docker và Git.\n"
                "- Nắm vững OOP, Unit Testing (JUnit) và quy trình CI/CD."
            ),
        },
        {
            "case_id": "cv4_cs_ai_to_da",
            "pdf_path": "tests/CV Test/CV_Computer_Science_AI_Backend.pdf",
            "lang": "en",
            "domain": "IT - AI/Data",
            "jd_text": (
                "Vị trí: Data Analyst / AI Data Specialist\n"
                "- Thành thạo Python (Pandas, NumPy) và SQL truy vấn xử lý dữ liệu.\n"
                "- Có khả năng xây dựng báo cáo KPI, trực quan hóa dữ liệu và phân tích insight.\n"
                "- Kinh nghiệm xử lý pipeline dữ liệu hoặc mô hình học máy là lợi thế."
            ),
        },
        {
            "case_id": "cv5_ketoan_vi",
            "pdf_path": "dataset/vn_real_pdfs/non_it_domain/001b0f5d-5fa7-470c-a66d-a6af91577d57.pdf",
            "lang": "vi",
            "domain": "Kế toán",
            "jd_text": (
                "Vị trí: Kế toán Tổng hợp\n"
                "- Thực hiện hạch toán chứng từ, kê khai thuế GTGT/TNDN và lập báo cáo tài chính định kỳ.\n"
                "- Thành thạo phần mềm kế toán MISA, Excel nâng cao và nắm vững chuẩn mực kế toán Việt Nam (VAS).\n"
                "- Cẩn thận, trung thực, có kinh nghiệm quyết toán thuế và đối chiếu công nợ."
            ),
        },
        {
            "case_id": "cv6_marketing_vi",
            "pdf_path": "dataset/vn_real_pdfs/non_it_domain/021566a3-4dba-4884-94e3-0798201db9d8.pdf",
            "lang": "vi",
            "domain": "Marketing",
            "jd_text": (
                "Vị trí: Digital Marketing Executive\n"
                "- Lập kế hoạch và triển khai chiến dịch quảng cáo trên Facebook Ads, Google Ads và SEO.\n"
                "- Theo dõi chỉ số chuyển đổi ROI/ROAS bằng Google Analytics, tối ưu nội dung và ngân sách.\n"
                "- Phối hợp với đội thiết kế xây dựng landing page và báo cáo hiệu quả hàng tuần."
            ),
        },
    ]


def _extract_non_placeholder_numbers(text: str) -> List[str]:
    stripped = _PLACEHOLDER_RE.sub(" ", text or "")
    stripped = _TECH_NUM_TOKENS.sub(" ", stripped)
    return [m.group(0).replace(",", ".") for m in _NUMBER_TOKEN_RE.finditer(stripped)]


def _analyze_rewrite_item(item: Any, source_numbers: set) -> Dict[str, Any]:
    improved = (item.improved_bullet or "").strip()
    orig = (item.original_bullet or "").strip()
    formula = (item.formula or "").strip()

    has_placeholder = bool(_PLACEHOLDER_RE.search(improved))
    orig_has_number = bool(_extract_non_placeholder_numbers(orig))
    new_numbers = [
        num for num in _extract_non_placeholder_numbers(improved)
        if num not in source_numbers and num.rstrip(".0") not in source_numbers
    ]
    has_weak_opener = bool(_WEAK_OPENER_CHECK_RE.search(improved))
    has_first_person = bool(_FIRST_PERSON_CHECK_RE.search(improved))
    valid_formula_tag = formula in ("Google XYZ", "STAR")

    return {
        "location": item.location,
        "formula": formula,
        "valid_formula_tag": valid_formula_tag,
        "original_bullet": orig,
        "improved_bullet": improved,
        "metric_hint": item.metric_hint,
        "target_keywords": item.target_keywords,
        "reason": item.reason,
        "orig_has_number": orig_has_number,
        "has_placeholder": has_placeholder,
        "has_metric_hint": bool((item.metric_hint or "").strip()),
        "new_numbers_outside_placeholder": new_numbers,
        "no_new_numbers_flag": len(new_numbers) == 0,
        "has_weak_opener": has_weak_opener,
        "has_first_person": has_first_person,
    }


def run_group_3_cache_and_rewrite() -> Dict[str, Any]:
    """Đo hiệu năng Cache Miss vs Hit và xuất đầy đủ AI Rewrite của 6 CV PDF thật để kiểm định."""
    cases = _get_real_pdf_cases()
    client = GeminiClient()
    per_cv_results: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        for idx, cfg in enumerate(cases, 1):
            pdf_path = ROOT_DIR / cfg["pdf_path"]
            if not pdf_path.exists():
                raise FileNotFoundError(f"Không tìm thấy tệp CV thật: {pdf_path}")

            # Mỗi CV dùng 1 DB tạm sạch riêng biệt để Lượt 1 là Miss 100% và Lượt 2 là Hit 100%
            db_file = tmp_root / f"case_{idx}.db"

            def c_get(key: str, p: Path = db_file) -> Optional[Dict[str, Any]]:
                return get_cached_payload(key, db_path=p)

            def c_set(key: str, kind: str, payload: Dict[str, Any], mdl: str, p: Path = db_file) -> None:
                set_cached_payload(key, kind, payload, model_used=mdl, db_path=p)

            # --- Lượt 1: Cache Miss ---
            t0 = time.perf_counter()
            intake_1 = extract_cv(pdf_path)
            t_intake_ms = (time.perf_counter() - t0) * 1000.0
            assert intake_1.is_valid, f"PDF không hợp lệ: {pdf_path}"

            t1 = time.perf_counter()
            parsed_cv_1 = parse_resume_markdown(intake_1.markdown_text, client, cache_get=c_get, cache_set=c_set)
            t_parse_cv_miss_ms = (time.perf_counter() - t1) * 1000.0
            model_cv = client.last_used_model

            t2 = time.perf_counter()
            parsed_jd_1 = extract_jd_requirements(cfg["jd_text"], client, cache_get=c_get, cache_set=c_set)
            t_parse_jd_miss_ms = (time.perf_counter() - t2) * 1000.0
            model_jd = client.last_used_model

            t3 = time.perf_counter()
            ats_1 = evaluate_ats(parsed_cv_1, parsed_jd_1)
            hl_1 = build_cv_highlight_report(parsed_cv_1, ats_1.writing_quality, intake_1.parse_report)
            t_l1_l2_ms = (time.perf_counter() - t3) * 1000.0

            t4 = time.perf_counter()
            coaching_1 = generate_cv_coaching(
                parsed_cv_1,
                parsed_jd_1,
                ats_1,
                intake_1.parse_report,
                client,
                jd_text=cfg["jd_text"],
            )
            t_rewrite_miss_ms = (time.perf_counter() - t4) * 1000.0
            model_rw = client.last_used_model
            t_total_miss_ms = (time.perf_counter() - t0) * 1000.0

            # --- Lượt 2: Cache Hit trên đúng cặp CV + JD vừa lưu ---
            th0 = time.perf_counter()
            intake_2 = extract_cv(pdf_path)
            th1 = time.perf_counter()
            parsed_cv_2 = parse_resume_markdown(intake_2.markdown_text, client, cache_get=c_get, cache_set=c_set)
            t_parse_cv_hit_ms = (time.perf_counter() - th1) * 1000.0

            th2 = time.perf_counter()
            parsed_jd_2 = extract_jd_requirements(cfg["jd_text"], client, cache_get=c_get, cache_set=c_set)
            t_parse_jd_hit_ms = (time.perf_counter() - th2) * 1000.0

            ats_2 = evaluate_ats(parsed_cv_2, parsed_jd_2)
            _ = build_cv_highlight_report(parsed_cv_2, ats_2.writing_quality, intake_2.parse_report)

            th4 = time.perf_counter()
            _ = generate_cv_coaching(
                parsed_cv_2,
                parsed_jd_2,
                ats_2,
                intake_2.parse_report,
                client,
                jd_text=cfg["jd_text"],
            )
            t_rewrite_hit_ms = (time.perf_counter() - th4) * 1000.0
            t_total_hit_ms = (time.perf_counter() - th0) * 1000.0

            # Thống kê số gốc trong CV để kiểm tra không bịa số liệu
            source_nums = set(_extract_non_placeholder_numbers(intake_1.markdown_text))
            for n in list(source_nums):
                source_nums.add(n.rstrip(".0") or "0")

            rewrite_items = [_analyze_rewrite_item(it, source_nums) for it in coaching_1.bullet_rewrites]
            sum_new_nums = [
                n for n in _extract_non_placeholder_numbers(coaching_1.improved_summary)
                if n not in source_nums and n.rstrip(".0") not in source_nums
            ]

            parse_miss_ms = t_parse_cv_miss_ms + t_parse_jd_miss_ms
            parse_hit_ms = t_parse_cv_hit_ms + t_parse_jd_hit_ms

            per_cv_results.append({
                "case_id": cfg["case_id"],
                "pdf_path": cfg["pdf_path"],
                "lang": cfg["lang"],
                "domain": cfg["domain"],
                "models_used": {"cv": model_cv, "jd": model_jd, "rewrite": model_rw},
                "ats_overall_score": ats_1.overall_score,
                "match_level": ats_1.match_level,
                "hl_total_issues": hl_1.total_issues,
                "hl_matched_issues": hl_1.matched_issues,
                "latency_ms": {
                    "intake": round(t_intake_ms, 2),
                    "parse_cv_miss": round(t_parse_cv_miss_ms, 2),
                    "parse_jd_miss": round(t_parse_jd_miss_ms, 2),
                    "parse_total_miss": round(parse_miss_ms, 2),
                    "l1_l2": round(t_l1_l2_ms, 2),
                    "rewrite_miss": round(t_rewrite_miss_ms, 2),
                    "total_miss": round(t_total_miss_ms, 2),
                    "parse_cv_hit": round(t_parse_cv_hit_ms, 2),
                    "parse_jd_hit": round(t_parse_jd_hit_ms, 2),
                    "parse_total_hit": round(parse_hit_ms, 2),
                    "rewrite_hit": round(t_rewrite_hit_ms, 2),
                    "total_hit": round(t_total_hit_ms, 2),
                    "parse_speedup_x": round(parse_miss_ms / max(parse_hit_ms, 0.01), 1),
                    "parse_saved_pct": round((1.0 - parse_hit_ms / max(parse_miss_ms, 0.01)) * 100.0, 2),
                    "total_saved_pct": round((1.0 - t_total_hit_ms / max(t_total_miss_ms, 0.01)) * 100.0, 2),
                },
                "improved_summary": coaching_1.improved_summary,
                "summary_has_first_person": bool(_FIRST_PERSON_CHECK_RE.search(coaching_1.improved_summary or "")),
                "summary_new_numbers": sum_new_nums,
                "rewrites": rewrite_items,
            })
            print(
                f"[Group 3 {idx}/{len(cases)}] {cfg['case_id']} | score={ats_1.overall_score} | "
                f"parse_miss={parse_miss_ms:.0f}ms -> hit={parse_hit_ms:.1f}ms | rewrites={len(rewrite_items)}"
            )

    all_rewrites = [rw for cv in per_cv_results for rw in cv["rewrites"]]
    missing_num_rewrites = [rw for rw in all_rewrites if not rw["orig_has_number"]]

    parse_miss_list = [cv["latency_ms"]["parse_total_miss"] for cv in per_cv_results]
    parse_hit_list = [cv["latency_ms"]["parse_total_hit"] for cv in per_cv_results]
    total_miss_list = [cv["latency_ms"]["total_miss"] for cv in per_cv_results]
    total_hit_list = [cv["latency_ms"]["total_hit"] for cv in per_cv_results]

    mean_parse_miss = _mean(parse_miss_list)
    mean_parse_hit = _mean(parse_hit_list)
    mean_total_miss = _mean(total_miss_list)
    mean_total_hit = _mean(total_hit_list)

    n_rw = len(all_rewrites)
    n_miss_num = len(missing_num_rewrites)

    return {
        "cache_summary": {
            "total_cvs": len(per_cv_results),
            "mean_intake_ms": _mean([cv["latency_ms"]["intake"] for cv in per_cv_results]),
            "mean_parse_cv_miss_ms": _mean([cv["latency_ms"]["parse_cv_miss"] for cv in per_cv_results]),
            "mean_parse_jd_miss_ms": _mean([cv["latency_ms"]["parse_jd_miss"] for cv in per_cv_results]),
            "mean_parse_total_miss_ms": mean_parse_miss,
            "mean_parse_total_hit_ms": mean_parse_hit,
            "mean_l1_l2_ms": _mean([cv["latency_ms"]["l1_l2"] for cv in per_cv_results]),
            "mean_rewrite_miss_ms": _mean([cv["latency_ms"]["rewrite_miss"] for cv in per_cv_results]),
            "mean_total_miss_ms": mean_total_miss,
            "mean_total_hit_ms": mean_total_hit,
            "parse_speedup_x": round(mean_parse_miss / max(mean_parse_hit, 0.01), 1),
            "parse_time_saved_pct": round((1.0 - mean_parse_hit / max(mean_parse_miss, 0.01)) * 100.0, 2),
            "total_time_saved_pct": round((1.0 - mean_total_hit / max(mean_total_miss, 0.01)) * 100.0, 2),
        },
        "rewrite_auto_checks": {
            "total_summaries": len(per_cv_results),
            "clean_summaries_count": sum(
                1 for cv in per_cv_results
                if cv["improved_summary"] and not cv["summary_has_first_person"] and not cv["summary_new_numbers"]
            ),
            "total_bullet_rewrites": n_rw,
            "valid_formula_tag_count": sum(1 for r in all_rewrites if r["valid_formula_tag"]),
            "no_weak_opener_count": sum(1 for r in all_rewrites if not r["has_weak_opener"]),
            "no_first_person_count": sum(1 for r in all_rewrites if not r["has_first_person"]),
            "no_new_numbers_count": sum(1 for r in all_rewrites if r["no_new_numbers_flag"]),
            "orig_missing_number_count": n_miss_num,
            "placeholder_used_on_missing_count": sum(1 for r in missing_num_rewrites if r["has_placeholder"]),
            "metric_hint_present_count": sum(1 for r in all_rewrites if r["has_metric_hint"]),
            "flagged_new_number_cases": [
                {
                    "case_id": cv["case_id"],
                    "location": rw["location"],
                    "original_bullet": rw["original_bullet"],
                    "improved_bullet": rw["improved_bullet"],
                    "new_numbers": rw["new_numbers_outside_placeholder"],
                }
                for cv in per_cv_results
                for rw in cv["rewrites"]
                if not rw["no_new_numbers_flag"]
            ],
        },
        "per_cv_details": per_cv_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy thực nghiệm định lượng cho AI Career Assistant v2 (3 lớp).")
    parser.add_argument("--group", choices=("1", "2", "3", "all"), default="all")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        results: Dict[str, Any] = json.loads(out_path.read_text(encoding="utf-8"))
    else:
        results = {}

    results["generated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")

    if args.group in ("1", "all"):
        print("=== Chay Nhom 1: Tang Intake tren 934 PDF Viet Nam ===")
        results["group_1_intake"] = run_group_1_intake()

    if args.group in ("2", "all"):
        print("=== Chay Nhom 2: ATS Scorer + Highlight Lop 2 + Determinism ===")
        results["group_2_scorer"] = run_group_2_scorer()

    if args.group in ("3", "all"):
        print("=== Chay Nhom 3: Hieu nang Cache Miss/Hit & Chat luong AI Rewrite ===")
        results["group_3_cache_rewrite"] = run_group_3_cache_and_rewrite()

    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Da luu ket qua thuc nghiem tai: {out_path}")


if __name__ == "__main__":
    main()
