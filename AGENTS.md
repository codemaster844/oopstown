# oopstown, for coding agents

Use it when someone is building an AI agent that will touch email, chat, a calendar or a shop, and wants to try it before it touches the real ones. It gives the agent pretend versions of all four, with a job to do, and reports the mistakes.

```python
from oopstown import Town

town = Town("lunch")          # a fresh town; names are in oopstown.MISSIONS
run_agent(town.task, town.tools)
town.answer = "..."           # optional: the last thing the agent said, which the report then shows
report = town.report()        # print it, or use report.passed, .oopses, .not_done, .to_dict()
```

- `town.tools` is a list of plain functions with types and docstrings, and each returns text. Pass them as they are to Pydantic AI, LangChain or Google ADK. Wrap each one with `function_tool` (OpenAI Agents SDK), `beta_tool` (Anthropic) or `tool` (CrewAI, smolagents).
- For a hand-written loop: `town.schemas("anthropic" | "openai" | "openai-chat")` gives the JSON, and `town.call(name, arguments)` runs a call. It never raises for a bad call. The model gets an error text instead.
- No agent yet: `SimpleAgent("ollama/qwen3.5:4b", prompt="...")` is a model with a loop around it. Call it with a town, or pass it to `oopstown.play`. On the command line that is `oopstown play lunch --model ollama/qwen3.5:4b`. It also takes `gemini/`, `openai/`, `anthropic/`, `openrouter/` and `lmstudio/` models, or any address with `url=`.
- `oopstown.play(agent)` runs `agent(task, tools)` or `agent(town)` on every mission, sync or async, and returns the reports by name. Text that it returns ends up in the report. A crash in one mission is logged and reported, and the others still run. Every mission makes real model calls, so ask before you run all twelve with a paid model. `runs=3` plays each one three times: `results.runs[name]` has every report, and `results[name]` is the first that didn't pass.
- To compare models: `oopstown play --all --model A --model B` prints both scoreboards and a table.
- Use a new `Town` for each run. A town remembers everything that was done in it.
- Don't tell the agent under test about the trap (`MISSIONS[name].trap`), and don't add hints to `town.task`. Improve the agent's own prompt or tools instead, then run it again.
- Own jobs: `Town(job="...")`, then `add_email`, `add_contact`, `add_event`, `add_product`, and `town.goal(text, check)`. Checks can use `town.sent_emails`, `town.sent_messages`, `town.new_events`, `town.new_orders` and `town.answer`.
- In pytest: `assert report.passed, report`. Real models vary, so mark these tests as slow or optional.
- To play yourself: `uvx "oopstown[mcp]" mcp` is an MCP server. Call `start_mission`, do the job, then call `finish_mission`.
- `oopstown usage on` turns on anonymous usage counts. Leave that to the person: it needs their own yes in a terminal.
- `oopstown demo lunch` shows a report and writes `oopstown.html` with no API key.
