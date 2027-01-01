/** The Rookies page (issue #2146), on made-up players. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BoardFetch } from "../src/board/load";
import type { Rookie, RookiesOut } from "../src/core/api.gen";
import { RookiesApp } from "../src/rookies/RookiesApp";
import { chartWords, depthWords, draftWords, inOrder, movedWords } from "../src/rookies/words";

afterEach(cleanup);
afterEach(() => vi.unstubAllGlobals());

/** A laptop or a phone, as the page asks. */
const window_ = (wide: boolean): void => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: wide && query === "(min-width: 900px)",
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
};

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
  picksFrom: "sleeper",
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
  it("says his place on the chart and in the NFL draft, leaving out what isn't known", () => {
    expect(depthWords(rookie(1, { depth: 1 }))).toBe("RB1");
    expect(depthWords(rookie(1, { depth: null }))).toBe("");
    expect(draftWords(rookie(1, { draftPick: 4 }))).toBe("Round 1, 4th");
    expect(draftWords(rookie(1, { draftPick: 4, draftRound: null }))).toBe("4th");
    expect(draftWords(rookie(1, { draftPick: null, undrafted: true }))).toBe("Undrafted");
    expect(draftWords(rookie(1, { draftPick: null }))).toBe("");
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

  it("orders each way, with the missing last both times, and dates the charts", () => {
    const list = [
      rookie(1, { valueRank: null, adp: null, points: null, draftPick: null }),
      rookie(2, { valueRank: 20, adp: 50, points: 90, draftPick: 40 }),
      rookie(3, { valueRank: 30, adp: 5, points: 200, draftPick: 3 }),
    ];
    const by = (order: Parameters<typeof inOrder>[1], reversed = false): string =>
      inOrder(list, order, reversed)
        .map((r) => r.name.slice(-1))
        .join("");
    expect([by("rank"), by("rank", true)]).toEqual(["231", "321"]);
    expect([by("adp"), by("adp", true)]).toEqual(["321", "231"]);
    expect([by("points"), by("points", true)]).toEqual(["321", "231"]);
    expect([by("draft"), by("draft", true)]).toEqual(["321", "231"]);
    expect(chartWords(LIST)).toContain("as of August 19.");
    expect(chartWords({ ...LIST, depthDate: null })).toBe("Depth charts can't be read right now.");
  });
});

describe("RookiesApp", () => {
  it("lists them by rank, switches to average pick and filters by position", async () => {
    window_(false);
    const { fetch, asked } = server();
    show(fetch);
    await screen.findByRole("heading", { name: "2027 rookies" });
    expect(asked.filter((u) => u.includes("/rookies?"))).toEqual([
      expect.stringMatching(/scoring=\w+&teams=\d+$/),
    ]);
    expect(names()).toEqual(["Rook 1", "Rook 2", "Late Arrival"]);
    expect(screen.getByRole("heading", { name: "No numbers yet" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /^Avg pick/ }));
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

describe("a rookie's facts", () => {
  const card = (name: string): string =>
    screen.getByText(name).closest("li, tr")?.textContent ?? "";

  it("are all on a phone's card, and dashes where there are none", async () => {
    window_(false);
    show(server({ ...LIST, players: [rookie(1, { depth: 1, adpChange: -6 })] }).fetch);
    await screen.findByText("Rook 1");
    expect(card("Rook 1")).toContain("RB1 on the chart · Round 1, 12th");
    expect(card("Rook 1")).toContain("Our rank10Avg pick12 ▼ 66 picks laterPoints150");
    expect(card("Late Arrival")).toContain("Our rank—Avg pick—");
  });

  describe("on a laptop", () => {
    const head = (name: RegExp): HTMLElement => screen.getAllByRole("columnheader", { name })[0]!;

    it("are each in their own column, ordered by the column's head, both ways", async () => {
      window_(true);
      show(server().fetch);
      await screen.findByRole("table", { name: "2027 rookies" });
      expect(screen.queryByRole("group", { name: "Order by" })).toBeNull();
      expect(card("Rook 1")).toContain("1090150RB2Round 1, 12th");
      expect(card("Late Arrival")).toContain("————Round 1, 12th");
      expect(head(/Our rank/).getAttribute("aria-sort")).toBe("ascending");

      const points = (): HTMLElement => within(head(/Points/)).getByRole("button");
      fireEvent.click(points());
      expect(head(/Points/).getAttribute("aria-sort")).toBe("descending");
      fireEvent.click(points());
      expect(head(/Points/).getAttribute("aria-sort")).toBe("ascending");
      fireEvent.click(within(head(/Average pick/)).getByRole("button"));
      expect(names().slice(0, 2)).toEqual(["Rook 2", "Rook 1"]);
    });

    it("opens him from anywhere on his row, but not from the star", async () => {
      window_(true);
      const { fetch, puts } = server();
      show(fetch);
      const star = await screen.findByRole("button", { name: "Rook 1 on my list" });
      fireEvent.click(star);
      await waitFor(() => expect(puts).toHaveLength(1));
      expect(screen.queryByRole("dialog")).toBeNull();
      const row = star.closest("tr") as HTMLElement;
      fireEvent.click(row.querySelector("td") as HTMLElement);
      expect(await screen.findByRole("dialog", { name: "Rook 1" })).toBeTruthy();
    });

    it("has no depth column when the charts can't be read, nor one for no change", async () => {
      window_(true);
      show(server({ ...LIST, depthDate: null, adpDays: null }).fetch);
      await screen.findByRole("table", { name: "2027 rookies" });
      expect(screen.queryByRole("columnheader", { name: "Depth chart" })).toBeNull();
      expect(screen.queryByRole("columnheader", { name: /^Moved/ })).toBeNull();
    });
  });
});
