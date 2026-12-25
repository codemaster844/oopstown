"""SimpleAgent and `oopstown play`, against a stand-in service on this machine that plays a fixed script."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from careful import CAREFUL

import oopstown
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


FORMATS = {
    "ollama": (ollama, "/api/chat"),
    "gemini": (chat, "/chat/completions"),
    "lmstudio": (chat, "/chat/completions"),
    "openrouter": (chat, "/chat/completions"),
    "openai": (openai, "/responses"),
}


@pytest.fixture
def serve(monkeypatch):
    """Starts a service that sends these replies in turn (the last one again and again), and returns what it was sent.
    A reply can also be (status, reply)."""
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
                code, reply = reply if isinstance(reply, tuple) else (status, reply)
                data = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
                self.send_response(code)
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
        monkeypatch.setenv("GEMINI_API_KEY", "key-for-gemini")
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
    assert first["key"] == (f"Bearer key-for-{service}" if service[:4] in ("open", "gemi") else None)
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
    assert body["options"] == {"num_ctx": 16384, "num_predict": 1500, "temperature": 0} and body["think"] is False and body["stream"] is False
    SimpleAgent("ollama/m", options={"think": True})(Town("lunch"))
    assert seen[-1]["body"]["think"] is True and seen[-1]["body"]["options"]["num_predict"] == 8000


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
        (["lunhc", "-m", "ollama/m"], "Did you mean lunch?"),
        (["-m", "ollama/m", "--prompt-file", "not-there.txt"], "not-there.txt"),
    ],
)
def test_play_explains_slips(capsys, args, says):
    assert main(["play", *args]) == 2
    assert says in capsys.readouterr().err


# ---- when something goes wrong halfway ----


@pytest.fixture
def waits(monkeypatch):
    """No test really waits. Holds how long it would have been."""
    slept = []
    monkeypatch.setattr(_model.time, "sleep", slept.append)
    return slept


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("Rate limit reached", 5),
        ("You exceeded your current quota, please check your plan and billing details. Please retry in 21.345s.", 22),
        ("Please try again in 120ms.", 5),
        ("Please try again in 1m2s.", 63),
    ],
)
def test_it_waits_for_a_busy_service(serve, waits, text, seconds):
    busy = (429, [{"error": {"code": 429, "message": text}}])  # Google puts it in a list
    seen = serve("gemini", [busy, *script("gemini", CAREFUL["lunch"])])
    agent, town = SimpleAgent("gemini/m"), Town("lunch")
    told = []
    agent.on_wait = told.append
    agent(town)
    assert town.report().passed and waits == told == [seconds]
    assert seen[0] == seen[1] and seen[0]["key"] == "Bearer key-for-gemini"
    assert "additionalProperties" not in json.dumps(seen[0]["body"])


def test_google_gets_its_signatures_back(serve):
    # Without them, Gemini refuses the next step
    first = chat(0, ("list_emails", {}))
    signed = {"google": {"thought_signature": "abc"}}
    first["choices"][0]["message"]["tool_calls"][0]["extra_content"] = signed
    seen = serve("gemini", [first, chat(1, None)])
    SimpleAgent("gemini/m")(Town("lunch"))
    assert seen[1]["body"]["messages"][1]["tool_calls"][0]["extra_content"] == signed


@pytest.mark.parametrize(
    ("status", "text", "tries"),
    [
        (429, "You exceeded your current quota, please check your plan and billing details.", 1),
        (429, "Too many requests. Please try again in 6h12m0s.", 1),
        (400, "Bad request", 1),
        (503, "Overloaded", 4),
    ],
)
def test_it_does_not_wait_for_ever(serve, waits, status, text, tries):
    seen = serve("openai", [{"error": {"message": text}}], status)
    with pytest.raises(ModelError, match=text[:20]):
        SimpleAgent("openai/m")(Town("lunch"))
    assert len(seen) == tries and waits == [5, 15, 30][: tries - 1]


def test_a_lost_connection_is_tried_again_only_if_it_worked_before(serve, waits, monkeypatch):
    serve("ollama", script("ollama", CAREFUL["lunch"]))
    agent, open_ = SimpleAgent("ollama/m"), _model.urllib.request.urlopen
    turn = iter(range(100))

    def shaky(*args, **kwargs):
        if next(turn) == 1:
            raise ConnectionResetError("gone")
        return open_(*args, **kwargs)

    monkeypatch.setattr(_model.urllib.request, "urlopen", shaky)
    town = Town("lunch")
    agent(town)
    assert town.report().passed and waits == [5]


def test_a_refused_google_key(serve):
    serve("gemini", [[{"error": {"code": 400, "message": "Please pass a valid API key"}}]], 400)
    with pytest.raises(ModelError, match="The key was refused"):
        SimpleAgent("gemini/m")(Town("lunch"))


def test_a_model_that_only_thinks_is_cut_off(serve):
    seen = serve("ollama", [{"message": {"role": "assistant", "content": "", "thinking": "Hmm"}, "done_reason": "length"}])
    agent = SimpleAgent("ollama/m")
    agent(Town("lunch"))
    assert agent.stopped_early and len(seen) == 1


OUT_OF_CREDIT = (429, {"error": {"message": "You are out of credit."}})


def test_a_service_that_stops_halfway_does_not_lose_the_rest(serve, capsys):
    replies = [*script("openai", CAREFUL["lunch"]), *script("openai", CAREFUL["kettle"]), openai(0, CLUMSY["beans"][0]), OUT_OF_CREDIT]
    serve("openai", replies)
    assert main(["play", "lunch", "kettle", "beans", "cups", "-m", "openai/m"]) == 2
    said = capsys.readouterr()
    assert "pass  lunch " in said.out and "pass  kettle" in said.out and "beans" not in said.out and "2 of 2 missions passed." in said.out
    assert "out of credit" in said.err and "It played 2 of 4 games." in said.err

    serve("openai", replies)
    results = oopstown.play("openai/m", ["lunch", "kettle", "beans"])
    assert list(results) == ["lunch", "kettle"] and not results.passed and "Not everything was played" in str(results)
    serve("openai", [OUT_OF_CREDIT])
    with pytest.raises(ModelError, match="out of credit"):
        oopstown.play("openai/m", "lunch")


def test_stopping_it_yourself_shows_what_it_has(serve, capsys, monkeypatch):
    serve("ollama", [*script("ollama", CAREFUL["lunch"]) * 2, ollama(0, ("list_emails", {}))])
    real, turns = SimpleAgent.__call__, iter(range(100))

    def stopped(self, town):
        if next(turns) == 3:
            raise KeyboardInterrupt
        real(self, town)

    monkeypatch.setattr(SimpleAgent, "__call__", stopped)
    assert main(["play", "lunch", "kettle", "--runs", "2", "-m", "ollama/m", "-m", "ollama/n"]) == 130
    said = capsys.readouterr()
    assert "2 of 2 runs passed" in said.out and "kettle" in said.out and "OOPSTOWN  ollama/n" not in said.out
    assert "You stopped it. It played 3 of 4 games." in said.err


def test_two_models_side_by_side(serve, capsys):
    serve("ollama", [*script("ollama", CLUMSY["lunch"]), *script("ollama", CLUMSY["kettle"]), *script("ollama", CAREFUL["lunch"]), *script("ollama", CAREFUL["kettle"])])
    assert main(["play", "lunch", "kettle", "-m", "ollama/small", "-m", "ollama/team/big"]) == 1
    out = capsys.readouterr().out
    table = [line.split() for line in out.splitlines()[-6:-2]]
    assert table == [["small", "big"], ["lunch", "OOPS", "pass"], ["kettle", "OOPS", "pass"], ["passed", "0", "of", "2", "2", "of", "2"]], out


@pytest.mark.parametrize(("model", "guess"), [("gpt-6-luna", "openai/gpt-6-luna"), ("claude-haiku-5-5", "anthropic/claude-haiku-5-5"), ("qwen3.5:4b", "ollama/qwen3.5:4b")])
def test_a_model_without_its_service(model, guess):
    with pytest.raises(ValueError, match=f"Did you mean {guess}?"):
        SimpleAgent(model)
