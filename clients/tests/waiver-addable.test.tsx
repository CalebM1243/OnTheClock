/** "Add now" or "claim" on the Waivers tab, and when to look again on Sunday. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WaiverAdvice, WaiverMove, WaiverPlayer } from "../src/core/api.gen";
import { PicturesFrom } from "../src/league/pics";
import { howToAdd } from "../src/league/move-row";
import { AdviceView } from "../src/league/Waivers";
import { lookAgainText } from "../src/league/waiver-words";

afterEach(cleanup);

const PLAYER: WaiverPlayer = {
  playerId: "9",
  name: "Cal Pickup",
  position: "WR",
  team: "KC",
  injury: null,
  perGame: 7,
  projected: 7,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  counted: null,
};

const MOVE: WaiverMove = {
  add: PLAYER,
  addable: "now",
  drop: null,
  gain: 7.4,
  bid: null,
  overLimit: null,
  toIr: null,
  weeksLeft: null,
  fromNextWeek: false,
  after: [],
  dropStarts: false,
};

function adviceWith(extra: Partial<WaiverAdvice>): WaiverAdvice {
  return {
    season: 2026,
    week: 16,
    played: [],
    guillotine: null,
    starters: [],
    roster: [],
    moves: [MOVE],
    budgetLeft: 50,
    projectionsAt: null,
    resting: [],
    trending: [],
    trendingAt: null,
    newsWindow: null,
    refreshSeconds: null,
    alerts: [],
    irReturns: [],
    weeklySource: "sleeper",
    streams: [],
    linesAt: null,
    injuriesAt: null,
    hasDefenders: false,
    lookAgain: null,
    smallMoves: false,
    wednesdayForecast: false,
    lockHold: "",
    keepsPlayers: false,
    ...extra,
  };
}

function view(extra: Partial<WaiverAdvice>): string {
  render(<AdviceView advice={adviceWith(extra)} now={0} onRefresh={() => undefined} />);
  return screen.getByRole("heading", { name: /waiver moves/ }).parentElement?.textContent ?? "";
}

describe("how a move is made", () => {
  it("says add now, claim, locked or unknown, and nothing from an older server", () => {
    expect(howToAdd("now", "A B")).toEqual([{ short: "Free now", full: "Add A B now" }]);
    expect(howToAdd("claim", "A B")).toEqual([{ short: "On waivers", full: "Claim A B" }]);
    expect(howToAdd("no", "A B")).toEqual([
      { short: "Can't add today", full: "A B can't be added today" },
    ]);
    expect(howToAdd("unknown", "A B")).toEqual([
      { short: "Check waivers", full: "Check that A B isn't on waivers" },
    ]);
    expect(howToAdd(null, "A B")).toEqual([]);
    expect(howToAdd(undefined, "A B")).toEqual([]);
  });

  it("shows it on the move, with no bid for one added now", () => {
    const text = view({});
    expect(text).toContain("Into an open spot");
    expect(text).toContain(`Add ${PLAYER.name} now`);
    expect(text).not.toMatch(/bid \$/i);
    expect(text).not.toContain("Look again");
    expect(text).toContain("not proven to beat competitive managers");
  });

  it("keeps the bid on a claim", () => {
    expect(view({ moves: [{ ...MOVE, addable: "claim", bid: 9 }] })).toContain(
      `Claim ${PLAYER.name}`,
    );
  });
});

describe("look again on Sunday", () => {
  const at = "2026-12-27T12:00:00-05:00";

  it("gives the time in the reader's zone", () => {
    const when = new Date(at);
    const hour = when.toLocaleTimeString("en-US", {
      hour: "numeric",
      ...(when.getMinutes() === 0 ? {} : { minute: "2-digit" }),
    });
    const day = when.toLocaleDateString("en-US", { weekday: "long" });
    expect(lookAgainText(at)).toBe(`Look again ${day} from ${hour}.`);
    expect(lookAgainText("nonsense")).toBe("");
  });

  it("is under the moves, also when there are none", () => {
    expect(view({ moves: [], lookAgain: at })).toContain("Late news often changes this");
  });
});

describe("player pictures on the Waivers tab", () => {
  it("puts the added player's picture and logo before his name", () => {
    render(
      <PicturesFrom platform="sleeper">
        <AdviceView advice={adviceWith({})} now={0} onRefresh={() => undefined} />
      </PicturesFrom>,
    );
    const move = document.querySelector(".otl-advice") as HTMLElement;
    expect(move.querySelector(".op-pic")).not.toBeNull();
    expect(move.querySelector(".op-head")?.getAttribute("src")).toContain("/players/thumb/9.jpg");
    expect(move.querySelector(".otl-half")?.textContent).toMatch(/^Add Cal Pickup\s+WR\s+KC/);
  });
});
