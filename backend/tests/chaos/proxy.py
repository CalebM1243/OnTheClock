"""A TCP proxy between the client and the server that can make the network go dead.

``stall()`` is what a dropped Wi-Fi, a laptop lid or a NAT forgetting a connection
looks like from the browser: nothing arrives and nothing says the connection is gone.
Bytes stop moving both ways, and the connections open at that moment stay dead for
good: the server's side of them is closed when the network comes back (``resume()``),
the client's side never hears a thing. Connections made during the stall are taken and
then left silent too. Only a client that notices the silence by itself gets going again.
"""

from __future__ import annotations

import contextlib
import select
import socket
import threading

POLL_SECONDS = 0.05


class _Link:
    def __init__(self, client: socket.socket, upstream: socket.socket | None) -> None:
        self.client = client
        self.upstream = upstream
        self.dead = upstream is None
        self.closed = False


class ChaosProxy:
    def __init__(self, upstream_port: int) -> None:
        self.upstream_port = upstream_port
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._listener.settimeout(POLL_SECONDS)
        self._links: list[_Link] = []
        self._lock = threading.Lock()
        self._stalled = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._accept, daemon=True)

    @property
    def port(self) -> int:
        return int(self._listener.getsockname()[1])

    def __enter__(self) -> ChaosProxy:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join(5)
        with self._lock:
            for link in self._links:
                self._close(link, both=True)
        self._listener.close()

    def stall(self) -> None:
        with self._lock:
            self._stalled = True
            for link in self._links:
                link.dead = True

    def resume(self) -> None:
        """The network is back. Dead connections stay dead: their server side is closed
        (as the server would have closed it by now), their client side left silent."""
        with self._lock:
            self._stalled = False
            for link in self._links:
                if link.dead and link.upstream is not None:
                    with contextlib.suppress(OSError):
                        link.upstream.close()
                    link.upstream = None

    def _accept(self) -> None:
        while not self._stop.is_set():
            try:
                client, _ = self._listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            with self._lock:
                stalled = self._stalled
            upstream: socket.socket | None = None
            if not stalled:
                try:
                    upstream = socket.create_connection(("127.0.0.1", self.upstream_port), 2)
                except OSError:
                    client.close()  # the server is down: refused, as the edge would
                    continue
            link = _Link(client, upstream)
            with self._lock:
                self._links.append(link)
            threading.Thread(target=self._pump, args=(link,), daemon=True).start()

    def _pump(self, link: _Link) -> None:
        while not self._stop.is_set() and not link.closed:
            with self._lock:
                dead, upstream = link.dead, link.upstream
            if dead or upstream is None:
                # Read and drop what the client sends (its kernel would keep sending
                # into the void), but never answer or close.
                try:
                    ready, _, _ = select.select([link.client], [], [], POLL_SECONDS)
                    if ready and not link.client.recv(65536):
                        self._close(link, both=True)
                except (OSError, ValueError):
                    self._close(link, both=True)
                continue
            try:
                ready, _, _ = select.select([link.client, upstream], [], [], POLL_SECONDS)
            except (OSError, ValueError):
                self._close(link, both=True)
                continue
            for source in ready:
                target = upstream if source is link.client else link.client
                try:
                    data = source.recv(65536)
                    if not data:
                        self._close(link, both=True)
                        break
                    with self._lock:
                        if link.dead:
                            break
                    target.sendall(data)
                except OSError:
                    self._close(link, both=True)
                    break

    def _close(self, link: _Link, *, both: bool) -> None:
        link.closed = True
        for sock in (link.client, link.upstream) if both else (link.upstream,):
            if sock is not None:
                with contextlib.suppress(OSError):
                    sock.close()
