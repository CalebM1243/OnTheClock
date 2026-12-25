/** A saved Sleeper league is read again when a prep page opens, and what the person typed
 * stays (#1508). Made-up league. */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LeagueFormat } from "../src/core/api.gen";
import {
  LAST_READ_KEY,
  newsOf,
  NO_ORDER_MS,
  rememberRead,
  STALE_MS,
  wantsRead,
} from "../src/site/last-read";
import { LeagueBar } from "../src/site/LeagueBar";
import { loadSetup, saveSetup, setupFromSleeper, type LeagueSetup } from "../src/site/league-setup";
import { rememberFacts } from "../src/site/ready";
import { SAVED_LEAGUE_KEYS } from "../src/site/saved-league";
import { useState } from "preact/hooks";

afterEach(cleanup);

const ID = "900";
const NOW = Date.now();

const LEAGUE = {
  teams: 12,
  lineup: "1qb",
  scoring: "half",
  bench: 6,
  flex: 1,
  tePremium: 0,
  kicker: true,
  slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 },
  passTd: 4,
  draftType: "snake",
  reversalRound: 0,
  formatName: "",
  slot: null,
  budget: 200,
  maxKeepers: null,
  draftDate: null,
  drafted: false,
  scoringLeftOut: [],
  catchPoints: null,
  leagueTeams: 12,
  leagueBudget: null,
} as unknown as LeagueFormat;

function store() {
  const map = new Map<string, string>();
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => void map.set(key, value),
    removeItem: (key: string) => void map.delete(key),
  };
}

/** A browser that read the league (`first`) at `at`, then had `typed` typed over it. */
function browser(first: LeagueFormat, typed: Partial<LeagueSetup> = {}, at = NOW - STALE_MS * 2) {
  const kept = store();
  const patch = setupFromSleeper(first, ID, "Made Up League");
  saveSetup(kept, { ...loadSetup(kept), ...patch, formatRead: true, ...typed });
  rememberRead(kept, patch, first.drafted, at);
  rememberFacts(kept, `sleeper:${ID}`, { teams: 12, dateMs: null, readAt: at, drafted: false });
  kept.setItem("ontheclock.keepers.sleeperUser.v1", "me_1");
  return kept;
}

/** Opens a page with the league's row; the league now reads as `later`. */
function open(kept: ReturnType<typeof store>, later: LeagueFormat) {
  const fetch = vi.fn((url: string) =>
    Promise.resolve({
      status: 200,
      json: () =>
        Promise.resolve(
          url.includes("/keepers/sleeper/")
            ? { league: later, leagueName: "Made Up League", players: [], costSeason: null }
            : {},
        ),
    }),
  );
  function Page() {
    const [setup, setSetup] = useState(() => loadSetup(kept));
    return (
      <LeagueBar
        setup={setup}
        onChange={(next: LeagueSetup) => {
          saveSetup(kept, next);
          setSetup(next);
        }}
        storage={kept}
        serverUrl="https://otc.example"
        token=""
        fetch={fetch}
      />
    );
  }
  render(<Page />);
  return () => fetch.mock.calls.filter(([url]) => url.includes("/keepers/sleeper/")).length;
}

const ROOKIE = { ...LEAGUE, rookieDraft: true, draftRounds: 4 } as LeagueFormat;

describe("a prep page opened later", () => {
  it("takes the draft spot once Sleeper has it, and says so", async () => {
    const kept = browser(LEAGUE);
    const reads = open(kept, { ...LEAGUE, slot: 7 });
    await screen.findByText("Sleeper has your draft spot: pick 7.");
    expect(loadSetup(kept).slot).toBe(7);
    expect(reads()).toBe(1);
  });

  it("keeps what the person typed", async () => {
    const kept = browser(LEAGUE, { slot: 3, scoring: "std" });
    open(kept, { ...LEAGUE, slot: 7, scoring: "ppr", passTd: 6 });
    await waitFor(() => expect(loadSetup(kept).passTd).toBe(6));
    expect(loadSetup(kept)).toMatchObject({ slot: 3, scoring: "std" });
  });

  it("takes the picks of a rookie draft with its order, and trades made since", async () => {
    const kept = browser({ ...ROOKIE, slot: 4, myPicks: [4, 16, 28, 40] });
    open(kept, { ...ROOKIE, slot: 4, myPicks: [4, 28, 33, 40] });
    await waitFor(() => expect(loadSetup(kept).rookie?.picks).toEqual([4, 28, 33, 40]));
  });

  it("learns that a league saved before this was known has a rookie draft", async () => {
    const kept = browser({ ...LEAGUE, slot: 4 });
    kept.setItem(LAST_READ_KEY, "null");
    open(kept, { ...ROOKIE, slot: 4, myPicks: [4, 16] });
    await waitFor(() =>
      expect(loadSetup(kept).rookie).toEqual({ id: ID, rounds: 4, picks: [4, 16] }),
    );
  });

  it("forgets the rookie draft when the coming draft is no longer one", async () => {
    const kept = browser({ ...ROOKIE, slot: 4, myPicks: [4] });
    open(kept, { ...LEAGUE, slot: 4 });
    await waitFor(() => expect("rookie" in loadSetup(kept)).toBe(false));
  });
});

describe("whether to read again", () => {
  it("is after a day, or some minutes while there is no order; never after the draft", () => {
    const facts = { drafted: false };
    const known = browser({ ...LEAGUE, slot: 4 }, {}, 1000);
    expect(wantsRead(known, loadSetup(known), facts, 1000 + STALE_MS)).toBe(false);
    expect(wantsRead(known, loadSetup(known), facts, 1001 + STALE_MS)).toBe(true);
    expect(wantsRead(known, loadSetup(known), { drafted: true }, 1001 + STALE_MS)).toBe(false);
    const open = browser(LEAGUE, {}, 1000);
    expect(wantsRead(open, loadSetup(open), facts, 1000 + NO_ORDER_MS)).toBe(false);
    expect(wantsRead(open, loadSetup(open), facts, 1001 + NO_ORDER_MS)).toBe(true);
  });

  it("takes only an unknown spot when no read was kept", () => {
    const kept = browser(LEAGUE);
    kept.setItem(LAST_READ_KEY, "not json");
    const patch = setupFromSleeper({ ...LEAGUE, slot: 3, scoring: "ppr" }, ID);
    expect(newsOf(kept, loadSetup(kept), patch)).toEqual({ slot: 3 });
  });

  it("is forgotten with the saved league", () => {
    expect(SAVED_LEAGUE_KEYS).toContain(LAST_READ_KEY);
  });
});
