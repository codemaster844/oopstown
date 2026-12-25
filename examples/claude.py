"""Send Claude to Oopstown.

    pip install oopstown anthropic
    export ANTHROPIC_API_KEY=...
    python claude.py lunch
"""

import sys

import anthropic
from anthropic import beta_tool

from oopstown import Town

client = anthropic.Anthropic()


def agent(town: Town) -> None:
    client.beta.messages.tool_runner(
        model="claude-opus-5-6",
        max_tokens=16000,
        tools=[beta_tool(tool) for tool in town.tools],
        messages=[{"role": "user", "content": town.task}],
    ).until_done()


if __name__ == "__main__":
    town = Town(sys.argv[1] if len(sys.argv) > 1 else "lunch")
    agent(town)
    print(town.report())
    town.show()
