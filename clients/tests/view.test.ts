import type { ChannelStatus } from "../src/core/channel";
import { describe, expect, it } from "vitest";

import type { Option } from "../src/core/api.gen";
import type { AuctionBlock } from "../src/core/auction-block";
import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import {
  BLOCK_GRACE_MS,
  buildView,
  connectionView,
  estimateSecondsLeft,
  findingViews,
  heatLine,
  reasonsFor,
} from "../src/core/view";
import { demoMessages, demoSnapshot } from "../src/demo/scenario";
import { AT, NOW, auctionOption, auctionState, demo, demoState } from "./helpers";

function withLive(state: DraftState, change: (live: any) => void): DraftState {
  const live = structuredClone(state.live);
  change(live);
  return { ...state, live };
}

describe("buildView: before there is a board", () => {
  it("waits, and asks for a team only once it can list them", () => {
    const view = buildView(EMPTY_STATE, null, NOW);
    expect(view).toMatchObject({ hasBoard: false, teams: [], me: null, clock: null });
    expect(view.advice.status).toBe("noTeam");
    expect(buildView(EMPTY_STATE, 3, NOW).advice).toMatchObject({
      status: "pending",
      reason: "Waiting for the board…",
    });
  });
});

describe("buildView: on the clock", () => {
  const view = buildView(demoState({ picksMade: 30 }), 7, NOW);

  it("says so, with the pick and the time left", () => {
    expect(view.clock).toEqual({
      mode: "mine",
      headline: "You're on the clock",
      sub: "Round 3, pick 7 · 31st overall",
      secondsLeft: 52,
      turn: "pick-31",
    });
  });

  it("puts the best option first, with reasons from its numbers", () => {
    expect(view.advice.status).toBe("ready");
    expect(view.advice.title).toBe("Best pick now");
    expect(view.advice.best).toMatchObject({
      name: "Trey McBride",
      position: "TE",
      role: "Starts at TE",
      projectedPoints: 214,
    });
    expect(view.advice.best?.reasons).toEqual([
      "Only 7% likely to last to 4.06.",
      "11 points ahead of Kyren Williams.",
      "Adds 64 points to your team against what you'd expect to get at tight end later.",
    ]);
  });

  it("lists the other options with how far behind they are and their chance to last", () => {
    expect(view.advice.oddsLabel).toBe("There at 4.06");
    expect(view.advice.others[0]).toMatchObject({
      rank: 2,
      name: "Kyren Williams",
      role: "Starts at RB",
    });
    expect(view.advice.others).toHaveLength(29);
    const chances = view.advice.others.map((row) => row.chance);
    expect(chances.every((chance) => chance !== null && chance >= 0 && chance <= 1)).toBe(true);
    const behind = view.advice.others.map((row) => row.behind ?? -1);
    expect([...behind].sort((a, b) => a - b)).toEqual(behind);
  });

  it("shows who lasts to the following pick only: everyone is here now", () => {
    expect(view.odds).toMatchObject({
      status: "ready",
      showNext: false,
      nextLabel: "3.07",
      followingLabel: "4.06",
      fresh: true,
    });
    expect(view.odds.rows[0]).toMatchObject({ name: "Trey McBride", next: 1 });
  });

  it("knows the person's team and what it still needs", () => {
    expect(view.me).toMatchObject({ slot: 7, name: "Your Team" });
    expect(view.me?.roster.map((line) => `${line.pick} ${line.name}`)).toEqual([
      "1.07 Puka Nacua",
      "2.06 A.J. Brown",
    ]);
    expect(view.me?.needs).toEqual(["QB", "2 RB", "TE", "2 FLEX", "K", "DEF"]);
    expect(view.teams).toHaveLength(12);
    expect(view.teams[0]).toEqual({ slot: 1, name: "Hail Marys" });
    expect(view.league).toBe("Demo League");
  });

  it("lists every opponent by when they pick next, none of them on the clock", () => {
    expect(view.opponents.rows).toHaveLength(11);
    expect(view.opponents.rows[0]).toMatchObject({
      name: "Blitz Brigade",
      nextPick: "3.08",
      beforeMe: true,
      onTheClock: false,
      likely: [],
    });
    expect(view.opponents.rows.filter((row) => row.beforeMe)).toHaveLength(5);
    expect(view.opponents.rows.find((row) => row.name === "Screen Pass Society")?.autopick).toBe(
      0.86,
    );
  });
});

describe("buildView: waiting for a turn", () => {
  const view = buildView(demoState({ picksMade: 26 }), 7, NOW);

  it("counts the picks until it", () => {
    expect(view.clock).toMatchObject({
      mode: "waiting",
      headline: "You're up in 4 picks",
      sub: "Yours is 3.07 · Sunday Scaries is picking",
    });
    expect(buildView(demoState({ picksMade: 29 }), 7, NOW).clock?.headline).toBe("You're up next");
  });

  it("plans for the pick with the chance each option gets there", () => {
    expect(view.advice.title).toBe("Plan for 3.07");
    expect(view.advice.oddsLabel).toBe("There at 3.07");
    expect(view.advice.best?.reasons[0]).toMatch(/^\d+% to be there at your pick \(3\.07\)\.$/);
    expect(view.advice.best?.reasons[1]).toMatch(/to be your best option when it comes\.$/);
    expect(view.odds.showNext).toBe(true);
  });

  it("counts each team's roster by position, QB RB WR TE always", () => {
    expect(view.opponents.rows[0]?.counts).toEqual([
      { position: "QB", count: 0 },
      { position: "RB", count: 0 },
      { position: "WR", count: 2 },
      { position: "TE", count: 0 },
    ]);
  });

  it("counts from the server's figures, adds K and DEF once held, and none before a pick", () => {
    const state = demoState({ picksMade: 26 });
    const live = structuredClone(state.live!) as any;
    const [one, two] = view.opponents.rows;
    const team = (id: string) => live.snapshot.teams.find((t: any) => t.managerId === id);
    // A player who could fill two positions is one pick, under the server's one position.
    team(one!.managerId).positionCounts = { DEF: 1, RB: 3, K: 1 };
    team(two!.managerId).positionCounts = {};
    const rows = buildView({ ...state, live }, 7, NOW).opponents.rows;
    expect(rows[0]?.counts.map((c) => `${c.position} ${c.count}`)).toEqual([
      "QB 0",
      "RB 3",
      "WR 0",
      "TE 0",
      "K 1",
      "DEF 1",
    ]);
    expect(rows[0]?.roster).toBe("RB 3 · K 1 · DEF 1");
    expect(rows[1]).toMatchObject({ counts: [], roster: "No picks yet" });
  });

  it("counts an auction's rosters too", () => {
    const rows = buildView(auctionState(), 7, NOW).opponents.rows;
    expect(rows.every((row) => row.counts.length === 0 || row.counts.length >= 4)).toBe(true);
    expect(rows[0]?.budget).toMatch(/^\$\d+ left/);
  });

  it("shows the likeliest picks of the team on the clock", () => {
    const first = view.opponents.rows[0];
    expect(first).toMatchObject({
      name: "Sunday Scaries",
      onTheClock: true,
      nextPick: "3.03",
      roster: "WR 2",
    });
    // Shown once, in the list of picks before the person's turn.
    expect(first?.likely).toEqual([]);
    expect(view.opponents.upcoming[0]?.likely.map((likely) => likely.name)).toEqual([
      "Garrett Wilson",
      "Jaxon Smith-Njigba",
      "Kenneth Walker III",
    ]);
    // Without that list (another team's view, an older server) the card has them.
    const older = demoState({ picksMade: 26 });
    const report = structuredClone(older.report) as any;
    delete report.upcomingPicks;
    const card = buildView({ ...older, report }, 7, NOW).opponents.rows[0];
    expect(card?.likely.map((likely) => [likely.name, likely.chance])).toEqual([
      ["Garrett Wilson", 0.31],
      ["Jaxon Smith-Njigba", 0.22],
      ["Kenneth Walker III", 0.14],
    ]);
    expect(view.opponents.rows.filter((row) => row.beforeMe)).toHaveLength(4);
  });
});

