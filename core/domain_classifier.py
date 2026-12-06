"""Chặng 2.5: Bộ phân loại nhóm ngành CV (8 nhóm: IT, Economics, Healthcare, Education, Engineering, Design/Media, HR/Admin, Other)."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Dict, Optional

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline

DEFAULT_MODEL_PATH = Path("models/domain_classifier.joblib")
DEFAULT_METRICS_PATH = Path("models/domain_classifier_metrics.json")

VN_DIACRITICS_RE = re.compile(
    r"[ăđơưĂĐƠƯảãạắằẳẵặấầẩẫậẻẽẹếềểễệỉĩịỏõọốồổỗộớờởỡợủũụứừửữựỷỹỵ"
    r"ẢÃẠẮẰẲẴẶẤẦẨẪẬẺẼẸẾỀỂỄỆỈĨỊỎÕỌỐỒỔỖỘỚỜỞỠỢỦŨỤỨỪỬỮỰỶỸỴ]"
)

BILINGUAL_DOMAIN_KEYWORDS = {
    "IT": re.compile(
        r"\b(software|developer|programmer|backend|frontend|fullstack|java|python|javascript|"
        r"typescript|sql|linux|devops|docker|kubernetes|aws|react|node\.?js|fastapi|django|"
        r"spring|active directory|cisco|help ?desk|sysadmin|network|cybersecurity|"
        r"lập trình|phần mềm|công nghệ thông tin|kỹ sư phần mềm|kiểm thử|tester|qa|qc|mạng máy tính)\b",
        re.I,
    ),
    "ECONOMICS": re.compile(
        r"\b(finance|financial|accounting|accountant|banking|audit|tax|gaap|ledger|sales|"
        r"marketing|business development|crm|b2b|revenue|budget|forecast|reconciliation|"
        r"kế toán|tài chính|ngân hàng|kinh doanh|bán hàng|kiểm toán|thuế|xuất nhập khẩu|"
        r"logistics|thương mại|chứng khoán|tín dụng)\b",
        re.I,
    ),
    "HEALTHCARE": re.compile(
        r"\b(healthcare|hospital|medical|nurse|nursing|clinical|patient|doctor|physician|"
        r"pharmacy|pharmacist|cpr|hipaa|emr|ehr|wellness|fitness|nutrition|"
        r"y tế|bệnh viện|bác sĩ|điều dưỡng|dược sĩ|dược phẩm|phòng khám|y khoa|nha khoa|xét nghiệm)\b",
        re.I,
    ),
    "EDUCATION": re.compile(
        r"\b(teacher|teaching|curriculum|classroom|professor|lecturer|tutor|pedagogy|"
        r"lesson plan|grading|special education|ielts|esl|lms|"
        r"giáo viên|giảng viên|gia sư|đào tạo|giáo dục|trợ giảng|mầm non|sư phạm|giáo án)\b",
        re.I,
    ),
    "ENGINEERING": re.compile(
        r"\b(mechanical|electrical|civil engineer|autocad|solidworks|cad|plc|embedded|"
        r"manufacturing|maintenance|aviation|aircraft|automotive|iot|hardware|"
        r"kỹ sư cơ khí|kỹ sư điện|tự động hóa|điện tử|cơ điện tử|bảo trì|sản xuất)\b",
        re.I,
    ),
    "DESIGN_MEDIA": re.compile(
        r"\b(graphic design|ui/ux|ux/ui|figma|photoshop|illustrator|indesign|adobe|"
        r"digital media|social media|content creator|copywriting|public relations|branding|"
        r"thiết kế đồ họa|truyền thông|sáng tạo nội dung|dựng phim|video editor)\b",
        re.I,
    ),
    "HR_ADMIN": re.compile(
        r"\b(human resources|recruitment|recruiting|talent acquisition|onboarding|payroll|"
        r"hris|administrative|office management|bpo|call center|customer support|"
        r"nhân sự|tuyển dụng|hành chính|văn phòng|chấm công|tổng đài|chăm sóc khách hàng)\b",
        re.I,
    ),
}


@dataclass
class DomainPrediction:
    domain: str
    confidence: float
    probabilities: Dict[str, float]
    method: str


class DomainClassifier:
    """Bộ phân loại nhóm ngành kết hợp TF-IDF + LogisticRegression và fallback song ngữ."""

    def __init__(self, model_path: Optional[Path] = None):
        self.model_path = Path(model_path) if model_path else DEFAULT_MODEL_PATH
        self.pipeline: Optional[Pipeline] = None
        if self.model_path.exists():
            self.pipeline = joblib.load(self.model_path)

    def _predict_bilingual_keywords(self, text: str) -> DomainPrediction:
        scores: Dict[str, int] = {}
        for dom, pat in BILINGUAL_DOMAIN_KEYWORDS.items():
            scores[dom] = len({m.group(0).lower() for m in pat.finditer(text)})

        total_hits = sum(scores.values())
        if total_hits == 0:
            probs = {k: 0.0 for k in BILINGUAL_DOMAIN_KEYWORDS}
            probs["OTHER"] = 1.0
            return DomainPrediction(domain="OTHER", confidence=1.0, probabilities=probs, method="bilingual_keyword")

        best_dom, best_cnt = max(scores.items(), key=lambda x: x[1])
        if best_cnt < 2:
            probs = {k: round(v / max(total_hits, 1) * 0.5, 4) for k, v in scores.items()}
            probs["OTHER"] = round(1.0 - sum(probs.values()), 4)
            return DomainPrediction(domain="OTHER", confidence=probs["OTHER"], probabilities=probs, method="bilingual_keyword")

        probs = {k: round(v / total_hits, 4) for k, v in scores.items()}
        probs["OTHER"] = 0.0
        return DomainPrediction(
            domain=best_dom,
            confidence=round(best_cnt / total_hits, 4),
            probabilities=probs,
            method="bilingual_keyword",
        )

    def predict(self, text: str) -> DomainPrediction:
        clean_text = (text or "").strip()
        if not clean_text:
            return DomainPrediction(domain="OTHER", confidence=1.0, probabilities={"OTHER": 1.0}, method="empty")

        # Dùng nhánh từ khóa song ngữ khi văn bản chủ yếu là tiếng Việt hoặc chưa có model
        is_vietnamese = len(VN_DIACRITICS_RE.findall(clean_text)) >= 8
        if self.pipeline is None or is_vietnamese:
            return self._predict_bilingual_keywords(clean_text)

        proba = self.pipeline.predict_proba([clean_text])[0]
        classes = list(self.pipeline.classes_)
        prob_map = {str(cls): round(float(p), 4) for cls, p in zip(classes, proba)}
        best_idx = int(proba.argmax())
        best_dom = str(classes[best_idx])
        best_conf = round(float(proba[best_idx]), 4)

        return DomainPrediction(
            domain=best_dom,
            confidence=best_conf,
            probabilities=prob_map,
            method="tfidf_logreg",
        )


def train_and_evaluate(
    csv_path: Path = Path("dataset/domain_resumes/resumes_clean.csv"),
    model_out: Path = DEFAULT_MODEL_PATH,
    metrics_out: Path = DEFAULT_METRICS_PATH,
) -> Dict:
    """Huấn luyện mô hình trên text_no_title và xuất các chỉ số đánh giá."""
    import pandas as pd

    df = pd.read_csv(csv_path, usecols=["domain_group", "text_no_title"])
    df = df.dropna(subset=["domain_group", "text_no_title"]).copy()
    X = df["text_no_title"].astype(str)
    y = df["domain_group"].astype(str)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    pipeline = Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    max_features=15000,
                    min_df=2,
                    sublinear_tf=True,
                    stop_words="english",
                ),
            ),
            (
                "clf",
                LogisticRegression(
                    class_weight="balanced",
                    C=2.0,
                    max_iter=1000,
                    random_state=42,
                ),
            ),
        ]
    )

    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test)

    acc = float(accuracy_score(y_test, y_pred))
    macro_f1 = float(f1_score(y_test, y_pred, average="macro"))
    weighted_f1 = float(f1_score(y_test, y_pred, average="weighted"))
    report = classification_report(y_test, y_pred, output_dict=True)
    labels = sorted(y.unique().tolist())
    cm = confusion_matrix(y_test, y_pred, labels=labels).tolist()

    # 5-fold CV để kiểm chứng độ ổn định
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_acc = cross_val_score(pipeline, X, y, cv=skf, scoring="accuracy")
    cv_f1 = cross_val_score(pipeline, X, y, cv=skf, scoring="macro" if False else "f1_macro")

    # Huấn luyện lại trên toàn bộ tập sạch trước khi lưu model sản phẩm
    pipeline.fit(X, y)
    model_out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, model_out, compress=3)

    metrics = {
        "dataset_rows": int(len(df)),
        "train_rows": int(len(X_train)),
        "test_rows": int(len(X_test)),
        "labels": labels,
        "holdout_accuracy": round(acc, 4),
        "holdout_macro_f1": round(macro_f1, 4),
        "holdout_weighted_f1": round(weighted_f1, 4),
        "cv5_accuracy_mean": round(float(cv_acc.mean()), 4),
        "cv5_accuracy_std": round(float(cv_acc.std()), 4),
        "cv5_macro_f1_mean": round(float(cv_f1.mean()), 4),
        "cv5_macro_f1_std": round(float(cv_f1.std()), 4),
        "per_class": {
            lbl: {
                "precision": round(report[lbl]["precision"], 4),
                "recall": round(report[lbl]["recall"], 4),
                "f1": round(report[lbl]["f1-score"], 4),
                "support": int(report[lbl]["support"]),
            }
            for lbl in labels
        },
        "confusion_matrix": cm,
        "model_size_kb": round(model_out.stat().st_size / 1024, 1),
    }

    metrics_out.parent.mkdir(parents=True, exist_ok=True)
    metrics_out.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    res = train_and_evaluate()
    print(json.dumps(res, indent=2, ensure_ascii=False))
