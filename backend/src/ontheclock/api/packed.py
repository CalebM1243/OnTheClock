"""Built scripts sent in brotli to a browser that takes it.

The dashboard build leaves ``NAME.js.br`` beside each script (clients/scripts/packed-plugin.mjs).
Railway's front door packs only gzip, which is about a seventh larger. A script with no such
file (one kept from an earlier build) is sent plain, as before.
"""

from __future__ import annotations

import mimetypes
import os
import stat

from starlette.datastructures import Headers
from starlette.responses import FileResponse, Response
from starlette.staticfiles import NotModifiedResponse, StaticFiles
from starlette.types import Scope

SUFFIX = ".br"


def takes_brotli(accept_encoding: str) -> bool:
    """Whether an ``Accept-Encoding`` header names ``br`` and doesn't refuse it (``q=0``)."""
    for part in accept_encoding.split(","):
        name, *params = (piece.strip().lower() for piece in part.split(";"))
        if name != "br":
            continue
        for param in params:
            key, _, value = param.partition("=")
            if key.strip() == "q":
                try:
                    return float(value) > 0
                except ValueError:
                    return False
        return True
    return False


class PackedScripts(StaticFiles):
    """Static files, with a script's ``.br`` sent in its place where the browser takes it.
    The ``.br`` files themselves have no address of their own."""

    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        if path.lower().endswith(SUFFIX):
            return "", None
        return super().lookup_path(path)

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        name = os.fspath(full_path)
        if not name.endswith(".js"):
            return super().file_response(full_path, stat_result, scope, status_code)
        asked = Headers(scope=scope)
        # A range is of the plain file.
        if "range" not in asked and takes_brotli(asked.get("accept-encoding", "")):
            try:
                found = os.lstat(name + SUFFIX)
            except OSError:
                found = None
            if found is not None and stat.S_ISREG(found.st_mode):
                response = FileResponse(
                    name + SUFFIX,
                    status_code=status_code,
                    stat_result=found,
                    media_type=mimetypes.guess_type(name)[0],
                    headers={"Content-Encoding": "br", "Vary": "Accept-Encoding"},
                )
                if self.is_not_modified(response.headers, asked):
                    return NotModifiedResponse(response.headers)
                return response
        plain = super().file_response(full_path, stat_result, scope, status_code)
        plain.headers["Vary"] = "Accept-Encoding"
        return plain
