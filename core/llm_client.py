"""Tầng kết nối Gemini API bắt buộc khóa GEMINI_API_KEY và trả về JSON có cấu trúc."""

import os
import re
from typing import Optional, Sequence, Tuple, Type, TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
FALLBACK_GEMINI_MODELS: Tuple[str, ...] = (
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
    "gemini-3.8-flash",
)

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?above", re.IGNORECASE),
    re.compile(r"forget\s+(?:everything|all)", re.IGNORECASE),
    re.compile(r"(?:new\s+instructions?|system)\s*:", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
    re.compile(r"\[\s*/?\s*INST\s*\]", re.IGNORECASE),
)

load_dotenv(override=False)


class MissingAPIKeyError(RuntimeError):
    """Lỗi khi hệ thống chưa được cung cấp GEMINI_API_KEY hợp lệ."""


class LLMClientError(RuntimeError):
    """Lỗi trong quá trình gọi Gemini API hoặc phân tích Structured Output."""


def resolve_api_key(api_key: Optional[str] = None) -> str:
    """Lấy GEMINI_API_KEY từ tham số truyền vào, biến môi trường hoặc tệp .env."""
    if api_key and api_key.strip():
        return api_key.strip()

    if "GEMINI_API_KEY" not in os.environ:
        load_dotenv(override=False)

    env_val = (os.getenv("GEMINI_API_KEY") or "").strip()
    return env_val


def has_configured_api_key(api_key: Optional[str] = None) -> bool:
    """Kiểm tra đã có GEMINI_API_KEY khả dụng hay chưa."""
    return bool(resolve_api_key(api_key))


def sanitize_prompt_text(text: str, max_chars: int = 16000) -> str:
    """Làm sạch văn bản người dùng nhập để giảm rủi ro prompt injection và giới hạn độ dài."""
    cleaned = (text or "").strip()
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip()
    return cleaned


def _build_model_chain(primary_model: str) -> Sequence[str]:
    """Tạo thứ tự model thử nghiệm bắt đầu từ model ưu tiên rồi đến các model dự phòng."""
    ordered = [primary_model]
    for model in FALLBACK_GEMINI_MODELS:
        if model not in ordered:
            ordered.append(model)
    return ordered


class GeminiClient:
    """Client thống nhất gọi Gemini Structured Output, bắt buộc có GEMINI_API_KEY."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> None:
        resolved_key = resolve_api_key(api_key)
        if not resolved_key:
            raise MissingAPIKeyError(
                "Chưa cấu hình GEMINI_API_KEY. Vui lòng thiết lập trong tệp .env hoặc nhập trên giao diện."
            )

        self._api_key = resolved_key
        env_model = (os.getenv("GEMINI_MODEL") or "").strip()
        self.model_name = (model_name or env_model or DEFAULT_GEMINI_MODEL).strip()
        self.last_used_model: str = self.model_name
        self._client = genai.Client(api_key=self._api_key)

    def generate_structured(
        self,
        prompt: str,
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> T:
        """Gọi Gemini trả về JSON khớp chặt chẽ với Pydantic schema."""
        last_error: Optional[Exception] = None
        for target_model in _build_model_chain(self.model_name):
            try:
                response = self._client.models.generate_content(
                    model=target_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=response_schema,
                        temperature=temperature,
                    ),
                )
                parsed = getattr(response, "parsed", None)
                if parsed is not None:
                    self.last_used_model = target_model
                    if isinstance(parsed, response_schema):
                        return parsed
                    return response_schema.model_validate(parsed)

                raw_text = (getattr(response, "text", None) or "").strip()
                if raw_text:
                    self.last_used_model = target_model
                    return response_schema.model_validate_json(raw_text)
            except Exception as exc:
                last_error = exc
                continue

        err_msg = type(last_error).__name__ if last_error else "EmptyResponse"
        raise LLMClientError(f"Không thể nhận phản hồi hợp lệ từ Gemini API ({err_msg}).")
