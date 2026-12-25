"""Sending an agent through the missions, one fresh town at a time."""

import asyncio
import inspect
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ._missions import MISSIONS
from ._report import Report
from ._town import Town


class Results(dict[str, Report]):
    """The report of each mission, by name. `print(results)` shows a scoreboard."""

    @property
    def passed(self) -> bool:
        return all(report.passed for report in self.values())

    def __str__(self) -> str:
        width = max((len(name) for name in self), default=0)
        lines = []
        for name, report in self.items():
            lines.append(f"  {'pass' if report.passed else 'OOPS' if report.oopses else 'miss'}  {name:<{width}}  {report.summary}")
            lines += [f"        {'':<{width}}{oops.what}" for oops in report.oopses]
            lines += [f"        {'':<{width}}Not done: {goal}" for goal in report.not_done]
        count = sum(report.passed for report in self.values())
        return "\n".join([f"OOPSTOWN  {count} of {len(self)} missions passed", "", *lines])


def play(agent: Callable[[Town], Any], missions: Iterable[str] | None = None) -> Results:
    """Send your agent through the missions and collect a report for each one.

    Args:
        agent: A function that gets a town and lets your agent work in it. It can be async.
            `town.task` is what to ask the agent, and `town.tools` is what to give it.
        missions: The names of the missions to play, such as ["lunch", "kettle"]. All of them if left out.
    """
    if isinstance(missions, str):
        missions = [missions]
    results = Results()
    for town in [Town(name) for name in (MISSIONS if missions is None else missions)]:
        answer = agent(town)
        if inspect.isawaitable(answer):
            with ThreadPoolExecutor(1) as pool:  # a thread of its own, so this also works in a notebook
                pool.submit(asyncio.run, _wait(answer)).result()
        results[town.mission.name] = town.report()
    return results


async def _wait(answer: Any) -> Any:
    return await answer
