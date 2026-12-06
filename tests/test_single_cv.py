import sys
import time

# Cấu hình UTF-8 cho console Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from core.ats_scorer import evaluate_cv_ats
from core.domain_classifier import DomainClassifier
from core.intake import extract_cv
from core.llm_advisor import CVAdviceResult, LLMAdvisor
from core.resume_schema import build_markdown_resume
from core.section_parser import parse_cv_sections
from core.skills_extractor import analyze_cv_for_it_scale
from tests.test_utils import get_test_cvs


def run_single_cv_test(cv_index: int = 0, use_llm: bool = True):
    cv_files = get_test_cvs()
    if not cv_files:
        print("Khong tim thay file PDF nao trong thu muc tests!")
        return

    target_idx = max(0, min(cv_index, len(cv_files) - 1))
    target_file = cv_files[target_idx]

    print(f"\nDang chay kiem thu phan tich cho: {target_file.name}")
    print("Dang xu ly boc tach, cham diem thang CNTT va goi co van AI...", flush=True)

    t0 = time.time()

    intake = extract_cv(target_file)
    if not intake.is_valid:
        print(f"File CV khong hop le: {intake.error_message}")
        return

    sections = parse_cv_sections(intake.clean_text)
    detected = DomainClassifier().predict(intake.clean_text).domain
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
    advisor = LLMAdvisor()
    advice = advisor.advise(
        sections=sections,
        ats_score_result=ats_res,
        all_found_skills=skills.all_found_skills,
        structured_markdown=md_content,
        use_llm=use_llm,
    )

    elapsed = time.time() - t0
    mode = "Gemini Live API (Online)" if (use_llm and advisor.is_connected) else "Deterministic Engine (Offline)"

    sep = "=" * 88
    sub_sep = "-" * 88

    print("\n" + sep)
    print(f"  BAO CAO PHAN TICH CV: {target_file.name}")
    print(f"  Che do: {mode} | Nganh: {ats_res.detected_domain.upper()} | Thoi gian: {elapsed:.1f}s")
    print(sep)

    bd = ats_res.breakdown
    print("\n1. DIEM SO TREN THANG CHUAN CNTT:")
    print(f"   - Tong diem ATS       : {ats_res.total_score:.1f} / 100 d ({ats_res.match_level})")
    print(f"   - Diem tach           : Nen tang {ats_res.foundation_score:.1f}/45 | San sang CNTT {ats_res.it_readiness_score:.1f}/55")
    print(
        f"   - Chi tiet 4 tru cot  : Cau truc {bd['section_completeness']:.1f}/20 | "
        f"Ky nang {bd['skill_coverage']:.1f}/40 | Impact {bd['impact_and_metrics']:.1f}/25 | "
        f"Trinh bay {bd['presentation_and_links']:.1f}/15"
    )

    if isinstance(advice, CVAdviceResult):
        print(f"   - Nhan dinh AI (IT)   : {advice.verdict_summary}")

        print("\n" + sub_sep)
        print("2. DIEM MANH & DIEM TRU:")
        for s in advice.score_reasoning.strengths:
            print(f"   [+] {s}")
        for w in advice.score_reasoning.weaknesses:
            print(f"   [-] {w}")

        print("\n" + sub_sep)
        print("3. DE XUAT HANH DONG NGAN GON:")
        for idx, r in enumerate(advice.short_recommendations, 1):
            print(f"   [{idx}] [{r.category}] ({r.priority}): {r.action}")

        print("\n" + sub_sep)
        print("4. VIET LAI MO TA CHUAN GOOGLE XYZ:")
        for idx, bullet in enumerate(advice.rewritten_bullets, 1):
            print(f"   ({idx}) [Goc]: {bullet.original_description}")
            print(f"       [Sua]: {bullet.improved_bullet_point}")

        print("\n" + sub_sep)
        print(f"5. DOI CHIEU JD CNTT: {advice.jd_benchmark_summary}")
    else:
        print(f"   - Che do hieu chinh   : Trai nganh ({advice.source_domain}) -> {advice.recommended_primary_role}")
        print(f"   - San sang chuyen doi : {advice.readiness_score:.1f} / 100 d ({advice.readiness_level})")
        print(f"   - Tom tat             : {advice.executive_summary}")

        print("\n" + sub_sep)
        print("2. BANG CHUNG DATASET (JOBHOP/ESCO & LINKEDIN JDS):")
        print(f"   {advice.dataset_evidence_summary}")

        print("\n" + sub_sep)
        print("3. TOP VI TRI IT-LITE DE XUAT:")
        for idx, role in enumerate(advice.recommended_it_lite_roles, 1):
            print(f"   [{idx}] {role.role_name} (ESCO {role.esco_code}) - Fit: {role.fit_score}/100")

        print("\n" + sub_sep)
        print("4. RE-FRAMING KINH NGHIEM & CAPSTONE DE XUAT:")
        for idx, item in enumerate(advice.reframed_experiences, 1):
            print(f"   ({idx}) [Goc]: {item.original_experience}")
            print(f"       [Sua]: {item.reframed_bullet_point}")
        if advice.capstone_projects:
            cap = advice.capstone_projects[0]
            print(f"   - Do an cau noi: {cap.title} ({cap.target_role})")

    print(sep + "\n")


if __name__ == "__main__":
    args = sys.argv[1:]
    offline_flag = "--offline" in args
    idx = next((int(a) for a in args if a.isdigit()), 0)
    run_single_cv_test(idx, use_llm=not offline_flag)
