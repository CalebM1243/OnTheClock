// The draft prep pages filled in from a Yahoo league (#1396). Made-up league.
import { describe, expect, it } from "vitest";

import type { YahooSetupOut } from "../src/core/api.gen";
import {
  cleanSetup,
  describeSetup,
  leagueLabel,
  lineupOf,
  setupFromYahoo,
  yahooFillNote,
} from "../src/site/league-setup";
import { leagueKey, loadReady, rememberFacts } from "../src/site/ready";

const ID = "461000006288";
const READ: YahooSetupOut = {
  teamName: null,
  leagueName: "Made Up League",
  status: "pre_draft",
  unread: [],
  scoringNotRead: 0,
  league: {
    teams: 10,
    lineup: "sf",
    scoring: "half",
    bench: 6,
    flex: 1,
    tePremium: 0,
    kicker: true,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPER_FLEX: 1, K: 1, DEF: 1, BN: 6 },
    passTd: 6,
    defenders: 0,
    draftType: "snake",
    reversalRound: 0,
    formatName: "",
    slot: 7,
    budget: 200,
    maxKeepers: null,
    draftDate: 1_820_000_000_000,
    drafted: false,
    scoringLeftOut: [],
    catchPoints: null,
    leagueTeams: null,
    leagueBudget: null,
  },
};

describe("a Yahoo league on the prep pages", () => {
  it("fills in every field and names the league", () => {
    const setup = cleanSetup(setupFromYahoo(READ, ID));
    expect(setup.source).toEqual({ kind: "yahoo", id: ID, name: "Made Up League" });
    expect([setup.teams, setup.scoring, lineupOf(setup.slots), setup.passTd, setup.slot]).toEqual([
      10,
      "half",
      "sf",
      6,
      7,
    ]);
    expect(setup.settingsRead).toBe(true);
    expect(describeSetup(setup)).toContain("half PPR");
    expect(leagueLabel({ kind: "yahoo", id: ID })).toBe("Yahoo league");
  });

  it("names what Yahoo didn't say", () => {
    const note = yahooFillNote({ ...READ, unread: ["slot", "draft_date"], scoringNotRead: 2 });
    expect(note).toContain("Filled in from your Yahoo league.");
    expect(note).toContain("Yahoo didn't say your draft spot and the draft's date.");
    expect(note).toContain("2 of your league's scoring rules");
    expect(yahooFillNote(READ)).toBe("Filled in from your Yahoo league.");
  });

  it("keeps the draft date for Get ready", () => {
    const kept = new Map<string, string>();
    const store = {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
    };
    const key = leagueKey({ kind: "yahoo", id: ID }) ?? "";
    rememberFacts(store, key, { dateMs: READ.league.draftDate, readAt: 1, drafted: false });
    expect(loadReady(store).facts[key]?.dateMs).toBe(READ.league.draftDate);
  });
});
