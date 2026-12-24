# netology-llm-mcp

Учебный репозиторий курса «Инженерия больших языковых моделей»: домашнее задание 3724780 о MCP, агентах и работе с инструментами и ресурсами.

- [Описание проекта, запуск и результаты](3724780-mcp/README.md)
- [Выполненный ноутбук с экспериментами](3724780-mcp/mcp_experiments.ipynb)
- [Интеграционные тесты](3724780-mcp/tests/test_mcp_e2e.py)

Установка и запуск из корня репозитория:

```bash
cd 3724780-mcp
python3 -m venv .venv
source .venv/bin/activate
make setup
python -m ipykernel install --user --name mcp-venv --display-name "Python (mcp-venv)"
make test
cd ..
python -m nbconvert --to notebook --execute --inplace --ExecutePreprocessor.kernel_name=mcp-venv --ExecutePreprocessor.timeout=300 3724780-mcp/mcp_experiments.ipynb
```

Для ноутбука используйте установленное ядро `mcp-venv`.

Для живых вызовов настройте локально `OPENAI_API_KEY` (gpt-6-luna, OpenAI Platform) и `OPENROUTER_API_KEY` (deepseek/deepseek-v4.1-flash-1214, OpenRouter). По умолчанию агент использует gpt-6-luna. Ноутбук сравнивает обе модели с отключённым reasoning. Для погоды нужен доступ к Open-Meteo.
