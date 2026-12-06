"""Tầng truy vấn tri thức Chuyển đổi Nghề nghiệp (Career Transitions -> IT-lite) dựa trên JobHop / ESCO."""

from collections import Counter
import csv
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.skills_extractor import extract_skills


DEFAULT_TRANSITIONS_DIR = Path("dataset/career_transitions")

SUPPORTED_SOURCE_DOMAINS = (
    "ECONOMICS",
    "EDUCATION",
    "HEALTHCARE",
    "ENGINEERING",
    "DESIGN_MEDIA",
    "HR_ADMIN",
    "OTHER",
)

_DOMAIN_ALIASES: Dict[str, str] = {
    "economics": "ECONOMICS",
    "finance": "ECONOMICS",
    "accounting": "ECONOMICS",
    "accountant": "ECONOMICS",
    "banking": "ECONOMICS",
    "sales": "ECONOMICS",
    "business": "ECONOMICS",
    "business-development": "ECONOMICS",
    "consultant": "ECONOMICS",
    "marketing": "ECONOMICS",
    "education": "EDUCATION",
    "teacher": "EDUCATION",
    "teaching": "EDUCATION",
    "healthcare": "HEALTHCARE",
    "medical": "HEALTHCARE",
    "nursing": "HEALTHCARE",
    "fitness": "HEALTHCARE",
    "engineering": "ENGINEERING",
    "aviation": "ENGINEERING",
    "automobile": "ENGINEERING",
    "design_media": "DESIGN_MEDIA",
    "design": "DESIGN_MEDIA",
    "designer": "DESIGN_MEDIA",
    "digital-media": "DESIGN_MEDIA",
    "public-relations": "DESIGN_MEDIA",
    "media": "DESIGN_MEDIA",
    "hr_admin": "HR_ADMIN",
    "hr": "HR_ADMIN",
    "admin": "HR_ADMIN",
    "bpo": "HR_ADMIN",
    "other": "OTHER",
    "transferable": "OTHER",
    # Người đã có nền tảng IT/Backend muốn rẽ hướng sang IT-lite dùng tập đối chiếu tổng quát
    "it": "OTHER",
    "backend": "OTHER",
    "information-technology": "OTHER",
    "tech": "OTHER",
}


def normalize_transition_domain(domain: str) -> str:
    """Chuẩn hóa tên nhóm ngành nguồn về 1 trong 7 nhóm chuẩn trong dataset Career Transitions."""
    key = (domain or "OTHER").strip().lower().replace(" ", "_")
    if key.upper() in SUPPORTED_SOURCE_DOMAINS:
        return key.upper()
    return _DOMAIN_ALIASES.get(key, "OTHER")


