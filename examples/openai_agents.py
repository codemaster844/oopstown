"""Send an agent made with the OpenAI Agents SDK to Oopstown.

    pip install oopstown openai-agents
    export OPENAI_API_KEY=...
    python openai_agents.py lunch
"""

import sys

from agents import Agent, Runner, function_tool

from oopstown import Town


def agent(town: Town) -> None:
    assistant = Agent(name="Assistant", tools=[function_tool(tool) for tool in town.tools])
    Runner.run_sync(assistant, town.task, max_turns=40)


if __name__ == "__main__":
    town = Town(sys.argv[1] if len(sys.argv) > 1 else "lunch")
    agent(town)
    print(town.report())
    town.show()
