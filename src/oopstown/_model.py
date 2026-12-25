"""A small agent for people who haven't built one yet: a model, the town's tools, and a loop."""

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from ._report import most_repeated
from ._town import Town

# Where each service listens, and which environment variable holds its key.
SERVICES = {
    "ollama": ("http://localhost:11434", ""),
    "lmstudio": ("http://localhost:1234/v1", ""),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
}

# A cheap model to start with, for people who have a key. Prices of December 2026: at most $0.30 for a million tokens read.
STARTERS = {
    "GEMINI_API_KEY": "gemini/gemini-3.5-flash-lite",
    "OPENAI_API_KEY": "openai/gpt-6-luna",
    "ANTHROPIC_API_KEY": "anthropic/claude-haiku-5-5",
}

BUSY = (429, 502, 503, 504, 529)  # the service is there, but not right now
WAITS = (5, 15, 30)  # seconds before trying again, if a busy service doesn't say how long
LONGEST_WAIT = 90

# The most tokens for one step in Ollama. Without a limit, a real small model kept going for more than 8 minutes on one step
# and never came out of it. A step needs a few hundred.
MOST_TOKENS, MOST_TOKENS_THINKING = 1500, 8000

IN_CIRCLES = 6  # stop after doing the same thing with the same result this many times, because every turn costs money

Call = tuple[str, Any, dict[str, Any]]  # the tool, its arguments, and the item to send back once it has the result


def local_models() -> list[str]:
    """The models that are ready on this computer, written the way `SimpleAgent` wants them."""
    found = []
    for service, path, group, name in (("ollama", "/api/tags", "models", "name"), ("lmstudio", "/models", "data", "id")):
        try:
            with urllib.request.urlopen(SERVICES[service][0] + path, timeout=2) as response:
                found += [f"{service}/{model[name]}" for model in json.load(response)[group]]
        except (OSError, ValueError, KeyError, TypeError):
            continue  # that one isn't running
    return [model for model in found if "embed" not in model.lower()]


def _guess(model: str) -> str:
    """The way to write a model whose service was left out, or nothing if it could be anything."""
    name = model.lower()
    services = {"gpt": "openai", "claude": "anthropic", "gemini": "gemini"}
    service = next((service for start, service in services.items() if name.startswith(start)), "ollama" if ":" in name and "/" not in name else "")
    return f" Did you mean {service}/{model}?" if service else ""


class ModelError(RuntimeError):
    """The model couldn't be reached, or it refused the request. The message says what to do."""