IT_LITE_ROLE_CATALOG: Dict[str, Dict[str, Any]] = {
    "ICT business analyst": {
        "track": "Business Analyst",
        "vi_name": "Business Analyst (Phân tích Nghiệp vụ CNTT)",
        "bridging_skills": ["BPMN / UML", "SQL cơ bản", "Viết tài liệu SRS / User Story", "Figma / Wireframe", "Jira & Agile/Scrum"],
        "affinity_keywords": [
            "business analysis", "requirements", "process", "workflow", "stakeholder",
            "erp", "sap", "crm", "audit", "compliance", "business development",
            "middle office", "project manager", "báo cáo", "quy trình", "nghiệp vụ",
            "phân tích tài chính", "kế toán", "hợp đồng", "tư vấn",
        ],
    },
    "software analyst": {
        "track": "Business Analyst",
        "vi_name": "Software / System Business Analyst",
        "bridging_skills": ["Phân tích yêu cầu phần mềm", "Use Case & Sequence Diagram", "SQL truy vấn", "API Contract cơ bản", "UAT Coordination"],
        "affinity_keywords": [
            "requirements", "documentation", "training", "curriculum", "software",
            "lms", "e-learning", "specification", "tài liệu", "giảng dạy", "đào tạo",
            "phân tích", "quy trình", "system",
        ],
    },
    "ICT system analyst": {
        "track": "Business Analyst",
        "vi_name": "ICT System Analyst (Phân tích Hệ thống)",
        "bridging_skills": ["System Architecture cơ bản", "Data Flow Diagram", "SQL", "Process Mapping", "Stakeholder Interview"],
        "affinity_keywords": [
            "system", "erp", "sap", "process improvement", "workflow", "audit",
            "accounting", "supply chain", "logistics", "hệ thống", "quy trình",
        ],
    },
    "ICT consultant": {
        "track": "Business Analyst / IT Consultant",
        "vi_name": "IT Functional Consultant (Tư vấn Giải pháp CNTT)",
        "bridging_skills": ["ERP / CRM Functional", "Business Process Modeling", "Requirement Elicitation", "Client Presentation", "SQL cơ bản"],
        "affinity_keywords": [
            "consultant", "client", "advising", "b2b", "erp", "sap", "crm",
            "presentation", "negotiation", "tư vấn", "khách hàng", "đối tác",
        ],
    },
    "ICT system integration consultant": {
        "track": "Business Analyst / IT Consultant",
        "vi_name": "Tư vấn Tích hợp Hệ thống (Integration Consultant)",
        "bridging_skills": ["API & Webhook cơ bản", "Data Mapping", "ERP Integration", "Technical Documentation", "Troubleshooting"],
        "affinity_keywords": [
            "integration", "hardware", "telecommunications", "configuration",
            "system", "erp", "tích hợp", "hệ thống", "kỹ thuật",
        ],
    },
    "ICT business analysis manager": {
        "track": "Business Analyst",
        "vi_name": "Trưởng nhóm Phân tích Nghiệp vụ (BA Lead)",
        "bridging_skills": ["BA Governance", "Product Discovery", "KPI & ROI Modeling", "Stakeholder Alignment", "Agile Delivery"],
        "affinity_keywords": ["management", "lead", "strategy", "kpi", "roi", "quản lý", "chiến lược"],
    },
    "ICT research consultant": {
        "track": "Business Analyst / IT Consultant",
        "vi_name": "IT Research & Product Analyst",
        "bridging_skills": ["Market & User Research", "Data Synthesis", "Technical Writing", "Requirement Framing", "Benchmarking"],
        "affinity_keywords": ["research", "analysis", "report", "academic", "nghiên cứu", "phân tích"],
    },
    "ICT documentation manager": {
        "track": "IT Documentation / BA",
        "vi_name": "Quản lý Tài liệu & Tri thức CNTT",
        "bridging_skills": ["Technical Writing", "Confluence / Notion", "SOP & Knowledge Base", "Information Architecture", "Markdown"],
        "affinity_keywords": ["documentation", "policy", "syllabus", "curriculum", "editorial", "tài liệu", "giáo án", "biên tập"],
    },
    "ICT information and knowledge manager": {
        "track": "IT Documentation / BA",
        "vi_name": "Quản trị Tri thức & Dữ liệu Doanh nghiệp",
        "bridging_skills": ["Knowledge Base Design", "Taxonomy & Metadata", "SQL / Reporting", "Process Governance", "Confluence"],
        "affinity_keywords": ["knowledge", "information", "documentation", "research", "library", "tài liệu", "lưu trữ"],
    },
    "data analyst": {
        "track": "Data Analyst",
        "vi_name": "Data Analyst (Phân tích Dữ liệu)",
        "bridging_skills": ["SQL (JOIN, Window Functions)", "Power BI / Tableau", "Excel nâng cao / Pivot / Power Query", "Python Pandas cơ bản", "Data Storytelling"],
        "affinity_keywords": [
            "excel", "data analysis", "reporting", "forecasting", "budget", "financial analysis",
            "kpi", "metrics", "statistics", "power bi", "tableau", "sql", "research",
            "reconciliation", "phân tích tài chính", "báo cáo", "thống kê", "dữ liệu", "kế toán",
        ],
    },
    "data quality specialist": {
        "track": "Data Analyst",
        "vi_name": "Chuyên viên Kiểm soát Chất lượng Dữ liệu (Data QA)",
        "bridging_skills": ["SQL Data Profiling", "Data Validation Rules", "Excel / Python Cleaning", "Metadata & Governance", "Regex"],
        "affinity_keywords": [
            "audit", "reconciliation", "accuracy", "compliance", "quality", "data entry",
            "charting", "emr", "đối chiếu", "kiểm toán", "chính xác", "dữ liệu",
        ],
    },
    "database integrator": {
        "track": "Data Operations / SQL",
        "vi_name": "Chuyên viên Tích hợp & Vận hành Dữ liệu (Data Ops / SQL)",
        "bridging_skills": ["SQL & ETL cơ bản", "Data Mapping & Cleansing", "Excel / CSV Automation", "Database Schema", "Power Query"],
        "affinity_keywords": [
            "database", "excel", "inventory", "supply chain", "hris", "payroll",
            "data entry", "records", "erp", "nhập liệu", "cơ sở dữ liệu", "chấm công",
        ],
    },
    "data warehouse designer": {
        "track": "Data Analyst",
        "vi_name": "Thiết kế Mô hình Dữ liệu Báo cáo (BI / Data Modeler)",
        "bridging_skills": ["Star / Snowflake Schema", "SQL nâng cao", "ETL Pipeline", "Power BI Data Model", "Data Governance"],
        "affinity_keywords": ["reporting", "database", "financial", "analytics", "warehouse", "báo cáo", "dữ liệu"],
    },
    "database designer": {
        "track": "Data Operations / SQL",
        "vi_name": "Thiết kế Cơ sở Dữ liệu Nghiệp vụ",
        "bridging_skills": ["ERD & Normalization", "SQL DDL/DML", "Data Dictionary", "Query Optimization cơ bản", "Privacy Compliance"],
        "affinity_keywords": ["records", "emr", "ehr", "database", "laboratory", "hồ sơ", "bệnh án", "dữ liệu"],
    },
    "ICT test analyst": {
        "track": "QA / QC Tester",
        "vi_name": "QA / QC Test Analyst (Kiểm thử Phần mềm)",
        "bridging_skills": ["Viết Test Plan & Test Case", "Kiểm thử API (Postman)", "SQL kiểm tra dữ liệu", "Jira / Bug Lifecycle", "Regression & UAT"],
        "affinity_keywords": [
            "quality", "compliance", "hipaa", "audit", "testing", "verification",
            "accuracy", "grading", "assessment", "sop", "customer", "reconciliation",
            "kiểm tra", "chất lượng", "tuân thủ", "đối chiếu", "quy trình", "chấm điểm",
        ],
    },
    "software tester": {
        "track": "QA / QC Tester",
        "vi_name": "Manual & API QA/QC Tester",
        "bridging_skills": ["Test Case Design (Equivalence / Boundary)", "Postman API Testing", "Jira Bug Reporting", "SQL Query", "Chrome DevTools"],
        "affinity_keywords": [
            "quality", "test", "inspection", "accuracy", "sop", "compliance",
            "kiểm thử", "kiểm tra", "chất lượng", "chi tiết",
        ],
    },
    "ICT system tester": {
        "track": "QA / QC Tester",
        "vi_name": "System & UAT Tester",
        "bridging_skills": ["End-to-End Test Scenarios", "UAT Execution", "SQL Verification", "Log Inspection", "Defect Tracking"],
        "affinity_keywords": ["system", "testing", "troubleshooting", "validation", "hệ thống", "kiểm tra"],
    },
    "ICT quality assurance manager": {
        "track": "QA / QC Tester",
        "vi_name": "Quản lý Đảm bảo Chất lượng (QA Lead)",
        "bridging_skills": ["QA Strategy & Process", "Quality Metrics & Defect Triage", "Release Readiness", "Team Mentoring", "CI Test Gate"],
        "affinity_keywords": ["quality assurance", "quality control", "supervising", "leadership", "compliance", "quản lý chất lượng"],
    },
    "digital games tester": {
        "track": "QA / QC Tester",
        "vi_name": "Game / Interactive App QA Tester",
        "bridging_skills": ["Exploratory Testing", "Reproduction Steps", "UI/UX Consistency Check", "Issue Tracking", "Device Compatibility"],
        "affinity_keywords": ["design", "media", "animation", "creative", "game", "thiết kế", "đồ họa"],
    },
    "ICT project manager": {
        "track": "IT Project / Product Management",
        "vi_name": "IT Project Manager / Project Coordinator (PM)",
        "bridging_skills": ["Agile / Scrum & Kanban", "Jira / Confluence", "Risk & Timeline Management", "Stakeholder Communication", "Budget & Scope Control"],
        "affinity_keywords": [
            "project management", "coordination", "budget", "scheduling", "leadership",
            "cross-functional", "milestone", "quản lý dự án", "điều phối", "lập kế hoạch", "ngân sách",
        ],
    },
    "ICT product manager": {
        "track": "IT Project / Product Management",
        "vi_name": "Product Owner / Associate Product Manager (PO/APM)",
        "bridging_skills": ["Product Roadmap & Prioritization", "User Research & JTBD", "Product Analytics (Funnel/Retention)", "PRD & User Story", "A/B Testing"],
        "affinity_keywords": [
            "product", "marketing", "customer", "roi", "kpi", "business development",
            "strategy", "ux", "sản phẩm", "khách hàng", "tăng trưởng", "chiến lược",
        ],
    },
    "ICT operations manager": {
        "track": "IT Operations Management",
        "vi_name": "IT Operations & Service Delivery Manager",
        "bridging_skills": ["ITIL Service Management", "SLA & Incident Governance", "Vendor & Contract Management", "Process Automation", "Capacity Planning"],
        "affinity_keywords": [
            "operations", "management", "logistics", "supply chain", "vendor",
            "contracts", "sla", "vận hành", "quản lý", "quy trình", "hợp đồng",
        ],
    },
    "ICT change and configuration manager": {
        "track": "IT Operations Management",
        "vi_name": "Change & Release Coordinator (ITSM)",
        "bridging_skills": ["ITIL Change Control", "Release Checklist", "Configuration Management (CMDB)", "Impact Assessment", "Audit Trail"],
        "affinity_keywords": ["compliance", "change", "configuration", "audit", "sop", "quy trình", "kiểm soát"],
    },
    "ICT vendor relationship manager": {
        "track": "IT Project / Product Management",
        "vi_name": "IT Vendor & Procurement Coordinator",
        "bridging_skills": ["IT Contract & SLA Review", "Vendor Evaluation", "Budget Tracking", "Stakeholder Negotiation", "Procurement Systems"],
        "affinity_keywords": ["vendor", "procurement", "contracts", "negotiation", "budget", "mua hàng", "hợp đồng", "đàm phán"],
    },
    "ICT help desk agent": {
        "track": "IT Support / Helpdesk",
        "vi_name": "IT Support / Application Helpdesk Specialist",
        "bridging_skills": ["Ticketing (Jira Service Management / Zendesk)", "Troubleshooting & Root Cause", "SQL / Log tra cứu cơ bản", "ITIL Incident Handling", "Hướng dẫn người dùng"],
        "affinity_keywords": [
            "customer service", "customer support", "call center", "troubleshooting",
            "client", "communication", "ticketing", "training", "chăm sóc khách hàng",
            "tư vấn", "hỗ trợ", "tổng đài", "giải quyết vấn đề",
        ],
    },
    "ICT help desk manager": {
        "track": "IT Support / Helpdesk",
        "vi_name": "Customer Technical Support Lead / Helpdesk Manager",
        "bridging_skills": ["SLA & Escalation Management", "Support KPI Analytics", "Knowledge Base & Macro", "Team Coaching", "CRM / Ticketing Admin"],
        "affinity_keywords": [
            "customer support", "leadership", "supervising", "team lead", "kpi",
            "training", "quản lý", "chăm sóc khách hàng", "đào tạo",
        ],
    },
    "system configurator": {
        "track": "IT Operations & Config",
        "vi_name": "Application / ERP System Configurator (Triển khai Phần mềm)",
        "bridging_skills": ["System Configuration & Setup", "User Training & Onboarding", "Data Import / CSV", "Troubleshooting", "UAT Support"],
        "affinity_keywords": [
            "configuration", "installation", "maintenance", "hardware", "erp", "sap",
            "crm", "onboarding", "cấu hình", "triển khai", "bảo trì",
        ],
    },
    "ICT application configurator": {
        "track": "IT Operations & Config",
        "vi_name": "Implementation & Application Specialist",
        "bridging_skills": ["SaaS / ERP Configuration", "Client Onboarding", "Workflow Customization", "SQL cơ bản", "Bug Reproduction"],
        "affinity_keywords": ["implementation", "erp", "crm", "saas", "onboarding", "training", "triển khai", "hướng dẫn"],
    },
    "data centre operator": {
        "track": "IT Operations & Config",
        "vi_name": "IT Operations / Monitoring Operator",
        "bridging_skills": ["Monitoring Dashboards", "Incident Escalation", "SOP Runbook Execution", "Linux / Windows Server cơ bản", "Shift Handover Reporting"],
        "affinity_keywords": ["monitoring", "maintenance", "operations", "schedule", "troubleshooting", "vận hành", "giám sát", "bảo trì"],
    },
    "web content manager": {
        "track": "Web Content / Digital Ops",
        "vi_name": "Web Content & CMS Operations Specialist",
        "bridging_skills": ["CMS (WordPress / Webflow / Strapi)", "HTML/CSS cơ bản", "SEO On-page & Analytics", "Content Governance", "Digital Asset Management"],
        "affinity_keywords": [
            "content", "marketing", "social media", "copywriting", "branding",
            "seo", "digital media", "editorial", "nội dung", "truyền thông", "tiếp thị", "biên tập",
        ],
    },
    "webmaster": {
        "track": "Web Content / Digital Ops",
        "vi_name": "Website Operations / No-Code Web Specialist",
        "bridging_skills": ["CMS & Landing Page Builder", "HTML/CSS cơ bản", "Google Analytics / Tag Manager", "Web Performance & Security Check", "Asset Optimization"],
        "affinity_keywords": [
            "web", "graphic design", "photoshop", "digital media", "marketing",
            "content", "thiết kế", "website", "truyền thông",
        ],
    },
    "user interface designer": {
        "track": "UI/UX Design",
        "vi_name": "UI/UX Product Designer",
        "bridging_skills": ["Figma Design System", "Wireframing & Prototyping", "Usability Testing", "User Flow & Information Architecture", "Developer Handoff"],
        "affinity_keywords": [
            "figma", "ui/ux", "ux/ui", "graphic design", "photoshop", "illustrator",
            "adobe", "branding", "thiết kế đồ họa", "giao diện", "người dùng",
        ],
    },
    "search engine optimisation expert": {
        "track": "Web Content / SEO",
        "vi_name": "Technical SEO & Growth Analytics Specialist",
        "bridging_skills": ["Technical SEO Audit", "Google Analytics 4 & Search Console", "HTML/Schema Markup", "Keyword & Funnel Analysis", "A/B Testing"],
        "affinity_keywords": ["seo", "marketing", "digital", "content", "analytics", "traffic", "tiếp thị", "nội dung"],
    },
}


