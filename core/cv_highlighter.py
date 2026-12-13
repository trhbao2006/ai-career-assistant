"""Tạo báo cáo và bản xem trước CV HTML bôi màu lỗi từng dòng (Lớp 2 - Line-by-line Highlight)."""

import html
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from core.language import detect_resume_language
from core.schemas import ATSParseReport, ParsedResume, WritingIssue, WritingQualityReport

HIGHLIGHT_CATEGORY_META: Dict[str, Dict[str, str]] = {
    "too_long": {
        "label": "Câu quá dài",
        "css_class": "hl-too-long",
    },
    "missing_metric": {
        "label": "Thiếu số liệu",
        "css_class": "hl-missing-metric",
    },
    "format_issue": {
        "label": "Sai định dạng / Hành văn",
        "css_class": "hl-format-issue",
    },
}

_ISSUE_CATEGORY_MAP: Dict[str, str] = {
    "too_long": "too_long",
    "missing_metric": "missing_metric",
    "education_missing_metric": "missing_metric",
    "education_missing_details": "missing_metric",
    "date_format": "format_issue",
    "weak_opener": "format_issue",
    "first_person": "format_issue",
    "summary_first_person": "format_issue",
    "summary_generic": "format_issue",
    "summary_jd_mismatch": "format_issue",
}

_ISSUE_SHORT_LABEL: Dict[str, str] = {
    "too_long": "Câu quá dài (>40 từ)",
    "missing_metric": "Thiếu số liệu",
    "education_missing_metric": "Đồ án thiếu số liệu",
    "education_missing_details": "Học vấn thiếu chi tiết",
    "date_format": "Sai định dạng ngày",
    "weak_opener": "Mở đầu thụ động",
    "first_person": "Dùng ngôi thứ nhất",
    "summary_first_person": "Tóm tắt dùng ngôi thứ nhất",
    "summary_generic": "Tóm tắt chung chung",
    "summary_jd_mismatch": "Tóm tắt lệch JD",
}

_CATEGORY_PRIORITY = ("format_issue", "too_long", "missing_metric")

LineTargetKey = Tuple[str, int, str, int]


@dataclass
class HighlightedLine:
    """Thông tin một dòng hoặc trường dữ liệu trên CV được đánh dấu lỗi."""

    section: str
    location: str
    text: str
    categories: List[str] = field(default_factory=list)
    issue_types: List[str] = field(default_factory=list)
    labels: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)


@dataclass
class CVHighlightReport:
    """Báo cáo tổng hợp ánh xạ lỗi tất định lên từng dòng bản xem trước CV."""

    resume: ParsedResume
    parse_alerts: List[str] = field(default_factory=list)
    highlighted_lines: List[HighlightedLine] = field(default_factory=list)
    category_counts: Dict[str, int] = field(default_factory=dict)
    total_issues: int = 0
    matched_issues: int = 0
    unmatched_issues: List[WritingIssue] = field(default_factory=list)
    line_map: Dict[LineTargetKey, HighlightedLine] = field(default_factory=dict, repr=False)


def _norm_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _excerpt_matches_text(excerpt: str, candidate_text: str) -> bool:
    norm_exc = _norm_space(excerpt)
    norm_cand = _norm_space(candidate_text)
    if not norm_exc or not norm_cand:
        return False
    if norm_exc == norm_cand:
        return True
    if norm_exc.endswith("..."):
        prefix = norm_exc[:-3].rstrip()
        if prefix and norm_cand.startswith(prefix):
            return True
    return norm_exc in norm_cand


