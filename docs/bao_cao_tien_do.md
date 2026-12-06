# Báo cáo Tiến độ Giai đoạn 1 - AI Career Assistant

- **Nhánh Git thực hiện:** `feature/multidomain-core`
- **Mục tiêu Giai đoạn 1:** Hoàn thiện lõi phân tích và chấm điểm CV thống nhất theo **thang chuẩn Công nghệ thông tin (CNTT)**, kết hợp bộ phân loại ngành Chặng 2.5 để nhận diện CV trái ngành và gắn ngữ cảnh ngành gốc/kỹ năng chuyển đổi phục vụ hiệu chỉnh nhận xét bằng AI ở các giai đoạn sau.
- **Tệp theo dõi kế hoạch:** [`TASKS_TRACKER.md`](../TASKS_TRACKER.md)

---

## 1. Bảng theo dõi các Task trong Giai đoạn 1

| Mã Task | Nội dung chính | Trạng thái | Kết quả kiểm chứng |
| :---: | :--- | :--- | :--- |
| **1.1** | Tách phạm vi Giai đoạn 1, gom nền Chặng 2.5 và khởi tạo báo cáo | Hoàn thành | `flake8` 2 file nền đạt 0 lỗi; stash Giai đoạn 2 an toàn |
| **1.2** | Thống nhất thang chấm CNTT và gắn ngữ cảnh trái ngành trong Core Engine | Chưa làm | - |
| **1.3** | Đồng bộ toàn bộ bộ kiểm thử Chặng 1-4 và kịch bản IT vs Trái ngành | Chưa làm | - |
| **1.4** | Kiểm chứng tổng thể CI local và chốt báo cáo Giai đoạn 1 | Chưa làm | - |

---

## 2. Nhật ký thực hiện chi tiết từng Task

### Task 1.1 - Tách phạm vi Giai đoạn 1, gom nền Chặng 2.5 và khởi tạo báo cáo
- **Vấn đề trước khi làm:** Trên working tree của nhánh `feature/multidomain-core` đang lẫn code của Giai đoạn 2 (`core/career_transitions.py` đã bị stage nhầm, cùng `core/llm_advisor.py`, `tests/test_career_transition_advisor.py` và `CONTEXT.md`), khiến việc tách commit theo nhánh và kiểm chứng độc lập CI bị vướng.
- **Công việc đã thực hiện:**
  1. Gỡ `core/career_transitions.py` khỏi vùng staging bằng `git restore --staged core/career_transitions.py`.
  2. Đóng gói tạm 4 tệp thuộc Giai đoạn 2/4 vào Git stash có tên `wip-stage2-career-transition-and-context` (kèm tệp untracked `tests/test_career_transition_advisor.py`) để bảo toàn toàn bộ công sức đã làm mà vẫn giữ Giai đoạn 1 sạch sẽ.
  3. Gom các thành phần nền Chặng 1-2.5 sẵn sàng cho Task 1.1:
     - `core/section_parser.py`: mở rộng bộ lọc độ dài tiêu đề tối đa 65 ký tự, cho phép tiêu đề dãn chữ vỡ font của Canva/TopCV (độ dài token trung bình <= 2.5) đi qua bộ lọc số từ.
     - `core/domain_classifier.py` và `models/`: tích hợp bộ phân loại 8 nhóm ngành (`IT`, `ECONOMICS`, `HEALTHCARE`, `EDUCATION`, `ENGINEERING`, `DESIGN_MEDIA`, `HR_ADMIN`, `OTHER`) dùng TF-IDF + LogisticRegression kết hợp từ khóa song ngữ Việt-Anh (chỉ số lưu tại `models/domain_classifier_metrics.json`: holdout accuracy 0.7223, macro-F1 0.7099 trên 2.481 CV).
     - `requirements.txt`: bổ sung `scikit-learn>=1.4.0`, `joblib>=1.3.0`, `python-docx>=1.1.0`.
  4. Cập nhật kế hoạch 4 giai đoạn vào `TASKS_TRACKER.md` và khởi tạo báo cáo trực tiếp tại `docs/bao_cao_tien_do.md`.
- **Kiểm chứng Task 1.1:**
  - Chạy `flake8` trên `core/section_parser.py` và `core/domain_classifier.py` với bộ chọn `E9,F63,F7,F82`: đạt **0 lỗi**.
  - Kiểm tra `git stash list` xác nhận có đúng 1 stash `wip-stage2-career-transition-and-context`.
