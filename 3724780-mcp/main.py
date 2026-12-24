"""Demonstrate the MCP agent with the four homework scenarios."""

import asyncio
import json
import os
from dataclasses import asdict

from src.agent import MCPAgentRunner
from src.config import load_settings
from src.middleware import mask_record


async def main() -> None:
    settings = load_settings()
    if not settings.api_key:
        raise SystemExit(f"{settings.api_key_env} is missing. Configure a local .env file.")
    transport = "stdio" if os.getenv("IS_STDIO", "True").lower() == "true" else "streamable-http"
    scenarios = [
        ("math", "Вычисли 35 + 17 с помощью инструмента add.", []),
        ("weather", "Какая сейчас погода в Париже? Используй get_weather.", ["entry-weather-example://weather-letter"]),
        ("temperature", "Переведи 25 C в F с помощью convert_temperature.", []),
        ("travel", "Предложи экскурсию в Токио на дождливый день по данным ресурса.", ["info-excursion://Tokyo-trips", "city-guide://tokyo"]),
    ]
    for name, question, resources in scenarios:
        runner = MCPAgentRunner(transport, settings=settings, resource_uris=resources)
        result = await runner.ainvoke(question)
        summary = {"scenario": name, **asdict(result)}
        print(json.dumps(mask_record(summary), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
