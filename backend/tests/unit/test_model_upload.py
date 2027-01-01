"""New models on a running server without a deploy: the upload's checks, the swap and
rollback, the API routes and the PC's promote command (docs/DEPLOY.md, "New models
without a deploy")."""

from __future__ import annotations

import io
import json
import os
import shutil
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock import model_upload, models_cli
from ontheclock.cli import main
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.model_replay import Verdict
from ontheclock.model_upload import ModelSwapper, UploadRejectedError, folder_digest, unpack
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.models import save_model
from ontheclock.sessions.predictions import ModelStore
from tests.conftest import FakeSleeperAPI
from tests.prediction_helpers import follower, make_table

MODELS_TOKEN = "models-token-0123456789-abcdefghijklmnopqrstuv"
ADMIN_TOKEN = "admin-token-0123456789-abcdefghijklmnopqrstuvw"
URL = "/api/v1/admin/models"


@pytest.fixture(autouse=True)
def no_replayed_drafts(monkeypatch: pytest.MonkeyPatch) -> None:
    """The replay before a send takes minutes: tests/unit/test_model_replay.py has it."""
    monkeypatch.setattr(models_cli, "replayed", lambda *_: Verdict((), "level"))


def write_models(folder: Path, strength: float = 8.0, size: int = 260) -> Path:
    """What ``predict train --out`` writes, small."""
    folder.mkdir(parents=True, exist_ok=True)
    save_model(follower(strength), folder / "archetypes.json")
    book = AdpBook({"2027": make_table(size, key="2027")})
    (folder / "adp.json").write_text(json.dumps(book.to_dict(history=False)))
    # The whole recipe, so one of these folders counts as a retrain of another.
    recipe = {"adp_week_decay": 1.0, "adp_kept_drafts": 100, "split": "earlier seasons"}
    sizes = {"max_rounds": 22, "min_teams": 8, "max_teams": 16}
    (folder / "report.json").write_text(json.dumps({"info": {**recipe, **sizes}}))
    (folder / "report.txt").write_text(f"strength {strength}\n")
    return folder


def zipped(files: dict[str, bytes | str]) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, content in files.items():
            bundle.writestr(name, content)
    buffer.seek(0)
    return buffer


def zip_of(folder: Path) -> io.BytesIO:
    return io.BytesIO(models_cli.zip_folder(folder))


# ----------------------------------------------------------------------- unpack


@pytest.mark.parametrize(
    ("files", "reason"),
    [
        ({"../adp.json": "{}", "archetypes.json": "{}"}, "plain"),
        ({"sub/adp.json": "{}", "archetypes.json": "{}"}, "plain"),
        ({"/abs.json": "{}"}, "plain"),
        ({"adp.json": "{}", "archetypes.json": "{}", "run.py": "x"}, "plain"),
        ({"adp.json": "{}", "archetypes.json": "{}", ".hidden.json": "x"}, "plain"),
        ({"adp.json": "{}"}, "no archetypes.json"),
        ({f"f{i}.json": "{}" for i in range(model_upload.MAX_FILES + 1)}, "more than"),
    ],
)
def test_unpack_takes_only_plain_model_files(
    tmp_path: Path, files: dict[str, bytes | str], reason: str
) -> None:
    with pytest.raises(UploadRejectedError, match=reason):
        unpack(zipped(files), tmp_path)


def test_unpack_refuses_what_is_not_a_zip(tmp_path: Path) -> None:
    with pytest.raises(UploadRejectedError, match="not a zip"):
        unpack(io.BytesIO(b"PK not really"), tmp_path)


