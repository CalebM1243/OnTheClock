/** In an auction with nobody up: whose turn it is to put a player up, from the draft's
 * word on it. Suggested players, bids and prices are the same either way. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { Panel, Pill } from "../src/ui/Panel";
import { spokenLine } from "../src/ui/spoken";
import { NOW, auctionState } from "./helpers";

afterEach(cleanup);

const ME = 7;

/** The auction with the draft's word on the block set. */
function said(news: object | null, change: (live: any) => void = () => undefined): DraftState {
  const base = auctionState();
  const live = structuredClone(base.live!) as any;
  change(live);
  return { ...base, live, block: news === null ? null : ({ at: 1, ...news } as never) };
}

const clock = (state: DraftState) => buildView(state, ME, NOW).clock!;
const nobody = (slot: number | null) => ({ block: null, nominatingSlot: slot });

describe("the header in an auction with nobody up", () => {
  it("says it is your turn to nominate, in the tone of being on the clock", () => {
    const view = clock(said(nobody(ME)));
    expect(view.headline).toBe("Your turn to nominate");
    expect(view.mode).toBe("mine");
    expect(view.sub).toBe("Last sale: Jalen Hurts to The Audibles");
  });

  it("names the team that is choosing, when it is not you", () => {
    const view = clock(said(nobody(4)));
    expect(view.headline).toMatch(/^.+ is nominating$/);
    expect(view.mode).toBe("noOrder");
  });

  it("says which sale it is when nobody knows: no word, an unknown slot, or a slot with no team", () => {
    for (const news of [null, nobody(null), { block: null }, nobody(99)]) {
      expect(clock(said(news)).headline).toBe("Sale 31");
    }
  });

  it("shows none of it once a player is up", () => {
    const up = {
      block: { playerId: "4034", bid: 1, bidderSlot: 2, nominatorSlot: 2, endsAt: NOW + 20_000 },
      nominatingSlot: ME,
    };
    expect(clock(said(up)).headline).toBe("Sale 31");
  });

  it("shows none of it when paused or over, or when the roster is full", () => {
    const paused = said(nobody(ME), (live) => (live.snapshot.status = "paused"));
    expect(clock(paused).headline).toBe("Draft paused");
    const over = said(nobody(ME), (live) => (live.snapshot.status = "complete"));
    expect(clock(over).headline).toBe("Draft complete");
    // Two players already, and a lineup of two spots.
    const full = said(nobody(ME), (live) => {
      live.snapshot.context.roster.slots = { QB: 1, BN: 1 };
    });
    expect(clock(full).headline).toBe("Sale 31");
  });

  it("never claims it for a snake draft", () => {
    const base = said(nobody(ME), (live) => (live.snapshot.context.settings.draftType = "snake"));
    expect(clock(base).headline).not.toBe("Your turn to nominate");
  });
});

