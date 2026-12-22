from __future__ import annotations

import httpx
import pytest

from ontheclock.news.fetch import Fetcher, FetchError, NotPublishedError

HOSTS = frozenset({"a.example", "cdn.example"})


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def fetcher(handler: object, clock: Clock | None = None, **kw: float) -> tuple[Fetcher, Clock]:
    clock = clock or Clock()
    client = httpx.Client(transport=httpx.MockTransport(handler))  # type: ignore[arg-type]
    return Fetcher(client=client, clock=clock, sleep=clock.sleep, **kw), clock


def ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, content=b"hello", headers={"content-type": "text/csv"})


def test_a_plain_fetch_returns_the_body() -> None:
    f, _ = fetcher(ok)
    got = f.fetch("https://a.example/x.csv", hosts=HOSTS, max_bytes=100)
    assert (got.body, got.status, got.content_type) == (b"hello", 200, "text/csv")
    assert got.url == got.final_url == "https://a.example/x.csv"


def test_only_https_and_only_the_sources_hosts() -> None:
    f, _ = fetcher(ok)
    with pytest.raises(FetchError, match="not https"):
        f.fetch("http://a.example/x", hosts=HOSTS, max_bytes=100)
    with pytest.raises(FetchError, match="not a host this source may use"):
        f.fetch("https://evil.example/x", hosts=HOSTS, max_bytes=100)


def test_a_redirect_to_a_listed_host_is_followed_and_to_another_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "a.example":
            return httpx.Response(302, headers={"location": "https://cdn.example/real"})
        return ok(request)

    f, _ = fetcher(handler)
    got = f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=100)
    assert got.final_url == "https://cdn.example/real"

    def away(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.example/x"})

    f, _ = fetcher(away)
    with pytest.raises(FetchError, match=r"evil\.example is not a host"):
        f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=100)

    def downgrade(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://a.example/x"})

    f, _ = fetcher(downgrade)
    with pytest.raises(FetchError, match="not https"):
        f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=100)


def test_redirects_are_capped_and_need_a_target() -> None:
    def loop(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://a.example/again"})

    f, _ = fetcher(loop, min_interval=0)
    with pytest.raises(FetchError, match="more than 5 times"):
        f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=100)

    f, _ = fetcher(lambda r: httpx.Response(302))
    with pytest.raises(FetchError, match="redirected to nowhere"):
        f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=100)


def test_missing_files_and_server_errors_are_told_apart() -> None:
    for status in (404, 410):
        f, _ = fetcher(lambda r, s=status: httpx.Response(s))
        with pytest.raises(NotPublishedError):
            f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=100)
    for status in (403, 500):
        f, _ = fetcher(lambda r, s=status: httpx.Response(s))
        with pytest.raises(FetchError, match=str(status)) as info:
            f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=100)
        assert not isinstance(info.value, NotPublishedError)


def test_the_size_cap_stops_a_declared_and_an_undeclared_body() -> None:
    f, _ = fetcher(
        lambda r: httpx.Response(200, content=b"x" * 11, headers={"content-length": "11"})
    )
    with pytest.raises(FetchError, match="over the 10 limit"):
        f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=10)

    class Endless(httpx.SyncByteStream):
        def __iter__(self):  # type: ignore[no-untyped-def]
            while True:
                yield b"x" * 8

    f, _ = fetcher(lambda r: httpx.Response(200, stream=Endless()))
    with pytest.raises(FetchError, match="over the 10 byte limit"):
        f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=10)
    f, _ = fetcher(lambda r: httpx.Response(200, content=b"x" * 10))
    assert len(f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=10).body) == 10  # at the cap


def test_a_slow_body_runs_into_the_deadline() -> None:
    clock = Clock()

    class Slow(httpx.SyncByteStream):
        def __iter__(self):  # type: ignore[no-untyped-def]
            while True:
                clock.now += 100.0
                yield b"x"

    f, _ = fetcher(lambda r: httpx.Response(200, stream=Slow()), clock, deadline=250.0)
    with pytest.raises(FetchError, match="longer than 250 s"):
        f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=10_000)


def test_two_fetches_from_one_host_are_spaced_and_other_hosts_are_not() -> None:
    f, clock = fetcher(ok, min_interval=2.0)
    f.fetch("https://a.example/1", hosts=HOSTS, max_bytes=100)
    assert clock.slept == []
    f.fetch("https://a.example/2", hosts=HOSTS, max_bytes=100)
    assert clock.slept == [2.0]
    f.fetch("https://cdn.example/3", hosts=HOSTS, max_bytes=100)
    assert clock.slept == [2.0]  # a different host waits for nobody
    clock.now += 10
    f.fetch("https://a.example/4", hosts=HOSTS, max_bytes=100)
    assert clock.slept == [2.0]  # long enough since the last one


def test_a_network_error_becomes_a_fetch_error() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    f, _ = fetcher(boom)
    with pytest.raises(FetchError, match="ConnectError"):
        f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=100)


def _chain(hops: int):  # type: ignore[no-untyped-def]
    def handler(request: httpx.Request) -> httpx.Response:
        n = int(request.url.path.strip("/") or 0)
        if n < hops:
            return httpx.Response(302, headers={"location": f"https://a.example/{n + 1}"})
        return ok(request)

    return handler


def test_five_redirects_are_followed_and_a_sixth_is_not() -> None:
    f, _ = fetcher(_chain(5), min_interval=0)
    assert f.fetch("https://a.example/", hosts=HOSTS, max_bytes=100).body == b"hello"
    f, _ = fetcher(_chain(6), min_interval=0)
    with pytest.raises(FetchError, match="more than 5 times"):
        f.fetch("https://a.example/", hosts=HOSTS, max_bytes=100)


def test_the_deadline_and_the_host_gap_are_inclusive_at_their_edge() -> None:
    clock = Clock()

    class Exactly(httpx.SyncByteStream):
        def __iter__(self):  # type: ignore[no-untyped-def]
            clock.now += 250.0  # elapsed is exactly the deadline: still in time
            yield b"x"

    f, _ = fetcher(lambda r: httpx.Response(200, stream=Exactly()), clock, deadline=250.0)
    assert f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=10).body == b"x"

    f, clock2 = fetcher(ok, min_interval=2.0)
    f.fetch("https://a.example/1", hosts=HOSTS, max_bytes=100)
    clock2.now += 2.0  # exactly the gap since the first: no wait
    f.fetch("https://a.example/2", hosts=HOSTS, max_bytes=100)
    assert clock2.slept == []


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_every_kind_of_redirect_is_followed(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "a.example":
            return httpx.Response(status, headers={"location": "https://cdn.example/real"})
        return ok(request)

    f, _ = fetcher(handler)
    assert f.fetch("https://a.example/x", hosts=HOSTS, max_bytes=100).final_url.endswith("/real")
