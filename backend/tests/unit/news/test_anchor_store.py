"""Anchors in the store and in a run: stamping, checking, and every way to forge one."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from ontheclock.news import anchor
from ontheclock.news.anchor import Anchor, Authority, imprint_of
from ontheclock.news.collect import Run, collect
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.fetch import Fetcher
from tests.unit.news.fake_tsa import FakeTsa
from tests.unit.news.test_anchor import Handler, _nonce_in, client_for, fake_answer

T0 = datetime(2027, 3, 1, 9, 0, tzinfo=UTC)
STAMPED = T0 + timedelta(days=3, minutes=1)  # shortly after the third line was added
NOW = T0 + timedelta(days=4)
TSA_A, TSA_B = FakeTsa(name="A"), FakeTsa(name="B", intermediate=True)


def authority(name: str, tsa: FakeTsa) -> Authority:
    return Authority(
        name, f"https://{name}.example/tsr", "terms", date(2026, 12, 22), tsa.root_sha256,
        root_pem=tsa.root_pem,
    )  # fmt: skip


AUTH = (authority("a", TSA_A), authority("b", TSA_B))
TSAS = {"a.example": TSA_A, "b.example": TSA_B}


def tsa_handler(
    seen: list[str], fail: frozenset[str] = frozenset(), when: datetime = STAMPED
) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host in fail:
            return httpx.Response(503)
        import ontheclock.news.anchor as module

        _, content, _ = module._read(request.content, 0)
        items = module._children(content)
        imprint = module._children(items[1][1])[1][1]
        nonce = int.from_bytes(items[2][1], "big")
        return httpx.Response(200, content=TSAS[request.url.host].answer(imprint, nonce, when))

    return handler


def filled(root: Path) -> EvidenceStore:
    store = EvidenceStore(root)
    for i in range(3):
        store.append("s", f"https://x/{i}", f"body {i}".encode(), T0 + timedelta(days=i))
    store.checkpoint(date(2027, 3, 3))
    return store


def run_collect(
    store: EvidenceStore,
    handler: Handler,
    authorities: tuple[Authority, ...] = AUTH,
    fetcher: Fetcher | None = None,
) -> Run:
    clock = lambda: T0 + timedelta(days=3)  # noqa: E731
    return collect(store, fetcher or Fetcher(), [], [2027], clock, authorities, client_for(handler))


TRUST = {"a": [TSA_A.root], "b": [TSA_B.root]}


def problems(store: EvidenceStore) -> list[str]:
    return store.verify(now=NOW, trust=TRUST).problems


def test_a_run_stamps_the_head_with_every_authority_once(tmp_path: Path) -> None:
    store = filled(tmp_path)
    seen: list[str] = []
    run = run_collect(store, tsa_handler(seen))
    assert seen == ["a.example", "b.example"]
    assert run.anchors == [
        "anchor a: stamped seq 3 at 2027-03-04 09:01 UTC, signature checked",
        "anchor b: stamped seq 3 at 2027-03-04 09:01 UTC, signature checked",
    ]
    anchors, cut = store.anchors()
    assert not cut
    assert [(a.seq, a.authority, a.file) for a in anchors] == [
        (3, "a", "anchors/3-a.tsr"),
        (3, "b", "anchors/3-b.tsr"),
    ]
    report = store.verify(now=NOW, trust=TRUST)
    assert report.problems == []
    assert any(
        "2 signature-checked timestamp anchor(s); latest covers seq 3" in n for n in report.notes
    )
    assert not any("NOT signature-checked" in n for n in report.notes)
    again = run_collect(store, tsa_handler(seen))
    assert again.anchors == ["anchor a: already stamped seq 3", "anchor b: already stamped seq 3"]
    assert seen == ["a.example", "b.example"]


def test_one_authority_failing_does_not_stop_the_other_or_the_run(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run = run_collect(store, tsa_handler([], fail=frozenset({"a.example"})))
    assert run.anchors[0] == "anchor a: failed (HTTP 503)"
    assert run.anchors[1].startswith("anchor b: stamped")
    assert [a.authority for a in store.anchors()[0]] == ["b"]
    assert not (tmp_path / "anchors/3-a.tsr").exists()
    later = run_collect(store, tsa_handler([]))
    assert later.anchors[0].startswith("anchor a: stamped")
    assert later.anchors[1] == "anchor b: already stamped seq 3"


def test_a_new_head_is_stamped_again_and_an_empty_log_is_not(tmp_path: Path) -> None:
    seen: list[str] = []
    assert run_collect(EvidenceStore(tmp_path / "e"), tsa_handler(seen)).anchors == []
    assert seen == []
    store = filled(tmp_path / "s")
    run_collect(store, tsa_handler(seen))
    store.append("s", "https://x/4", b"more", T0 + timedelta(days=3, seconds=30))
    run_collect(store, tsa_handler(seen))
    keys = sorted((a.seq, a.authority) for a in store.anchors()[0])
    assert keys == [(3, "a"), (3, "b"), (4, "a"), (4, "b")]
    assert problems(store) == []


def test_no_authorities_means_no_requests_and_a_note(tmp_path: Path) -> None:
    store = filled(tmp_path)
    assert run_collect(store, tsa_handler([]), authorities=()).anchors == []
    assert store.verify(now=NOW, trust=TRUST).notes == [
        "no timestamp anchors: only a checkpoint copied out proves anything"
    ]


# ------------------------------------------------------------ forged and damaged anchors


def test_an_unsigned_answer_is_never_kept(tmp_path: Path) -> None:
    """The probe from the review of PR 451: a well-formed answer nobody signed."""
    store = filled(tmp_path)

    def forger(request: httpx.Request) -> httpx.Response:
        nonce = _nonce_in(request.content)
        _, content, _ = anchor._read(request.content, 0)
        imprint = anchor._children(anchor._children(content)[1][1])[1][1]
        return httpx.Response(200, content=fake_answer(imprint, nonce, "20260301120000Z"))

    run = run_collect(store, forger, authorities=AUTH[:1])
    assert run.anchors[0].startswith("anchor a: failed (the answer is not a timestamp token")
    assert store.anchors()[0] == []
    assert not (tmp_path / "anchors").exists()


def add_forged(store: EvidenceStore, authority: str, answer: bytes, when: datetime) -> None:
    head = store.records()[2].hash
    sha = hashlib.sha256(answer).hexdigest()
    file = f"anchors/3-{authority}.tsr"
    store.add_anchor(Anchor(3, head, authority, when, file, sha), answer)


def test_verify_rejects_an_anchor_nobody_signed(tmp_path: Path) -> None:
    store = filled(tmp_path)
    imprint = imprint_of(3, store.records()[2].hash)
    forged = fake_answer(imprint, None, "20260301120000Z")  # nine months before the log
    add_forged(store, "a", forged, datetime(2026, 3, 1, 12, tzinfo=UTC))
    found = store.verify(now=NOW, trust={"a": [TSA_A.root]}).problems
    assert any("anchor a for seq 3:" in p for p in found)
    # and with no pinned root at all, the date alone already shows it
    assert any("older than the line it stamps" in p for p in store.verify(now=NOW).problems)


def test_verify_rejects_a_swapped_answer_even_with_a_matching_line(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run_collect(store, tsa_handler([]), authorities=AUTH[:1])
    assert problems(store) == []
    head = store.records()[2].hash
    # another authority's key signs the same digest and time; the line is rewritten to match
    answer = TSA_B.answer(imprint_of(3, head), None, STAMPED)
    (tmp_path / "anchors/3-a.tsr").write_bytes(answer)
    line = Anchor(3, head, "a", STAMPED, "anchors/3-a.tsr", hashlib.sha256(answer).hexdigest())
    (tmp_path / "anchors.jsonl").write_text(line.to_json() + "\n")
    found = problems(store)
    assert any("the signer does not chain to a trusted root" in p for p in found), found


def test_an_honest_stamp_stays_good_after_the_signing_certificate_expires(tmp_path: Path) -> None:
    old = FakeTsa(signer_not_after=STAMPED + timedelta(hours=1))  # expires soon after
    store = filled(tmp_path)
    head = store.records()[2].hash
    add_forged(store, "o", old.answer(imprint_of(3, head), None, STAMPED), STAMPED)
    later = NOW + timedelta(days=900)  # long after the certificate expired
    assert store.verify(now=later, trust={"o": [old.root]}).problems == []
    # a stamp dated after the certificate expired is not good
    late = old.answer(imprint_of(3, head), None, STAMPED + timedelta(hours=2))
    add_forged(store, "late", late, STAMPED + timedelta(hours=2))
    found = store.verify(now=later, trust={"o": [old.root], "late": [old.root]}).problems
    assert any("anchor late" in p and "not valid at the time stamped" in p for p in found)


def test_the_time_of_a_stamp_is_held_to_the_log(tmp_path: Path) -> None:
    store = filled(tmp_path)
    head = store.records()[2].hash

    def stamp(authority: str, when: datetime) -> list[str]:
        add_forged(store, authority, TSA_A.answer(imprint_of(3, head), None, when), when)
        return store.verify(now=NOW, trust={authority: [TSA_A.root]}).problems

    last = T0 + timedelta(days=2)  # when the third line was fetched
    assert stamp("ok1", last) == []  # exactly when the line was fetched
    assert stamp("ok2", last - timedelta(seconds=59)) == []  # a minute of clock skew is allowed
    early = [p for p in stamp("early", last - timedelta(minutes=2)) if "early" in p]
    assert early
    assert "older than the line it stamps" in early[0]
    assert NOW + timedelta(seconds=59) > NOW
    assert all("future" not in p for p in stamp("soon", NOW + timedelta(seconds=59)))
    future = [p for p in stamp("future", NOW + timedelta(minutes=2)) if "future" in p]
    assert future
    assert "dated in the future" in future[0]


def _second_stamp(store: EvidenceStore, seconds_after_first: int) -> list[str]:
    run_collect(store, tsa_handler([]), authorities=AUTH[:1])  # seq 3, stamped at STAMPED
    store.append("s", "https://x/4", b"more", T0 + timedelta(days=3, seconds=30))
    head = store.records()[3].hash
    when = STAMPED + timedelta(seconds=seconds_after_first)
    answer = TSA_A.answer(imprint_of(4, head), None, when)
    sha = hashlib.sha256(answer).hexdigest()
    store.add_anchor(Anchor(4, head, "a", when, "anchors/4-a.tsr", sha), answer)
    return store.verify(now=NOW, trust=TRUST).problems


def test_a_later_line_cannot_be_stamped_before_an_earlier_one(tmp_path: Path) -> None:
    found = _second_stamp(filled(tmp_path), -300)
    assert "anchor for seq 4 is dated before the one for seq 3" in found


def test_a_minute_of_clock_difference_between_stamps_is_allowed(tmp_path: Path) -> None:
    assert _second_stamp(filled(tmp_path / "a"), -59) == []
    found = _second_stamp(filled(tmp_path / "b"), -61)
    assert "anchor for seq 4 is dated before the one for seq 3" in found


def test_verify_catches_every_way_an_anchor_can_be_wrong(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run_collect(store, tsa_handler([]), authorities=AUTH[:1])
    tsr = tmp_path / "anchors/3-a.tsr"
    good = tsr.read_bytes()
    line = (tmp_path / "anchors.jsonl").read_text()
    stored = store.anchors()[0][0]
    assert problems(store) == []
    tsr.write_bytes(good + b"\x00")
    assert any("signed answer was changed" in p for p in problems(store))
    tsr.write_bytes(good)
    tsr.unlink()
    assert any("signed answer is missing" in p for p in problems(store))
    tsr.write_bytes(good)

    def rewrite(**changes: object) -> list[str]:
        fields = {**json.loads(line), **changes}
        (tmp_path / "anchors.jsonl").write_text(json.dumps(fields, sort_keys=True) + "\n")
        return problems(store)

    assert any("the log no longer holds that line" in p for p in rewrite(head="cd" * 32))
    assert any("the log no longer holds that line" in p for p in rewrite(seq=9))
    assert any("time on the line" in p for p in rewrite(genTime="2027-03-05T00:00:00Z"))
    assert any("signed answer is missing" in p for p in rewrite(file="anchors/other.tsr"))
    (tmp_path / "anchors.jsonl").write_text(line + "garbage\n" + line)
    assert any("bad anchor line" in p for p in problems(store))
    (tmp_path / "anchors.jsonl").write_text(line.replace('", "', '","'))
    assert any("not exactly what the store writes" in p for p in problems(store))
    store.log.write_text("\n".join(store.log.read_text().splitlines()[:1]) + "\n")
    (tmp_path / "anchors.jsonl").write_text(line)
    assert any("the log no longer holds that line" in p for p in problems(store))
    assert stored.seq == 3


def test_a_cut_off_last_anchor_line_is_a_note_then_cut_before_the_next(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run_collect(store, tsa_handler([]), authorities=AUTH[:1])
    with (tmp_path / "anchors.jsonl").open("ab") as handle:
        handle.write(b'{"authority": "b", "fi')
    report = store.verify(now=NOW, trust=TRUST)
    assert report.problems == []
    assert any("anchors.jsonl is cut off" in n for n in report.notes)
    run_collect(store, tsa_handler([]), authorities=AUTH)
    assert [a.authority for a in store.anchors()[0]] == ["a", "b"]
    assert problems(store) == []


def test_the_note_names_the_latest_stamp_not_the_first(tmp_path: Path) -> None:
    store = filled(tmp_path)
    head = store.records()[2].hash
    for name, when in (("early", STAMPED), ("late", STAMPED + timedelta(hours=5))):
        add_forged(store, name, TSA_A.answer(imprint_of(3, head), None, when), when)
    trust = {"early": [TSA_A.root], "late": [TSA_A.root]}
    notes = store.verify(now=NOW + timedelta(days=1), trust=trust).notes
    assert any("by late" in n and "14:01 UTC" in n for n in notes)


def test_an_anchor_for_the_same_seq_but_another_head_does_not_count(tmp_path: Path) -> None:
    store = filled(tmp_path)
    answer = TSA_A.answer(imprint_of(3, "ab" * 32), None, STAMPED)
    store.add_anchor(
        Anchor(3, "ab" * 32, "a", STAMPED, "anchors/3-a.tsr", hashlib.sha256(answer).hexdigest()),
        answer,
    )
    run = run_collect(store, tsa_handler([]), authorities=AUTH[:1])
    assert run.anchors[0].startswith("anchor a: stamped seq 3")  # not "already stamped"


# ------------------------------------------------------------ the roots


ROOT_URL = "https://root.example/cacert.pem"


def fetched_authority(sha: str | None = None) -> Authority:
    return Authority(
        "a", "https://a.example/tsr", "terms", date(2026, 12, 22), sha or TSA_A.root_sha256,
        root_url=ROOT_URL,
    )  # fmt: skip


def root_fetcher(body: bytes, seen: list[str]) -> Fetcher:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=body)

    return Fetcher(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda s: None,
        min_interval=0,
    )


def test_a_missing_root_is_fetched_once_and_kept_only_if_it_is_the_pinned_one(
    tmp_path: Path,
) -> None:
    store = filled(tmp_path)
    seen: list[str] = []
    run = run_collect(
        store,
        tsa_handler([]),
        (fetched_authority(),),
        root_fetcher(TSA_A.root_pem.encode(), seen),
    )
    assert run.anchors == ["anchor a: stamped seq 3 at 2027-03-04 09:01 UTC, signature checked"]
    assert seen == [ROOT_URL]
    assert (tmp_path / "roots/a.pem").read_text() == TSA_A.root_pem
    assert problems(store) == []
    # the root now on disk is used without another fetch
    store.append("s", "https://x/4", b"more", T0 + timedelta(days=3, seconds=30))
    run_collect(store, tsa_handler([]), (fetched_authority(),), root_fetcher(b"", seen))
    assert seen == [ROOT_URL]


def test_a_root_that_is_not_the_pinned_one_is_never_kept_or_trusted(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run = run_collect(
        store,
        tsa_handler([]),
        (fetched_authority(),),
        root_fetcher(TSA_B.root_pem.encode(), []),
    )
    assert "signature NOT checked yet (no root)" in run.anchors[0]
    assert not (tmp_path / "roots").exists()
    notes = store.verify(now=NOW).notes
    assert any("1 anchor(s) NOT signature-checked" in n for n in notes)
    assert problems(store) == []
    # a file put there by hand must have the pinned hash too
    (tmp_path / "roots").mkdir()
    (tmp_path / "roots/freetsa.pem").write_text(TSA_B.root_pem)
    found = store.verify(now=NOW).problems
    assert any("root certificate for freetsa is not the pinned one" in p for p in found)


def test_a_root_that_cannot_be_fetched_does_not_stop_the_stamp(tmp_path: Path) -> None:
    store = filled(tmp_path)

    def down(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    fetcher = Fetcher(
        client=httpx.Client(transport=httpx.MockTransport(down)),
        sleep=lambda s: None,
        min_interval=0,
    )
    run = run_collect(store, tsa_handler([]), (fetched_authority(),), fetcher)
    assert "signature NOT checked yet (no root)" in run.anchors[0]
    assert len(store.anchors()[0]) == 1


def test_a_bad_signature_with_a_fetched_root_is_never_kept(tmp_path: Path) -> None:
    store = filled(tmp_path)

    def wrong_signer(request: httpx.Request) -> httpx.Response:
        _, content, _ = anchor._read(request.content, 0)
        items = anchor._children(content)
        imprint = anchor._children(items[1][1])[1][1]
        nonce = int.from_bytes(items[2][1], "big")
        return httpx.Response(200, content=TSA_B.answer(imprint, nonce, STAMPED))

    run = run_collect(
        store,
        wrong_signer,
        (fetched_authority(),),
        root_fetcher(TSA_A.root_pem.encode(), []),
    )
    assert "does not chain to a trusted root" in run.anchors[0] or "not good" in run.anchors[0]
    assert run.anchors[0].startswith("anchor a: failed")
    assert store.anchors()[0] == []


def test_the_stamp_note_says_when_roots_are_missing_for_an_unknown_authority(
    tmp_path: Path,
) -> None:
    store = filled(tmp_path)
    head = store.records()[2].hash
    add_forged(store, "stranger", TSA_A.answer(imprint_of(3, head), None, STAMPED), STAMPED)
    report = store.verify(now=NOW)
    assert report.problems == []
    assert any("1 anchor(s) NOT signature-checked" in n for n in report.notes)


@pytest.mark.parametrize("bad", ["x", ""])
def test_the_roots_folder_name_is_fixed(bad: str, tmp_path: Path) -> None:
    from ontheclock.news.evidence import ROOTS

    assert ROOTS == "roots"
    assert bad != ROOTS


def test_anchors_listed_out_of_order_are_not_called_out_of_order(tmp_path: Path) -> None:
    store = filled(tmp_path)
    store.append("s", "https://x/4", b"more", T0 + timedelta(days=3, seconds=30))
    for seq, when in ((4, STAMPED + timedelta(hours=1)), (3, STAMPED)):  # seq 4 listed first
        head = store.records()[seq - 1].hash
        answer = TSA_A.answer(imprint_of(seq, head), None, when)
        sha = hashlib.sha256(answer).hexdigest()
        store.add_anchor(Anchor(seq, head, "a", when, f"anchors/{seq}-a.tsr", sha), answer)
    assert problems(store) == []


def test_an_anchor_that_fails_without_a_root_still_counts_as_unchecked(tmp_path: Path) -> None:
    store = filled(tmp_path)
    head = store.records()[2].hash
    early = T0 - timedelta(days=30)  # older than the line: a problem, and no root to check with
    add_forged(store, "stranger", TSA_A.answer(imprint_of(3, head), None, early), early)
    report = store.verify(now=NOW, trust={})
    assert any("older than the line it stamps" in p for p in report.problems)
    assert any("1 anchor(s) NOT signature-checked" in n for n in report.notes)


def test_an_unchecked_anchor_is_never_called_a_stamp(tmp_path: Path) -> None:
    """The probe from the second review: a forged anchor for an authority whose root is
    not on disk used to read `latest covers seq N, stamped ... by freetsa`."""
    store = filled(tmp_path)
    head = store.records()[2].hash
    forged = fake_answer(imprint_of(3, head), None, "20270304090100Z")
    add_forged(store, "freetsa", forged, STAMPED)
    report = store.verify(now=NOW)  # the real registry: no FreeTSA root in this folder
    assert not any("latest covers" in n for n in report.notes)
    assert report.notes[0].startswith("no timestamp anchor is signature-checked: nothing here")
    assert any("1 anchor(s) NOT signature-checked or not good" in n for n in report.notes)


def test_a_checked_anchor_next_to_an_unchecked_one_is_reported_alone(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run_collect(store, tsa_handler([]), authorities=AUTH[:1])
    head = store.records()[2].hash
    add_forged(store, "stranger", fake_answer(imprint_of(3, head), None), STAMPED)
    notes = store.verify(now=NOW, trust={"a": [TSA_A.root]}).notes
    assert any("1 signature-checked timestamp anchor(s); latest covers seq 3" in n for n in notes)
    assert any("1 anchor(s) NOT signature-checked or not good" in n for n in notes)
    assert not any("by stranger" in n for n in notes)


def test_a_bad_anchor_is_not_counted_as_checked(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run_collect(store, tsa_handler([]), authorities=AUTH[:1])
    report = store.verify(now=NOW, trust={"a": [TSA_B.root]})  # the wrong root
    assert report.problems
    assert report.notes[0].startswith("no timestamp anchor is signature-checked")


# ------------------------------------------------------------ http (DigiCert's address)


def over_http(name: str, tsa: FakeTsa) -> Authority:
    return replace(authority(name, tsa), url=f"http://{name}.example")


@pytest.mark.parametrize("fault", ["signature", "nonce", "digest", "timeout"])
def test_a_bad_answer_over_http_is_not_kept_and_the_other_is_still_asked(
    tmp_path: Path, fault: str
) -> None:
    store = filled(tmp_path)
    seen: list[str] = []
    good = tsa_handler(seen)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != "a.example":
            return good(request)
        assert request.url.scheme == "http"
        _, content, _ = anchor._read(request.content, 0)
        items = anchor._children(content)
        imprint = anchor._children(items[1][1])[1][1]
        nonce = int.from_bytes(items[2][1], "big")
        if fault == "timeout":
            raise httpx.ConnectTimeout("slow")
        # "signature": everything right, but signed by someone else's key
        answer = (TSA_B if fault == "signature" else TSA_A).answer(
            imprint_of(9, "0" * 64) if fault == "digest" else imprint,
            7 if fault == "nonce" else nonce,
            STAMPED,
        )
        return httpx.Response(200, content=answer)

    run = run_collect(store, handler, (over_http("a", TSA_A), over_http("b", TSA_B)))
    assert run.anchors[0].startswith("anchor a: failed (")
    assert run.anchors[1].endswith("signature checked")
    assert [a.authority for a in store.anchors()[0]] == ["b"]
    assert not (tmp_path / "anchors/3-a.tsr").exists()


def test_a_good_answer_over_http_is_kept(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run = run_collect(store, tsa_handler([]), (over_http("a", TSA_A),))
    assert run.anchors == ["anchor a: stamped seq 3 at 2027-03-04 09:01 UTC, signature checked"]
    assert problems(store) == []


def test_an_http_authority_without_a_shipped_root_is_never_asked(tmp_path: Path) -> None:
    store = filled(tmp_path)
    seen: list[str] = []
    plain = replace(fetched_authority(), url="http://a.example")
    run = run_collect(store, tsa_handler(seen), (plain,), root_fetcher(TSA_A.root_pem.encode(), []))
    assert run.anchors == ["anchor a: failed (authorities are reached over https only)"]
    assert seen == []
    assert store.anchors()[0] == []


def test_a_root_is_never_fetched_over_http(tmp_path: Path) -> None:
    store = filled(tmp_path)
    seen: list[str] = []
    plain = replace(fetched_authority(), root_url="http://a.example/cacert.pem")
    run = run_collect(store, tsa_handler([]), (plain,), root_fetcher(TSA_A.root_pem.encode(), seen))
    assert "signature NOT checked yet (no root)" in run.anchors[0]
    assert seen == []
    assert not (tmp_path / "roots").exists()