describe("the sheet and the folded panel on your turn", () => {
  const sections = () =>
    [...document.querySelectorAll(".otc-fade > section, .otc-fade > .otc-table")].map(
      (el) => el.getAttribute("aria-label") ?? el.className,
    );

  const draw = (state: DraftState) => {
    cleanup();
    render(<Panel view={buildView(state, ME, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />);
  };

  it("moves the players to nominate above the list, and only on your turn", () => {
    draw(said(nobody(ME)));
    const mine = sections();
    draw(said(nobody(4)));
    const theirs = sections();
    const place = (list: string[]) => list.indexOf("Players to nominate");
    expect(place(theirs)).toBeGreaterThan(-1);
    expect(place(mine)).toBeLessThan(place(theirs));
    // The last sale's card is there only while somebody else chooses.
    expect(theirs[0]).toBe("Last sale");
    expect(mine.filter((name) => name !== "Players to nominate")).toEqual(
      theirs.slice(1).filter((name) => name !== "Players to nominate"),
    );
  });

  it("says it in the folded pill too", () => {
    cleanup();
    render(<Pill view={buildView(said(nobody(ME)), ME, NOW)} onExpand={() => undefined} />);
    expect(screen.getByRole("button").textContent).toBe("Your turn to nominate");
  });

  it("changes no suggested player, bid or price", () => {
    const mine = buildView(said(nobody(ME)), ME, NOW).advice.auction!;
    const theirs = buildView(said(nobody(4)), ME, NOW).advice.auction!;
    expect({ ...mine, nominateFirst: false }).toEqual(theirs);
  });
});

describe("the header in an auction: the last sale and the money", () => {
  const LAST = "Jalen Hurts";
  /** The last sale for $41, bought by the team in `slot`. */
  const sold = (slot: number, change: (live: any) => void = () => undefined) =>
    said(null, (live) => {
      const last = live.snapshot.picks.reduce((a: any, b: any) => (b.pickNo > a.pickNo ? b : a));
      last.auctionAmount = 41;
      last.draftSlot = slot;
      last.manager = { ...last.manager, teamName: `Team ${slot}` };
      change(live);
    });
  const at = (state: DraftState, bid: { name: string; most: number } | null = null) =>
    buildView(state, ME, NOW, null, bid).clock!;

  it("says who bought him and where you stopped, only for that very player", () => {
    const theirs = sold(4);
    expect(at(theirs)).toMatchObject({ headline: "Sale 31", sub: `${LAST} to Team 4 for $41` });
    expect(at(theirs, { name: LAST, most: 38 }).sub).toBe(
      `${LAST} to Team 4 for $41. You stopped at $38`,
    );
    for (const other of [
      { name: LAST, most: 0 }, // passed
      { name: "Somebody Else", most: 38 }, // the sale before
    ]) {
      expect(at(theirs, other).sub).toBe(`${LAST} to Team 4 for $41`);
    }
  });

  it("says you got him, until it is your turn to nominate", () => {
    const mine = sold(ME);
    expect(at(mine, { name: LAST, most: 45 })).toMatchObject({
      mode: "noOrder",
      headline: `You got ${LAST}`,
      sub: "Yours for $41",
      won: true,
    });
    const turn = at({ ...mine, block: { at: 1, ...nobody(ME) } });
    expect(turn).toMatchObject({ mode: "mine", sub: `You got ${LAST} for $41` });
    expect(turn.won).toBeUndefined();
    const paused = at(sold(ME, (live) => (live.snapshot.status = "paused")));
    expect(paused).toMatchObject({ headline: "Draft paused", sub: `You got ${LAST} for $41` });
    // Nobody's team is chosen: no sale is "yours".
    expect(buildView(mine, null, NOW).clock!.headline).toBe("Sale 31");
  });

  it("starts at the first sale, whoever was kept", () => {
    const kept = said(null, (live) => {
      for (const pick of live.snapshot.picks) pick.isKeeper = true;
    });
    expect(at(kept)).toMatchObject({ headline: "Sale 1", sub: "Nobody sold yet" });
  });

  it("shows your money and spots, and none when the board does not know them", () => {
    const money = (left: number | null, spots: number) =>
      at(
        said(null, (live) => {
          const id = live.snapshot.context.slotToManagerId[String(ME)];
          const team = live.snapshot.teams.find((one: any) => one.managerId === id);
          Object.assign(team, { budgetLeft: left, rosterSpotsLeft: spots });
        }),
      );
    expect(money(188, 14).money).toEqual({ left: 188, spots: 14 });
    expect(money(null, 14).money).toBeUndefined();
    const drawn = said(null, (live) => {
      const id = live.snapshot.context.slotToManagerId[String(ME)];
      const team = live.snapshot.teams.find((one: any) => one.managerId === id);
      Object.assign(team, { budgetLeft: 5, rosterSpotsLeft: 1 });
    });
    render(
      <Panel
        view={buildView(drawn, ME, NOW)}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
      />,
    );
    expect(document.querySelector(".otc-clock-money")?.textContent).toBe("$5left, 1 spot");
  });

  it("is told to a screen reader when you get a player, not when others do", () => {
    const told = (slot: number) => spokenLine(buildView(sold(slot), ME, NOW));
    expect(told(ME)).toBe(`You got ${LAST}`);
    expect(told(4)).toBe("");
  });
});
