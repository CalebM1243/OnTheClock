/** The Board opens on players (issue #3093): what stands over the list, and what does not. */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import type { BoardFetch } from "../src/board/load";
import { useOnTop } from "../src/board/use-since";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";

beforeAll(async () => {
  // The scripts of their own, so that no test waits for the first load.
  await import("../src/board/SinceLooked");
  await import("../src/board/NotesView");
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const player = (n: number): BoardPlayer => ({
  playerId: `sleeper:${n}`,
  name: `Player ${n}`,
  position: n % 2 === 0 ? "RB" : "WR",
  team: "KC",
  points: 300 - n,
  value: 100 - n,
  valueRank: n,
  overallTier: n <= 2 ? 1 : n <= 4 ? 2 : 3,
  positionTier: n <= 2 ? 1 : n <= 4 ? 2 : 3,
  adp: n,
  adpGap: 0,
  label: null,
  adpChange: null,
  injury: null,
  bye: null,
});

const BOARD = {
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
  players: [1, 2, 3, 4, 5, 6].map(player),
} as BoardOut;

const change = (n: number) => ({
  playerId: String(n),
  name: `Changed ${n}`,
  position: "RB",
  team: "DEN",
  day: "2027-07-10",
  movedClub: null,
  injury: { before: null, after: "Out" },
  place: null,
});
const SINCE = { since: "2027-07-04", off: false, hasList: true, players: [change(1), change(2)] };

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

/** The width the page is opened at. */
function wide(px: number): void {
  vi.stubGlobal("matchMedia", (query: string) => {
    const from = /min-width: (\d+)/.exec(query);
    const to = /max-width: (\d+)/.exec(query);
    return {
      matches: from !== null ? px >= Number(from[1]) : to !== null && px <= Number(to[1]),
      addEventListener: () => {},
      removeEventListener: () => {},
    };
  });
}

/** Opens the Board; the answer about the list comes when `since` does. */
async function open(since: unknown) {
  const storage = new Memory();
  storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24) }));
  const answer = (body: unknown) => ({ status: 200, json: () => Promise.resolve(body) });
  const fetch: BoardFetch = async (url) => {
    if (url.endsWith("/got-it")) return { status: 204, json: () => Promise.resolve(null) };
    if (url.includes("/board/since")) return answer({ ...((await since) as object) });
    if (url.endsWith("/board/notes")) return answer([]);
    if (url.includes("/api/v1/board?")) {
      await new Promise((done) => setTimeout(done, 5));
      return answer(BOARD);
    }
    return { status: 404, json: () => Promise.resolve({}) };
  };
  render(<BoardApp serverUrl="https://otc.example" storage={storage} fetch={fetch} />);
  await screen.findByText("Player 1");
}

