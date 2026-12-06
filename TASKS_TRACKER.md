# Kế hoạch theo dõi công việc - AI Career Assistant

> Định hướng: Chấm điểm và đánh giá CV theo thang chuẩn Công nghệ thông tin (CNTT), đồng thời nhận diện CV trái ngành ở Chặng 2.5 để tầng AI sử dụng nguồn dataset hiệu chỉnh nhận xét chuẩn xác và công bằng hơn.
> Quy trình Git: Commit từng task trực tiếp vào nhánh `main` (không cần tạo nhánh phụ hay Pull Request).

---

## Tổng quan 4 Giai đoạn

```text
main
  |-- Giai đoạn 1: Thống nhất thang chấm CNTT & gắn ngữ cảnh trái ngành (Core Engine + Tests)
  |-- Giai đoạn 2: Cố vấn AI 2 nhánh (CV IT vs CV trái ngành hiệu chỉnh từ Dataset)
  |-- Giai đoạn 3: Lưu lịch sử SQLite & Giao diện Web Streamlit
  +-- Giai đoạn 4: Đồng bộ README, CONTEXT & dọn repo
```

---

## Giai đoạn 1 - Thống nhất thang chấm CNTT & gắn ngữ cảnh trái ngành

- [x] **Task 1.1 - Tách phạm vi Giai đoạn 1, gom nền Chặng 2.5 và khởi tạo báo cáo live**
  - Gỡ `core/career_transitions.py` khỏi stage và cất tạm 4 tệp Giai đoạn 2/4 (`core/career_transitions.py`, `core/llm_advisor.py`, `tests/test_career_transition_advisor.py`, `CONTEXT.md`) vào `stash@{0}` (`wip-stage2-career-transition-and-context`).
  - Gom nền Chặng 1-2.5 (`core/section_parser.py`, `core/domain_classifier.py`, `models/`, `requirements.txt`), khởi tạo `docs/bao_cao_tien_do.md` và gộp fast-forward vào `main`.
- [x] **Task 1.2 - Thống nhất thang chấm CNTT và gắn ngữ cảnh trái ngành (Core Engine)**
  - `core/skills_extractor.py`: bổ sung `origin_domain`, `origin_domain_skills`, `analyze_cv_for_it_scale()`.
  - `core/ats_scorer.py`: xóa `backend`/`archetype` (hết 4 lỗi `flake8 F821`), chấm thống nhất theo thang CNTT, bổ sung `detected_domain`, `is_cross_domain`, tách điểm `foundation_score` (/45) vs `it_readiness_score` (/55), kết hợp từ điển ngành gốc khi chấm tác động/chiều sâu.
  - `core/resume_schema.py`: bỏ `archetype`, đồng bộ đầy đủ trường đánh giá trái ngành vào JSON Resume và thêm mục Transferable Skills vào Structured Markdown.
- [x] **Task 1.3 - Đồng bộ bộ Test Chặng 1-4 và kiểm thử kịch bản IT vs Trái ngành**
  - Cập nhật `test_unit_core.py`, `test_taxonomies.py`, `test_multidomain_pipeline.py`, `test_skills_extractor.py`, `test_ats_scorer.py`, `test_resume_schema.py`, `test_utils.py`, `test_llm_advisor.py`, `test_single_cv.py`.
  - Kiểm chứng thành công với `flake8` (0 lỗi) và `pytest -v` (30 passed, 1 skipped).
- [x] **Task 1.4 - Kiểm chứng tổng thể CI local và chốt báo cáo Giai đoạn 1**
  - Chạy `flake8`, `pytest -v` (30 passed, 1 skipped), `python -m tests.test_ats_scorer` (trung bình 76.5/100 trên 8 CV mẫu).
  - Chốt số liệu thực tế vào `docs/bao_cao_tien_do.md` trên nhánh `main` (chưa push theo yêu cầu).

---

## Giai đoạn 2 - Cố vấn AI 2 nhánh hiệu chỉnh từ Dataset

- [x] **Task 2.1 - Khôi phục `core/career_transitions.py` và kết nối dữ liệu JD IT mẫu từ `dataset/`**
  - Khôi phục `core/career_transitions.py` từ `stash@{0}` (đọc 1.344 lộ trình JobHop & 2.965 nghề ESCO kèm fallback `BUILTIN_TRANSITION_SUMMARY`).
  - Bổ sung tầng tra cứu benchmark JD CNTT từ `dataset/linkedin_jds/jds_clean.csv` (`get_it_jd_benchmark`, `format_jd_benchmark_block`) kèm `BUILTIN_IT_JD_BENCHMARKS` cho CI.
