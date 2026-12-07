"""Tầng đọc CV PDF/DOCX sang Markdown sạch và kiểm tra khả năng ATS đọc tài liệu."""

import io
import re
import statistics
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple, Union

import docx
import pymupdf

from core.schemas import ATSParseReport, ParseCheckItem

MAX_FILE_SIZE_BYTES = 15 * 1024 * 1024
MAX_PDF_PAGES = 10
MIN_VISIBLE_CHARS = 50

_GARBLED_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")
_BULLET_CHAR_RE = re.compile(r"^[\uf095\uf133\uf3c5\uf05a\uf0b7\u2022\u25aa\u25cf\u25a0\u25c6+\u2013\u2014]\s*")
_EMAIL_OR_PHONE_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+|\d[\d\s().-]{7,}\d")
_KNOWN_SECTION_HINTS = {
    "summary", "objective", "profile", "about", "tóm tắt", "mục tiêu nghề nghiệp", "giới thiệu",
    "experience", "work experience", "employment", "kinh nghiệm", "kinh nghiệm làm việc",
    "projects", "personal projects", "dự án", "dự án cá nhân", "dự án thực tế",
    "education", "học vấn", "trình độ học vấn", "bằng cấp",
    "skills", "technical skills", "core competencies", "kỹ năng", "kỹ năng chuyên môn",
    "certifications", "awards", "languages", "chứng chỉ", "giải thưởng", "ngoại ngữ",
}


@dataclass
class IntakeResult:
    """Kết quả chuẩn hóa đầu vào CV và kiểm tra ATS Parse Check."""

    is_valid: bool
    markdown_text: str
    raw_text: str
    file_type: str
    parse_report: ATSParseReport
    error_message: Optional[str] = None


def clean_raw_text(raw_text: str) -> str:
    """Làm sạch văn bản thô, chuẩn hóa Unicode và giữ nguyên cấu trúc dòng Markdown."""
    if not raw_text:
        return ""

    text = unicodedata.normalize("NFKC", raw_text)
    text = re.sub(r"[\u200b\u200c\u200d\ufeff\xa0]", " ", text)
    text = re.sub(r"\r\n|\r", "\n", text)
    # Chuẩn hóa ký tự gạch ngang đặc biệt và icon rác thường gặp trong CV mẫu
    text = re.sub(r"[\u2013\u2014]", "-", text)
    text = re.sub(r"[\uf095\uf133\uf3c5\uf05a]", " ", text)

    cleaned_lines: List[str] = []
    for line in text.split("\n"):
        collapsed = re.sub(r"[ \t]+", " ", line).strip()
        if not collapsed:
            cleaned_lines.append("")
            continue
        collapsed = _BULLET_CHAR_RE.sub("- ", collapsed)
        collapsed = re.sub(r"[\ue000-\uf8ff]", " ", collapsed)
        collapsed = re.sub(r"[ \t]+", " ", collapsed).strip()
        if collapsed:
            cleaned_lines.append(collapsed)

    joined = "\n".join(cleaned_lines)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def is_two_column_layout(text_blocks: list, page_width: float) -> bool:
    """Nhận diện trang CV có bố cục 2 cột rõ rệt (như mẫu Canva/TopCV)."""
    if page_width <= 0 or len(text_blocks) < 4:
        return False
    left_blocks = [
        b for b in text_blocks
        if b[2] <= page_width * 0.45 and (b[2] - b[0]) < page_width * 0.5
    ]
    right_blocks = [b for b in text_blocks if b[0] >= page_width * 0.35]
    return len(left_blocks) >= 2 and len(right_blocks) >= 2


def _detect_file_type(file_bytes: bytes, file_name: str = "") -> Optional[str]:
    """Xác định loại tệp PDF hoặc DOCX từ tên tệp hoặc magic bytes."""
    ext = Path(file_name).suffix.lower() if file_name else ""
    if ext == ".pdf" or file_bytes.startswith(b"%PDF"):
        return "pdf"
    if ext == ".docx" or file_bytes.startswith(b"PK\x03\x04"):
        return "docx"
    return None


def _looks_like_section_heading(text: str, line_size: float, body_size: float) -> Tuple[bool, int]:
    """Xác định dòng tiêu đề mục để chuyển thành Markdown heading cấp 1 hoặc 2."""
    stripped = text.strip().rstrip(":").strip()
    if not stripped or len(stripped) > 60 or stripped.startswith("- "):
        return False, 0
    lowered = stripped.lower()
    if lowered in _KNOWN_SECTION_HINTS:
        return True, 2
    if body_size > 0 and line_size >= body_size * 1.35 and len(stripped.split()) <= 6:
        return True, 1
    if body_size > 0 and line_size >= body_size * 1.15 and len(stripped.split()) <= 5 and not stripped.endswith("."):
        return True, 2
    if stripped.isupper() and 2 <= len(stripped) <= 40 and len(stripped.split()) <= 5 and not any(ch.isdigit() for ch in stripped):
        return True, 2
    return False, 0