class SimpleAgent:
    """An agent you can send to the town when you don't have your own yet.

        SimpleAgent("ollama/qwen3.5:4b")(town)

    Args:
        model: The service and the model, such as "ollama/qwen3.5:4b", "gemini/<model>", "openai/<model>" or "anthropic/<model>".
            With `url`, only the name of the model.
        prompt: Your own instructions for the agent. This is the part to improve when something goes wrong.
        url: The address of any other service that speaks the Chat Completions format, such as "http://localhost:8080/v1".
            If it needs a key, put that in OOPSTOWN_API_KEY. Your keys for other services are never sent there.
        max_turns: How many times to ask the model for a next step before giving up. It stops sooner if the model goes round in circles.
        options: Anything else to send with each request, such as {"temperature": 0}. Models in Ollama don't think
            before each step, because that is slow on most computers. {"think": True} lets them.
    """

    def __init__(self, model: str, prompt: str = "", *, url: str = "", max_turns: int = 40, options: dict[str, Any] | None = None) -> None:
        self.prompt, self.max_turns, self.options = prompt, max_turns, options or {}
        self.tokens_in = self.tokens_out = 0
        self.answer = ""  # the last thing the model said
        self.stopped_early = False
        self._answered = self._cut_off = False
        self.on_step: Callable[[Town], None] = lambda town: None
        self.on_wait: Callable[[int], None] = lambda seconds: None  # the service is busy, and it tries again after this
        service, _, name = model.partition("/")
        if url:
            self.service, self.model, self.url, variable = "", model, url.rstrip("/"), "OOPSTOWN_API_KEY"
        elif service == "anthropic" and name:
            self.service, self.model, self.url, variable = service, name, "", ""
        elif service in SERVICES and name:
            self.service, self.model, (self.url, variable) = service, name, SERVICES[service]
        else:
            names = ", ".join([*SERVICES, "anthropic"])
            raise ValueError(f"Write the model as service/model, such as ollama/qwen3.5:4b.{_guess(model)} The services are: {names}. For any other one, give its address as well.")
        self.key = os.environ.get(variable, "") if variable else ""
        if variable and not url and not self.key:
            raise ModelError(f"{service} needs a key. Put it in the environment variable {variable}.")

    def __call__(self, town: Town) -> None:
        """Let the model work in the town until it says it's done."""
        self.answer, self.stopped_early = "", False
        try:
            self._claude(town) if self.service == "anthropic" else self._loop(town)
        finally:
            town.answer = self.answer
            if town.steps:
                town._count("simple_agent")

    def _loop(self, town: Town) -> None:
        ask = {"ollama": self._ask_ollama, "openai": self._ask_openai}.get(self.service, self._ask_chat)
        history: list[dict[str, Any]] = []
        for _ in range(self.max_turns):
            try:
                calls = ask(town, history)
            except (KeyError, IndexError, TypeError, AttributeError) as error:
                raise ModelError(f"{self.url} sent an answer that isn't in the usual format ({error!r}).") from None
            if not calls:
                self.stopped_early = self._cut_off
                return
            for name, arguments, item in calls:
                history.append({**item, "output" if self.service == "openai" else "content": town.call(name, arguments)})
                self.on_step(town)
            if len(most_repeated(town)) >= IN_CIRCLES:
                break
        self.stopped_early = True

    # Each of these sends the history, adds the reply to it, and returns the tools the model asked for.

    def _ask_chat(self, town: Town, history: list[dict[str, Any]]) -> list[Call]:
        """The Chat Completions format, which most services copy."""
        start = [{"role": "system", "content": self.prompt}] if self.prompt else []
        messages = [*start, {"role": "user", "content": town.task}, *history]
        tools = town.schemas("openai-chat")
        if self.service == "gemini":  # Google has refused this one in the past, and the town checks the arguments itself anyway
            for tool in tools:
                del tool["function"]["parameters"]["additionalProperties"]
        reply = self._post("/chat/completions", {"model": self.model, "messages": messages, "tools": tools})
        self._count(reply.get("usage"), "prompt_tokens", "completion_tokens")
        message = reply["choices"][0]["message"]
        history.append(message)
        self.answer = message.get("content") or self.answer
        return [
            (c["function"]["name"], c["function"].get("arguments"), {"role": "tool", "tool_call_id": c.get("id", "")})
            for c in message.get("tool_calls") or []
        ]

    def _ask_ollama(self, town: Town, history: list[dict[str, Any]]) -> list[Call]:
        """Ollama's own format. The other one can't ask for enough room, and then Ollama silently forgets the start of the job."""
        start = [{"role": "system", "content": self.prompt}] if self.prompt else []
        messages = [*start, {"role": "user", "content": town.task}, *history]
        room = {"num_ctx": 16384, "num_predict": MOST_TOKENS_THINKING if self.options.get("think") else MOST_TOKENS}
        body = {"model": self.model, "messages": messages, "tools": town.schemas("openai-chat"), "stream": False, "think": False, "options": room}
        reply = self._post("/api/chat", body)
        self._count(reply, "prompt_eval_count", "eval_count")
        message = reply["message"]
        history.append(message)
        self.answer = message.get("content") or self.answer
        self._cut_off = reply.get("done_reason") == "length"
        return [
            (c["function"]["name"], c["function"].get("arguments"), {"role": "tool", "tool_name": c["function"]["name"]})
            for c in message.get("tool_calls") or []
        ]

    def _ask_openai(self, town: Town, history: list[dict[str, Any]]) -> list[Call]:
        """OpenAI's Responses format. Its newer models don't take tools in the older one."""
        body: dict[str, Any] = {"model": self.model, "input": [{"role": "user", "content": town.task}, *history], "tools": town.schemas("openai")}
        if self.prompt:
            body["instructions"] = self.prompt
        reply = self._post("/responses", body)
        self._count(reply.get("usage"), "input_tokens", "output_tokens")
        history += reply["output"]
        said = [part["text"] for item in reply["output"] if item["type"] == "message" for part in item["content"] if part["type"] == "output_text"]
        self.answer = "\n".join(said) or self.answer
        return [
            (item["name"], item["arguments"], {"type": "function_call_output", "call_id": item["call_id"]})
            for item in reply["output"]
            if item["type"] == "function_call"
        ]

    def _count(self, usage: dict[str, Any] | None, tokens_in: str, tokens_out: str) -> None:
        self.tokens_in += (usage or {}).get(tokens_in) or 0
        self.tokens_out += (usage or {}).get(tokens_out) or 0

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        for key, value in self.options.items():
            body[key] = body[key] | value if isinstance(value, dict) and isinstance(body.get(key), dict) else value
        headers = {"content-type": "application/json", "user-agent": "oopstown"}
        if self.key:
            headers["authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(self.url + path, json.dumps(body).encode(), headers)
        for wait in (*WAITS, None):
            try:
                with urllib.request.urlopen(request, timeout=900) as response:  # a big model on a small computer can take minutes
                    reply = json.load(response)
                self._answered = True
                return reply
            except urllib.error.HTTPError as error:
                text = _message(error.read().decode("utf-8", "replace"))
                asked = _seconds(error.headers.get("retry-after") or "", text)
                out_of_credit = not asked and re.search("quota|credit|billing|balance", text.lower())
                if wait is None or error.code not in BUSY or out_of_credit or (asked or 0) > LONGEST_WAIT:
                    raise ModelError(self._explain(error.code, text[:500])) from None
                wait = asked or wait
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as error:
                if wait is None or not self._answered or isinstance(error, TimeoutError):  # it never worked, or it had 15 minutes
                    raise ModelError(self._unreachable(getattr(error, "reason", error))) from None
            except ValueError:
                raise ModelError(f"{self.url} didn't answer with JSON. Is that the right address?") from None
            self.on_wait(wait)
            time.sleep(wait)
        raise AssertionError  # the last round always returns or raises

    def _explain(self, code: int, text: str) -> str:
        said = f'It said: "{text}"' if text else f"It gave error {code}."
        if self.service == "ollama" and code == 404:
            return f"Ollama doesn't have the model {self.model} yet. Get it with: ollama pull {self.model}"
        if "does not support tools" in text:
            return f"{self.model} can't use tools, so it can't be an agent. Pick a model that can, such as qwen3.5:4b."
        if code in (401, 403) or "valid api key" in text.lower():  # Google says 400
            return f"{'The key was refused.' if self.service or self.key else 'It needs a key. Put it in the environment variable OOPSTOWN_API_KEY.'} {said}"
        if code == 429:
            return f"Too many requests, or the account is out of credit. {said}"
        return f"The model couldn't answer. {said}"

    def _unreachable(self, reason: object) -> str:
        if self.service == "ollama":
            return "Ollama isn't running on this computer. Start it, or get it from https://ollama.com"
        if self.service == "lmstudio":
            return "LM Studio's server isn't running. Open LM Studio, load a model and start the server in its Developer tab."
        return f"Couldn't reach {self.url}: {reason}"

    def _claude(self, town: Town) -> None:
        """Claude, with Anthropic's own package. There is no fallback to another model, because the report is about this one."""
        try:
            import anthropic
        except ImportError:
            raise ModelError(
                "Claude needs the anthropic package. Add it with: uv tool install oopstown --with anthropic\n"
                "Or in your own environment: pip install anthropic"
            ) from None
        extra: dict[str, Any] = {"system": self.prompt} if self.prompt else {}
        try:
            runner = anthropic.Anthropic().beta.messages.tool_runner(
                model=self.model,
                max_tokens=16000,
                max_iterations=self.max_turns,
                tools=[anthropic.beta_tool(tool) for tool in town.tools],
                messages=[{"role": "user", "content": town.task}],
                **extra,
                **self.options,
            )
            message = None
            for message in runner:
                usage = message.usage
                self.tokens_in += usage.input_tokens + (usage.cache_read_input_tokens or 0) + (usage.cache_creation_input_tokens or 0)
                self.tokens_out += usage.output_tokens
                self.answer = "\n".join(part.text for part in message.content if part.type == "text") or self.answer
                self.on_step(town)
                if len(most_repeated(town)) >= IN_CIRCLES:
                    break
            self.stopped_early = message is not None and message.stop_reason == "tool_use"
            if message is not None and message.stop_reason == "refusal":
                self.answer = "The model declined to go on."
        except anthropic.APIStatusError as error:
            raise ModelError(self._explain(error.status_code, error.message[:500])) from None
        except anthropic.APIConnectionError:
            raise ModelError("Couldn't reach Claude. Check your internet connection.") from None
        except (anthropic.AnthropicError, TypeError) as error:
            raise ModelError(f"Couldn't sign in to Claude. Put your key in the environment variable ANTHROPIC_API_KEY. ({str(error)[:200]})") from None


def _message(text: str) -> str:
    """What a service says about an error, without the JSON around it."""
    try:
        found = json.loads(text)
        found = (found[0] if isinstance(found, list) else found)["error"]  # Google puts it in a list
        text = found["message"] if isinstance(found, dict) else str(found)
    except (ValueError, KeyError, IndexError, TypeError):
        pass
    return text.strip()


def _seconds(header: str, text: str) -> int:
    """How long the service asks to wait, or 0 if it doesn't say."""
    if found := re.fullmatch(r"(\d+)(\.\d+)?", header.strip()):
        return int(found[1]) + 1
    if found := re.search(r"(?:retry|try again) in (?:(\d+)h)?(?:(\d+)m(?!s))?(?:(\d+)(?:\.\d+)?s)?", text):
        hours, minutes, seconds = (int(part or 0) for part in found.groups())
        return hours * 3600 + minutes * 60 + seconds + 1 if any(found.groups()) else 0
    return 0
