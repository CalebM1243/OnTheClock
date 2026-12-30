import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { beforeAll, afterEach, describe, expect, it, vi } from "vitest";

import { BOARD_CSS } from "../src/board/styles";
import { BoardApp } from "../src/board/BoardApp";
import { barPercent, dropText } from "../src/board/views";
import { boardPath, loadBoard, saveNote, type BoardFetch } from "../src/board/load";
import {
  changeText,
  gaps,
  isBargain,
  isOverpriced,
  gapText,
  hurtTargets,
  hurtTargetsText,
  movers,
  roundPick,
  tiersOf,
  visible,
} from "../src/board/model";
import type { BoardOut, BoardPlayer, NoteOut } from "../src/core/api.gen";
import { DraftStore } from "../src/core/state";
import { fetchTags, readTags, tagsById } from "../src/core/tags";
import { buildView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { DraftRelay, type PagePort } from "../src/extension/relay";
import type { ToPage } from "../src/extension/protocol";
import { loadSetup } from "../src/site/league-setup";
import { LivePanel } from "../src/ui/LivePanel";
import { NOW, demo } from "./helpers";
import { loadLeagueForm } from "../src/site/league-form-later";

// What "Change" opens is a script of its own: here before the page is drawn.
beforeAll(async () => void (await loadLeagueForm()));

afterEach(cleanup);

function player(n: number, extra: Partial<BoardPlayer> = {}): BoardPlayer {
  return {
    playerId: `sleeper:${n}`,
    name: `Player ${n}`,
    position: n % 2 === 0 ? "RB" : "WR",
    team: "KC",
    points: 300 - n,
    value: 100 - n,
    valueRank: n,
    overallTier: n <= 2 ? 1 : 2,
    positionTier: 1,
    adp: n,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
    bye: null,
    ...extra,
  };
}

const BOARD: BoardOut = {
  season: "2027",
  standsInFor: null,
  picksFrom: "sleeper",
  unread: false,
  source: "madeup",
  teams: 12,
  ppr: 1,
  passTd: 4,
  superflex: false,
  listField: "adp_ppr",
  adpSeason: "2027",
  researchUsed: false,
  adpDays: 7,
  historyDays: 8,
  replacement: { RB: 150 },
  players: [
    player(1),
    player(2, { label: "sleeper", adpGap: 20, adp: 22, adpChange: 6 }),
    player(3, { label: "overvalued", adpGap: -15, adp: 1, adpChange: -4 }),
    player(4, { name: "Zed Back", team: "BUF" }),
  ],
};

class Memory {
  readonly items = new Map<string, string>();
  getItem(key: string): string | null {
    return this.items.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.items.set(key, value);
  }
  removeItem(key: string): void {
    this.items.delete(key);
  }
}

describe("the links under the Board", () => {
  afterEach(() => vi.useRealTimers());

  it.each([
    ["2026-12-27", false],
    ["2027-01-02", true],
    ["2027-06-30", true],
    ["2027-08-20", false],
  ])("on %s offers next season's first picks: %s", (day, offered) => {
    vi.useFakeTimers({ now: new Date(`${day}T12:00:00`), toFake: ["Date"] });
    const fetch: BoardFetch = () => new Promise(() => {});
    const storage = new Memory();
    storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24) }));
    render(<BoardApp serverUrl="https://otc.example" storage={storage} fetch={fetch} />);
    const under = screen.getByRole("navigation", { name: "More draft pages" });
    expect(within(under).queryByText("Next season's first picks") !== null).toBe(offered);
    expect(within(under).getByText("NFL schedule and byes")).toBeTruthy();
  });
});

