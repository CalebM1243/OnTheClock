import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WaiverAdvice, WaiverAlert, WaiverPlayer } from "../src/core/api.gen";
import { AdviceView, playerLabel } from "../src/league/LeagueApp";
import { loadAdvice, looksLikeAdvice } from "../src/league/load";
import {
  actionText,
  cleared,
  isNew,
  LEAGUES_KEPT,
  loadSeen,
  saveSeen,
  stakeText,
  statusesOf,
} from "../src/league/news-alerts";

afterEach(cleanup);

class MemoryStore {
  readonly items = new Map<string, string>();
  getItem(key: string): string | null {
    return this.items.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.items.set(key, value);
  }
  removeItem(key: string): void {
    this.items.delete(key);
  }
}

function player(id: string, name: string, extra: Partial<WaiverPlayer> = {}): WaiverPlayer {
  return {
    playerId: id,
    name,
    position: "RB",
    team: "KC",
    injury: null,
    perGame: 10,
    updatedAt: null,
    statusChanged: false,
    averaged: false,
    counted: null,
    projected: 11.5,
    ...extra,
  };
}

const HURT = player("1", "Ann Starter", { injury: "Out", projected: 0 });
const FIX = player("9", "Cal Pickup");
const OUT_ALERT: WaiverAlert = {
  kind: "injury",
  inSetLineup: false,
  started: false,
  inactivesOut: false,
  player: HURT,
  inLineup: true,
  pointsAtStake: 24.6,
  weeks: 6,
  action: "replace",
  replacement: {
    add: FIX,
    drop: player("2", "Ben Bench"),
    gain: 12.3,
    bid: 8,
    weeksLeft: null,
    toIr: null,
    fromNextWeek: false,
    after: [],
    dropStarts: false,
    addable: null,
    overLimit: null,
  },
  adds: null,
  overLimit: null,
};
const RISING: WaiverAlert = {
  kind: "rising",
  inSetLineup: null,
  started: false,
  inactivesOut: false,
  player: player("7", "Dee Rising", { position: "WR" }),
  inLineup: false,
  pointsAtStake: 11,
  weeks: 6,
  action: "claim",
  replacement: null,
  adds: 4210,
  overLimit: null,
};

function advice(extra: Partial<WaiverAdvice> = {}): WaiverAdvice {
  return {
    week: 9,
    played: [],
    lookAgain: null,
    guillotine: null,
    budgetLeft: 50,
    projectionsAt: null,
    starters: ["3"],
    roster: [HURT, player("2", "Ben Bench"), player("3", "Gus Healthy")],
    moves: [],
    streams: [],
    linesAt: null,
    injuriesAt: null,
    hasDefenders: false,
    weeklySource: "sleeper",
    smallMoves: false,
    wednesdayForecast: false,
    lockHold: "",
    trendingAt: null,
    newsWindow: null,
    refreshSeconds: null,
    resting: [],
    trending: [],
    alerts: [OUT_ALERT, RISING],
    irReturns: [],
    ...extra,
  };
}

