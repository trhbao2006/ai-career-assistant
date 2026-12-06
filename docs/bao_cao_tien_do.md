# Báo cáo Tiến độ Giai đoạn 1 - AI Career Assistant

- **Nhánh Git thực hiện:** `main` (đã gộp fast-forward từ `feature/multidomain-core` theo quy trình commit trực tiếp vào `main`)
- **Mục tiêu Giai đoạn 1:** Hoàn thiện lõi phân tích và chấm điểm CV thống nhất theo **thang chuẩn Công nghệ thông tin (CNTT)**, kết hợp bộ phân loại ngành Chặng 2.5 để nhận diện CV trái ngành và gắn ngữ cảnh ngành gốc/kỹ năng chuyển đổi phục vụ hiệu chỉnh nhận xét bằng AI ở các giai đoạn sau.
- **Tệp theo dõi kế hoạch:** [`TASKS_TRACKER.md`](../TASKS_TRACKER.md)

---

## 1. Bảng theo dõi các Task trong Giai đoạn 1

| Mã Task | Nội dung chính | Trạng thái | Kết quả kiểm chứng |
| :---: | :--- | :--- | :--- |
| **1.1** | Tách phạm vi Giai đoạn 1, gom nền Chặng 2.5 và khởi tạo báo cáo | Hoàn thành | `flake8` 2 tệp nền đạt 0 lỗi; đã gộp fast-forward vào `main`; stash Giai đoạn 2 an toàn |
| **1.2** | Thống nhất thang chấm CNTT và gắn ngữ cảnh trái ngành trong Core Engine | Hoàn thành | `flake8` toàn repo đạt **0 lỗi** (xử lý hết 4 lỗi `F821`) |
| **1.3** | Đồng bộ toàn bộ bộ kiểm thử Chặng 1-4 và kịch bản IT vs Trái ngành | Hoàn thành | `flake8` 0 lỗi; `pytest -v` đạt **30 passed, 1 skipped** |
| **1.4** | Kiểm chứng tổng thể CI local và chốt báo cáo Giai đoạn 1 | Hoàn thành | `flake8` 0 lỗi; `pytest -v` 30 passed / 1 skipped; benchmark 8 CV đạt **76.5 / 100** |

---

## 2. Nhật ký thực hiện chi tiết từng Task

### Task 1.1 - Tách phạm vi Giai đoạn 1, gom nền Chặng 2.5 và khởi tạo báo cáo
- **Vấn đề trước khi làm:** Trên working tree đang lẫn code của Giai đoạn 2 (`core/career_transitions.py` đã bị stage nhầm, cùng `core/llm_advisor.py`, `tests/test_career_transition_advisor.py` và `CONTEXT.md`), khiến việc tách commit theo từng task và kiểm chứng độc lập CI bị vướng.
- **Công việc đã thực hiện:**
  1. Gỡ `core/career_transitions.py` khỏi vùng staging bằng `git restore --staged core/career_transitions.py`.
  2. Đóng gói tạm 4 tệp thuộc Giai đoạn 2/4 vào Git stash `stash@{0}` (`wip-stage2-career-transition-and-context`) để bảo toàn toàn bộ code đã viết mà vẫn giữ Giai đoạn 1 sạch sẽ.
  3. Gom các thành phần nền Chặng 1-2.5 và gộp fast-forward vào `main`:
     - `core/section_parser.py`: mở rộng bộ lọc độ dài tiêu đề tối đa 65 ký tự, cho phép tiêu đề dãn chữ vỡ font của Canva/TopCV (độ dài token trung bình <= 2.5) đi qua bộ lọc số từ.
     - `core/domain_classifier.py` và `models/`: tích hợp bộ phân loại 8 nhóm ngành (`IT`, `ECONOMICS`, `HEALTHCARE`, `EDUCATION`, `ENGINEERING`, `DESIGN_MEDIA`, `HR_ADMIN`, `OTHER`) dùng TF-IDF + LogisticRegression kết hợp từ khóa song ngữ Việt-Anh (chỉ số lưu tại `models/domain_classifier_metrics.json`: holdout accuracy 0.7223, macro-F1 0.7099 trên 2.481 CV).
     - `requirements.txt`: bổ sung `scikit-learn>=1.4.0`, `joblib>=1.3.0`, `python-docx>=1.1.0`.
  4. Cập nhật kế hoạch 4 giai đoạn vào `TASKS_TRACKER.md` và khởi tạo báo cáo tại `docs/bao_cao_tien_do.md`.
- **Kiểm chứng Task 1.1:**
  - Chạy `flake8` trên `core/section_parser.py` và `core/domain_classifier.py` với bộ chọn `E9,F63,F7,F82`: đạt **0 lỗi**.
  - Kiểm tra `git stash list` xác nhận có đúng 1 stash `wip-stage2-career-transition-and-context`; đã chuyển sang `main` và fast-forward thành công.

