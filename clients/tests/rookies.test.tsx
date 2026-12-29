/** The Rookies page (issue #2146), on made-up players. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardFetch } from "../src/board/load";
import type { Rookie, RookiesOut } from "../src/core/api.gen";
import { RookiesApp } from "../src/rookies/RookiesApp";
import { chartWords, inOrder, movedWords, whereWords } from "../src/rookies/words";

afterEach(cleanup);

class Memory {
  private readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "k" })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

function rookie(n: number, over: Partial<Rookie> = {}): Rookie {
  return {
    playerId: `sleeper:${n}`,
    name: `Rook ${n}`,
    position: "RB",
    team: "KC",
    valueRank: n * 10,
    adp: n * 12,
    adpChange: null,
    points: 150,
    injury: null,
    depth: 2,
    draftRound: 1,
    draftPick: 12,
    undrafted: false,
    ...over,
  };
}

const LIST: RookiesOut = {
  season: 2027,
  lastSeason: false,
  teams: 12,
  ppr: 1,
  adpSeason: null,
  adpDays: 7,
  depthDate: "2027-08-19",
  players: [
    rookie(1, { adp: 90 }),
    rookie(2, {
      position: "WR",
      adp: 30,
      adpChange: 4,
      depth: null,
      draftPick: null,
      undrafted: true,
    }),
  ],
  unnumbered: [
    rookie(3, { name: "Late Arrival", valueRank: null, adp: null, points: null, depth: null }),
  ],
};

function server(list: RookiesOut = LIST, status = 200) {
  const asked: string[] = [];
  const puts: unknown[] = [];
  const fetch: BoardFetch = (url, init) => {
    asked.push(url);
    const json = (body: unknown, code = 200) =>
      Promise.resolve({ status: code, json: () => Promise.resolve(body) });
    if (url.includes("/api/v1/board/notes/") && init.method === "PUT") {
      const body = JSON.parse(init.body ?? "{}") as { tag: string | null; note: string };
      puts.push(body);
      return json({ playerId: "sleeper:1", ...body, updatedAt: "2027-08-20T00:00:00Z" });
    }
    if (url.includes("/api/v1/board/notes")) return json([]);
    if (url.includes("/api/v1/rookies")) return json(list, status);
    return json({}, 404);
  };
  return { fetch, asked, puts };
}

const show = (fetch: BoardFetch) =>
  render(<RookiesApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);

const names = (): string[] =>
  [...document.querySelectorAll(".otr-name b")].map((b) => b.textContent);

describe("the words", () => {
  it("says where he stands, leaving out what isn't known", () => {
    expect(whereWords(rookie(1, { adp: 61, valueRank: 48 }))).toBe(
      "2nd on the depth chart · picked 12th by his club · usually goes 61st · we rank him 48th",
    );
    expect(
      whereWords(rookie(1, { depth: null, draftPick: null, undrafted: true, adp: null })),
    ).toBe("Not drafted by a club · we rank him 10th");
    expect(
      whereWords(rookie(1, { depth: null, draftPick: null, adp: null, valueRank: null })),
    ).toBe("");
  });

  it("says how the average pick moved", () => {
    expect(movedWords(rookie(1, { adpChange: 4 }), 7)).toBe(
      "Now goes 4 picks earlier than 7 days ago",
    );
    expect(movedWords(rookie(1, { adpChange: -1 }), 1)).toBe(
      "Now goes 1 pick later than 1 day ago",
    );
    expect(movedWords(rookie(1, { adpChange: 0.2 }), 7)).toBe("");
    expect(movedWords(rookie(1, { adpChange: 4 }), null)).toBe("");
  });

  it("orders by average pick with the never-picked last, and dates the charts", () => {
    const list = [rookie(1, { adp: null }), rookie(2, { adp: 50 }), rookie(3, { adp: 5 })];
    expect(inOrder(list, "adp").map((r) => r.name)).toEqual(["Rook 3", "Rook 2", "Rook 1"]);
    expect(inOrder(list, "rank")).toBe(list);
    expect(chartWords(LIST)).toContain("as of August 19.");
    expect(chartWords({ ...LIST, depthDate: null })).toBe("Depth charts can't be read right now.");
  });
});

describe("RookiesApp", () => {
  it("lists them by rank, switches to average pick and filters by position", async () => {
    const { fetch, asked } = server();
    show(fetch);
    await screen.findByRole("heading", { name: "2027 rookies" });
    expect(asked.filter((u) => u.includes("/rookies?"))).toEqual([
      expect.stringMatching(/scoring=\w+&teams=\d+$/),
    ]);
    expect(names()).toEqual(["Rook 1", "Rook 2", "Late Arrival"]);
    expect(screen.getByRole("heading", { name: "No numbers yet" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Average pick" }));
    expect(names()).toEqual(["Rook 2", "Rook 1", "Late Arrival"]);

    const positions = screen.getByRole("group", { name: "Position" });
    expect(within(positions).queryByRole("button", { name: "QB" })).toBeNull();
    fireEvent.click(within(positions).getByRole("button", { name: "WR" }));
    expect(names()).toEqual(["Rook 2"]);
    expect(screen.queryByRole("heading", { name: "No numbers yet" })).toBeNull();
  });

  it("puts a rookie on the list the Board keeps", async () => {
    const { fetch, puts } = server();
    show(fetch);
    const star = await screen.findByRole("button", { name: "Rook 1 on my list" });
    fireEvent.click(star);
    await waitFor(() => expect(puts).toEqual([{ tag: "target", note: "" }]));
    expect(star.getAttribute("aria-pressed")).toBe("true");
  });

  it("says when these are last season's, and offers another try when it can't be read", async () => {
    show(server({ ...LIST, season: 2026, lastSeason: true }).fetch);
    await screen.findByRole("heading", { name: "Last season's rookies" });
    cleanup();
    show(server(LIST, 503).fetch);
    expect(await screen.findByRole("button", { name: /try again/i })).toBeTruthy();
  });
});

describe("the average picks' own year", () => {
  it("is said when it isn't the numbers' year", async () => {
    show(server({ ...LIST, adpSeason: "2027" }).fetch);
    expect(await screen.findByText("Average picks are from early 2027 drafts.")).toBeTruthy();
  });

  it("is left unsaid otherwise", async () => {
    show(server().fetch);
    await screen.findByRole("heading", { name: "2027 rookies" });
    expect(screen.queryByText(/Average picks are from/)).toBeNull();
  });
});