describe("alert wording", () => {
  it("says what the news costs or brings over the rest of the season", () => {
    expect(stakeText(OUT_ALERT)).toBe("-24.6 pts over 6 weeks");
    expect(stakeText(RISING)).toBe("+11.0 pts over 6 weeks");
    expect(stakeText({ ...OUT_ALERT, weeks: 1 })).toBe("-24.6 pts this week");
    expect(stakeText({ ...OUT_ALERT, pointsAtStake: 0 })).toBe("No effect on your lineup");
  });

  it("says what to do", () => {
    expect(actionText({ ...OUT_ALERT, inSetLineup: true }, playerLabel)).toBe(
      "Bench him. Best pickup: claim Cal Pickup (RB, KC), dropping Ben Bench (RB, KC) " +
        "(+12.3 pts over the next weeks).",
    );
    const fix = OUT_ALERT.replacement;
    if (fix === null) throw new Error("no fix");
    const stashed = { ...OUT_ALERT, replacement: { ...fix, drop: null, toIr: FIX } };
    expect(actionText(stashed, playerLabel)).toContain("moving Cal Pickup (RB, KC) to IR");
    const late = { ...OUT_ALERT, replacement: { ...OUT_ALERT.replacement!, fromNextWeek: true } };
    expect(actionText(late, playerLabel)).toContain(
      "from next week (Cal Pickup's game has started)",
    );
    const claimed = { ...late, replacement: { ...late.replacement, addable: "claim" as const } };
    expect(actionText(claimed, playerLabel)).toContain("over the next weeks, from next week).");
    expect(actionText({ ...OUT_ALERT, replacement: null, inSetLineup: true }, playerLabel)).toBe(
      "Bench him. No free agent is worth a claim right now.",
    );
    expect(
      actionText(
        { ...OUT_ALERT, action: "sit", replacement: null, inSetLineup: true },
        playerLabel,
      ),
    ).toBe("Bench him. No free agent is worth a claim right now.");
    expect(
      actionText({ ...OUT_ALERT, action: "sit", inLineup: false, replacement: null }, playerLabel),
    ).toBe("He's already on your bench. No free agent is worth a claim right now.");
    expect(actionText({ ...OUT_ALERT, action: "watch" }, playerLabel)).toMatch(/inactives/);
    expect(actionText({ ...OUT_ALERT, action: "watch", inLineup: false }, playerLabel)).toMatch(
      /no change/,
    );
    // He'd start if healthy, but the lineup shown benches him while he is in doubt.
    expect(actionText({ ...OUT_ALERT, action: "watch" }, playerLabel, true)).toMatch(
      /left out of your best lineup/,
    );
    expect(
      actionText({ ...OUT_ALERT, action: "watch", inLineup: false }, playerLabel, true),
    ).toMatch(/no change/);
    // Once the inactive list is out and he is still projected to play (issue #893): no "check".
    const settled = { ...OUT_ALERT, action: "watch" as const, inactivesOut: true };
    expect(actionText(settled, playerLabel)).toBe(
      "He still starts. The inactives are out and he is still projected to play.",
    );
    expect(actionText(settled, playerLabel, true)).toBe(
      "The inactives are out and he is still projected to play.",
    );
    expect(actionText(settled, playerLabel)).not.toMatch(/Check the inactives/);
    // A server from before the field was sent keeps the old wording.
    const { inactivesOut: _gone, ...older } = { ...OUT_ALERT, action: "watch" as const };
    expect(actionText(older as WaiverAlert, playerLabel)).toMatch(/Check the inactives/);
    // Before the inactives: the old wording.
    expect(actionText({ ...settled, inactivesOut: false }, playerLabel)).toMatch(
      /Check the inactives about 90 minutes/,
    );
    // Where he sits in the lineup the person set (issue #810).
    const bench = { ...OUT_ALERT, action: "watch" as const, inLineup: false };
    expect(actionText({ ...bench, inSetLineup: true }, playerLabel)).toBe(
      "He's in your lineup. See the Lineup tab.",
    );
    expect(actionText({ ...bench, inSetLineup: false }, playerLabel)).toMatch(/no change/);
    expect(actionText({ ...bench, inSetLineup: null }, playerLabel)).toBe("See the Lineup tab.");
    // An answer from a server that doesn't send it reads as before.
    const { inSetLineup: _sent, ...old } = bench;
    expect(actionText(old as WaiverAlert, playerLabel)).toMatch(/no change/);
    expect(
      actionText({ ...OUT_ALERT, action: "played", replacement: null, started: true }, playerLabel),
    ).toBe("His game has started, so only the weeks after this one count.");
    const ruledOut = { ...OUT_ALERT, action: "sit" as const, inLineup: false, replacement: null };
    expect(actionText({ ...ruledOut, inSetLineup: true }, playerLabel)).toBe(
      "Bench him. No free agent is worth a claim right now.",
    );
    expect(actionText({ ...ruledOut, inSetLineup: false }, playerLabel)).toBe(
      "He's already on your bench. No free agent is worth a claim right now.",
    );
    expect(actionText(RISING, playerLabel)).toBe(
      "Free in your league and rising fast (4,210 adds today): worth a claim.",
    );
  });
});

