"""Bộ xử lý đề xuất sửa CV theo xác nhận, tái áp dụng vào ParsedResume và xuất DOCX chuẩn ATS."""

import io
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

from docx import Document
from docx.shared import Pt

from core.ats_scorer import score_date_consistency
from core.cv_highlighter import LineTargetKey, build_cv_highlight_report
from core.language import detect_resume_language, is_language_mismatch
from core.schemas import (
    ATSScoreResult,
    BulletRewriteSuggestion,
    CVCoachingResult,
    JobRequirements,
    ParsedResume,
)

PLACEHOLDER_RE = re.compile(
    r"\[[^\]]*(?:(?:điền|dien)\s+(?:số|so)|(?:add|insert|fill|enter|specify)\s+(?:metric|number|figure|value|stat|kpi))[^\]]*\]",
    re.IGNORECASE,
)

_YEAR_RE = r"(?:19|20)\d{2}"
_EN_MONTH_MAP: Dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_EN_MONTH_KEYS = "|".join(sorted(_EN_MONTH_MAP.keys(), key=len, reverse=True))
_DATE_TOKEN_RE = re.compile(
    rf"(?P<vi>(?:tháng|thg|t)\s*(?P<vi_m>0?[1-9]|1[0-2])\s*[/.-]?\s*(?P<vi_y>{_YEAR_RE}))"
    rf"|(?P<iso>(?P<iso_y>{_YEAR_RE})[-/](?P<iso_m>0?[1-9]|1[0-2])(?!\d))"
    rf"|(?P<slash>(?<![\d/.-])(?P<sl_m>0?[1-9]|1[0-2])[/.-](?P<sl_y>{_YEAR_RE})(?!\d))"
    rf"|(?P<en>(?P<en_m>{_EN_MONTH_KEYS})\.?,?\s+(?P<en_y>{_YEAR_RE}))",
    re.IGNORECASE,
)
_LOC_EXP_RE = re.compile(r"kinh\s*nghiệm\s*(\d+)", re.IGNORECASE)
_LOC_PROJ_RE = re.compile(r"dự\s*án\s*(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class RewriteTarget:
    """Tọa độ chính xác của một gạch đầu dòng trong ParsedResume."""

    section: str  # "experience" | "projects"
    item_index: int
    bullet_index: int


@dataclass
class EditActionItem:
    """Một đề xuất chỉnh sửa CV có thể Áp dụng / Bỏ qua chỉ bằng xác nhận."""

    action_id: str
    kind: str  # "summary" | "bullet" | "skills_add" | "date_format"
    source_label: str
    title: str
    location: str
    original_text: str
    proposed_text: str
    editable: bool = True
    metric_hint: str = ""
    reason: str = ""
    target: Optional[RewriteTarget] = None
    skills_to_add: List[str] = field(default_factory=list)


def _norm_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def has_unfilled_placeholder(text: str) -> bool:
    """Kiểm tra câu mô tả còn chứa thẻ [điền số liệu: ...] chưa được thay bằng số thật."""
    return bool(PLACEHOLDER_RE.search(text or ""))


def _location_hint(location: str) -> Optional[Tuple[str, int]]:
    loc = _norm_space(location)
    m_exp = _LOC_EXP_RE.search(loc)
    if m_exp:
        idx = int(m_exp.group(1)) - 1
        if idx >= 0:
            return ("experience", idx)
    m_proj = _LOC_PROJ_RE.search(loc)
    if m_proj:
        idx = int(m_proj.group(1)) - 1
        if idx >= 0:
            return ("projects", idx)
    return None


def _iter_section_targets(
    resume: ParsedResume,
    hint: Optional[Tuple[str, int]],
) -> List[Tuple[RewriteTarget, str]]:
    ordered: List[Tuple[RewriteTarget, str]] = []
    seen_items: Set[Tuple[str, int]] = set()

    def _add_item(section: str, idx: int, bullets: List[str]) -> None:
        if (section, idx) in seen_items:
            return
        seen_items.add((section, idx))
        for b_idx, text in enumerate(bullets):
            ordered.append((RewriteTarget(section=section, item_index=idx, bullet_index=b_idx), text))

    if hint is not None:
        sec, idx = hint
        if sec == "experience" and 0 <= idx < len(resume.experience):
            _add_item("experience", idx, resume.experience[idx].bullets)
        elif sec == "projects" and 0 <= idx < len(resume.projects):
            _add_item("projects", idx, resume.projects[idx].bullets)

    for idx, exp in enumerate(resume.experience):
        _add_item("experience", idx, exp.bullets)
    for idx, proj in enumerate(resume.projects):
        _add_item("projects", idx, proj.bullets)
    return ordered


def locate_rewrite_target(
    resume: ParsedResume,
    suggestion: BulletRewriteSuggestion,
    used_targets: Optional[Set[RewriteTarget]] = None,
) -> Optional[RewriteTarget]:
    """Khớp câu gốc trong gợi ý AI Rewrite vào tọa độ gạch đầu dòng của ParsedResume."""
    orig_norm = _norm_space(suggestion.original_bullet).casefold()
    if not orig_norm:
        return None

    used = used_targets or set()
    candidates = _iter_section_targets(resume, _location_hint(suggestion.location))

    for target, raw_text in candidates:
        if target in used:
            continue
        if _norm_space(raw_text).casefold() == orig_norm:
            return target

    for target, raw_text in candidates:
        if target in used:
            continue
        cand_norm = _norm_space(raw_text).casefold()
        if not cand_norm:
            continue
        shorter, longer = (
            (orig_norm, cand_norm) if len(orig_norm) <= len(cand_norm) else (cand_norm, orig_norm)
        )
        if len(shorter) >= 12 and shorter in longer:
            return target

    return None


def _replace_date_token(match: re.Match) -> str:
    if match.group("vi"):
        return f"{int(match.group('vi_m')):02d}/{match.group('vi_y')}"
    if match.group("iso"):
        return f"{int(match.group('iso_m')):02d}/{match.group('iso_y')}"
    if match.group("slash"):
        return f"{int(match.group('sl_m')):02d}/{match.group('sl_y')}"
    if match.group("en"):
        month = _EN_MONTH_MAP.get((match.group("en_m") or "").casefold())
        if month is not None:
            return f"{month:02d}/{match.group('en_y')}"
    return match.group(0)


def normalize_date_range_mm_yyyy(date_range: str) -> str:
    """Chuẩn hóa các mốc có tháng+năm về MM/YYYY (không tự bịa tháng cho mốc chỉ có năm)."""
    text = _norm_space(date_range)
    if not text:
        return ""
    text = _DATE_TOKEN_RE.sub(_replace_date_token, text)
    text = re.sub(r"\s*(?:\u2013|\u2014|-)\s*", " - ", text)
    return _norm_space(text)


def normalize_resume_dates(resume: ParsedResume) -> Tuple[ParsedResume, List[str]]:
    """Chuẩn hóa toàn bộ date_range của CV về MM/YYYY trên một bản sao sạch."""
    updated = resume.model_copy(deep=True)
    changes: List[str] = []

    for label_prefix, items in (
        ("Kinh nghiệm", updated.experience),
        ("Dự án", updated.projects),
        ("Học vấn", updated.education),
    ):
        for idx, item in enumerate(items, 1):
            old_val = _norm_space(item.date_range)
            if not old_val:
                continue
            new_val = normalize_date_range_mm_yyyy(old_val)
            if new_val != old_val:
                item.date_range = new_val
                changes.append(f"{label_prefix} {idx}: '{old_val}' -> '{new_val}'")

    return updated, changes


def _dedupe_skills(items: Iterable[str]) -> List[str]:
    seen: Set[str] = set()
    out: List[str] = []
    for raw in items:
        val = _norm_space(raw)
        if not val:
            continue
        key = val.casefold()
        if key not in seen:
            seen.add(key)
            out.append(val)
    return out


def line_key_for_action(action: EditActionItem) -> Optional[LineTargetKey]:
    """Trả về khóa dòng tương ứng trong CVHighlightReport để đánh dấu #N trên bản xem trước."""
    if action.kind == "summary":
        return ("summary", 0, "summary", 0)
    if action.kind == "bullet" and action.target is not None:
        return (action.target.section, action.target.item_index, "bullet", action.target.bullet_index)
    if action.kind == "edu_details" and action.target is not None:
        return ("education", action.target.item_index, "details", 0)
    return None


_EN_ISSUE_LABELS: Dict[str, str] = {
    "too_long": "Too long (>40 words)",
    "missing_metric": "Missing metric",
    "education_missing_metric": "Missing project metric",
    "education_missing_details": "Missing details",
    "date_format": "Date format",
    "weak_opener": "Weak opener",
    "first_person": "First-person pronoun",
    "summary_first_person": "First-person in Summary",
    "summary_generic": "Generic Summary",
    "summary_jd_mismatch": "Summary off-JD",
}

_EN_ISSUE_REASONS: Dict[str, str] = {
    "too_long": "Shorten to 1 concise bullet (<= 30 words).",
    "missing_metric": "Add a concrete metric (count, %, latency, or scale).",
    "education_missing_metric": "Add measurable project results (scale, features, or score).",
    "education_missing_details": "Add GPA (>= 3.0/4.0), honors, or relevant coursework.",
    "date_format": "Standardize all dates to one format (MM/YYYY).",
    "weak_opener": "Start with a strong action verb (Built, Optimized, Designed).",
    "first_person": "Remove first-person pronouns (I, my, me).",
    "summary_first_person": "Remove first-person pronouns (I, my) from Summary.",
    "summary_generic": "Replace generic phrasing with target role and core skills.",
    "summary_jd_mismatch": "Include the target role and key JD skills.",
}

_VI_ISSUE_REASONS: Dict[str, str] = {
    "too_long": "Rút gọn thành 1 câu súc tích (<= 30 từ).",
    "missing_metric": "Thêm số liệu đo lường (số lượng, %, độ trễ, quy mô).",
    "education_missing_metric": "Thêm kết quả đo lường cho đồ án/khóa luận.",
    "education_missing_details": "Bổ sung GPA (>= 3.0/4.0), học bổng hoặc đồ án.",
    "date_format": "Thống nhất mốc thời gian theo MM/YYYY.",
    "weak_opener": "Mở đầu bằng động từ hành động mạnh (Xây dựng, Tối ưu...).",
    "first_person": "Bỏ đại từ ngôi thứ nhất (Tôi, Mình, I, My).",
    "summary_first_person": "Bỏ đại từ ngôi thứ nhất trong Tóm tắt.",
    "summary_generic": "Thay câu chung chung bằng vị trí và kỹ năng trọng tâm.",
    "summary_jd_mismatch": "Lồng ghép chức danh và kỹ năng chính của JD.",
}


def _short_location(sec: str, item_idx: int, is_en: bool) -> str:
    if sec == "summary":
        return "Summary" if is_en else "Tóm tắt"
    if sec == "experience":
        return f"Experience {item_idx + 1}" if is_en else f"Kinh nghiệm {item_idx + 1}"
    if sec == "projects":
        return f"Project {item_idx + 1}" if is_en else f"Dự án {item_idx + 1}"
    if sec == "education":
        return f"Education {item_idx + 1}" if is_en else f"Học vấn {item_idx + 1}"
    return sec


def _issue_labels_and_reason(issue_types: List[str], fallback_labels: List[str], fallback_suggestions: List[str], is_en: bool) -> Tuple[str, str]:
    if is_en:
        lbls = [_EN_ISSUE_LABELS.get(t, t) for t in issue_types] or ["Needs improvement"]
        reasons = [_EN_ISSUE_REASONS[t] for t in issue_types if t in _EN_ISSUE_REASONS]
        return ", ".join(dict.fromkeys(lbls)), " | ".join(dict.fromkeys(reasons))
    lbls = fallback_labels or ["Cần cải thiện"]
    reasons = [_VI_ISSUE_REASONS[t] for t in issue_types if t in _VI_ISSUE_REASONS] or fallback_suggestions
    return ", ".join(dict.fromkeys(lbls)), " | ".join(dict.fromkeys(reasons))


def build_edit_actions(
    resume: ParsedResume,
    jd: JobRequirements,
    ats_result: ATSScoreResult,
    coaching: CVCoachingResult,
) -> List[EditActionItem]:
    """Tổng hợp danh sách đề xuất áp dụng 1 chạm theo đúng ngôn ngữ CV và súc tích."""
    del jd
    is_en = detect_resume_language(resume) == "en"
    actions: List[EditActionItem] = []
    covered_keys: Set[LineTargetKey] = set()

    improved_summary = _norm_space(coaching.improved_summary)
    current_summary = _norm_space(resume.summary)
    if improved_summary and improved_summary != current_summary:
        sum_action = EditActionItem(
            action_id="rewrite_summary",
            kind="summary",
            source_label="Lớp 3 - AI Rewrite",
            title="Update Summary to match JD" if is_en else "Cập nhật Tóm tắt bám sát JD",
            location="Summary" if is_en else "Tóm tắt",
            original_text=current_summary or ("(No summary)" if is_en else "(Chưa có Tóm tắt)"),
            proposed_text=improved_summary,
            editable=True,
            reason=(
                "Align Summary with target role and verified skills."
                if is_en
                else "Tóm tắt bám sát vị trí và kỹ năng thật của CV."
            ),
        )
        actions.append(sum_action)
        covered_keys.add(("summary", 0, "summary", 0))

    used_targets: Set[RewriteTarget] = set()
    for idx, item in enumerate(coaching.bullet_rewrites, 1):
        target = locate_rewrite_target(resume, item, used_targets=used_targets)
        if target is None:
            continue
        used_targets.add(target)
        formula = (item.formula or "Google XYZ").strip()
        loc_text = _short_location(target.section, target.item_index, is_en)
        if not is_en and item.location:
            loc_text = item.location
        elif is_en and item.location and not any(k in item.location.lower() for k in ("kinh nghiệm", "dự án")):
            loc_text = item.location
        bullet_action = EditActionItem(
            action_id=f"rewrite_bullet_{idx}",
            kind="bullet",
            source_label=f"Lớp 3 - {formula}",
            title=f"Rewrite bullet #{idx} ({formula})" if is_en else f"Viết lại câu #{idx} ({formula})",
            location=loc_text,
            original_text=item.original_bullet,
            proposed_text=item.improved_bullet,
            editable=True,
            metric_hint=item.metric_hint,
            reason=item.reason,
            target=target,
        )
        actions.append(bullet_action)
        covered_keys.add((target.section, target.item_index, "bullet", target.bullet_index))

    # Bổ sung thẻ sửa trực tiếp cho các dòng bị Lớp 2 đánh dấu lỗi nhưng chưa có trong coaching.bullet_rewrites
    hl_report = build_cv_highlight_report(resume, ats_result.writing_quality)
    for key, entry in hl_report.line_map.items():
        sec, item_idx, field_name, b_idx = key
        if field_name == "date" or key in covered_keys:
            continue
        labels_txt, reason_txt = _issue_labels_and_reason(
            entry.issue_types,
            entry.labels,
            entry.suggestions,
            is_en,
        )
        short_loc = _short_location(sec, item_idx, is_en)
        if field_name == "summary":
            actions.append(
                EditActionItem(
                    action_id="line_summary_0",
                    kind="summary",
                    source_label="Lớp 2 - Sửa lỗi dòng",
                    title=f"Fix Summary ({labels_txt})" if is_en else f"Chỉnh Tóm tắt ({labels_txt})",
                    location=short_loc,
                    original_text=entry.text,
                    proposed_text=current_summary or entry.text,
                    editable=True,
                    reason=reason_txt,
                )
            )
            covered_keys.add(key)
        elif field_name == "bullet":
            actions.append(
                EditActionItem(
                    action_id=f"line_{sec}_{item_idx}_bullet_{b_idx}",
                    kind="bullet",
                    source_label="Lớp 2 - Sửa lỗi dòng",
                    title=f"Fix bullet ({labels_txt})" if is_en else f"Chỉnh câu lỗi ({labels_txt})",
                    location=short_loc,
                    original_text=entry.text,
                    proposed_text=entry.text,
                    editable=True,
                    reason=reason_txt,
                    target=RewriteTarget(section=sec, item_index=item_idx, bullet_index=b_idx),
                )
            )
            covered_keys.add(key)
        elif field_name == "details" and sec == "education" and 0 <= item_idx < len(resume.education):
            curr_details = _norm_space(resume.education[item_idx].details)
            actions.append(
                EditActionItem(
                    action_id=f"line_education_{item_idx}_details",
                    kind="edu_details",
                    source_label="Lớp 2 - Học vấn",
                    title=f"Update Education ({labels_txt})" if is_en else f"Bổ sung Học vấn ({labels_txt})",
                    location=short_loc,
                    original_text=curr_details or ("(No GPA / project details)" if is_en else "(Chưa có GPA / đồ án)"),
                    proposed_text=curr_details,
                    editable=True,
                    reason=reason_txt,
                    target=RewriteTarget(section="education", item_index=item_idx, bullet_index=0),
                )
            )
            covered_keys.add(key)

    existing_skill_keys = {_norm_space(s).casefold() for s in resume.skills if _norm_space(s)}
    evidence_missing = [
        s for s in (ats_result.unlisted_evidence_skills or [])
        if _norm_space(s).casefold() not in existing_skill_keys
    ]
    if evidence_missing:
        actions.append(
            EditActionItem(
                action_id="det_unlisted_skills",
                kind="skills_add",
                source_label="Lớp 1 - Tất định",
                title=(
                    "Add proven skills to Skills"
                    if is_en
                    else "Thêm kỹ năng đã dùng vào Skills"
                ),
                location="Skills" if is_en else "Kỹ năng (Skills)",
                original_text=", ".join(resume.skills) or ("(Empty)" if is_en else "(Trống)"),
                proposed_text=", ".join(evidence_missing),
                editable=True,
                reason=(
                    "Used in Experience/Projects but missing from Skills."
                    if is_en
                    else "Đã dùng trong Kinh nghiệm/Dự án nhưng chưa ghi ở Skills."
                ),
                skills_to_add=list(evidence_missing),
            )
        )

    current_date_score = score_date_consistency(resume)
    norm_resume, date_changes = normalize_resume_dates(resume)
    norm_date_score = score_date_consistency(norm_resume)
    if (
        date_changes
        and norm_date_score is not None
        and (current_date_score is None or norm_date_score > current_date_score)
    ):
        actions.append(
            EditActionItem(
                action_id="det_date_format",
                kind="date_format",
                source_label="Lớp 1/2 - Tất định",
                title="Standardize dates to MM/YYYY" if is_en else "Chuẩn hóa ngày về MM/YYYY",
                location="Experience / Projects / Education" if is_en else "Kinh nghiệm / Dự án / Học vấn",
                original_text="; ".join(date_changes[:4]),
                proposed_text=(
                    "Normalize month+year dates to MM/YYYY."
                    if is_en
                    else "Đưa mốc tháng+năm về MM/YYYY (giữ nguyên mốc chỉ có năm)."
                ),
                editable=False,
                reason=(
                    f"Raises date consistency from {current_date_score or 0.0:.1f} to {norm_date_score:.1f}/100."
                    if is_en
                    else f"Tăng điểm ngày tháng từ {current_date_score or 0.0:.1f} lên {norm_date_score:.1f}/100."
                ),
            )
        )

    missing_req = [
        s for s in (ats_result.missing_required_skills or [])[:6]
        if _norm_space(s).casefold() not in existing_skill_keys
    ]
    for idx, skill in enumerate(missing_req, 1):
        actions.append(
            EditActionItem(
                action_id=f"det_req_skill_{idx}",
                kind="skills_add",
                source_label="Lớp 1 - Xác nhận kỹ năng",
                title=f"Confirm required skill: {skill}" if is_en else f"Xác nhận kỹ năng: {skill}",
                location="Skills" if is_en else "Kỹ năng (Skills)",
                original_text=f"Missing '{skill}' in Skills" if is_en else f"Chưa có '{skill}' ở Skills",
                proposed_text=skill,
                editable=False,
                reason=(
                    "Apply only if you actually have this skill (skills-only = 0.75x until backed by a bullet)."
                    if is_en
                    else "Chỉ áp dụng nếu thực sự có kỹ năng này (tính 0.75x tới khi có bullet chứng minh)."
                ),
                skills_to_add=[skill],
            )
        )

    return actions


def apply_edit_action(
    resume: ParsedResume,
    action: EditActionItem,
    custom_text: Optional[str] = None,
) -> ParsedResume:
    """Áp dụng một đề xuất chỉnh sửa lên bản sao ParsedResume mà không sửa bản gốc."""
    updated = resume.model_copy(deep=True)
    text_val = _norm_space(custom_text if custom_text is not None else action.proposed_text)

    if action.kind == "summary":
        if text_val:
            updated.summary = text_val
        return updated

    if action.kind == "bullet" and action.target is not None:
        t = action.target
        if t.section == "experience" and 0 <= t.item_index < len(updated.experience):
            bullets = updated.experience[t.item_index].bullets
            if 0 <= t.bullet_index < len(bullets) and text_val:
                bullets[t.bullet_index] = text_val
        elif t.section == "projects" and 0 <= t.item_index < len(updated.projects):
            bullets = updated.projects[t.item_index].bullets
            if 0 <= t.bullet_index < len(bullets) and text_val:
                bullets[t.bullet_index] = text_val
        return updated

    if action.kind == "edu_details" and action.target is not None:
        t = action.target
        if 0 <= t.item_index < len(updated.education) and text_val:
            updated.education[t.item_index].details = text_val
        return updated

    if action.kind == "skills_add":
        if action.editable and custom_text is not None:
            new_skills = [p for p in re.split(r"[,;\n]+", custom_text) if _norm_space(p)]
        else:
            new_skills = list(action.skills_to_add) or ([text_val] if text_val else [])
        updated.skills = _dedupe_skills([*updated.skills, *new_skills])
        return updated

    if action.kind == "date_format":
        norm_resume, _ = normalize_resume_dates(updated)
        return norm_resume

    return updated


def export_resume_markdown(resume: ParsedResume) -> str:
    """Chuyển ParsedResume sang Markdown sạch theo đúng ngôn ngữ CV để lưu hoặc tham chiếu."""
    is_en = detect_resume_language(resume) == "en"
    pi = resume.personal_info
    lines: List[str] = [f"# {pi.name or ('Candidate' if is_en else 'Ung vien')}"]
    if pi.headline:
        lines.append(f"**{pi.headline}**")
    contacts = [c for c in [pi.email, pi.phone, pi.location, *pi.links] if _norm_space(c)]
    if contacts:
        lines.append(" | ".join(contacts))
    lines.append("")

    if _norm_space(resume.summary):
        lines.extend(["## Summary" if is_en else "## Tóm tắt", _norm_space(resume.summary), ""])

    if resume.skills:
        lines.extend(["## Skills" if is_en else "## Kỹ năng", ", ".join(resume.skills), ""])

    if resume.experience:
        lines.append("## Work Experience" if is_en else "## Kinh nghiệm làm việc")
        for exp in resume.experience:
            header = " - ".join(p for p in [exp.title, exp.company] if _norm_space(p)) or (
                "Experience" if is_en else "Kinh nghiệm"
            )
            date_txt = f" ({exp.date_range})" if _norm_space(exp.date_range) else ""
            lines.append(f"### {header}{date_txt}")
            for b in exp.bullets:
                if _norm_space(b):
                    lines.append(f"- {_norm_space(b)}")
            lines.append("")

    if resume.projects:
        lines.append("## Projects" if is_en else "## Dự án")
        for proj in resume.projects:
            header = " - ".join(p for p in [proj.name, proj.role] if _norm_space(p)) or (
                "Project" if is_en else "Dự án"
            )
            date_txt = f" ({proj.date_range})" if _norm_space(proj.date_range) else ""
            lines.append(f"### {header}{date_txt}")
            for b in proj.bullets:
                if _norm_space(b):
                    lines.append(f"- {_norm_space(b)}")
            lines.append("")

    if resume.education:
        lines.append("## Education" if is_en else "## Học vấn")
        for edu in resume.education:
            header = " - ".join(p for p in [edu.school, edu.degree] if _norm_space(p)) or (
                "Education" if is_en else "Học vấn"
            )
            date_txt = f" ({edu.date_range})" if _norm_space(edu.date_range) else ""
            lines.append(f"- **{header}{date_txt}**")
            if _norm_space(edu.details):
                lines.append(f"  {_norm_space(edu.details)}")
        lines.append("")

    if resume.certifications:
        lines.append("## Certifications & Awards" if is_en else "## Chứng chỉ & Giải thưởng")
        for cert in resume.certifications:
            if _norm_space(cert):
                lines.append(f"- {_norm_space(cert)}")
        lines.append("")

    if resume.languages:
        lines.extend(["## Languages" if is_en else "## Ngoại ngữ", ", ".join(resume.languages), ""])

    return "\n".join(lines).strip() + "\n"


def export_resume_docx(resume: ParsedResume) -> bytes:
    """Xuất bản nháp ParsedResume thành tệp Word (.docx) 1 cột thân thiện ATS theo ngôn ngữ CV."""
    is_en = detect_resume_language(resume) == "en"
    doc = Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10.5)

    pi = resume.personal_info
    doc.add_heading(pi.name or ("Candidate Resume" if is_en else "CV Ứng viên"), level=0)
    if _norm_space(pi.headline):
        p_head = doc.add_paragraph()
        run = p_head.add_run(_norm_space(pi.headline))
        run.bold = True

    contacts = [c for c in [pi.email, pi.phone, pi.location, *pi.links] if _norm_space(c)]
    if contacts:
        doc.add_paragraph(" | ".join(contacts))

    if _norm_space(resume.summary):
        doc.add_heading("Professional Summary" if is_en else "Tóm tắt nghề nghiệp", level=1)
        doc.add_paragraph(_norm_space(resume.summary))

    if resume.skills:
        doc.add_heading("Skills" if is_en else "Kỹ năng", level=1)
        doc.add_paragraph(", ".join(_dedupe_skills(resume.skills)))

    if resume.experience:
        doc.add_heading("Work Experience" if is_en else "Kinh nghiệm làm việc", level=1)
        for exp in resume.experience:
            title_parts = [p for p in [exp.title, exp.company] if _norm_space(p)]
            p_item = doc.add_paragraph()
            r_title = p_item.add_run(" - ".join(title_parts) or ("Experience" if is_en else "Kinh nghiệm"))
            r_title.bold = True
            if _norm_space(exp.date_range):
                p_item.add_run(f"  |  {_norm_space(exp.date_range)}")
            for bullet in exp.bullets:
                if _norm_space(bullet):
                    doc.add_paragraph(_norm_space(bullet), style="List Bullet")

    if resume.projects:
        doc.add_heading("Projects" if is_en else "Dự án nổi bật", level=1)
        for proj in resume.projects:
            title_parts = [p for p in [proj.name, proj.role] if _norm_space(p)]
            p_item = doc.add_paragraph()
            r_title = p_item.add_run(" - ".join(title_parts) or ("Project" if is_en else "Dự án"))
            r_title.bold = True
            if _norm_space(proj.date_range):
                p_item.add_run(f"  |  {_norm_space(proj.date_range)}")
            for bullet in proj.bullets:
                if _norm_space(bullet):
                    doc.add_paragraph(_norm_space(bullet), style="List Bullet")

    if resume.education:
        doc.add_heading("Education" if is_en else "Học vấn", level=1)
        for edu in resume.education:
            parts = [p for p in [edu.school, edu.degree, edu.date_range] if _norm_space(p)]
            p_edu = doc.add_paragraph()
            r_edu = p_edu.add_run(" - ".join(parts) or ("Education" if is_en else "Học vấn"))
            r_edu.bold = True
            if _norm_space(edu.details):
                doc.add_paragraph(_norm_space(edu.details))

    if resume.certifications:
        doc.add_heading("Certifications & Awards" if is_en else "Chứng chỉ & Giải thưởng", level=1)
        for cert in resume.certifications:
            if _norm_space(cert):
                doc.add_paragraph(_norm_space(cert), style="List Bullet")

    if resume.languages:
        doc.add_heading("Languages" if is_en else "Ngoại ngữ", level=1)
        doc.add_paragraph(", ".join(_norm_space(lang) for lang in resume.languages if _norm_space(lang)))

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
