"""The command line: `oopstown demo`, `oopstown play`, `oopstown missions`, `oopstown mcp` and `oopstown usage`."""

import argparse
import os
import shutil
import sys
import webbrowser
from pathlib import Path

from . import MISSIONS, ModelError, Report, Results, SimpleAgent, Town, __version__, _usage
from ._missions import no_mission
from ._model import STARTERS, local_models
from ._play import games
from ._report import without_codes

# What to type to get here again. With uvx there is no `oopstown` command afterwards.
ME = "uvx oopstown" if Path(sys.prefix).parent.name.startswith("archive-v") else "oopstown"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oopstown", description="Practice apps for AI agents: a pretend inbox, chat, calendar and shop.", epilog=f"New here? Start with: {ME} demo")
    parser.add_argument("--version", action="version", version=f"oopstown {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command")
    demo = commands.add_parser("demo", help="watch a clumsy stand-in agent get a job wrong, with no API key")
    demo.add_argument("mission", nargs="?", default="lunch", help="which mission to play (default: lunch)")
    demo.add_argument("--open", action="store_true", help="open the page with the four apps in your browser")
    playing = commands.add_parser("play", help="send an AI model to do the jobs, with no code to write")
    playing.add_argument("missions", nargs="*", metavar="mission", help="which missions to play (default: lunch)")
    playing.add_argument("--all", action="store_true", help="play all of them")
    playing.add_argument(
        "-m", "--model", action="append", default=[],
        help="such as ollama/qwen3.5:4b, which is free and runs on your own computer, gemini/..., openai/... or anthropic/.... Give it twice to compare two models",
    )
    playing.add_argument("--url", default="", help="the address of another service that speaks the Chat Completions format, such as http://localhost:8080/v1. If it needs a key, put that in OOPSTOWN_API_KEY")
    playing.add_argument("--prompt", default="", help="your own instructions for the agent")
    playing.add_argument("--prompt-file", type=Path, help="a text file with your own instructions for the agent")
    playing.add_argument("--think", action="store_true", help="let a model in Ollama think before each step, which can take many minutes on a small computer")
    playing.add_argument("--runs", type=int, default=1, help="how many times to play each mission (default: 1)")
    playing.add_argument("--open", action="store_true", help="open the page with the four apps in your browser, after a single game")
    commands.add_parser("missions", help="list the ready-made jobs and the trap in each one")
    server = commands.add_parser("mcp", help="let Claude Code, Cursor or another MCP app play in the town")
    server.add_argument("mission", nargs="?", help="start with this mission, instead of letting the agent pick")
    usage = commands.add_parser("usage", help="see what the usage counts hold, and turn them on or off (they are off unless you turn them on)")
    usage.add_argument("switch", nargs="?", choices=["on", "off"])
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in MISSIONS:
        parser.error(f"{argv[0]} is a mission. To see it: {ME} demo {argv[0]}. To send an AI model: {ME} play {argv[0]}")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # an old Windows terminal can't show every letter

    asked = args.missions if args.command == "play" else [args.mission] if args.command in ("demo", "mcp") and args.mission else []
    for name in asked:
        if name not in MISSIONS and not (args.command == "play" and name == "all"):
            print(no_mission(name), file=sys.stderr)
            return 2

    if args.command == "demo":
        from ._demo import clumsy_agent

        town = Town(args.mission)
        town._how = "demo"
        clumsy_agent(town)
        print(town.report())
        path = town.save()
        print(f"\nThis was a stand-in with a fixed script, not a real AI. See the four apps in {path}")
        print(f"\nNext, send a real one. This shows you how, and it can be free: {ME} play {args.mission}")
        if args.open:
            webbrowser.open(path.as_uri())
    elif args.command == "play":
        return _play(args)
    elif args.command == "missions":
        for mission in MISSIONS.values():
            print(f"{mission.name}\n  The job:  {mission.job}\n  The trap: {mission.trap}\n")
        print(f"See one with: {ME} demo lunch\nSend an AI model with: {ME} play lunch")
    elif args.command == "mcp":
        try:
            from ._mcp import serve
        except ImportError:
            print('This needs the mcp package. Start it with: uvx "oopstown[mcp]" mcp\nOr add it to your own environment: pip install "oopstown[mcp]"', file=sys.stderr)
            return 1
        serve(args.mission)
    elif args.command == "usage":
        return _usage.command([args.switch] if args.switch else [])
    else:
        parser.print_help()
    return 0


def _which_model(mission: str) -> str:
    keys = [model for variable, model in STARTERS.items() if os.environ.get(variable)]
    ready = local_models()
    if ready:
        lines = ["Which model should play? These are ready on your computer:", *(f"  {ME} play {mission} --model {model}" for model in ready[:10])]
    else:
        lines = [
            "Which model should play? A free one that runs on your own computer: get Ollama from https://ollama.com, and then",
            "  ollama pull qwen3.5:4b",
            f"  {ME} play {mission} --model ollama/qwen3.5:4b",
        ]
        if "gemini/" not in "".join(keys):
            lines += [
                "Or a free one online: get a key from https://aistudio.google.com/apikey, put it in GEMINI_API_KEY, and then",
                f"  {ME} play {mission} --model {STARTERS['GEMINI_API_KEY']}",
            ]
    if keys:
        return "\n".join([*lines, "Or with a key you already have:", *(f"  {ME} play {mission} --model {model}" for model in keys)])
    return "\n".join([*lines, "Or use --model openai/..., anthropic/... or openrouter/... with a key of your own."])


