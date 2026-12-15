# Ngữ cảnh Dự án & Kiến trúc - AI Career Assistant (v2)

Tệp này lưu ngữ cảnh kỹ thuật ngắn gọn để bất kỳ phiên làm việc nào cũng nắm đúng thiết kế hiện tại của dự án mà không cần đọc lại toàn bộ mã nguồn.

## 1. Mục tiêu & Nguyên tắc vận hành (v2)

- **Bài toán**: Đánh giá độ phù hợp của một CV (`.pdf` hoặc `.docx`, song ngữ Việt-Anh) đối với **một Job Description (JD) bắt buộc do người dùng nhập trực tiếp** (tối thiểu 20 ký tự, không có JD mẫu).
- **Kiến trúc Lai (Hybrid)**:
  - **Tầng AI (Gemini LLM)**: Bóc tách CV/JD thành JSON có cấu trúc chuẩn (`ParsedResume`, `JobRequirements`) và viết lại phần Summary + các bullet yếu theo công thức STAR / Google XYZ (`CVCoachingResult`).
  - **Tầng Tất định (Deterministic Python)**: Chuyển đổi PDF/DOCX sang Markdown + 5 ATS Parse Check, chấm điểm ATS 6 trụ cột + 3 nhóm Breakdown, phát hiện lỗi hành văn và đánh dấu màu trực tiếp từng dòng trên bản xem trước CV.
- **Phạm vi phản hồi nghiêm ngặt (3 Lớp)**:
  1. **Điểm thành phần (`Breakdown Score`)**: `jd_match_score` (75%), `ats_score` (15%), `content_score` (10%) và chi tiết 6 trụ cột ATS + lộ trình cải thiện `score_improvements`.
  2. **Đánh dấu lỗi trực tiếp (`Line-by-line Highlight`)**: Bôi màu trên bản xem trước CV HTML (`too_long`, `missing_metric`, `format_issue`) và cảnh báo Parse Check.
  3. **Gợi ý viết lại (`AI Rewrite`)**: `improved_summary` và `bullet_rewrites` theo STAR / Google XYZ (dùng `[điền số liệu: ...]` khi thiếu số liệu gốc).
- **Ràng buộc bắt buộc**:
  - Luôn yêu cầu `GEMINI_API_KEY`; nếu thiếu sẽ raise `MissingAPIKeyError` (không có chế độ offline fallback).
  - Đã loại bỏ hoàn toàn kiến trúc v1 (`DomainClassifier`, `config/taxonomies/`, `models/`, nhánh IT-lite, JD mẫu).

## 2. Bản đồ mô-đun cốt lõi (`core/` và `app.py`)