def test_unpack_refuses_a_directory_entry_and_a_repeated_name(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("adp.json", "{}")
        with pytest.warns(UserWarning, match="Duplicate"):
            bundle.writestr("adp.json", "{}")
    with pytest.raises(UploadRejectedError, match="twice"):
        unpack(io.BytesIO(buffer.getvalue()), tmp_path / "a")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("models.json/", "")
    with pytest.raises(UploadRejectedError, match="plain"):
        unpack(io.BytesIO(buffer.getvalue()), tmp_path / "b")


def test_unpack_counts_the_bytes_it_writes_not_what_the_zip_claims(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model_upload, "MAX_TOTAL_BYTES", 10_000)
    # Compresses to almost nothing: a small zip that unpacks large.
    bomb = zipped({"adp.json": "0" * 50_000, "archetypes.json": "{}"})
    with zipfile.ZipFile(bomb) as bundle:
        assert bundle.getinfo("adp.json").compress_size < 1_000
    bomb.seek(0)
    with pytest.raises(UploadRejectedError, match="larger"):
        unpack(bomb, tmp_path)


# ------------------------------------------------------------------ the swapper


@pytest.fixture
def live(tmp_path: Path) -> Path:
    return write_models(tmp_path / "data" / "bundle" / "models", strength=8.0)


def test_an_upload_is_checked_then_swapped_in_and_the_old_one_kept(
    tmp_path: Path, live: Path
) -> None:
    store = ModelStore(live)
    old_model = store.loaded()[0]
    swapper = ModelSwapper(live, store)
    before = folder_digest(live)[1]
    new = write_models(tmp_path / "pc" / "models-new", strength=2.0)
    info = swapper.upload(zip_of(new))
    assert info.digest == folder_digest(new)[1] != before
    assert info.previous
    assert folder_digest(live.with_name("models.prev"))[1] == before
    assert store.loaded()[0] is not old_model  # the live store reads the new folder
    assert (live.parent / "MANIFEST").read_text().split() == ["models"]
    assert sorted(p.name for p in live.parent.iterdir()) == ["MANIFEST", "models", "models.prev"]


def test_a_folder_that_does_not_load_never_replaces_the_live_one(
    tmp_path: Path, live: Path
) -> None:
    swapper = ModelSwapper(live, ModelStore(live))
    before = folder_digest(live)[1]
    for bad in ("[]", '{"not": "a model"}', "garbage"):
        with pytest.raises(UploadRejectedError, match="do not load"):
            swapper.upload(zipped({"archetypes.json": bad, "adp.json": "{}"}))
        assert folder_digest(live)[1] == before
    assert sorted(p.name for p in live.parent.iterdir()) == ["models"]  # nothing left over


def test_a_rollback_puts_the_replaced_folder_back_and_can_be_undone(
    tmp_path: Path, live: Path
) -> None:
    swapper = ModelSwapper(live, ModelStore(live))
    first = folder_digest(live)[1]
    second = folder_digest(write_models(tmp_path / "pc" / "m", strength=2.0))[1]
    with pytest.raises(UploadRejectedError, match="no earlier"):
        swapper.rollback()
    swapper.upload(zip_of(tmp_path / "pc" / "m"))
    assert swapper.rollback().digest == first
    assert swapper.rollback().digest == second  # the rollback is undone the same way


@pytest.mark.parametrize("stop", ["mid-upload", "mid-rollback", "rollback-start"])
def test_a_swap_cut_short_by_a_stop_is_repaired_at_start(
    tmp_path: Path, live: Path, stop: str
) -> None:
    first = folder_digest(live)[1]
    ModelSwapper(live, ModelStore(live)).upload(zip_of(write_models(tmp_path / "pc" / "m", 2.0)))
    second = folder_digest(live)[1]
    prev, spare = live.with_name("models.prev"), live.with_name("models.swap")
    if stop == "mid-upload":  # live -> prev done, new -> live not: go back to prev
        live.rename(live.with_name("models.new"))
        expect_live, expect_prev = first, None
    elif stop == "mid-rollback":  # prev -> swap and live -> prev done: finish it
        prev.rename(spare)
        live.rename(prev)
        expect_live, expect_prev = first, second
    else:  # prev -> swap done only: put the spare back as prev
        prev.rename(spare)
        expect_live, expect_prev = second, first
    store = ModelStore(live)
    swapper = ModelSwapper(live, store)
    assert folder_digest(live)[1] == expect_live
    assert store.loaded()  # predictions work again without a rollback call
    if expect_prev is None:
        assert not prev.exists()
    else:
        assert folder_digest(prev)[1] == expect_prev
    assert not spare.exists()
    assert swapper.info() is not None


def test_nothing_to_repair_leaves_a_fresh_volume_alone(tmp_path: Path) -> None:
    live = tmp_path / "data" / "bundle" / "models"
    ModelSwapper(live, ModelStore(live))
    assert not live.parent.exists() or not any(live.parent.iterdir())


def test_the_first_upload_creates_the_folder(tmp_path: Path) -> None:
    live = tmp_path / "data" / "bundle" / "models"  # a fresh volume: nothing yet
    swapper = ModelSwapper(live, ModelStore(live))
    assert swapper.info() is None
    info = swapper.upload(zip_of(write_models(tmp_path / "pc" / "m")))
    assert not info.previous
    assert (live.parent / "MANIFEST").read_text() == "models\n"


def test_an_existing_manifest_keeps_its_lines(tmp_path: Path, live: Path) -> None:
    (live.parent / "MANIFEST").write_text("research\n")
    ModelSwapper(live, ModelStore(live)).upload(zip_of(write_models(tmp_path / "pc" / "m")))
    assert (live.parent / "MANIFEST").read_text() == "research\nmodels\n"


# ------------------------------------------------------------------------- API


@pytest.fixture
def server(fake_sleeper: FakeSleeperAPI, live: Path) -> Iterator[TestClient]:
    settings = Settings(
        environment="test",
        models_dir=live,
        model_uploads=True,
        models_token=SecretStr(MODELS_TOKEN),
        admin_token=SecretStr(ADMIN_TOKEN),
        deployed_commit="ab" * 32,
        api_requests_per_minute=100_000,
    )
    with TestClient(create_app(settings)) as client:
        yield client


def auth(token: str = MODELS_TOKEN, **headers: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **headers}


ZIP = "application/zip"


def test_the_routes_need_the_models_or_admin_token(server: TestClient) -> None:
    assert server.get(URL).status_code == 401
    assert server.get(URL, headers=auth("wrong")).status_code == 401
    assert server.get(URL, headers=auth()).status_code == 200
    assert server.get(URL, headers=auth(ADMIN_TOKEN)).status_code == 200
    # The models token is not the admin token: no accounts with it.
    assert server.get("/api/v1/admin/accounts", headers=auth()).status_code == 401


def test_an_upload_through_the_api_goes_live(server: TestClient, tmp_path: Path) -> None:
    new = write_models(tmp_path / "pc" / "models-x", strength=3.0)
    answer = server.post(URL, headers=auth(**{"Content-Type": ZIP}), content=zip_of(new).read())
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["status"] == "present"
    assert body["models"]["digest"] == folder_digest(new)[1]
    assert body["models"]["previous"] is True
    assert server.get("/healthz").json()["models"] == "present"
    assert server.post(f"{URL}/rollback", headers=auth()).status_code == 200


def test_the_api_refuses_bad_uploads_and_keeps_the_live_models(
    server: TestClient, live: Path
) -> None:
    before = folder_digest(live)[1]
    bad = zipped({"archetypes.json": "[]", "adp.json": "{}"}).read()
    assert server.post(URL, headers=auth(), content=bad).status_code == 415
    answer = server.post(URL, headers=auth(**{"Content-Type": ZIP}), content=bad)
    assert answer.status_code == 422
    assert str(live) not in answer.text  # no path in what the caller is told
    big = {"Content-Type": ZIP, "Content-Length": str(model_upload.MAX_UPLOAD_BYTES + 1)}
    assert server.post(URL, headers=auth(**big), content=b"x").status_code == 413
    assert folder_digest(live)[1] == before
    assert server.post(f"{URL}/rollback", headers=auth()).status_code == 409  # nothing kept


@pytest.mark.parametrize(
    "settings",
    [
        {"model_uploads": False, "models_token": SecretStr(MODELS_TOKEN)},  # not the volume's
        {"model_uploads": True},  # no token that may do it
    ],
)
def test_the_routes_exist_only_when_uploads_are_on(
    fake_sleeper: FakeSleeperAPI, live: Path, settings: dict[str, Any]
) -> None:
    app = create_app(Settings(environment="test", models_dir=live, **settings))
    with TestClient(app) as client:
        assert client.get(URL, headers=auth()).status_code == 404


def test_a_short_models_token_stops_a_production_server() -> None:
    settings = Settings(environment="production", models_token=SecretStr("short"))
    assert "ONTHECLOCK_MODELS_TOKEN is too short" in (settings.api_token_problem or "")
    token = SecretStr(MODELS_TOKEN)
    same = Settings(environment="production", models_token=token, api_token=token)
    assert "must not be the same" in (same.api_token_problem or "")


@pytest.mark.parametrize("stored", ["\ufeff" + MODELS_TOKEN, " \ufeff" + MODELS_TOKEN + "\r\n"])
def test_a_byte_order_mark_from_windows_powershell_is_not_part_of_the_token(
    monkeypatch: pytest.MonkeyPatch, stored: str
) -> None:
    # Windows PowerShell 5.1 puts a BOM before text it pipes to `railway variable set
    # --stdin`; the stored variable then never matched what the PC sends (12-15 401s).
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", stored)
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", "\ufeff")
    settings = Settings(environment="test")
    assert settings.models_token is not None
    assert settings.models_token.get_secret_value() == MODELS_TOKEN
    assert settings.admin_token is None  # a lone BOM is no token


def test_a_byte_order_mark_in_the_data_key_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    # The AES key comes from the exact text: a key stored with a BOM must still open
    # what it sealed.
    key = "\ufeff" + "k" * 43
    monkeypatch.setenv("ONTHECLOCK_DATA_KEY", key + "\r\n")
    settings = Settings(environment="test")
    assert settings.data_key is not None
    assert settings.data_key.get_secret_value() == key
    monkeypatch.setenv("ONTHECLOCK_DATA_KEY", "  ")
    assert Settings(environment="test").data_key is None


# --------------------------------------------------------------------- promote


class FakeServer:
    """The server's models routes, in memory: holds the last folder's digest."""

    def __init__(
        self, digest: str | None = None, *, reachable: bool = True, drafts: int | None = 0
    ) -> None:
        self.digest = digest
        self.reachable = reachable
        self.drafts = drafts
        self.uploads = 0
        # What /healthz says for ``models``: None follows the digest; "none": no answer.
        self.health_answer: str | None = None
        self.refuse = 0  # an HTTP status to answer an upload with

    def drafts_under_way(self) -> int | None:
        return self.drafts if self.reachable else None

    def health(self) -> dict[str, Any] | None:
        if not self.reachable or self.health_answer == "none":
            return None
        models = self.health_answer or ("present" if self.digest else "missing")
        return {"models": models, "liveDrafts": self.drafts, "status": "ok"}

    def call(
        self, method: str, path: str, content: bytes | None = None
    ) -> tuple[int, dict[str, Any] | str]:
        if not self.reachable:
            return 0, "could not reach the server (ConnectError)"
        if method == "POST" and path == "" and content is not None:
            self.uploads += 1
            if self.refuse:
                return self.refuse, "the models do not load there"
            with zipfile.ZipFile(io.BytesIO(content)) as bundle:
                folder = Path(os.environ["FAKE_SERVER_DIR"]) / f"up{self.uploads}"
                folder.mkdir(parents=True)
                bundle.extractall(folder)
            self.digest = folder_digest(folder)[1]
        models = {"digest": self.digest} if self.digest else None
        return 200, {"status": "present" if self.digest else "missing", "models": models}


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("FAKE_SERVER_DIR", str(tmp_path / "server"))
    folder = tmp_path / "data"
    write_models(folder / "models-good")
    (folder / "promote").mkdir()
    return folder


def request(data: Path, request_id: str, **body: Any) -> Path:
    path = data / "promote" / f"{request_id}.json"
    path.write_text(json.dumps({"id": request_id, **body}))
    return path


def done(data: Path, request_id: str) -> dict[str, Any]:
    record: dict[str, Any] = json.loads(
        (data / "promote" / "done" / f"{request_id}.json").read_text()
    )
    return record


def test_promote_pushes_a_good_request_once(data: Path) -> None:
    server = FakeServer()
    request(data, "p1", models="models-good", note="test")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert server.uploads == 1
    record = done(data, "p1")
    assert record["status"] == "pushed"
    assert record["request"]["note"] == "test"
    assert not (data / "promote" / "p1.json").exists()
    # The same folder again: the server already has it, nothing is sent.
    request(data, "p2", models="models-good")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert server.uploads == 1
    assert done(data, "p2")["status"] == "already-live"


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"models": "models-missing"}, "is not a folder"),
        ({"models": "../models-good"}, "models must name"),
        ({"models": "models-good/../models-good"}, "models must name"),
        ({"models": "data"}, "models must name"),
        ({"models": "models-good", "command": "rm"}, "unknown fields"),
        ({"models": 5}, "models must name"),
    ],
)
def test_promote_refuses_requests_it_should_not_act_on(
    data: Path, body: dict[str, Any], reason: str
) -> None:
    server = FakeServer()
    request(data, "bad", **body)
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    assert server.uploads == 0
    record = done(data, "bad")
    assert record["status"] == "refused"
    assert reason in record["message"]


