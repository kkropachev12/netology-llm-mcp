"""ChatOpenAI tool-calling loop shared by the MCP and direct agents."""

from contextlib import asynccontextmanager
from time import perf_counter
from typing import Any, Sequence

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langchain_openai import ChatOpenAI

from src.config import OPENAI_MODEL, OPENROUTER_MODEL, Settings, load_settings
from src.mcp_client import JSONRPCTraceRecorder, MCPClient
from src.middleware import AgentContext, AgentMiddleware, AgentResponse, InputFilterMiddleware, LoggingMiddleware, mask_sensitive

SYSTEM_PROMPT = (
    "Ты — помощник пользователя. Используй доступные инструменты для вычислений, "
    "погоды и преобразования температур. Учитывай предоставленные ресурсы при составлении советов. "
    "Отвечай на языке пользователя."
)


class _AgentRunner:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        middleware: Sequence[AgentMiddleware] | None = None,
        system_prompt: str = SYSTEM_PROMPT,
    ) -> None:
        self.settings = settings or load_settings()
        self.middleware = list(middleware) if middleware is not None else [InputFilterMiddleware(), LoggingMiddleware()]
        self.system_prompt = system_prompt

    def _model(self) -> ChatOpenAI:
        if not self.settings.api_key:
            raise ValueError(f"{self.settings.api_key_env} is required to invoke the agent.")
        options = {}
        if self.settings.model == OPENAI_MODEL:
            options["reasoning_effort"] = "none"
            # With tools, LangChain otherwise selects Responses API for GPT-6.
            options["use_responses_api"] = False
        elif self.settings.model == OPENROUTER_MODEL:
            options["extra_body"] = {"reasoning": {"enabled": False}}
        return ChatOpenAI(
            model=self.settings.model,
            api_key=self.settings.api_key,
            base_url=self.settings.base_url,
            temperature=0,
            **options,
        )

    @asynccontextmanager
    async def _prepare(self, context: AgentContext):
        raise NotImplementedError
        yield

    async def ainvoke(self, user_input: str) -> AgentResponse:
        context = AgentContext(user_input=user_input)
        for middleware in self.middleware:
            await middleware.pre_ainvoke(context)
        if context.blocked:
            answer = "Запрос отклонён фильтром ввода."
        else:
            async with self._prepare(context) as (tools, system_prompt):
                answer = await self._run_tools(context, tools, system_prompt)
        response = AgentResponse(
            answer=mask_sensitive(answer),
            tools_called=context.tools_called,
            resources=context.resources,
            latency_ms=(perf_counter() - context.started_at) * 1000,
            token_usage=context.token_usage,
            filter_decisions=context.filter_decisions,
            blocked=context.blocked,
        )
        for middleware in reversed(self.middleware):
            await middleware.post_ainvoke(context, response)
        return response

    async def _run_tools(self, context: AgentContext, tools: list[StructuredTool], system_prompt: str) -> str:
        model = self._model().bind_tools(tools)
        by_name = {tool.name: tool for tool in tools}
        messages = [SystemMessage(content=system_prompt), HumanMessage(content=context.user_input)]
        for _ in range(10):
            reply: AIMessage = await model.ainvoke(messages)
            usage = reply.usage_metadata or {}
            for target, source in (("prompt_tokens", "input_tokens"), ("completion_tokens", "output_tokens"), ("total_tokens", "total_tokens")):
                context.token_usage[target] += usage.get(source, 0)
            context.token_usage["reasoning_tokens"] += usage.get("output_token_details", {}).get("reasoning", 0)
            messages.append(reply)
            if not reply.tool_calls:
                return reply.text
            for call in reply.tool_calls:
                name, args = call["name"], call["args"]
                try:
                    output = await by_name[name].ainvoke(args)
                except (KeyError, ValueError) as exc:
                    output = f"Ошибка инструмента: {mask_sensitive(str(exc))}"
                context.tools_called.append({"name": name, "args": args, "output": output})
                messages.append(ToolMessage(content=str(output), tool_call_id=call["id"], name=name))
        raise RuntimeError("Agent exceeded 10 tool-calling rounds.")


class MCPAgentRunner(_AgentRunner):
    def __init__(
        self,
        transport: str = "stdio",
        *,
        url: str | None = None,
        prompt_name: str | None = None,
        prompt_arguments: dict[str, str] | None = None,
        resource_uris: Sequence[str] = (),
        trace: JSONRPCTraceRecorder | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.transport = transport
        self.url = url
        self.prompt_name = prompt_name
        self.prompt_arguments = prompt_arguments
        self.resource_uris = list(resource_uris)
        self.trace = trace if trace is not None else JSONRPCTraceRecorder()

    @asynccontextmanager
    async def _prepare(self, context: AgentContext):
        async with MCPClient(self.transport, url=self.url, server_script_path=self.settings.server_script_path, trace=self.trace) as client:
            prompt_parts = [self.system_prompt]
            if self.prompt_name:
                prompt = await client.get_prompt(self.prompt_name, self.prompt_arguments)
                prompt_parts.extend(message.content.text for message in prompt.messages if hasattr(message.content, "text"))
            for uri in self.resource_uris:
                resource = await client.read_resource(uri)
                text = "\n".join(content.text for content in resource.contents if hasattr(content, "text"))
                prompt_parts.append(f"Ресурс {uri}\n{text}")
                context.resources.append(uri)
            yield await client.langchain_tools(), "\n\n".join(prompt_parts)


class DirectToolAgentRunner(_AgentRunner):
    @asynccontextmanager
    async def _prepare(self, context: AgentContext):
        from mcp_server import add, convert_temperature, get_weather

        functions = (add, get_weather, convert_temperature)
        tools = [StructuredTool.from_function(coroutine=function) for function in functions]
        yield tools, self.system_prompt