| Tệp | Trách nhiệm & Ký hiệu chính |
| :--- | :--- |
| `core/schemas.py` | Định nghĩa Pydantic models: `ParsedResume`, `JobRequirements` (`SkillAlias`, `SkillGroup`), `ATSParseReport` (`ParseCheckItem`), `WritingQualityReport` (`WritingIssue`), `ATSSubScores` (6 trụ cột), `BreakdownScores` (3 nhóm), `ScoreImprovementItem`, `ATSScoreResult`, `BulletRewriteSuggestion`, `CVCoachingResult` (`ConfigDict(extra="ignore")` để đọc bản ghi DB cũ an toàn). |
| `core/intake.py` | `extract_cv()`: đọc PDF (`pymupdf`, tối đa `10` trang, tách 2 cột theo `split_x = page_width * 0.38`) và DOCX (`python-docx`, heading/list/table) -> Markdown sạch + `ATSParseReport` 5 checks (`text_layer`, `garbled_glyphs`, `layout_complexity`, `page_count`, `contact_signals`). Giới hạn `15 MB`, tối thiểu `50` ký tự hiển thị. |
| `core/llm_client.py` | `GeminiClient`: mặc định `gemini-3.6-flash` với danh sách `FALLBACK_GEMINI_MODELS` (8 model), `DEFAULT_TIMEOUT_MS = 45_000`, `sanitize_prompt_text()`, fail-fast lỗi xác thực 401/403, retry ngắn `1.5s` cho lỗi tạm thời (503/429/500/timeout), thông báo lỗi tiếng Việt qua `_format_llm_error`. |
| `core/parsers.py` | `parse_resume_markdown()` (cache prefix `resume_v2:<sha256>`) và `extract_jd_requirements()` (`MIN_JD_CHARS = 20`, cache prefix `jd_v4:<sha256>`, chuẩn hóa nhóm kỹ năng OR `SkillGroup` tránh lặp vào AND/keywords và `_normalize_parenthetical_terms()` chuyển cụm dạng `"Term (Alias)"` thành `SkillAlias`). |
| `core/ats_scorer.py` | Chấm 6 trụ cột (`keyword_match`: 0.40, `skills_coverage`: 0.20, `title_match`: 0.15, `section_completeness`: 0.10, `date_consistency`: 0.05, `writing_quality`: 0.10; tự tái phân phối trọng số khi thiếu tín hiệu). Hỗ trợ nhóm kỹ năng thay thế OR (`SkillGroup`, `min_match`), phát hiện Keyword Stuffing (phạt `0.75`), `unlisted_evidence_skills`, kiểm tra hành văn (`missing_metric` kèm `_suggest_metric_hint()`, `weak_opener`, `first_person`, `too_long > 40 words`, `date_format`, vấn đề Summary, tư vấn Học vấn, `lack_metrics_penalty` khi tỷ lệ bullet có số liệu < 50%), tính `compute_breakdown_scores()` và `_build_score_improvements()`. |
| `core/cv_highlighter.py` | `build_cv_highlight_report()`, `render_cv_highlight_html()`: ánh xạ lỗi từ `WritingQualityReport` và tô màu trực tiếp từng phần/dòng của `ParsedResume` trên bản xem trước HTML theo 3 nhóm (`hl-too-long`, `hl-missing-metric`, `hl-format-issue`), gắn `ATSParseReport` alerts, escape HTML bằng `html.escape(..., quote=True)`. |
| `core/cv_editor.py` | `build_edit_actions()`, `locate_rewrite_target()`, `apply_edit_action()`, `export_resume_docx()`: hỗ trợ xác nhận `Áp dụng / Bỏ qua` đề xuất sửa từ Lớp 3 & tất định trên bản nháp `ParsedResume` và xuất CV 1 cột chuẩn ATS (`.docx`). |
| `core/language.py` | `detect_text_language()`, `detect_resume_language()`, `is_language_mismatch()`: nhận diện ngôn ngữ CV (Việt/Anh) và kiểm tra lệch ngôn ngữ khi gợi ý hoặc chỉnh sửa. |
| `core/llm_advisor.py` | `generate_cv_coaching()`, `format_coaching_markdown()`: tạo `improved_summary` và `bullet_rewrites` theo STAR / Google XYZ kèm `metric_hint`, xuất báo cáo Markdown chỉ gồm 3 lớp phản hồi. |
| `core/database.py` | `AnalysisRecord` và các hàm SQLite (`init_db()`, `save_analysis()`, `list_analyses()`, `get_analysis_by_id()`, `delete_analysis()`, `get_cached_payload()`, `set_cached_payload()`) dùng `data/career_assistant.db` (tự bỏ qua nếu tệp DB chưa tồn tại khi chỉ đọc). Quản lý 2 bảng `cv_jd_analyses` và `llm_cache`. |
| `app.py` | Dashboard Streamlit: `run_cv_jd_evaluation()`, `record_to_view_payload()`, `recompute_draft_payload()`, nhập JD bắt buộc (>= 20 ký tự, không JD mẫu), 4 metric tổng quan kèm delta, 3 Tab đúng 3 lớp phản hồi (Tab 2 gộp Đánh dấu lỗi & Sửa CV 2 cột kiểu Cake ATS với `#1/#2`, `Áp dụng / Bỏ qua / Hoàn tác`, lưu bản nháp vào Lịch sử, tải `.docx`). |

## 3. Kiểm thử, CI và Lưu trữ

- **9 tệp kiểm thử (`tests/`) và tiện ích CI**:
  - `test_intake.py`, `test_parsers.py`, `test_ats_scorer.py`, `test_cv_highlighter.py`, `test_cv_editor.py`, `test_llm_advisor.py`, `test_database.py`, `test_e2e_app.py`, `test_acceptance_3layer.py` (dùng `pdf_fixtures.py` nạp CV mẫu từ `dataset/sample_cvs/` hoặc tự sinh PDF in-memory khi chạy trên CI).
- **CI (`.github/workflows/ci.yml`)**: chạy trên `ubuntu-latest`, Python `3.11`, thực thi `flake8` (`E9,F63,F7,F82`) và `pytest -v`.
- **Thực nghiệm định lượng (`scripts/benchmark_v2.py`, `docs/benchmark_v2_results.json`)**: Bộ kịch bản tái lập và số liệu đo 3 nhóm cho v2 (Intake trên `934` PDF Việt Nam: TB `115.16 ms/CV`, `79.01%` bố cục 2 cột; ATS Scorer & Highlight Lớp 2 trên `24` cặp CV-JD: độ lệch lặp `0.0`, ánh xạ `340/340` lỗi; Cache SHA-256 giảm `99.93%` độ trễ Parse và `23/23` câu AI Rewrite tuân thủ STAR/Google XYZ; chi tiết tại `docs/bao_cao_tien_do.md` Mục 10).
- **Tệp dữ liệu/tài liệu cục bộ được gitignore**:
  - `data/career_assistant.db`: cơ sở dữ liệu runtime cục bộ (giữ nguyên, không xóa hoặc commit).
  - `dataset/`: bộ dữ liệu CV thử nghiệm cục bộ.
  - `docs/archive/`: nơi lưu trữ hai tệp báo cáo `.docx` bản thảo cũ từ v1.
- **Quy ước ký tự**: Toàn bộ mã nguồn, test và tài liệu chuẩn dùng dấu câu ASCII (`-`, `->`, `...`), không dùng emoji hay ký tự trang trí Unicode.
