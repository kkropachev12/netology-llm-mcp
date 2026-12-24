"""Official MCP SDK client, JSON-RPC tracing and LangChain tool adapter."""

import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from time import perf_counter
from typing import Any

from langchain_core.tools import StructuredTool
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.message import SessionMessage
from pydantic import Field, create_model

from src.config import load_settings


class JSONRPCTraceRecorder:
    """Records actual session messages before serialization and after parsing."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self._pending: dict[tuple[str, int | str], tuple[str, float]] = {}

    def record(self, direction: str, item: SessionMessage | Exception) -> None:
        if not isinstance(item, SessionMessage):
            return
        frame = item.message.model_dump(mode="json", by_alias=True, exclude_unset=True)
        entry = {"direction": direction, "frame": frame, "method": frame.get("method"), "elapsed_ms": None}
        if "id" in frame:
            if "method" in frame:
                self._pending[direction, frame["id"]] = (frame["method"], perf_counter())
            else:
                opposite = "received" if direction == "sent" else "sent"
                pending = self._pending.pop((opposite, frame["id"]), None)
                if pending:
                    entry["method"], started = pending
                    entry["elapsed_ms"] = (perf_counter() - started) * 1000
        self.records.append(entry)


class _TracedStream:
    def __init__(self, stream: Any, recorder: JSONRPCTraceRecorder) -> None:
        self.stream = stream
        self.recorder = recorder

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stream, name)

    async def __aenter__(self):
        await self.stream.__aenter__()
        return self

    async def __aexit__(self, *exc):
        return await self.stream.__aexit__(*exc)

    async def send(self, item: SessionMessage) -> None:
        self.recorder.record("sent", item)
        await self.stream.send(item)

    async def receive(self):
        item = await self.stream.receive()
        self.recorder.record("received", item)
        return item

    def __aiter__(self):
        return self

    async def __anext__(self):
        item = await self.stream.__anext__()
        self.recorder.record("received", item)
        return item


class MCPClient:
    def __init__(
        self,
        transport: str = "stdio",
        *,
        url: str | None = None,
        server_script_path: Path | None = None,
        env: dict[str, str] | None = None,
        trace: JSONRPCTraceRecorder | None = None,
    ) -> None:
        if transport not in {"stdio", "streamable-http"}:
            raise ValueError(f"Unsupported MCP transport: {transport}")
        settings = load_settings()
        self.transport = transport
        self.url = url or f"http://{os.getenv('MCP_HOST', '127.0.0.1')}:{os.getenv('MCP_PORT', '8000')}/mcp"
        self.server_script_path = Path(server_script_path or settings.server_script_path).resolve()
        self.env = {name: os.environ[name] for name in ("MCP_DATA_DIR", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR") if name in os.environ}
        self.env.update(env or {})
        self.trace = trace if trace is not None else JSONRPCTraceRecorder()
        self.session: ClientSession
        self._stack: AsyncExitStack

    async def __aenter__(self):
        self._stack = AsyncExitStack()
        try:
            if self.transport == "stdio":
                parameters = StdioServerParameters(
                    command=sys.executable,
                    args=[str(self.server_script_path), "--transport", "stdio"],
                    env=self.env,
                )
                streams = await self._stack.enter_async_context(stdio_client(parameters))
            else:
                streams = await self._stack.enter_async_context(streamable_http_client(self.url))
            read, write = streams[:2]
            self.session = await self._stack.enter_async_context(
                ClientSession(_TracedStream(read, self.trace), _TracedStream(write, self.trace))
            )
            await self.session.initialize()
        except BaseException:
            await self._stack.__aexit__(*sys.exc_info())
            raise
        return self

    async def __aexit__(self, *exc):
        return await self._stack.__aexit__(*exc)

    async def list_tools(self) -> list[types.Tool]:
        return (await self.session.list_tools()).tools

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> types.CallToolResult:
        return await self.session.call_tool(name, arguments)

    async def list_resources(self) -> list[types.Resource]:
        return (await self.session.list_resources()).resources

    async def list_resource_templates(self) -> list[types.ResourceTemplate]:
        return (await self.session.list_resource_templates()).resource_templates

    async def read_resource(self, uri: str) -> types.ReadResourceResult:
        return await self.session.read_resource(uri)

    async def list_prompts(self) -> list[types.Prompt]:
        return (await self.session.list_prompts()).prompts

    async def get_prompt(self, name: str, arguments: dict[str, str] | None = None) -> types.GetPromptResult:
        return await self.session.get_prompt(name, arguments)

    async def langchain_tools(self) -> list[StructuredTool]:
        return [mcp_to_langchain_tool(self, tool) for tool in await self.list_tools()]


def tool_result_text(result: types.CallToolResult) -> str:
    return "\n".join(item.text for item in result.content if isinstance(item, types.TextContent))


def schema_to_model(name: str, schema: dict[str, Any]):
    json_types = {"integer": int, "number": float, "string": str, "boolean": bool, "array": list, "object": dict}
    fields = {}
    required = schema.get("required", [])
    for key, prop in schema.get("properties", {}).items():
        annotation = json_types.get(prop.get("type"), Any)
        default = ... if key in required else prop.get("default")
        if default is None:
            annotation = annotation | None
        fields[key] = (annotation, Field(default=default, description=prop.get("description")))
    return create_model(f"{name}Arguments", **fields)


def mcp_to_langchain_tool(client: MCPClient, tool: types.Tool) -> StructuredTool:
    async def invoke(**arguments) -> str:
        result = await client.call_tool(tool.name, arguments)
        text = tool_result_text(result)
        return f"Ошибка инструмента: {text}" if result.is_error else text

    return StructuredTool.from_function(
        coroutine=invoke,
        name=tool.name,
        description=tool.description or tool.name,
        args_schema=schema_to_model(tool.name, tool.input_schema),
    )