def test_promote_refuses_a_file_named_unlike_its_id_and_junk(data: Path) -> None:
    (data / "promote" / "x.json").write_text(json.dumps({"id": "y", "models": "models-good"}))
    (data / "promote" / "junk.json").write_text("not json")
    assert models_cli.promote(FakeServer(), data) == 1  # type: ignore[arg-type]
    assert "named <id>.json" in done(data, "x")["message"]
    assert "not JSON" in done(data, "junk")["message"]


def test_promote_refuses_a_folder_reached_through_a_link(data: Path, tmp_path: Path) -> None:
    outside = write_models(tmp_path / "elsewhere" / "models-out")
    try:
        (data / "models-linked").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this system can't make links")
    request(data, "link", models="models-linked")
    assert models_cli.promote(FakeServer(), data) == 1  # type: ignore[arg-type]
    assert "directly in the data folder" in done(data, "link")["message"]


def test_promote_refuses_models_that_do_not_load_here(data: Path) -> None:
    broken = data / "models-broken"
    broken.mkdir()
    (broken / "archetypes.json").write_text("[]")
    (broken / "adp.json").write_text("{}")
    server = FakeServer()
    request(data, "broken", models="models-broken")
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    assert server.uploads == 0
    assert "do not load" in done(data, "broken")["message"]


