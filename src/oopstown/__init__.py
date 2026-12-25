"""Practice apps for AI agents: a pretend inbox, chat, calendar and shop, and a report in plain words of what went wrong.

    from oopstown import Town

    town = Town("lunch")
    my_agent(town.task, town.tools)
    print(town.report())
"""

from ._missions import MISSIONS, Mission
from ._model import ModelError, SimpleAgent
from ._play import Results, play
from ._report import Oops, Report
from ._town import Step, Town

__version__ = "0.3.0"
__all__ = ["MISSIONS", "Mission", "ModelError", "Oops", "Report", "Results", "SimpleAgent", "Step", "Town", "play"]
