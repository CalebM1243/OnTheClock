/** The Board's comparison (issue #2065): the words above it, and the sheet. */
import {
  cleanup,
  fireEvent,
  queries,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import { besideHim, bestOf, compareWords, type CompareAbout } from "../src/board/compare-words";
import type { BoardFetch } from "../src/board/load";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";

afterEach(cleanup);

function player(n: number, extra: Partial<BoardPlayer> = {}): BoardPlayer {
  return {
    playerId: `sleeper:${n}`,
    name: `Al Player${n}`,
    position: "RB",
    team: "KC",
    points: 300 - n,
    value: 100 - n,
    valueRank: n,
    overallTier: 1,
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

const achane = player(1, { name: "De'Von Achane", adp: 25 });
const hall = player(5, { name: "Breece Hall", adp: 16 });
const list = [achane, player(2), player(3), player(4), hall];
const about: CompareAbout = { players: list, picks: [], price: null, kept: () => false };
const pick = (round: number, roundPick: number) => ({
  round,
  roundPick,
  pickNo: (round - 1) * 12 + roundPick,
});

describe("the words", () => {
  it("say the rank and how the average picks differ", () => {
    expect(compareWords([hall, achane], about)).toEqual([
      "We rank Achane 4 places higher.",
      "Achane usually goes 9 picks later.",
    ]);
  });

  it("say the same rank, and no pick for a player nobody has one for", () => {
    const tied = player(1, { playerId: "x", name: "Ty Same", adp: null });
    expect(compareWords([achane, tied], about)).toEqual(["We rank them the same."]);
  });

  it("use dollars in an auction", () => {
    const price = (p: BoardPlayer) => (p === achane ? 31 : 27);
    expect(compareWords([achane, hall], { ...about, price })[1]).toBe(
      "Achane usually costs $4 more.",
    );
  });

  it("compare overall across positions", () => {
    const wr = player(9, { name: "Jo Catcher", position: "WR", adp: 30 });
    expect(compareWords([achane, wr], about)[0]).toBe("We rank Achane 8 places higher overall.");
  });

  it("say what is usually gone before your pick, with a draft spot", () => {
    const at = (picks: CompareAbout["picks"]) => compareWords([achane, hall], { ...about, picks });
    expect(at([pick(1, 7), pick(3, 7)])[1]).toBe("Both usually go before your pick at 3.07.");
    expect(at([pick(2, 6)])[1]).toBe("Only Hall usually goes before your pick at 2.06.");
    expect(at([pick(1, 2)])[1]).toBe("Achane usually goes 9 picks later.");
  });

  it("take three players, and say nothing of a kept one's picks", () => {
    const third = player(3, { name: "Cy Third", adp: 40 });
    expect(compareWords([achane, hall, third], about)).toEqual([
      "We rank Achane highest of the three.",
      "Of the three, Hall usually goes first.",
    ]);
    expect(compareWords([achane, hall], { ...about, kept: (p) => p === hall })).toHaveLength(1);
  });

  it("mark only a number that stands out, and start with the next man at his position", () => {
    expect(bestOf([3, 9])).toBe(1);
    expect(bestOf([3, 9], true)).toBe(0);
    expect(bestOf([4, 4])).toBe(-1);
    expect(bestOf([4, null])).toBe(-1);
    expect(besideHim(achane, list)?.name).toBe("Al Player2");
    expect(besideHim(hall, list)?.name).toBe("Al Player4");
  });
});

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
  adpSeason: null,
  researchUsed: false,
  adpDays: 7,
  historyDays: 8,
  replacement: { RB: 150 },
  players: [player(1), player(2), player(3), player(4, { name: "Zed Back" })],
};

class Memory {
  readonly items = new Map<string, string>();
  getItem = (key: string) => this.items.get(key) ?? null;
  setItem = (key: string, value: string) => void this.items.set(key, value);
  removeItem = (key: string) => void this.items.delete(key);
}

async function open() {
  const asked: string[] = [];
  const fetch: BoardFetch = (url, init) => {
    asked.push(url);
    const json = (body: unknown) =>
      Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    if (init.method === "PUT") {
      const body = JSON.parse(init.body ?? "{}") as object;
      return json({ playerId: "sleeper:2", updatedAt: "2026-12-16T00:00:00Z", ...body });
    }
    return json(url.endsWith("/notes") ? [] : BOARD);
  };
  render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
  await screen.findByText("Overall tiers");
  fireEvent.click(screen.getByRole("button", { name: "Al Player1, player details" }));
  fireEvent.click(await screen.findByRole("button", { name: "Compare" }));
  const sheet = await screen.findByRole("dialog", { name: "Compare players" });
  return { asked, sheet: within(sheet) };
}

const heads = (sheet: ReturnType<typeof within<typeof queries>>) =>
  sheet.getAllByRole("columnheader").map((head) => head.querySelector("strong")?.textContent);

describe("the sheet", () => {
  it("opens from the player view beside the next man, asking the server nothing", async () => {
    const { asked, sheet } = await open();
    const before = asked.length;
    expect(heads(sheet)).toEqual(["Al Player1", "Al Player2"]);
    expect(sheet.getByText(/We rank Player1 1 place higher\./)).toBeTruthy();
    const points = sheet.getByRole("rowheader", { name: "Projected points" }).parentElement!;
    expect(points.textContent).toBe("Projected points299, better298");
    expect(asked).toHaveLength(before);
  });

  it("changes a player and adds a third, never the same one twice", async () => {
    const { sheet } = await open();
    fireEvent.click(sheet.getByRole("button", { name: "Change Al Player2" }));
    const find = sheet.getByRole("searchbox");
    fireEvent.input(find, { target: { value: "player" } });
    const names = () =>
      within(sheet.getByRole("list", { name: "Players found" }))
        .queryAllByRole("button")
        .map((b) => b.querySelector("strong")?.textContent);
    expect(names()).toEqual(["Al Player3"]);
    fireEvent.input(find, { target: { value: "zed" } });
    fireEvent.click(sheet.getByRole("button", { name: /Zed Back/ }));
    expect(heads(sheet)).toEqual(["Al Player1", "Zed Back"]);
    fireEvent.click(sheet.getByRole("button", { name: "Add a third" }));
    fireEvent.input(sheet.getByRole("searchbox"), { target: { value: "Player3" } });
    fireEvent.click(sheet.getByRole("button", { name: /Al Player3/ }));
    // Three share the width, so names are shortened.
    expect(heads(sheet)).toEqual(["A. Player1", "Z. Back", "A. Player3"]);
    expect(sheet.queryByRole("button", { name: "Add a third" })).toBeNull();
  });

  it("shows a star set here on the list, and closes to the row", async () => {
    const { sheet } = await open();
    fireEvent.click(sheet.getByRole("button", { name: "Al Player2 on my list" }));
    await waitFor(() =>
      expect(
        screen
          .getAllByRole("button", { name: "Al Player2 on my list", hidden: true })
          .map((star) => star.getAttribute("aria-pressed")),
      ).toEqual(["true", "true"]),
    );
    fireEvent.click(sheet.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});