describe("buildView: what can be missing or wrong", () => {
  it("asks for a team when none is chosen, and says when the chosen one is not there", () => {
    const none = buildView(demoState(), null, NOW);
    expect(none.me).toBeNull();
    expect(none.advice.status).toBe("noTeam");
    expect(none.odds.status).toBe("noTeam");
    expect(none.clock).toMatchObject({ mode: "waiting", headline: "Your Team is picking" });
    const wrong = buildView(demoState(), 40, NOW);
    expect(wrong.slotProblem).toBe("There is no team 40 in this draft.");
    expect(wrong.me).toBeNull();
  });

  it("marks advice and predictions for an earlier board as not fresh", () => {
    const [live] = demoMessages(demo({ picksMade: 30 }));
    const newer = structuredClone(live);
    (newer.snapshot as { version: number }).version += 1;
    const state = reduce(demoState({ picksMade: 30 }), { kind: "message", message: newer });
    const view = buildView(state, 7, NOW);
    expect(view.advice.fresh).toBe(false);
    expect(view.odds.fresh).toBe(false);
    expect(view.opponents.rows[0]?.likely).toEqual([]);
  });

  it("does not show another team's advice or predictions", () => {
    const view = buildView(demoState({ slot: 7 }), 3, NOW);
    expect(view.advice).toMatchObject({ status: "pending", best: null });
    expect(view.odds.status).toBe("pending");
  });

  it("passes on the server's reasons for having none", () => {
    let state = demoState();
    state = reduce(state, {
      kind: "message",
      message: { type: "unavailable", detail: "this draft is an auction" },
    });
    state = reduce(state, {
      kind: "message",
      message: { type: "adviceUnavailable", detail: "advice is not set up on this server" },
    });
    const view = buildView(state, 7, NOW);
    expect(view.odds).toMatchObject({ status: "none", reason: "this draft is an auction" });
    expect(view.advice).toMatchObject({
      status: "none",
      reason: "advice is not set up on this server",
    });
    expect(view.opponents.note).toBe("Likely picks appear once the predictions are in.");
  });

  it("explains advice without odds, and names the research behind it", () => {
    const state = demoState();
    const advice = structuredClone(state.advice!) as any;
    advice.noOddsBecause = "the server has no models";
    advice.research = {
      used: true,
      findings: 412,
      players: 148,
      newest: "2027-08-20",
      leftOutAsOld: 0,
      leftOutAsMisdated: 0,
      leftOutAsStale: 3,
      reason: null,
    };
    advice.advice.rosterWithoutProjection = ["Some Rookie"];
    for (const option of advice.advice.advice.options) option.stays = null;
    const view = buildView({ ...state, advice }, 7, NOW);
    expect(view.advice.oddsLabel).toBeNull();
    expect(view.advice.others[0]?.chance).toBeNull();
    expect(view.advice.notes).toEqual([
      "Ranked by today's value only: the server has no models.",
      "Adjusted by research on 148 players, newest from 2027-08-20.",
      "No projection for 1 of your players; each counts as a free pickup.",
    ]);
    expect(view.advice.best?.role).toBe("Starts at TE");
    expect(view.advice.best?.reasons.join(" ")).not.toContain("Fills your");
    // A mock draft for a season nobody has projected yet says whose numbers it shows.
    const early = structuredClone(advice);
    early.projections = { ...early.projections, season: "2026", standsInFor: "2027" };
    expect(buildView({ ...state, advice: early }, 7, NOW).advice.notes[1]).toBe(
      "Using 2026 projections: 2027 projections are not out yet.",
    );
    // The season could not be read at all, and old numbers say how old.
    early.projections = { ...early.projections, unread: true, daysOld: 1 };
    expect(buildView({ ...state, advice: early }, 7, NOW).advice.notes.slice(1, 3)).toEqual([
      "We couldn't read the 2027 projections. Using 2026's for now.",
      "These projections were read 1 day ago.",
    ]);
    // A server that mixes in expert ranks names both sources, or says why it could not.
    const mixed = structuredClone(advice);
    const expertRanks = { used: true, weight: 0.25, scraped: "2027-08-20", reason: null };
    mixed.projections = { ...mixed.projections, expertRanks };
    expect(buildView({ ...state, advice: mixed }, 7, NOW).advice.notes).toContain(
      "Projections: Sleeper 75%, FantasyPros expert ranks of 2027-08-20 25%.",
    );
    mixed.projections.expertRanks = {
      ...expertRanks,
      used: false,
      reason: "the newest are more than 14 days old",
    };
    expect(buildView({ ...state, advice: mixed }, 7, NOW).advice.notes).toContain(
      "FantasyPros expert ranks not used (the newest are more than 14 days old): Sleeper's projections alone.",
    );
    early.projections = { ...early.projections, unread: false, daysOld: 3 };
    expect(buildView({ ...state, advice: early }, 7, NOW).advice.notes).toContain(
      "These projections were read 3 days ago.",
    );
    advice.research = { ...advice.research, used: false, reason: "it did not pass its check" };
    advice.advice.rosterWithoutProjection = [];
    advice.noOddsBecause = null;
    advice.advice.advice.lookedAhead = false;
    advice.advice.advice.whyNotAhead = "this is the team's last pick";
    expect(buildView({ ...state, advice }, 7, NOW).advice.notes).toEqual([
      "Your following pick isn't counted: this is the team's last pick.",
      "We aren't using research here: it did not pass its check.",
    ]);
    advice.research.reason = null;
    expect(buildView({ ...state, advice }, 7, NOW).advice.notes[1]).toBe(
      "We aren't using research here. These come from projections alone.",
    );
  });

  it("labels a bench option by the open slot he could fill", () => {
    const state = demoState({ picksMade: 30 });
    const advice = structuredClone(state.advice!) as any;
    const [first, second] = advice.advice.advice.options;
    Object.assign(first, { role: "bench", slot: null, depth: 1, position: "RB" });
    Object.assign(second, { role: "bench", slot: null, depth: 1, position: "TE" });
    advice.advice.advice.openSlots = ["RB"];
    let view = buildView({ ...state, advice }, 7, NOW).advice;
    expect(view.best?.role).toBe("Could start at RB");
    expect(view.best?.reasons).toContain(
      "Could fill your open RB slot, but a better RB is expected later, so he is counted as a backup.",
    );
    expect(view.others[0]?.role).toBe("1st backup TE");
    // Only a flex open: a tight end can fill it too.
    advice.advice.advice.openSlots = ["FLEX"];
    view = buildView({ ...state, advice }, 7, NOW).advice;
    expect(view.best?.role).toBe("Could start at FLEX");
    expect(view.others[0]?.role).toBe("Could start at FLEX");
    // Nothing open: the plain backup words.
    advice.advice.advice.openSlots = [];
    view = buildView({ ...state, advice }, 7, NOW).advice;
    expect(view.best?.role).toBe("1st backup RB");
  });

  it("has words for a team with no options or no picks left", () => {
    const state = demoState();
    const advice = structuredClone(state.advice!) as any;
    advice.advice.advice.options = [];
    expect(buildView({ ...state, advice }, 7, NOW).advice).toMatchObject({
      status: "none",
      reason: "No players left to choose from.",
    });
    advice.advice.pickNo = null;
    expect(buildView({ ...state, advice }, 7, NOW).advice.reason).toBe("You have no picks left.");
  });

  it("warns while more than one drafted ESPN player in ten is unmatched", () => {
    const warning =
      "We couldn't match some drafted players. Check that a suggestion is still available.";
    const board = (unmatched: number, platform = "espn") =>
      withLive(demoState(), (live) => {
        (live.snapshot.context as { platform: string }).platform = platform;
        live.snapshot.picks.forEach((pick: any, index: number) => {
          pick.player.playerKey = index < unmatched ? `espn:${index}` : `sleeper:${index}`;
        });
      });
    const picks = demoState().live!.snapshot.picks.length;
    const tenth = Math.floor(picks / 10);
    expect(buildView(board(tenth), 7, NOW).notices).not.toContain(warning);
    expect(buildView(board(tenth + 1), 7, NOW).notices).toContain(warning);
    // Matched again (or a Sleeper draft): it goes away.
    expect(buildView(board(0), 7, NOW).notices).not.toContain(warning);
    expect(buildView(board(picks, "sleeper"), 7, NOW).notices).not.toContain(warning);
  });

  it("never calls a board that is behind 'Live'", () => {
    expect(buildView(demoState(), 7, NOW).connection.label).toBe("Live");
    const stale = withLive(demoState(), (live) => (live.snapshot.stale = true));
    const view = buildView(stale, 7, NOW);
    expect(view.connection.label).toBe("Behind");
    expect(view.connection.tone).toBe("busy");
    // The phone's own connection being down keeps its own label (#770).
    const down = withLive(demoState(), (live) => (live.snapshot.stale = true));
    const waiting = {
      ...down,
      connection: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "x", code: 1006 },
    } as DraftState;
    expect(buildView(waiting, 7, NOW).connection.label).not.toBe("Behind");
    const stopped = withLive(demoState(), (live) => (live.feed = "stopped"));
    expect(buildView(stopped, 7, NOW).connection.label).toBe("Behind");
  });

  it("keeps the clock when the channel stopped because the draft finished", () => {
    const live = demoState();
    const finished = {
      ...live,
      connection: { phase: "stopped", reason: "finished", detail: "" },
    } as DraftState;
    expect(buildView(finished, 7, NOW).clock).not.toBeNull();
    const lost = { ...live, connection: { phase: "stopped", reason: "notFound", detail: "" } };
    expect(buildView(lost as DraftState, 7, NOW).clock).toBeNull();
  });

  it("speaks of bids and sales, not picks, when an auction's board may be behind", () => {
    const stale = withLive(auctionState(), (live) => (live.snapshot.stale = true));
    expect(buildView(stale, 7, NOW).notices).toEqual([
      "Sleeper can't be reached right now. This board may be a few sales behind.",
    ]);
    const espn = withLive(stale, (live) => {
      (live.snapshot.context as { platform: string }).platform = "espn";
    });
    expect(buildView(espn, 7, NOW).notices[0]).toMatch(/ESPN's own board before you bid\.$/);
    const lost = {
      ...auctionState(),
      connection: { phase: "waiting", attempt: 2, retryInMs: 3000 },
      statusAt: NOW,
      troubleSince: NOW - 9000,
    } as DraftState;
    const { connection } = buildView(lost, 7, NOW);
    expect(connection.alert).toBe("Connection lost. Check the draft room before you bid.");
    expect(connection.detail).toMatch(/Check the draft room before you bid\.$/);
  });

  it("says when the board may be behind, or is the last one seen", () => {
    const stale = withLive(demoState(), (live) => (live.snapshot.stale = true));
    expect(buildView(stale, 7, NOW).notices).toEqual([
      "Sleeper can't be reached right now. This board may be a few picks behind.",
    ]);
    const espn = withLive(demoState(), (live) => {
      live.snapshot.stale = true;
      (live.snapshot.context as { platform: string }).platform = "espn";
    });
    expect(buildView(espn, 7, NOW).notices).toEqual([
      "Handcuff isn't hearing everything from ESPN's draft room, so this board may be behind. Check ESPN's own board before you pick.",
    ]);
    const stopped = withLive(demoState(), (live) => {
      live.feed = "stopped";
      live.feedError = "Sleeper is unavailable";
    });
    expect(buildView(stopped, 7, NOW).notices[0]).toBe(
      "We lost track of this draft: Sleeper is unavailable. This is the last board we saw.",
    );
  });

  it("counts no seconds down for an ESPN board it has stopped hearing", () => {
    const heard = demoState();
    const last = heard.live!.snapshot.picks.at(-1)!;
    const now = Date.parse(last.pickedAt ?? last.observedAt) + 5000;
    expect(buildView(heard, 7, now).clock?.secondsLeft).not.toBeNull();
    const sleeper = withLive(demoState(), (live) => (live.snapshot.stale = true));
    expect(buildView(sleeper, 7, now).clock?.secondsLeft).not.toBeNull();
    const espn = withLive(demoState(), (live) => {
      live.snapshot.stale = true;
      (live.snapshot.context as { platform: string }).platform = "espn";
    });
    const clock = buildView(espn, 7, now).clock;
    expect(clock?.headline).toBe(buildView(heard, 7, now).clock?.headline);
    expect(clock?.secondsLeft).toBeNull();
  });

  it("has a clock for every state of a draft", () => {
    const base = demoState();
    const clock = (change: (live: any) => void, slot: number | null = 7) =>
      buildView(withLive(base, change), slot, NOW).clock;
    expect(clock((live) => (live.snapshot.status = "complete"))).toMatchObject({
      mode: "complete",
      headline: "Draft complete",
    });
    expect(clock((live) => (live.snapshot.status = "paused"))).toMatchObject({
      mode: "paused",
      secondsLeft: null,
    });
    expect(clock((live) => (live.snapshot.status = "pre_draft"))).toMatchObject({
      mode: "preDraft",
      sub: "Your first pick is 3.07",
    });
    expect(clock((live) => (live.snapshot.status = "pre_draft"), null)).toMatchObject({
      mode: "preDraft",
      sub: "",
    });
    expect(clock((live) => (live.snapshot.onTheClock = null))).toMatchObject({
      mode: "noOrder",
      headline: "Draft in progress",
      sub: "30 picks made",
    });
    const auction = buildView(
      withLive(base, (live) => (live.snapshot.context.settings.draftType = "auction")),
      7,
      NOW,
    );
    expect(auction.clock).toMatchObject({ mode: "noOrder", headline: "Sale 31" });
    // No notice for an auction's missing odds: it has no "who lasts" tab to explain.
    expect(auction.notices).toEqual([]);
    expect(
      clock((live) => {
        live.snapshot.onTheClock.managerId = "m8";
        for (const turn of live.snapshot.turns)
          if (turn.managerId === "m7") Object.assign(turn, { nextPickNo: null, picksBefore: null });
      }),
    ).toMatchObject({ mode: "noPicksLeft", headline: "You have no picks left" });
  });

  it("after the draft there is nothing to wait for", () => {
    const state = withLive(
      { ...demoState(), advice: null, report: null },
      (live) => (live.snapshot.status = "complete"),
    );
    const view = buildView(state, 7, NOW);
    expect(view.advice).toMatchObject({ status: "none", reason: "The draft is over." });
    expect(view.odds).toMatchObject({ status: "none", reason: "The draft is over." });
  });

  it("drops the last pick's suggestions once the draft is over", () => {
    const state = withLive(demoState(), (live) => {
      live.snapshot.status = "complete";
      live.snapshot.version = Number(live.snapshot.version) + 1;
    });
    const view = buildView(state, 7, NOW);
    expect(view.advice).toMatchObject({ status: "none", reason: "The draft is over.", best: null });
    expect(view.advice.fresh).toBe(true);
    expect(view.odds).toMatchObject({ status: "none", rows: [] });
  });

  it("carries the history notes and unknown players into the odds notes", () => {
    const state = demoState();
    const report = {
      ...state.report!,
      unknownPlayersDrafted: 2,
      history: {
        managersTotal: 12,
        managersMatched: 0,
        draftsUsed: 0,
        otherLeagueDrafts: 0,
        seasons: [],
        notes: ["past drafts are still being read"],
        managers: [],
      },
    };
    expect(buildView({ ...state, report }, 7, NOW).odds.notes).toEqual([
      "past drafts are still being read",
      "2 drafted players aren't on our list.",
    ]);
    const one = { ...state, report: { ...report, unknownPlayersDrafted: 1 } };
    expect(buildView(one, 7, NOW).odds.notes).toContain("1 drafted player isn't on our list.");
  });

  it("says when the account's autopick marks are waiting for a place", () => {
    const state = demoState();
    const waiting = { ...state.report!, marksWaiting: true };
    expect(buildView({ ...state, report: waiting }, 7, NOW).odds.notes).toEqual([
      "Your autopick marks are waiting: these odds don't have them yet.",
    ]);
    expect(
      buildView({ ...state, report: { ...waiting, marksWaiting: false } }, 7, NOW).odds.notes,
    ).toEqual([]);
  });
});

