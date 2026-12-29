"""Pages the dashboard build draws into their HTML (``clients/scripts/drawn-page-plugin.mjs``),
as they are served.

A drawn page carries its words and numbers in the file itself, so the settings that close
its API answer must close the drawing too: while ``ONTHECLOCK_STATS_PUBLIC`` is off, the
strategies page goes out as an empty page whose script asks for the access key, as before
it was drawn. The try page's words are left out while trying a draft isn't open to all.
Every way to a drawn file goes through here: its own address, ``index.html`` and any other
spelling of the path the folder would answer.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Final

from fastapi import HTTPException, Request, Response
from starlette.datastructures import Headers
from starlette.types import Scope

from ontheclock.api.packed import PackedFiles
from ontheclock.api.security import stranger_may_see
from ontheclock.config import Settings
from ontheclock.features import GRADE_DRAFT, TRY_DRAFT

DRAWING: Final = re.compile(r"<!--drawn-->.*?<!--/drawn-->", re.DOTALL)
UNDRAWN: Final = (
    '<main id="app"><div class="otc-boot" data-boot>'
    '<p class="otc-boot-first" role="status">Opening Handcuff…</p>'
    '<div class="otc-boot-slow"><p>This is taking long. Your signal may be weak.</p>'
    '<a href="" data-boot-reload>Reload</a></div></div></main>'
)
"""What stands in place of a drawing that may not be shown, until the script starts. The
same words as the boot guard's (clients/scripts/boot-guard-plugin.mjs): the page's style
hides them once the app stands beside them, and its guard script reloads a lost page."""


def try_open(settings: Settings) -> bool:
    """Whether someone who isn't signed in may try a draft."""
    return settings.try_draft_pack and settings.feature_levels.get(TRY_DRAFT) == "all"


def _stats_public(settings: Settings) -> bool:
    return settings.stats_public


def _always(_settings: Settings) -> bool:
    return True


DRAWN_PAGES: Final[dict[str, Callable[[Settings], bool]]] = {
    "strategies/index.html": _stats_public,
    "handcuffs/index.html": _always,
    "try/index.html": try_open,
}
"""Each drawn page's file, and whether its drawing may be shown to anyone."""


def as_served(file: str, html: str, settings: Settings) -> str:
    """The built page ``file`` as these settings let it out."""
    shown = DRAWN_PAGES.get(file)
    if shown is None:
        return html
    if not shown(settings):
        # The first mark holds the app, the second the data it was drawn from.
        html = DRAWING.sub("", DRAWING.sub(UNDRAWN, html, count=1))
    return html


def html_answer(body: bytes, request_headers: Headers) -> Response:
    """The bytes with a tag, or "not modified" to a browser that has them."""
    tag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
    if tag in request_headers.get("if-none-match", ""):
        return Response(status_code=304, headers={"ETag": tag})
    return Response(body, media_type="text/html; charset=utf-8", headers={"ETag": tag})


class DrawnFiles:
    """The built drawn pages as they go out. ``fills`` adds what only the running server
    knows to a page, drawn or not; it is asked at every visit and must answer from
    memory."""

    def __init__(
        self,
        folder: Path,
        settings: Settings,
        fills: dict[str, Callable[[str], str]] | None = None,
    ) -> None:
        self.folder = folder
        self._fills = fills or {}
        self._built = {
            file: as_served(file, (folder / file).read_text(encoding="utf-8"), settings)
            for file in (*DRAWN_PAGES, *self._fills)
            if (folder / file).is_file()
        }

    def html(self, file: str) -> str | None:
        """The page ``file`` now, or ``None`` for a page served as it was built."""
        built = self._built.get(file)
        if built is None:
            return None
        fill = self._fills.get(file)
        return fill(built) if fill else built

    def at(self, full_path: str | os.PathLike[str]) -> str | None:
        """The same for a file found in the folder, however its address was spelled."""
        for file in self._built:
            if os.path.samefile(full_path, self.folder / file):
                return self.html(file)
        return None


class DashboardFiles(PackedFiles):
    """The built dashboard's folder, with the drawn pages as :class:`DrawnFiles` has them."""

    def __init__(self, drawn: DrawnFiles) -> None:
        # follow_symlink stays off: nothing outside the folder is ever served.
        super().__init__(directory=drawn.folder, html=True)
        self._drawn = drawn

    async def get_response(self, path: str, scope: Scope) -> Response:
        # A page behind a switch is not there while it is off (#2108).
        if path.split(os.sep)[0] == "grade" and not stranger_may_see(Request(scope), GRADE_DRAFT):
            raise HTTPException(status_code=404)
        return await super().get_response(path, scope)

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        html = self._drawn.at(full_path)
        if html is None:
            return super().file_response(full_path, stat_result, scope, status_code)
        return html_answer(html.encode("utf-8"), Headers(scope=scope))