describe("board model", () => {
  it("filters by position and search, and groups tiers in order", () => {
    expect(visible(BOARD.players, "RB", "").map((p) => p.valueRank)).toEqual([2, 4]);
    expect(visible(BOARD.players, "all", "zed").map((p) => p.valueRank)).toEqual([4]);
    expect(visible(BOARD.players, "all", "buf").map((p) => p.valueRank)).toEqual([4]);
    const tiers = tiersOf(BOARD.players, "all");
    expect(tiers.map((t) => [t.number, t.players.length])).toEqual([
      [1, 2],
      [2, 2],
    ]);
    expect(tiersOf(BOARD.players, "RB")).toHaveLength(1);
  });

  it("lists sleepers, overvalued players and movers, biggest first", () => {
    const g = gaps(BOARD.players);
    expect(g.sleepers.map((p) => p.valueRank)).toEqual([2]);
    expect(g.overvalued.map((p) => p.valueRank)).toEqual([3]);
    const m = movers(BOARD.players);
    expect(m.rising.map((p) => p.valueRank)).toEqual([2]);
    expect(m.falling.map((p) => p.valueRank)).toEqual([3]);
  });

  it("calls nobody a bargain whose value is 0 or less", () => {
    const worthless = player(9, { label: "sleeper", adpGap: 40, value: -13 });
    const nothing = player(8, { label: "sleeper", adpGap: 30, value: 0 });
    const good = player(2, { label: "sleeper", adpGap: 20, value: 5 });
    expect(gaps([worthless, nothing, good]).sleepers).toEqual([good]);
    expect([worthless, nothing, good].map(isBargain)).toEqual([false, false, true]);
  });

  it("lists as overpriced only who goes inside the draft, the earliest first", () => {
    const late = (rank: number, adp: number | null) =>
      player(rank, { label: "overvalued", adp, adpGap: -rank });
    const all = [late(1, 201), late(2, 160), late(3, 19), late(4, 161), late(5, null)];
    // 10 teams, 16 rounds; 8 teams, 10 rounds; 14 teams, 20 rounds.
    expect(gaps(all, 160).overvalued.map((p) => p.valueRank)).toEqual([3, 2]);
    expect(gaps(all, 80).overvalued.map((p) => p.valueRank)).toEqual([3]);
    expect(gaps(all, 280).overvalued.map((p) => p.valueRank)).toEqual([3, 2, 4, 1]);
    expect(isOverpriced(late(1, 160), 160)).toBe(true);
    expect(isOverpriced(late(1, 161), 160)).toBe(false);
  });

  it("says gaps, moves and draft slots in words", () => {
    expect(gapText(player(2, { adpGap: 20 }))).toBe("Goes 20 picks later than we rank him");
    expect(gapText(player(2, { adpGap: -1 }))).toBe("Goes 1 pick earlier than we rank him");
    expect(gapText(player(2, { adp: null, adpGap: null }))).toBe("");
    expect(changeText(player(2, { adpChange: 4 }), 7)).toBe("Up 4 places in 7 days");
    expect(changeText(player(2, { adpChange: -1 }), 1)).toBe("Down 1 place in 1 day");
    expect(changeText(player(2, { adpChange: 0.4 }), 7)).toBe("");
    expect(roundPick(26, 12)).toBe("3.02");
    expect(roundPick(12, 12)).toBe("1.12");
    expect(roundPick(null, 12)).toBe("–");
  });
});

describe("board loading", () => {
  it("asks with the format only: no league anything", () => {
    const path = boardPath({ scoring: "std", superflex: true, teams: 14, passTd: 6 });
    expect(path).toBe("/api/v1/board?scoring=std&superflex=true&teams=14&pass_td=6");
  });

  it("turns each answer into what the page shows, and sends the key only over https", async () => {
    const seen: Record<string, string>[] = [];
    const answer =
      (status: number, body: unknown): BoardFetch =>
      (_url, init) => {
        seen.push(init.headers);
        return Promise.resolve({ status, json: () => Promise.resolve(body) });
      };
    const https = "https://otc.example";
    expect(
      await loadBoard(answer(200, BOARD), https, "k", {
        scoring: "ppr",
        superflex: false,
        teams: 12,
        passTd: 4,
      }),
    ).toEqual({
      kind: "ok",
      value: BOARD,
    });
    expect(seen[0]?.Authorization).toBe("Bearer k");
    expect(
      (
        await loadBoard(answer(200, { nope: 1 }), https, "k", {
          scoring: "ppr",
          superflex: false,
          teams: 12,
          passTd: 4,
        })
      ).kind,
    ).toBe("problem");
    expect(
      await loadBoard(answer(401, null), https, "k", {
        scoring: "ppr",
        superflex: false,
        teams: 12,
        passTd: 4,
      }),
    ).toEqual({
      kind: "needs-key",
      wrongKey: true,
    });
    expect(
      (
        await loadBoard(answer(503, null), https, "k", {
          scoring: "ppr",
          superflex: false,
          teams: 12,
          passTd: 4,
        })
      ).kind,
    ).toBe("problem");
    await loadBoard(answer(200, BOARD), "http://otc.example", "k", {
      scoring: "ppr",
      superflex: false,
      teams: 12,
      passTd: 4,
    });
    expect(seen.at(-1)?.Authorization).toBeUndefined();
    const broken: BoardFetch = () => Promise.reject(new Error("offline"));
    expect(
      (
        await loadBoard(broken, https, "k", {
          scoring: "ppr",
          superflex: false,
          teams: 12,
          passTd: 4,
        })
      ).kind,
    ).toBe("problem");
  });

  it("gives up after its timeout", async () => {
    const never: BoardFetch = (_url, init) =>
      new Promise((_resolve, reject) =>
        init.signal?.addEventListener("abort", () => reject(new Error("aborted"))),
      );
    expect(
      (
        await loadBoard(
          never,
          "https://x.example",
          "",
          { scoring: "ppr", superflex: false, teams: 12, passTd: 4 },
          5,
        )
      ).kind,
    ).toBe("problem");
  });

  it("a removed note comes back as null", async () => {
    const ok: BoardFetch = () =>
      Promise.resolve({ status: 200, json: () => Promise.resolve(null) });
    expect(await saveNote(ok, "https://x.example", "", "sleeper:1", null, "")).toEqual({
      kind: "ok",
      value: null,
    });
  });
});

