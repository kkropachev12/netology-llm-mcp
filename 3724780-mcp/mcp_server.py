"""MCP prompts, travel resources and tools for the homework."""

import argparse
import math
import os
from pathlib import Path

import httpx
from fastmcp import FastMCP

from src.config import load_settings

server = FastMCP(name="Topic Experiment")
DATA_DIR = Path(__file__).resolve().parent / "src" / "data"


@server.prompt()
def explain_topic(topic: str) -> str:
    """Генерирует промпт для объяснения темы в дружелюбной манере."""
    if not topic.strip():
        raise ValueError("Тема не может быть пустой.")
    return f"Can you explain {topic.strip()} in a beginner friendly manner with simple wordings and no technical jargon. Include Concept & Examples."


@server.prompt()
def explain_topic_structured(topic: str, audience: str = "beginner") -> str:
    """Объясняет тему по структуре с учётом аудитории."""
    if not topic.strip():
        raise ValueError("Тема не может быть пустой.")
    return (
        f"Объясни тему / Explain the topic: {topic.strip()}. Аудитория / Audience: {audience}.\n"
        "Используй ровно три части / Use three sections:\n"
        "1. Аналогия / Analogy: объясни идею знакомым примером.\n"
        "2. Ключевые факты / Key facts: выдели главное простыми словами.\n"
        "3. Практический пример / Practical example: покажи применение на практике."
    )


def read_data(filename: str) -> str:
    return (Path(os.getenv("MCP_DATA_DIR", str(DATA_DIR))) / filename).read_text(encoding="utf-8")


@server.resource("entry-weather-example://weather-letter", mime_type="text/markdown")
def write_3way_intro() -> str:
    """Пример приветствия для сообщения о погоде."""
    return read_data("entry_letter.md")


@server.resource("info-excursion://Paris-trips", mime_type="text/markdown")
def write_excursion_intro() -> str:
    """Информация по экскурсиям в Париже."""
    return read_data("paris_trips.md")


@server.resource("info-excursion://Tokyo-trips", mime_type="text/markdown")
def write_tokyo_intro() -> str:
    """Экскурсии в Токио и советы по погоде."""
    return read_data("tokyo_trips.md")


CITY_GUIDES = {
    "paris": ("Париж", "Лувр, Монмартр, набережные Сены", "Умеренный климат, дождь возможен в любое время года.", "Возьмите зонт и удобную обувь."),
    "tokyo": ("Токио", "Асакуса, Сибуя, сады Хамарикю", "Влажное жаркое лето, прохладная зима.", "Летом следите за влажностью и прогнозом дождей."),
    "london": ("Лондон", "Тауэр, Вестминстер, Британский музей", "Мягкая зима и умеренно тёплое лето, частые осадки.", "Подготовьте многослойную одежду и зонт."),
    "moscow": ("Москва", "Кремль, Третьяковская галерея, ВДНХ", "Холодная зима и тёплое лето.", "Зимой нужны тёплая обувь и одежда."),
}


@server.resource("city-guide://{city}", mime_type="text/markdown")
def city_guide(city: str) -> str:
    """Справочник по экскурсиям и климату города."""
    guide = CITY_GUIDES.get(city.strip().casefold())
    if guide is None:
        raise ValueError(f"Неизвестный город. Доступные города: {', '.join(CITY_GUIDES)}.")
    name, sights, climate, advice = guide
    return f"# {name}\n\n## Экскурсии\n{sights}\n\n## Климат\n{climate}\n\n## Советы\n{advice}"


async def add(a: int, b: int) -> str:
    """Сумма двух целых чисел."""
    return str(a + b)


async def get_weather(city: str) -> str:
    """Получает текущую погоду в городе по данным Open-Meteo."""
    city = city.strip()
    if not city:
        return "Ошибка: название города не может быть пустым."
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city.casefold(), "count": 1},
            )
            response.raise_for_status()
            results = response.json().get("results", [])
            if not isinstance(results, list):
                raise ValueError("Invalid geocoding results")
            if not results:
                return "Город не найден."
            coordinates = results[0]
            response = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={"latitude": coordinates["latitude"], "longitude": coordinates["longitude"], "current_weather": True},
            )
            response.raise_for_status()
            weather = response.json()["current_weather"]
            temp, wind = float(weather["temperature"]), float(weather["windspeed"])
            if not math.isfinite(temp) or not math.isfinite(wind):
                raise ValueError("Invalid weather values")
            return f"Погода в {coordinates['name']}: {temp:g}°C, ветер {wind:g} км/ч"
    except httpx.TimeoutException:
        return "Ошибка: превышено время ожидания ответа Open-Meteo."
    except httpx.HTTPError:
        return "Ошибка: не удалось получить данные Open-Meteo."
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        return "Ошибка: Open-Meteo вернул некорректные данные."


async def convert_temperature(value: float, from_unit: str, to_unit: str) -> str:
    """Переводит температуру между шкалами C, F и K."""
    source, target = from_unit.strip().upper(), to_unit.strip().upper()
    if source not in {"C", "F", "K"} or target not in {"C", "F", "K"}:
        raise ValueError("Допустимые единицы температуры: C, F, K.")
    minimum = {"C": -273.15, "F": -459.67, "K": 0.0}
    if not math.isfinite(value) or value < minimum[source]:
        raise ValueError("Температура должна быть конечной и не ниже абсолютного нуля.")
    if source == target:
        return f"{value:g} {source} = {value:g} {target}"
    celsius = {"C": lambda v: v, "F": lambda v: (v - 32) * 5 / 9, "K": lambda v: v - 273.15}[source](value)
    converted = {"C": lambda v: v, "F": lambda v: v * 9 / 5 + 32, "K": lambda v: v + 273.15}[target](celsius)
    if not math.isfinite(converted):
        raise ValueError("Temperature conversion overflow: result is not finite.")
    return f"{value:g} {source} = {converted:.10g} {target}"


# Register the same functions used by the direct-tool agent.
for tool in (add, get_weather, convert_temperature):
    server.tool(tool)


def main() -> None:
    load_settings()
    parser = argparse.ArgumentParser(description=server.name)
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio" if os.getenv("IS_STDIO", "True").lower() == "true" else "streamable-http")
    parser.add_argument("--host", default=os.getenv("MCP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.getenv("MCP_PORT", "8000"))
    args = parser.parse_args()
    if args.transport == "stdio":
        server.run(transport="stdio", show_banner=False)
    else:
        server.run(transport="streamable-http", host=args.host, port=args.port, path="/mcp", show_banner=False)


if __name__ == "__main__":
    main()