TARGET_ROLE_ALIASES: Dict[str, List[str]] = {
    "ba": ["ICT business analyst", "software analyst", "ICT system analyst"],
    "business analyst": ["ICT business analyst", "software analyst", "ICT system analyst", "ICT business analysis manager"],
    "it ba": ["ICT business analyst", "software analyst", "ICT system analyst"],
    "da": ["data analyst", "data quality specialist", "data warehouse designer"],
    "data analyst": ["data analyst", "data quality specialist", "data warehouse designer", "database integrator"],
    "data": ["data analyst", "database integrator", "data quality specialist", "database designer"],
    "qa": ["ICT test analyst", "software tester", "ICT system tester", "ICT quality assurance manager"],
    "qc": ["ICT test analyst", "software tester", "ICT system tester"],
    "tester": ["ICT test analyst", "software tester", "ICT system tester", "digital games tester"],
    "qa/qc": ["ICT test analyst", "software tester", "ICT system tester"],
    "qa/qc tester": ["ICT test analyst", "software tester", "ICT system tester"],
    "pm": ["ICT project manager", "ICT product manager", "ICT operations manager"],
    "project manager": ["ICT project manager", "ICT operations manager"],
    "product manager": ["ICT product manager", "ICT project manager"],
    "po": ["ICT product manager", "ICT business analyst"],
    "it support": ["ICT help desk agent", "ICT help desk manager", "system configurator"],
    "helpdesk": ["ICT help desk agent", "ICT help desk manager"],
    "help desk": ["ICT help desk agent", "ICT help desk manager"],
    "ui/ux": ["user interface designer", "web content manager"],
    "ui designer": ["user interface designer"],
    "ux": ["user interface designer"],
    "web content": ["web content manager", "webmaster", "search engine optimisation expert"],
    "seo": ["search engine optimisation expert", "web content manager"],
    "it ops": ["ICT operations manager", "data centre operator", "system configurator"],
}


VI_TO_EN_OCCUPATION_HINTS: Dict[str, List[str]] = {
    "kế toán": ["accounting", "accountant"],
    "kiểm toán": ["audit"],
    "ngân hàng": ["bank", "credit"],
    "tín dụng": ["credit", "bank"],
    "bán hàng": ["sales", "shop"],
    "kinh doanh": ["sales", "business"],
    "tài chính": ["financial", "middle office"],
    "giáo viên": ["teacher", "trainer"],
    "giảng viên": ["university", "teacher", "trainer"],
    "gia sư": ["teacher", "trainer"],
    "điều dưỡng": ["nurse"],
    "y tá": ["nurse"],
    "dược": ["pharmacy", "pharmaceutical"],
    "bác sĩ": ["medical", "nurse"],
    "y tế": ["medical", "nurse", "radiographer"],
    "bệnh viện": ["medical", "nurse"],
    "nhân sự": ["human resources", "administrative"],
    "tuyển dụng": ["human resources", "administrative"],
    "hành chính": ["administrative", "office clerk", "secretary"],
    "thư ký": ["secretary", "administrative"],
    "chăm sóc khách hàng": ["customer service", "call centre", "contact centre"],
    "tổng đài": ["call centre", "switchboard", "contact centre"],
    "thiết kế": ["graphic designer", "digital media designer"],
    "đồ họa": ["graphic designer", "digital media designer"],
    "dịch thuật": ["translator", "interpreter"],
    "biên tập": ["copy editor", "journalist", "editorial"],
    "nội dung": ["copy editor", "blogger", "journalist"],
    "kho": ["warehouse"],
    "chuỗi cung ứng": ["supply chain", "logistics"],
    "kỹ sư": ["engineer", "technician"],
    "bảo trì": ["repair technician", "maintainer"],
}


