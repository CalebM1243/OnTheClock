"""``?passTd=``, what a passing touchdown is worth: 4 or 6.

Not ``Literal[4, 6]``: an address carries text, and a number ``Literal`` doesn't accept
the text "4", so every request that named it was refused (issue #2773). In a posted body
the ``Literal`` is fine."""

from __future__ import annotations

from typing import Annotated

from fastapi import Query
from pydantic import AfterValidator


def _four_or_six(value: int) -> int:
    if value not in (4, 6):
        raise ValueError("Input should be 4 or 6")
    return value


PassTd = Annotated[
    int, AfterValidator(_four_or_six), Query(alias="passTd", json_schema_extra={"enum": [4, 6]})
]
