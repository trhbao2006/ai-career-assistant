"""Giao diện Web Dashboard Streamlit cho hệ thống AI Career Assistant v2."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from core.ats_scorer import compute_breakdown_scores, evaluate_ats
from core.cv_highlighter import build_cv_highlight_report, render_cv_highlight_html
from core.database import (
    AnalysisRecord,
    DEFAULT_DB_PATH,
    delete_analysis,
    get_analysis_by_id,
    get_cached_payload,
    list_analyses,
    save_analysis,
    set_cached_payload,
)
from core.intake import extract_cv
from core.llm_advisor import format_coaching_markdown, generate_cv_coaching
from core.llm_client import GeminiClient, LLMClientError, MissingAPIKeyError, has_configured_api_key
from core.parsers import MIN_JD_CHARS, extract_jd_requirements, parse_resume_markdown
from core.schemas import (
    ATSParseReport,
    ATSScoreResult,
    ATSSubScores,
    CVCoachingResult,
    JobRequirements,
    ParsedResume,
    WritingQualityReport,
)

SAMPLE_JDS_JSON_PATH = Path("dataset/linkedin_jds/sample_jds_by_domain.json")

BUILTIN_SAMPLE_JDS: Dict[str, str] = {
    "CNTT - Backend Developer (Mẫu VI)": (
        "Vị trí: Backend Developer (Fresher - Junior)\n"
        "- Thành thạo Python (FastAPI/Django) hoặc Node.js / Java (Spring Boot).\n"
        "- Kinh nghiệm làm việc với cơ sở dữ liệu PostgreSQL / MySQL, Redis và thiết kế RESTful API.\n"
        "- Nắm vững Git, Docker, viết Unit Test và tối ưu hiệu năng truy vấn."
    ),
    "Dữ liệu - Data / Business Analyst (Mẫu VI)": (
        "Vị trí: Data Analyst / Business Analyst\n"
        "- Thành thạo SQL truy vấn tổng hợp dữ liệu, Excel nâng cao và trực quan hóa trên Power BI hoặc Tableau.\n"
        "- Có khả năng phân tích chỉ số KPI kinh doanh, làm sạch dữ liệu bằng Python là lợi thế.\n"
        "- Kỹ năng thu thập yêu cầu nghiệp vụ, viết báo cáo insight và giao tiếp với các phòng ban."
    ),
    "Kinh tế - Digital Marketing Executive (Mẫu VI)": (
        "Vị trí: Digital Marketing Executive\n"
        "- Lập kế hoạch và triển khai chiến dịch quảng cáo trên Facebook Ads, Google Ads và SEO.\n"
        "- Theo dõi chỉ số chuyển đổi ROI/ROAS bằng Google Analytics, tối ưu nội dung và ngân sách.\n"
        "- Phối hợp với đội thiết kế xây dựng landing page và báo cáo hiệu quả hàng tuần."
    ),
    "Tài chính - Kế toán Tổng hợp (Mẫu VI)": (
        "Vị trí: Kế toán Tổng hợp\n"
        "- Thực hiện hạch toán chứng từ, kê khai thuế GTGT/TNDN và lập báo cáo tài chính định kỳ.\n"
        "- Thành thạo phần mềm kế toán MISA, Excel nâng cao và nắm vững chuẩn mực kế toán Việt Nam (VAS).\n"
        "- Cẩn thận, trung thực, có kinh nghiệm quyết toán thuế và đối chiếu công nợ."
    ),
    "Nhân sự - Chuyên viên Tuyển dụng HR (Mẫu VI)": (
        "Vị trí: Chuyên viên Tuyển dụng (Talent Acquisition / HR)\n"
        "- Quản lý quy trình tuyển dụng end-to-end: đăng tin, sàng lọc CV, phỏng vấn đánh giá và onboarding.\n"
        "- Sử dụng thành thạo LinkedIn Recruiter, hệ thống ATS và các kênh tuyển dụng việc làm.\n"
        "- Kỹ năng giao tiếp, xây dựng thương hiệu tuyển dụng và tổng hợp báo cáo chỉ số tuyển dụng."
    ),
}


def _clean_ascii_punct(text: str) -> str:
    return (text or "").replace("\u2013", "-").replace("\u2014", "-").replace("\u2022", "-").strip()


def load_sample_jds(json_path: Path = SAMPLE_JDS_JSON_PATH) -> Dict[str, str]:
    """Tải danh sách JD mẫu đa ngành (kết hợp mẫu tiếng Việt và trích mẫu LinkedIn JDs)."""
    samples = dict(BUILTIN_SAMPLE_JDS)
    path = Path(json_path)
    if not path.exists():
        return samples

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for domain_key, items in raw.items():
                if not isinstance(items, list):
                    continue
                for item in items[:2]:
                    if not isinstance(item, dict):
                        continue
                    title = _clean_ascii_punct(str(item.get("title") or ""))
                    desc = _clean_ascii_punct(str(item.get("description") or ""))
                    if not title or len(desc) < 40:
                        continue
                    label = f"{domain_key} - {title[:45]} (LinkedIn)"
                    samples[label] = f"Position: {title}\n{desc[:1500]}"
    except Exception:
        pass
    return samples


def run_cv_jd_evaluation(
    file_bytes: bytes,
    file_name: str,
    jd_text: str,
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    db_path: Optional[Path] = DEFAULT_DB_PATH,
    llm_client: Optional[Any] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Chạy trọn luồng đánh giá CV (PDF/DOCX) theo JD bắt buộc bằng Markdown + Gemini + ATS."""
    cleaned_jd = (jd_text or "").strip()
    if len(cleaned_jd) < MIN_JD_CHARS:
        return {
            "ok": False,
            "error": f"Vui lòng nhập nội dung Job Description (JD) tối thiểu {MIN_JD_CHARS} ký tự để đối chiếu.",
        }

    intake = extract_cv(file_bytes, file_name=file_name)
    if not intake.is_valid:
        return {"ok": False, "error": intake.error_message or "Không thể đọc nội dung tệp CV."}

    try:
        active_client = llm_client or GeminiClient(api_key=api_key, model_name=model_name)
    except MissingAPIKeyError as exc:
        return {"ok": False, "error": str(exc)}

    cache_get = None
    cache_set = None
    if use_cache and db_path is not None:
        cache_get = lambda key: get_cached_payload(key, db_path=db_path)
        cache_set = lambda key, kind, payload, mdl: set_cached_payload(
            key, kind, payload, model_used=mdl, db_path=db_path
        )

    try:
        parsed_resume = parse_resume_markdown(
            intake.markdown_text,
            llm_client=active_client,
            cache_get=cache_get,
            cache_set=cache_set,
        )
        jd_requirements = extract_jd_requirements(
            cleaned_jd,
            llm_client=active_client,
            cache_get=cache_get,
            cache_set=cache_set,
        )
        ats_result = evaluate_ats(parsed_resume, jd_requirements)
        coaching = generate_cv_coaching(
            resume=parsed_resume,
            jd=jd_requirements,
            ats_result=ats_result,
            parse_report=intake.parse_report,
            llm_client=active_client,
            jd_text=cleaned_jd,
        )
    except (LLMClientError, ValueError) as exc:
        return {"ok": False, "error": f"Lỗi khi phân tích bằng Gemini AI: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"Lỗi hệ thống không mong muốn: {exc}"}

    model_used = str(getattr(active_client, "last_used_model", "") or "")
    report_markdown = format_coaching_markdown(
        file_name=file_name,
        resume=parsed_resume,
        jd=jd_requirements,
        ats_result=ats_result,
        parse_report=intake.parse_report,
        coaching=coaching,
    )

    record_id: Optional[int] = None
    if db_path is not None:
        record_id = save_analysis(
            file_name=file_name,
            jd_text=cleaned_jd,
            markdown_resume=intake.markdown_text,
            parsed_resume=parsed_resume,
            jd_requirements=jd_requirements,
            ats_result=ats_result,
            parse_report=intake.parse_report,
            coaching=coaching,
            model_used=model_used,
            db_path=db_path,
        )

    candidate_name = (parsed_resume.personal_info.name or Path(file_name).stem).strip()
    return {
        "ok": True,
        "record_id": record_id,
        "file_name": file_name,
        "candidate_name": candidate_name,
        "target_role": jd_requirements.role or "Chưa rõ vị trí",
        "target_company": jd_requirements.company or "",
        "model_used": model_used,
        "jd_text": cleaned_jd,
        "markdown_resume": intake.markdown_text,
        "parsed_resume": parsed_resume.model_dump(),
        "jd_requirements": jd_requirements.model_dump(),
        "ats_result": ats_result.model_dump(),
        "parse_report": intake.parse_report.model_dump(),
        "coaching": coaching.model_dump(),
        "report_markdown": report_markdown,
        "created_at": "",
    }


def record_to_view_payload(rec: AnalysisRecord) -> Dict[str, Any]:
    """Chuyển bản ghi lịch sử SQLite sang cùng cấu trúc payload hiển thị trên UI."""
    parsed_resume = ParsedResume.model_validate(rec.parsed_resume)
    jd_requirements = JobRequirements.model_validate(rec.jd_requirements)
    ats_result = ATSScoreResult.model_validate(rec.ats_result)
    bd = ats_result.breakdown
    if bd.ats_score is None and bd.content_score is None and bd.jd_match_score is None:
        ats_result.breakdown = compute_breakdown_scores(
            ats_result.sub_scores,
            ats_result.writing_quality,
        )
    parse_report = ATSParseReport.model_validate(rec.parse_report)
    coaching = CVCoachingResult.model_validate(rec.coaching)

    report_md = format_coaching_markdown(
        file_name=rec.file_name,
        resume=parsed_resume,
        jd=jd_requirements,
        ats_result=ats_result,
        parse_report=parse_report,
        coaching=coaching,
    )

    return {
        "ok": True,
        "record_id": rec.id,
        "file_name": rec.file_name,
        "candidate_name": rec.candidate_name or Path(rec.file_name).stem,
        "target_role": rec.target_role or "Chưa rõ vị trí",
        "target_company": rec.target_company or "",
        "model_used": rec.model_used,
        "jd_text": rec.jd_text,
        "markdown_resume": rec.markdown_resume,
        "parsed_resume": parsed_resume.model_dump(),
        "jd_requirements": jd_requirements.model_dump(),
        "ats_result": ats_result.model_dump(),
        "parse_report": parse_report.model_dump(),
        "coaching": coaching.model_dump(),
        "report_markdown": report_md,
        "created_at": rec.created_at,
    }


@st.cache_data
def _get_cached_sample_jds() -> Dict[str, str]:
    return load_sample_jds()


def _format_subscore_val(val: Optional[float]) -> float:
    return float(val) if val is not None else 0.0


def _resolve_breakdown_dict(ats: Dict[str, Any]) -> Dict[str, Optional[float]]:
    bd = ats.get("breakdown") or {}
    jd_val = bd.get("jd_match_score")
    ats_val = bd.get("ats_score")
    content_val = bd.get("content_score")
    if jd_val is None and ats_val is None and content_val is None:
        sub = ATSSubScores.model_validate(ats.get("sub_scores") or {})
        writing = WritingQualityReport.model_validate(ats.get("writing_quality") or {})
        computed = compute_breakdown_scores(sub, writing)
        return {
            "jd_match_score": computed.jd_match_score,
            "ats_score": computed.ats_score,
            "content_score": computed.content_score,
        }
    return {
        "jd_match_score": jd_val,
        "ats_score": ats_val,
        "content_score": content_val,
    }


def _render_breakdown_tab(payload: Dict[str, Any]) -> None:
    ats = payload.get("ats_result") or {}
    sub = ats.get("sub_scores") or {}
    parse_report = payload.get("parse_report") or {}
    writing = ats.get("writing_quality") or {}
    bd = _resolve_breakdown_dict(ats)

    writing_sub_val = sub.get("writing_quality")
    if writing_sub_val is None and int(writing.get("total_bullets", 0) or 0) > 0:
        writing_sub_val = writing.get("score")

    c_group, c_detail = st.columns(2)
    with c_group:
        st.subheader("3 nhóm điểm thành phần")
        group_rows: List[Dict[str, Any]] = [
            {"Nhóm": "1. Khớp JD (75%)", "Điểm": _format_subscore_val(bd.get("jd_match_score"))},
            {"Nhóm": "2. Tương thích ATS (15%)", "Điểm": _format_subscore_val(bd.get("ats_score"))},
            {"Nhóm": "3. Nội dung & Hành văn (10%)", "Điểm": _format_subscore_val(bd.get("content_score"))},
        ]
        st.bar_chart(pd.DataFrame(group_rows).set_index("Nhóm")["Điểm"])

    with c_detail:
        st.subheader("Chi tiết 6 trụ cột")
        detail_rows: List[Dict[str, Any]] = [
            {"Thành phần": "1. Khớp từ khóa (40%)", "Điểm": _format_subscore_val(sub.get("keyword_match"))},
            {"Thành phần": "2. Độ phủ kỹ năng (20%)", "Điểm": _format_subscore_val(sub.get("skills_coverage"))},
            {"Thành phần": "3. Khớp chức danh (15%)", "Điểm": _format_subscore_val(sub.get("title_match"))},
            {"Thành phần": "4. Đầy đủ cấu trúc (10%)", "Điểm": _format_subscore_val(sub.get("section_completeness"))},
            {"Thành phần": "5. Đồng nhất ngày tháng (5%)", "Điểm": _format_subscore_val(sub.get("date_consistency"))},
            {"Thành phần": "6. Hành văn & Số liệu (10%)", "Điểm": _format_subscore_val(writing_sub_val)},
        ]
        st.bar_chart(pd.DataFrame(detail_rows).set_index("Thành phần")["Điểm"])

    unscored_notes = []
    if sub.get("title_match") is None:
        unscored_notes.append("Khớp chức danh (JD chưa ghi rõ chức danh)")
    if sub.get("date_consistency") is None:
        unscored_notes.append("Đồng nhất ngày tháng (CV có ít hơn 2 mốc thời gian)")
    if sub.get("writing_quality") is None and int(writing.get("total_bullets", 0) or 0) == 0:
        unscored_notes.append("Hành văn & Số liệu (CV chưa có gạch đầu dòng kinh nghiệm/dự án)")
    if unscored_notes:
        st.caption("Mục không đủ dữ liệu để chấm đã được tự phân bổ lại trọng số: " + "; ".join(unscored_notes))

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("#### Từ khóa & Kỹ năng đã khớp")
        matched_kw = ats.get("matched_keywords") or []
        st.markdown(f"**Từ khóa JD đã khớp ({len(matched_kw)}):** {', '.join(matched_kw) or 'Chưa khớp từ khóa nào.'}")
        matched_req = ats.get("matched_required_skills") or []
        st.markdown(
            f"**Kỹ năng bắt buộc đạt ({len(matched_req)}):** {', '.join(matched_req) or 'Chưa ghi nhận.'}"
        )
        unlisted = ats.get("unlisted_evidence_skills") or []
        if unlisted:
            st.info(f"Kỹ năng có làm trong Kinh nghiệm/Dự án nhưng quên ghi ở mục Skills: {', '.join(unlisted)}")

    with col_right:
        st.markdown("#### Lỗ hổng kỹ năng & Cảnh báo ATS")
        missing_req = ats.get("missing_required_skills") or []
        if missing_req:
            st.error(f"Kỹ năng bắt buộc còn thiếu ({len(missing_req)}): {', '.join(missing_req)}")
        else:
            st.success("Không thiếu kỹ năng bắt buộc nào được trích từ JD.")

        missing_pref = ats.get("missing_preferred_skills") or []
        if missing_pref:
            st.markdown(f"**Kỹ năng ưu tiên còn thiếu:** {', '.join(missing_pref)}")

        missing_kw = ats.get("missing_keywords") or []
        if missing_kw:
            st.markdown(f"**Từ khóa JD còn thiếu:** {', '.join(missing_kw)}")

        unverified = ats.get("unverified_skills") or []
        if unverified:
            st.warning(
                f"Cảnh báo Keyword Stuffing ({len(unverified)} kỹ năng chỉ liệt kê ở Skills nhưng chưa thấy trong Kinh nghiệm/Dự án): "
                + ", ".join(unverified)
            )

    improvements = ats.get("score_improvements") or []
    if improvements:
        st.markdown("#### Lộ trình cải thiện & Dự báo mức tăng điểm ATS (+điểm)")
        imp_rows = [
            {
                "Hạng mục": f"{imp.get('category', '')} - {imp.get('title', '')}",
                "Tăng dự kiến": (
                    f"+{float(imp.get('estimated_gain', 0.0)):.1f} điểm"
                    if float(imp.get("estimated_gain", 0.0) or 0.0) > 0
                    else "Khuyến nghị"
                ),
                "Chi tiết": imp.get("detail", ""),
            }
            for imp in improvements
        ]
        st.dataframe(pd.DataFrame(imp_rows), use_container_width=True, hide_index=True)
    else:
        recs = ats.get("recommendations") or []
        if recs:
            st.markdown("#### Khuyến nghị kỹ thuật từ bộ chấm ATS")
            for r in recs:
                st.markdown(f"- {r}")

    st.divider()
    st.markdown("#### Kiểm tra khả năng đọc tài liệu (ATS Parse Check)")
    checks = parse_report.get("checks") or []
    if checks:
        chk_df = pd.DataFrame(checks).rename(
            columns={"check_id": "Tiêu chí", "status": "Trạng thái", "message": "Chi tiết"}
        )
        st.dataframe(chk_df, use_container_width=True, hide_index=True)


def _render_highlight_tab(payload: Dict[str, Any]) -> None:
    ats = payload.get("ats_result") or {}
    writing_data = ats.get("writing_quality") or {}
    parse_data = payload.get("parse_report") or {}
    resume_data = payload.get("parsed_resume") or {}

    parsed_resume = ParsedResume.model_validate(resume_data)
    writing_report = WritingQualityReport.model_validate(writing_data)
    parse_report = ATSParseReport.model_validate(parse_data) if parse_data else None
    highlight_report = build_cv_highlight_report(parsed_resume, writing_report, parse_report)

    st.subheader("Đánh dấu lỗi trực tiếp trên bản xem trước CV")
    counts = highlight_report.category_counts
    h1, h2, h3 = st.columns(3)
    h1.metric("Câu quá dài (>40 từ)", counts.get("too_long", 0))
    h2.metric("Thiếu số liệu", counts.get("missing_metric", 0))
    h3.metric("Sai định dạng / Hành văn", counts.get("format_issue", 0))

    total_b = writing_report.total_bullets
    quant_b = writing_report.quantified_bullets
    pct_b = (quant_b / total_b * 100.0) if total_b > 0 else 0.0
    st.caption(
        f"Số câu mô tả có số liệu định lượng: {quant_b}/{total_b} ({pct_b:.0f}%, mục tiêu >= 50%) | "
        f"Điểm Nội dung: {writing_report.score:.1f}/100"
    )

    preview_html = render_cv_highlight_html(highlight_report)
    st.markdown(preview_html, unsafe_allow_html=True)


def _render_rewrite_tab(payload: Dict[str, Any]) -> None:
    coaching = payload.get("coaching") or {}

    st.subheader("Gợi ý viết lại chuẩn STAR / Google XYZ (AI Rewrite)")
    st.caption(
        "Các đề xuất chỉ sắp xếp lại và bổ sung khung công thức chuẩn từ dữ liệu thật của CV, "
        "tuyệt đối không tự bịa số liệu hoặc kinh nghiệm."
    )

    improved_summary = (coaching.get("improved_summary") or "").strip()
    if improved_summary:
        with st.container(border=True):
            st.markdown("#### Gợi ý viết lại đoạn Tóm tắt (Summary)")
            st.code(improved_summary, language=None)

    rewrites = coaching.get("bullet_rewrites") or []
    if rewrites:
        st.markdown("#### Gợi ý viết lại các gạch đầu dòng yếu / thiếu số liệu")
        for idx, item in enumerate(rewrites, 1):
            formula_tag = (item.get("formula") or "Google XYZ").strip()
            with st.container(border=True):
                st.markdown(f"**Gợi ý {idx} [{formula_tag}] - {item.get('location', '')}**")
                st.markdown(f"*Câu gốc:* {item.get('original_bullet', '')}")
                st.code(item.get("improved_bullet", ""), language=None)
                if item.get("metric_hint"):
                    st.markdown(f"**Gợi ý số liệu cần đo:** {item['metric_hint']}")
                kws = ", ".join(item.get("target_keywords") or []) or "-"
                st.caption(f"Từ khóa mục tiêu: {kws} | Lý do: {item.get('reason', '')}")
    elif not improved_summary:
        st.success("Không phát hiện câu mô tả yếu hoặc đoạn Tóm tắt cần viết lại thêm.")


def _render_result_view(payload: Dict[str, Any]) -> None:
    ats = payload.get("ats_result") or {}
    parse_report = payload.get("parse_report") or {}
    bd = _resolve_breakdown_dict(ats)

    meta_parts = [
        f"**Ứng viên:** {payload.get('candidate_name') or '-'}",
        f"**Vị trí JD:** {payload.get('target_role') or '-'}",
        f"**Tệp:** `{payload.get('file_name') or '-'}`",
    ]
    if payload.get("model_used"):
        meta_parts.append(f"**Model:** `{payload['model_used']}`")
    if payload.get("created_at"):
        meta_parts.append(f"**Lưu lúc:** {payload['created_at']}")
    st.markdown(" | ".join(meta_parts))

    jd_val = bd.get("jd_match_score")
    ats_val = bd.get("ats_score")
    content_val = bd.get("content_score")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "Điểm tổng hợp",
        f"{float(ats.get('overall_score', 0.0)):.1f} / 100",
        delta=str(ats.get("match_level") or "-"),
        delta_color="off",
    )
    m2.metric("Điểm Khớp JD (75%)", f"{float(jd_val):.1f} / 100" if jd_val is not None else "-")
    m3.metric("Điểm ATS (15%)", f"{float(ats_val):.1f} / 100" if ats_val is not None else "-")
    m4.metric("Điểm Nội dung (10%)", f"{float(content_val):.1f} / 100" if content_val is not None else "-")

    stem = Path(payload.get("file_name") or "cv").stem
    rec_key = payload.get("record_id") or "latest"
    dl_c1, dl_c2 = st.columns(2)
    dl_c1.download_button(
        label="Tải báo cáo 3 lớp (.md)",
        data=(payload.get("report_markdown") or "").encode("utf-8"),
        file_name=f"{stem}_danh_gia_cv.md",
        mime="text/markdown",
        use_container_width=True,
        key=f"dl_report_md_{rec_key}",
    )
    export_json = json.dumps(
        {
            "file_name": payload.get("file_name"),
            "candidate_name": payload.get("candidate_name"),
            "target_role": payload.get("target_role"),
            "ats_result": payload.get("ats_result"),
            "parse_report": payload.get("parse_report"),
            "coaching": payload.get("coaching"),
        },
        ensure_ascii=False,
        indent=2,
    )
    dl_c2.download_button(
        label="Tải kết quả (.json)",
        data=export_json.encode("utf-8"),
        file_name=f"{stem}_danh_gia_cv.json",
        mime="application/json",
        use_container_width=True,
        key=f"dl_report_json_{rec_key}",
    )

    warn_checks = [
        c for c in (parse_report.get("checks") or [])
        if c.get("status") in ("warn", "fail")
    ]
    if warn_checks:
        st.warning(
            "Lưu ý đọc tài liệu ATS: " + "; ".join(c.get("message", "") for c in warn_checks)
        )

    tab1, tab2, tab3 = st.tabs([
        "1. Điểm thành phần (Breakdown)",
        "2. Đánh dấu lỗi trên CV (Highlight)",
        "3. Gợi ý viết lại (AI Rewrite)",
    ])
    with tab1:
        _render_breakdown_tab(payload)
    with tab2:
        _render_highlight_tab(payload)
    with tab3:
        _render_rewrite_tab(payload)