### Task 1.2 - Thống nhất thang chấm CNTT và gắn ngữ cảnh trái ngành (Core Engine)
- **Vấn đề trước khi làm:** `core/ats_scorer.py` còn 4 lỗi `flake8 F821` do giữ nhánh gọi `COMPANY_ARCHETYPES`/`ARCHETYPE_CORE_SKILLS` sau khi xóa `backend.py`, tham số `archetype` không còn trong `ATSScoreResult` gây nguy cơ `TypeError`, và `core/resume_schema.py` còn đọc `ats_res.archetype`. Hệ thống chưa tách rõ điểm nền tảng CV với độ sẵn sàng CNTT khi chấm CV trái ngành trên cùng thang CNTT.
- **Công việc đã thực hiện:**
  1. **Cập nhật `core/skills_extractor.py`:**
     - Bổ sung `origin_domain: str = "it"` và `origin_domain_skills: Optional[Dict[str, List[str]]] = None` vào `SkillExtractionResult`.
     - Mở rộng `analyze_cv_skills(sections, domain="it", origin_domain=None)` để tự động trích thêm kỹ năng ngành gốc khi `origin_key != domain_key`, đồng thời bổ sung hàm tiện ích `analyze_cv_for_it_scale()`.
  2. **Cập nhật `core/ats_scorer.py`:**
     - Xóa sạch `BACKEND_TECHNICAL_TERMS`, `extract_backend_terms()`, tham số `archetype` và nhánh `COMPANY_ARCHETYPES`/`ARCHETYPE_CORE_SKILLS`; chuẩn hóa tham số mặc định `domain="it"` ở tất cả các hàm.
     - Bổ sung vào `ATSScoreResult` các trường ngữ cảnh trái ngành: `detected_domain`, `is_cross_domain`, `foundation_score` (Cấu trúc /20 + Tác động /25 = /45), `it_readiness_score` (Kỹ năng /40 + Trình bày /15 = /55) và `origin_domain_skills`.
     - Trong `score_skill_coverage()`: dùng đồng nhất trọng số/core skills từ `get_domain_config(domain_key)`.
     - Trong `score_impact_and_metrics()`: khi có `origin_domain` khác ngành đánh giá, hợp nhất thuật ngữ chuyên môn và động từ hành động của cả ngành gốc lẫn CNTT để chấm công bằng cột Nền tảng CV (không phạt oan CV trái ngành).
     - Trong `score_presentation_and_consistency()` và `evaluate_cv_ats()`: nới lỏng kiểm tra link GitHub bắt buộc khi `is_cross_domain=True`, phản hồi rõ khi mục Skills chưa có từ khóa CNTT, phân loại mức sẵn sàng (`High IT Readiness`, `Moderate IT Readiness`, `Early Transition (Cross-Domain)`) và bảo toàn tên 8 nhóm ngành ở `detected_domain`.
  3. **Cập nhật `core/resume_schema.py`:**
     - Xóa `"archetype": ats_res.archetype`; đồng bộ `foundation_score`, `it_readiness_score`, `detected_domain`, `is_cross_domain`, `origin_domain_skills` và `transferable_skills` vào JSON Resume.
     - Trong `build_markdown_resume()`: bổ sung mục `## Kỹ năng Chuyển đổi (Transferable Skills)` khi có dữ liệu để truyền ngữ cảnh cho tầng AI ở Giai đoạn 2.
- **Kiểm chứng Task 1.2:**
  - Chạy `.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics`: đạt **0 lỗi** (đã xử lý dứt điểm 4 lỗi `F821`).

### Task 1.3 - Đồng bộ bộ kiểm thử Chặng 1-4 và kiểm thử kịch bản IT vs Trái ngành
- **Vấn đề trước khi làm:** `pytest -v` lỗi collection tại `tests/test_unit_core.py` (do import `config.taxonomies.backend` đã xóa); các tệp kiểm thử khác còn truyền tham số `archetype`, `domain="backend"` hoặc kiểm tra 9 nhóm kỹ năng Backend cũ.
- **Công việc đã thực hiện:**
  1. **Cập nhật bộ Unit Test và Taxonomy (`tests/test_unit_core.py`, `tests/test_taxonomies.py`):**
     - Bỏ toàn bộ import `config.taxonomies.backend`, chuyển sang kiểm tra `DOMAIN_REGISTRY`, `IT_GENERAL_TAXONOMY` và 4 nhóm kỹ năng CNTT mới (`software_and_data`, `engineering_and_concepts`, `cloud_devops_security`, `systems_and_support`).
     - Xác nhận danh sách 5 nhóm domain hỗ trợ (`it`, `economics`, `healthcare`, `education`, `other`) và alias `backend -> it`.
  2. **Cập nhật luồng đa ngành và kiểm thử end-to-end (`tests/test_multidomain_pipeline.py`):**
     - Bổ sung bài test `test_it_scale_cross_domain_calibration_flow()` kiểm thử trọn chuỗi: `DomainClassifier` nhận diện CV Kinh tế thiếu mục Projects -> `analyze_cv_for_it_scale()` -> `evaluate_cv_ats()` chấm trên thang CNTT -> `build_structured_resume()`, xác nhận cờ `is_cross_domain=True`, `used_experience_fallback=True`, `foundation_score >= 40.0`, nhãn mức độ thuộc nhóm IT Readiness và không còn khóa `archetype`.
  3. **Đồng bộ báo cáo CLI các chặng và tương thích chữ ký hàm (`test_skills_extractor.py`, `test_ats_scorer.py`, `test_resume_schema.py`, `test_utils.py`, `test_llm_advisor.py`, `test_single_cv.py`):**
     - Bỏ `archetype` và `tests/backend`; cập nhật bảng thống kê kỹ năng theo 4 nhóm CNTT và bảng so sánh điểm thang CNTT mặc định vs Custom IT JD kèm tách điểm Nền tảng (/45) và Sẵn sàng IT (/55).
     - Gỡ bỏ các ký tự trang trí/emoji trong các tệp đã chỉnh sửa.
