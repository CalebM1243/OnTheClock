// @vitest-environment happy-dom
/** The rankings page (issue #2196): signed out, the list, its picks and "Show more", a game
 * that is over, a closed season, and who has each player in the chosen league. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { RankedPlayer, Rankings } from "../src/core/api.gen";
import { rankingsPath } from "../src/rankings/load";
import { RankingsApp, PAGE } from "../src/rankings/RankingsApp";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const player = (n: number, more: Partial<RankedPlayer> = {}): RankedPlayer => ({
  rank: n,
  playerId: `p${n}`,
  name: `Test Player ${n}`,
  position: "WR",
  team: "KC",
  injury: null,
  opponent: "DEN",
  home: true,
  kickoff: null,
  state: "upcoming",
  points: 30 - n * 0.2,
  scored: null,
  move: null,
  ...more,
});

const rankings = (more: Partial<Rankings> = {}): Rankings => ({
  week: 4,
  weeks: 1,
  projectionsAt: null,
  closed: null,
  players: Array.from({ length: 60 }, (_, i) => player(i + 1)),
  ...more,
});

function store(token = "key") {
  const saved = new Map<string, string>(
    token === "" ? [] : [["ontheclock.dashboard.v1", JSON.stringify({ token })]],
  );
  return {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => void saved.set(k, v),
    removeItem: (k: string) => void saved.delete(k),
  };
}

function server(body: Rankings, asked: string[] = [], status = 200) {
  return (url: string) => {
    if (url.includes("/api/v1/rankings")) asked.push(url);
    return Promise.resolve({
      status: url.includes("/api/v1/rankings") ? status : 404,
      json: () => Promise.resolve(body),
    });
  };
}

const page = (fetch: ReturnType<typeof server>) =>
  render(<RankingsApp serverUrl="https://x.test" storage={store()} fetch={fetch} />);

describe("the rankings page", () => {
  it("lists 50, then the rest on Show more", async () => {
    page(server(rankings()));
    await screen.findByText("Test Player 1");
    expect(screen.getAllByRole("listitem")).toHaveLength(PAGE);
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(60);
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });

  it("shows a player's picture, and a defense's logo", async () => {
    const def = player(2, { playerId: "DEN", position: "DEF", team: "DEN" });
    page(server(rankings({ players: [player(1, { playerId: "101" }), def] })));
    await screen.findByText("Test Player 1");
    expect(
      document.querySelector('img[src*="sleepercdn.com/content/nfl/players/thumb/101.jpg"]'),
    ).toBeTruthy();
    expect(document.querySelector('img.op-big-logo[src*="teamlogos/nfl/500/den"]')).toBeTruthy();
  });

  it("asks again for another position, span and scoring", async () => {
    const asked: string[] = [];
    page(server(rankings(), asked));
    await screen.findByText("Test Player 1");
    expect(asked[0]).toContain("position=FLEX&span=week");
    fireEvent.click(screen.getByRole("button", { name: "WR" }));
    fireEvent.click(screen.getByRole("button", { name: "Rest of season" }));
    fireEvent.change(screen.getByLabelText("Scoring"), { target: { value: "std" } });
    await waitFor(() =>
      expect(asked.at(-1)).toContain("scoring=std&te_premium=0&position=WR&span=rest"),
    );
  });

  it("says how a finished game went, and which way a player moved", async () => {
    const over = player(1, { state: "over", scored: 12.34, move: 3 });
    page(server(rankings({ players: [over] })));
    await screen.findByText("Test Player 1");
    expect(screen.getByRole("listitem").textContent).toContain("Final vs DEN, scored 12.3");
    // On its own line, so every row puts it in the same place.
    expect(document.querySelector(".otrk-game")?.textContent).toContain("Final vs DEN");
    expect(screen.getByRole("listitem").textContent).toContain("up 3");
    expect(screen.getByRole("listitem").dataset["state"]).toBe("over");
    // Position in its color, then the club, as on every other page.
    expect(document.querySelector(".op-meta .op-pos")?.getAttribute("data-pos")).toBeTruthy();
  });

  it("says how many weeks the rest of the season is", async () => {
    page(server(rankings({ weeks: 14 })));
    await screen.findByText("Weeks 4 to 17. Your league may end earlier.");
  });

  it("says when it opens again", async () => {
    const closed = "Rankings open again when the NFL season does.";
    page(server(rankings({ closed, players: [] })));
    await screen.findByText(closed);
    const board = screen.getByRole("link", { name: "Draft ranks are on the Board" });
    expect(board.getAttribute("href")).toBe("/app/board/");
    expect(screen.queryByRole("group", { name: "Position" })).toBeNull();
  });

  it("offers to try again when the server is down, not the Board", async () => {
    page(server(rankings(), [], 503));
    expect(await screen.findByRole("button", { name: "Try again" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Draft ranks are on the Board" })).toBeNull();
  });

  it("asks for a sign-in without a key", async () => {
    render(
      <RankingsApp
        serverUrl="https://x.test"
        storage={store("")}
        fetch={server(rankings(), [], 401)}
      />,
    );
    await screen.findByText("Sign in to see the rankings");
  });

  it("builds the address", () => {
    expect(rankingsPath({ position: "TE", span: "week", scoring: "ppr", tePremium: "0.5" })).toBe(
      "/api/v1/rankings?scoring=ppr&te_premium=0.5&position=TE&span=week",
    );
  });
});

/** A window of this width, which can be made narrow again. */
function screenOf(wide: boolean) {
  let matches = wide;
  const heard = new Set<() => void>();
  vi.stubGlobal("matchMedia", () => ({
    get matches() {
      return matches;
    },
    addEventListener: (_: string, call: () => void) => heard.add(call),
    removeEventListener: (_: string, call: () => void) => heard.delete(call),
  }));
  return (next: boolean) => {
    matches = next;
    heard.forEach((call) => call());
  };
}

