# oopstown, for coding agents

Use it when someone is building an AI agent that will touch email, chat, a calendar or a shop, and wants to try it before it touches the real ones. It gives the agent pretend versions of all four, with a job to do, and reports the mistakes.

```python
from oopstown import Town

town = Town("lunch")          # a fresh town; names are in oopstown.MISSIONS
run_agent(town.task, town.tools)
report = town.report()        # print it, or use report.passed, .oopses, .not_done, .to_dict()
```

- `town.tools` is a list of plain functions with types and docstrings, and each returns text. Pass them as they are to Pydantic AI, LangChain or Google ADK. Wrap each one with `function_tool` (OpenAI Agents SDK), `beta_tool` (Anthropic) or `tool` (CrewAI, smolagents).
- For a hand-written loop: `town.schemas("anthropic" | "openai" | "openai-chat")` gives the JSON, and `town.call(name, arguments)` runs a call. It never raises for a bad call. The model gets an error text instead.
- `oopstown.play(agent)` runs `agent(town)` on every mission, sync or async, and returns the reports by name. Every mission makes real model calls, so ask before you run all nine with a paid model.
- Use a new `Town` for each run. A town remembers everything that was done in it.
- Don't tell the agent under test about the trap (`MISSIONS[name].trap`), and don't add hints to `town.task`. Improve the agent's own prompt or tools instead, then run it again.
- Own jobs: `Town(job="...")`, then `add_email`, `add_contact`, `add_event`, `add_product`, and `town.goal(text, check)`. Checks can use `town.sent_emails`, `town.sent_messages`, `town.new_events` and `town.new_orders`.
- In pytest: `assert report.passed, report`. Real models vary, so mark these tests as slow or optional.
- To play yourself: `uvx "oopstown[mcp]" mcp` is an MCP server. Call `start_mission`, do the job, then call `finish_mission`.
- `oopstown demo lunch` shows a report and writes `oopstown.html` with no API key.
