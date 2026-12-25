/** The prep pages say what they changed to make a Sleeper league fit. */
import { describe, expect, it } from "vitest";

import { boardPath } from "../src/board/load";
import {
  formatFromLink,
  formatFromSetup,
  requestBody,
  type KeeperExtras,
} from "../src/keepers/load";
import {
  DEFAULT_SETUP,
  boardFormat,
  cleanSetup,
  sheetSettings,
  type LeagueSetup,
} from "../src/site/league-setup";

const LEAGUE: LeagueSetup = cleanSetup({
  ...DEFAULT_SETUP,
  auction: true,
  budget: 100,
  passTd: 6,
  tePremium: 1,
  slots: { QB: 1, RB: 2, WR: 3, TE: 2, FLEX: 1, K: 1, DEF: 1, BN: 6 },
});

describe("what each prep page asks about", () => {
  it("asks the tier list about the tight end premium and the lineup spots", () => {
    expect(boardFormat(LEAGUE)).toMatchObject({ tePremium: 1, slots: LEAGUE.slots });
  });

  it("asks the cheat sheet about the budget and the passing touchdown", () => {
    expect(sheetSettings(LEAGUE)).toMatchObject({ budget: 100, passTd: 6 });
  });

  it("asks Keepers about the lineup spots and the passing touchdown", () => {
    const extras: KeeperExtras = { linear: false, reversalRound: 0, maxKeepers: 0 };
    const body = requestBody(formatFromSetup(LEAGUE, extras), [
      { playerId: "1", name: "One", position: "RB", team: "KC", cost: "5" },
    ]);
    expect(body).toMatchObject({ league: { slots: LEAGUE.slots, passTd: 6 } });
  });
});

describe("what stays as before", () => {
  it("asks nothing new for the usual lineup, whatever its bench", () => {
    const usual = cleanSetup({
      ...DEFAULT_SETUP,
      slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 9 },
    });
    expect(boardFormat(usual)).toEqual({ scoring: "ppr", superflex: false, teams: 10, passTd: 4 });
    const extras: KeeperExtras = { linear: false, reversalRound: 0, maxKeepers: 3 };
    const format = formatFromSetup(usual, extras);
    expect([format.slots, format.passTd]).toEqual([undefined, undefined]);
  });

  it("writes the lineup and premium into the tier list's address", () => {
    expect(boardPath(boardFormat(LEAGUE))).toContain("te_premium=1&slots=QB%2CRB%2CRB%2CWR");
  });

  it("uses a link's lineup, not the league's spots, for a visit from a draft", () => {
    const base = formatFromSetup(LEAGUE, { linear: false, reversalRound: 0, maxKeepers: 3 });
    const linked = formatFromLink("?teams=8&lineup=1qb", base);
    expect([linked.slots, linked.passTd, linked.teams]).toEqual([undefined, undefined, 8]);
  });
});