def test_promote_keeps_a_request_the_server_could_not_get(data: Path) -> None:
    request(data, "later", models="models-good")
    assert models_cli.promote(FakeServer(reachable=False), data) == 1  # type: ignore[arg-type]
    assert (data / "promote" / "later.json").exists()  # tried again next run
    assert not (data / "promote" / "done").exists()


def test_promote_waits_while_a_draft_is_under_way(data: Path) -> None:
    request(data, "wait", models="models-good")
    server = FakeServer(drafts=2)
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert server.uploads == 0
    assert (data / "promote" / "wait.json").exists()  # tried again next run
    server.drafts = None  # the server can't say: wait too, and say so
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    assert server.uploads == 0
    server.drafts = 0
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert server.uploads == 1
    assert done(data, "wait")["status"] == "pushed"


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, '{"status": "ok", "liveDrafts": 3}', 3),
        (200, '{"status": "ok", "liveDrafts": 0}', 0),
        (200, '{"status": "ok"}', None),  # details hidden (token not taken): wait
        (503, '{"liveDrafts": 0}', None),
        (200, "not json", None),
        (200, "[0]", None),
        (200, '{"liveDrafts": -1}', None),
        (200, '{"liveDrafts": true}', None),
        (200, '{"liveDrafts": "0"}', None),
    ],
)
def test_the_draft_count_is_read_strictly(
    monkeypatch: pytest.MonkeyPatch, status: int, body: str, expected: int | None
) -> None:
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        assert request.headers["Authorization"] == f"Bearer {MODELS_TOKEN}"
        return httpx.Response(status, content=body.encode())

    real = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer), **kw)
    )
    assert models_cli.Server("https://x.test", MODELS_TOKEN).drafts_under_way() == expected
    assert seen == ["https://x.test/healthz"]