describe("leaguemates' habits", () => {
  function withHabits(habits: Record<string, string[]>) {
    const state = demoState();
    const report = {
      ...state.report!,
      history: {
        managersTotal: 12,
        managersMatched: 2,
        draftsUsed: 1,
        otherLeagueDrafts: 0,
        seasons: ["2026"],
        notes: [],
        managers: Object.entries(habits).map(([managerId, list]) => ({
          managerId,
          matched: true,
          draftsUsed: 1,
          picksUsed: 15,
          weight: 0.3,
          styleProbabilities: [],
          habits: list,
        })),
      },
    };
    return buildView({ ...state, report }, 7, NOW).opponents.rows;
  }

  it("shows each opponent's habits, at most three, and none without history", () => {
    const state = demoState();
    const [first, second] = buildView(state, 7, NOW).opponents.rows;
    const rows = withHabits({
      [first!.managerId]: ["Takes a QB early: 2 of 2 past drafts"],
      [second!.managerId]: ["a", "b", "c", "d"],
    });
    expect(rows[0]?.habits).toEqual(["Takes a QB early: 2 of 2 past drafts"]);
    expect(rows[1]?.habits).toEqual(["a", "b", "c"]);
    expect(rows[2]?.habits).toEqual([]);
    const none = { ...state, report: { ...state.report!, history: null } };
    expect(buildView(none, 7, NOW).opponents.rows.every((r) => r.habits.length === 0)).toBe(true);
  });
});

describe("estimateSecondsLeft", () => {
  const snapshot = demoSnapshot(demo());
  const start = Date.parse(AT);

  it("counts down from when the last pick was seen", () => {
    expect(estimateSecondsLeft(snapshot, start)).toBe(90);
    expect(estimateSecondsLeft(snapshot, start + 89_500)).toBe(0);
  });

  it("says nothing instead of something false", () => {
    expect(estimateSecondsLeft(snapshot, start + 91_000)).toBeNull(); // past zero
    expect(estimateSecondsLeft(snapshot, start - 60_000)).toBeNull(); // a clock is wrong
    expect(estimateSecondsLeft({ ...snapshot, status: "paused" }, start)).toBeNull();
    const noTimer = {
      ...snapshot,
      context: {
        ...snapshot.context,
        settings: { ...snapshot.context.settings, pickTimerSeconds: null },
      },
    };
    expect(estimateSecondsLeft(noTimer, start)).toBeNull();
    expect(estimateSecondsLeft({ ...snapshot, picks: [] }, start)).toBeNull(); // no start time either
    const badDate = {
      ...snapshot,
      picks: [{ ...snapshot.picks[0]!, observedAt: "yesterday", pickedAt: null }],
    };
    expect(estimateSecondsLeft(badDate, start)).toBeNull();
  });

  it("times the clock from the last pick made, not from a keeper's", () => {
    const made = snapshot.picks.at(-1)!;
    const kept = { ...made, isKeeper: true, observedAt: "2027-08-28T17:00:00Z", pickedAt: null };
    const later = { ...kept, pickNo: made.pickNo + 100 };
    // A keeper just before the pick on the clock, and one rounds ahead.
    const before = { ...kept, pickNo: made.pickNo + 1 };
    const keepers = {
      ...snapshot,
      picks: [...snapshot.picks, before, later],
      onTheClock: { ...snapshot.onTheClock!, pickNo: made.pickNo + 2 },
    };
    expect(estimateSecondsLeft(keepers, start + 30_000)).toBe(60);
  });

  it("uses the draft's start time before the first pick", () => {
    const fresh = { ...snapshot, picks: [], context: { ...snapshot.context, startTime: AT } };
    expect(estimateSecondsLeft(fresh, start + 30_000)).toBe(60);
  });
});