- **Kiểm chứng Task 1.3:**
  - `flake8` toàn repo: **0 lỗi**.
  - `pytest -v`: **30 passed, 1 skipped** (`test_stage5_samples` bỏ qua mặc định khi `RUN_LIVE_LLM_TEST != "true"`).

### Task 1.4 - Kiểm chứng tổng thể CI local và chốt Giai đoạn 1
- **Công việc đã thực hiện:**
  1. Chạy kiểm chứng toàn bộ bộ công cụ CI và kịch bản thực nghiệm trên nhánh `main` (không thực hiện `git push`).
  2. Kiểm tra trạng thái Git và xác nhận `stash@{0}` (`wip-stage2-career-transition-and-context`) còn nguyên vẹn cho Giai đoạn 2.
  3. Tổng hợp số liệu thực tế vào bảng dưới đây để người dùng rà soát trước khi sang Giai đoạn 2.

---

## 3. Bảng tổng hợp kết quả kiểm chứng Giai đoạn 1

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả đo được thực tế |
| :--- | :--- | :--- |
| Kiểm tra cú pháp & biến lỗi | `.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics` | **0 lỗi** (exit code 0) |
| Bộ kiểm thử tự động toàn repo | `.\venv\Scripts\python.exe -m pytest -v` | **30 passed, 1 skipped** (`test_stage5_samples` bỏ qua mặc định khi chưa bật `RUN_LIVE_LLM_TEST=true`) |
| Kiểm thử bảng điểm thang CNTT trên 8 CV mẫu | `.\venv\Scripts\python.exe -m tests.test_ats_scorer` | **76.5 / 100 điểm** trung bình (8/8 CV chạy thành công; 4/8 CV đạt >= 80 điểm) |
| Bảo toàn công việc Giai đoạn 2 | `git stash list` | Còn nguyên `stash@{0}: On feature/multidomain-core: wip-stage2-career-transition-and-context` |

### Danh sách commit trên nhánh `main` (chưa push lên `origin/main`)
1. `029c4bf` - Bo Taxonomy moi, da nganh
2. `6b53da6` - chore(core): tach pham vi giai doan 1, bo sung router nganh va khoi tao bao cao
3. `9580ccd` - refactor(ats): thong nhat thang cham CNTT va gan ngu canh trai nganh
4. `18f4f28` - test(core): dong bo bo test chang 1-4 theo thang cham CNTT va trai nganh
5. Commit Task 1.4 hiện tại - `docs(report): tong hop ket qua kiem chung va chot giai doan 1`

### Lưu ý ghi nhận sau khi chạy `tests.test_ats_scorer` trên 8 CV mẫu
- Trong 8 CV phần mềm mẫu (`tests/CV Test/`), có 4 CV (`CV_Backend_Developer.pdf`, `CV_Computer_Science_AI_Backend.pdf`, `CV_Fullstack_Web_Developer.pdf`, `CV_Software_Engineer_Java.pdf`) được bộ phân loại TF-IDF ở Chặng 2.5 gán nhãn `ENGINEERING` thay vì `IT` (do đặc trưng dữ liệu huấn luyện tiếng Anh giữa nhóm Kỹ sư/Software và Engineering).
- Nhờ cơ chế chấm thống nhất trên thang CNTT (`domain="it"`), 4 CV này vẫn được chấm đúng năng lực CNTT (`85.0`, `69.3`, `80.0`, `85.0`), nhưng có thể cân nhắc bổ sung hậu kiểm quy tắc từ khóa IT trong `DomainClassifier` ở bước tinh chỉnh nếu muốn giảm nhầm lẫn `IT` <-> `ENGINEERING`.