def test_the_draft_count_is_none_when_the_server_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    real = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(refuse), **kw)
    )
    assert models_cli.Server("https://x.test", MODELS_TOKEN).drafts_under_way() is None


def test_promote_without_requests_does_nothing(data: Path, tmp_path: Path) -> None:
    assert models_cli.promote(FakeServer(), data) == 0  # type: ignore[arg-type]
    assert models_cli.promote(FakeServer(), tmp_path / "nothing") == 0  # type: ignore[arg-type]


# ------------------------------------------------- the CLI against the real server


class _Borrowed:
    """Stands in for ``httpx.Client(...)``: lends the test client without closing it."""

    def __init__(self, client: TestClient) -> None:
        self.client = client

    def __call__(self, **_: object) -> _Borrowed:
        return self

    def __enter__(self) -> TestClient:
        return self.client

    def __exit__(self, *_: object) -> None:
        return None


def test_the_cli_pushes_checks_and_rolls_back_through_the_api(
    server: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(httpx, "Client", _Borrowed(server))
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", MODELS_TOKEN)
    new = write_models(tmp_path / "pc" / "models-cli", strength=4.0)
    base = ["admin", "models"]
    where = ["--server", "http://localhost"]
    # The server's own models are no folder of this PC, which would ask for a large run.
    skip = ["--skip-replay", "--note", "a test"]
    assert main([*base, "push", str(new), *where, *skip]) == 0
    assert "is live on the server" in capsys.readouterr().out
    assert main([*base, "push", str(new), *where]) == 0
    assert "already has" in capsys.readouterr().out
    assert main([*base, "status", *where]) == 0
    assert folder_digest(new)[1] in capsys.readouterr().out
    assert main([*base, "rollback", *where]) == 0
    assert main([*base, "push", str(tmp_path / "nothing"), *where]) == 1
    # promote reads the server's own draft count from /healthz
    assert models_cli.Server("http://localhost", MODELS_TOKEN).drafts_under_way() == 0


def test_the_cli_needs_a_token_and_https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ONTHECLOCK_MODELS_TOKEN", raising=False)
    monkeypatch.delenv("ONTHECLOCK_ADMIN_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="ONTHECLOCK_MODELS_TOKEN"):
        main(["admin", "models", "status", "--server", "https://example.invalid"])
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", MODELS_TOKEN)
    with pytest.raises(SystemExit, match="https"):
        main(["admin", "models", "status", "--server", "http://example.invalid"])


def test_the_cli_says_when_the_server_has_no_models_routes(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(create_app(Settings(environment="test"))) as client:
        monkeypatch.setattr(httpx, "Client", _Borrowed(client))
        status, answer = models_cli.Server("http://localhost", MODELS_TOKEN).call("GET", "")
    assert status == 404
    assert "ONTHECLOCK_MODELS_TOKEN" in str(answer)


# ---------------------------------------------------------------------- resend


NOW = datetime(2027, 3, 3, 12, 0, tzinfo=UTC)


def sent_once(data: Path) -> FakeServer:
    """A server that took models-good through a promote, so the PC remembers it."""
    server = FakeServer()
    request(data, "p1", models="models-good")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    return server


def lose_disk(server: FakeServer) -> None:
    server.digest = None


def test_a_send_that_worked_is_remembered_with_its_hash(data: Path) -> None:
    sent_once(data)
    assert models_cli.remembered_send(data) == (
        "models-good",
        folder_digest(data / "models-good")[1],
    )
    # A refused request remembers nothing new.
    request(data, "bad", models="models-nope")
    models_cli.promote(FakeServer(), data)  # type: ignore[arg-type]
    assert models_cli.remembered_send(data) is not None
    assert models_cli.remembered_send(data)[0] == "models-good"  # type: ignore[index]


def test_a_push_by_hand_is_remembered_too(data: Path) -> None:
    assert models_cli.remembered_send(data) is None
    assert models_cli.push(FakeServer(), data / "models-good") == 0  # type: ignore[arg-type]
    assert models_cli.remembered_send(data) is not None


def test_a_server_without_models_gets_the_remembered_folder_again(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server = sent_once(data)
    lose_disk(server)
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert server.uploads == 2
    assert server.health()["models"] == "present"  # type: ignore[index]
    assert "resend models-good: pushed" in capsys.readouterr().out


def test_resend_sends_nothing_when_nothing_is_missing(data: Path) -> None:
    server = sent_once(data)
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert server.uploads == 1


@pytest.mark.parametrize(
    ("answer", "text"),
    [
        ("none", "did not answer"),
        ("unknown", "'unknown'"),
        ("unreadable", "'unreadable'"),
        ("present", "'present'"),
    ],
)
def test_resend_acts_only_on_missing(
    data: Path, capsys: pytest.CaptureFixture[str], answer: str, text: str
) -> None:
    server = sent_once(data)
    lose_disk(server)
    server.health_answer = answer
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert server.uploads == 1
    assert text in capsys.readouterr().out


@pytest.mark.parametrize("drafts", [1, 3, None])
def test_resend_waits_for_a_live_draft_or_no_count(data: Path, drafts: int | None) -> None:
    server = sent_once(data)
    lose_disk(server)
    server.drafts = drafts
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert server.uploads == 1


def test_resend_with_nothing_remembered_says_what_to_run(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server = FakeServer()
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert server.uploads == 0
    out = capsys.readouterr().out
    assert "Set-Content" in out
    assert str(data / "promote") in out


def test_resend_never_sends_a_changed_folder(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server = sent_once(data)
    lose_disk(server)
    other = data / "models-good"
    victim = next(path for path in sorted(other.iterdir()) if path.suffix != ".json")
    victim.write_bytes(victim.read_bytes() + b"x")
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert server.uploads == 1
    assert "not sent" in capsys.readouterr().out


def test_resend_never_sends_a_half_deleted_or_missing_folder(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server = sent_once(data)
    lose_disk(server)
    (data / "models-good" / model_upload.REQUIRED[0]).unlink()
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert "not sent" in capsys.readouterr().out
    shutil.rmtree(data / "models-good")
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert "is gone" in capsys.readouterr().out
    assert server.uploads == 1


def test_two_resends_on_one_day_after_a_failed_send_try_once(data: Path) -> None:
    server = sent_once(data)
    lose_disk(server)
    server.refuse = 503
    assert models_cli.resend(server, data, NOW) == 1  # type: ignore[arg-type]
    assert server.uploads == 2
    server.refuse = 0
    assert models_cli.resend(server, data, NOW.replace(hour=20)) == 0  # type: ignore[arg-type]
    assert server.uploads == 2  # the second run the same day sent nothing
    assert models_cli.resend(server, data, NOW + timedelta(days=1)) == 0  # type: ignore[arg-type]
    assert server.uploads == 3  # next day it tries again, and it works


def test_a_server_that_unreachable_counts_as_the_days_try(data: Path) -> None:
    server = sent_once(data)
    lose_disk(server)
    original = server.call

    def flaky(
        method: str, path: str, content: bytes | None = None
    ) -> tuple[int, dict[str, Any] | str]:
        if method == "GET":
            return 0, "could not reach the server (ConnectError)"
        return original(method, path, content)

    server.call = flaky  # type: ignore[method-assign]
    assert models_cli.resend(server, data, NOW) == 1  # type: ignore[arg-type]
    assert models_cli.resend(server, data, NOW.replace(hour=13)) == 0  # type: ignore[arg-type]
    assert server.uploads == 1


def test_a_wrong_token_is_not_a_reason_to_stop_trying(data: Path) -> None:
    server = sent_once(data)
    lose_disk(server)
    server.refuse = 401
    assert models_cli.resend(server, data, NOW) == 1  # type: ignore[arg-type]
    server.refuse = 0
    assert models_cli.resend(server, data, NOW + timedelta(days=1)) == 0  # type: ignore[arg-type]
    assert server.uploads == 3


def test_models_the_server_turned_down_are_not_sent_every_day(data: Path) -> None:
    server = sent_once(data)
    lose_disk(server)

    def turn_down(
        method: str, path: str, content: bytes | None = None
    ) -> tuple[int, dict[str, Any] | str]:
        if method == "POST":
            server.uploads += 1
            return 422, "the models do not load there"
        return 200, {"status": "missing", "models": None}

    server.call = turn_down  # type: ignore[method-assign]
    assert models_cli.resend(server, data, NOW) == 1  # type: ignore[arg-type]
    for day in range(1, 5):
        assert models_cli.resend(server, data, NOW + timedelta(days=day)) == 0  # type: ignore[arg-type]
    assert server.uploads == 2  # one in promote, one refused resend, none after


def test_a_rolled_back_model_does_not_come_back_after_a_lost_disk(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server = sent_once(data)  # A is remembered
    digest_a = folder_digest(data / "models-good")[1]
    write_models(data / "models-newer", strength=4.0)
    request(data, "p2", models="models-newer")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert models_cli.remembered_send(data)[0] == "models-newer"  # type: ignore[index]
    server.digest = digest_a  # the owner rolled back to A on the server
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert models_cli.remembered_send(data) == ("models-good", digest_a)
    assert "remembered that one" in capsys.readouterr().out
    lose_disk(server)
    uploads = server.uploads
    assert models_cli.resend(server, data, NOW + timedelta(hours=1)) == 0  # type: ignore[arg-type]
    assert server.uploads == uploads + 1
    assert server.digest == digest_a  # A came back, not the newer one


def test_a_rolled_back_model_whose_folder_is_gone_forgets_the_memory(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server = sent_once(data)
    digest_a = folder_digest(data / "models-good")[1]
    write_models(data / "models-newer", strength=4.0)
    request(data, "p2", models="models-newer")
    models_cli.promote(server, data)  # type: ignore[arg-type]
    server.digest = digest_a
    shutil.rmtree(data / "models-good")
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert models_cli.remembered_send(data) is None
    assert "forgot what was remembered" in capsys.readouterr().out
    lose_disk(server)
    uploads = server.uploads
    assert models_cli.resend(server, data, NOW + timedelta(hours=1)) == 0  # type: ignore[arg-type]
    assert server.uploads == uploads
    assert "nothing remembered" in capsys.readouterr().out


def test_a_folder_turned_down_once_is_sent_again_after_a_push_that_went_through(
    data: Path,
) -> None:
    server = sent_once(data)
    lose_disk(server)
    server.refuse = 422
    assert models_cli.resend(server, data, NOW) == 1  # type: ignore[arg-type]
    assert models_cli.resend(server, data, NOW + timedelta(days=1)) == 0  # type: ignore[arg-type]
    assert server.uploads == 2  # blocked: not sent again
    server.refuse = 0
    assert models_cli.push(server, data / "models-good") == 0  # type: ignore[arg-type]
    lose_disk(server)  # a month later
    uploads = server.uploads
    assert models_cli.resend(server, data, NOW + timedelta(days=30)) == 0  # type: ignore[arg-type]
    assert server.uploads == uploads + 1


def test_a_resend_through_the_command_line_against_the_real_server(
    fake_sleeper: FakeSleeperAPI,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", MODELS_TOKEN)
    data = tmp_path / "pc"
    folder = write_models(data / "models-cli", strength=4.0)
    where = ["--server", "http://localhost"]

    def settings(models_dir: Path) -> Settings:
        return Settings(
            environment="test",
            models_dir=models_dir,
            model_uploads=True,
            models_token=SecretStr(MODELS_TOKEN),
            deployed_commit="ab" * 32,
            api_requests_per_minute=100_000,
        )

    # A server that has models: a send is remembered, a resend sends nothing.
    first_dir = tmp_path / "first"
    write_models(first_dir)
    with TestClient(create_app(settings(first_dir))) as client:
        monkeypatch.setattr(httpx, "Client", _Borrowed(client))
        skip = ["--skip-replay", "--note", "a test"]
        assert main(["admin", "models", "push", str(folder), *where, *skip]) == 0
        assert models_cli.remembered_send(data) == ("models-cli", folder_digest(folder)[1])
        capsys.readouterr()
        assert main(["admin", "models", "resend", *where, "--data", str(data)]) == 0
        assert "'present'" in capsys.readouterr().out
    # The disk is lost: a new server with no models says "missing" and the command fills it.
    empty = tmp_path / "empty"
    with TestClient(create_app(settings(empty))) as client:
        monkeypatch.setattr(httpx, "Client", _Borrowed(client))
        assert client.get("/healthz", headers=auth()).json()["models"] == "missing"
        assert main(["admin", "models", "resend", *where, "--data", str(data)]) == 0
        assert "resend models-cli: pushed" in capsys.readouterr().out
        health = client.get("/healthz", headers=auth()).json()
        assert health["models"] == "present"
        assert models_cli.Server("http://localhost", MODELS_TOKEN).health()["models"] == "present"  # type: ignore[index]
        # The same day again: nothing sent, and the command says so.
        assert main(["admin", "models", "resend", *where, "--data", str(data)]) == 0
    # Without --data the command says what it needs.
    with pytest.raises(SystemExit, match="needs --data"):
        main(["admin", "models", "resend", *where])


def _started(live: Path) -> Settings:
    return Settings(
        environment="test",
        models_dir=live,
        model_uploads=True,
        models_token=SecretStr(MODELS_TOKEN),
        deployed_commit="ab" * 32,
    )


def test_a_swap_cut_short_is_not_reported_as_missing(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    live = write_models(tmp_path / "bundle" / "models")
    live.rename(live.with_name("models.prev"))  # a stop between an upload's two renames
    with TestClient(create_app(_started(live))) as client:
        assert (live / "archetypes.json").is_file()  # the start did put it back
        assert client.get("/healthz").json()["models"] == "present"


def test_the_models_read_at_start_are_kept(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    live = write_models(tmp_path / "bundle" / "models")
    app = create_app(_started(live))
    with TestClient(app):
        assert app.state.model_swapper.store._loaded is not None, "read, then thrown away"
