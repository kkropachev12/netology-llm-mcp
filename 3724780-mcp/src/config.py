"""Shared configuration for the examples and MCP transport."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parents[1]
OPENAI_MODEL = "gpt-6-luna"
OPENROUTER_MODEL = "deepseek/deepseek-v4.1-flash-1214"
MODEL_BASE_URLS = {
    OPENAI_MODEL: "https://api.openai.com/v1",
    OPENROUTER_MODEL: "https://openrouter.ai/api/v1",
}
MODEL_PRICES = {
    OPENAI_MODEL: (0.10, 0.50),
    OPENROUTER_MODEL: (0.019, 0.130),
}


@dataclass(frozen=True)
class Settings:
    api_key: str | None = field(repr=False)
    base_url: str | None = None
    model: str = OPENAI_MODEL
    server_script_path: Path = PROJECT_DIR / "mcp_server.py"

    def __post_init__(self) -> None:
        if self.model in MODEL_BASE_URLS:
            object.__setattr__(self, "base_url", MODEL_BASE_URLS[self.model])

    @property
    def api_key_env(self) -> str:
        return "OPENROUTER_API_KEY" if self.model == OPENROUTER_MODEL else "OPENAI_API_KEY"


def load_settings(model: str | None = None) -> Settings:
    for path in (PROJECT_DIR / ".env", PROJECT_DIR.parent / ".env", PROJECT_DIR.parent.parent / ".env.local"):
        load_dotenv(path, override=False)
    model = model or os.getenv("OPENAI_MODEL") or OPENAI_MODEL
    key_env = "OPENROUTER_API_KEY" if model == OPENROUTER_MODEL else "OPENAI_API_KEY"
    return Settings(
        api_key=os.getenv(key_env) or None,
        base_url=os.getenv("OPENAI_BASE_URL") or None,
        model=model,
    )


def estimate_cost(model: str, usage: dict[str, int]) -> float:
    input_price, output_price = MODEL_PRICES[model]
    return (usage["prompt_tokens"] * input_price + usage["completion_tokens"] * output_price) / 1_000_000