def _attach_issue(
    line_map: Dict[LineTargetKey, HighlightedLine],
    key: LineTargetKey,
    section: str,
    location: str,
    text: str,
    issue: WritingIssue,
) -> None:
    if key not in line_map:
        line_map[key] = HighlightedLine(section=section, location=location, text=text)
    entry = line_map[key]
    cat = _ISSUE_CATEGORY_MAP.get(issue.issue_type, "format_issue")
    short_label = _ISSUE_SHORT_LABEL.get(
        issue.issue_type,
        HIGHLIGHT_CATEGORY_META[cat]["label"],
    )
    if cat not in entry.categories:
        entry.categories.append(cat)
    if issue.issue_type not in entry.issue_types:
        entry.issue_types.append(issue.issue_type)
    if short_label not in entry.labels:
        entry.labels.append(short_label)
    sugg = _norm_space(issue.suggestion)
    if sugg and sugg not in entry.suggestions:
        entry.suggestions.append(sugg)


def _find_matching_bullet_key(
    section: str,
    item_idx: int,
    bullets: List[str],
    issue: WritingIssue,
    line_map: Dict[LineTargetKey, HighlightedLine],
) -> Optional[LineTargetKey]:
    # Ưu tiên bullet khớp nội dung mà chưa gắn cùng issue_type để tránh gộp nhầm bullet trùng chữ
    fallback_key: Optional[LineTargetKey] = None
    for b_idx, raw_bullet in enumerate(bullets):
        if _excerpt_matches_text(issue.excerpt, raw_bullet):
            key: LineTargetKey = (section, item_idx, "bullet", b_idx)
            existing = line_map.get(key)
            if existing is None or issue.issue_type not in existing.issue_types:
                return key
            if fallback_key is None:
                fallback_key = key
    return fallback_key


def _match_issue_to_resume(
    resume: ParsedResume,
    issue: WritingIssue,
    line_map: Dict[LineTargetKey, HighlightedLine],
) -> bool:
    loc = _norm_space(issue.location)

    if loc == "Tóm tắt (Summary)" or issue.issue_type.startswith("summary_"):
        summary_txt = _norm_space(resume.summary)
        if not summary_txt:
            return False
        _attach_issue(line_map, ("summary", 0, "summary", 0), "summary", loc, summary_txt, issue)
        return True

    for idx, exp in enumerate(resume.experience, 1):
        exp_loc = f"Kinh nghiệm {idx} ({exp.title or exp.company or 'N/A'})"
        if loc != exp_loc:
            continue
        if issue.issue_type == "date_format":
            dr = _norm_space(exp.date_range)
            if dr:
                _attach_issue(line_map, ("experience", idx - 1, "date", 0), "experience", loc, dr, issue)
                return True
        b_key = _find_matching_bullet_key("experience", idx - 1, exp.bullets, issue, line_map)
        if b_key is not None:
            _attach_issue(
                line_map,
                b_key,
                "experience",
                loc,
                _norm_space(exp.bullets[b_key[3]]),
                issue,
            )
            return True

    for idx, proj in enumerate(resume.projects, 1):
        proj_loc = f"Dự án {idx} ({proj.name or 'N/A'})"
        if loc != proj_loc:
            continue
        if issue.issue_type == "date_format":
            dr = _norm_space(proj.date_range)
            if dr:
                _attach_issue(line_map, ("projects", idx - 1, "date", 0), "projects", loc, dr, issue)
                return True
        b_key = _find_matching_bullet_key("projects", idx - 1, proj.bullets, issue, line_map)
        if b_key is not None:
            _attach_issue(
                line_map,
                b_key,
                "projects",
                loc,
                _norm_space(proj.bullets[b_key[3]]),
                issue,
            )
            return True

    for idx, edu in enumerate(resume.education, 1):
        edu_loc = f"Học vấn {idx} ({edu.school or edu.degree or 'N/A'})"
        if loc != edu_loc:
            continue
        if issue.issue_type == "date_format":
            dr = _norm_space(edu.date_range)
            if dr:
                _attach_issue(line_map, ("education", idx - 1, "date", 0), "education", loc, dr, issue)
                return True
        details_txt = _norm_space(edu.details)
        fallback_txt = _norm_space(f"{edu.school} - {edu.degree}".strip(" -")) or edu_loc
        target_txt = details_txt if (details_txt and issue.issue_type == "education_missing_metric") else fallback_txt
        _attach_issue(line_map, ("education", idx - 1, "details", 0), "education", loc, target_txt, issue)
        return True

    return False