function server(
  board: BoardOut = BOARD,
  notes: NoteOut[] = [],
): { fetch: BoardFetch; puts: unknown[] } {
  const puts: unknown[] = [];
  const fetch: BoardFetch = (url, init) => {
    const json = (body: unknown) =>
      Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    if (url.includes("/api/v1/board/notes/") && init.method === "PUT") {
      const body = JSON.parse(init.body ?? "{}") as { tag: string | null; note: string };
      puts.push(body);
      const id = decodeURIComponent(url.split("/").at(-1) ?? "");
      // Both empty removes the note, as the server does.
      if (body.tag === null && body.note === "") return json(null);
      return json({
        playerId: id,
        tag: body.tag,
        note: body.note,
        updatedAt: "2026-12-16T00:00:00Z",
      });
    }
    if (url.endsWith("/api/v1/board/notes")) return json(notes);
    return json(board);
  };
  return { fetch, puts };
}

describe("the board's rows", () => {
  const at = (value: number): ReturnType<typeof player> => player(1, { value });
  it("says how far value falls to the next tier, and nothing when it barely does", () => {
    expect(dropText([at(120), at(100)], [at(88.4)])).toBe("next tier is 12 points lower");
    expect(dropText([at(120), at(100)], [at(99.6)])).toBe("");
    expect(dropText([at(120)], undefined)).toBe("");
    expect(dropText([], [at(50)])).toBe("");
  });
  it("keeps a value bar between 2 and 100 percent of the top player's", () => {
    expect(barPercent(50, 100)).toBe(50);
    expect(barPercent(0, 100)).toBe(0);
    expect(barPercent(-5, 100)).toBe(0);
    expect(barPercent(0.5, 100)).toBe(2);
    expect(barPercent(150, 100)).toBe(100);
  });
});

