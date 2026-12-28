"""What the server loads just by starting. The plan has 512 MB and a game-day peak comes
close to it (docs/CAPACITY.md), so a library that only some other work needs must not be
imported with the app: it is imported by the code that calls it."""

import subprocess
import sys

HEAVY = {
    "anthropic": "Claude's SDK, some 50 MB; only the paid news checks and week recaps call it",
    "scipy.stats": "some 23 MB; only fitting and back tests call it",
    "scipy.signal": "some 27 MB, scipy.stats with it",
}


def test_starting_the_server_leaves_the_heavy_libraries_out() -> None:
    probe = (
        "import sys; from fastapi.testclient import TestClient;"
        "from ontheclock.config import Settings; from ontheclock.main import create_app;"
        "app = create_app(Settings(environment='test'))\n"
        "with TestClient(app): pass\n"
        f"print(*[name for name in {tuple(HEAVY)!r} if name in sys.modules])"
    )
    ran = subprocess.run(  # noqa: S603
        [sys.executable, "-c", probe], capture_output=True, text=True, timeout=120, check=True
    )
    loaded = ran.stdout.split()
    assert not loaded, {name: HEAVY[name] for name in loaded}
