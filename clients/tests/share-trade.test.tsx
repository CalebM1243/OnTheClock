/** The trade picture (issue #2046): what stands on it, and what must never stand on it.
 * The league here is made up, with names that would show. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TradeAnalysisOut, TradePlayerOut, TradeSideOut } from "../src/core/api.gen";
import { Result } from "../src/league/TradeAnswer";
import type { OffersState } from "../src/league/TradeOffers";
import { HEIGHT, MARGIN, WIDTH } from "../src/share/canvas";
import { drawTrade, judged, shown, tradeCard, tradeData } from "../src/share/trade-card";
import { fakeContext, type Drawn } from "./share-canvas";

const LONG = "Bartholomew Featherstonehaugh-Montgomery";

function player(id: string, more: Partial<TradePlayerOut> = {}): TradePlayerOut {
  return {
    playerId: id,
    name: `Player ${id}`,
    position: "WR",
    team: "CIN",
    injury: null,
    rosPoints: 123.4,
    ...more,
  };
}

const players = (n: number, from: string): TradePlayerOut[] =>
  Array.from({ length: n }, (_, i) => player(`${from}${i + 1}`));

function side(
  teamId: string,
  gets: readonly TradePlayerOut[],
  value: number,
  label: string,
): TradeSideOut {
  return {
    teamId,
    label,
    gets,
    gives: [],
    dropped: [],
    starts: [],
    weekly: [],
    value,
    lineupBefore: 100,
    lineupAfter: 100,
    lineupDelta: value,
    pointsDelta: value,
    pointsGot: 0,
    pointsGiven: 0,
  };
}

function analysis(a: readonly TradePlayerOut[], b: readonly TradePlayerOut[]): TradeAnalysisOut {
  return {
    byesKnown: true,
    confidence: { favoured: "1", gap: 8, rate: 0.7 },
    projectionsAt: null,
    week: 9,
    weeksCounted: 4,
    sides: [side("1", a, 8, "ZZ MY SQUAD"), side("2", b, -6.4, "ZZ RIVAL MANAGER")],
  };
}

/** Nothing leaves the margins or runs into its neighbor. */
function expectClear(drawn: readonly Drawn[]): void {
  for (const a of drawn) {
    expect(a.left, a.text).toBeGreaterThanOrEqual(MARGIN - 1);
    expect(a.right, a.text).toBeLessThanOrEqual(WIDTH - MARGIN + 1);
    expect(a.base, a.text).toBeLessThan(HEIGHT);
    for (const b of drawn) {
      if (a === b || a.base !== b.base) continue;
      expect(a.right <= b.left || b.right <= a.left, `${a.text} | ${b.text}`).toBe(true);
    }
  }
}

function draw(of: TradeAnalysisOut, you: string | null, ours = false): readonly Drawn[] {
  const fake = fakeContext();
  drawTrade(fake.context, tradeData(of, you, ours));
  expectClear(fake.drawn);
  return fake.drawn;
}

const texts = (drawn: readonly Drawn[]): string[] => drawn.map((d) => d.text);

afterEach(cleanup);

describe("the trade card", () => {
  const one = analysis(players(1, "a"), players(1, "b"));

  it("asks the question and names each side by who it is to the person", () => {
    const all = texts(draw(one, "2"));
    expect(all).toContain("Would you make");
    expect(all.indexOf("I get")).toBeLessThan(all.indexOf("They get"));
    expect(all.indexOf("Player b1")).toBeLessThan(all.indexOf("Player a1"));
    expect(all).toContain("WR · CIN");
    expect(texts(draw(one, null))).toEqual(expect.arrayContaining(["Side A", "Side B"]));
  });

  it("holds no team's or manager's name and, switched off, no number of ours", () => {
    for (const you of ["1", null]) {
      const all = [...texts(draw(one, you)), tradeCard(tradeData(one, you, false)).alt];
      const words = all.join(" ");
      expect(words).not.toMatch(/ZZ|SQUAD|RIVAL|Handcuff says|a week|[+−]\d|123/);
    }
  });

  it("switched on, gives each side its change in points a week", () => {
    const all = texts(draw(one, "1", true));
    expect(all).toContain("What Handcuff says");
    expect(all).toEqual(expect.arrayContaining(["+2.0 a week", "−1.6 a week"]));
    expect(tradeCard(tradeData(one, "1", true)).alt).toContain("+2.0 a week");
  });

  it("draws 1 for 3 and long names inside the columns", () => {
    const of = analysis([player("x", { name: LONG })], players(3, "b"));
    const all = texts(draw(of, "1", true));
    expect(all.some((t) => t.includes("Featherstone"))).toBe(true);
  });

  it("draws 8 for 7 smaller, and more than 8 as 'and 2 more'", () => {
    const eight = draw(analysis(players(8, "a"), players(7, "b")), "1", true);
    expect(texts(eight)).toContain("Player a8");
    const nine = texts(draw(analysis(players(9, "a"), players(7, "b")), "1", true));
    expect(nine).toContain("and 2 more");
    expect(nine).toContain("Player a7");
    expect(nine).not.toContain("Player a8");
    expect(shown(players(6, "a"))[1]).toBe(0);
  });

  it("shows no number for a trade that isn't judged", () => {
    const of = analysis([player("d", { unrated: true, position: "LB" })], players(1, "b"));
    expect(judged(of)).toBe(false);
    expect(texts(draw(of, "1", true)).join(" ")).not.toMatch(/a week|Handcuff says/);
  });
});

const NO_OFFERS = { offers: [] } as unknown as OffersState;

function answer(of: TradeAnalysisOut) {
  return render(
    <Result
      result={{ kind: "ok", analysis: of }}
      offers={NO_OFFERS}
      mine={null}
      you="1"
      go={{ platform: "sleeper", leagueId: "1" }}
    />,
  );
}

describe("Share this trade", () => {
  it("opens the sheet with our view off, and the switch changes the picture", async () => {
    answer(analysis(players(1, "a"), players(1, "b")));
    fireEvent.click(screen.getByRole("button", { name: "Share this trade" }));
    const box = await screen.findByLabelText("Show what Handcuff says");
    expect((box as HTMLInputElement).checked).toBe(false);
    fireEvent.click(box);
    expect((box as HTMLInputElement).checked).toBe(true);
  });

  it("offers no switch for a trade that isn't judged", async () => {
    answer(analysis([player("d", { unrated: true })], players(1, "b")));
    fireEvent.click(screen.getByRole("button", { name: "Share this trade" }));
    await screen.findByRole("heading", { name: "Share this card" });
    expect(screen.queryByLabelText("Show what Handcuff says")).toBeNull();
  });
});