describe("a rising player who adds nothing this week (issue #1196)", () => {
  const rising = (extra: Partial<WaiverAlert>): WaiverAlert => ({
    ...OUT_ALERT,
    kind: "rising",
    action: "claim",
    inLineup: false,
    pointsAtStake: 0,
    weeks: 1,
    adds: 100,
    replacement: null,
    ...extra,
  });
  it("says no help this week, and that the claim is for later weeks", () => {
    expect(stakeText(rising({}))).toBe("No help this week");
    expect(actionText(rising({}), playerLabel)).toBe(
      "Free in your league and rising fast (100 adds today): worth a claim for later weeks.",
    );
  });
  it("never says 'this week' or 'later weeks' where it isn't true", () => {
    expect(stakeText(rising({ weeks: 6 }))).toBe("Under 0.1 pts over 6 weeks");
    expect(actionText(rising({ weeks: 6 }), playerLabel)).not.toContain("later weeks");
    expect(stakeText(rising({ pointsAtStake: 3, weeks: 1 }))).toBe("+3.0 pts this week");
  });
  it("keeps 'No effect on your lineup' for an injured player", () => {
    expect(stakeText({ ...OUT_ALERT, pointsAtStake: 0, inSetLineup: false })).toBe(
      "No effect on your lineup",
    );
  });
});

describe("best ball (issue #1227)", () => {
  it("never tells anyone to bench a player whose lineup sets itself", () => {
    const text = actionText({ ...OUT_ALERT, inSetLineup: true, bestBall: true }, playerLabel);
    expect(text).toContain("He can't score this week.");
    expect(text).not.toContain("Bench him");
    const watch = actionText({ ...OUT_ALERT, action: "watch", bestBall: true }, playerLabel);
    expect(watch).toBe("Sleeper counts your best lineup by itself.");
  });
});

