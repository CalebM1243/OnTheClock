/** More leaves out a page that can never hold anything: trades or pickups are switched off
 * and the season has none (issue #1743). */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { NO_MOVES_KEY, knownNoMoves, rememberNoMoves } from "../src/league/kind";
import type { LeagueFetch } from "../src/league/load";
import { MoreList } from "../src/league/MoreList";
import { noMovesIn, type NoMoves, type Play } from "../src/league/play";
import { MORE_GROUPS, TABS, moreRows } from "../src/league/tabs";

afterEach(cleanup);

const LEAGUE = "1180208371531350016";
const KEY = `sleeper:${LEAGUE}`;

function store(items: Record<string, string> = {}) {
  const map = new Map(Object.entries(items));
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => void map.set(key, value),
    removeItem: (key: string) => void map.delete(key),
  };
}
const chosen = () =>
  store({ "ontheclock.league.v1": JSON.stringify({ leagueId: LEAGUE, username: "bea" }) });

const rows = (play: Play | null, no: NoMoves, dynasty = false) =>
  Object.fromEntries(
    moreRows(play, dynasty, no).flatMap((g) => g.items.map((i) => [i.tab.id, i.about])),
  );
const NO_TRADES = { trades: true, pickups: false };
const NO_PICKUPS = { trades: false, pickups: true };
const NEITHER = { trades: true, pickups: true };

describe("the format answer", () => {
  it("counts a kind of move as gone only when it is off and none was made", () => {
    expect(noMovesIn({ tradesOff: true, tradesMade: false })).toEqual(NO_TRADES);
    expect(noMovesIn({ addsOff: true, addsMade: false })).toEqual(NO_PICKUPS);
    expect(
      noMovesIn({ tradesOff: true, tradesMade: false, addsOff: true, addsMade: false }),
    ).toEqual(NEITHER);
  });

  it("hides nothing for history from before the switch, a failed read or odd values", () => {
    const some = { trades: false, pickups: false };
    expect(noMovesIn({ tradesOff: true, tradesMade: true, addsOff: true, addsMade: true })).toEqual(
      some,
    );
    // The server leaves `tradesMade` out when Sleeper couldn't say.
    expect(noMovesIn({ tradesOff: true, addsOff: true })).toEqual(some);
    expect(noMovesIn({ tradesOff: true, tradesMade: null })).toEqual(some);
    expect(noMovesIn({ tradesMade: false, addsMade: false })).toEqual(some);
    expect(noMovesIn({ tradesOff: 1, tradesMade: 0 })).toEqual(some);
    expect(noMovesIn(null)).toEqual(some);
    expect(noMovesIn({})).toEqual(some);
  });
});

describe("the rows under More", () => {
  it("are untouched in a league that can trade and pick up", () => {
    expect(moreRows("usual", false)).toBe(MORE_GROUPS);
    expect(moreRows("usual", false, { trades: false, pickups: false })).toBe(MORE_GROUPS);
  });

  it("drop What if with trades off, and say what is left of the others", () => {
    const shown = rows("usual", NO_TRADES);
    expect(shown).not.toHaveProperty("whatif");
    expect(shown.moves).toBe("Every pickup, graded.");
    expect(shown.recap).toBe("Awards: best pickup, most active manager.");
    expect(shown.managers).toBe(rows("usual", { trades: false, pickups: false }).managers);
    // Nothing else moved.
    const all = MORE_GROUPS.flatMap((g) => g.items.map((i) => i.tab.id));
    expect(Object.keys(shown)).toEqual(all.filter((id) => id !== "whatif"));
  });

  it("keep every page with pickups off alone", () => {
    const shown = rows("usual", NO_PICKUPS);
    expect(Object.keys(shown)).toEqual(MORE_GROUPS.flatMap((g) => g.items.map((i) => i.tab.id)));
    expect(shown.moves).toBe("Every trade, graded.");
    expect(shown.recap).toBe("Awards: best trade, most active manager.");
  });

  it("drop Trades and pickups too with both off, and promise no trade or pickup award", () => {
    const shown = rows("usual", NEITHER);
    expect(shown).not.toHaveProperty("whatif");
    expect(shown).not.toHaveProperty("moves");
    expect(shown.recap).toBe("Awards: champion, luckiest team, draft steal.");
    expect(shown.managers).toBe("Each manager's lineup skill.");
    for (const about of Object.values(shown)) expect(about).not.toMatch(/trade|pickup/i);
  });

  it("drop Managers as well in best ball with both off: it lists nothing else there", () => {
    for (const play of ["best", "settled"] as const) {
      const shown = rows(play, NEITHER);
      expect(shown).not.toHaveProperty("managers");
      expect(shown).not.toHaveProperty("moves");
      expect(shown).toHaveProperty("recap");
      expect(rows(play, NO_TRADES).managers).toBe("Each manager's trades and pickups.");
    }
  });

  it("keep a guillotine league's and a dynasty league's own rows", () => {
    expect(rows("guillotine", NEITHER)).toHaveProperty("whos-left");
    expect(Object.keys(rows("usual", NEITHER, true))[0]).toBe("dynasty-roster");
  });

  it("keep every tab id, so an old link still opens its page", () => {
    for (const id of ["whatif", "moves", "managers", "recap"]) {
      expect(TABS.map((tab) => tab.id)).toContain(id);
    }
  });
});