def _collect_pdf_line_sizes(page: pymupdf.Page) -> List[Tuple[Tuple[float, float, float, float], float]]:
    """Thu thập cỡ chữ lớn nhất trên mỗi dòng theo tọa độ để suy luận heading."""
    line_sizes: List[Tuple[Tuple[float, float, float, float], float]] = []
    page_dict = page.get_text("dict")
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
            if not spans:
                continue
            max_size = max(float(s.get("size", 0.0)) for s in spans)
            bbox = tuple(line.get("bbox", (0.0, 0.0, 0.0, 0.0)))
            line_sizes.append((bbox, max_size))
    return line_sizes


def _line_size_for_bbox(
    line_text: str,
    block_bbox: Tuple[float, float, float, float],
    line_sizes: List[Tuple[Tuple[float, float, float, float], float]],
    default_size: float,
) -> float:
    """Ước lượng cỡ chữ đại diện cho block dựa trên các dòng nằm bên trong bbox."""
    bx0, by0, bx1, by1 = block_bbox
    matched = [
        sz for (lx0, ly0, lx1, ly1), sz in line_sizes
        if lx1 >= bx0 - 2 and lx0 <= bx1 + 2 and ly1 >= by0 - 2 and ly0 <= by1 + 2
    ]
    if not matched or len(line_text.splitlines()) > 2:
        return default_size
    return max(matched)


