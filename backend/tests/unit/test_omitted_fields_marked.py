"""A field the server leaves out of its answer (``exclude_if``) must say so in the OpenAPI
document (``x-omitted``), and the other way round (#1076).

Without the mark the clients' generated types call the field "always there, maybe null", so
page tests spell out ``survive: null`` while the real answer has no ``survive`` key and a
page that tests ``!== null`` passes its tests and is wrong live (#1061)."""

from __future__ import annotations

from pydantic import BaseModel

from ontheclock.main import create_app


def _models() -> set[type[BaseModel]]:
    create_app()  # imports every route module, so every response model exists
    found: set[type[BaseModel]] = set()
    todo = [BaseModel]
    while todo:
        for sub in todo.pop().__subclasses__():
            if sub not in found:
                found.add(sub)
                todo.append(sub)
    return found


def _marked(info: object) -> bool:
    extra = getattr(info, "json_schema_extra", None)
    return isinstance(extra, dict) and extra.get("x-omitted") is True


def test_a_field_is_left_out_exactly_when_it_is_marked_x_omitted() -> None:
    unmarked: list[str] = []
    stray: list[str] = []
    for model in sorted(_models(), key=lambda m: f"{m.__module__}.{m.__qualname__}"):
        if not model.__module__.startswith("ontheclock."):
            continue
        for name, info in model.model_fields.items():
            where = f"{model.__module__}.{model.__qualname__}.{name}"
            omitted = getattr(info, "exclude_if", None) is not None
            if omitted and not _marked(info):
                unmarked.append(where)
            if _marked(info) and not omitted:
                stray.append(where)
    assert not unmarked, f"left out with exclude_if but not marked x-omitted: {unmarked}"
    assert not stray, f"marked x-omitted but never left out (no exclude_if): {stray}"
