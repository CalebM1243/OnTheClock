// @vitest-environment happy-dom
/**
 * The note under a checked trade that costs the other team a lot, and its way to the
 * finder's offers for the same players.
 */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TradeAnalysisOut, TradePlayerOut, TradeSideOut } from "../src/core/api.gen";
import { Result } from "../src/league/TradeAnswer";
import type { NamedPlayer } from "../src/league/trade-load";
import type { OffersState } from "../src/league/TradeOffers";
import { FINDABLE, THEIR_LIMIT, theirLoss, wanted } from "../src/league/TradeTheirLoss";

afterEach(cleanup);

const EVEN = 0.5;
const WEEKS = 10;

function p(playerId: string, name: string, position: string | null): TradePlayerOut {
  return { playerId, name, position, team: "SF", injury: null, rosPoints: 100 };
}

function side(over: Partial<TradeSideOut>): TradeSideOut {
  return {
    teamId: "1",
    label: "Little Lambs",
    gives: [p("w1", "Wide One", "WR")],
    gets: [p("r2", "Other Back", "RB")],
    dropped: [],
    pointsGiven: 80,
    pointsGot: 90,
    pointsDelta: 10,
    lineupBefore: 600,
    lineupAfter: 610,
    lineupDelta: 10,
    value: 10,
    starts: [],
    weekly: [],
    ...over,
  };
}

/** A trade between the person (team 1) and the Rams, worth these points to each over ten weeks. */
function trade(mine: number, theirs: number, over: Partial<TradeSideOut> = {}): TradeAnalysisOut {
  return {
    week: 4,
    weeksCounted: WEEKS,
    projectionsAt: null,
    byesKnown: true,
    confidence: { favoured: "1", gap: 40, rate: 0.7 },
    sides: [
      side({ value: mine, ...over }),
      side({
        teamId: "2",
        label: "Rams",
        gives: [p("r2", "Other Back", "RB")],
        gets: [p("w1", "Wide One", "WR")],
        value: theirs,
      }),
    ],
  };
}

const OFFERS: OffersState = {
  offers: null,
  version: 0,
  problem: null,
  seen: () => undefined,
  mark: () => Promise.resolve(true),
  undo: () => Promise.resolve(true),
};

type Find = (player: NamedPlayer) => void;

function show(analysis: TradeAnalysisOut, onFind: Find | null | undefined) {
  render(
    <Result
      result={{ kind: "ok", analysis }}
      offers={OFFERS}
      mine="1"
      you="1"
      go={{ platform: "sleeper", leagueId: "1180208371531350016" }}
      {...(onFind === undefined ? {} : { onFind })}
    />,
  );
}

describe("theirLoss", () => {
  it("is the other team's cost a week when the person gains and they lose a lot", () => {
    const loss = theirLoss(trade(10, -33), "1", EVEN);
    expect(loss?.them.label).toBe("Rams");
    expect(loss?.mine.teamId).toBe("1");
    expect(loss?.weekly).toBeCloseTo(3.3);
  });

  it.each([
    ["they gain", 10, 12],
    ["they lose a little", 10, -12],
    ["they lose exactly the limit", 10, -THEIR_LIMIT * WEEKS],
    ["it rounds to the limit as shown", 10, -20.4],
  ])("is nothing when %s", (_, mine, theirs) => {
    expect(theirLoss(trade(mine, theirs), "1", EVEN)).toBeNull();
  });

  it("starts just past the limit as shown", () => {
    expect(theirLoss(trade(10, -20.6), "1", EVEN)?.weekly).toBeCloseTo(2.06);
  });

  it("counts a trade that is about even for the person", () => {
    expect(theirLoss(trade(0.2, -40), "1", EVEN)).not.toBeNull();
    expect(theirLoss(trade(-0.4, -40), "1", EVEN)).not.toBeNull();
  });

  it("is nothing when the trade is worse for the person too", () => {
    expect(theirLoss(trade(-0.5, -40), "1", EVEN)).toBeNull();
    expect(theirLoss(trade(-30, -40), "1", EVEN)).toBeNull();
  });

  it("is nothing when the person's team isn't in the trade", () => {
    expect(theirLoss(trade(10, -40), null, EVEN)).toBeNull();
    expect(theirLoss(trade(10, -40), "7", EVEN)).toBeNull();
  });

  it("is nothing for a trade that doesn't have two sides", () => {
    const one = { ...trade(10, -40), sides: [side({})] } as TradeAnalysisOut;
    expect(theirLoss(one, "1", EVEN)).toBeNull();
  });

  it("reads the other team whichever side the person is on", () => {
    const [a, b] = trade(-40, 10).sides;
    const turned = { ...trade(0, 0), sides: [a!, b!] } as TradeAnalysisOut;
    const loss = theirLoss(turned, "2", EVEN);
    expect(loss?.them.teamId).toBe("1");
    expect(loss?.weekly).toBeCloseTo(4);
  });

  it("never divides by no weeks", () => {
    const none = { ...trade(10, -3), weeksCounted: 0 } as TradeAnalysisOut;
    expect(theirLoss(none, "1", EVEN)?.weekly).toBe(3);
  });
});

