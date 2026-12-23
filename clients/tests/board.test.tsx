import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import { barPercent, dropText } from "../src/board/views";
import { boardPath, loadBoard, saveNote, type BoardFetch } from "../src/board/load";
import { changeText, gaps, gapText, movers, roundPick, tiersOf, visible } from "../src/board/model";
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
    ...extra,
  };
}

const BOARD: BoardOut = {
  season: "2027",
  standsInFor: null,
  unread: false,
  source: "madeup",
  teams: 12,
  ppr: 1,
  passTd: 4,
  superflex: false,
  listField: "adp_ppr",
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
    expect(dropText([at(120), at(100)], [at(88.4)])).toBe("next tier is 12 lower");
    expect(dropText([at(120), at(100)], [at(99.6)])).toBe("");
    expect(dropText([at(120)], undefined)).toBe("");
    expect(dropText([], [at(50)])).toBe("");
  });
  it("keeps a value bar between 2 and 100 percent of the top player's", () => {
    expect(barPercent(50, 100)).toBe(50);
    expect(barPercent(0, 100)).toBe(2);
    expect(barPercent(-5, 100)).toBe(2);
    expect(barPercent(150, 100)).toBe(100);
  });
});

describe("BoardApp", () => {
  it("shows tiers, the other views, and saves a note with its badge", async () => {
    const { fetch, puts } = server();
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText("Overall tiers");
    expect(screen.getByText("Tier 1")).toBeTruthy();
    expect(screen.getByText("4 players in 2 tiers")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Add note on Player 1" }));
    fireEvent.click(screen.getByLabelText("Target"));
    fireEvent.input(screen.getByLabelText("Note (only you see it)"), {
      target: { value: "my guy" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("“my guy”");
    expect(puts).toEqual([{ tag: "target", note: "my guy" }]);

    fireEvent.click(screen.getByRole("button", { name: "Sleepers & reaches" }));
    const sleepers = screen.getByRole("region", { name: /Sleepers/ });
    expect(within(sleepers).getByText("Player 2")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "ADP movers" }));
    expect(
      within(screen.getByRole("region", { name: /Rising/ })).getByText("Player 2"),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "My notes" }));
    expect(
      within(screen.getByRole("region", { name: "My notes" })).getByText("Player 1"),
    ).toBeTruthy();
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
    expect(screen.getByText("6 players in 2 tiers")).toBeTruthy(); // the unavailable one is no tier
    expect(screen.getByTitle(/Hurt Star is listed IR/)).toBeTruthy();
    expect(screen.getByText(/✚ Questionable/)).toBeTruthy();
    expect(screen.getByText(/kept out of the tiers/)).toBeTruthy();
    expect(screen.queryByText(/as of 2026/)).toBeNull(); // the draft's own season: no caveat
  });

  it("only badges a status from a season that stands in, and keeps the rank", async () => {
    const injured: BoardOut = {
      ...BOARD,
      season: "2026",
      standsInFor: "2027",
      players: [player(1), player(5, { name: "Hurt Star", injury: "IR" })],
    };
    const { fetch } = server(injured);
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText("Overall tiers");
    expect(screen.getByText(/✚ IR \(as of 2026\)/)).toBeTruthy();
    expect(screen.getByTitle(/Hurt Star was listed IR last season: still ranked/)).toBeTruthy();
    expect(screen.queryByText("Injured, not tiered")).toBeNull();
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