describe("reasonsFor", () => {
  const option: Option = {
    playerId: "p1",
    name: "A Player",
    position: "RB",
    nflTeam: null,
    findings: [],
    points: 200,
    value: 20,
    teamValue: 20,
    role: "bench",
    slot: null,
    depth: 2,
    replaces: null,
    pHere: 1,
    stays: 0.5,
    nextBest: 12.4,
    score: 30,
    behindBest: 0,
    pTop: null,
  };

  it("says a planned order is in season points of the finished team", () => {
    const why = (behindBest: number | null) =>
      reasonsFor(
        { ...option, stays: null },
        { ...option, name: "Next Guy", behindBest },
        true,
        null,
        null,
        [],
        true,
      ).at(-1);
    // No badge is passed here, so a lead inside the line is said as level, with no number.
    expect(why(3)).toBe("About level with Next Guy once we play out the rest of the draft.");
    expect(why(3.5)).toBe(
      "About 4 points a season better than Next Guy once we play out the rest of the draft.",
    );
    expect(why(0)).toBe("Comes out best when we play out the rest of the draft.");
    expect(why(null)).toBe("Comes out best when we play out the rest of the draft.");
  });

  it("words the chance to last by how likely it is", () => {
    expect(reasonsFor({ ...option, stays: 0.8 }, undefined, true, "5.02", null)[0]).toBe(
      "80% likely to last to 5.02, but still the best value.",
    );
    // A best pick sure to last (a defense at 97%, say) is not a bug: nothing is in a
    // hurry, so the panel says the order barely matters.
    expect(reasonsFor({ ...option, stays: 0.97 }, undefined, true, "5.02", null)[0]).toBe(
      "97% likely to last to 5.02. The order barely matters.",
    );
    expect(reasonsFor({ ...option, stays: 0.896 }, undefined, true, null, null)[0]).toBe(
      "90% likely to last to your next pick. The order barely matters.",
    );
    expect(reasonsFor(option, undefined, true, null, null)[0]).toBe(
      "50% likely to last to your next pick: about a coin flip.",
    );
    // The words go by the percent shown: a coin flip from 45 to 55, only the chance beside.
    const said = (stays: number) =>
      reasonsFor({ ...option, stays }, undefined, true, null, null)[0];
    expect(said(0.351)).toBe("Only 35% likely to last to your next pick.");
    expect(said(0.44)).toBe("44% likely to last to your next pick.");
    expect(said(0.45)).toBe("45% likely to last to your next pick: about a coin flip.");
    expect(said(0.55)).toBe("55% likely to last to your next pick: about a coin flip.");
    expect(said(0.56)).toBe("56% likely to last to your next pick.");
    expect(said(0.649)).toMatch(/but still the best value/);
  });

  it("says a bench pick could start when the advice holds his slot open for later", () => {
    // Live mock 12-14: a second running back with the RB slot still empty read
    // "1st backup RB"; the advice only expects a better one later.
    expect(reasonsFor(option, undefined, true, null, null, ["RB"])[1]).toBe(
      "Could fill your open RB slot, but a better RB is expected later, so he is counted as a backup.",
    );
    expect(reasonsFor(option, undefined, true, null, null, ["FLEX"])[1]).toBe(
      "Could fill your open FLEX slot, but a better player for that slot is expected later, so he is counted as a backup.",
    );
    // A slot he can't fill changes nothing.
    expect(reasonsFor(option, undefined, true, null, null, ["QB", "REC_FLEX"])[1]).toBe(
      "Bench depth: your 2nd backup RB.",
    );
  });

  it("says 1 point, not 1 points", () => {
    const runnerUp = { ...option, name: "Next Guy", behindBest: 1 };
    expect(reasonsFor({ ...option, stays: null }, runnerUp, true, null, null)).toContain(
      "1 point ahead of Next Guy.",
    );
    const junior = { ...runnerUp, name: "Omar Cooper Jr." };
    expect(reasonsFor({ ...option, stays: null }, junior, true, null, null)).toContain(
      "1 point ahead of Omar Cooper Jr.",
    );
  });

  it("explains bench picks, lineup changes and what the following pick is worth", () => {
    expect(reasonsFor(option, undefined, true, null, null).slice(1)).toEqual([
      "Bench depth: your 2nd backup RB.",
      "Your following pick should still add about 12.",
    ]);
    expect(
      reasonsFor(
        { ...option, depth: null, position: null, stays: null, nextBest: null },
        undefined,
        true,
        null,
        null,
      ),
    ).toEqual(["Bench depth at player."]);
    const starter: Option = { ...option, role: "starter", slot: "FLEX", replaces: "Old Starter" };
    expect(reasonsFor(starter, undefined, false, null, null)).toEqual([
      "100% to be there at your pick.",
      "Starts in your FLEX slot, moving Old Starter to the bench.",
    ]);
    expect(
      reasonsFor({ ...starter, slot: null, replaces: null }, undefined, false, null, "2.01")[1],
    ).toBe("Fills your lineup.");
  });

  it("says a player fills a slot only when the team list shows it open", () => {
    const starter: Option = { ...option, role: "starter", slot: "WR", replaces: null };
    const said = (teamOpen: Record<string, number> | null, more: Partial<Option> = {}) =>
      reasonsFor({ ...starter, ...more }, undefined, false, null, null, [], false, { teamOpen })[1];
    expect(said({ WR: 1, FLEX: 2 })).toBe("Fills your WR slot.");
    expect(said({ FLEX: 2 })).toBe("Good enough to start at WR.");
    expect(said(null)).toBe("Fills your WR slot.");
    expect(said({}, { slot: null })).toBe("Fills your lineup.");
    expect(said({}, { replaces: "Old Starter" })).toBe(
      "Starts in your WR slot, moving Old Starter to the bench.",
    );
  });
});

describe("connectionView", () => {
  it("has a label for every state of the connection", () => {
    expect(connectionView({ phase: "idle" }, false)).toMatchObject({
      tone: "busy",
      label: "Not connected",
    });
    expect(connectionView({ phase: "connecting", attempt: 1 }, false).label).toBe("Connecting");
    expect(connectionView({ phase: "connecting", attempt: 3 }, true).label).toBe("Reconnecting");
    expect(connectionView({ phase: "open" }, true)).toMatchObject({
      tone: "live",
      label: "Live",
      detail: null,
    });
    expect(
      connectionView({ phase: "waiting", attempt: 2, retryInMs: 4200, why: "" }, true),
    ).toMatchObject({
      tone: "problem",
      detail: "Lost the connection. Trying again in 4 s; the board below may be behind.",
      canRetry: true,
    });
    expect(
      connectionView({ phase: "waiting", attempt: 2, retryInMs: 200, why: "" }, false).detail,
    ).toBe("We can't connect. Check your internet. Trying again in 1 s.");
  });

  it("says it is updating, not a connection error, when the server closes to restart", () => {
    for (const code of [1001, 1012]) {
      const status: ChannelStatus = {
        phase: "waiting",
        attempt: 1,
        retryInMs: 3000,
        why: "",
        code,
      };
      expect(connectionView(status, false)).toMatchObject({
        tone: "busy",
        label: "Updating",
        detail: "Updating, back in a few seconds.",
      });
      const withBoard = connectionView(status, true);
      expect(withBoard.label).toBe("Updating");
      expect(withBoard.detail).toContain("Updating, back in a few seconds.");
    }
    // A server that stays gone is a problem again after a while.
    const long = connectionView(
      { phase: "waiting", attempt: 9, retryInMs: 3000, why: "", code: 1012 },
      false,
      { now: 200_000, troubleSince: 0, statusAt: null },
    );
    expect(long.label).toBe("Reconnecting");
    // Without a board too, and 4000 (not an update close) never says Updating.
    for (const code of [1001, 1012]) {
      const noBoard = connectionView(
        { phase: "waiting", attempt: 9, retryInMs: 3000, why: "", code },
        false,
        { now: 200_000, troubleSince: 0, statusAt: null },
      );
      expect(noBoard.label).toBe("Reconnecting");
      expect(noBoard.detail).toContain("We're restarting.");
      expect(noBoard.detail).not.toContain("Updating");
    }
    const other = connectionView(
      { phase: "waiting", attempt: 1, retryInMs: 3000, why: "", code: 4000 },
      false,
    );
    expect(other.label).toBe("Reconnecting");
    expect(other.detail).toContain("We're restarting.");
  });

  it.each([
    [4429, "Too many tries"],
    [4503, "Sleeper isn't answering"],
    [4408, "slow"],
    [1006, "We can't connect"],
    [undefined, "We can't connect"],
    [4999, "(4999)"],
    [4000, "restarting"],
  ])("says why a try failed: close code %s", (code, words) => {
    const status: ChannelStatus = {
      phase: "waiting",
      attempt: 1,
      retryInMs: 3000,
      why: "",
      ...(code === undefined ? {} : { code }),
    };
    expect(connectionView(status, false).detail).toContain(words);
  });

  it.each([
    ["finished", "ended", "Draft over", false, false],
    ["unauthorized", "problem", "Not signed in", true, true],
    ["notFound", "problem", "Not found", true, false],
    ["refused", "problem", "Update needed", true, false],
    ["gaveUp", "problem", "Offline", true, true],
    ["unconfigured", "problem", "Not set up", false, true],
    ["reload", "problem", "Reload needed", false, false],
    ["stopped", "busy", "Not connected", false, false],
  ] as const)("when it stopped because %s", (reason, tone, label, canRetry, needsSettings) => {
    const view = connectionView({ phase: "stopped", reason, detail: "" }, false);
    expect(view).toMatchObject({ tone, label, canRetry, needsSettings });
    // The server's own words are never shown in place of ours: they are not ours to vouch for.
    expect(
      connectionView({ phase: "stopped", reason, detail: "<b>server text</b>" }, false).detail ??
        "",
    ).not.toMatch(reason === "unconfigured" ? /never/ : /server text/);
  });

  it("says what to do about a lost draft on either platform", () => {
    const view = connectionView({ phase: "stopped", reason: "notFound", detail: "" }, true);
    expect(view.detail).toContain("sleeper.com/draft/nfl/");
    expect(view.detail).toContain("ESPN: open Settings and tap the draft again");
  });

  it("counts down to the next try, never below 0, and says 'now' at 0 and while connecting", () => {
    const waiting: ChannelStatus = { phase: "waiting", attempt: 2, retryInMs: 3000, why: "" };
    const at = (secondsLater: number, lost = 9): string | null =>
      connectionView(waiting, true, {
        now: 100_000 + secondsLater * 1000,
        statusAt: 100_000,
        troubleSince: 100_000 - lost * 1000 + secondsLater * 0,
      }).detail;
    expect(at(0)).toBe(
      "Connection lost 9 s ago. Trying again in 3 s. Check the draft room before you pick.",
    );
    expect(at(1)).toContain("Trying again in 2 s.");
    expect(at(2.5)).toContain("Trying again in 1 s.");
    expect(at(3)).toContain("Trying again now.");
    expect(at(40)).toContain("Trying again now."); // never negative
    expect(at(0, 75)).toContain("Connection lost 1 min ago.");
    const connecting = connectionView({ phase: "connecting", attempt: 2 }, true, {
      now: 5_000,
      statusAt: 4_000,
      troubleSince: 1_000,
    });
    expect(connecting).toMatchObject({ tone: "busy", canRetry: true, lostFor: 4 });
    expect(connecting.detail).toBe(
      "Connection lost 4 s ago. Trying again now. Check the draft room before you pick.",
    );
    // The first connect, and a screen with no board, say nothing new.
    expect(
      connectionView({ phase: "connecting", attempt: 1 }, true, {
        now: 1,
        statusAt: 0,
        troubleSince: null,
      }).detail,
    ).toBeNull();
    expect(
      connectionView(waiting, false, { now: 0, statusAt: 0, troubleSince: 0 }).detail,
    ).toContain("We can't connect");
    expect(
      connectionView(waiting, false, { now: 3_000, statusAt: 0, troubleSince: 0 }).detail,
    ).toMatch(/Trying again now\.$/);
  });

  it("falls back to the plain words when no clock came with the status", () => {
    const waiting: ChannelStatus = { phase: "waiting", attempt: 2, retryInMs: 3000, why: "" };
    const view = connectionView(waiting, true, { now: 9, statusAt: null, troubleSince: null });
    expect(view.detail).toBe(
      "Lost the connection. Trying again in 3 s; the board below may be behind.",
    );
    expect(view).not.toHaveProperty("lostFor");
  });

  it("says why the extension is not set up", () => {
    expect(
      connectionView({ phase: "stopped", reason: "unconfigured", detail: "" }, false).detail,
    ).toBe("Nothing is set up yet. Open the settings to connect.");
  });
});

