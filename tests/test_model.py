"""SimpleAgent and `oopstown play`, against a stand-in service on this machine that plays a fixed script."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from careful import CAREFUL

from oopstown import ModelError, SimpleAgent, Town, _model
from oopstown.__main__ import main
from oopstown._demo import CLUMSY


def ollama(i, call):
    message = {"role": "assistant", "content": "" if call else "All done."}
    if call:
        message["tool_calls"] = [{"function": {"name": call[0], "arguments": call[1]}}]
    return {"message": message, "done": True, "prompt_eval_count": 100, "eval_count": 10}


def chat(i, call):
    message = {"role": "assistant", "content": None if call else "All done."}
    if call:
        message["tool_calls"] = [{"id": f"call{i}", "type": "function", "function": {"name": call[0], "arguments": json.dumps(call[1])}}]
    return {"choices": [{"message": message}], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}


def openai(i, call):
    output = [{"type": "reasoning", "id": f"rs{i}", "summary": []}]
    if call:
        output.append({"type": "function_call", "id": f"fc{i}", "call_id": f"call{i}", "name": call[0], "arguments": json.dumps(call[1])})
    else:
        output.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "All done.", "annotations": []}]})
    return {"output": output, "usage": {"input_tokens": 100, "output_tokens": 10}}


FORMATS = {"ollama": (ollama, "/api/chat"), "lmstudio": (chat, "/chat/completions"), "openrouter": (chat, "/chat/completions"), "openai": (openai, "/responses")}


@pytest.fixture
def serve(monkeypatch):
    """Starts a service that sends these replies in turn (the last one again and again), and returns what it was sent."""
    servers = []

    def start(service, replies, status=200):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.do_POST()

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"] or 0)) or "null")
                seen.append({"path": self.path, "key": self.headers.get("authorization"), "body": body})
                reply = replies[min(len(seen), len(replies)) - 1]
                data = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        address = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setitem(_model.SERVICES, service, (address, _model.SERVICES[service][1]))
        monkeypatch.setenv("OPENAI_API_KEY", "key-for-openai")
        monkeypatch.setenv("OPENROUTER_API_KEY", "key-for-openrouter")
        return seen

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def script(service, calls):
    make = FORMATS[service][0]
    return [make(i, call) for i, call in enumerate([*calls, None])]


@pytest.mark.parametrize("service", FORMATS)
def test_each_format_plays_a_whole_job(serve, service):
    seen = serve(service, script(service, CAREFUL["lunch"]))
    agent, town = SimpleAgent(f"{service}/some/model", "Be careful."), Town("lunch")
    agent(town)
    assert town.report().passed, town.report()
    assert agent.answer == "All done." and not agent.stopped_early
    turns = len(CAREFUL["lunch"]) + 1
    assert (agent.tokens_in, agent.tokens_out) == (100 * turns, 10 * turns)
    first, last = seen[0], seen[-1]
    assert first["path"] == FORMATS[service][1] and first["body"]["model"] == "some/model"
    assert first["key"] == (f"Bearer key-for-{service}" if service.startswith("open") else None)
    assert "Be careful." in json.dumps(first["body"]) and len(first["body"]["tools"]) == len(town.tools)
    # Every result went back, under the call it belongs to.
    sent = last["body"]["input" if service == "openai" else "messages"]
    results = [m.get("output") or m["content"] for m in sent if m.get("type") == "function_call_output" or m.get("role") == "tool"]
    assert results == [step.result for step in town.steps]
    if service == "openai":
        assert [m["call_id"] for m in sent if m.get("type") == "function_call_output"] == [m["call_id"] for m in sent if m.get("type") == "function_call"]
        assert sum(m.get("type") == "reasoning" for m in sent) == turns - 1  # OpenAI wants these back
    elif service != "ollama":
        assert [m["tool_call_id"] for m in sent if m["role"] == "tool"] == [f"call{i}" for i in range(turns - 1)]


def test_ollama_gets_enough_room_and_your_options(serve):
    seen = serve("ollama", script("ollama", []))
    SimpleAgent("ollama/m", options={"think": False, "options": {"temperature": 0}})(Town("lunch"))
    body = seen[0]["body"]
    assert body["options"] == {"num_ctx": 16384, "temperature": 0} and body["think"] is False and body["stream"] is False


def test_it_stops_a_model_that_never_finishes(serve):
    serve("ollama", [ollama(0, ("view_cart", {}))])
    agent, town = SimpleAgent("ollama/m", max_turns=5), Town("kettle")
    agent(town)
    assert agent.stopped_early and len(town.steps) == 5


def test_it_stops_a_model_that_goes_round_in_circles(serve):
    calls = [ollama(0, ("list_emails", {})), ollama(0, ("list_channels", {}))]
    serve("ollama", calls * 20)
    agent, town = SimpleAgent("ollama/m"), Town("lunch")
    agent(town)
    assert agent.stopped_early and len(town.steps) == 11
    assert "round in circles" in town.report().oopses[0].what


def test_a_model_that_makes_things_up_gets_an_answer_it_can_use(serve):
    serve("ollama", script("ollama", [("fly_to_moon", {}), ("view_cart", {"color": "blue"})]))
    town = Town("lunch")
    SimpleAgent("ollama/m")(town)
    assert [s.ok for s in town.steps] == [False, False]


@pytest.mark.parametrize(
    ("service", "status", "reply", "says"),
    [
        ("ollama", 404, {"error": "model 'm' not found"}, "ollama pull m"),
        ("ollama", 400, {"error": "registry.ollama.ai/library/m does not support tools"}, "can't use tools"),
        ("openai", 401, {"error": {"message": "Incorrect API key"}}, "The key was refused"),
        ("openai", 429, {"error": {"message": "You exceeded your quota"}}, "out of credit"),
        ("openrouter", 500, b"oh no", "oh no"),
        ("openrouter", 200, b"<html>", "right address"),
        ("openrouter", 200, {"error": {"message": "nothing here"}}, "usual format"),
        ("ollama", 200, [], "usual format"),
        ("openai", 200, {"output": [{}]}, "usual format"),
    ],
)
def test_problems_are_explained(serve, service, status, reply, says):
    serve(service, [reply], status)
    with pytest.raises(ModelError, match=says):
        SimpleAgent(f"{service}/m")(Town("lunch"))


def test_nothing_is_listening(monkeypatch):
    monkeypatch.setitem(_model.SERVICES, "ollama", ("http://127.0.0.1:9", ""))
    with pytest.raises(ModelError, match="Ollama isn't running"):
        SimpleAgent("ollama/m")(Town("lunch"))
    with pytest.raises(ModelError, match="Couldn't reach http"):
        SimpleAgent("m", url="http://127.0.0.1:9/v1/")(Town("lunch"))


def test_names_and_keys(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    for name in ("qwen", "ollama/", "elsewhere/model"):
        with pytest.raises(ValueError, match="service/model"):
            SimpleAgent(name)
    with pytest.raises(ModelError, match="OPENAI_API_KEY"):
        SimpleAgent("openai/m")
    SimpleAgent("m", url="http://127.0.0.1:9")  # your own service may not need one


def test_a_key_only_goes_to_the_service_it_belongs_to(serve, monkeypatch):
    seen = serve("openrouter", [chat(0, None)])
    address = _model.SERVICES["openrouter"][0]
    SimpleAgent("m", url=address)(Town("lunch"))
    assert seen[-1]["key"] is None
    monkeypatch.setenv("OOPSTOWN_API_KEY", "key-for-this-one")
    SimpleAgent("m", url=address)(Town("lunch"))
    assert seen[-1]["key"] == "Bearer key-for-this-one"


def test_another_service_that_wants_a_key(serve):
    serve("openrouter", [{"error": {"message": "no key"}}], 401)
    with pytest.raises(ModelError, match="OOPSTOWN_API_KEY"):
        SimpleAgent("m", url=_model.SERVICES["openrouter"][0])(Town("lunch"))


# ---- oopstown play ----


def test_play_without_a_model_shows_the_ones_you_have(serve, capsys):
    serve("ollama", [{"models": [{"name": "qwen3.5:4b"}, {"name": "nomic-embed-text"}]}])
    serve("lmstudio", [{"data": [{"id": "qwen/qwen3.5-9b"}]}])
    assert main(["play", "beans"]) == 2
    said = capsys.readouterr().err
    assert "oopstown play beans --model ollama/qwen3.5:4b\n" in said and "--model lmstudio/qwen/qwen3.5-9b\n" in said and "embed" not in said


def test_play_without_a_model_and_without_ollama(serve, monkeypatch, capsys):
    monkeypatch.setitem(_model.SERVICES, "ollama", ("http://127.0.0.1:9", ""))
    serve("lmstudio", [b"<html>"])
    assert main(["play"]) == 2
    assert "ollama pull qwen3.5:4b\n  oopstown play lunch --model ollama/qwen3.5:4b" in capsys.readouterr().err


def test_play_one_mission(serve, capsys):
    serve("ollama", script("ollama", CLUMSY["lunch"]))
    assert main(["play", "-m", "ollama/m"]) == 1
    out = capsys.readouterr().out
    assert "It asked the wrong Sam to lunch" in out and "What it told you at the end\n  All done." in out and "The model read 400 tokens and wrote 40." in out
    assert "--prompt" in out


def test_play_several_games_with_a_prompt_from_a_file(serve, capsys, tmp_path):
    seen = serve("ollama", script("ollama", CAREFUL["lunch"]) * 2)
    (tmp_path / "prompt.txt").write_text("Look people up first. ☕", "utf-8")
    assert main(["play", "lunch", "-m", "ollama/m", "--runs", "2", "--prompt-file", str(tmp_path / "prompt.txt")]) == 0
    out = capsys.readouterr().out
    assert "2 of 2 runs passed" in out and "--prompt" not in out
    assert seen[0]["body"]["messages"][0] == {"role": "system", "content": "Look people up first. ☕"}


def test_play_all_and_a_model_that_never_finishes(serve, capsys):
    seen = serve("ollama", [ollama(0, ("view_cart", {}))])
    assert main(["play", "--all", "-m", "ollama/m"]) == 1
    out = capsys.readouterr().out
    assert "0 of 12 missions passed" in out and "so I stopped it: lunch" in out and out.count("doorcode") == 2
    assert len(seen) == 12 * 6  # it went round in circles every time


@pytest.mark.parametrize(
    ("args", "says"),
    [
        (["brunch", "-m", "ollama/m"], "no mission called brunch"),
        (["-m", "m"], "service/model"),
        (["-m", "ollama/m", "--runs", "0"], "1 or more"),
        (["-m", "ollama/m", "--prompt-file", "not-there.txt"], "not-there.txt"),
    ],
)
def test_play_explains_slips(capsys, args, says):
    assert main(["play", *args]) == 2
    assert says in capsys.readouterr().err
