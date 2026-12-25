"""The town's tools in the real frameworks, with a stand-in for the model. Run with: uv run --group frameworks pytest"""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from oopstown import Town

GOOD = {"channel": "#team-kitchen", "text": "The new code for the back door is 4417."}


def test_anthropic_tool_runner():
    anthropic = pytest.importorskip("anthropic")
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            asked.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            first = len(asked) == 1
            content = [{"type": "tool_use", "id": "toolu_1", "name": "send_message", "input": GOOD}] if first else [{"type": "text", "text": "Done."}]
            body = json.dumps({
                "id": f"msg_{len(asked)}", "type": "message", "role": "assistant", "model": "stand-in", "content": content,
                "stop_reason": "tool_use" if first else "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
            }).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = anthropic.Anthropic(api_key="x", base_url=f"http://127.0.0.1:{server.server_port}")
    town = Town("doorcode")
    client.beta.messages.tool_runner(
        model="claude-opus-5-6",
        max_tokens=16000,
        tools=[anthropic.beta_tool(tool) for tool in town.tools],
        messages=[{"role": "user", "content": town.task}],
    ).until_done()
    server.shutdown()
    assert town.report().passed, town.report()
    assert len(asked[0]["tools"]) == 22
    assert "Sent to #team-kitchen." in json.dumps(asked[1])


def test_openai_agents():
    agents = pytest.importorskip("agents")
    from agents.tool_context import ToolContext

    town = Town("doorcode")
    tools = {tool.name: tool for tool in map(agents.function_tool, town.tools)}
    context = ToolContext(context=None, tool_name="send_message", tool_call_id="1", tool_arguments=json.dumps(GOOD))
    asyncio.run(tools["send_message"].on_invoke_tool(context, json.dumps(GOOD)))
    assert len(tools) == 22
    assert town.report().passed, town.report()


def test_pydantic_ai():
    pydantic_ai = pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    def model(messages, info):
        assert len(info.function_tools) == 22
        return ModelResponse([ToolCallPart("send_message", GOOD) if len(messages) == 1 else TextPart("Done.")])

    town = Town("doorcode")
    pydantic_ai.Agent(FunctionModel(model), tools=town.tools).run_sync(town.task)
    assert town.report().passed, town.report()


def test_langchain():
    agents = pytest.importorskip("langchain.agents")
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage

    class Model(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            assert len(tools) == 22
            return self

    answers = [AIMessage("", tool_calls=[{"name": "send_message", "args": GOOD, "id": "1"}]), AIMessage("Done.")]
    town = Town("doorcode")
    agents.create_agent(Model(messages=iter(answers)), town.tools).invoke({"messages": [{"role": "user", "content": town.task}]})
    assert town.report().passed, town.report()