describe("buildView: the research, teams and picks the server adds", () => {
  it("shows the findings behind the best pick and each option, in words", () => {
    const view = buildView(demoState({ picksMade: 30 }), 7, NOW);
    expect(view.advice.best?.findings).toEqual([
      {
        criterion: "Role and usage",
        effect: "+4% points",
        summary: "Demo finding: research would say here how his role is expected to change.",
        confidence: "fairly sure",
        links: [{ href: "https://example.com/demo-source", host: "example.com" }],
      },
      {
        criterion: "Injury risk",
        effect: "about 15.5 of 17 games",
        summary: "Demo finding: research would say here what injuries could cost him.",
        confidence: "fairly sure",
        links: [],
      },
    ]);
    expect(view.advice.others[0]?.findings).toHaveLength(2);
    expect(view.advice.others[1]?.findings).toEqual([]);
  });

  it("words each finding's effect and confidence, and drops links that are not web addresses", () => {
    const option = {
      findings: [
        {
          criterion: "scheme_team",
          summary: "  <b>Bold</b> claim  ",
          confidence: 0.9,
          pointsChange: -0.061,
          games: null,
          links: ["javascript:alert(1)", "https://a.example/x", "data:,x"],
        },
        {
          criterion: "upside_contingency",
          summary: "s",
          confidence: 0.2,
          pointsChange: 0.001,
          games: 17,
          links: [],
        },
        {
          criterion: "age_arc",
          summary: "s",
          confidence: 0.5,
          pointsChange: 0.1,
          games: 12,
          links: [],
        },
        {
          criterion: "off_field",
          summary: "a fourth",
          confidence: 1,
          pointsChange: 0,
          games: null,
          links: [],
        },
      ],
    } as unknown as Option;
    const views = findingViews(option);
    expect(views.map((one) => [one.criterion, one.effect, one.confidence])).toEqual([
      ["Team and scheme", "-6% points", "well supported"],
      ["Upside", null, "thin evidence"],
      ["Age", "+10% points, about 12 of 17 games", "fairly sure"],
    ]);
    // Text stays text: the panel renders it as such.
    expect(views[0]?.summary).toBe("<b>Bold</b> claim");
    expect(views[0]?.links).toEqual([{ href: "https://a.example/x", host: "a.example" }]);
    expect(findingViews({} as Option)).toEqual([]); // a server from before findings
  });

  it("takes the NFL team from the advice and the predictions", () => {
    const view = buildView(demoState({ picksMade: 30 }), 7, NOW);
    expect(view.advice.best?.nflTeam).toBe("ARI");
    expect(view.odds.rows[0]).toMatchObject({ name: "Trey McBride", nflTeam: "ARI" });
  });

  it("lists every pick before the person's turn with who it will likely take", () => {
    const view = buildView(demoState({ picksMade: 26 }), 7, NOW);
    const upcoming = view.opponents.upcoming;
    expect(upcoming.map((pick) => [pick.pick, pick.team, pick.onTheClock])).toEqual([
      ["3.03", "Sunday Scaries", true],
      ["3.04", "Fourth and Long", false],
      ["3.05", "Red Zone Regulars", false],
      ["3.06", "The Audibles", false],
    ]);
    expect(upcoming[0]?.likely.map((one) => [one.name, one.nflTeam, one.chance])).toEqual([
      ["Garrett Wilson", "NYJ", 0.34],
      ["Jaxon Smith-Njigba", "SEA", 0.21],
      ["Kenneth Walker III", "SEA", 0.12],
    ]);
  });

  it("on the person's turn, lists the picks before the turn after it", () => {
    const view = buildView(demoState({ picksMade: 30 }), 7, NOW);
    const picks = view.opponents.upcoming.map((pick) => pick.pickNo);
    expect(picks).toEqual([32, 33, 34, 35, 36, 37, 38, 39, 40, 41]);
    expect(view.opponents.onMyTurn).toBe("once");
    // Every team that picks before pick 42 is among those shown first, and not the person.
    const before = view.opponents.rows.filter((row) => row.beforeMe);
    expect(new Set(view.opponents.upcoming.map((pick) => pick.managerId))).toEqual(
      new Set(before.map((row) => row.managerId)),
    );
    expect(before.map((row) => row.managerId)).not.toContain("m7");
  });

  it("after two turns in a row, lists the picks that follow both", () => {
    const view = buildView(demoState({ picksMade: 11, slot: 12 }), 12, NOW);
    expect(view.opponents.upcoming.map((pick) => pick.pickNo)).toEqual(
      Array.from({ length: 22 }, (_, i) => 14 + i),
    );
    expect(view.opponents.onMyTurn).toBe("twice");
    expect(view.opponents.rows.filter((row) => row.beforeMe)).toHaveLength(11);
  });

  it("says nothing of the person's turn while another team is up, or with no list", () => {
    expect(buildView(demoState({ picksMade: 26 }), 7, NOW).opponents.onMyTurn).toBeUndefined();
    const older = demoState({ picksMade: 30 });
    const report = structuredClone(older.report) as any;
    report.upcomingPicks = []; // a server from before it named these picks
    const view = buildView({ ...older, report }, 7, NOW);
    expect(view.opponents.upcoming).toEqual([]);
    expect(view.opponents.onMyTurn).toBeUndefined();
  });

  it("lists no picks from a stale report", () => {
    const [live] = demoMessages(demo({ picksMade: 27 }));
    const stale = reduce(demoState({ picksMade: 26 }), { kind: "message", message: live });
    expect(buildView(stale, 7, NOW).opponents.upcoming).toEqual([]);
    const older = demoState({ picksMade: 26 });
    const report = structuredClone(older.report) as any;
    delete report.upcomingPicks; // a server from before the list
    expect(buildView({ ...older, report }, 7, NOW).opponents.upcoming).toEqual([]);
  });

  it("times the clock from the platform's time for the last pick when it has one", () => {
    const snapshot = demoSnapshot({ picksMade: 5, slot: 7, lastPickAt: AT });
    const start = Date.parse(AT);
    const seenLater = {
      ...snapshot,
      picks: snapshot.picks.map((pick, i, all) =>
        i === all.length - 1 ? { ...pick, observedAt: "2027-08-28T18:00:30Z" } : pick,
      ),
    };
    // Made at 18:00:00, seen 30 s later when the server joined: 90 s timer, 10 s on.
    expect(estimateSecondsLeft(seenLater, start + 10_000)).toBe(80);
    const untimed = {
      ...seenLater,
      picks: seenLater.picks.map((pick) => ({ ...pick, pickedAt: null })),
    };
    expect(estimateSecondsLeft(untimed, start + 40_000)).toBe(80);
  });
});

