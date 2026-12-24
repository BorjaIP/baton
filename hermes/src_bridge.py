from __future__ import annotations

import os
import shutil
import subprocess
import sys
from importlib import import_module
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parent.parent / "src"
CLI_DIRS = (Path.home() / ".local" / "bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin"))
LOCATE = "import baton.service, pathlib; print(pathlib.Path(baton.__file__).parent.parent)"
MISSING = "the baton library is not installed; run: pipx install git+https://github.com/BorjaIP/baton"


def _cli_library() -> str | None:
    search = os.pathsep.join([os.environ.get("PATH", ""), *map(str, CLI_DIRS)])
    script = shutil.which("baton", path=search)
    if script is None:
        return None
    with open(script, errors="replace") as handle:
        first = handle.readline().strip()
    interpreter = first[2:].strip()
    if not first.startswith("#!") or "python" not in Path(interpreter).name:
        interpreter = str(Path(script).resolve().parent / "python3")
    try:
        found = subprocess.run([interpreter, "-c", LOCATE], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return found.stdout.strip() or None


def _load_service():
    if (CHECKOUT / "baton" / "service.py").is_file():
        sys.path.insert(0, str(CHECKOUT))
    try:
        return import_module("baton.service")
    except ModuleNotFoundError:
        library = _cli_library()
    if library is None:
        raise ImportError(MISSING)
    sys.modules.pop("baton", None)
    sys.path.insert(0, library)
    try:
        return import_module("baton.service")
    finally:
        sys.path.remove(library)


_service = _load_service()
BatonService = _service.BatonService
HandoffError = _service.HandoffError