def main() -> None:
    st.set_page_config(page_title="AI Career Assistant - Danh gia CV theo JD", layout="wide")
    st.title("AI Career Assistant - Đánh giá CV theo Job Description")
    st.caption(
        "Chuyển CV (PDF/DOCX) sang Markdown, dùng Gemini LLM bóc tách cấu trúc, "
        "chấm điểm ATS minh bạch theo chuẩn Resume Matcher và đề xuất cải thiện cụ thể."
    )

    sample_jds = _get_cached_sample_jds()
    if "active_payload" not in st.session_state:
        st.session_state["active_payload"] = None
    if "jd_text_input" not in st.session_state:
        st.session_state["jd_text_input"] = ""
    if "last_sample_choice" not in st.session_state:
        st.session_state["last_sample_choice"] = "Tự nhập JD riêng"

    with st.sidebar:
        st.header("Cấu hình đánh giá")

        manual_api_key = st.text_input(
            "GEMINI_API_KEY (tùy chọn nếu đã có .env)",
            type="password",
            help="Hệ thống bắt buộc có GEMINI_API_KEY để bóc tách CV/JD và sinh gợi ý cải thiện.",
        )
        key_ready = has_configured_api_key(manual_api_key)
        if key_ready:
            st.success("GEMINI_API_KEY đã sẵn sàng.")
        else:
            st.error("Chưa phát hiện GEMINI_API_KEY. Hãy cấu hình tệp .env hoặc nhập khóa ở trên.")

        uploaded_file = st.file_uploader("1. Tải lên CV (PDF hoặc DOCX)", type=["pdf", "docx"])

        sample_options = ["Tự nhập JD riêng"] + list(sample_jds.keys())
        selected_sample = st.selectbox("2. Chọn nhanh JD mẫu đa ngành (tùy chọn)", options=sample_options)
        if selected_sample != st.session_state["last_sample_choice"]:
            st.session_state["last_sample_choice"] = selected_sample
            if selected_sample in sample_jds:
                st.session_state["jd_text_input"] = sample_jds[selected_sample]

        jd_text = st.text_area(
            "3. Nội dung JD mục tiêu (bắt buộc)",
            key="jd_text_input",
            height=170,
            placeholder="Dán mô tả công việc (Job Description) muốn đối chiếu tại đây...",
        )

        analyze_clicked = st.button(
            "Đánh giá CV theo JD",
            type="primary",
            use_container_width=True,
            disabled=not key_ready,
        )

        st.divider()
        st.subheader("Lịch sử đánh giá (SQLite)")
        history_items = list_analyses(limit=15, db_path=DEFAULT_DB_PATH)
        if not history_items:
            st.caption("Chưa có phiên đánh giá nào được lưu.")
        else:
            for item in history_items:
                rec_id = item["id"]
                role_txt = item["target_role"] or "JD"
                label = f"#{rec_id} {item['file_name']} - {role_txt[:18]} ({item['overall_score']:.0f}d)"
                c_lbl, c_view, c_del = st.columns([5, 2, 2])
                c_lbl.caption(label)
                if c_view.button("Xem", key=f"view_hist_{rec_id}"):
                    rec = get_analysis_by_id(rec_id, db_path=DEFAULT_DB_PATH)
                    if rec is not None:
                        st.session_state["active_payload"] = record_to_view_payload(rec)
                        st.rerun()
                if c_del.button("Xóa", key=f"del_hist_{rec_id}"):
                    delete_analysis(rec_id, db_path=DEFAULT_DB_PATH)
                    active = st.session_state.get("active_payload")
                    if active and active.get("record_id") == rec_id:
                        st.session_state["active_payload"] = None
                    st.rerun()

    if analyze_clicked:
        if uploaded_file is None:
            st.warning("Vui lòng tải lên một tệp CV định dạng PDF hoặc DOCX.")
        elif len((jd_text or "").strip()) < MIN_JD_CHARS:
            st.warning("Vui lòng nhập đầy đủ nội dung Job Description (JD) trước khi bấm Đánh giá.")
        else:
            with st.spinner("Đang chuyển CV sang Markdown, bóc tách cấu trúc bằng Gemini và chấm điểm ATS..."):
                result = run_cv_jd_evaluation(
                    file_bytes=uploaded_file.getvalue(),
                    file_name=uploaded_file.name,
                    jd_text=jd_text,
                    api_key=manual_api_key or None,
                    db_path=DEFAULT_DB_PATH,
                )
            if result.get("ok"):
                st.session_state["active_payload"] = result
                st.rerun()
            else:
                st.error(f"Không thể hoàn tất đánh giá: {result.get('error', 'Lỗi không xác định.')}")

    active_payload = st.session_state.get("active_payload")
    if active_payload:
        _render_result_view(active_payload)
    else:
        st.markdown("### Hướng dẫn sử dụng")
        st.markdown(
            "1. Đảm bảo đã có `GEMINI_API_KEY` (trong tệp `.env` hoặc nhập trực tiếp ở thanh bên trái).\n"
            "2. Tải lên tệp **CV (.pdf hoặc .docx)** thuộc bất kỳ ngành nghề nào.\n"
            "3. Dán **Job Description (JD)** mục tiêu hoặc chọn nhanh một **JD mẫu đa ngành**.\n"
            "4. Bấm **Đánh giá CV theo JD** để nhận đúng **3 lớp phản hồi**:\n"
            "   - **Lớp 1 - Điểm thành phần (Breakdown Score):** Tách rõ điểm Khớp JD, điểm ATS và điểm Nội dung kèm lộ trình dự báo `+điểm`.\n"
            "   - **Lớp 2 - Đánh dấu lỗi trên CV (Highlight):** Bôi màu trực tiếp trên bản xem trước CV các câu quá dài, thiếu số liệu hoặc sai định dạng.\n"
            "   - **Lớp 3 - Gợi ý viết lại (AI Rewrite):** Đề xuất viết lại Tóm tắt và các câu mô tả yếu theo công thức STAR / Google XYZ."
        )


if __name__ == "__main__":
    main()