# Dữ liệu tóm tắt trích trực tiếp từ dataset/career_transitions để làm fallback khi CI không có thư mục dataset/
BUILTIN_TRANSITION_SUMMARY: Dict[str, Dict[str, Any]] = {
    "ECONOMICS": {
        "total_transition_events": 2499,
        "pairs_count": 428,
        "top_source_occupations": [
            {"esco_code": "5223.4", "esco_label": "sales assistant", "count": 289},
            {"esco_code": "5223.6", "esco_label": "shop assistant", "count": 240},
            {"esco_code": "1219.6", "esco_label": "project manager", "count": 128},
            {"esco_code": "5244.1", "esco_label": "call centre agent", "count": 126},
            {"esco_code": "2421.1", "esco_label": "business analyst", "count": 123},
        ],
        "top_it_lite_targets": [
            {
                "esco_code": "3512.1",
                "esco_label": "ICT help desk agent",
                "count": 573,
                "share_pct": 22.93,
                "esco_description": "ICT help desk agents provide technical assistance to computer users, answer questions or solve computer problems for clients via telephone or electronically.",
                "sample_pairs": [
                    {"from_esco_code": "5223.4", "from_label": "sales assistant", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 77, "share_in_source_domain_pct": 3.081},
                    {"from_esco_code": "5223.6", "from_label": "shop assistant", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 71, "share_in_source_domain_pct": 2.841},
                ],
            },
            {
                "esco_code": "1330.7",
                "esco_label": "ICT project manager",
                "count": 135,
                "share_pct": 5.4,
                "esco_description": "ICT project managers schedule, control and direct the resources, people, funding and facilities to achieve the objectives of ICT projects.",
                "sample_pairs": [
                    {"from_esco_code": "1219.6", "from_label": "project manager", "to_esco_code": "1330.7", "to_label": "ICT project manager", "transition_count": 35, "share_in_source_domain_pct": 1.401},
                ],
            },
            {
                "esco_code": "1330.5",
                "esco_label": "ICT operations manager",
                "count": 122,
                "share_pct": 4.88,
                "esco_description": "ICT operations managers coordinate ICT services and infrastructure, plan and monitor business or computer processes, and oversee day-to-day ICT operations.",
                "sample_pairs": [
                    {"from_esco_code": "2421.1", "from_label": "business analyst", "to_esco_code": "1330.5", "to_label": "ICT operations manager", "transition_count": 75, "share_in_source_domain_pct": 3.001},
                ],
            },
            {
                "esco_code": "2513.4",
                "esco_label": "web content manager",
                "count": 109,
                "share_pct": 4.36,
                "esco_description": "Web content managers curate or create content for a web platform according to strategic goals, monitor standards compliance, and ensure web optimisation.",
                "sample_pairs": [
                    {"from_esco_code": "2431.10.4", "from_label": "online marketer", "to_esco_code": "2513.4", "to_label": "web content manager", "transition_count": 23, "share_in_source_domain_pct": 0.92},
                ],
            },
            {
                "esco_code": "2519.6",
                "esco_label": "ICT test analyst",
                "count": 104,
                "share_pct": 4.16,
                "esco_description": "ICT test analysts work in testing environments, assessing products, checking for quality and accuracy, or creating test scripts.",
                "sample_pairs": [
                    {"from_esco_code": "5223.4", "from_label": "sales assistant", "to_esco_code": "2519.6", "to_label": "ICT test analyst", "transition_count": 40, "share_in_source_domain_pct": 1.601},
                ],
            },
            {
                "esco_code": "2511.3",
                "esco_label": "data analyst",
                "count": 102,
                "share_pct": 4.08,
                "esco_description": "Data analysts import, inspect, clean, transform, validate, model, or interpret collections of data with regard to business goals and prepare visualisations.",
                "sample_pairs": [
                    {"from_esco_code": "2431.10.3", "from_label": "marketing assistant", "to_esco_code": "2511.3", "to_label": "data analyst", "transition_count": 14, "share_in_source_domain_pct": 0.56},
                    {"from_esco_code": "2413.2", "from_label": "middle office analyst", "to_esco_code": "2511.3", "to_label": "data analyst", "transition_count": 8, "share_in_source_domain_pct": 0.32},
                ],
            },
            {
                "esco_code": "2511.9",
                "esco_label": "ICT business analyst",
                "count": 59,
                "share_pct": 2.36,
                "esco_description": "ICT business analysts analyse and design organisation processes and systems, capture and document requirements, and support implementation.",
                "sample_pairs": [
                    {"from_esco_code": "1219.6", "from_label": "project manager", "to_esco_code": "2511.9", "to_label": "ICT business analyst", "transition_count": 9, "share_in_source_domain_pct": 0.36},
                    {"from_esco_code": "2413.2", "from_label": "middle office analyst", "to_esco_code": "2511.9", "to_label": "ICT business analyst", "transition_count": 6, "share_in_source_domain_pct": 0.24},
                ],
            },
        ],
    },
    "EDUCATION": {
        "total_transition_events": 344,
        "pairs_count": 69,
        "top_source_occupations": [
            {"esco_code": "2330.1.9", "esco_label": "ICT teacher secondary school", "count": 105},
            {"esco_code": "2356.1", "esco_label": "ICT trainer", "count": 72},
            {"esco_code": "2330.1", "esco_label": "secondary school teacher", "count": 38},
            {"esco_code": "2330.1.12", "esco_label": "modern languages teacher secondary school", "count": 23},
            {"esco_code": "2310.1.41", "esco_label": "university research assistant", "count": 23},
        ],
        "top_it_lite_targets": [
            {
                "esco_code": "3512.1",
                "esco_label": "ICT help desk agent",
                "count": 76,
                "share_pct": 22.09,
                "esco_description": "ICT help desk agents provide technical assistance to computer users and solve software/hardware issues.",
                "sample_pairs": [
                    {"from_esco_code": "2330.1.9", "from_label": "ICT teacher secondary school", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 22, "share_in_source_domain_pct": 6.395},
                    {"from_esco_code": "2330.1", "from_label": "secondary school teacher", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 12, "share_in_source_domain_pct": 3.488},
                ],
            },
            {
                "esco_code": "1330.5",
                "esco_label": "ICT operations manager",
                "count": 27,
                "share_pct": 7.85,
                "esco_description": "ICT operations managers coordinate ICT services, plan and monitor processes, and oversee day-to-day system operations.",
                "sample_pairs": [
                    {"from_esco_code": "2330.1", "from_label": "secondary school teacher", "to_esco_code": "1330.5", "to_label": "ICT operations manager", "transition_count": 15, "share_in_source_domain_pct": 4.36},
                ],
            },
            {
                "esco_code": "1330.7",
                "esco_label": "ICT project manager",
                "count": 15,
                "share_pct": 4.36,
                "esco_description": "ICT project managers schedule, control and direct resources, timelines, risk analysis and quality management for ICT projects.",
                "sample_pairs": [
                    {"from_esco_code": "2356.1", "from_label": "ICT trainer", "to_esco_code": "1330.7", "to_label": "ICT project manager", "transition_count": 7, "share_in_source_domain_pct": 2.035},
                ],
            },
            {
                "esco_code": "2512.2",
                "esco_label": "software analyst",
                "count": 15,
                "share_pct": 4.36,
                "esco_description": "Software analysts elicit and prioritise user requirements, document software specifications, and act as the interface between users and developers.",
                "sample_pairs": [
                    {"from_esco_code": "2356.1", "from_label": "ICT trainer", "to_esco_code": "2512.2", "to_label": "software analyst", "transition_count": 6, "share_in_source_domain_pct": 1.744},
                ],
            },
            {
                "esco_code": "2513.4",
                "esco_label": "web content manager",
                "count": 15,
                "share_pct": 4.36,
                "esco_description": "Web content managers curate or create web content, monitor quality/compliance standards, and optimise online platforms.",
                "sample_pairs": [
                    {"from_esco_code": "2330.1.12", "from_label": "modern languages teacher secondary school", "to_esco_code": "2513.4", "to_label": "web content manager", "transition_count": 5, "share_in_source_domain_pct": 1.453},
                ],
            },
            {
                "esco_code": "2519.6",
                "esco_label": "ICT test analyst",
                "count": 14,
                "share_pct": 4.07,
                "esco_description": "ICT test analysts assess software products, design test scripts, and verify quality and accuracy.",
                "sample_pairs": [
                    {"from_esco_code": "2310.1.41", "from_label": "university research assistant", "to_esco_code": "2519.6", "to_label": "ICT test analyst", "transition_count": 5, "share_in_source_domain_pct": 1.453},
                ],
            },
            {
                "esco_code": "2511.3",
                "esco_label": "data analyst",
                "count": 12,
                "share_pct": 3.49,
                "esco_description": "Data analysts clean, transform, validate, and interpret data collections and build dashboards for business decisions.",
                "sample_pairs": [
                    {"from_esco_code": "2310.1.41", "from_label": "university research assistant", "to_esco_code": "2511.3", "to_label": "data analyst", "transition_count": 5, "share_in_source_domain_pct": 1.453},
                ],
            },
        ],
    },
    "HEALTHCARE": {
        "total_transition_events": 42,
        "pairs_count": 13,
        "top_source_occupations": [
            {"esco_code": "2221.2", "esco_label": "nurse responsible for general care", "count": 7},
            {"esco_code": "2269.8.1", "esco_label": "diagnostic radiographer", "count": 6},
            {"esco_code": "5321.1.1", "esco_label": "nurse assistant", "count": 5},
            {"esco_code": "2262.1.1", "esco_label": "pharmaceutical quality specialist", "count": 3},
            {"esco_code": "2250.9", "esco_label": "veterinary scientist", "count": 3},
        ],
        "top_it_lite_targets": [
            {
                "esco_code": "3512.1",
                "esco_label": "ICT help desk agent",
                "count": 21,
                "share_pct": 50.0,
                "esco_description": "ICT help desk agents provide technical assistance to computer users and solve software/hardware problems.",
                "sample_pairs": [
                    {"from_esco_code": "5321.1.1", "from_label": "nurse assistant", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 5, "share_in_source_domain_pct": 11.905},
                    {"from_esco_code": "2221.2", "from_label": "nurse responsible for general care", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 4, "share_in_source_domain_pct": 9.524},
                ],
            },
            {
                "esco_code": "2519.6",
                "esco_label": "ICT test analyst",
                "count": 9,
                "share_pct": 21.43,
                "esco_description": "ICT test analysts assess software products, check for quality and accuracy, and design test scenarios and scripts.",
                "sample_pairs": [
                    {"from_esco_code": "2221.2", "from_label": "nurse responsible for general care", "to_esco_code": "2519.6", "to_label": "ICT test analyst", "transition_count": 3, "share_in_source_domain_pct": 7.143},
                    {"from_esco_code": "2262.1.1", "from_label": "pharmaceutical quality specialist", "to_esco_code": "2519.6", "to_label": "ICT test analyst", "transition_count": 3, "share_in_source_domain_pct": 7.143},
                ],
            },
            {
                "esco_code": "2511.3",
                "esco_label": "data analyst",
                "count": 3,
                "share_pct": 7.14,
                "esco_description": "Data analysts import, inspect, clean, validate and interpret data and build dashboards.",
                "sample_pairs": [
                    {"from_esco_code": "2265.1", "from_label": "dietitian", "to_esco_code": "2511.3", "to_label": "data analyst", "transition_count": 3, "share_in_source_domain_pct": 7.143},
                ],
            },
            {
                "esco_code": "2521.2",
                "esco_label": "database designer",
                "count": 3,
                "share_pct": 7.14,
                "esco_description": "Database designers specify logical database structures, information flows and data models.",
                "sample_pairs": [
                    {"from_esco_code": "2250.9", "from_label": "veterinary scientist", "to_esco_code": "2521.2", "to_label": "database designer", "transition_count": 3, "share_in_source_domain_pct": 7.143},
                ],
            },
        ],
    },
    "ENGINEERING": {
        "total_transition_events": 1059,
        "pairs_count": 162,
        "top_source_occupations": [
            {"esco_code": "7422.2", "esco_label": "computer hardware repair technician", "count": 338},
            {"esco_code": "7422.7", "esco_label": "telecommunications technician", "count": 108},
            {"esco_code": "7421.5", "esco_label": "office equipment repair technician", "count": 91},
            {"esco_code": "3119.4", "esco_label": "commissioning technician", "count": 54},
            {"esco_code": "2153.1", "esco_label": "telecommunications engineer", "count": 47},
        ],
        "top_it_lite_targets": [
            {
                "esco_code": "3512.1",
                "esco_label": "ICT help desk agent",
                "count": 222,
                "share_pct": 20.96,
                "esco_description": "ICT help desk agents provide technical assistance to computer users and solve software/hardware problems.",
                "sample_pairs": [
                    {"from_esco_code": "7422.2", "from_label": "computer hardware repair technician", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 75, "share_in_source_domain_pct": 7.082},
                ],
            },
            {
                "esco_code": "2522.1.2",
                "esco_label": "system configurator",
                "count": 45,
                "share_pct": 4.25,
                "esco_description": "System configurators tailor computer systems and software to organisational and user requirements.",
                "sample_pairs": [
                    {"from_esco_code": "7422.2", "from_label": "computer hardware repair technician", "to_esco_code": "2522.1.2", "to_label": "system configurator", "transition_count": 21, "share_in_source_domain_pct": 1.983},
                ],
            },
            {
                "esco_code": "3511.1",
                "esco_label": "data centre operator",
                "count": 31,
                "share_pct": 2.93,
                "esco_description": "Data centre operators maintain computer operations, solve problems, and evaluate system availability and performance.",
                "sample_pairs": [
                    {"from_esco_code": "7422.2", "from_label": "computer hardware repair technician", "to_esco_code": "3511.1", "to_label": "data centre operator", "transition_count": 11, "share_in_source_domain_pct": 1.039},
                ],
            },
            {
                "esco_code": "2519.6",
                "esco_label": "ICT test analyst",
                "count": 23,
                "share_pct": 2.17,
                "esco_description": "ICT test analysts assess products, check for quality and accuracy, and design test scripts.",
                "sample_pairs": [
                    {"from_esco_code": "2149.16", "from_label": "test engineer", "to_esco_code": "2519.6", "to_label": "ICT test analyst", "transition_count": 6, "share_in_source_domain_pct": 0.567},
                ],
            },
            {
                "esco_code": "2511.16",
                "esco_label": "ICT system integration consultant",
                "count": 15,
                "share_pct": 1.42,
                "esco_description": "ICT system integration consultants advise on bringing different systems together to interoperate within an organisation.",
                "sample_pairs": [
                    {"from_esco_code": "7422.2", "from_label": "computer hardware repair technician", "to_esco_code": "2511.16", "to_label": "ICT system integration consultant", "transition_count": 6, "share_in_source_domain_pct": 0.567},
                ],
            },
        ],
    },
    "DESIGN_MEDIA": {
        "total_transition_events": 376,
        "pairs_count": 53,
        "top_source_occupations": [
            {"esco_code": "2166.9", "esco_label": "graphic designer", "count": 155},
            {"esco_code": "2166.7", "esco_label": "digital media designer", "count": 73},
            {"esco_code": "2166.4", "esco_label": "desktop publisher", "count": 43},
            {"esco_code": "2643.6", "esco_label": "translator", "count": 14},
            {"esco_code": "2642.1.5", "esco_label": "copy editor", "count": 14},
        ],
        "top_it_lite_targets": [
            {
                "esco_code": "2513.4",
                "esco_label": "web content manager",
                "count": 75,
                "share_pct": 19.95,
                "esco_description": "Web content managers curate or create web platform content, monitor compliance with standards, and ensure web optimisation.",
                "sample_pairs": [
                    {"from_esco_code": "2642.1.5", "from_label": "copy editor", "to_esco_code": "2513.4", "to_label": "web content manager", "transition_count": 14, "share_in_source_domain_pct": 3.723},
                    {"from_esco_code": "2166.7", "from_label": "digital media designer", "to_esco_code": "2513.4", "to_label": "web content manager", "transition_count": 12, "share_in_source_domain_pct": 3.191},
                ],
            },
            {
                "esco_code": "3514.1",
                "esco_label": "webmaster",
                "count": 46,
                "share_pct": 12.23,
                "esco_description": "Webmasters deploy, maintain, monitor and support web platforms, coordinating content, quality, style and updates.",
                "sample_pairs": [
                    {"from_esco_code": "2166.9", "from_label": "graphic designer", "to_esco_code": "3514.1", "to_label": "webmaster", "transition_count": 21, "share_in_source_domain_pct": 5.585},
                ],
            },
            {
                "esco_code": "3512.1",
                "esco_label": "ICT help desk agent",
                "count": 40,
                "share_pct": 10.64,
                "esco_description": "ICT help desk agents provide technical assistance to computer users and solve software/hardware problems.",
                "sample_pairs": [
                    {"from_esco_code": "2166.9", "from_label": "graphic designer", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 7, "share_in_source_domain_pct": 1.862},
                ],
            },
            {
                "esco_code": "2513.3",
                "esco_label": "user interface designer",
                "count": 12,
                "share_pct": 3.19,
                "esco_description": "User interface designers design user interfaces for applications and systems including layout, graphics and interaction flows.",
                "sample_pairs": [
                    {"from_esco_code": "2166.7", "from_label": "digital media designer", "to_esco_code": "2513.3", "to_label": "user interface designer", "transition_count": 6, "share_in_source_domain_pct": 1.596},
                    {"from_esco_code": "2166.9", "from_label": "graphic designer", "to_esco_code": "2513.3", "to_label": "user interface designer", "transition_count": 6, "share_in_source_domain_pct": 1.596},
                ],
            },
            {
                "esco_code": "1330.7",
                "esco_label": "ICT project manager",
                "count": 6,
                "share_pct": 1.6,
                "esco_description": "ICT project managers schedule, control and direct ICT projects, budgets, timelines and quality management.",
                "sample_pairs": [
                    {"from_esco_code": "2166.7", "from_label": "digital media designer", "to_esco_code": "1330.7", "to_label": "ICT project manager", "transition_count": 3, "share_in_source_domain_pct": 0.798},
                ],
            },
        ],
    },
    "HR_ADMIN": {
        "total_transition_events": 1692,
        "pairs_count": 194,
        "top_source_occupations": [
            {"esco_code": "3343.1", "esco_label": "administrative assistant", "count": 785},
            {"esco_code": "3343.1.7", "esco_label": "supply chain assistant", "count": 194},
            {"esco_code": "4223.1", "esco_label": "telephone switchboard operator", "count": 104},
            {"esco_code": "4120.1", "esco_label": "secretary", "count": 95},
            {"esco_code": "4222.1", "esco_label": "customer contact centre information clerk", "count": 89},
        ],
        "top_it_lite_targets": [
            {
                "esco_code": "3512.1",
                "esco_label": "ICT help desk agent",
                "count": 518,
                "share_pct": 30.61,
                "esco_description": "ICT help desk agents provide technical assistance to computer users and solve software/hardware problems.",
                "sample_pairs": [
                    {"from_esco_code": "3343.1", "from_label": "administrative assistant", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 184, "share_in_source_domain_pct": 10.875},
                ],
            },
            {
                "esco_code": "2519.6",
                "esco_label": "ICT test analyst",
                "count": 99,
                "share_pct": 5.85,
                "esco_description": "ICT test analysts assess software products, check quality and accuracy, and design test scenarios.",
                "sample_pairs": [
                    {"from_esco_code": "3343.1", "from_label": "administrative assistant", "to_esco_code": "2519.6", "to_label": "ICT test analyst", "transition_count": 60, "share_in_source_domain_pct": 3.546},
                ],
            },
            {
                "esco_code": "3514.1",
                "esco_label": "webmaster",
                "count": 73,
                "share_pct": 4.31,
                "esco_description": "Webmasters deploy, maintain, monitor and support web platforms and coordinate content updates.",
                "sample_pairs": [
                    {"from_esco_code": "3343.1", "from_label": "administrative assistant", "to_esco_code": "3514.1", "to_label": "webmaster", "transition_count": 34, "share_in_source_domain_pct": 2.009},
                ],
            },
            {
                "esco_code": "2521.4",
                "esco_label": "database integrator",
                "count": 65,
                "share_pct": 3.84,
                "esco_description": "Database integrators perform integration among different databases and maintain interoperability.",
                "sample_pairs": [
                    {"from_esco_code": "3343.1", "from_label": "administrative assistant", "to_esco_code": "2521.4", "to_label": "database integrator", "transition_count": 29, "share_in_source_domain_pct": 1.714},
                ],
            },
            {
                "esco_code": "2511.3",
                "esco_label": "data analyst",
                "count": 53,
                "share_pct": 3.13,
                "esco_description": "Data analysts import, clean, validate, and interpret data collections and build dashboards for business decisions.",
                "sample_pairs": [
                    {"from_esco_code": "3343.1", "from_label": "administrative assistant", "to_esco_code": "2511.3", "to_label": "data analyst", "transition_count": 23, "share_in_source_domain_pct": 1.359},
                ],
            },
            {
                "esco_code": "2512.2",
                "esco_label": "software analyst",
                "count": 21,
                "share_pct": 1.24,
                "esco_description": "Software analysts elicit and prioritise user requirements and document software specifications.",
                "sample_pairs": [
                    {"from_esco_code": "3343.1", "from_label": "administrative assistant", "to_esco_code": "2512.2", "to_label": "software analyst", "transition_count": 13, "share_in_source_domain_pct": 0.768},
                ],
            },
        ],
    },
    "OTHER": {
        "total_transition_events": 2347,
        "pairs_count": 425,
        "top_source_occupations": [
            {"esco_code": "9333.8", "esco_label": "warehouse worker", "count": 271},
            {"esco_code": "5230.1", "esco_label": "cashier", "count": 140},
            {"esco_code": "9329.1", "esco_label": "factory hand", "count": 138},
            {"esco_code": "5131.2", "esco_label": "waiter/waitress", "count": 99},
            {"esco_code": "1420.3", "esco_label": "sales account manager", "count": 96},
        ],
        "top_it_lite_targets": [
            {
                "esco_code": "3512.1",
                "esco_label": "ICT help desk agent",
                "count": 757,
                "share_pct": 32.25,
                "esco_description": "ICT help desk agents provide technical assistance to computer users and solve software/hardware problems.",
                "sample_pairs": [
                    {"from_esco_code": "9333.8", "from_label": "warehouse worker", "to_esco_code": "3512.1", "to_label": "ICT help desk agent", "transition_count": 67, "share_in_source_domain_pct": 2.855},
                ],
            },
            {
                "esco_code": "2519.6",
                "esco_label": "ICT test analyst",
                "count": 136,
                "share_pct": 5.79,
                "esco_description": "ICT test analysts assess products, check quality and accuracy, and design test scripts.",
                "sample_pairs": [
                    {"from_esco_code": "5230.1", "from_label": "cashier", "to_esco_code": "2519.6", "to_label": "ICT test analyst", "transition_count": 14, "share_in_source_domain_pct": 0.597},
                ],
            },
            {
                "esco_code": "2521.4",
                "esco_label": "database integrator",
                "count": 76,
                "share_pct": 3.24,
                "esco_description": "Database integrators perform integration among different databases and maintain interoperability.",
                "sample_pairs": [
                    {"from_esco_code": "4416.1", "from_label": "human resources assistant", "to_esco_code": "2521.4", "to_label": "database integrator", "transition_count": 12, "share_in_source_domain_pct": 0.511},
                ],
            },
            {
                "esco_code": "2511.3",
                "esco_label": "data analyst",
                "count": 55,
                "share_pct": 2.34,
                "esco_description": "Data analysts import, inspect, clean, validate, and interpret data collections and build dashboards.",
                "sample_pairs": [
                    {"from_esco_code": "9333.7", "from_label": "stevedore superintendent", "to_esco_code": "2511.3", "to_label": "data analyst", "transition_count": 10, "share_in_source_domain_pct": 0.426},
                ],
            },
            {
                "esco_code": "2511.9",
                "esco_label": "ICT business analyst",
                "count": 24,
                "share_pct": 1.02,
                "esco_description": "ICT business analysts analyse and design organisation processes and systems and document requirements.",
                "sample_pairs": [
                    {"from_esco_code": "1324.4", "from_label": "logistics and distribution manager", "to_esco_code": "2511.9", "to_label": "ICT business analyst", "transition_count": 6, "share_in_source_domain_pct": 0.256},
                ],
            },
        ],
    },
}