describe("what a device keeps", () => {
  it("remembers per league, and forgets when moves are possible again", () => {
    const kept = chosen();
    const of = { storage: kept, platform: "sleeper" as const };
    expect(knownNoMoves(of)).toEqual({ trades: false, pickups: false });
    rememberNoMoves(kept, KEY, NEITHER);
    rememberNoMoves(kept, "sleeper:2", NO_TRADES);
    expect(knownNoMoves(of)).toEqual(NEITHER);
    expect(JSON.parse(kept.getItem(NO_MOVES_KEY) ?? "")).toEqual({ [KEY]: "tp", "sleeper:2": "t" });
    rememberNoMoves(kept, KEY, { trades: false, pickups: false });
    expect(knownNoMoves(of)).toEqual({ trades: false, pickups: false });
    expect(JSON.parse(kept.getItem(NO_MOVES_KEY) ?? "")).toEqual({ "sleeper:2": "t" });
  });

  it("holds the newest 20 leagues, and reads junk as nothing known", () => {
    const kept = chosen();
    for (let n = 0; n < 25; n += 1) rememberNoMoves(kept, `sleeper:${n}`, NO_PICKUPS);
    const all = JSON.parse(kept.getItem(NO_MOVES_KEY) ?? "") as Record<string, string>;
    expect(Object.keys(all)).toHaveLength(20);
    expect(all).not.toHaveProperty("sleeper:0");
    expect(all).toHaveProperty("sleeper:24");
    for (const junk of ["not json", "[1]", JSON.stringify({ [KEY]: 7 }), "null"]) {
      const odd = chosen();
      odd.setItem(NO_MOVES_KEY, junk);
      expect(knownNoMoves({ storage: odd, platform: "sleeper" })).toEqual({
        trades: false,
        pickups: false,
      });
    }
  });
});

describe("the More page", () => {
  const answering =
    (body: unknown, status = 200): LeagueFetch =>
    () =>
      Promise.resolve(new Response(JSON.stringify(body), { status }));
  const show = (fetch: LeagueFetch, storage = chosen()) => {
    render(
      <MoreList
        serverUrl="https://example.test"
        storage={storage}
        fetch={fetch}
        token="k"
        platform="sleeper"
        now={() => 0}
        onPick={() => {}}
      />,
    );
    return storage;
  };
  const names = () => screen.getAllByRole("button").map((b) => b.getAttribute("aria-label"));

  it("takes the rows away once the league says both are off and none was made", async () => {
    const kept = show(
      answering({
        guillotine: false,
        tradesOff: true,
        tradesMade: false,
        addsOff: true,
        addsMade: false,
      }),
    );
    // "Playoff odds" shows once the league's kind is known.
    await waitFor(() => expect(names()).toContain("Playoff odds"));
    expect(names()).not.toContain("What if");
    expect(names()).not.toContain("Trades and pickups");
    expect(names()).toContain("Season recap");
    expect(names()).toContain("Managers");
    expect(document.body.textContent).toContain("Awards: champion, luckiest team, draft steal.");
    // The next visit opens without them: nothing jumps.
    cleanup();
    show(() => new Promise(() => {}), kept);
    expect(names()).toContain("Playoff odds");
    expect(names()).not.toContain("What if");
    expect(names()).not.toContain("Trades and pickups");
  });

  it("keeps every row when the server couldn't say whether any was made", async () => {
    show(answering({ guillotine: false, tradesOff: true, addsOff: true }));
    await waitFor(() => expect(names()).toContain("Playoff odds"));
    expect(names()).toContain("What if");
    expect(names()).toContain("Trades and pickups");
  });

  it("keeps what it knew when the read fails, and puts rows back when moves return", async () => {
    const kept = chosen();
    rememberNoMoves(kept, KEY, NO_TRADES);
    show(answering({ detail: "Sleeper is unavailable" }, 503), kept);
    await waitFor(() => expect(names()).toContain("Playoff odds"));
    expect(names()).not.toContain("What if");
    cleanup();
    show(answering({ guillotine: false }), kept);
    await waitFor(() => expect(names()).toContain("What if"));
  });
});