def _extract_pdf_markdown(pdf_bytes: bytes) -> Tuple[str, str, int, bool, Optional[str]]:
    """Đọc PDF sang Markdown có xử lý 2 cột và bảo toàn tiêu đề mục."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        page_count = len(doc)
        if page_count < 1 or page_count > MAX_PDF_PAGES:
            return "", "", page_count, False, (
                f"Số trang PDF không hợp lệ ({page_count} trang). Hệ thống hỗ trợ từ 1 đến {MAX_PDF_PAGES} trang."
            )

        all_sizes: List[float] = []
        page_line_sizes = []
        for page in doc:
            ls = _collect_pdf_line_sizes(page)
            page_line_sizes.append(ls)
            all_sizes.extend(sz for _, sz in ls if sz > 0)
        body_size = statistics.median(all_sizes) if all_sizes else 10.0

        has_two_cols_any = False
        md_pages: List[str] = []
        raw_pages: List[str] = []

        for page, line_sizes in zip(doc, page_line_sizes):
            blocks = page.get_text("blocks")
            text_blocks = [b for b in blocks if b[6] == 0 and b[4].strip()]
            if not text_blocks:
                continue

            page_width = page.rect.width
            two_col = is_two_column_layout(text_blocks, page_width)
            if two_col:
                has_two_cols_any = True
                top_cutoff = page.rect.height * 0.30
                top_headers = sorted(
                    [b for b in text_blocks if (b[2] - b[0]) > page_width * 0.60 and b[1] < top_cutoff],
                    key=lambda b: b[1],
                )
                remaining = [b for b in text_blocks if b not in top_headers]
                split_x = page_width * 0.38
                left_col = sorted([b for b in remaining if b[0] < split_x], key=lambda b: b[1])
                right_col = sorted([b for b in remaining if b[0] >= split_x], key=lambda b: b[1])
                ordered_blocks = top_headers + left_col + right_col
            else:
                ordered_blocks = sorted(text_blocks, key=lambda b: (b[1], b[0]))

            md_lines: List[str] = []
            raw_lines: List[str] = []
            for block in ordered_blocks:
                raw_block_text = block[4]
                raw_lines.append(raw_block_text.strip())
                block_bbox = (block[0], block[1], block[2], block[3])
                block_lines = [ln.strip() for ln in raw_block_text.splitlines() if ln.strip()]
                if not block_lines:
                    continue

                if len(block_lines) == 1:
                    first_clean = clean_raw_text(block_lines[0])
                    sz = _line_size_for_bbox(first_clean, block_bbox, line_sizes, body_size)
                    is_heading, level = _looks_like_section_heading(first_clean, sz, body_size)
                    if is_heading:
                        md_lines.append(f"{'#' * level} {first_clean.rstrip(':').strip()}")
                        continue

                for ln in block_lines:
                    ln_clean = clean_raw_text(ln)
                    is_heading, level = _looks_like_section_heading(ln_clean, body_size, body_size)
                    if is_heading:
                        md_lines.append(f"{'#' * level} {ln_clean.rstrip(':').strip()}")
                    else:
                        md_lines.append(ln_clean)

            md_pages.append("\n".join(md_lines))
            raw_pages.append("\n".join(raw_lines))

        return "\n\n".join(md_pages), "\n\n".join(raw_pages), page_count, has_two_cols_any, None
    finally:
        doc.close()


def _is_docx_list_paragraph(paragraph: docx.text.paragraph.Paragraph) -> bool:
    """Kiểm tra đoạn DOCX có phải là gạch đầu dòng danh sách hay không."""
    style_name = (paragraph.style.name or "").lower() if paragraph.style else ""
    if "list" in style_name or "bullet" in style_name:
        return True
    p_pr = paragraph._p.pPr
    return p_pr is not None and p_pr.numPr is not None


def _extract_docx_markdown(docx_bytes: bytes) -> Tuple[str, str, int, bool]:
    """Đọc DOCX sang Markdown, giữ tiêu đề Heading, danh sách và nội dung trong bảng."""
    document = docx.Document(io.BytesIO(docx_bytes))
    md_lines: List[str] = []
    raw_lines: List[str] = []

    for para in document.paragraphs:
        raw_txt = para.text.strip()
        if not raw_txt:
            continue
        raw_lines.append(raw_txt)
        cleaned = clean_raw_text(raw_txt)
        style_name = (para.style.name or "").lower() if para.style else ""

        if style_name.startswith("heading 1") or style_name == "title":
            md_lines.append(f"# {cleaned}")
        elif style_name.startswith("heading 2"):
            md_lines.append(f"## {cleaned}")
        elif style_name.startswith("heading"):
            md_lines.append(f"### {cleaned}")
        elif _is_docx_list_paragraph(para) and not cleaned.startswith("- "):
            md_lines.append(f"- {cleaned}")
        else:
            is_h, level = _looks_like_section_heading(cleaned, 10.0, 10.0)
            md_lines.append(f"{'#' * level} {cleaned.rstrip(':').strip()}" if is_h else cleaned)

    has_complex_tables = len(document.tables) >= 2
    for table in document.tables:
        for row in table.rows:
            cells: List[str] = []
            for cell in row.cells:
                cell_txt = clean_raw_text(cell.text).replace("\n", " / ")
                if cell_txt and (not cells or cells[-1] != cell_txt):
                    cells.append(cell_txt)
            if cells:
                joined_row = " | ".join(cells)
                raw_lines.append(joined_row)
                md_lines.append(f"- {joined_row}")

    raw_text = "\n".join(raw_lines)
    approx_pages = max(1, (len(raw_text) // 2600) + 1)
    return "\n\n".join(md_lines), raw_text, approx_pages, has_complex_tables


def _build_parse_report(
    file_type: str,
    page_count: int,
    raw_text: str,
    markdown_text: str,
    has_two_columns: bool,
) -> ATSParseReport:
    """Tạo báo cáo kiểm tra khả năng đọc tài liệu của hệ thống ATS."""
    visible_chars = sum(1 for ch in markdown_text if not ch.isspace())
    garbled_count = len(_GARBLED_RE.findall(raw_text))
    garbled_ratio = garbled_count / max(1, visible_chars)

    checks: List[ParseCheckItem] = []

    # 1. Lớp văn bản (Text Layer)
    if visible_chars >= MIN_VISIBLE_CHARS:
        checks.append(ParseCheckItem(
            check_id="text_layer",
            status="pass",
            message=f"Tài liệu chứa lớp văn bản đọc được ({visible_chars} ký tự).",
        ))
    else:
        checks.append(ParseCheckItem(
            check_id="text_layer",
            status="fail",
            message="Không tìm thấy đủ văn bản đọc được (có thể là PDF scan hoặc ảnh).",
        ))

    # 2. Lỗi font / ký tự mã hóa hỏng
    if garbled_count == 0:
        checks.append(ParseCheckItem(
            check_id="garbled_glyphs",
            status="pass",
            message="Không phát hiện ký tự lỗi font hoặc mã glyph hỏng.",
        ))
    elif garbled_ratio <= 0.02:
        checks.append(ParseCheckItem(
            check_id="garbled_glyphs",
            status="warn",
            message=f"Phát hiện {garbled_count} ký tự đặc biệt/icon lạ có thể gây nhiễu nhẹ cho ATS.",
        ))
    else:
        checks.append(ParseCheckItem(
            check_id="garbled_glyphs",
            status="fail",
            message=f"Tỷ lệ ký tự lỗi font cao ({garbled_count} ký tự); khuyến nghị xuất lại tệp CV mới.",
        ))

    # 3. Độ phức tạp bố cục (2 cột hoặc nhiều bảng)
    if has_two_columns:
        checks.append(ParseCheckItem(
            check_id="layout_complexity",
            status="warn",
            message="Phát hiện bố cục nhiều cột hoặc bảng phức tạp; một số hệ thống ATS cũ có thể đọc lệch thứ tự dòng.",
        ))
    else:
        checks.append(ParseCheckItem(
            check_id="layout_complexity",
            status="pass",
            message="Bố cục 1 cột thân thiện với bộ đọc ATS.",
        ))

    # 4. Độ dài số trang
    if page_count <= 2:
        checks.append(ParseCheckItem(
            check_id="page_count",
            status="pass",
            message=f"Độ dài CV phù hợp ({page_count} trang).",
        ))
    else:
        checks.append(ParseCheckItem(
            check_id="page_count",
            status="warn",
            message=f"CV dài {page_count} trang; khuyến nghị cô đọng trong 1-2 trang để tối ưu đọc lướt.",
        ))

    # 5. Tín hiệu liên hệ cơ bản
    if _EMAIL_OR_PHONE_RE.search(markdown_text):
        checks.append(ParseCheckItem(
            check_id="contact_signals",
            status="pass",
            message="Nhận diện được thông tin liên hệ (Email hoặc Số điện thoại) trong văn bản.",
        ))
    else:
        checks.append(ParseCheckItem(
            check_id="contact_signals",
            status="warn",
            message="Chưa nhận diện rõ Email hoặc Số điện thoại ở dạng văn bản thuần.",
        ))

    is_parseable = (visible_chars >= MIN_VISIBLE_CHARS) and (garbled_ratio <= 0.02)
    return ATSParseReport(
        is_parseable=is_parseable,
        file_type=file_type,
        page_count=page_count,
        char_count=len(markdown_text),
        has_two_columns=has_two_columns,
        garbled_count=garbled_count,
        checks=checks,
    )


def extract_cv(
    file_source: Union[str, Path, bytes],
    file_name: str = "",
) -> IntakeResult:
    """Đọc CV định dạng PDF hoặc DOCX sang Markdown sạch kèm báo cáo ATS Parse Check."""
    empty_report = ATSParseReport(is_parseable=False, file_type="unknown", page_count=0, char_count=0)

    try:
        if isinstance(file_source, (str, Path)):
            path = Path(file_source)
            if not path.exists() or not path.is_file():
                return IntakeResult(False, "", "", "unknown", empty_report, "Không tìm thấy tệp CV đầu vào.")
            resolved_name = file_name or path.name
            file_bytes = path.read_bytes()
        elif isinstance(file_source, (bytes, bytearray)):
            file_bytes = bytes(file_source)
            resolved_name = file_name
        else:
            return IntakeResult(False, "", "", "unknown", empty_report, "Định dạng đầu vào không hợp lệ.")

        if not file_bytes:
            return IntakeResult(False, "", "", "unknown", empty_report, "Tệp CV rỗng (0 byte).")
        if len(file_bytes) > MAX_FILE_SIZE_BYTES:
            return IntakeResult(False, "", "", "unknown", empty_report, "Kích thước tệp vượt quá giới hạn 15 MB.")

        file_type = _detect_file_type(file_bytes, resolved_name)
        if file_type not in ("pdf", "docx"):
            return IntakeResult(
                False, "", "", "unknown", empty_report,
                "Định dạng chưa được hỗ trợ. Vui lòng tải lên tệp PDF hoặc DOCX.",
            )

        if file_type == "pdf":
            md_text, raw_text, page_count, has_two_cols, err = _extract_pdf_markdown(file_bytes)
            if err:
                bad_report = ATSParseReport(is_parseable=False, file_type="pdf", page_count=page_count, char_count=0)
                return IntakeResult(False, "", "", "pdf", bad_report, err)
        else:
            md_text, raw_text, page_count, has_two_cols = _extract_docx_markdown(file_bytes)

        md_clean = clean_raw_text(md_text)
        report = _build_parse_report(file_type, page_count, raw_text, md_clean, has_two_cols)

        if sum(1 for ch in md_clean if not ch.isspace()) < MIN_VISIBLE_CHARS:
            return IntakeResult(
                is_valid=False,
                markdown_text="",
                raw_text=raw_text,
                file_type=file_type,
                parse_report=report,
                error_message="Tệp không chứa đủ văn bản hợp lệ (có thể là file scan hoặc ảnh).",
            )

        return IntakeResult(
            is_valid=True,
            markdown_text=md_clean,
            raw_text=raw_text,
            file_type=file_type,
            parse_report=report,
            error_message=None,
        )
    except Exception as exc:
        return IntakeResult(
            is_valid=False,
            markdown_text="",
            raw_text="",
            file_type="unknown",
            parse_report=empty_report,
            error_message=f"Lỗi khi đọc tệp CV: {exc}",
        )