@dataclass
class TransitionPairEvidence:
    from_esco_code: str
    from_label: str
    to_esco_code: str
    to_label: str
    transition_count: int
    share_in_source_domain_pct: float


@dataclass
class ITLiteTargetRecommendation:
    esco_code: str
    esco_label: str
    track: str
    vi_name: str
    domain_transition_count: int
    share_pct: float
    relevance_score: float
    matched_source_pairs: List[TransitionPairEvidence]
    esco_description: str
    bridging_skills: List[str]


@dataclass
class TransitionDatasetContext:
    source_domain: str
    data_source: str
    total_domain_events: int
    total_domain_pairs: int
    top_source_occupations: List[Dict[str, Any]]
    matched_source_occupations: List[str]
    recommended_targets: List[ITLiteTargetRecommendation]
    target_role_requested: Optional[str] = None


def _contains_keyword(haystack_lower: str, kw_lower: str) -> bool:
    if not haystack_lower or not kw_lower:
        return False
    escaped = re.escape(kw_lower)
    return bool(re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", haystack_lower))


def _resolve_requested_target_labels(target_role: Optional[str]) -> set:
    if not target_role or not target_role.strip():
        return set()
    req = target_role.strip().lower()
    matched = set()
    for alias, targets in TARGET_ROLE_ALIASES.items():
        if req == alias or _contains_keyword(req, alias):
            matched.update(targets)

    if len(req) >= 3:
        for label, meta in IT_LITE_ROLE_CATALOG.items():
            if (
                _contains_keyword(label.lower(), req)
                or _contains_keyword(req, label.lower())
                or _contains_keyword(meta["track"].lower(), req)
                or _contains_keyword(meta["vi_name"].lower(), req)
            ):
                matched.add(label)
    return matched


def _extract_hint_terms(cv_lower: str) -> List[str]:
    hints: List[str] = []
    for vi_term, en_terms in VI_TO_EN_OCCUPATION_HINTS.items():
        if vi_term in cv_lower:
            hints.extend(en_terms)
    return hints


def _matches_source_occupation(from_label: str, cv_lower: str, hint_terms: List[str]) -> bool:
    if not cv_lower:
        return False
    lbl = from_label.lower().strip()
    if _contains_keyword(cv_lower, lbl):
        return True
    # Khớp theo cụm 2 từ khóa cốt lõi hoặc gợi ý song ngữ Việt-Anh
    for h in hint_terms:
        if _contains_keyword(lbl, h):
            return True
    tokens = [t for t in re.findall(r"[a-z]+", lbl) if len(t) >= 4 and t not in {"assistant", "worker", "officer", "manager", "clerk", "agent", "school", "secondary"}]
    if len(tokens) >= 1 and any(_contains_keyword(cv_lower, tok) for tok in tokens):
        # Đòi hỏi có thêm ít nhất 1 từ khớp hoặc nhãn chỉ có 1 từ đặc trưng
        if len(tokens) == 1 or sum(1 for tok in tokens if _contains_keyword(cv_lower, tok)) >= 2:
            return True
    return False


class CareerTransitionKnowledgeBase:
    """
    Bộ truy vấn dữ liệu chuyển nghề thực tế JobHop/ESCO (`dataset/career_transitions/`).
    Tự động fallback sang `BUILTIN_TRANSITION_SUMMARY` nếu thư mục dataset chưa có trên máy/CI.
    """

    def __init__(self, dataset_dir: Optional[Path] = None):
        self.dataset_dir = Path(dataset_dir) if dataset_dir else DEFAULT_TRANSITIONS_DIR
        self.data_source: str = "builtin_summary"
        self.summary: Dict[str, Any] = {}
        self.transitions_by_domain: Dict[str, List[TransitionPairEvidence]] = {}
        self.esco_by_label: Dict[str, Tuple[str, str]] = {}
        self._load_data()

    def _load_data(self) -> None:
        trans_path = self.dataset_dir / "transitions_to_it.csv"
        esco_path = self.dataset_dir / "esco_occupations.csv"
        summary_path = self.dataset_dir / "domain_transition_summary.json"

        if trans_path.exists() and esco_path.exists() and summary_path.exists():
            try:
                self.summary = json.loads(summary_path.read_text(encoding="utf-8"))

                with esco_path.open("r", encoding="utf-8-sig", newline="") as f:
                    for row in csv.DictReader(f):
                        lbl = (row.get("esco_label") or "").strip()
                        if lbl:
                            self.esco_by_label[lbl] = (
                                (row.get("esco_code") or "").strip(),
                                (row.get("esco_description") or "").strip(),
                            )

                grouped: Dict[str, List[TransitionPairEvidence]] = {d: [] for d in SUPPORTED_SOURCE_DOMAINS}
                with trans_path.open("r", encoding="utf-8-sig", newline="") as f:
                    for row in csv.DictReader(f):
                        dom = normalize_transition_domain(row.get("from_domain", "OTHER"))
                        pair = TransitionPairEvidence(
                            from_esco_code=(row.get("from_esco_code") or "").strip(),
                            from_label=(row.get("from_label") or "").strip(),
                            to_esco_code=(row.get("to_esco_code") or "").strip(),
                            to_label=(row.get("to_label") or "").strip(),
                            transition_count=int(float(row.get("transition_count") or 0)),
                            share_in_source_domain_pct=float(row.get("share_in_source_domain_pct") or 0.0),
                        )
                        grouped.setdefault(dom, []).append(pair)

                self.transitions_by_domain = grouped
                self.data_source = "dataset_files"
                return
            except Exception:
                # Nếu file hỏng hoặc đọc lỗi, chuyển an toàn về builtin summary
                self.summary = {}
                self.transitions_by_domain = {}
                self.esco_by_label = {}

        self.data_source = "builtin_summary"

    def _get_role_meta(self, to_label: str) -> Dict[str, Any]:
        if to_label in IT_LITE_ROLE_CATALOG:
            return IT_LITE_ROLE_CATALOG[to_label]
        return {
            "track": "IT Role",
            "vi_name": to_label.title(),
            "bridging_skills": ["SQL cơ bản", "Git & Agile Workflow", "Technical Documentation"],
            "affinity_keywords": [],
        }

    def get_transition_context(
        self,
        source_domain: str,
        cv_text: str = "",
        target_role: Optional[str] = None,
        transferable_skills: Optional[List[str]] = None,
        top_k: int = 5,
        it_lite_only: bool = True,
    ) -> TransitionDatasetContext:
        dom = normalize_transition_domain(source_domain)
        cv_lower = (cv_text or "").lower()
        skills_lower = " ".join(s.lower() for s in (transferable_skills or []))
        combined_lower = f"{cv_lower}\n{skills_lower}".strip()
        hint_terms = _extract_hint_terms(combined_lower)
        requested_targets = _resolve_requested_target_labels(target_role)

        if self.data_source == "dataset_files":
            return self._query_from_dataset_files(
                dom=dom,
                combined_lower=combined_lower,
                hint_terms=hint_terms,
                requested_targets=requested_targets,
                target_role=target_role,
                top_k=top_k,
                it_lite_only=it_lite_only,
            )
        return self._query_from_builtin_summary(
            dom=dom,
            combined_lower=combined_lower,
            hint_terms=hint_terms,
            requested_targets=requested_targets,
            target_role=target_role,
            top_k=top_k,
        )

    def _score_and_build_recommendations(
        self,
        candidates: Dict[str, Dict[str, Any]],
        total_events: int,
        combined_lower: str,
        hint_terms: List[str],
        requested_targets: set,
        top_k: int,
    ) -> Tuple[List[str], List[ITLiteTargetRecommendation]]:
        matched_sources_all: List[str] = []
        recommendations: List[ITLiteTargetRecommendation] = []

        for to_label, info in candidates.items():
            meta = self._get_role_meta(to_label)
            count = info["count"]
            share_pct = round((count / total_events) * 100.0, 2) if total_events > 0 else info.get("share_pct", 0.0)
            pairs: List[TransitionPairEvidence] = info["pairs"]

            matched_pairs = [
                p for p in pairs
                if _matches_source_occupation(p.from_label, combined_lower, hint_terms)
            ]
            matched_pairs.sort(key=lambda x: -x.transition_count)
            for p in matched_pairs:
                if p.from_label not in matched_sources_all:
                    matched_sources_all.append(p.from_label)

            # Fallback về top cặp chuyển đổi tiêu biểu nhất của domain nếu CV chưa khớp trực tiếp nghề nguồn
            evidence_pairs = matched_pairs[:3] if matched_pairs else sorted(pairs, key=lambda x: -x.transition_count)[:3]

            # Tính điểm phù hợp minh bạch (0-99): cân bằng dữ liệu lịch sử + khớp nghề cũ + kỹ năng + mục tiêu
            volume_prior = min(math.log1p(count) / math.log1p(600), 1.0) * 28.0
            matched_events = sum(p.transition_count for p in matched_pairs)
            source_bonus = min(math.log1p(matched_events) * 6.0, 22.0) if matched_events > 0 else 0.0

            affinity_hits = sum(
                1 for kw in meta.get("affinity_keywords", [])
                if _contains_keyword(combined_lower, kw)
            )
            affinity_bonus = min(affinity_hits * 7.5, 32.0)

            target_bonus = 45.0 if to_label in requested_targets else 0.0
            relevance_score = round(min(20.0 + volume_prior + source_bonus + affinity_bonus + target_bonus, 99.0), 1)

            recommendations.append(
                ITLiteTargetRecommendation(
                    esco_code=info["esco_code"],
                    esco_label=to_label,
                    track=meta["track"],
                    vi_name=meta["vi_name"],
                    domain_transition_count=count,
                    share_pct=share_pct,
                    relevance_score=relevance_score,
                    matched_source_pairs=evidence_pairs,
                    esco_description=info["esco_description"],
                    bridging_skills=list(meta["bridging_skills"]),
                )
            )

        recommendations.sort(key=lambda r: (-r.relevance_score, -r.domain_transition_count, r.esco_label))
        return matched_sources_all[:6], recommendations[:max(top_k, 1)]

    def _query_from_dataset_files(
        self,
        dom: str,
        combined_lower: str,
        hint_terms: List[str],
        requested_targets: set,
        target_role: Optional[str],
        top_k: int,
        it_lite_only: bool,
    ) -> TransitionDatasetContext:
        dom_summary = self.summary.get("by_source_domain", {}).get(dom, {})
        total_events = int(dom_summary.get("total_transition_events_in_filtered_pairs", 0))
        total_pairs = int(dom_summary.get("pairs_count", 0))
        top_sources = list(dom_summary.get("top_10_source_occupations", []))[:5]

        pairs = self.transitions_by_domain.get(dom, [])
        if not total_events and pairs:
            total_events = sum(p.transition_count for p in pairs)
            total_pairs = len(pairs)

        candidates: Dict[str, Dict[str, Any]] = {}
        for p in pairs:
            if it_lite_only and p.to_label not in IT_LITE_ROLE_CATALOG:
                continue
            entry = candidates.setdefault(
                p.to_label,
                {
                    "esco_code": p.to_esco_code or self.esco_by_label.get(p.to_label, ("", ""))[0],
                    "count": 0,
                    "esco_description": self.esco_by_label.get(p.to_label, ("", ""))[1],
                    "pairs": [],
                },
            )
            entry["count"] += p.transition_count
            entry["pairs"].append(p)

        matched_sources, recommendations = self._score_and_build_recommendations(
            candidates=candidates,
            total_events=total_events,
            combined_lower=combined_lower,
            hint_terms=hint_terms,
            requested_targets=requested_targets,
            top_k=top_k,
        )

        return TransitionDatasetContext(
            source_domain=dom,
            data_source="dataset_files",
            total_domain_events=total_events,
            total_domain_pairs=total_pairs,
            top_source_occupations=top_sources,
            matched_source_occupations=matched_sources,
            recommended_targets=recommendations,
            target_role_requested=target_role,
        )

    def _query_from_builtin_summary(
        self,
        dom: str,
        combined_lower: str,
        hint_terms: List[str],
        requested_targets: set,
        target_role: Optional[str],
        top_k: int,
    ) -> TransitionDatasetContext:
        dom_data = BUILTIN_TRANSITION_SUMMARY.get(dom, BUILTIN_TRANSITION_SUMMARY["OTHER"])
        total_events = int(dom_data["total_transition_events"])
        total_pairs = int(dom_data["pairs_count"])
        top_sources = list(dom_data["top_source_occupations"])

        candidates: Dict[str, Dict[str, Any]] = {}
        for item in dom_data["top_it_lite_targets"]:
            sample_pairs = [
                TransitionPairEvidence(
                    from_esco_code=sp["from_esco_code"],
                    from_label=sp["from_label"],
                    to_esco_code=sp["to_esco_code"],
                    to_label=sp["to_label"],
                    transition_count=int(sp["transition_count"]),
                    share_in_source_domain_pct=float(sp["share_in_source_domain_pct"]),
                )
                for sp in item.get("sample_pairs", [])
            ]
            candidates[item["esco_label"]] = {
                "esco_code": item["esco_code"],
                "count": int(item["count"]),
                "share_pct": float(item["share_pct"]),
                "esco_description": item["esco_description"],
                "pairs": sample_pairs,
            }

        matched_sources, recommendations = self._score_and_build_recommendations(
            candidates=candidates,
            total_events=total_events,
            combined_lower=combined_lower,
            hint_terms=hint_terms,
            requested_targets=requested_targets,
            top_k=top_k,
        )

        return TransitionDatasetContext(
            source_domain=dom,
            data_source="builtin_summary",
            total_domain_events=total_events,
            total_domain_pairs=total_pairs,
            top_source_occupations=top_sources,
            matched_source_occupations=matched_sources,
            recommended_targets=recommendations,
            target_role_requested=target_role,
        )


def format_transition_prompt_block(ctx: TransitionDatasetContext) -> str:
    """Định dạng bằng chứng chuyển nghề từ JobHop/ESCO thành khối Markdown gọn cho LLM Prompt."""
    lines = [
        "### DỮ LIỆU CHUYỂN NGHỀ THỰC TẾ (JobHop v1 & v2 / ESCO Benchmark):",
        f"- **Nhóm ngành nguồn:** `{ctx.source_domain}` | **Nguồn dữ liệu:** `{ctx.data_source}`",
        f"- **Quy mô thống kê ngành nguồn:** {ctx.total_domain_events:,} lượt chuyển sang IT trong {ctx.total_domain_pairs} cặp lộ trình chuẩn ESCO.",
    ]
    if ctx.target_role_requested:
        lines.append(f"- **Vị trí mục tiêu ứng viên ưu tiên:** {ctx.target_role_requested}")
    if ctx.matched_source_occupations:
        lines.append(f"- **Nghề nguồn ESCO khớp với hồ sơ CV:** {', '.join(ctx.matched_source_occupations)}")
    elif ctx.top_source_occupations:
        top_src_str = ", ".join(f"{s['esco_label']} ({s['count']} lượt)" for s in ctx.top_source_occupations[:4])
        lines.append(f"- **Nghề nguồn phổ biến cùng nhóm ngành:** {top_src_str}")

    lines.append("\n#### TOP VỊ TRÍ IT-LITE PHÙ HỢP & BẰNG CHỨNG CHUYỂN ĐỔI:")
    for idx, rec in enumerate(ctx.recommended_targets, 1):
        desc_short = rec.esco_description[:210].rstrip()
        if len(rec.esco_description) > 210:
            desc_short += "..."
        pair_str = "; ".join(
            f"{p.from_label} -> {p.to_label} ({p.transition_count} lượt)"
            for p in rec.matched_source_pairs[:2]
        )
        lines.append(
            f"{idx}. **{rec.vi_name}** (ESCO `{rec.esco_code}` - `{rec.esco_label}`) | "
            f"Điểm phù hợp: {rec.relevance_score}/100 | "
            f"Thống kê ngành {ctx.source_domain}: **{rec.domain_transition_count} lượt** ({rec.share_pct}%)"
        )
        if pair_str:
            lines.append(f"   - *Lộ trình thực tế tiêu biểu:* {pair_str}")
        lines.append(f"   - *Kỹ năng cầu nối cần bổ sung:* {', '.join(rec.bridging_skills)}")
        if desc_short:
            lines.append(f"   - *Mô tả chuẩn ESCO:* {desc_short}")

    return "\n".join(lines)



# =====================================================================
# BENCHMARK JD CNTT TU LINKEDIN JDS (CO BUILTIN FALLBACK CHO CI)
# =====================================================================

DEFAULT_LINKEDIN_JDS_PATH = Path("dataset/linkedin_jds/jds_clean.csv")

IT_JD_TRACK_PATTERNS: Dict[str, re.Pattern] = {
    "Data Analyst": re.compile(r"\b(data analyst|business intelligence|bi analyst|product analyst)\b", re.I),
    "Business Analyst": re.compile(r"\b(business analyst|systems analyst|functional analyst)\b", re.I),
    "QA / QC Tester": re.compile(r"\b(qa|quality assurance|quality analyst|test engineer|software tester)\b", re.I),
    "IT Support / Helpdesk": re.compile(r"\b(help ?desk|service desk|technical support|it support)\b", re.I),
    "IT Project / Product Manager": re.compile(r"\b(project manager|product manager|scrum master)\b", re.I),
    "Software Developer": re.compile(
        r"\b(software engineer|software developer|backend|frontend|fullstack|full stack|web developer)\b",
        re.I,
    ),
}

BUILTIN_IT_JD_BENCHMARKS: Dict[str, Dict[str, Any]] = {
    "Data Analyst": {
        "jd_count": 22,
        "sample_titles": ["Data Scientist/ Product Analyst", "Data Analyst", "Business Data Analyst"],
        "top_it_skills": ["Data & BI", "SQL", "IT Project & Documentation", "Python", "Data Structures & Algorithms"],
    },
    "Business Analyst": {
        "jd_count": 18,
        "sample_titles": ["EDI Business Analyst", "Geographic Information Systems Analyst", "Senior Business Analyst"],
        "top_it_skills": ["IT Project & Documentation", "Agile/Scrum", "SQL", "Data & BI", "QA & Software Testing"],
    },
    "QA / QC Tester": {
        "jd_count": 19,
        "sample_titles": ["Quality Analyst", "Senior QA Engineer - Supply Chain Demand", "Test Engineer"],
        "top_it_skills": ["QA & Software Testing", "IT Project & Documentation", "Agile/Scrum", "Python", "SQL"],
    },
    "IT Support / Helpdesk": {
        "jd_count": 22,
        "sample_titles": ["IT Service Desk Supervisor", "Technical Support Specialist-Level 1", "Information Technology Help Desk"],
        "top_it_skills": ["Technical Support & Helpdesk", "Networking & Cisco", "Active Directory & Windows", "Hardware & Infrastructure", "Cybersecurity & Backup"],
    },
    "IT Project / Product Manager": {
        "jd_count": 33,
        "sample_titles": ["Hardware Technical Project Manager", "Product Manager", "Sr Project Manager - Supply Chain"],
        "top_it_skills": ["IT Project & Documentation", "Agile/Scrum", "Logging & Monitoring", "QA & Software Testing", "SQL"],
    },
    "Software Developer": {
        "jd_count": 32,
        "sample_titles": ["C++ Software Engineer", "Software Engineer [72302]", "Full Stack .NET Developer"],
        "top_it_skills": ["IT Project & Documentation", "Agile/Scrum", "C#", "Java", "SQL", "JavaScript", "Git"],
    },
}


@dataclass
class ITJDBenchmark:
    track: str
    jd_count: int
    sample_titles: List[str]
    top_it_skills: List[str]
    data_source: str


_JD_BENCHMARK_CACHE: Dict[str, Dict[str, ITJDBenchmark]] = {}


def _resolve_jd_track(track: str) -> str:
    """Chuẩn hóa tên vị trí mục tiêu về 1 trong 6 nhóm JD CNTT chuẩn."""
    if not track or not track.strip():
        return "Software Developer"
    norm = track.strip().lower()
    for canonical in IT_JD_TRACK_PATTERNS:
        if norm == canonical.lower():
            return canonical
    alias_rules = (
        ("Data Analyst", ("data", "bi", "analytics", "phân tích dữ liệu")),
        ("Business Analyst", ("business analyst", "ba", "nghiệp vụ", "system analyst")),
        ("QA / QC Tester", ("qa", "qc", "test", "kiểm thử", "quality")),
        ("IT Support / Helpdesk", ("support", "helpdesk", "help desk", "service desk", "vận hành", "hỗ trợ")),
        ("IT Project / Product Manager", ("project", "product", "scrum", "quản lý dự án")),
        ("Software Developer", ("software", "developer", "engineer", "backend", "frontend", "fullstack", "web", "lập trình")),
    )
    for canonical, keywords in alias_rules:
        if any(_contains_keyword(norm, kw) or kw in norm for kw in keywords):
            return canonical
    return "Software Developer"


def _load_jd_benchmarks_from_csv(csv_path: Path) -> Dict[str, ITJDBenchmark]:
    """Đọc và cache benchmark JD CNTT từ tệp LinkedIn JDs cục bộ."""
    cache_key = str(csv_path.resolve())
    if cache_key in _JD_BENCHMARK_CACHE:
        return _JD_BENCHMARK_CACHE[cache_key]

    buckets: Dict[str, Dict[str, Any]] = {
        name: {"count": 0, "titles": [], "skills": Counter()}
        for name in IT_JD_TRACK_PATTERNS
    }

    with csv_path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("domain_group") or "").strip().upper() != "IT":
                continue
            title = (row.get("title") or "").strip()
            desc = (row.get("description_clean") or row.get("description") or "").strip()
            if len(desc.split()) < 40:
                continue
            for track_name, pattern in IT_JD_TRACK_PATTERNS.items():
                if pattern.search(title):
                    bucket = buckets[track_name]
                    bucket["count"] += 1
                    if len(bucket["titles"]) < 3 and title not in bucket["titles"]:
                        bucket["titles"].append(title)
                    found = extract_skills(f"{title}\n{desc}", domain="it")
                    for skill_list in found.values():
                        for sk in skill_list:
                            bucket["skills"][sk] += 1

    loaded: Dict[str, ITJDBenchmark] = {}
    for track_name, bucket in buckets.items():
        if bucket["count"] > 0:
            loaded[track_name] = ITJDBenchmark(
                track=track_name,
                jd_count=bucket["count"],
                sample_titles=bucket["titles"],
                top_it_skills=[sk for sk, _ in bucket["skills"].most_common(8)],
                data_source="linkedin_jds",
            )

    _JD_BENCHMARK_CACHE[cache_key] = loaded
    return loaded


