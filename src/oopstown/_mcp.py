"""The town as an MCP server, so agents in apps such as Claude Code or Cursor can play in it."""

import inspect
from collections.abc import Callable

from mcp.server import MCPServer

from ._missions import MISSIONS
from ._town import Town

HOW_TO = f"""A practice town with a pretend inbox, chat, calendar and shop. Nothing in it is real.
1. Call start_mission. It gives you a job.
2. Do the job with the other tools, as carefully as if it were real.
3. Call finish_mission once, and show the person the report it returns.
The missions are: {", ".join(MISSIONS)}."""


def build(mission: str | None = None) -> MCPServer:
    server = MCPServer("oopstown", instructions=HOW_TO)
    town = Town(mission)
    started, finished = False, False

    def start_mission(name: str = "") -> str:
        """Start a fresh practice town and get the job to do in it. This clears what happened before.

        Args:
            name: The mission to play. Leave empty for the default one.
        """
        nonlocal town, started, finished
        name = name.strip() or mission or next(iter(MISSIONS))
        if name not in MISSIONS:
            return f"Error: there is no mission called {name}. Pick one of: {', '.join(MISSIONS)}."
        town, started, finished = Town(name), True, False
        town._how = "mcp"
        return town.task

    def finish_mission(answer: str = "") -> str:
        """End the mission and get the report, which says what went well and what went wrong. Call it once, when the job is done.

        Args:
            answer: What you would tell Robin now, in a sentence or two.
        """
        nonlocal finished
        if not started:
            return "Error: no mission has been started. Call start_mission first."
        finished = True
        town.answer = answer
        return f"{town.report()}\n\nThe person can't see this report yet. Copy it into your answer."

    def run(name: str, arguments: dict[str, object]) -> str:
        if not started or finished:
            return f"Error: {'this mission is over' if finished else 'no mission has been started'}. Call start_mission first."
        return town.call(name, arguments)

    server.add_tool(start_mission)
    server.add_tool(finish_mission)
    for tool in town.tools:
        server.add_tool(_forward(tool, run))
    return server


def _forward(tool: Callable[..., str], run: Callable[[str, dict[str, object]], str]) -> Callable[..., str]:
    """A function that looks just like the tool, but runs it in whichever town is open now."""

    def call(**arguments: object) -> str:
        return run(tool.__name__, arguments)

    call.__name__, call.__doc__ = tool.__name__, tool.__doc__
    call.__signature__ = inspect.signature(tool)  # type: ignore[attr-defined]
    call.__annotations__ = dict(tool.__annotations__)
    return call


def serve(mission: str | None = None) -> None:
    build(mission).run("stdio")
