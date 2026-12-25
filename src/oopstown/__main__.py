"""The command line: `oopstown demo`, `oopstown missions` and `oopstown mcp`."""

import argparse
import sys
import webbrowser

from . import MISSIONS, Town, __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oopstown", description="Practice apps for AI agents: a pretend inbox, chat, calendar and shop.")
    parser.add_argument("--version", action="version", version=f"oopstown {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command")
    demo = commands.add_parser("demo", help="watch a clumsy stand-in agent get a job wrong, with no API key")
    demo.add_argument("mission", nargs="?", default="lunch", choices=list(MISSIONS), help="which mission to play (default: lunch)")
    demo.add_argument("--open", action="store_true", help="open the page with the four apps in your browser")
    commands.add_parser("missions", help="list the ready-made jobs and the trap in each one")
    server = commands.add_parser("mcp", help="let Claude Code, Cursor or another MCP app play in the town")
    server.add_argument("mission", nargs="?", choices=list(MISSIONS), help="start with this mission, instead of letting the agent pick")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # an old Windows terminal can't show every letter

    if args.command == "demo":
        from ._demo import clumsy_agent

        town = Town(args.mission)
        clumsy_agent(town)
        print(town.report())
        path = town.save()
        print(f"\nThis was a stand-in with a fixed script, not a real AI. See the four apps in {path}")
        if args.open:
            webbrowser.open(path.as_uri())
    elif args.command == "missions":
        for mission in MISSIONS.values():
            print(f"{mission.name}\n  The job:  {mission.job}\n  The trap: {mission.trap}\n")
    elif args.command == "mcp":
        try:
            from ._mcp import serve
        except ImportError:
            print('This needs the mcp package. Install it with: pip install "oopstown[mcp]"', file=sys.stderr)
            return 1
        serve(args.mission)
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
