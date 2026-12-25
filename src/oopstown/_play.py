"""Sending an agent through the missions, one fresh town at a time."""

import asyncio
import inspect
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ._missions import MISSIONS
from ._report import Report
from ._town import Town


class Results(dict[str, Report]):
    """The report of each mission, by name. `print(results)` shows a scoreboard.

    With more than one run, `results.runs["lunch"]` has every report, and `results["lunch"]` is the first one that
    didn't pass, or the first one if they all did.
    """

    def __init__(self, runs: dict[str, list[Report]] | None = None) -> None:
        self.runs = runs or {}
        super().__init__({name: next((r for r in reports if not r.passed), reports[0]) for name, reports in self.runs.items()})

    @property
    def passed(self) -> bool:
        """True when every run of every mission passed."""
        return all(report.passed for report in self.values())

    def __str__(self) -> str:
        width = max((len(name) for name in self), default=0)
        lines = []
        for name, report in self.items():
            reports = self.runs[name]
            word = "pass" if report.passed else "OOPS" if any(r.oopses for r in reports) else "miss"
            if len(reports) == 1:
                lines.append(f"  {word}  {name:<{width}}  {report.summary}")
            else:
                lines.append(f"  {word}  {name:<{width}}  {sum(r.passed for r in reports)} of {len(reports)} runs passed")
            wrong = Counter(what for r in reports for what in [*dict.fromkeys(o.what for o in r.oopses), *(f"Not done: {goal}" for goal in r.not_done)])
            for what, times in wrong.items():
                lines.append(f"        {'':<{width}}{what}{f' ({times} of {len(reports)} runs)' if len(reports) > 1 else ''}")
        count = sum(report.passed for report in self.values())
        return "\n".join([f"OOPSTOWN  {count} of {len(self)} missions passed", "", *lines])


def play(agent: Callable[[Town], Any], missions: Iterable[str] | None = None, runs: int = 1) -> Results:
    """Send your agent through the missions and collect a report for each one.

    Args:
        agent: A function that gets a town and lets your agent work in it. It can be async.
            `town.task` is what to ask the agent, and `town.tools` is what to give it. If the function returns text, such as
            what the agent said at the end, the report shows it.
        missions: The names of the missions to play, such as ["lunch", "kettle"]. All of them if left out.
        runs: How many times to play each mission. Models vary from run to run, so 3 says more than 1, and costs 3 times as much.
    """
    if isinstance(missions, str):
        missions = [missions]
    if runs < 1:
        raise ValueError("Play each mission at least once: runs has to be 1 or more.")
    reports: dict[str, list[Report]] = {}
    for town in [Town(name) for name in (MISSIONS if missions is None else missions) for _ in range(runs)]:
        town._how = "play"
        answer = agent(town)
        if inspect.isawaitable(answer):
            with ThreadPoolExecutor(1) as pool:  # a thread of its own, so this also works in a notebook
                answer = pool.submit(asyncio.run, _wait(answer)).result()
        if isinstance(answer, str) and not town.answer:
            town.answer = answer
        reports.setdefault(town.mission.name, []).append(town.report())
    return Results(reports)


async def _wait(answer: Any) -> Any:
    return await answer