def build_cv_highlight_report(
    resume: ParsedResume,
    writing_report: WritingQualityReport,
    parse_report: Optional[ATSParseReport] = None,
) -> CVHighlightReport:
    """Ánh xạ toàn bộ lỗi từ tầng tất định vào đúng từng dòng trên bản xem trước CV."""
    line_map: Dict[LineTargetKey, HighlightedLine] = {}
    category_counts: Dict[str, int] = {"too_long": 0, "missing_metric": 0, "format_issue": 0}
    matched_count = 0
    unmatched: List[WritingIssue] = []

    for issue in writing_report.issues:
        cat = _ISSUE_CATEGORY_MAP.get(issue.issue_type, "format_issue")
        category_counts[cat] = category_counts.get(cat, 0) + 1
        if _match_issue_to_resume(resume, issue, line_map):
            matched_count += 1
        else:
            unmatched.append(issue)

    parse_alerts: List[str] = []
    if parse_report is not None:
        parse_alerts = [chk.message for chk in parse_report.checks if chk.status != "pass"]

    return CVHighlightReport(
        resume=resume,
        parse_alerts=parse_alerts,
        highlighted_lines=list(line_map.values()),
        category_counts=category_counts,
        total_issues=len(writing_report.issues),
        matched_issues=matched_count,
        unmatched_issues=unmatched,
        line_map=line_map,
    )


def _esc(text: str) -> str:
    return html.escape(text or "", quote=True)


def _primary_category(entry: HighlightedLine) -> str:
    for cat in _CATEGORY_PRIORITY:
        if cat in entry.categories:
            return cat
    return "format_issue"


def _render_pills_and_tips(entry: HighlightedLine) -> str:
    pills: List[str] = []
    for raw_type, label in zip(entry.issue_types, entry.labels):
        cat = _ISSUE_CATEGORY_MAP.get(raw_type, "format_issue")
        pills.append(f'<span class="hl-pill hl-pill-{cat}">{_esc(label)}</span>')
    tips_html = " | ".join(_esc(s) for s in entry.suggestions)
    return (
        f'<div class="hl-meta">'
        f'<span class="hl-pills">{"".join(pills)}</span>'
        f'<span class="hl-tip">Gợi ý: {tips_html}</span>'
        f"</div>"
    )


def _render_badges(badges: Optional[List[str]]) -> str:
    if not badges:
        return ""
    return "".join(f'<span class="hl-badge">{_esc(b)}</span>' for b in badges)


def _render_inline_span(
    text: str,
    entry: Optional[HighlightedLine],
    badges: Optional[List[str]] = None,
) -> str:
    badge_html = _render_badges(badges)
    if entry is None:
        return f"{badge_html}{_esc(text)}"
    css_cls = HIGHLIGHT_CATEGORY_META[_primary_category(entry)]["css_class"]
    return f'{badge_html}<span class="hl-inline {css_cls}">{_esc(text)}</span>{_render_pills_and_tips(entry)}'


def _render_bullet_li(
    text: str,
    entry: Optional[HighlightedLine],
    badges: Optional[List[str]] = None,
) -> str:
    badge_html = _render_badges(badges)
    if entry is None:
        return f"<li>{badge_html}{_esc(text)}</li>"
    css_cls = HIGHLIGHT_CATEGORY_META[_primary_category(entry)]["css_class"]
    return (
        f'<li class="hl-block {css_cls}">'
        f'<div class="hl-text">{badge_html}{_esc(text)}</div>'
        f"{_render_pills_and_tips(entry)}"
        f"</li>"
    )