describe("BoardApp", () => {
  it("shows tiers, the other views, and saves a note with its badge", async () => {
    const { fetch, puts } = server();
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText("Overall tiers");
    expect(screen.getByText("Tier 1")).toBeTruthy();
    expect(screen.getByText(/4 players in \d+ tiers?/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Add note on Player 1" }));
    fireEvent.click(screen.getByLabelText("On my list"));
    fireEvent.input(screen.getByLabelText("Note (only you see it)"), {
      target: { value: "my guy" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("“my guy”");
    expect(puts).toEqual([{ tag: "target", note: "my guy" }]);

    fireEvent.click(screen.getByRole("button", { name: "Bargains" }));
    const sleepers = screen.getByRole("region", { name: /Bargains/ });
    expect(within(sleepers).getByText("Player 2")).toBeTruthy();
    // The line is written from the answer's own `adp`, which the server fills from the list
    // this account may see (test_shown_picks.py).
    expect(sleepers.textContent).toMatch(/Usually \d+\.\d\d, we'd take him \d+\.\d\d/);
    fireEvent.click(screen.getByRole("button", { name: "Movers" }));
    expect(
      within(screen.getByRole("region", { name: /Rising/ })).getByText("Player 2"),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "My list" }));
    // The view's script comes on the first open.
    const mine = await screen.findByRole("region", { name: "My list" });
    expect(within(mine).getByText("Player 1")).toBeTruthy();
  });

  it("draws an empty list for a search with no match, and compares no tiers while searching", async () => {
    const { fetch } = server();
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText(/4 players in \d+ tiers?/);
    expect(screen.queryByText(/^next tier is/)).toBeTruthy();
    const search = screen.getByRole("searchbox");
    fireEvent.input(search, { target: { value: "player" } });
    expect(screen.queryByText(/^next tier is/)).toBeNull();
    fireEvent.input(search, { target: { value: "zzzz" } });
    expect(screen.getByText(/No player or team matches “zzzz”/)).toBeTruthy();
  });

  it("goes back to the list's top when the position changes far down it", async () => {
    const { fetch } = server();
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText(/4 players in \d+ tiers?/);
    const section = document.querySelector(".otb-section") as HTMLElement;
    const scrolled = vi.fn();
    section.scrollIntoView = scrolled;
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(scrolled).not.toHaveBeenCalled();
    section.getBoundingClientRect = () => ({ top: -900 }) as DOMRect;
    fireEvent.click(screen.getByRole("button", { name: "WR" }));
    expect(scrolled).toHaveBeenCalledOnce();
  });

  it("lists injured players apart from the tiers, with a badge", async () => {
    const injured: BoardOut = {
      ...BOARD,
      players: [
        ...BOARD.players,
        player(6, { name: "Maybe Back", injury: "Questionable" }),
        player(5, { name: "Hurt Star", overallTier: 0, positionTier: 0, injury: "IR" }),
      ],
    };
    const { fetch } = server(injured);
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText("Overall tiers");
    expect(screen.getByText("Injured, not tiered")).toBeTruthy();
    expect(screen.getByText(/6 players in \d+ tiers?/)).toBeTruthy(); // the unavailable one is no tier
    expect(screen.getByTitle(/Hurt Star is listed IR/)).toBeTruthy();
    expect(screen.getByText("Questionable")).toBeTruthy();
    expect(screen.getByText(/kept out of the tiers/)).toBeTruthy();
    expect(screen.queryByText(/as of 2026/)).toBeNull(); // the draft's own season: no caveat
  });

  it("only badges a status from a season that stands in, and keeps the rank", async () => {
    const injured: BoardOut = {
      ...BOARD,
      season: "2026",
      standsInFor: "2027",
      adpSeason: "2026", // the new season's list couldn't be read either
      players: [player(1), player(5, { name: "Hurt Star", injury: "IR" })],
    };
    const { fetch } = server(injured);
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText("Overall tiers");
    // Said beside the count, not only in the fold under the list; the other views say it too.
    expect(screen.getByText("· 2026 projections, until 2027's are out")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Movers" }));
    expect(screen.getByText("2026 projections: 2027's aren't out yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Tiers" }));
    expect(screen.getByText("IR, 2026")).toBeTruthy();
    expect(screen.getByTitle(/Hurt Star was listed IR last season: still ranked/)).toBeTruthy();
    expect(screen.queryByText("Injured, not tiered")).toBeNull();
  });

  it("says when the average picks are newer than the points, and shows no bargains", async () => {
    const winter: BoardOut = { ...BOARD, season: "2026", standsInFor: "2027", adpSeason: "2027" };
    const { fetch } = server(winter);
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText("Overall tiers");
    expect(
      screen.getByText("Average picks are from early 2027 drafts, points from 2026."),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Bargains" }));
    expect(screen.getByText("Bargains show once the 2027 projections are out.")).toBeTruthy();
    expect(screen.queryByText("Overpriced")).toBeNull();
  });

  it("remembers the format and asks again when it changes", async () => {
    const storage = new Memory();
    const asked: string[] = [];
    const { fetch } = server();
    const spy: BoardFetch = (url, init) => {
      asked.push(url);
      return fetch(url, init);
    };
    render(<BoardApp serverUrl="https://otc.example" storage={storage} fetch={spy} />);
    await screen.findByText("Overall tiers");
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.change(screen.getByLabelText("Scoring"), { target: { value: "half" } });
    await waitFor(() => expect(asked.some((u) => u.includes("scoring=half"))).toBe(true));
    expect(loadSetup(storage).scoring).toBe("half");
  });

  it("asks for a key when the server wants one", async () => {
    const fetch: BoardFetch = () =>
      Promise.resolve({ status: 401, json: () => Promise.resolve({}) });
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByLabelText("Access key");
  });
});

describe("tags in the live panel", () => {
  it("reads only well-formed notes", () => {
    const good = [{ playerId: "sleeper:1", tag: "avoid", note: "no", updatedAt: "x" }];
    expect(readTags(good)).toEqual([{ playerId: "sleeper:1", tag: "avoid", note: "no" }]);
    expect(readTags([{ playerId: "sleeper:1", tag: "bogus", note: "" }])).toBeNull();
    expect(readTags({})).toBeNull();
    expect(readTags(new Array(401).fill(good[0]))).toBeNull();
  });

  it("fetches with the key, and gives null on any failure", async () => {
    const headers: Record<string, string>[] = [];
    const ok = await fetchTags(
      (_url, init) => {
        headers.push(init.headers);
        return Promise.resolve({ status: 200, json: () => Promise.resolve([]) });
      },
      "https://x.example",
      "k",
    );
    expect(ok).toEqual([]);
    expect(headers[0]?.Authorization).toBe("Bearer k");
    expect(
      await fetchTags(
        () => Promise.resolve({ status: 500, json: () => Promise.resolve([]) }),
        "https://x",
        "",
      ),
    ).toBeNull();
    expect(await fetchTags(() => Promise.reject(new Error("x")), "https://x", "")).toBeNull();
  });

  it("the panel shows the person's tag next to the best pick", () => {
    const store = new DraftStore();
    for (const message of demoMessages(demo()))
      store.dispatch({ kind: "message", message, heardAt: NOW });
    const best = buildView(store.state, 7, NOW).advice.best;
    expect(best).not.toBeNull();
    const tags = tagsById([{ playerId: best?.playerId ?? "", tag: "target", note: "draft him" }]);
    render(
      <LivePanel
        store={store}
        slot={7}
        now={() => NOW}
        tags={tags}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
        initialTab="advice"
      />,
    );
    const badge = screen.getAllByText("Target")[0];
    expect(badge?.getAttribute("title")).toBe("draft him");
  });

  it("the worker reads the tags once per watch and passes them to the page", async () => {
    const got: ToPage[] = [];
    const port: PagePort = { postMessage: (m) => void got.push(m), disconnect: () => undefined };
    const fetchTagsFn = vi.fn(() =>
      Promise.resolve({
        status: 200,
        json: () => Promise.resolve([{ playerId: "sleeper:9", tag: "watch", note: "" }]),
      }),
    );
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl: "https://example.test", token: "tok" }),
      openSettings: () => undefined,
      createClient: () => ({
        start: () => undefined,
        retry: () => undefined,
        stop: () => undefined,
        pickSeen: () => true,
        online: () => undefined,
        offline: () => undefined,
      }),
      fetchTags: fetchTagsFn,
    });
    relay.connected(port);
    relay.received(port, { kind: "watch", draftId: "123", slot: 7 });
    await vi.waitFor(() => expect(got.some((m) => m.kind === "tags")).toBe(true));
    expect(got.find((m) => m.kind === "tags")).toEqual({
      kind: "tags",
      tags: [{ playerId: "sleeper:9", tag: "watch", note: "" }],
    });
    expect(fetchTagsFn).toHaveBeenCalledTimes(1);
  });
});

describe("a hurt target", () => {
  const note = (n: number, tag: NoteOut["tag"]): NoteOut => ({
    playerId: `sleeper:${n}`,
    tag,
    note: "",
    updatedAt: "2027-08-01T00:00:00Z",
  });
  const hurt = (n: number, injury = "IR") =>
    player(n, { name: `Hurt ${n}`, overallTier: 0, positionTier: 0, injury });
  const withHurt = (...hurtOnes: BoardPlayer[]): BoardOut => ({
    ...BOARD,
    players: [...BOARD.players, ...hurtOnes],
  });
  const open = async (board: BoardOut, notes: NoteOut[]) => {
    render(
      <BoardApp
        serverUrl="https://otc.example"
        storage={new Memory()}
        fetch={server(board, notes).fetch}
      />,
    );
    await screen.findByText("Overall tiers");
  };

  it("counts only targets who are listed out, never a doubtful or other player", () => {
    const players = [hurt(5), hurt(6, "PUP"), player(7, { injury: "Questionable" }), player(1)];
    const notes = new Map(
      [
        note(5, "target"),
        note(6, "avoid"),
        note(7, "target"),
        note(1, "target"),
        note(9, "target"),
      ].map((n) => [n.playerId, n]),
    );
    const result = hurtTargets(players, notes);
    expect(result.targets).toBe(4); // one is off the board
    expect(result.out.map((p) => p.playerId)).toEqual(["sleeper:5"]);
    expect(hurtTargetsText(result)).toBe("1 of the 4 players on your list is out: Hurt 5 (IR).");
  });

  it("says nothing with no targets, or none hurt", () => {
    expect(hurtTargetsText(hurtTargets([hurt(5)], new Map()))).toBe("");
    const notes = new Map([[note(5, "avoid").playerId, note(5, "avoid")]]);
    expect(hurtTargetsText(hurtTargets([hurt(5)], notes))).toBe("");
  });

  it("matches a tag spelled without the prefix", () => {
    const n: NoteOut = { ...note(5, "target"), playerId: "5" };
    expect(hurtTargets([hurt(5)], new Map([["5", n]])).out).toHaveLength(1);
  });

  it("shows no notice when no target is hurt, though an injured player is on the board", async () => {
    await open(withHurt(hurt(5)), [note(1, "target"), note(5, "avoid")]);
    expect(screen.getByText("Injured, not tiered")).toBeTruthy();
    expect(screen.queryByText(/of your .* target/)).toBeNull();
  });

  it("shows one line above the tiers and on My list, with a way to My list", async () => {
    await open(withHurt(hurt(5)), [note(1, "target"), note(5, "target"), note(2, "target")]);
    expect(
      screen.getByText(/1 of the 3 players on your list is out: Hurt 5 \(IR\)\./),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "See My list" }));
    const mine = screen.getByRole("region", { name: "My list" });
    expect(
      within(mine).getByText(/1 of the 3 players on your list is out: Hurt 5 \(IR\)\./),
    ).toBeTruthy();
    expect(within(mine).queryByRole("button", { name: "See My list" })).toBeNull();
  });

  it("keeps the notice's class apart from the injury badge's", async () => {
    await open(withHurt(hurt(5), player(6, { name: "Maybe Back", injury: "Questionable" })), [
      note(5, "target"),
    ]);
    const notice = screen.getByText(/1 of the 1 player on your list is out/);
    expect(notice.className).toBe("otb-hurt-notice");
    const badge = document.querySelector(".op-injury[data-quiet='true']");
    expect(badge).not.toBeNull();
    expect(BOARD_CSS.match(/\.otb-hurt-notice \{/g)).toHaveLength(1);
  });

  it("names three hurt targets", async () => {
    await open(withHurt(hurt(5), hurt(6, "PUP"), hurt(8, "OUT")), [
      note(5, "target"),
      note(6, "target"),
      note(8, "target"),
      note(1, "target"),
    ]);
    expect(
      screen.getByText(
        /3 of the 4 players on your list are out: Hurt 5 \(IR\), Hurt 6 \(PUP\), Hurt 8 \(OUT\)\./,
      ),
    ).toBeTruthy();
  });

  it("changes neither the order nor the values of the rows", async () => {
    const board = withHurt(hurt(5));
    await open(board, []);
    const plain = screen.getAllByRole("listitem").map((li) => li.textContent);
    cleanup();
    await open(board, [note(5, "target"), note(1, "target")]);
    const tagged = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(tagged.map((t) => t?.replace(/Target|Edit$/g, "").replace(/Note$/, ""))).toEqual(
      plain.map((t) => t?.replace(/Note$/, "")),
    );
  });
});