describe("ruled-out wording follows the lineup and the pickups listed (issue #944)", () => {
  const OUT = { ...OUT_ALERT, replacement: null };
  const FIXED = OUT_ALERT;
  const REST = {
    none: "No free agent is worth a claim right now.",
    other: "See the pickups below.",
  };
  const first = (sit: boolean | null | undefined, inLineup = true) => {
    const { inSetLineup: _drop, ...bare } = OUT;
    return sit === undefined
      ? ({ ...bare, inLineup } as WaiverAlert)
      : { ...OUT, inLineup, inSetLineup: sit };
  };

  it.each([
    ["in the set lineup", true, true, "Bench him."],
    ["already on the bench", false, true, "He's already on your bench."],
    ["not known", null, false, "Keep him on the bench."],
    ["not sent, and he'd not start", undefined, false, "Keep him on the bench."],
    ["not sent, and he'd start", undefined, true, "Bench him."],
  ])("opens with the lineup fact: %s", (_name, inSet, inLineup, opening) => {
    for (const action of ["sit", "replace"] as const) {
      const alert = { ...first(inSet, inLineup), action };
      expect(actionText(alert, playerLabel, false, false)).toBe(`${opening} ${REST.none}`);
      expect(actionText(alert, playerLabel, false, true)).toBe(`${opening} ${REST.other}`);
    }
  });

  it("names the pickup at his position first, whether or not other moves exist", () => {
    for (const hasMoves of [false, true]) {
      const text = actionText({ ...FIXED, inSetLineup: false }, playerLabel, false, hasMoves);
      expect(text).toMatch(/^He's already on your bench\. Best pickup: claim Cal Pickup/);
      expect(text).not.toContain("No free agent");
    }
  });

  it("never says 'No free agent' beside a listed pickup, or 'Bench him' for a benched player", () => {
    const statuses = ["Out", "Doubtful", "IR", "Suspended"];
    for (const injury of statuses)
      for (const inSetLineup of [true, false, null, undefined])
        for (const inLineup of [true, false])
          for (const action of ["sit", "replace"] as const)
            for (const replacement of [null, FIXED.replacement])
              for (const hasMoves of [true, false]) {
                const alert = {
                  ...FIXED,
                  action,
                  inLineup,
                  replacement,
                  inSetLineup: inSetLineup as boolean | null,
                  player: { ...FIXED.player, injury },
                };
                const text = actionText(
                  alert,
                  playerLabel,
                  false,
                  hasMoves || replacement !== null,
                );
                if (hasMoves || replacement !== null) expect(text).not.toContain("No free agent");
                if (inSetLineup === false) expect(text).not.toContain("Bench him");
                expect(text.length).toBeGreaterThan(0);
              }
  });

  it("leaves a Questionable player's wording as it was", () => {
    const q = {
      ...OUT_ALERT,
      action: "watch" as const,
      player: { ...HURT, injury: "Questionable" },
    };
    for (const hasMoves of [true, false]) {
      expect(actionText(q, playerLabel, false, hasMoves)).toMatch(/Check the inactives/);
      expect(actionText(q, playerLabel, false, hasMoves)).not.toMatch(/pickups|free agent/);
    }
  });

  it("shows it on the page, from the answer's own pickups", () => {
    const base = { ...OUT_ALERT, replacement: null, inSetLineup: false };
    const { container } = render(
      <AdviceView
        advice={advice({ alerts: [base], moves: [OUT_ALERT.replacement!] })}
        now={0}
        onRefresh={() => {}}
      />,
    );
    expect(container.textContent).toContain("He's already on your bench. See the pickups below.");
    expect(container.textContent).not.toContain("No free agent");
    cleanup();
    const none = render(
      <AdviceView advice={advice({ alerts: [base], moves: [] })} now={0} onRefresh={() => {}} />,
    );
    expect(none.container.textContent).toContain("No free agent is worth a claim right now.");
  });
});

describe("what is new since the last visit", () => {
  it("is nothing on a first visit, then any changed status", () => {
    expect(isNew(OUT_ALERT, null)).toBe(false);
    expect(isNew(OUT_ALERT, { "1": "Questionable" })).toBe(true);
    expect(isNew(OUT_ALERT, { "1": "Out" })).toBe(false);
    expect(isNew(RISING, {})).toBe(true);
    expect(isNew(RISING, { "7": "rising" })).toBe(false);
  });

  it("finds roster players whose status cleared", () => {
    const a = advice();
    expect(cleared(a, null)).toEqual([]);
    expect(
      cleared(a, { "3": "Questionable", "2": "rising", "1": "Out" }).map((p) => p.name),
    ).toEqual(["Gus Healthy"]);
  });

  it("marks players whose game started, and still opens for an answer without the list", () => {
    const { container } = render(
      <AdviceView advice={advice({ played: ["1"] })} now={0} onRefresh={() => {}} />,
    );
    expect(container.textContent?.match(/played or playing/g)).toHaveLength(1);
    cleanup();
    const { played: _sent, ...older } = advice();
    const again = render(
      <AdviceView advice={older as WaiverAdvice} now={0} onRefresh={() => {}} />,
    );
    expect(again.container.textContent).toContain("Your roster this week");
    expect(again.container.textContent).not.toContain("played or playing");
  });

  it("keeps statuses per league, drops junk, and forgets the oldest leagues", () => {
    const store = new MemoryStore();
    expect(loadSeen(store, "sleeper:1:me")).toBeNull();
    const seen = statusesOf(advice());
    expect(seen).toEqual({ "1": "Out", "7": "rising" });
    saveSeen(store, "sleeper:1:me", seen, 1);
    expect(loadSeen(store, "sleeper:1:me")).toEqual(seen);
    for (let i = 0; i < LEAGUES_KEPT; i += 1) saveSeen(store, `espn:${i}`, {}, 10 + i);
    expect(loadSeen(store, "sleeper:1:me")).toBeNull();
    expect(loadSeen(store, `espn:${LEAGUES_KEPT - 1}`)).toEqual({});
    saveSeen(store, "bad key with spaces", seen, 99);
    expect(loadSeen(store, "bad key with spaces")).toBeNull();
    store.setItem(
      "ontheclock.league.alerts.v1",
      JSON.stringify({
        leagues: { "espn:5": { at: 1, seen: { "1": "Out", "2": 5, "<x>": "Out" } } },
      }),
    );
    expect(loadSeen(store, "espn:5")).toEqual({ "1": "Out" });
    store.setItem("ontheclock.league.alerts.v1", "{not json");
    expect(loadSeen(store, "espn:5")).toBeNull();
  });

  it("never throws when storage refuses a write", () => {
    const store = new MemoryStore();
    store.setItem = () => {
      throw new Error("full");
    };
    expect(() => saveSeen(store, "espn:1", {}, 1)).not.toThrow();
  });
});

describe("the alerts card", () => {
  it.each([
    [[] as string[], /left out of your best lineup/],
    [[OUT_ALERT.player.playerId], /still starts for now/],
  ])("words a doubtful starter by the lineup shown (starters %j)", (starters, wording) => {
    const doubt = { ...OUT_ALERT, action: "watch" as const };
    render(
      <AdviceView advice={advice({ starters, alerts: [doubt] })} now={0} onRefresh={() => {}} />,
    );
    expect(screen.getByText(wording)).toBeTruthy();
  });

  it("shows each alert with its stake and action, and what is new", () => {
    const storage = new MemoryStore();
    saveSeen(storage, "espn:1", { "1": "Questionable", "3": "Doubtful" }, 1);
    render(
      <AdviceView
        advice={advice()}
        now={0}
        onRefresh={() => {}}
        seen={{ storage, key: "espn:1" }}
      />,
    );
    expect(screen.getByRole("heading", { name: /News alerts/ }).textContent).toContain(
      "3 new since your last visit",
    );
    expect(screen.getByText("-24.6 pts over 6 weeks")).toBeTruthy();
    expect(screen.getByText(/Best pickup: claim Cal Pickup/)).toBeTruthy();
    expect(screen.getByText(/No longer on the injury report/)).toBeTruthy();
    // The card serves both platforms, so its footnote must not name only one.
    expect(screen.getByText(/your league's site \(Sleeper or ESPN\)/)).toBeTruthy();
    // What was shown is the next visit's baseline.
    expect(loadSeen(storage, "espn:1")).toEqual({ "1": "Out", "7": "rising" });
  });

  it("says so when there is no news, and works without storage", () => {
    render(<AdviceView advice={advice({ alerts: [] })} now={0} onRefresh={() => {}} />);
    expect(screen.getByText(/No injury news on your roster/)).toBeTruthy();
    expect(screen.queryByText(/new since/)).toBeNull();
  });

  it("an answer without alerts (an older server) still reads as advice, with none", async () => {
    const { alerts: _, ...old } = advice();
    expect(looksLikeAdvice(old)).toBe(true);
    const fetchFn = () => Promise.resolve({ status: 200, json: () => Promise.resolve(old) });
    const loaded = await loadAdvice(fetchFn, "https://server.test", "t", "123456789", "me");
    expect(loaded.kind === "ok" && loaded.advice.alerts).toEqual([]);
  });
});