def get_it_jd_benchmark(track: str = "Software Developer", jds_csv_path: Optional[Path] = None) -> ITJDBenchmark:
    """Trả về thống kê JD CNTT thực tế cho vị trí mục tiêu (tự fallback khi thiếu dataset)."""
    canonical = _resolve_jd_track(track)
    target_path = Path(jds_csv_path) if jds_csv_path is not None else DEFAULT_LINKEDIN_JDS_PATH

    if target_path.exists():
        loaded = _load_jd_benchmarks_from_csv(target_path)
        if canonical in loaded:
            return loaded[canonical]

    fallback = BUILTIN_IT_JD_BENCHMARKS[canonical]
    return ITJDBenchmark(
        track=canonical,
        jd_count=fallback["jd_count"],
        sample_titles=list(fallback["sample_titles"]),
        top_it_skills=list(fallback["top_it_skills"]),
        data_source="builtin_jd_benchmark",
    )


def format_jd_benchmark_block(benchmark: ITJDBenchmark) -> str:
    """Định dạng thông tin JD CNTT tham chiếu thành khối Markdown gọn cho LLM Prompt."""
    titles_str = ", ".join(benchmark.sample_titles) if benchmark.sample_titles else benchmark.track
    skills_str = ", ".join(benchmark.top_it_skills) if benchmark.top_it_skills else "N/A"
    return "\n".join([
        "### THAM CHIẾU YÊU CẦU TUYỂN DỤNG CNTT THỰC TẾ (LinkedIn JDs):",
        f"- **Nhóm vị trí tham chiếu:** {benchmark.track} ({benchmark.jd_count} JD phù hợp, nguồn `{benchmark.data_source}`)",
        f"- **Chức danh tuyển dụng tiêu biểu:** {titles_str}",
        f"- **Nhóm kỹ năng CNTT xuất hiện nhiều nhất:** {skills_str}",
    ])