def render_cv_highlight_html(
    report: CVHighlightReport,
    badge_map: Optional[Dict[LineTargetKey, List[str]]] = None,
) -> str:
    """Kết xuất bản xem trước CV dạng HTML có bôi màu trực tiếp theo từng dòng lỗi."""
    r = report.resume
    lm = report.line_map
    bm = badge_map or {}
    counts = report.category_counts

    parts: List[str] = [
        """<style>
.cv-preview-card {
  background: #ffffff;
  color: #111827;
  border: 1px solid #d1d5db;
  border-radius: 10px;
  padding: 20px 24px;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  line-height: 1.55;
  font-size: 14px;
}
.cv-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 14px;
  padding-bottom: 12px;
  border-bottom: 1px solid #e5e7eb;
}
.cv-legend-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}
.cv-parse-alert {
  background: #fef2f2;
  border-left: 4px solid #dc2626;
  color: #7f1d1d;
  padding: 10px 14px;
  border-radius: 6px;
  margin-bottom: 14px;
  font-size: 13px;
}
.cv-clean-banner {
  background: #ecfdf5;
  border-left: 4px solid #059669;
  color: #065f46;
  padding: 10px 14px;
  border-radius: 6px;
  margin-bottom: 14px;
  font-size: 13px;
}
.cv-header-name {
  font-size: 22px;
  font-weight: 700;
  color: #0f172a;
  margin: 0 0 2px 0;
}
.cv-header-headline {
  font-size: 15px;
  font-weight: 600;
  color: #334155;
  margin-bottom: 6px;
}
.cv-header-contact {
  font-size: 13px;
  color: #475569;
  margin-bottom: 14px;
}
.cv-section-title {
  font-size: 14px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #1e293b;
  border-bottom: 1.5px solid #cbd5e1;
  padding-bottom: 3px;
  margin: 16px 0 8px 0;
}
.cv-item-head {
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  font-weight: 600;
  color: #0f172a;
  margin-top: 8px;
}
.cv-item-date {
  font-weight: 500;
  color: #475569;
  font-size: 13px;
}
.cv-bullets {
  margin: 6px 0 10px 18px;
  padding-left: 4px;
}
.cv-bullets li {
  margin-bottom: 6px;
}
.hl-too-long {
  background: #f3e8ff;
  border-left: 4px solid #9333ea;
  color: #3b0764;
}
.hl-missing-metric {
  background: #fef3c7;
  border-left: 4px solid #d97706;
  color: #78350f;
}
.hl-format-issue {
  background: #fee2e2;
  border-left: 4px solid #dc2626;
  color: #7f1d1d;
}
.hl-block {
  list-style-position: outside;
  padding: 6px 10px;
  border-radius: 6px;
}
.hl-inline {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 5px;
}
.hl-text {
  font-weight: 500;
}
.hl-meta {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.4;
}
.hl-pills {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-right: 6px;
}
.hl-pill {
  display: inline-block;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}
.hl-pill-too_long {
  background: #e9d5ff;
  color: #6b21a8;
}
.hl-pill-missing_metric {
  background: #fde68a;
  color: #92400e;
}
.hl-pill-format_issue {
  background: #fecaca;
  color: #991b1b;
}
.hl-tip {
  color: #374151;
}
.hl-badge {
  display: inline-block;
  background: #1d4ed8;
  color: #ffffff;
  border-radius: 4px;
  padding: 0 5px;
  margin-right: 5px;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.5;
  vertical-align: middle;
}
.cv-extra-issues {
  margin-top: 14px;
  padding: 10px 14px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  font-size: 13px;
}
</style>
<div class="cv-preview-card">""",
    ]

    # Chú giải màu sắc
    parts.append('<div class="cv-legend">')
    for cat_key in ("too_long", "missing_metric", "format_issue"):
        meta = HIGHLIGHT_CATEGORY_META[cat_key]
        cnt = int(counts.get(cat_key, 0))
        parts.append(
            f'<span class="cv-legend-item {meta["css_class"]}">'
            f'{_esc(meta["label"])}: {cnt}'
            f"</span>"
        )
    parts.append("</div>")

    # Cảnh báo định dạng file (nếu có)
    if report.parse_alerts:
        alerts_li = "".join(f"<li>{_esc(msg)}</li>" for msg in report.parse_alerts)
        parts.append(
            '<div class="cv-parse-alert"><strong>Cảnh báo định dạng tài liệu ATS:</strong>'
            f'<ul style="margin:4px 0 0 18px;">{alerts_li}</ul></div>'
        )
    elif report.total_issues == 0:
        parts.append(
            '<div class="cv-clean-banner">'
            "Không phát hiện câu quá dài, thiếu số liệu hay lỗi định dạng nào trên bản xem trước CV."
            "</div>"
        )

    is_en = detect_resume_language(r) == "en"

    # Thông tin cá nhân
    pi = r.personal_info
    parts.append(f'<div class="cv-header-name">{_esc(pi.name or ("Candidate" if is_en else "Ứng viên"))}</div>')
    if pi.headline:
        parts.append(f'<div class="cv-header-headline">{_esc(pi.headline)}</div>')
    contact_items = [p for p in [pi.email, pi.phone, pi.location, *pi.links] if (p or "").strip()]
    if contact_items:
        parts.append(f'<div class="cv-header-contact">{" | ".join(_esc(c) for c in contact_items)}</div>')

    # Tóm tắt
    if (r.summary or "").strip():
        parts.append(
            f'<div class="cv-section-title">{"Summary" if is_en else "Tóm tắt / Mục tiêu nghề nghiệp"}</div>'
        )
        sum_key: LineTargetKey = ("summary", 0, "summary", 0)
        sum_entry = lm.get(sum_key)
        sum_badges = _render_badges(bm.get(sum_key))
        if sum_entry is not None:
            css_cls = HIGHLIGHT_CATEGORY_META[_primary_category(sum_entry)]["css_class"]
            parts.append(
                f'<div class="hl-block {css_cls}">'
                f'<div class="hl-text">{sum_badges}{_esc(r.summary)}</div>'
                f"{_render_pills_and_tips(sum_entry)}"
                f"</div>"
            )
        else:
            parts.append(f"<div>{sum_badges}{_esc(r.summary)}</div>")

    # Kinh nghiệm làm việc
    if r.experience:
        parts.append(f'<div class="cv-section-title">{"Work Experience" if is_en else "Kinh nghiệm làm việc"}</div>')
        for idx, exp in enumerate(r.experience):
            fallback_exp = f"Experience {idx + 1}" if is_en else f"Kinh nghiệm {idx + 1}"
            head_txt = " - ".join(p for p in [exp.title, exp.company] if (p or "").strip()) or fallback_exp
            d_key: LineTargetKey = ("experience", idx, "date", 0)
            date_entry = lm.get(d_key)
            date_html = _render_inline_span(exp.date_range, date_entry, bm.get(d_key)) if (exp.date_range or "").strip() else ""
            parts.append(
                f'<div class="cv-item-head"><span>{_esc(head_txt)}</span>'
                f'<span class="cv-item-date">{date_html}</span></div>'
            )
            if exp.bullets:
                parts.append('<ul class="cv-bullets">')
                for b_idx, bullet in enumerate(exp.bullets):
                    if not (bullet or "").strip():
                        continue
                    b_key: LineTargetKey = ("experience", idx, "bullet", b_idx)
                    b_entry = lm.get(b_key)
                    parts.append(_render_bullet_li(bullet, b_entry, bm.get(b_key)))
                parts.append("</ul>")

    # Dự án
    if r.projects:
        parts.append(f'<div class="cv-section-title">{"Projects" if is_en else "Dự án"}</div>')
        for idx, proj in enumerate(r.projects):
            fallback_proj = f"Project {idx + 1}" if is_en else f"Dự án {idx + 1}"
            head_txt = " - ".join(p for p in [proj.name, proj.role] if (p or "").strip()) or fallback_proj
            d_key = ("projects", idx, "date", 0)
            date_entry = lm.get(d_key)
            date_html = _render_inline_span(proj.date_range, date_entry, bm.get(d_key)) if (proj.date_range or "").strip() else ""
            parts.append(
                f'<div class="cv-item-head"><span>{_esc(head_txt)}</span>'
                f'<span class="cv-item-date">{date_html}</span></div>'
            )
            if proj.bullets:
                parts.append('<ul class="cv-bullets">')
                for b_idx, bullet in enumerate(proj.bullets):
                    if not (bullet or "").strip():
                        continue
                    b_key = ("projects", idx, "bullet", b_idx)
                    b_entry = lm.get(b_key)
                    parts.append(_render_bullet_li(bullet, b_entry, bm.get(b_key)))
                parts.append("</ul>")

    # Học vấn
    if r.education:
        parts.append(f'<div class="cv-section-title">{"Education" if is_en else "Học vấn"}</div>')
        for idx, edu in enumerate(r.education):
            fallback_edu = f"Education {idx + 1}" if is_en else f"Học vấn {idx + 1}"
            head_txt = " - ".join(p for p in [edu.school, edu.degree] if (p or "").strip()) or fallback_edu
            d_key = ("education", idx, "date", 0)
            date_entry = lm.get(d_key)
            date_html = _render_inline_span(edu.date_range, date_entry, bm.get(d_key)) if (edu.date_range or "").strip() else ""
            parts.append(
                f'<div class="cv-item-head"><span>{_esc(head_txt)}</span>'
                f'<span class="cv-item-date">{date_html}</span></div>'
            )
            det_key: LineTargetKey = ("education", idx, "details", 0)
            details_entry = lm.get(det_key)
            det_badges = _render_badges(bm.get(det_key))
            if (edu.details or "").strip():
                if details_entry is not None:
                    css_cls = HIGHLIGHT_CATEGORY_META[_primary_category(details_entry)]["css_class"]
                    parts.append(
                        f'<div class="hl-block {css_cls}" style="margin-top:4px;">'
                        f'<div class="hl-text">{det_badges}{_esc(edu.details)}</div>'
                        f"{_render_pills_and_tips(details_entry)}"
                        f"</div>"
                    )
                else:
                    parts.append(f'<div style="margin-top:2px;">{det_badges}{_esc(edu.details)}</div>')
            elif details_entry is not None:
                css_cls = HIGHLIGHT_CATEGORY_META[_primary_category(details_entry)]["css_class"]
                parts.append(
                    f'<div class="hl-block {css_cls}" style="margin-top:4px;">'
                    f'{det_badges}{_render_pills_and_tips(details_entry)}'
                    f"</div>"
                )

    # Kỹ năng, Chứng chỉ & Ngoại ngữ
    if r.skills:
        parts.append(f'<div class="cv-section-title">{"Skills" if is_en else "Kỹ năng"}</div>')
        parts.append(f'<div>{", ".join(_esc(s) for s in r.skills)}</div>')

    if r.certifications or r.languages:
        parts.append(
            f'<div class="cv-section-title">{"Certifications & Languages" if is_en else "Chứng chỉ & Ngoại ngữ"}</div>'
        )
        if r.certifications:
            certs_li = "".join(f"<li>{_esc(c)}</li>" for c in r.certifications)
            parts.append(f'<ul class="cv-bullets">{certs_li}</ul>')
        if r.languages:
            lang_lbl = "Languages:" if is_en else "Ngoại ngữ:"
            parts.append(f'<div><strong>{lang_lbl}</strong> {", ".join(_esc(l) for l in r.languages)}</div>')

    if report.unmatched_issues:
        extra_li = "".join(
            f"<li><strong>[{_esc(iss.location)}]</strong> {_esc(iss.excerpt)} -> <em>{_esc(iss.suggestion)}</em></li>"
            for iss in report.unmatched_issues
        )
        parts.append(
            f'<div class="cv-extra-issues"><strong>Lưu ý bổ sung:</strong>'
            f'<ul style="margin:4px 0 0 18px;">{extra_li}</ul></div>'
        )

    parts.append("</div>")
    return "\n".join(parts)
