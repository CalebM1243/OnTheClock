"""No query, path or header parameter of any route is a ``Literal`` holding a number.

An address and a header carry text, and a number ``Literal`` doesn't accept the text "4",
so such a parameter refuses every value anyone can send (issue #2773). Take it as an
``int`` and check it, as :data:`ontheclock.api.pass_td.PassTd` does. A posted body carries
real numbers, so a ``Literal`` there is fine."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Literal, get_args, get_origin

import pytest
from fastapi import Depends, FastAPI, Header, Query
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from ontheclock.main import create_app
from tests.unit.test_route_auth import every_feature, every_route

pytestmark = pytest.mark.rule


def _numbers(annotation: object) -> bool:
    """Whether a ``Literal`` with a number is anywhere in ``annotation``."""
    if get_origin(annotation) is Literal:
        return any(isinstance(v, int | float) for v in get_args(annotation))
    return any(_numbers(part) for part in get_args(annotation))


def _all(dependant: Dependant) -> Iterator[Dependant]:
    """The route's own parameters, then its dependencies' and ``Depends()`` classes'."""
    yield dependant
    for part in dependant.dependencies:
        yield from _all(part)


def refused(routes: list[tuple[str, APIRoute]]) -> list[str]:
    found = []
    for path, route in routes:
        # Flat: the parameters of dependencies and of ``Depends()`` classes too.
        for part in _all(route.dependant):
            for kind in ("query", "path", "header", "cookie"):
                for param in getattr(part, f"{kind}_params"):
                    if _numbers(param.field_info.annotation):
                        found.append(f"{path}: {kind} parameter {param.alias}")
    return found


def test_no_route_reads_a_number_literal_from_text(tmp_path: Path) -> None:
    app = create_app(every_feature(tmp_path))
    routes = [(path, r) for path, r in every_route(app) if isinstance(r, APIRoute)]
    assert refused(routes) == []


class _Asked:
    def __init__(self, size: Annotated[Literal[1, 2] | None, Query()] = None) -> None:
        self.size = size


def _keyed(x_times: Annotated[Literal[3], Header()] = 3) -> int:
    return x_times


def test_the_guard_finds_one_wherever_it_hides() -> None:
    app = FastAPI()

    @app.get("/a/{page}", dependencies=[Depends(_keyed)])
    def read(page: Literal[1], asked: Annotated[_Asked, Depends()], ok: Literal["4"] = "4") -> None:
        return None

    routes = [(r.path, r) for r in app.routes if isinstance(r, APIRoute)]
    assert sorted(refused(routes)) == [
        "/a/{page}: header parameter x-times",
        "/a/{page}: path parameter page",
        "/a/{page}: query parameter size",
    ]
