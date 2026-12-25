"""The command line: `oopstown demo`, `oopstown play`, `oopstown missions`, `oopstown mcp` and `oopstown usage`."""

import argparse
import shutil
import sys
import webbrowser
from pathlib import Path

from . import MISSIONS, ModelError, SimpleAgent, Town, __version__, _usage, play
from ._model import local_models
from ._report import without_codes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oopstown", description="Practice apps for AI agents: a pretend inbox, chat, calendar and shop.", epilog="New here? Start with: oopstown demo")
    parser.add_argument("--version", action="version", version=f"oopstown {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command")
    demo = commands.add_parser("demo", help="watch a clumsy stand-in agent get a job wrong, with no API key")
    demo.add_argument("mission", nargs="?", default="lunch", choices=list(MISSIONS), help="which mission to play (default: lunch)")
    demo.add_argument("--open", action="store_true", help="open the page with the four apps in your browser")
    playing = commands.add_parser("play", help="send an AI model to do the jobs, with no code to write")
    playing.add_argument("missions", nargs="*", metavar="mission", help="which missions to play (default: lunch)")
    playing.add_argument("--all", action="store_true", help="play all of them")
    playing.add_argument("-m", "--model", help="such as ollama/qwen3.5:4b, which is free and runs on your own computer, openai/... or anthropic/...")
    playing.add_argument("--url", default="", help="the address of another service that speaks the Chat Completions format, such as http://localhost:8080/v1. If it needs a key, put that in OOPSTOWN_API_KEY")
    playing.add_argument("--prompt", default="", help="your own instructions for the agent")
    playing.add_argument("--prompt-file", type=Path, help="a text file with your own instructions for the agent")
    playing.add_argument("--runs", type=int, default=1, help="how many times to play each mission (default: 1)")
    playing.add_argument("--open", action="store_true", help="open the page with the four apps in your browser, after a single game")
    commands.add_parser("missions", help="list the ready-made jobs and the trap in each one")
    server = commands.add_parser("mcp", help="let Claude Code, Cursor or another MCP app play in the town")
    server.add_argument("mission", nargs="?", choices=list(MISSIONS), help="start with this mission, instead of letting the agent pick")
    usage = commands.add_parser("usage", help="see what the usage counts hold, and turn them on or off (they are off unless you turn them on)")
    usage.add_argument("switch", nargs="?", choices=["on", "off"])
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # an old Windows terminal can't show every letter

    if args.command == "demo":
        from ._demo import clumsy_agent

        town = Town(args.mission)
        town._how = "demo"
        clumsy_agent(town)
        print(town.report())
        path = town.save()
        print(f"\nThis was a stand-in with a fixed script, not a real AI. See the four apps in {path}")
        if args.open:
            webbrowser.open(path.as_uri())
    elif args.command == "play":
        return _play(args)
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
    elif args.command == "usage":
        return _usage.command([args.switch] if args.switch else [])
    else:
        parser.print_help()
    return 0



def _which_model(mission: str) -> str:
    ready = local_models()
    if ready:
        lines = ["Which model should play? These are ready on your computer:", *(f"  oopstown play {mission} --model {model}" for model in ready[:10])]
    else:
        lines = [
            "Which model should play? A free one that runs on your own computer: get Ollama from https://ollama.com, and then",
            "  ollama pull qwen3.5:4b",
            f"  oopstown play {mission} --model ollama/qwen3.5:4b",
        ]
    return "\n".join([*lines, "Or use --model openai/..., anthropic/... or openrouter/... with a key of your own."])


def _play(args: argparse.Namespace) -> int:
    names = list(MISSIONS) if args.all else args.missions or ["lunch"]
    unknown = [name for name in names if name not in MISSIONS]
    if unknown:
        print(f"There is no mission called {unknown[0]}. Pick from: {', '.join(MISSIONS)}.", file=sys.stderr)
        return 2
    if not args.model:
        print(_which_model(names[0]), file=sys.stderr)
        return 2
    live = sys.stderr.isatty()

    def progress(text: str) -> None:
        if live:
            print("\r\x1b[K" + without_codes(text)[: shutil.get_terminal_size().columns - 1], end="", file=sys.stderr, flush=True)

    towns, unfinished = [], []

    def agent(town: Town) -> None:
        towns.append(town)
        game = f"{town.mission.name}, game {len(towns)} of {len(names) * args.runs}"
        progress(f"{game}: waiting for the model")
        model.on_step = lambda town: progress(f"{game}, step {len(town.steps)}: {town.steps[-1].said if town.steps else ''}")
        model(town)
        if model.stopped_early:
            unfinished.append(town.mission.name)

    try:
        prompt = args.prompt_file.read_text("utf-8") if args.prompt_file else args.prompt
        model = SimpleAgent(args.model, prompt, url=args.url)
        results = play(agent, names, runs=args.runs)
    except (ModelError, ValueError, OSError) as error:
        progress("")
        print(without_codes(str(error)), file=sys.stderr)
        return 2
    progress("")
    if len(towns) == 1:
        print(towns[0].report())
    else:
        print(results)
    if unfinished:
        print(f"\nIt didn't get to an end by itself, so I stopped it: {', '.join(dict.fromkeys(unfinished))}.")
    print(f"\nThe model read {model.tokens_in:,} tokens and wrote {model.tokens_out:,}.")
    if not results.passed and any(report.oopses for reports in results.runs.values() for report in reports):
        print('To try a fix, put it in your own words after --prompt "..." and play again. A very small model may ignore it, and then a bigger one helps more.')
    if args.open and len(towns) == 1:
        towns[0].show()
    return 0 if results.passed else 1


if __name__ == "__main__":
    sys.exit(main())