- [x] **Task 2.2 - Thiết kế bộ điều phối nhận xét 2 nhánh (`advise_it_cv` vs `advise_cross_domain_cv`) trong `core/llm_advisor.py`**
  - Xóa bỏ phần Backend/Archetype cũ (`ArchitectureUpgradeItem`, `suggest_architecture_upgrades()`).
  - Xây dựng Nhánh A (`CVAdviceResult`, `advise_it_cv()`) và Nhánh B (`CareerTransitionAdviceResult`, `advise_cross_domain_cv()`) nối `JobHop/ESCO` + `LinkedIn IT JDs` kèm điểm tách Nền tảng (/45) vs Sẵn sàng CNTT (/55).
  - Thêm hàm điều phối thống nhất `advise()` rẽ nhánh tự động theo cờ `is_cross_domain`.
- [x] **Task 2.3 - Hoàn thiện Test Chặng 5 (Offline + Live Gemini) và kiểm chứng CI**
  - Khôi phục và nâng cấp `tests/test_career_transition_advisor.py` (7 test end-to-end, JD benchmark + CI fallback, điều phối 2 nhánh offline).
  - Đồng bộ `tests/test_llm_advisor.py` và `tests/test_single_cv.py` (hỗ trợ `--offline`, xóa emoji/ký tự lạ).
  - Kiểm chứng thành công với `flake8` (0 lỗi), `pytest -v` (37 passed, 1 skipped) và `python -m tests.test_single_cv 0 --offline`.

---

## Giai đoạn 3 - Lưu lịch sử SQLite & Giao diện Streamlit

- [x] **Task 3.1 - Xây dựng tầng lưu lịch sử phân tích SQLite (`core/database.py`)**
  - Cấu hình `.gitignore` loại trừ `*.db`, `*.sqlite`, `*.sqlite3` và thư mục `data/`.
  - Tạo `core/database.py` với bảng `analysis_history` và các hàm `init_db`, `save_analysis`, `list_analyses`, `get_analysis_by_id`, `delete_analysis`, `clear_analyses` (tự động đóng kết nối, không tạo file DB rác khi chưa có dữ liệu).
  - Tạo `tests/test_database.py` kiểm thử đủ cả 2 nhánh IT vs trái ngành trên `tmp_path` (`flake8` 0 lỗi, `pytest` 2/2 passed).
- [x] **Task 3.2 - Xây dựng Dashboard Streamlit (`app.py`) hiển thị thang CNTT và hiệu chỉnh trái ngành**
  - Xây dựng tầng pipeline thuần Python (`load_sample_it_jds`, `run_cv_analysis_pipeline`, `record_to_view_payload`) để dùng chung cho giao diện và kiểm thử tự động.
  - Xây dựng giao diện Streamlit gồm Sidebar (Upload PDF, chọn ngành, chọn 10 JD mẫu từ Builtin + LinkedIn JDs, bật/tắt Gemini Live API, lịch sử SQLite Xem/Xóa) và 2 Tab hiển thị đầy đủ điểm 4 trụ cột, tách điểm Nền tảng (/45) vs Sẵn sàng CNTT (/55), tải `resume.json`/`resume.md`, nhận xét AI 2 nhánh.
- [x] **Task 3.3 - Kiểm thử E2E (Offline + Live Gemini)**
  - Tạo `tests/test_e2e_app.py` (5 test: E2E PDF IT + SQLite, E2E PDF trái ngành + Experience Fallback, Guardrail PDF lỗi, `AppTest` giao diện `app.py`, và test Gemini Live tùy chọn).
  - Chạy kiểm chứng thực tế trên CV thật IT (`CV_backend_1.pdf`: 85.0d) và CV thật ngoài IT (`001b0f5d-5fa7-470c-a66d-a6af91577d57.pdf`: 38.5d, Nền tảng 35.5/45 -> gợi ý Data Analyst).
  - Kiểm chứng thành công với `flake8` (0 lỗi) và `pytest -v` (43 passed, 2 skipped).

---

## Giai đoạn 4 - Đồng bộ tài liệu & dọn repo

- [ ] **Task 4.1 - Cập nhật `README.md` và `CONTEXT.md` theo kiến trúc mới**
- [ ] **Task 4.2 - Dọn file `.docx`, `TASKS_TRACKER.md`, cấu hình `.gitignore` và kiểm tra cuối**
