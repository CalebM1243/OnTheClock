"""HTTP API routes. Each file here with a ``router`` is served: a new one needs no line
anywhere else. A file may also say:

- ``ROUTERS``: its routers, when it has more than ``router``.
- ``ORDER``: files are taken by ``(ORDER, name)``; 0 unless said. Lower it when a fixed
  address of this file would otherwise be answered by another file's ``{parameter}``.
- ``INCLUDE``: ``INCLUDE(settings)`` false leaves the file out (:func:`placed_by_hand`
  for one that ``main`` or another file puts in itself).
- ``install(app, settings)``: makes what its routes need at the start.
"""

from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType

from fastapi import FastAPI

from ontheclock.config import Settings


def placed_by_hand(settings: Settings) -> bool:
    """For ``INCLUDE``: these routes are put in elsewhere, at their own place or only
    when something is set up."""
    return False


def modules() -> list[ModuleType]:
    """The files of this package, in the order their routes are served. One that fails to
    import stops the start."""
    found = [
        importlib.import_module(f"{__name__}.{info.name}")
        for info in pkgutil.iter_modules(__path__)
    ]
    return sorted(found, key=lambda m: (getattr(m, "ORDER", 0), m.__name__))


def include_routers(app: FastAPI, settings: Settings) -> None:
    for module in modules():
        include = getattr(module, "INCLUDE", None)
        if include is not None and not include(settings):
            continue
        if install := getattr(module, "install", None):
            install(app, settings)
        default = (module.router,) if hasattr(module, "router") else ()
        for router in getattr(module, "ROUTERS", default):
            app.include_router(router)