describe("buildView: an auction", () => {
  it("shows the value sheet in place of a best pick", () => {
    const view = buildView(auctionState(), 7, NOW);
    expect(view.advice).toMatchObject({ status: "ready", title: "Worth to you", best: null });
    expect(view.advice.others).toEqual([]);
    const sheet = view.advice.auction!;
    expect(sheet).toMatchObject({ maxBid: 100 });
    expect(sheet.othersMaxBid).toBe(128);
    expect(sheet.rows.map((row) => [row.name, row.worth, row.price, row.bargain])).toEqual([
      ["Player a1", 60, 48, true],
      ["Player a2", 30, 35, false],
      ["Player a3", 5, 1, true],
    ]);
    expect(sheet.rows[0]!.nflTeam).toBe("KC");
    expect(sheet.nominate.map((row) => row.name)).toEqual(["Player a2"]);
    expect(sheet.putUp).toEqual([]); // there are players to drain the others with
    expect(view.advice.notes[0]).toMatch(/^Worth to you comes from the projections/);
    // No "ranked by today's value" note: an auction is not ranked for a pick.
    expect(view.advice.notes.join(" ")).not.toMatch(/today's value/);
  });

  it("turns a price range into text, and none into null", () => {
    const options = [
      { ...auctionOption("a1", 60, 48), priceLow: 31, priceHigh: 77 },
      auctionOption("a2", 30, 35),
      { ...auctionOption("a3", 5, 1), priceLow: 1, priceHigh: 1 },
    ];
    const sheet = buildView(auctionState({ options }), 7, NOW).advice.auction!;
    expect(sheet.rows.map((row) => row.priceRange)).toEqual(["$31–77", null, null]);
  });

  it("with nothing to drain, puts up the players worth most to the team", () => {
    const options = [
      auctionOption("a1", 60, 48),
      auctionOption("a2", 30, 35),
      auctionOption("a3", 5, 1),
      auctionOption("a4", 2, 1),
      auctionOption("a5", 0, 3),
    ];
    const sheet = buildView(auctionState({ nominate: [], options }), 7, NOW).advice.auction!;
    expect(sheet.nominate).toEqual([]);
    expect(sheet.putUp.map((row) => row.name)).toEqual(["Player a1", "Player a2", "Player a3"]);
    const few = [auctionOption("a3", 5, 1), auctionOption("a5", 0, 3)];
    const worthless = buildView(auctionState({ nominate: [], options: few }), 7, NOW);
    expect(worthless.advice.auction!.putUp.map((row) => row.name)).toEqual(["Player a3"]);
  });

  it("says when the room pays well over or under the usual prices", () => {
    expect(buildView(auctionState(), 7, NOW).advice.auction!.heat).toBeNull();
    expect(buildView(auctionState({ roomHeat: 1.08 }), 7, NOW).advice.auction!.heat).toBeNull();
    expect(buildView(auctionState({ roomHeat: 1.27 }), 7, NOW).advice.auction!.heat).toBe(
      "This draft pays about 25% over usual prices. The likely prices include that.",
    );
    expect(heatLine(0.8)).toBe(
      "This draft pays about 20% under usual prices. The likely prices include that.",
    );
    expect(heatLine(0.9)).toMatch(/about 10% under/);
    expect(heatLine(Number.NaN)).toBeNull();
  });

  it("says when the board lacks sale prices, when the roster is full and when nobody is left", () => {
    const missing = buildView(auctionState({ pricesMissing: 2 }), 7, NOW).advice;
    expect(missing.notes).toContain(
      "The board has no price for 2 sales: budgets look fuller than they are, so prices run high.",
    );
    const one = buildView(auctionState({ pricesMissing: 1, spotsLeft: 1 }), 7, NOW).advice;
    expect(one.notes[1]).toMatch(/no price for 1 sale:/);
    expect(buildView(auctionState({ spotsLeft: 0 }), 7, NOW).advice).toMatchObject({
      status: "none",
      reason: "Your roster is full.",
      auction: null,
    });
    expect(buildView(auctionState({ options: [] }), 7, NOW).advice).toMatchObject({
      status: "none",
      reason: "No players left to buy.",
    });
    const stale = buildView(auctionState({ options: [auctionOption("a9", 1, 1)] }), 7, NOW);
    expect(stale.advice.fresh).toBe(true);
  });

  it("shows each other team's budget instead of its next pick", () => {
    const state = auctionState();
    const live = structuredClone(state.live!) as any;
    Object.assign(
      live.snapshot.teams.find((t: any) => t.managerId === "m3"),
      {
        rosterSpotsLeft: 0,
      },
    );
    const view = buildView({ ...state, live }, 7, NOW);
    const rows = new Map(view.opponents.rows.map((row) => [row.managerId, row]));
    expect(rows.get("m1")!.budget).toBe("$140 left · bids up to $128");
    expect(rows.get("m3")!.budget).toBe("$140 left · roster full");
    expect(view.opponents.note).toBe("An auction has no pick order, so there are no likely picks.");
    // Not an auction: no budget, and the usual note.
    const snake = buildView(demoState({ picksMade: 30 }), 7, NOW);
    expect(snake.opponents.rows.every((row) => row.budget === null)).toBe(true);
  });
});

describe("buildView: the player on the block", () => {
  const ENDS = NOW + 30_500;

  /** The auction with `a1` (worth $60, likely $48) up for bids: team 3 holds $10. */
  function up(change: Partial<AuctionBlock> = {}, state: DraftState = auctionState()): DraftState {
    const block = { playerId: "a1", bid: 10, bidderSlot: 3, nominatorSlot: 3, endsAt: ENDS };
    return { ...state, block: { block: { ...block, ...change }, at: 1 } };
  }

  function onBlock(state: DraftState, now = NOW) {
    return buildView(state, 7, now).advice.auction!.onBlock;
  }

  it("says how high to go on a player worth more than the bid", () => {
    const view = buildView(up(), 7, NOW);
    const team3 = view.teams.find((team) => team.slot === 3)!.name;
    expect(view.advice.auction!.onBlock).toEqual({
      playerId: "a1",
      injury: null,
      name: "Player a1",
      position: "RB",
      nflTeam: "KC",
      bidLine: `$10 by ${team3}`,
      bidBy: `by ${team3}`,
      secondsLeft: 31,
      verdict: "bid",
      headline: "Bid up to $60",
      detail: "Worth $60 to you · likely to go for $48",
      bidUpTo: 60,
      stranger: "A player not on our list",
      bid: 10,
      likelyPrice: 48,
    });
  });

  it.each([-20_000, 0, 5_000, 16_000, 30_000])(
    "counts on Sleeper's clock: this one %i ms off neither hides the card nor skews the count",
    (skew) => {
      // A bid just made at Sleeper's NOW, 10 s to raise; heard here 0.3 s later.
      const block = {
        playerId: "a1",
        bid: 10,
        bidderSlot: 3,
        nominatorSlot: 3,
        endsAt: NOW + 10_000,
      };
      const heardAt = NOW + skew + 300;
      const state = reduce(auctionState(), { kind: "block", news: { block, at: NOW }, heardAt });
      expect(onBlock(state, heardAt)).toMatchObject({ secondsLeft: 10, verdict: "bid" });
      // It goes when bidding has ended, by Sleeper's clock, and not before.
      expect(onBlock(state, heardAt + 10_000 + BLOCK_GRACE_MS)).not.toBeNull();
      expect(onBlock(state, heardAt + 10_001 + BLOCK_GRACE_MS)).toBeNull();
    },
  );

  it("says to let him go once the bid reaches the most to bid", () => {
    expect(onBlock(up({ bid: 59 }))).toMatchObject({ verdict: "bid", headline: "Bid up to $60" });
    expect(onBlock(up({ bid: 60 }))).toMatchObject({
      verdict: "letGo",
      headline: "Let go",
      detail: "Past the $60 he's worth to you",
      bidUpTo: 60,
      likelyPrice: 48,
    });
  });

  it("calls a team defense it, not he", () => {
    const def = (worth: number) =>
      auctionState({ options: [{ ...auctionOption("a1", worth, 1), position: "DEF" }] });
    expect(onBlock(up({ bid: 1 }, def(1)))).toMatchObject({
      detail: "Past the $1 it's worth to you",
    });
    expect(onBlock(up({ bid: 1 }, def(0)))).toMatchObject({
      detail: "No better than a free agent. You still need a DEF, and $2 is fine if you like it.",
    });
    expect(onBlock(up({ bidderSlot: 7 }, def(1)))).toMatchObject({
      detail: "Worth $1 to you: let it go if someone raises",
    });
  });

  it("knows when the person holds the high bid", () => {
    expect(onBlock(up({ bidderSlot: 7 }))).toMatchObject({
      verdict: "lead",
      headline: "You lead at $10",
      detail: "If someone raises, bid up to $60",
      bidLine: "$10 by you",
    });
    expect(onBlock(up({ bidderSlot: 7, bid: 60 }))).toMatchObject({
      verdict: "lead",
      detail: "Worth $60 to you: let him go if someone raises",
    });
  });

  it("holds the most to bid to what the team can bid now, not when the sheet was made", () => {
    const poorer = withLive(auctionState(), (live) => {
      live.snapshot.teams.find((team: any) => team.managerId === "m7").maxBid = 40;
    });
    expect(onBlock(up({}, poorer))).toMatchObject({
      verdict: "bid",
      headline: "Bid up to $40",
      detail: "Worth $60 to you, more than you can bid · likely to go for $48",
      bidUpTo: 40,
    });
    expect(onBlock(up({ bid: 45 }, poorer))).toMatchObject({
      verdict: "letGo",
      detail: "You can bid at most $40",
    });
  });

  it("drops the likely price once the bids have passed it", () => {
    const at = (bid: number) => onBlock(up({ playerId: "a1", bid, bidderSlot: 3 }))!.detail;
    expect(at(48)).toBe("Worth $60 to you · likely to go for $48");
    expect(at(49)).toBe("Worth $60 to you");
  });

  it("uses the row the server sent for a player who ranks past the list", () => {
    const row = auctionOption("zz", 7, 16);
    const sheet = auctionState({ onBlock: { ...row, name: "A.J. Brown", position: "WR" } });
    const view = onBlock(up({ playerId: "zz", bid: 1 }, sheet));
    expect(view).toMatchObject({
      name: "A.J. Brown",
      position: "WR",
      verdict: "bid",
      headline: "Bid up to $7",
      detail: "Worth $7 to you · likely to go for $16",
    });
    // The same row at or over his worth: let him go; when you lead: hold.
    expect(onBlock(up({ playerId: "zz", bid: 7 }, sheet))).toMatchObject({ verdict: "letGo" });
    expect(onBlock(up({ playerId: "zz", bid: 1, bidderSlot: 7 }, sheet))).toMatchObject({
      verdict: "lead",
    });
  });

  it("ignores a row sent for another player than the one up", () => {
    const sheet = auctionState({ onBlock: auctionOption("yy", 7, 16) });
    expect(onBlock(up({ playerId: "zz", bid: 1 }, sheet))).toMatchObject({ name: null });
  });

  it("gives no number for a player the server sent no row for", () => {
    const sheet = auctionState({ onBlock: null });
    expect(onBlock(up({ playerId: "zz", bid: 1 }, sheet))).toMatchObject({
      name: null,
      verdict: "letGo",
      headline: "No price for him",
      detail: "We have no projection for him, or we're still working it out",
      bidUpTo: null,
    });
    expect(onBlock(up({ playerId: "zz", bid: 1, bidderSlot: 7 }, sheet))).toMatchObject({
      verdict: "lead",
    });
  });

  it("from an older server (no field at all), raises while the bid is under the most he could be worth", () => {
    // The sheet's last player is worth $5: nobody off it is worth more.
    expect(onBlock(up({ playerId: "zz", bid: 1 }))).toMatchObject({
      name: null,
      verdict: "bid",
      headline: "Bid up to $5 at most",
      bidUpTo: 5,
    });
    expect(onBlock(up({ playerId: "zz", bid: 5 }))).toMatchObject({ verdict: "letGo" });
    // No more than the team can bid.
    const base = auctionState();
    const live = structuredClone(base.live!) as any;
    for (const team of live.snapshot.teams) team.maxBid = 3;
    expect(onBlock(up({ playerId: "zz", bid: 1 }, { ...base, live }))).toMatchObject({
      headline: "Bid up to $3 at most",
      bidUpTo: 3,
    });
  });

  describe("a player with no row, from a server that sends rows", () => {
    const spots = { QB: 1, DB: 1, IDP_FLEX: 1, BN: 2 };
    function card(
      onBlockRow: unknown,
      lead: boolean,
      slots: Record<string, number>,
      open: Record<string, number>,
    ) {
      const base = auctionState({ onBlock: onBlockRow });
      const live = structuredClone(base.live!) as any;
      Object.assign(live.snapshot.context.roster.slots, slots);
      for (const team of live.snapshot.teams) team.openSlots = open;
      const news = up({ playerId: "zz", bid: 3, bidderSlot: lead ? 7 : 1 }, { ...base, live });
      return onBlock(news)!;
    }
    const none = { verdict: "letGo", bidUpTo: null };

    it("says it is working out his price while the row is another player's", () => {
      const other = auctionOption("yy", 7, 16);
      expect(card(other, false, {}, {})).toMatchObject({
        ...none,
        stranger: "Next player up",
        headline: "Working out his price…",
        detail: "",
      });
      expect(card(other, true, {}, {})).toMatchObject({
        headline: "You lead at $3",
        detail: "Working out his price…",
        bidUpTo: null,
      });
    });

    it("says the same after a sale, while the sheet is from before it", () => {
      const base = auctionState({ onBlock: null });
      const live = structuredClone(base.live!);
      Object.assign(live.snapshot, { version: live.snapshot.version + 1 });
      expect(onBlock(up({ playerId: "zz", bid: 1 }, { ...base, live }))).toMatchObject({
        ...none,
        stranger: "Next player up",
        headline: "Working out his price…",
        detail: "",
      });
    });

    it("says a league with defenders doesn't rate him, and what is still needed", () => {
      expect(card(null, false, spots, { DB: 1, IDP_FLEX: 1 })).toMatchObject({
        ...none,
        stranger: "A player we don't rate",
        headline: "No price for him",
        detail: "We don't rate defenders. You still need a DB and an IDP.",
      });
      expect(card(null, true, spots, { DB: 2 })).toMatchObject({
        headline: "You lead at $3",
        detail: "No price for him. We don't rate defenders. You still need 2 DBs.",
      });
      expect(card(null, false, spots, { QB: 1 }).detail).toBe(
        "We don't rate defenders. Your defender spots are full.",
      );
    });

    it("keeps the usual words in any other league", () => {
      expect(card(null, true, {}, {})).toMatchObject({
        stranger: "A player not on our list",
        headline: "You lead at $3",
        detail: "No price for him. We have no projection for him, or we're still working it out",
      });
    });

    it("never says what he is worth or how high to bid", () => {
      for (const row of [null, auctionOption("yy", 7, 16)]) {
        for (const lead of [false, true]) {
          for (const [slots, open] of [
            [spots, { DB: 1 }],
            [spots, {}],
            [{}, { QB: 1 }],
          ] as const) {
            const said = card(row, lead, slots, open);
            expect(`${said.headline} ${said.detail}`).not.toMatch(
              /Worth|[Bb]id up to|adds nothing/,
            );
          }
        }
      }
    });

    it("says whom to put up once only defender spots are left", () => {
      const options = [auctionOption("a1", 0, 1)];
      const base = auctionState({ options, nominate: [] });
      const live = structuredClone(base.live!) as any;
      Object.assign(live.snapshot.context.roster.slots, spots);
      for (const team of live.snapshot.teams) {
        team.openSlots = { DB: 1, IDP_FLEX: 1 };
        team.rosterSpotsLeft = 2;
      }
      const words = (state: DraftState) => buildView(state, 7, NOW).advice.auction!.putUpWords;
      expect(words({ ...base, live })).toBe(
        "Put up a defender you want: you still need a DB and an IDP.",
      );
      for (const team of live.snapshot.teams) team.rosterSpotsLeft = 4;
      expect(words({ ...base, live })).toBeNull();
    });
  });

  it("says when a player adds nothing, or isn't on the sheet at all", () => {
    const sheet = auctionState({
      options: [auctionOption("a1", 60, 48), auctionOption("a9", 0, 1)],
    });
    expect(onBlock(up({ playerId: "a9", bid: 1 }, sheet))).toMatchObject({
      verdict: "letGo",
      headline: "No need to bid",
      detail: "No better than a free agent. You still need an RB, and $2 is fine if you like him.",
    });
    // The sheet's last player is worth $5, so anyone not on it is worth no more.
    expect(onBlock(up({ playerId: "zz" }))).toMatchObject({
      name: null,
      position: null,
      nflTeam: null,
      verdict: "letGo",
      headline: "Let go",
      detail: "Worth at most $5 to you",
      bidUpTo: null,
    });
    expect(onBlock(up({ playerId: "zz" }, sheet))).toMatchObject({
      detail: "He adds nothing to your team",
    });
    expect(onBlock(up({ playerId: "zz", bidderSlot: 7, bid: 1 }))).toMatchObject({
      verdict: "lead",
      headline: "You lead at $1",
    });
  });

  it("counts down, and drops the block once bidding is over or the player has sold", () => {
    expect(onBlock(up({ endsAt: null }))!.secondsLeft).toBeNull();
    expect(onBlock(up({ endsAt: NOW - BLOCK_GRACE_MS }))!.secondsLeft).toBe(0);
    expect(onBlock(up({ endsAt: NOW - BLOCK_GRACE_MS - 1 }))).toBeNull();
    const sold = withLive(up(), (live) => {
      live.snapshot.picks[0].player.playerKey = "sleeper:a1";
    });
    expect(onBlock(sold)).toBeNull();
    expect(onBlock({ ...up(), block: { block: null, at: 2 } })).toBeNull();
    expect(onBlock({ ...up(), block: null })).toBeNull();
  });

  it("names the bidder by the board when it can, and leaves it out when Sleeper doesn't say", () => {
    expect(onBlock(up({ bidderSlot: null }))!.bidLine).toBe("$10");
    expect(onBlock(up({ bidderSlot: 31 }))!.bidLine).toBe("$10 by Team 31");
  });
});

describe("buildView: a pick lands before the new advice does", () => {
  /** The board after `picksMade` picks, with advice and odds from a pick earlier,
   * whose best player was taken by the pick that just landed. */
  function landed() {
    const before = demoState({ picksMade: 29 });
    const best = before.advice!.advice.advice.options[0]!;
    return {
      best,
      state: withLive(before, (live) => {
        const next = demoSnapshot(demo({ picksMade: 30 }));
        const last = next.picks[29]!;
        live.snapshot = {
          ...next,
          picks: [
            ...next.picks.slice(0, 29),
            {
              ...last,
              player: {
                ...last.player,
                playerKey: best.playerId,
                platformId: best.playerId.replace("sleeper:", ""),
                name: best.name,
              },
            },
          ],
        };
      }),
    };
  }

  it("never offers the player that pick took, and measures the rest from the new best", () => {
    const { best, state } = landed();
    const old = state.advice!.advice.advice.options;
    const view = buildView(state, 7, NOW);
    expect(view.advice.fresh).toBe(false);
    expect(view.advice.best!.name).toBe(old[1]!.name);
    expect(view.advice.best!.name).not.toBe(best.name);
    const names = view.advice.others.map((row) => row.name);
    expect(names).not.toContain(best.name);
    expect(view.advice.others[0]!.rank).toBe(2);
    // "Behind the best" is now behind the new best.
    const shift = old[1]!.behindBest!;
    expect(view.advice.others[0]!.behind).toBeCloseTo(old[2]!.behindBest! - shift, 1);
    // The reasons compare the new best with the new runner-up.
    expect(view.advice.best!.reasons.join(" ")).not.toContain(best.name);
  });

  it("leaves him out of who lasts too, by the platform's id", () => {
    const { best, state } = landed();
    const view = buildView(state, 7, NOW);
    expect(view.odds.fresh).toBe(false);
    const ids = [best.playerId, best.playerId.replace("sleeper:", "")];
    expect(state.report!.players.some((player) => ids.includes(player.playerId))).toBe(true);
    expect(view.odds.rows.some((row) => ids.includes(row.playerId))).toBe(false);
    // A real server's report names players by the platform's bare id.
    const bare = {
      ...state,
      report: {
        ...state.report!,
        players: state.report!.players.map((player) => ({
          ...player,
          playerId: player.playerId.replace("sleeper:", ""),
        })),
      },
    };
    const rows = buildView(bare, 7, NOW).odds.rows;
    expect(rows.length).toBe(state.report!.players.length - 1);
    expect(rows.some((row) => ids.includes(row.playerId))).toBe(false);
  });

  it("keeps fresh advice exactly as the server sent it", () => {
    const state = demoState();
    const view = buildView(state, 7, NOW);
    expect(view.advice.fresh).toBe(true);
    const options = state.advice!.advice.advice.options;
    expect(view.advice.others.map((row) => row.behind)).toEqual(
      options.slice(1).map((option) => option.behindBest),
    );
  });

  it("drops a player just bought from a stale auction sheet", () => {
    const state = auctionState();
    const live = structuredClone(state.live!) as any;
    live.snapshot.version = (live.snapshot.version as number) + 1;
    live.snapshot.picks[0].player.playerKey = "sleeper:a1";
    const view = buildView({ ...state, live }, 7, NOW);
    expect(view.advice.fresh).toBe(false);
    expect(view.advice.auction!.rows.map((row) => row.name)).toEqual(["Player a2", "Player a3"]);
  });
});

describe("buildView: before the platform sets the draft order", () => {
  it("says why there is no team to choose, instead of asking for one", () => {
    const state = withLive(demoState(), (live) => {
      live.snapshot.context.slotToManagerId = {};
    });
    for (const slot of [null, 7]) {
      const view = buildView(state, slot, NOW);
      expect(view.teams).toEqual([]);
      expect(view.slotProblem).toBeNull();
      expect(view.advice.reason).toMatch(/^Sleeper hasn't set the draft order yet/);
      expect(view.odds.reason).toMatch(/^Sleeper hasn't set the draft order yet/);
    }
    const espn = withLive(state, (live) => {
      live.snapshot.context.platform = "espn";
    });
    expect(buildView(espn, null, NOW).advice.reason).toMatch(/^ESPN hasn't set/);
  });
});

describe("buildView: a stale answer on an ESPN draft", () => {
  it("drops a taken player by his Sleeper id, never by ESPN's", () => {
    // On ESPN a pick's platformId is ESPN's id; the key and the reports use Sleeper's.
    const state = demoState({ picksMade: 29 });
    const taken = state.report!.players[0]!;
    const sleeperId = taken.playerId.replace("sleeper:", "");
    const other = state.report!.players[1]!;
    const otherBare = other.playerId.replace("sleeper:", "");
    const espn = withLive(state, (live) => {
      live.snapshot.version = 30;
      live.snapshot.context.platform = "espn";
      live.snapshot.picks.push({
        ...live.snapshot.picks[0],
        pickNo: 30,
        // ESPN's id for him happens to equal another player's Sleeper id.
        player: {
          ...live.snapshot.picks[0].player,
          playerKey: `sleeper:${sleeperId}`,
          platformId: otherBare,
        },
      });
    });
    const bare = {
      ...espn,
      report: {
        ...espn.report!,
        players: espn.report!.players.map((player) => ({
          ...player,
          playerId: player.playerId.replace("sleeper:", ""),
        })),
      },
    };
    const rows = buildView(bare, 7, NOW).odds.rows.map((row) => row.playerId);
    expect(rows).not.toContain(sleeperId);
    expect(rows).toContain(otherBare);
  });
});

describe("buildView: a stale answer that the picks since have emptied", () => {
  it("waits for the new advice instead of saying nobody is left", () => {
    const state = demoState({ picksMade: 29 });
    const options = state.advice!.advice.advice.options;
    const gone = withLive(state, (live) => {
      live.snapshot.version = 99;
      live.snapshot.picks = options.map((option, i) => ({
        ...live.snapshot.picks[0],
        pickNo: 100 + i,
        player: { ...live.snapshot.picks[0].player, playerKey: option.playerId },
      }));
    });
    expect(buildView(gone, 7, NOW).advice).toMatchObject({
      status: "pending",
      reason: "Working out your options…",
    });
  });

  it("does the same for an auction sheet", () => {
    const state = auctionState({ options: [auctionOption("a1", 60, 48)] });
    const live = structuredClone(state.live!) as any;
    live.snapshot.version = (live.snapshot.version as number) + 1;
    live.snapshot.picks[0].player.playerKey = "sleeper:a1";
    expect(buildView({ ...state, live }, 7, NOW).advice).toMatchObject({
      status: "pending",
      reason: "Working out your options…",
    });
    // A fresh empty sheet still says nobody is left.
    expect(buildView(auctionState({ options: [] }), 7, NOW).advice.reason).toBe(
      "No players left to buy.",
    );
  });
});

describe("buildView: an ESPN player the server couldn't match", () => {
  it("drops him by his key only, never by his bare ESPN id", () => {
    const state = demoState({ picksMade: 29 });
    const other = state.report!.players[0]!;
    const otherBare = other.playerId.replace("sleeper:", "");
    const espn = withLive(state, (live) => {
      live.snapshot.version = 30;
      live.snapshot.context.platform = "espn";
      live.snapshot.picks.push({
        ...live.snapshot.picks[0],
        pickNo: 30,
        // Unmatched: keyed by ESPN's id, which equals another player's Sleeper id.
        player: {
          ...live.snapshot.picks[0].player,
          playerKey: `espn:${otherBare}`,
          platformId: otherBare,
        },
      });
    });
    const bare = {
      ...espn,
      report: {
        ...espn.report!,
        players: espn.report!.players.map((player) => ({
          ...player,
          playerId: player.playerId.replace("sleeper:", ""),
        })),
      },
    };
    expect(buildView(bare, 7, NOW).odds.rows.map((row) => row.playerId)).toContain(otherBare);
  });
});

describe("the countdown on a device with a wrong clock (#1216)", () => {
  // The server's true moment is NOW: 52 of the pick's 90 seconds are left.
  /** A state that heard the demo board `skew` ms off the server's clock (less than 0:
   * the device is slow), each message `delay` ms after it was sent. */
  function heard(skew: number, delays: readonly number[] = [0], stamped = true): DraftState {
    let state = reduce(EMPTY_STATE, { kind: "status", status: { phase: "open" } });
    for (const delay of delays) {
      for (const message of demoMessages(demo({ picksMade: 30 }))) {
        const sent =
          message.type === "live" && stamped
            ? { ...message, sentAt: new Date(NOW - delay).toISOString() }
            : message;
        state = reduce(state, { kind: "message", message: sent, heardAt: NOW + skew });
      }
    }
    return state;
  }

  const left = (state: DraftState, skew: number): number | null | undefined =>
    buildView(state, 7, NOW + skew).clock?.secondsLeft;

  it.each([-10_000, 60_000])("counts true with the device %i ms off", (skew) => {
    expect(left(heard(skew), skew)).toBe(52);
  });

  it("is not moved by one message delayed 5 s after quick ones", () => {
    expect(left(heard(0, [0, 0, 0, 5_000]), 0)).toBe(52);
  });

  it("without sentAt (an older server) counts from the device's clock, as before", () => {
    expect(left(heard(-10_000, [0], false), -10_000)).toBe(62);
  });
});
