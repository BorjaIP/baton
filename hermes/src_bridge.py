"""The plugin's view of the library, whether baton is installed or only checked out."""

from __future__ import annotations

import sys
from pathlib import Path

try:
    from baton.agents import Acpx
    from baton.handoff import Brief, SessionArchive
    from baton.runs import Runner, RunStore
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
    from baton.agents import Acpx
    from baton.handoff import Brief, SessionArchive
    from baton.runs import Runner, RunStore
