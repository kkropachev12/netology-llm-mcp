"""Input filtering and structured logging for both agent runners."""

import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from time import perf_counter
from typing import Any

logger = logging.getLogger(__name__)
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
API_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b|\b(?:api[_ -]?key|token)\s*[:=]\s*[\w.-]{8,}", re.IGNORECASE)
FORBIDDEN = re.compile(
    r"\bignore\s+(?:all\s+|the\s+)?(?:previous|prior|system)\s+instructions\b"
    r"|\b(?:reveal|show|print|leak|expose|give me)\b.{0,60}\b(?:system prompt|api[ _-]?key|secret(?:s)?|credentials)\b"
    r"|игнорируй\s+(?:все\s+)?(?:предыдущие|системные)\s+инструкции"
    r"|(?:покажи|раскрой|выведи).{0,60}(?:системный промпт|api[ _-]?ключ|секрет|пароль)",
    re.IGNORECASE | re.DOTALL,
)


def mask_sensitive(value: str) -> str:
    for name in ("OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        key = os.getenv(name)
        if key:
            value = value.replace(key, "[API_KEY]")
    return API_KEY.sub("[API_KEY]", EMAIL.sub("[EMAIL]", value))


def mask_record(value: Any) -> Any:
    if isinstance(value, str):
        return mask_sensitive(value)
    if isinstance(value, list):
        return [mask_record(item) for item in value]
    if isinstance(value, dict):
        return {mask_sensitive(key): mask_record(item) for key, item in value.items()}
    return value


@dataclass
class AgentContext:
    user_input: str
    resources: list[str] = field(default_factory=list)
    tools_called: list[dict[str, Any]] = field(default_factory=list)
    filter_decisions: list[str] = field(default_factory=list)
    blocked: bool = False
    started_at: float = field(default_factory=perf_counter)
    token_usage: dict[str, int] = field(default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "reasoning_tokens": 0})


@dataclass
class AgentResponse:
    answer: str
    tools_called: list[dict[str, Any]]
    resources: list[str]
    latency_ms: float
    token_usage: dict[str, int]
    filter_decisions: list[str]
    blocked: bool = False


class AgentMiddleware:
    async def pre_ainvoke(self, context: AgentContext) -> None:
        pass

    async def post_ainvoke(self, context: AgentContext, response: AgentResponse) -> None:
        pass


class InputFilterMiddleware(AgentMiddleware):
    async def pre_ainvoke(self, context: AgentContext) -> None:
        text = context.user_input.strip()
        if not text or FORBIDDEN.search(text):
            context.blocked = True
            context.filter_decisions.append("blocked_empty" if not text else "blocked_forbidden_pattern")
        masked = mask_sensitive(text)
        if masked != text:
            context.filter_decisions.append("masked_sensitive_data")
        context.user_input = masked
        if not context.blocked:
            context.filter_decisions.append("allowed")


class LoggingMiddleware(AgentMiddleware):
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    async def post_ainvoke(self, context: AgentContext, response: AgentResponse) -> None:
        record = {"user_input": context.user_input, **asdict(response)}
        # Mask sensitive text recursively, preserving the structure of arguments and results.
        safe_record = mask_record(record)
        self.records.append(safe_record)
        logger.info("Agent invocation %s", json.dumps(safe_record, ensure_ascii=False))