const card = () => screen.queryByRole("region", { name: "Since you last looked" });
const views = () => within(screen.getByRole("group", { name: "Board view" }));
const over = (a: Element, b: Element): boolean =>
  (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;

describe("the top of the Board", () => {
  it("goes from the views to the league, the positions and the players", async () => {
    wide(1440);
    await open({ ...SINCE, players: [] });
    const order = [
      screen.getByRole("group", { name: "Board view" }),
      document.querySelector(".ots-league")!,
      screen.getByRole("button", { name: "RB" }),
      screen.getByText("Player 1"),
      screen.getByRole("navigation", { name: "More draft pages" }),
    ];
    for (let at = 1; at < order.length; at++) expect(over(order[at - 1]!, order[at]!)).toBe(true);
  });

  it("has no card about the list when nothing changed", async () => {
    wide(1440);
    await open({ ...SINCE, players: [] });
    expect(card()).toBeNull();
    expect(views().getByRole("button", { name: "My notes" })).toBeTruthy();
  });

  it("has none for a person without a list, who finds the way to one in My notes", async () => {
    wide(1440);
    await open({ ...SINCE, hasList: false, players: [] });
    expect(card()).toBeNull();
    fireEvent.click(views().getByRole("button", { name: "My notes" }));
    const link = await screen.findByRole("link", { name: "Make your list" });
    expect(link.getAttribute("href")).toBe("/app/this-or-that/");
  });

  it("shows the changes over the players on a laptop", async () => {
    wide(1440);
    await open(SINCE);
    expect(over(card()!, screen.getByText("Player 1"))).toBe(true);
    expect(within(card()!).queryByText("Show the last two weeks")).toBeNull();
    expect(views().getByRole("button", { name: "My notes" })).toBeTruthy();
  });

  it("says so in the card once they are read, and a keyboard goes on from there", async () => {
    wide(1440);
    const since = { ...SINCE };
    await open(since);
    since.since = "2027-07-20";
    since.players = [];
    const button = within(card()!).getByRole("button", { name: "Got it" });
    button.focus();
    fireEvent.click(button);
    const line = await screen.findByText(/^Nothing changed on your list since/);
    await waitFor(() => expect(document.activeElement).toBe(line));
    expect(card()).not.toBeNull();
  });

  it("counts them on My notes on a phone, and tells them there", async () => {
    wide(390);
    await open(SINCE);
    expect(card()).toBeNull();
    fireEvent.click(views().getByRole("button", { name: /^My notes ?, 2 changes$/ }));
    expect(await screen.findByText("Changed 1")).toBeTruthy();
    expect(views().getByRole("button", { name: "My notes" })).toBeTruthy();
  });

  it("does not push the players down when the answer comes late", async () => {
    wide(1440);
    let come = (_: unknown): void => {};
    await open(new Promise((done) => (come = done)));
    await act(() => {
      come(SINCE);
      return Promise.resolve();
    });
    expect(await views().findByRole("button", { name: /^My notes ?, 2 changes$/ })).toBeTruthy();
    expect(card()).toBeNull();
  });
});

describe("the bars of the tiers", () => {
  const strip = () => document.querySelector(".otb-strip")!;

  it("stand over the players on a laptop", async () => {
    wide(1440);
    await open(SINCE);
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(over(strip(), screen.getByText("Player 2"))).toBe(true);
  });

  it("follow the second tier of one position on a phone", async () => {
    wide(390);
    await open(SINCE);
    expect(over(strip(), screen.getByText("Player 1"))).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(over(screen.getByText("Player 4"), strip())).toBe(true);
    expect(over(strip(), screen.getByText("Player 6"))).toBe(true);
  });
});

describe("whether the card stands over the players", () => {
  function Shown(props: { news: boolean; card: "coming" | "here" | "lost"; listed: boolean }) {
    const { onTop, hold } = useOnTop(props.news, props.card, props.listed);
    return <p>{hold ? "hold" : onTop ? "top" : "notes"}</p>;
  }
  const said = () => document.querySelector("p")!.textContent;

  it("holds the list only for the script of a card with news", () => {
    const { rerender } = render(<Shown news card="coming" listed />);
    expect(said()).toBe("hold");
    rerender(<Shown news card="here" listed />);
    expect(said()).toBe("top");
    // The changes are read: the card stays, to say so.
    rerender(<Shown news={false} card="here" listed />);
    expect(said()).toBe("top");
    // Another view and back: there is nothing to tell any more.
    rerender(<Shown news={false} card="here" listed={false} />);
    rerender(<Shown news={false} card="here" listed />);
    expect(said()).toBe("notes");
  });

  it("lets the list go when that script doesn't come", () => {
    const { rerender } = render(<Shown news card="coming" listed />);
    rerender(<Shown news card="lost" listed />);
    expect(said()).toBe("notes");
  });

  it("does not wait for a script with nothing to tell", () => {
    const { rerender } = render(<Shown news={false} card="coming" listed />);
    expect(said()).toBe("notes");
    rerender(<Shown news card="here" listed />);
    expect(said()).toBe("notes");
  });
});
