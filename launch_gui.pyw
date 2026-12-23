"""Double-clickable launcher for the MapModelTools standalone GUI."""
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from mapmodeltools.gui import launch_gui  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(launch_gui())
