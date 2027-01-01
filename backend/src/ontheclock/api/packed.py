"""Scripts sent as the build packed them (brotli), to browsers that take them.

The dashboard build leaves ``NAME.js.br`` beside each script (``clients/scripts/
packed-plugin.mjs``): the same bytes packed as tightly as brotli can, which takes seconds a
file and so is done once at build, never while a browser waits. A first open downloads
about an eighth less than with the gzip the host's front door applies on the way out, which
is most of a second on a weak signal. A browser that doesn't ask for brotli, a script without
a packed copy (one kept from an earlier version, a build made without the plugin) and
everything that is no script get the plain file as before.
"""

from __future__ import annotations

import mimetypes
import os
import re
import stat

from fastapi import Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.types import Scope

PACKED_SUFFIX = ".br"
_TAKES_BR = re.compile(r"(?:^|,)\s*br\s*(?:;\s*q\s*=\s*([0-9.]+)\s*)?(?:,|$)", re.IGNORECASE)


def takes_brotli(accept_encoding: str) -> bool:
    """Whether the ``Accept-Encoding`` value lists ``br`` without refusing it (``q=0``)."""
    found = _TAKES_BR.search(accept_encoding)
    if found is None:
        return False
    weight = found.group(1)
    try:
        return weight is None or float(weight) > 0
    except ValueError:
        return False


def packed_copy(full_path: str | os.PathLike[str]) -> tuple[str, os.stat_result] | None:
    """The packed copy beside the script at ``full_path``: a regular, non-empty file itself
    (never a link), and only for a script."""
    path = os.fspath(full_path)
    if not path.endswith(".js"):
        return None
    packed = path + PACKED_SUFFIX
    try:
        found = os.lstat(packed)
    except OSError:
        return None
    if not stat.S_ISREG(found.st_mode) or found.st_size == 0:
        return None
    return packed, found


class PackedFiles(StaticFiles):
    """A folder of static files whose scripts go out packed when the browser takes that."""

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        packed = None
        if status_code == 200 and takes_brotli(Headers(scope=scope).get("accept-encoding", "")):
            packed = packed_copy(full_path)
        if packed is None:
            response = super().file_response(full_path, stat_result, scope, status_code)
            if os.fspath(full_path).endswith(".js"):
                # The same address has two answers: a store between must keep them apart.
                response.headers["Vary"] = "Accept-Encoding"
            return response
        response = super().file_response(packed[0], packed[1], scope, status_code)
        response.headers["Vary"] = "Accept-Encoding"
        if response.status_code == 200:  # not "unchanged", which carries no body to describe
            kind, _ = mimetypes.guess_type(os.fspath(full_path))
            response.headers["Content-Type"] = f"{kind or 'text/javascript'}; charset=utf-8"
            response.headers["Content-Encoding"] = "br"
        return response