describe("the star on the Board page", () => {
  const note = (tag: NoteOut["tag"], text = ""): NoteOut => ({
    playerId: "sleeper:1",
    tag,
    note: text,
    updatedAt: "2026-12-16T00:00:00Z",
  });
  const star = (): HTMLElement => screen.getByRole("button", { name: "Player 1 on my list" });
  const pressed = (): string | null => star().getAttribute("aria-pressed");
  const open = async (fetch: BoardFetch): Promise<void> => {
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText(/4 players in \d+ tiers?/, {}, { timeout: 3000 });
  };
  const sent = (puts: unknown[], count: number): Promise<void> =>
    waitFor(() => expect(puts).toHaveLength(count), { timeout: 3000 });
  /** A server whose saves answer only when told to. */
  function held(notes: NoteOut[] = []) {
    const inner = server(BOARD, notes);
    const waiting: ((ok: boolean) => void)[] = [];
    const fetch: BoardFetch = (url, init) => {
      if (init.method !== "PUT") return inner.fetch(url, init);
      return new Promise((resolve) => {
        waiting.push((ok) =>
          resolve(ok ? inner.fetch(url, init) : { status: 500, json: () => Promise.resolve(null) }),
        );
      });
    };
    const answer = async (ok: boolean): Promise<void> => {
      await waitFor(() => expect(waiting.length).toBeGreaterThan(0), { timeout: 3000 });
      await act(() => Promise.resolve(waiting.shift()?.(ok)));
    };
    return { fetch, puts: inner.puts, waiting, answer };
  }

  it("puts a player on the list and takes him off, with no badge to repeat it", async () => {
    const { fetch, puts } = server();
    await open(fetch);
    expect(pressed()).toBe("false");
    fireEvent.click(star());
    expect(pressed()).toBe("true");
    await sent(puts, 1);
    expect(screen.queryByText("On my list")).toBeNull();
    fireEvent.click(star());
    expect(pressed()).toBe("false");
    await sent(puts, 2);
    expect(puts).toEqual([
      { tag: "target", note: "" },
      { tag: null, note: "" },
    ]);
  });

  it.each([
    ["target", "true", null],
    ["sleeper", "true", null],
    ["watch", "true", null],
    ["avoid", "false", "target"],
  ] as const)("starts from the tag %s and keeps the written note", async (tag, shows, sends) => {
    const { fetch, puts } = server(BOARD, [note(tag, "my guy")]);
    await open(fetch);
    await screen.findByText("“my guy”");
    expect(pressed()).toBe(shows);
    fireEvent.click(star());
    await sent(puts, 1);
    expect(puts).toEqual([{ tag: sends, note: "my guy" }]);
    expect(screen.getByText("“my guy”")).toBeTruthy();
  });

  it("waits for the notes before saving, so a note is never written over", async () => {
    const inner = server(BOARD, [note("watch", "keep me")]);
    let release = (): void => undefined;
    const fetch: BoardFetch = (url, init) =>
      url.endsWith("/notes") && init.method !== "PUT"
        ? new Promise((resolve) => {
            release = () => resolve(inner.fetch(url, init));
          })
        : inner.fetch(url, init);
    await open(fetch);
    fireEvent.click(star());
    expect(inner.puts).toEqual([]);
    await act(() => Promise.resolve(void release()));
    await sent(inner.puts, 1);
    expect(inner.puts).toEqual([{ tag: "watch", note: "keep me" }]);
  });

  it("goes back when the save fails, says so, and works on the next tap", async () => {
    const { fetch, answer, puts } = held();
    await open(fetch);
    fireEvent.click(star());
    expect(pressed()).toBe("true");
    await answer(false);
    await waitFor(() => expect(pressed()).toBe("false"));
    expect(star().title).toBe("Not saved. Tap to try again.");
    fireEvent.click(star());
    await answer(true);
    await sent(puts, 1);
    expect(pressed()).toBe("true");
    expect(star().title).toBe("On my list");
  });

  it("ends in the state of the last of two quick presses", async () => {
    const { fetch, answer, puts, waiting } = held();
    await open(fetch);
    fireEvent.click(star());
    await waitFor(() => expect(waiting).toHaveLength(1));
    fireEvent.click(star());
    expect(pressed()).toBe("false");
    // The second waits its turn: two saves are never in the air for one player.
    expect(waiting).toHaveLength(1);
    await answer(true);
    await answer(true);
    await sent(puts, 2);
    expect(puts.at(-1)).toEqual({ tag: null, note: "" });
    expect(pressed()).toBe("false");
  });

  it("says nothing of a failure that a later press has replaced", async () => {
    const { fetch, answer, waiting } = held();
    await open(fetch);
    fireEvent.click(star());
    await waitFor(() => expect(waiting).toHaveLength(1));
    fireEvent.click(star());
    await answer(false);
    await answer(true);
    expect(pressed()).toBe("false");
    expect(star().title).toBe("Add to my list");
  });

  it("keeps a row in My list until its removal is saved", async () => {
    const { fetch, answer } = held([note("target")]);
    await open(fetch);
    fireEvent.click(screen.getByRole("button", { name: "My list" }));
    await screen.findByRole("button", { name: "Player 1 on my list" });
    fireEvent.click(star());
    expect(pressed()).toBe("false");
    await answer(false);
    await waitFor(() => expect(pressed()).toBe("true"));
    expect(star().title).toBe("Not saved. Tap to try again.");
    fireEvent.click(star());
    await answer(true);
    await screen.findByText(/Press the star beside a player/);
  });

  it("is in every view", async () => {
    const { fetch } = server();
    await open(fetch);
    for (const name of ["Bargains", "Movers"]) {
      fireEvent.click(screen.getByRole("button", { name }));
      expect(screen.getAllByRole("button", { name: / on my list$/ }).length).toBeGreaterThan(0);
    }
  });

  it("is not there for a signed-out visitor", async () => {
    const fetch: BoardFetch = () =>
      Promise.resolve({ status: 401, json: () => Promise.resolve({}) });
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText(/sign in/i, { selector: "h1, h2" }, { timeout: 3000 });
    expect(screen.queryByRole("button", { name: / on my list$/ })).toBeNull();
  });
});

