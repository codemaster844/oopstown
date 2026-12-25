# Changelog

## 0.2.0 (not released yet)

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
