"""Scripts go out as the build packed them, to browsers that take brotli (api/packed.py)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.packed import PACKED_SUFFIX, packed_copy, takes_brotli
from ontheclock.config import Settings
from ontheclock.main import create_app

PLAIN = b"console.log('the script as it was built');" * 40
PACKED = b"\x1b-not-really-brotli-the-server-never-opens-it"
"""The server sends the copy as it lies there: packing and unpacking are not its work."""


@pytest.fixture
def dashboard(tmp_path: Path) -> Path:
    folder = tmp_path / "dashboard"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("<!doctype html><title>Handcuff</title>")
    (folder / "assets" / "league-abc123.js").write_bytes(PLAIN)
    (folder / "assets" / f"league-abc123.js{PACKED_SUFFIX}").write_bytes(PACKED)
    (folder / "assets" / "small-abc123.js").write_bytes(b"export const a=1;")
    (folder / "next.json").write_text("{}")
    (folder / f"next.json{PACKED_SUFFIX}").write_bytes(PACKED)
    return folder


def served(dashboard: Path, tmp_path: Path, earlier: bool) -> TestClient:
    extra = {"earlier_assets_dir": tmp_path / "earlier"} if earlier else {}
    settings = Settings(environment="test", dashboard_dir=dashboard, **extra)  # type: ignore[arg-type]
    return TestClient(create_app(settings))


BOTH = pytest.mark.parametrize(
    "earlier", [False, True], ids=["plain mount", "with earlier scripts"]
)


@pytest.mark.parametrize(
    ("value", "takes"),
    [
        ("br", True),
        ("gzip, deflate, br", True),
        ("gzip, deflate, br, zstd", True),
        ("BR", True),
        ("gzip,br;q=0.8", True),
        ("br ; q = 1", True),
        ("", False),
        ("gzip, deflate", False),
        ("identity", False),
        ("br;q=0", False),
        ("gzip, br;q=0.0", False),
        ("brotli", False),
        ("x-br", False),
        ("abr, gzip", False),
        ("br;q=nonsense", False),
        ("*", False),
    ],
)
def test_which_browsers_take_brotli(value: str, takes: bool) -> None:
    assert takes_brotli(value) is takes


@BOTH
def test_a_browser_that_takes_brotli_gets_the_packed_copy(
    dashboard: Path, tmp_path: Path, earlier: bool
) -> None:
    with served(dashboard, tmp_path, earlier) as client:
        answer = client.get(
            "/app/assets/league-abc123.js", headers={"Accept-Encoding": "gzip, deflate, br"}
        )
    assert answer.status_code == 200
    assert answer.headers["Content-Encoding"] == "br"
    assert answer.headers["Content-Type"].startswith(("text/javascript", "application/javascript"))
    assert answer.headers["Vary"] == "Accept-Encoding"
    assert answer.headers["Content-Length"] == str(len(PACKED))
    assert "immutable" in answer.headers["Cache-Control"]
    assert answer.headers["X-Content-Type-Options"] == "nosniff"


@BOTH
def test_the_packed_bytes_go_out_untouched(dashboard: Path, tmp_path: Path, earlier: bool) -> None:
    with (
        served(dashboard, tmp_path, earlier) as client,
        client.stream(
            "GET", "/app/assets/league-abc123.js", headers={"Accept-Encoding": "br"}
        ) as answer,
    ):
        assert b"".join(answer.iter_raw()) == PACKED


@BOTH
@pytest.mark.parametrize("accept", ["gzip, deflate", "identity", "br;q=0", None])
def test_any_other_browser_gets_the_script_as_built(
    dashboard: Path, tmp_path: Path, earlier: bool, accept: str | None
) -> None:
    headers = {} if accept is None else {"Accept-Encoding": accept}
    with served(dashboard, tmp_path, earlier) as client:
        if accept is None:
            client.headers.pop("accept-encoding", None)
        answer = client.get("/app/assets/league-abc123.js", headers=headers)
    assert answer.status_code == 200
    assert "Content-Encoding" not in answer.headers
    assert answer.content == PLAIN
    # One address, two answers: whatever keeps answers between must not mix them up.
    assert answer.headers["Vary"] == "Accept-Encoding"
    assert "immutable" in answer.headers["Cache-Control"]


@BOTH
def test_a_script_without_a_packed_copy_goes_out_as_built(
    dashboard: Path, tmp_path: Path, earlier: bool
) -> None:
    with served(dashboard, tmp_path, earlier) as client:
        answer = client.get("/app/assets/small-abc123.js", headers={"Accept-Encoding": "br"})
    assert answer.status_code == 200
    assert "Content-Encoding" not in answer.headers
    assert answer.content == b"export const a=1;"


def test_only_scripts_are_swapped_for_a_packed_copy(dashboard: Path, tmp_path: Path) -> None:
    with served(dashboard, tmp_path, False) as client:
        listing = client.get("/app/next.json", headers={"Accept-Encoding": "br"})
        page = client.get("/app/", headers={"Accept-Encoding": "br"})
    assert listing.content == b"{}"
    assert "Content-Encoding" not in listing.headers
    assert "Content-Encoding" not in page.headers
    assert "Handcuff" in page.text


@BOTH
def test_unchanged_is_answered_for_each_copy_by_its_own_tag(
    dashboard: Path, tmp_path: Path, earlier: bool
) -> None:
    path = "/app/assets/league-abc123.js"
    with served(dashboard, tmp_path, earlier) as client:
        packed = client.get(path, headers={"Accept-Encoding": "br"})
        plain = client.get(path, headers={"Accept-Encoding": "identity"})
        again = client.get(
            path, headers={"Accept-Encoding": "br", "If-None-Match": packed.headers["etag"]}
        )
        other = client.get(
            path, headers={"Accept-Encoding": "identity", "If-None-Match": packed.headers["etag"]}
        )
    assert packed.headers["etag"] != plain.headers["etag"]
    assert again.status_code == 304
    assert again.content == b""
    assert "Content-Encoding" not in again.headers
    assert again.headers["Vary"] == "Accept-Encoding"
    # The packed copy's tag says nothing about the plain file.
    assert other.status_code == 200
    assert other.content == PLAIN


def test_a_script_kept_from_an_earlier_version_goes_out_as_it_was_kept(
    dashboard: Path, tmp_path: Path
) -> None:
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    (earlier / "old-zzz999.js").write_bytes(b"export const old=1;" * 100)
    with served(dashboard, tmp_path, True) as client:
        answer = client.get("/app/assets/old-zzz999.js", headers={"Accept-Encoding": "br"})
    assert answer.status_code == 200
    assert "Content-Encoding" not in answer.headers
    assert answer.content == b"export const old=1;" * 100


def test_a_packed_copy_is_a_real_file_beside_a_script(tmp_path: Path) -> None:
    script = tmp_path / "a-1.js"
    script.write_bytes(PLAIN)
    assert packed_copy(script) is None  # none there
    copy = tmp_path / "a-1.js.br"
    copy.write_bytes(b"")
    assert packed_copy(script) is None  # an empty one is no copy
    copy.write_bytes(PACKED)
    found = packed_copy(script)
    assert found is not None
    assert found[0] == str(copy)
    assert found[1].st_size == len(PACKED)
    # Never for what is no script, whatever lies beside it.
    (tmp_path / "page.html").write_text("x")
    (tmp_path / "page.html.br").write_bytes(PACKED)
    assert packed_copy(tmp_path / "page.html") is None
    assert packed_copy(tmp_path / "style.css") is None


def test_a_link_is_never_followed_to_a_packed_copy(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("not for the web")
    script = tmp_path / "b-1.js"
    script.write_bytes(PLAIN)
    os.symlink(secret, tmp_path / "b-1.js.br")
    assert packed_copy(script) is None
    (tmp_path / "c-1.js").write_bytes(PLAIN)
    (tmp_path / "c-1.js.br").mkdir()
    assert packed_copy(tmp_path / "c-1.js") is None


def test_the_packed_copy_itself_is_not_offered_as_a_script(dashboard: Path, tmp_path: Path) -> None:
    """Asked for by name it is a file like any other, never marked as packed twice."""
    with served(dashboard, tmp_path, False) as client:
        answer = client.get("/app/assets/league-abc123.js.br", headers={"Accept-Encoding": "br"})
    assert "Content-Encoding" not in answer.headers
