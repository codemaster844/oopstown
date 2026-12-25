"""Sending an agent through the missions, one fresh town at a time."""

import asyncio
import inspect
import logging
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any

from ._missions import MISSIONS
from ._model import ModelError, SimpleAgent
from ._report import Report, without_codes
from ._town import Town

MOST_LINES = 4  # about one mission on the scoreboard. The report of that game has them all


class Results(dict[str, Report]):
    """The report of each mission, by name. `print(results)` shows a scoreboard.

    With more than one run, `results.runs["lunch"]` has every report, and `results["lunch"]` is the first one that
    didn't pass, or the first one if they all did.
    """

    def __init__(self, runs: dict[str, list[Report]] | None = None, stopped: str = "") -> None:
        self.runs = runs or {}
        self.stopped = stopped  # why the rest wasn't played, if the model couldn't be reached any more
        super().__init__({name: next((r for r in reports if not r.passed), reports[0]) for name, reports in self.runs.items()})

    @property
    def passed(self) -> bool:
        """True when every run of every mission passed."""
        return not self.stopped and all(report.passed for report in self.values())

    @property
    def summary(self) -> str:
        """One line that says how it went."""
        return f"{sum(report.passed for report in self.values())} of {len(self)} missions passed"

    def __str__(self) -> str:
        width = max((len(name) for name in self), default=0)
        lines = [line for name in self for line in self.lines(name, width)]
        return "\n".join([f"OOPSTOWN  {self.summary}", "", *lines, *["", f"Not everything was played. {self.stopped}"] * bool(self.stopped)])

    __repr__ = __str__

    def lines(self, name: str, width: int = 0) -> list[str]:
        """The part of the scoreboard about one mission."""
        report, reports = self[name], self.runs[name]
        word = "pass" if report.passed else "OOPS" if any(r.oopses for r in reports) else "miss"
        if len(reports) == 1:
            lines = [f"  {word}  {name:<{width}}  {report.summary}"]
        else:
            lines = [f"  {word}  {name:<{width}}  {sum(r.passed for r in reports)} of {len(reports)} runs passed"]
        wrong = Counter(what for r in reports for what in _wrong(r, len(reports) > 1))
        shown = wrong.most_common(len(wrong) if len(wrong) <= MOST_LINES + 1 else MOST_LINES)
        for what, times in shown:
            lines.append(f"        {'':<{width}}{what}{f' ({times} of {len(reports)} runs)' if len(reports) > 1 else ''}")
        if len(shown) < len(wrong):
            lines.append(f"        {'':<{width}}And {len(wrong) - len(shown)} more things.")
        return [without_codes(line) for line in lines]


def _wrong(report: Report, with_error: bool) -> list[str]:
    error = [f"Your agent crashed: {report.error}"] if report.error and with_error else []
    return [*dict.fromkeys(oops.what for oops in report.oopses), *error, *(f"Not done: {goal}" for goal in report.not_done)]


def play(agent: Callable[..., Any] | str, missions: Iterable[str] | None = None, runs: int = 1) -> Results:
    """Send your agent through the missions and collect a report for each one.

    Args:
        agent: A function that lets your agent do one job: `agent(task, tools)`, or `agent(town)` with `town.task` and
            `town.tools`. It can be async. If it returns text, such as what the agent said at the end, the report shows it.
            Or the name of a model, such as "ollama/qwen3.5:4b", to play with a SimpleAgent.
        missions: The names of the missions to play, such as ["lunch", "kettle"]. All of them if left out.
        runs: How many times to play each mission. Models vary from run to run, so 3 says more than 1, and costs 3 times as much.

    An agent that crashes in one mission still plays the others. If it can't even start, you get the error itself.
    """
    reports: dict[str, list[Report]] = {}
    stopped = ""
    try:
        for town in games(agent, missions, runs):
            reports.setdefault(town.mission.name, []).append(town.report())
    except ModelError as error:
        if not reports:
            raise
        stopped = str(error)
    return Results(reports, stopped)


def games(agent: Callable[..., Any] | str, missions: Iterable[str] | None = None, runs: int = 1) -> Iterator[Town]:
    """Play every game, and hand over each town as soon as the agent is done in it."""
    if runs < 1:
        raise ValueError("Play each mission at least once: runs has to be 1 or more.")
    names = MISSIONS if missions is None else [missions] if isinstance(missions, str) else missions
    towns = [Town(name) for name in names for _ in range(runs)]
    agent, started = _one_town(agent), False
    with _waiter() as wait:
        for town in towns:
            town._how = "play"
            try:
                answer = agent(town)
                if inspect.isawaitable(answer):
                    answer = wait(answer)
            except ModelError:
                raise  # the next game would only run into the same thing
            except Exception as error:
                if not started and not town.steps:
                    raise  # it doesn't work at all yet
                town._crash = f"{type(error).__name__}: {error}".strip(": \n").splitlines()[0]
                logging.getLogger("oopstown").exception("Your agent crashed in the %s mission.", town.mission.name)
                answer = None
            started = True
            if isinstance(answer, str) and not town.answer:
                town.answer = answer
            yield town


def _one_town(agent: Callable[..., Any] | str) -> Callable[[Town], Any]:
    """The agent as a function that gets a town, however it was written."""
    if isinstance(agent, str):
        return SimpleAgent(agent)
    try:
        parameters = inspect.signature(agent).parameters.values()
    except (TypeError, ValueError):  # some functions written in C don't say
        return agent
    needed = [p for p in parameters if p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    return (lambda town: agent(town.task, town.tools)) if len(needed) == 2 else agent


@contextmanager
def _waiter() -> Iterator[Callable[[Awaitable[Any]], Any]]:
    """Runs async agents in a thread of its own, so this also works in a notebook. All games share one event loop,
    because many packages keep a connection open that only works in the loop it was made in."""

    async def finish(answer: Awaitable[Any]) -> Any:
        return await answer

    with ThreadPoolExecutor(1) as pool:
        runner = asyncio.Runner()  # it makes its loop at the first run, in the thread
        try:
            yield lambda answer: pool.submit(runner.run, finish(answer)).result()
        finally:
            pool.submit(runner.close).result()