const four = rankings({
  players: ["QB", "RB", "WR", "TE"].map((position, i) =>
    player(1, { playerId: `q${i}`, name: `Best ${position}`, position }),
  ),
});

describe("four positions side by side", () => {
  it("is where a wide screen starts, one column a position", async () => {
    screenOf(true);
    const asked: string[] = [];
    page(server(four, asked));
    await screen.findByText("Best QB");
    expect(asked).toHaveLength(1);
    expect(asked[0]).toContain("position=four&span=week");
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "Quarterbacks",
      "Running backs",
      "Wide receivers",
      "Tight ends",
    ]);
    fireEvent.click(screen.getByRole("button", { name: "All running backs" }));
    await waitFor(() => expect(asked.at(-1)).toContain("position=RB&"));
  });

  it("shows pictures in every column", async () => {
    screenOf(true);
    const players = ["QB", "RB", "WR", "TE"].map((position, i) =>
      player(1, { playerId: `10${i}`, name: `Best ${position}`, position }),
    );
    page(server(rankings({ players })));
    await screen.findByText("Best QB");
    for (const [i] of players.entries()) {
      expect(document.querySelector(`img[src*="players/thumb/10${i}.jpg"]`)).toBeTruthy();
    }
  });

  it("is not there on a narrow screen", async () => {
    screenOf(false);
    const asked: string[] = [];
    page(server(rankings(), asked));
    await screen.findByText("Test Player 1");
    expect(screen.queryByRole("button", { name: "All" })).toBeNull();
    expect(asked[0]).toContain("position=FLEX&");
  });

  it("goes back to the narrow start when the window is made narrower", async () => {
    const resize = screenOf(true);
    const asked: string[] = [];
    page(server(four, asked));
    await screen.findByText("Best QB");
    resize(false);
    await waitFor(() => expect(asked.at(-1)).toContain("position=FLEX&"));
    expect(screen.queryByRole("button", { name: "All" })).toBeNull();
  });
});
