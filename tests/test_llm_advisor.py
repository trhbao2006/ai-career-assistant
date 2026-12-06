import os
import time

try:
    import pytest
    skip_live_llm = pytest.mark.skipif(
        os.getenv("RUN_LIVE_LLM_TEST") != "true",
        reason="Bỏ qua gọi live Gemini API khi chạy pytest hàng loạt. Chạy riêng bằng: python -m tests.test_llm_advisor",
    )
except ImportError:
    def skip_live_llm(func):
        return func

from core.ats_scorer import evaluate_cv_ats
from core.domain_classifier import DomainClassifier
from core.intake import extract_cv
from core.llm_advisor import CVAdviceResult, LLMAdvisor
from core.resume_schema import build_markdown_resume
from core.section_parser import parse_cv_sections
from core.skills_extractor import analyze_cv_for_it_scale
from tests.test_utils import get_test_cvs, render_table, truncate_text


@skip_live_llm
def test_stage5_samples():
    cv_files = get_test_cvs()
    if not cv_files:
        print("Khong tim thay file PDF nao!")
        return

    advisor = LLMAdvisor()
    classifier = DomainClassifier()
    mode = "Gemini Live API (Online)" if advisor.is_connected else "Deterministic Fallback (Offline)"

    print("\nKhoi chay Kiem thu Chang 5: Co van AI 2 nhanh (Thang CNTT + Hieu chinh Dataset)")
    print(f"Che do hoat dong: {mode}")
    print(f"Dang phan tich lan luot {len(cv_files)} CV mau...\n", flush=True)

    headers_summary = [
        "STT",
        "Tên File CV",
        "Nhánh AI",
        "Điểm",
        "Xếp loại",
        "Điểm sáng chính",
        "Cần bổ sung",
        "Đề xuất",
    ]
    alignments_summary = ["center", "left", "center", "center", "center", "left", "left", "center"]
    rows_summary = []

    featured_advice = None
    featured_file = ""

    for idx, pdf_path in enumerate(cv_files, 1):
        t0 = time.time()
        print(f"   [{idx}/{len(cv_files)}] Phan tich: {pdf_path.name[:28]}...", end=" ", flush=True)

        intake = extract_cv(pdf_path)
        if not intake.is_valid:
            print("(Bo qua - file khong hop le)", flush=True)
            continue

        sections = parse_cv_sections(intake.clean_text)
        detected = classifier.predict(intake.clean_text).domain
        skills = analyze_cv_for_it_scale(sections, detected_domain=detected)
        ats_res = evaluate_cv_ats(
            sections=sections,
            all_found_skills=skills.all_found_skills,
            explicit_skills=skills.explicit_skills,
            implicit_skills=skills.implicit_skills,
            domain="it",
            detected_domain=detected,
            origin_domain_skills=skills.origin_domain_skills,
        )
        md_content = build_markdown_resume(sections, skills, ats_res.missing_skills)

        advice = advisor.advise(
            sections=sections,
            ats_score_result=ats_res,
            all_found_skills=skills.all_found_skills,
            structured_markdown=md_content,
        )

        elapsed = time.time() - t0
        print(f"Xong ({elapsed:.1f}s)", flush=True)

        if isinstance(advice, CVAdviceResult):
            branch_label = "IT Advisor"
            score_val = advice.overall_score
            level_val = advice.match_level
            str_preview = truncate_text(advice.score_reasoning.strengths[0], 28) if advice.score_reasoning.strengths else "-"
            weak_preview = truncate_text(advice.score_reasoning.weaknesses[0], 28) if advice.score_reasoning.weaknesses else "-"
            rec_count = len(advice.short_recommendations)
        else:
            branch_label = f"Cross ({advice.source_domain})"
            score_val = advice.readiness_score
            level_val = advice.readiness_level
            str_preview = truncate_text(advice.transferable_strengths[0], 28) if advice.transferable_strengths else "-"
            weak_preview = truncate_text(advice.skill_gaps_for_transition[0], 28) if advice.skill_gaps_for_transition else "-"
            rec_count = len(advice.quick_actions)

        rows_summary.append([
            str(idx),
            truncate_text(pdf_path.name, 26),
            branch_label,
            f"{score_val:.1f} d",
            level_val,
            str_preview,
            weak_preview,
            f"{rec_count} muc",
        ])

        if not featured_advice:
            featured_advice = advice
            featured_file = pdf_path.name

    render_table(
        headers=headers_summary,
        rows=rows_summary,
        title=f"KẾT QUẢ KIỂM THỬ CHẶNG 5: CỐ VẤN AI 2 NHÁNH ({mode})",
        alignments=alignments_summary,
    )

    if not featured_advice:
        return

    print("\n" + "=" * 92)
    print(f"  CHI TIET NHAN XET TIEU BIEU (File: {featured_file})")
    print("=" * 92)
    if isinstance(featured_advice, CVAdviceResult):
        print(f"Diem thang CNTT : {featured_advice.overall_score:.1f}/100 ({featured_advice.match_level})")
        print(f"Nhan dinh       : {featured_advice.verdict_summary}")
        print(f"Doi chieu JD    : {featured_advice.jd_benchmark_summary}")
        for idx, b in enumerate(featured_advice.rewritten_bullets, 1):
            print(f"  [{idx}] Truoc: {b.original_description}")
            print(f"      Sau  : {b.improved_bullet_point}")
    else:
        print(f"Nganh goc       : {featured_advice.source_domain} -> Goi y chinh: {featured_advice.recommended_primary_role}")
        print(f"San sang        : {featured_advice.readiness_score:.1f}/100 ({featured_advice.readiness_level})")
        print(f"Bang chung      : {featured_advice.dataset_evidence_summary}")
        for idx, item in enumerate(featured_advice.reframed_experiences, 1):
            print(f"  [{idx}] Truoc: {item.original_experience}")
            print(f"      Sau  : {item.reframed_bullet_point}")


if __name__ == "__main__":
    test_stage5_samples()