describe("the star and the pencil's form", () => {
  it("agree, and a note written after a star keeps the tag", async () => {
    const { fetch, puts } = server();
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText(/4 players in \d+ tiers?/, {}, { timeout: 3000 });
    fireEvent.click(screen.getByRole("button", { name: "Player 1 on my list" }));
    await waitFor(() => expect(puts).toHaveLength(1), { timeout: 3000 });
    fireEvent.click(screen.getByRole("button", { name: "Edit note on Player 1" }));
    expect(screen.getByLabelText<HTMLInputElement>("On my list").checked).toBe(true);
    fireEvent.input(screen.getByLabelText("Note (only you see it)"), {
      target: { value: "my guy" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("“my guy”");
    expect(puts.at(-1)).toEqual({ tag: "target", note: "my guy" });
    expect(screen.getByText("On my list", { selector: ".otb-badge" })).toBeTruthy();
  });
});

describe("the board in draft order", () => {
  // Value order is the reverse of the order they usually go.
  const ORDERED: BoardOut = {
    ...BOARD,
    players: Array.from({ length: 6 }, (_, i) =>
      player(i + 1, { adp: i === 5 ? null : 6 - i, position: i % 2 === 0 ? "RB" : "WR" }),
    ),
  };
  const setup = (extra: object = {}): Memory => {
    const storage = new Memory();
    storage.setItem(
      "ontheclock.setup.v1",
      JSON.stringify({ source: { kind: "typed" }, teams: 4, slot: 2, ...extra }),
    );
    return storage;
  };
  const open = async (storage: Memory, board: BoardOut = ORDERED): Promise<void> => {
    render(
      <BoardApp serverUrl="https://otc.example" storage={storage} fetch={server(board).fetch} />,
    );
    await screen.findByText(/players in \d+ tiers?/, {}, { timeout: 3000 });
  };
  const inOrder = (): void => {
    fireEvent.click(screen.getByRole("button", { name: "In draft order" }));
  };
  const read = (): string[] =>
    [...document.querySelectorAll(".otb-block h3, .otb-block .otb-name")].map(
      (e) => e.textContent ?? "",
    );

  it("sorts by the usual pick, marks the picks and keeps the value rank", async () => {
    await open(setup());
    expect(screen.getByRole("button", { name: "By value" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    inOrder();
    expect(read()).toEqual([
      "Your pick 1.02 2nd overall",
      "Player 5",
      "Player 4",
      "Player 3",
      "Player 2",
      "Player 1",
      "No usual pick",
      "Player 6",
    ]);
    expect(screen.getByText("Where players usually go. It is not our ranking.")).toBeTruthy();
    expect(screen.queryByText(/Set your draft spot/)).toBeNull();
    expect(screen.queryByText("Tier 1")).toBeNull();
    // The big number counts the draft order; our rank moves to the second line.
    expect([...document.querySelectorAll(".otb-rank")].map((n) => n.textContent)).toEqual([
      "1",
      "2",
      "3",
      "4",
      "5",
      "6",
    ]);
    expect(document.querySelector(".otb-ours")?.textContent).toBe("our 5th");
  });

  it("remembers the choice on this device", async () => {
    const storage = setup();
    await open(storage);
    inOrder();
    cleanup();
    render(
      <BoardApp serverUrl="https://otc.example" storage={storage} fetch={server(ORDERED).fetch} />,
    );
    await screen.findByText("Draft order", {}, { timeout: 3000 });
  });

  it("keeps the lines when one position is shown", async () => {
    await open(setup());
    inOrder();
    fireEvent.click(screen.getByRole("button", { name: "WR" }));
    expect(screen.getByText("WR draft order")).toBeTruthy();
    expect(read()).toEqual([
      "Your pick 1.02 2nd overall",
      "Player 4",
      "Player 2",
      "No usual pick",
      "Player 6",
    ]);
  });

  it("asks for the draft spot when it isn't set, and opens it", async () => {
    await open(setup({ slot: 0 }));
    inOrder();
    expect(screen.queryByText(/Your pick/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Set your draft spot" }));
    await screen.findByRole("button", { name: "Done" }, { timeout: 3000 });
  });

  it("is not offered in an auction, or when nobody has a usual pick", async () => {
    await open(setup({ auction: true }));
    expect(screen.queryByRole("button", { name: "In draft order" })).toBeNull();
    cleanup();
    await open(setup(), { ...ORDERED, players: ORDERED.players.map((p) => ({ ...p, adp: null })) });
    expect(screen.queryByRole("button", { name: "In draft order" })).toBeNull();
  });
});

describe("where a player stands at his position, in his view (#1967)", { timeout: 15_000 }, () => {
  const BACKS: BoardOut = {
    ...BOARD,
    players: [1, 2, 3, 4, 5].map((n) =>
      player(n, {
        position: "RB",
        value: 100 - n * 10,
        positionTier: n < 3 ? 1 : 2,
        overallTier: n < 3 ? 1 : 2,
      }),
    ),
  };

  async function view(name: string) {
    const { fetch } = server(BACKS);
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText("Overall tiers");
    fireEvent.click(screen.getByRole("button", { name: `${name}, player details` }));
    return await screen.findByRole("dialog", { name });
  }

  it("shows the chart, the sentences, those around him and his usual pick once", async () => {
    const sheet = await view("Player 1");
    expect(within(sheet).getByText("Running backs by value")).toBeTruthy();
    expect(sheet.querySelectorAll(".otv-drop")).toHaveLength(5);
    expect(sheet.querySelector(".otv-drop-chart")?.getAttribute("aria-hidden")).toBe("true");
    expect(within(sheet).getByText("Next: Player 2, 10 points of value less.")).toBeTruthy();
    expect(within(sheet).getByText("1 more in his tier after him.")).toBeTruthy();
    expect(within(sheet).getByText("1.01")).toBeTruthy(); // his usual pick, once
    expect(within(sheet).queryByText(/^Usually goes at/)).toBeNull();
    expect(within(sheet).getByRole("list").querySelectorAll("li")).toHaveLength(3);
  });

  it("steps to a neighbor in the same view, with his name focused and his note", async () => {
    const sheet = await view("Player 1");
    fireEvent.click(within(sheet).getByRole("button", { name: /Player 3/ }));
    const name = within(sheet).getByRole("heading", { level: 2, name: "Player 3" });
    expect(document.activeElement).toBe(name);
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    expect(within(sheet).getByText("Next: Player 4, 10 points of value less.")).toBeTruthy();
    expect(within(sheet).getByText("2 more in his tier after him.")).toBeTruthy();
    fireEvent.click(within(sheet).getByRole("button", { name: "Write a note" }));
    await waitFor(() => expect(document.activeElement?.id).toBe("otb-note-sleeper3"));
  });
});

describe("one name for My list, and a star in the view (#3155)", { timeout: 15_000 }, () => {
  async function open(board: BoardOut = BOARD, storage = new Memory(), hash = "") {
    history.replaceState(null, "", `/app/board/${hash}`);
    const { fetch, puts } = server(board);
    render(<BoardApp serverUrl="https://otc.example" storage={storage} fetch={fetch} />);
    await screen.findByRole("button", { name: "Tiers" });
    return { puts, storage };
  }
  afterEach(() => history.replaceState(null, "", "/"));

  it("has a star by his name that agrees with the row's, both ways", async () => {
    const { puts } = await open();
    await screen.findByText(/4 players in \d+ tiers?/, {}, { timeout: 3000 });
    const row = (): HTMLElement =>
      screen.getByRole("button", { name: "Player 1 on my list", hidden: true });
    fireEvent.click(screen.getByRole("button", { name: "Player 1, player details" }));
    const sheet = await screen.findByRole("dialog", { name: "Player 1" });
    const star = (): HTMLElement =>
      within(sheet).getByRole("button", { name: "On my list", hidden: true });
    expect(star().getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(star());
    await waitFor(() => expect(row().getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(row());
    await waitFor(() => expect(star().getAttribute("aria-pressed")).toBe("false"));
    await waitFor(() => expect(puts).toHaveLength(2), { timeout: 3000 });
    expect(within(sheet).queryByRole("button", { name: /Follow/ })).toBeNull();
  });

  it.each(["#my-list", "#my-notes"])("opens My list at %s", async (hash) => {
    await open(BOARD, new Memory(), hash);
    expect(await screen.findByRole("heading", { name: "My list" })).toBeTruthy();
    const tab = screen.getByRole("button", { name: "My list" });
    expect(tab.getAttribute("aria-pressed")).toBe("true");
  });

  const none: BoardOut = { ...BOARD, adpDays: null, picksFrom: "ffc" };
  const tab = (): HTMLElement | null => screen.queryByRole("button", { name: "Movers" });

  it("leaves Movers out from the visit after it had nothing to show", async () => {
    const { storage } = await open(none);
    await screen.findByText(/4 players in \d+ tiers?/, {}, { timeout: 3000 });
    expect(tab()).not.toBeNull(); // the row does not move under a thumb
    await waitFor(() => expect(storage.getItem("ontheclock.board.movers.v1")).toBe("none"));
    cleanup();
    await open(none, storage, "#movers");
    expect(tab()).toBeNull();
    expect(await screen.findByText("Moves aren't shown for these average picks.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Tiers" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("still opens an old link to Movers once there are moves", async () => {
    const storage = new Memory();
    storage.setItem("ontheclock.board.movers.v1", "none");
    await open(BOARD, storage, "#movers");
    expect(await screen.findByRole("heading", { name: /Rising/ })).toBeTruthy();
  });
});