describe("wanted", () => {
  it("names the players the person gets that offers can be found for", () => {
    const gets = [p("k", "Kicker", "K"), p("a", "A Back", "RB"), p("d", "Defense", "DEF")];
    expect(wanted(side({ gets })).map((x) => x.name)).toEqual(["A Back"]);
  });

  it("stops at two", () => {
    const gets = [p("a", "A", "QB"), p("b", "B", "WR"), p("c", "C", "TE")];
    expect(wanted(side({ gets })).map((x) => x.name)).toEqual(["A", "B"]);
  });

  it("leaves out a player the numbers can't count and one without a position", () => {
    const gets = [{ ...p("a", "A", "RB"), unrated: true }, p("b", "B", null)];
    expect(wanted(side({ gets }))).toEqual([]);
  });

  it("covers the four positions the finder trades", () => {
    expect([...FINDABLE].sort()).toEqual(["QB", "RB", "TE", "WR"]);
  });
});

describe("the note under a checked trade", () => {
  it("says what the trade costs the other team and leads to offers for the player", () => {
    const onFind = vi.fn<Find>();
    show(trade(10, -33), onFind);
    expect(screen.getByText("A lot to ask.")).toBeTruthy();
    expect(document.querySelector(".otl-their-loss")!.textContent).toContain(
      "By our numbers this costs Rams 3.3 points a week.",
    );
    fireEvent.click(screen.getByRole("button", { name: "See other offers for Other Back" }));
    expect(onFind).toHaveBeenCalledWith({ kind: "get", playerId: "r2", name: "Other Back" });
  });

  it("has a button for each of two players, in the trade's order", () => {
    const gets = [p("a", "First", "WR"), p("b", "Second", "TE"), p("c", "Third", "RB")];
    show(trade(10, -33, { gets }), vi.fn<Find>());
    const names = screen
      .getAllByRole("button", { name: /^See other offers for/ })
      .map((b) => b.textContent);
    expect(names).toEqual(["See other offers for First", "See other offers for Second"]);
  });

  it.each([
    ["the league has no ideas", null],
    ["nothing was given to ask with", undefined],
  ])("keeps the line without a button when %s", (_, onFind) => {
    show(trade(10, -33), onFind);
    expect(screen.getByText("A lot to ask.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^See other offers/ })).toBeNull();
  });

  it("keeps the line without a button when only a kicker comes back", () => {
    show(trade(10, -33, { gets: [p("k", "Kicker", "K")] }), vi.fn<Find>());
    expect(screen.getByText("A lot to ask.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^See other offers/ })).toBeNull();
  });

  it("stands before the way to the league, which is no longer the page's main button", () => {
    show(trade(10, -33), vi.fn<Find>());
    const note = document.querySelector(".otl-their-loss")!;
    const send = document.querySelector(".otl-send")!;
    expect(note.compareDocumentPosition(send) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(send.querySelector("a.ot-btn")).toBeTruthy();
    expect(send.querySelector('[data-kind="primary"]')).toBeNull();
  });

  it("leaves the way to the league as it was for a trade both can live with", () => {
    show(trade(10, -5), vi.fn<Find>());
    expect(document.querySelector(".otl-their-loss")).toBeNull();
    expect(document.querySelector('.otl-send [data-kind="primary"]')).toBeTruthy();
  });

  it("is silent when the trade is worse for the person", () => {
    show(trade(-30, -33), vi.fn<Find>());
    expect(document.querySelector(".otl-their-loss")).toBeNull();
  });

  it("is silent when the trade can't be judged", () => {
    const gets = [{ ...p("d", "Line Backer", "LB"), unrated: true }];
    show(trade(10, -33, { gets }), vi.fn<Find>());
    expect(screen.getByRole("heading", { name: "Not judged" })).toBeTruthy();
    expect(document.querySelector(".otl-their-loss")).toBeNull();
  });
});
