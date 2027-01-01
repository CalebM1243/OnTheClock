/** The player view on the prep pages (#1375): the page's own numbers, and no request. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { boardFacts } from "../src/board/facts";
import type { BoardOut, BoardPlayer, DynastyValuedPlayer } from "../src/core/api.gen";
import { tappedDynasty } from "../src/dynasty/facts";
import { PlayerOpener, Tap, type Facts, type TapPlayer } from "../src/player/Tap";

const HIM = { playerId: "77", name: "Ann Runner", position: "RB", team: "DET" };
const OPEN = { name: "Ann Runner, player details" };

const fetched = vi.fn(() => Promise.reject(new Error("the view must not ask the server")));
beforeEach(() => vi.stubGlobal("fetch", fetched));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  expect(fetched).not.toHaveBeenCalled();
});

async function open(player: TapPlayer): Promise<HTMLElement> {
  render(
    <PlayerOpener platform="sleeper">
      <div class="ot-taps">
        <Tap player={player} />
      </div>
    </PlayerOpener>,
  );
  fireEvent.click(screen.getByRole("button", OPEN));
  return waitFor(() => screen.getByRole("dialog"));
}

const tiles = (sheet: HTMLElement): string[] =>
  [...sheet.querySelectorAll(".otv-tile")].map((t) => (t.textContent ?? "").trim());

const sheetFor = (facts: Facts) => open({ ...HIM, facts });

describe("the facts body", () => {
  it("shows every tile the page has, and its way on", async () => {
    const sheet = await sheetFor({
      tiles: [
        { name: "Value rank", value: "RB4", under: "tier 2" },
        { name: "Projected", value: "241", under: "points" },
      ],
      ways: [{ label: "See the Board", href: "/app/board/" }],
    });
    expect(tiles(sheet)).toEqual(["Value rankRB4 tier 2", "Projected241 points"]);
    const link = within(sheet).getByRole("link", { name: "See the Board" });
    expect(link.getAttribute("href")).toBe("/app/board/");
    expect(within(sheet).queryByRole("status")).toBeNull();
  });

  it("shows only some", async () => {
    const sheet = await sheetFor({ tiles: [{ name: "Goes here", value: "64%" }] });
    expect(tiles(sheet)).toEqual(["Goes here64%"]);
  });

  it("shows none, with the page's note instead", async () => {
    const sheet = await sheetFor({ tiles: [], note: "Compare your keepers to see his numbers." });
    expect(sheet.querySelector(".otv-tiles")).toBeNull();
    expect(within(sheet).getByText("Compare your keepers to see his numbers.")).toBeTruthy();
  });

  it("does what a way says once the view is closed", async () => {
    const run = vi.fn();
    const sheet = await sheetFor({ tiles: [], ways: [{ label: "Write a note", run }] });
    fireEvent.click(within(sheet).getByRole("button", { name: "Write a note" }));
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("gives the focus back to the picture, also where a click gives it none (Safari)", async () => {
    const sheet = await sheetFor({ tiles: [] });
    expect(document.activeElement?.getAttribute("aria-label")).not.toBe(OPEN.name);
    fireEvent.click(within(sheet).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(screen.getByRole("button", OPEN));
  });

  it("closes on Back, which stays on the page", async () => {
    await sheetFor({ tiles: [] });
    window.history.back();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

const boardPlayer = (over: Partial<BoardPlayer>): BoardPlayer => ({
  adp: 27,
  adpChange: 3,
  adpGap: null,
  injury: null,
  bye: null,
  label: null,
  name: "Ann Runner",
  overallTier: 2,
  playerId: "77",
  points: 241.4,
  position: "RB",
  positionTier: 2,
  team: "DET",
  value: 88,
  valueRank: 9,
  ...over,
});

describe("what each page knows of him", () => {
  const players = [
    boardPlayer({ playerId: "1", valueRank: 2 }),
    boardPlayer({ playerId: "2", valueRank: 3, position: "WR" }),
    boardPlayer({}),
  ];
  const board = { players, teams: 12, adpDays: 7 } as unknown as BoardOut;
  const write = () => undefined;

  it("on the tier list: rank at his position, tier, points and average pick", () => {
    expect(boardFacts(boardPlayer({}), board, write).tiles).toEqual([
      { name: "Value rank", value: "RB2", under: "tier 2" },
      { name: "Projected", value: "241", under: "points" },
      { name: "Avg pick", value: "3.03", under: "Up 3 places in 7 days" },
    ]);
  });

  it("leaves out an average pick there is none of", () => {
    const none = boardFacts(boardPlayer({ adp: null, positionTier: 0 }), board, write);
    expect(none.tiles.map((t) => t.name)).toEqual(["Value rank", "Projected"]);
    expect(none.tiles[0]?.under).toBe("out");
  });

  it("on Dynasty: rank at his position and overall, and his value", () => {
    const valued = (playerId: string, position: string, value: number, place: number) =>
      ({ playerId, name: "Ann Runner", position, value, place, team: null }) as DynastyValuedPlayer;
    const all = [valued("1", "RB", 90, 1), valued("2", "WR", 80, 2), valued("3", "RB", 70, 3)];
    expect(tappedDynasty(all[2]!, all).facts?.tiles).toEqual([
      { name: "Value rank", value: "RB2", under: "3 overall" },
      { name: "Dynasty value", value: "70" },
    ]);
  });
});
