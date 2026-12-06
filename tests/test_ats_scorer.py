from core.ats_scorer import evaluate_cv_ats
from core.domain_classifier import DomainClassifier
from core.intake import extract_cv
from core.section_parser import parse_cv_sections
from core.skills_extractor import analyze_cv_for_it_scale
from tests.test_utils import get_test_cvs, render_table, truncate_text

# JD mẫu CNTT để kiểm thử đối chiếu trực tiếp trên thang chuẩn CNTT
SAMPLE_JD = """
Tuyển dụng Software Developer / IT Engineer Fresher - Junior:
- Thành thạo Python (FastAPI/Django) hoặc Java (Spring Boot) hoặc JavaScript/TypeScript.
- Có kinh nghiệm làm việc với cơ sở dữ liệu (PostgreSQL / MySQL / Redis) và RESTful API.
- Nắm vững OOP, Unit Testing, Git, Docker và quy trình CI/CD.
"""


def test_stage4_samples():
    cv_files = get_test_cvs()
    if not cv_files:
        print("Khong tim thay file PDF nao!")
        return

    classifier = DomainClassifier()

    # Bảng 1: Chi tiết 4 trụ cột điểm ATS trên thang chuẩn CNTT
    headers_breakdown = [
        "STT",
        "Tên File CV",
        "Cấu trúc (/20)",
        "Kỹ năng (/40)",
        "Impact (/25)",
        "Trình bày (/15)",
        "TỔNG ĐIỂM",
        "Xếp loại",
    ]
    alignments_breakdown = ["center", "left", "center", "center", "center", "center", "right", "center"]
    rows_breakdown = []

    # Bảng 2: So sánh thang chuẩn CNTT mặc định vs Custom IT JD
    headers_compare = [
        "STT",
        "Tên File CV",
        "Ngành",
        "Nền tảng (/45)",
        "Sẵn sàng IT (/55)",
        "Thang CNTT",
        "Custom JD",
        "Missing Skills",
    ]
    alignments_compare = ["center", "left", "center", "center", "center", "center", "center", "left"]
    rows_compare = []

    total_it_score = 0.0
    valid_count = 0

    for idx, pdf_path in enumerate(cv_files, 1):
        intake_res = extract_cv(pdf_path)
        if not intake_res.is_valid:
            continue

        valid_count += 1
        sections = parse_cv_sections(intake_res.clean_text)
        detected = classifier.predict(intake_res.clean_text).domain
        skills = analyze_cv_for_it_scale(sections, detected_domain=detected)

        res_it = evaluate_cv_ats(
            sections=sections,
            all_found_skills=skills.all_found_skills,
            explicit_skills=skills.explicit_skills,
            implicit_skills=skills.implicit_skills,
            domain="it",
            detected_domain=detected,
            origin_domain_skills=skills.origin_domain_skills,
        )
        total_it_score += res_it.total_score
        b = res_it.breakdown

        rows_breakdown.append([
            str(idx),
            truncate_text(pdf_path.name, 32),
            f"{b['section_completeness']:.1f}",
            f"{b['skill_coverage']:.1f}",
            f"{b['impact_and_metrics']:.1f}",
            f"{b['presentation_and_links']:.1f}",
            f"{res_it.total_score:.1f} d",
            res_it.match_level,
        ])

        res_jd = evaluate_cv_ats(
            sections=sections,
            all_found_skills=skills.all_found_skills,
            explicit_skills=skills.explicit_skills,
            implicit_skills=skills.implicit_skills,
            jd_text=SAMPLE_JD,
            domain="it",
            detected_domain=detected,
            origin_domain_skills=skills.origin_domain_skills,
        )

        missing_flat = [s for lst in res_it.missing_skills.values() for s in lst]
        missing_preview = truncate_text(", ".join(missing_flat), 38) if missing_flat else "(Đạt kỳ vọng)"

        rows_compare.append([
            str(idx),
            truncate_text(pdf_path.name, 28),
            res_it.detected_domain.upper(),
            f"{res_it.foundation_score:.1f}",
            f"{res_it.it_readiness_score:.1f}",
            f"{res_it.total_score:.1f}",
            f"{res_jd.total_score:.1f}",
            missing_preview,
        ])

    render_table(
        headers=headers_breakdown,
        rows=rows_breakdown,
        title="KẾT QUẢ KIỂM THỬ CHẶNG 4: BẢNG ĐIỂM ATS 4 TRỤ CỘT (THANG CHUẨN CNTT)",
        alignments=alignments_breakdown,
    )

    render_table(
        headers=headers_compare,
        rows=rows_compare,
        title="SO SÁNH THANG CHUẨN CNTT MẶC ĐỊNH vs CUSTOM IT JD",
        alignments=alignments_compare,
    )

    avg_score = round(total_it_score / max(valid_count, 1), 1)
    print(f"Diem ATS trung binh tren thang CNTT ({valid_count} CV): {avg_score} / 100 diem\n")


if __name__ == "__main__":
    test_stage4_samples()
