/** "Your 2026 in one minute": what stood between you and the title (issue #3049). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { GapTeamOut, PlayoffOdds, TransactionCard } from "../src/core/api.gen";
import { gapHeadline, gapOf, luckLine, wholes } from "../src/league/season-gap";
import { SeasonGap } from "../src/league/SeasonGap";
import type { TabProps } from "../src/league/types";

afterEach(cleanup);

const team = (
  id: number,
  started: number,
  could: GapTeamOut["could"],
  best: GapTeamOut["best"] = {},
): GapTeamOut => ({ team: id, started, could, best });

/** You: 1300 started. The champion: 1480 started. */
const MINE = team(3, 1300, { drafted: 1000, added: 300, traded: 100 });
const CHAMP = team(
  10,
  1480,
  { drafted: 1100, added: 400, traded: 80 },
  {
    added: { name: "Alpha", points: 141 },
  },
);

const ODDS = {
  mine: 3,
  teamNames: { "3": "Casey's Crew", "10": "Night Shift", "5": "Fifth" },
  bracket: {
    teams: [
      { team: 3, state: "out", outRound: null },
      { team: 5, state: "out", outRound: "final" },
      { team: 10, state: "champion", outRound: null },
    ],
  },
} as unknown as PlayoffOdds;

const card = (gap: GapTeamOut[], extra: object = {}): TransactionCard =>
  ({
    season: 2026,
    gap,
    luck: { teams: [{ team: 3, luck: -2.5 }] },
    regret: { teams: [{ team: 3, weeks: [{ week: 6, regret: 31.2 }] }] },
    ...extra,
  }) as unknown as TransactionCard;

describe("the four parts", () => {
  it("add up to the difference in points scored", () => {
    const gap = gapOf(ODDS, card([MINE, CHAMP]), 10);
    expect(gap?.total).toBe(-180);
    const parts = Object.fromEntries(gap?.parts.map((p) => [p.id, p.points]) ?? []);
    // Bench: you left 100, the champion 100.
    expect(parts).toEqual({ drafted: -100, added: -100, traded: 20, lineups: 0 });
    expect(gap && gapHeadline(gap)).toBe(
      "Night Shift, the champion, scored 180 points more than you",
    );
    expect(gap?.parts.find((p) => p.id === "added")).toMatchObject({
      stood: "2nd of 2",
      note: "Night Shift's best pickup, Alpha, gave 141 points.",
    });
    expect(gap?.parts.find((p) => p.id === "lineups")?.note).toContain("Week 6 left 31");
  });

  it("still add up with fractions", () => {
    expect(wholes([-100.4, -50.4, 20.4, -0.4]).reduce((a, b) => a + b, 0)).toBe(-131);
  });

  it("name an injured player before calling it a draft gap", () => {
    const hurt = { players: [{ name: "Hurt Guy", points: 90, weeks: [4, 5, 6] }] };
    const gap = gapOf(
      ODDS,
      card([
        MINE,
        team(10, 1480, CHAMP.could, {
          drafted: { name: "Beta", points: 200 },
        }),
      ]),
      10,
      hurt as never,
    );
    expect(gap?.parts[0]?.note).toContain("Hurt Guy missed 3 weeks hurt.");
  });

  it("are against second place when you won, and say it first when you scored more", () => {
    const second = team(5, 1250, { drafted: 1250 });
    const won = gapOf({ ...ODDS, mine: 10 }, card([CHAMP, second]), 10);
    expect(won && gapHeadline(won)).toBe("What won it: 230 points ahead of Fifth");
    const short = gapOf({ ...ODDS, mine: 10 }, card([CHAMP, team(5, 1520, {})]), 10);
    expect(short && gapHeadline(short)).toBe(
      "You won the title while scoring 40 fewer points than Fifth",
    );
    const level = gapOf({ ...ODDS, mine: 10 }, card([CHAMP, team(5, 1480, {})]), 10);
    expect(level && gapHeadline(level)).toContain("as many points as Fifth");
    const more = gapOf(ODDS, card([team(3, 1500, { drafted: 1500 }), CHAMP]), 10);
    expect(more && gapHeadline(more)).toContain("You scored 20 points more than Night Shift");
    expect(more && luckLine(more)).toBe("The schedule cost you 2.5 wins.");
  });

  it("keep keepers by themselves", () => {
    const keeper = team(3, 1300, { kept: 400, drafted: 600, added: 400 });
    const ids = gapOf(ODDS, card([keeper, CHAMP]), 10)?.parts.map((p) => p.id);
    expect(ids).toContain("kept");
  });

  it("are not told without a champion, a draft or a lineup to set", () => {
    expect(gapOf(ODDS, card([MINE, CHAMP]), null)).toBeNull();
    expect(gapOf(ODDS, card([], { gap: undefined }), 10)).toBeNull();
    const bestBall = card([MINE, CHAMP], { regret: { bestBall: true, teams: [] } });
    expect(gapOf(ODDS, bestBall, 10)).toBeNull();
  });
});

it("opens each row's own page, and Luck from its sentence", () => {
  const opened: string[] = [];
  const tab = {
    serverUrl: "",
    fetch: () => new Promise(() => undefined),
    token: "t",
    storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
  } as unknown as TabProps;
  render(
    <SeasonGap
      {...tab}
      platform="espn"
      leagueId="1"
      odds={ODDS}
      card={card([team(3, 1500, { drafted: 1000, added: 300, traded: 200 }), CHAMP])}
      champion={10}
      onOpen={(id) => opened.push(id)}
    />,
  );
  expect(screen.getByRole("heading", { name: "Your 2026 in one minute" })).toBeTruthy();
  for (const name of [/^Draft/, /^Pickups/, /^Trades/, /^Lineups/, /^The schedule/])
    fireEvent.click(screen.getByRole("button", { name }));
  expect(opened).toEqual(["draft", "moves", "moves", "regret", "luck"]);
  expect(screen.getAllByRole("button")).toHaveLength(5);
});
