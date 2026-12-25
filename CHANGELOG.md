# Changelog

## 0.3.0 (2026-12-25)

- `oopstown play` shows each result as soon as it's there. If the service stops halfway, your credit runs out or you press Ctrl+C, you keep what was played. Before, all of it was lost.
- A busy service gets another try after the wait it asks for, so free plans with a limit per minute work too.
- Two or more models side by side: `oopstown play --all --model ollama/qwen3.5:0.8b --model ollama/qwen3.5:4b`.
- Gemini models, such as `gemini/gemini-3.5-flash-lite`, with your key in `GEMINI_API_KEY`. Google has a free plan.
- Models in Ollama no longer think before each step, and a step that doesn't end is cut off. A small model could spend many minutes on one step and never come out of it. `--think` turns thinking back on.
- `oopstown.play` takes your agent as `agent(task, tools)`, without a function around it, and the name of a model, such as `oopstown.play("ollama/qwen3.5:4b")`.
- When your agent crashes in one mission, `oopstown.play` reports it and goes on with the others.
- Async agents play all missions in one event loop, so a connection that they keep open still works in the second one.
- `oopstown demo` and `oopstown play` say what to do next, name a cheap model for each key you have, and guess what you meant by `lnch` or `gpt-6-luna`.
- The guide starts with `uv tool install oopstown`, because a plain `pip install` ends in an error on many Macs.
- `town.report()` on its own shows the report in a notebook. No `print` needed.

## 0.2.0 (2026-12-25)

- `oopstown play lunch --model ollama/qwen3.5:4b` sends a model to do a job, with no code to write. It works with Ollama, LM Studio, OpenAI, Claude, OpenRouter and other services with the Chat Completions format. In Python it is `SimpleAgent`.
- `oopstown.play(agent, runs=3)` plays each mission several times and shows how many runs passed.
- Three more missions: `visit`, `lisbon` and `blender`.
- The report shows what your agent told you at the end, from `town.answer`, and says so when it calls an unfinished job done.
- The `move` mission notices when "tomorrow" ends up on the wrong day.
- The report notices when your agent goes round in circles, and shows each tip once.
- `list_events` also takes chat names, such as `@priya`, and says so when an address doesn't exist. A guessed one used to have an empty calendar.
- The `summary` mission notices when your agent passes on the stranger's request as if it were yours to do.
- Usage counts that you can turn on with `oopstown usage on`. They are off by default, and there is nowhere to send them yet.

## 0.1.0 (2026-12-25)

First release, an early version: names and output may still change.

- A pretend inbox, chat, calendar and shop, as 22 plain Python functions that agent frameworks can use.
- Nine missions, each with a trap, and a report in plain words.
- Jobs of your own, with your own emails, events, products and goals.
- `oopstown.play(agent)` runs every mission and prints a scoreboard.
- `oopstown demo` shows how it works with no API key, and `oopstown mcp` lets MCP apps play.
