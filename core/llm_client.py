"""Tầng kết nối Gemini API bắt buộc khóa GEMINI_API_KEY và trả về JSON có cấu trúc."""

import os
import re
import time
from typing import Optional, Sequence, Tuple, Type, TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

DEFAULT_TIMEOUT_MS = 45_000
DEFAULT_GEMINI_MODEL = "gemini-3.6-flash"
FALLBACK_GEMINI_MODELS: Tuple[str, ...] = (
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3-flash-preview",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.1-flash-lite",
    "gemini-flash-latest",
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


def _is_auth_error(exc: Exception) -> bool:
    """Kiểm tra lỗi xác thực API key để dừng ngay thay vì thử lặp qua toàn bộ model."""
    msg = str(exc).upper()
    return any(tok in msg for tok in ("401", "403", "API_KEY_INVALID", "PERMISSION_DENIED", "UNAUTHENTICATED"))


def _is_transient_error(exc: Exception) -> bool:
    """Kiểm tra lỗi quá tải/mạng tạm thời có thể khắc phục bằng model dự phòng hoặc thử lại ngắn."""
    if isinstance(exc, TimeoutError):
        return True
    msg = str(exc).upper()
    return any(
        tok in msg
        for tok in ("503", "UNAVAILABLE", "500", "INTERNAL", "429", "RESOURCE_EXHAUSTED", "TIMEOUT", "TIMED OUT", "DEADLINE_EXCEEDED")
    )


def _format_llm_error(exc: Optional[Exception]) -> str:
    """Diễn giải lỗi Gemini API sang thông báo tiếng Việt rõ ràng, không lộ API key."""
    if exc is None:
        return "Không thể nhận phản hồi hợp lệ từ Gemini API (EmptyResponse)."
    if _is_auth_error(exc):
        return "GEMINI_API_KEY không hợp lệ hoặc không có quyền truy cập Gemini API."

    msg = str(exc).upper()
    if "503" in msg or "UNAVAILABLE" in msg:
        return (
            "Hệ thống Gemini API đang quá tải tạm thời (503 UNAVAILABLE) trên các model dự phòng. "
            "Vui lòng thử bấm Đánh giá lại sau 10-30 giây."
        )
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        return (
            "GEMINI_API_KEY đang chạm hạn mức gọi miễn phí (429 RESOURCE_EXHAUSTED). "
            "Vui lòng đợi khoảng 1 phút hoặc dùng API key khác."
        )
    if isinstance(exc, TimeoutError) or "TIMEOUT" in msg or "TIMED OUT" in msg or "DEADLINE" in msg:
        return "Kết nối tới Gemini API quá thời gian chờ (Timeout). Vui lòng kiểm tra mạng và thử lại."
    return f"Không thể nhận phản hồi hợp lệ từ Gemini API ({type(exc).__name__})."


class GeminiClient:
    """Client thống nhất gọi Gemini Structured Output, bắt buộc có GEMINI_API_KEY."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
        retry_delay: float = 1.5,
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
        self._timeout_ms = timeout_ms
        self._retry_delay = max(0.0, float(retry_delay))
        self._client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    def generate_structured(
        self,
        prompt: str,
        system_instruction: str,
        response_schema: Type[T],
        temperature: float = 0.1,
    ) -> T:
        """Gọi Gemini trả về JSON khớp chặt chẽ với Pydantic schema."""
        model_chain = _build_model_chain(self.model_name)
        last_error: Optional[Exception] = None
        saw_transient = False

        def _attempt_models(models: Sequence[str]) -> Optional[T]:
            nonlocal last_error, saw_transient
            for target_model in models:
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
                    if _is_auth_error(exc):
                        raise LLMClientError(_format_llm_error(exc)) from exc
                    if _is_transient_error(exc):
                        saw_transient = True
                    last_error = exc
                    continue
            return None

        result = _attempt_models(model_chain)
        if result is not None:
            return result

        if saw_transient and model_chain:
            if self._retry_delay > 0:
                time.sleep(self._retry_delay)
            result = _attempt_models(model_chain[:2])
            if result is not None:
                return result

        raise LLMClientError(_format_llm_error(last_error))
