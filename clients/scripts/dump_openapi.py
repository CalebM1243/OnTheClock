"""Write the backend's OpenAPI document, the contract the clients' types come from.

Run from ``backend/``:

    uv run python ../clients/scripts/dump_openapi.py ../clients/api/openapi.json

Then ``npm run gen:api`` in ``clients/`` turns it into ``src/core/api.gen.ts``. CI
runs both and fails if either file is out of date, so a change to a response shape
can't reach ``main`` without the clients' types (and their type-check) seeing it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ontheclock.main import create_app


def main() -> None:
    out = Path(sys.argv[1])
    document = create_app().openapi()
    out.write_text(json.dumps(document, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(document['components']['schemas'])} schemas -> {out}")


if __name__ == "__main__":
    main()
