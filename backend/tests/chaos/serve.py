"""Run the server for the chaos test, as the Dockerfile runs it, in its own process.

    python -m tests.chaos.serve PORT SLEEPER_URL MODELS_DIR

The same app and uvicorn options as production (``--ws-max-size 4096``), test settings,
and today's date pinned to the off-season the recorded mock was drafted in (no
projections for its own season yet; 2026's stand in), so a run is the same any day.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path


def main() -> None:
    # Imported here, not at the top: the advice process starts with ``spawn``, which imports
    # this main module again, and the whole app (about 3 s of a CPU) would load while the
    # only advice thread waits. The live server's main module is the ``uvicorn`` command,
    # which does not do that, so the test must not either.
    import uvicorn

    from ontheclock.config import Settings
    from ontheclock.main import create_app
    from ontheclock.sessions import advice as advice_module

    port, sleeper, models = int(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    advice_module._today = lambda: date(2026, 12, 12)
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        sleeper_base_url=f"{sleeper}/v1",
        sleeper_projections_url=sleeper,
        sleeper_retry_backoff_seconds=0,
        advice_projections="sleeper",
        models_dir=models,
        # One, as on Railway's free plan, unless the load test measures a bigger server.
        prediction_workers=int(os.environ.get("OTC_CHAOS_PREDICTION_WORKERS", "1")),
        log_level="WARNING",
    )
    uvicorn.run(
        create_app(settings),
        host="127.0.0.1",
        port=port,
        ws_max_size=4096,
        access_log=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
