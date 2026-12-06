"""
Kiểm thử Chặng 2.5: Bộ phân loại nhóm ngành CV (core/domain_classifier.py).
Mục đích: Xác minh mô hình TF-IDF + LogisticRegression tải thành công, đạt ngưỡng chất lượng
trên tập test thực nghiệm và nhận diện đúng cả CV tiếng Anh lẫn tiếng Việt.
"""

import json
from pathlib import Path

from core.domain_classifier import DEFAULT_METRICS_PATH, DEFAULT_MODEL_PATH, DomainClassifier


def test_trained_model_and_metrics_exist():
    assert DEFAULT_MODEL_PATH.exists(), "Chưa có file mô hình models/domain_classifier.joblib"
    assert DEFAULT_METRICS_PATH.exists(), "Chưa có file chỉ số models/domain_classifier_metrics.json"

    metrics = json.loads(DEFAULT_METRICS_PATH.read_text(encoding="utf-8"))
    assert len(metrics["labels"]) == 8
    assert metrics["holdout_accuracy"] >= 0.70
    assert metrics["holdout_macro_f1"] >= 0.68


def test_domain_classifier_english_samples():
    clf = DomainClassifier()

    it_cv = (
        "Summary: Experienced Systems Administrator and Backend Developer. "
        "Skills: Linux, Active Directory, Cisco networking, SQL, Python, Docker, troubleshooting servers."
    )
    econ_cv = (
        "Summary: Senior Financial Analyst and Accountant with GAAP experience. "
        "Skills: General ledger, accounts payable, financial statements, budgeting, forecasting, Excel, SAP."
    )
    health_cv = (
        "Summary: Registered Nurse with 5 years in hospital clinical care. "
        "Skills: Patient assessment, EMR charting, medication administration, CPR, HIPAA compliance."
    )
    edu_cv = (
        "Summary: Elementary School Teacher focused on student learning. "
        "Skills: Lesson planning, curriculum development, classroom management, differentiated instruction, grading."
    )
    eng_cv = (
        "Summary: Mechanical and Electrical Engineer with CAD and manufacturing experience. "
        "Skills: AutoCAD, SolidWorks, PLC troubleshooting, aircraft maintenance, equipment reliability."
    )
    design_cv = (
        "Summary: Senior Graphic Designer and Digital Media Specialist. "
        "Skills: Adobe Photoshop, Illustrator, InDesign, Figma, UI/UX design, branding, social media."
    )
    hr_cv = (
        "Summary: Human Resources Generalist and Talent Acquisition Specialist. "
        "Skills: Recruiting, onboarding, payroll administration, employee relations, HRIS, benefits."
    )

    assert clf.predict(it_cv).domain == "IT"
    assert clf.predict(econ_cv).domain == "ECONOMICS"
    assert clf.predict(health_cv).domain == "HEALTHCARE"
    assert clf.predict(edu_cv).domain == "EDUCATION"
    assert clf.predict(eng_cv).domain == "ENGINEERING"
    assert clf.predict(design_cv).domain == "DESIGN_MEDIA"
    assert clf.predict(hr_cv).domain == "HR_ADMIN"


def test_domain_classifier_vietnamese_fallback():
    clf = DomainClassifier()

    vn_econ = "Kinh nghiệm 3 năm làm kế toán tổng hợp, báo cáo tài chính, kê khai thuế và đối chiếu công nợ trên MISA."
    vn_it = "Kỹ sư phần mềm phát triển hệ thống backend bằng Python, FastAPI, Docker và tối ưu truy vấn SQL."
    vn_edu = "Giáo viên tiếng Anh có kinh nghiệm soạn giáo án, giảng dạy IELTS và quản lý lớp học."
    vn_eng = "Kỹ sư cơ khí thành thạo AutoCAD, SolidWorks, lập trình PLC và tự động hóa nhà máy."
    vn_design = "Thiết kế đồ họa UI/UX dùng Figma, Photoshop, Illustrator và sáng tạo nội dung truyền thông."
    vn_hr = "Chuyên viên nhân sự phụ trách tuyển dụng, chấm công, hành chính văn phòng và đào tạo hội nhập."

    assert clf.predict(vn_econ).domain == "ECONOMICS"
    assert clf.predict(vn_it).domain == "IT"
    assert clf.predict(vn_edu).domain == "EDUCATION"
    assert clf.predict(vn_eng).domain == "ENGINEERING"
    assert clf.predict(vn_design).domain == "DESIGN_MEDIA"
    assert clf.predict(vn_hr).domain == "HR_ADMIN"