def _play(args: argparse.Namespace) -> int:
    names = list(MISSIONS) if args.all or "all" in args.missions else list(dict.fromkeys(args.missions)) or ["lunch"]
    if not args.model:
        print(_which_model(names[0]), file=sys.stderr)
        return 2
    try:
        prompt = args.prompt_file.read_text("utf-8") if args.prompt_file else args.prompt
        agents = {model: SimpleAgent(model, prompt, url=args.url, options={"think": True} if args.think and model.startswith("ollama/") else None) for model in args.model}
        if args.runs < 1:
            raise ValueError("Play each mission at least once: --runs has to be 1 or more.")
    except (ModelError, ValueError, OSError) as error:
        print(without_codes(str(error)), file=sys.stderr)
        return 2
    everything: dict[str, Results] = {}
    code = 0
    for model, agent in agents.items():
        if everything:
            print()
        everything[model], stopped = _play_one(model, agent, names, args)
        code = max(code, stopped or (0 if everything[model].passed else 1))
        if stopped == 130:
            break
    if len(everything) > 1:
        print(f"\n{_side_by_side(everything)}")
    if any(report.oopses for results in everything.values() for reports in results.runs.values() for report in reports):
        print('\nTo try a fix, put it in your own words after --prompt "..." and play again. A very small model may ignore it, and then a bigger one helps more.')
    return code


def _play_one(model: str, agent: SimpleAgent, names: list[str], args: argparse.Namespace) -> tuple[Results, int]:
    """Let one model play everything, and print each result as soon as it's there. Also returns 2 or 130 if it had to stop early."""
    live, count = sys.stderr.isatty(), len(names) * args.runs
    alone = count == 1 and len(args.model) == 1
    runs: dict[str, list[Report]] = {}
    unfinished, shown, played = [], set(), 0

    def progress(text: str) -> None:
        if live:
            print("\r\x1b[K" + without_codes(text)[: shutil.get_terminal_size().columns - 1], end="", file=sys.stderr, flush=True)

    def play(town: Town) -> None:
        game = f"{town.mission.name}, game {played + 1} of {count}"
        progress(f"{game}: waiting for the model")
        agent.on_step = lambda town: progress(f"{game}, step {len(town.steps)}: {town.steps[-1].said if town.steps else ''}")
        agent.on_wait = lambda seconds: progress(f"{game}: the service is busy. Trying again in {seconds} seconds")
        agent(town)

    def show(name: str) -> None:
        progress("")
        if not alone and name not in shown:
            shown.add(name)
            print("\n".join(Results(runs).lines(name, max(map(len, names)))), flush=True)

    if not alone:
        print(f"OOPSTOWN  {model}\n", flush=True)
    problem, code, town = "", 0, None
    try:
        for town in games(play, names, args.runs):
            played += 1
            runs.setdefault(town.mission.name, []).append(town.report())
            if agent.stopped_early:
                unfinished.append(town.mission.name)
            if len(runs[town.mission.name]) == args.runs:
                show(town.mission.name)
    except (ModelError, OSError) as error:
        problem, code = str(error), 2
    except KeyboardInterrupt:
        problem, code = "You stopped it.", 130
    progress("")
    for name in runs:
        show(name)  # one that was stopped halfway
    results = Results(runs, problem)
    if alone and town:
        print(town.report())
    elif runs:
        print(f"\n{results.summary}.")
    if problem:
        left = f" It played {played} of {count} games." if played else ""
        print(without_codes(problem) + left, file=sys.stderr)
    if unfinished:
        print(f"\nIt didn't get to an end by itself, so I stopped it: {', '.join(dict.fromkeys(unfinished))}.")
    if agent.tokens_in:
        print(f"\nThe model read {agent.tokens_in:,} tokens and wrote {agent.tokens_out:,}.")
    if alone and town:
        if args.open:
            town.show()
        else:
            print("To see the four apps in your browser, add --open.")
    return results, code


def _side_by_side(everything: dict[str, Results]) -> str:
    names = list(dict.fromkeys(name for results in everything.values() for name in results))
    table = [["", *(model.rpartition("/")[2] for model in everything)]]
    for name in names:
        table.append([name, *(_cell(results, name) for results in everything.values())])
    table.append(["passed", *(f"{sum(r.passed for r in results.values())} of {len(results)}" for results in everything.values())])
    widths = [max(len(row[i]) for row in table) for i in range(len(table[0]))]
    return "\n".join("  " + "  ".join(f"{cell:<{width}}" for cell, width in zip(row, widths, strict=True)).rstrip() for row in table)


def _cell(results: Results, name: str) -> str:
    reports = results.runs.get(name, [])
    if len(reports) > 1:
        return f"{sum(r.passed for r in reports)} of {len(reports)}"
    return "-" if not reports else "pass" if reports[0].passed else "OOPS" if reports[0].oopses else "miss"


if __name__ == "__main__":
    sys.exit(main())
