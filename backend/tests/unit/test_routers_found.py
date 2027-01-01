"""Every route file is served without a line anywhere else (issue #2179)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from ontheclock import api
from ontheclock.main import create_app
from tests.unit.test_route_auth import every_feature, every_route

pytestmark = pytest.mark.rule


def test_every_router_in_the_package_is_served(tmp_path: Path) -> None:
    app = create_app(every_feature(tmp_path))
    with TestClient(app):
        served = {getattr(route, "endpoint", None) for _, route in every_route(app)}
    missing = [
        f"{module.__name__}.{name}: {getattr(route, 'path', route)}"
        for module in api.modules()
        # Those put in by hand are often served only when something is set up.
        if getattr(module, "INCLUDE", None) is not api.placed_by_hand
        for name, router in vars(module).items()
        if isinstance(router, APIRouter)
        for route in router.routes
        if getattr(route, "endpoint", None) not in served
    ]
    assert missing == [], "name it in that file's ROUTERS"


def test_the_fixed_addresses_that_need_it_come_first() -> None:
    names = [module.__name__.rsplit(".", 1)[-1] for module in api.modules()]
    assert names.index("yahoo_season") < names.index("trades")
    assert names.index("rewind_espn") < names.index("rewind")
