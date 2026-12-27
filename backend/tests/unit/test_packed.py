"""Scripts go out in brotli to a browser that takes it (``api/packed.py``)."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.api.packed import takes_brotli
from ontheclock.config import Settings
from ontheclock.main import create_app

YEAR = "public, max-age=31536000, immutable"
PLAIN = 'export const greeting = "hello";\n' * 40
# PLAIN packed by Node's zlib (Python has no brotli of its own).
PACKED = base64.b64decode("GycF+I3UYq0w7mW3nNbLsso26UKJ+hcKVYiHBYNJnjDBwHf+IR55NQGDJLtXFA==")


def client(tmp_path: Path, earlier: Path | None = None) -> TestClient:
    dashboard = tmp_path / "dashboard"
    assets = dashboard / "assets"
    assets.mkdir(parents=True)
    (dashboard / "index.html").write_text("<!doctype html>", encoding="utf-8")
    (assets / "a-1.js").write_bytes(PLAIN.encode())
    (assets / "a-1.js.br").write_bytes(PACKED)
    (assets / "alone-1.js").write_bytes(PLAIN.encode())
    settings = Settings(
        _env_file=None,
        api_token=SecretStr("t" * 32),
        dashboard_dir=dashboard,
        earlier_assets_dir=earlier,
    )
    return TestClient(create_app(settings))


def raw(page: TestClient, path: str, **headers: str) -> tuple[int, dict[str, str], bytes]:
    """The answer with its body as sent, not unpacked."""
    with page.stream("GET", path, headers={"Accept-Encoding": "identity", **headers}) as got:
        return got.status_code, dict(got.headers), b"".join(got.iter_raw())


@pytest.mark.parametrize("with_earlier", [False, True])
def test_a_browser_that_takes_brotli_gets_the_packed_script(
    tmp_path: Path, with_earlier: bool
) -> None:
    with client(tmp_path, tmp_path / "earlier" if with_earlier else None) as page:
        status, headers, body = raw(page, "/app/assets/a-1.js", **{"Accept-Encoding": "gzip, br"})
        assert (status, body) == (200, PACKED)
        assert headers["content-encoding"] == "br"
        assert headers["content-type"].startswith("text/javascript")
        assert headers["vary"] == "Accept-Encoding"
        assert headers["cache-control"] == YEAR
        assert headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("accept", ["identity", "gzip", "br;q=0", "gzip, br; q=0.0"])
def test_otherwise_the_plain_script_goes_out(tmp_path: Path, accept: str) -> None:
    with client(tmp_path) as page:
        status, headers, body = raw(page, "/app/assets/a-1.js", **{"Accept-Encoding": accept})
        assert (status, body) == (200, PLAIN.encode())
        assert "content-encoding" not in headers
        assert headers["vary"] == "Accept-Encoding"


def test_a_script_with_no_packed_file_goes_out_plain(tmp_path: Path) -> None:
    with client(tmp_path) as page:
        status, headers, body = raw(page, "/app/assets/alone-1.js", **{"Accept-Encoding": "br"})
        assert (status, body) == (200, PLAIN.encode())
        assert "content-encoding" not in headers


def test_each_form_has_its_own_etag_and_is_confirmed_by_it(tmp_path: Path) -> None:
    with client(tmp_path) as page:
        plain = raw(page, "/app/assets/a-1.js")[1]["etag"]
        packed = raw(page, "/app/assets/a-1.js", **{"Accept-Encoding": "br"})[1]["etag"]
        assert plain != packed
        for accept, etag in (("identity", plain), ("br", packed)):
            status, _, body = raw(
                page, "/app/assets/a-1.js", **{"Accept-Encoding": accept, "If-None-Match": etag}
            )
            assert (status, body) == (304, b"")


def test_a_range_is_of_the_plain_file_and_head_says_what_get_would(tmp_path: Path) -> None:
    with client(tmp_path) as page:
        status, headers, body = raw(
            page, "/app/assets/a-1.js", **{"Accept-Encoding": "br", "Range": "bytes=0-5"}
        )
        assert (status, body) == (206, PLAIN.encode()[:6])
        assert "content-encoding" not in headers
        head = page.head("/app/assets/a-1.js", headers={"Accept-Encoding": "br"})
        assert head.headers["content-encoding"] == "br"
        assert head.headers["content-length"] == str(len(PACKED))


@pytest.mark.parametrize("name", ["a-1.js.br", "a-1.js.BR"])
def test_the_packed_file_has_no_address_of_its_own(tmp_path: Path, name: str) -> None:
    with client(tmp_path) as page:
        assert page.get(f"/app/assets/{name}").status_code == 404


def test_a_script_kept_from_an_earlier_build_is_sent_plain(tmp_path: Path) -> None:
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    (earlier / "old-1.js").write_bytes(PLAIN.encode())
    with client(tmp_path, earlier) as page:
        status, headers, body = raw(page, "/app/assets/old-1.js", **{"Accept-Encoding": "br"})
        assert (status, body) == (200, PLAIN.encode())
        assert "content-encoding" not in headers
        assert not (earlier / "a-1.js.br").exists()


@pytest.mark.parametrize(
    ("header", "takes"),
    [
        ("br", True),
        ("gzip, deflate, br, zstd", True),
        ("BR;q=0.5", True),
        ("", False),
        ("gzip", False),
        ("brotli", False),
        ("br;q=0", False),
        ("br;q=nonsense", False),
        ("*", False),
    ],
)
def test_takes_brotli(header: str, takes: bool) -> None:
    assert takes_brotli(header) is takes
