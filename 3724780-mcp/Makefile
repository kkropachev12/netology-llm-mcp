PYTHON ?= python3
.DEFAULT_GOAL := mcp
.PHONY: setup mcp mcp_stdio mcp_http inspector agent test

setup:
	$(PYTHON) -m pip install -r requirements.txt

mcp:
	$(PYTHON) mcp_server.py

mcp_stdio:
	$(PYTHON) mcp_server.py --transport stdio

mcp_http:
	$(PYTHON) mcp_server.py --transport streamable-http

inspector:
	npx @modelcontextprotocol/inspector

agent:
	$(PYTHON) main.py

test:
	$(PYTHON) -m pytest -v tests/test_mcp_e2e.py
