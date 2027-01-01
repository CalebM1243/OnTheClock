import { addLeague, startOn } from "./more-tabs";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { WaiverAdvice } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { autoRefreshMs } from "../src/league/waiver-words";
import { trendWorth } from "../src/league/Waivers";
import { COUNT_KEY } from "../src/league/league-count";
import { DRAFTS_KEY } from "../src/league/draft-note";
import { AdviceView } from "../src/league/Waivers";
import {
  ageText,
  leagueIdFromInput,
  loadAdvice,
  loadChoice,
  loadEspnLeagues,
  loadPlatform,
  looksLikeAdvice,
  newsWindowText,
  saveChoice,
  validUsername,
  weeklySourceText,
  type LeagueFetch,
} from "../src/league/load";
import { espnSourceLine, isAveraged } from "../src/league/Waivers";
import { espnLeagueWasKnown, rememberEspnLeagues } from "../src/league/load";
import { NEEDS_HTTPS } from "../src/stats/load";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

afterEach(cleanup);

const TOKEN = "league-token-0123456789";

function markSeen(
  store: { getItem(k: string): string | null; setItem(k: string, v: string): void },
  token: string,
): void {
  rememberEspnLeagues(store, { kind: "ok", leagues: [{ id: "1" } as never] }, token);
}
const LEAGUE = "1180208371531350016";
const NOW = Date.parse("2026-10-14T18:00:00Z");

function player(id: string, name: string, extra: Partial<WaiverAdvice["roster"][0]> = {}) {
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

const ADVICE: WaiverAdvice = {
  played: [],
  lookAgain: null,
  guillotine: null,
  season: 2026,
  week: 6,
  budgetLeft: 74,
  projectionsAt: "2026-10-14T16:00:00Z",
  starters: ["1"],
  roster: [player("1", "Ann Starter"), player("2", "Ben Bench", { injury: "Out", team: null })],
  moves: [
    {
      add: player("9", "Cal Pickup", { position: "WR", updatedAt: "2026-10-14T15:00:00Z" }),
      drop: player("2", "Ben Bench", { team: null }),
      bid: 12,
      overLimit: null,
      weeksLeft: null,
      gain: 8.25,
      toIr: null,
      fromNextWeek: false,
      after: [],
      dropStarts: false,
      addable: null,
    },
  ],
  streams: [],
  linesAt: null,
  injuriesAt: null,
  hasDefenders: false,
  weeklySource: "sleeper",
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  keepsPlayers: false,
  trendingAt: "2026-10-14T17:30:00Z",
  newsWindow: null,
  refreshSeconds: null,
  alerts: [],
  irReturns: [],
  resting: [],
  trending: [
    {
      player: player("8", "Dee Hot", { position: "WR", updatedAt: "2026-10-14T17:48:00Z" }),
      adds: 12345,
      gain: 4.5,
      worthClaim: true,
      addable: null,
      overLimit: null,
      drop: player("2", "Ben Bench", { team: null }),
      toIr: null,
    },
    {
      player: player("7", "Eli Meh"),
      adds: 900,
      gain: 1.2,
      drop: null,
      toIr: null,
      worthClaim: false,
      addable: null,
      overLimit: null,
    },
    {
      player: player("6", "Fay No"),
      adds: 800,
      gain: 0,
      drop: null,
      toIr: null,
      worthClaim: false,
      addable: null,
      overLimit: null,
    },
  ],
};

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

/** The addresses the "Best free players" and "Players you follow" cards read, and an answer
 * with nobody in it. */
const FREE_READ = /\/(free|followed)(\?|$)/;
const NOBODY_FREE = {
  week: 6,
  weeks: 4,
  position: null,
  players: [],
  positions: [],
  projectionsAt: null,
};

function server(status = 200) {
  const calls: { url: string; auth: string | undefined }[] = [];
  const fetch: LeagueFetch = (url, init) => {
    const auth = init.headers.Authorization;
    // The free players card's own read, made with the page, is not one of the page's.
    if (FREE_READ.test(url)) return Promise.resolve(answer(200, NOBODY_FREE));
    calls.push({ url, auth });
    if (auth !== `Bearer ${TOKEN}`) return Promise.resolve(answer(401));
    return Promise.resolve(answer(status, status === 200 ? ADVICE : { detail: "no" }));
  };
  return { calls, fetch };
}

describe("league inputs", () => {
  it("reads a league id from a link or a number", () => {
    expect(leagueIdFromInput(` ${LEAGUE} `)).toBe(LEAGUE);
    expect(leagueIdFromInput(`https://sleeper.com/leagues/${LEAGUE}/team`)).toBe(LEAGUE);
    expect(leagueIdFromInput(`https://sleeper.com/leagues/${LEAGUE}`)).toBe(LEAGUE);
    expect(leagueIdFromInput("12345")).toBeNull();
    expect(leagueIdFromInput("../admin")).toBeNull();
    expect(leagueIdFromInput(`https://sleeper.com/leagues/${LEAGUE}x`)).toBeNull();
  });

  it("checks usernames", () => {
    expect(validUsername("CalebM_1243")).toBe(true);
    expect(validUsername("")).toBe(false);
    expect(validUsername("a b")).toBe(false);
    expect(validUsername("a/../b")).toBe(false);
  });

  it("remembers only valid choices", () => {
    const store = new Store();
    expect(loadChoice(store)).toBeNull();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    expect(loadChoice(store)).toEqual({ leagueId: LEAGUE, username: "someone" });
    store.setItem("ontheclock.league.v1", JSON.stringify({ leagueId: "1/2", username: "x" }));
    expect(loadChoice(store)).toBeNull();
    store.setItem("ontheclock.league.v1", "{not json");
    expect(loadChoice(store)).toBeNull();
    store.setItem("ontheclock.league.v1", JSON.stringify({ leagueId: LEAGUE, username: "a b" }));
    expect(loadChoice(store)).toBeNull();
  });

  it("says how old the projections are", () => {
    expect(ageText(null, NOW)).toBe("");
    expect(ageText("nonsense", NOW)).toBe("");
    expect(ageText("2026-10-14T17:48:00Z", NOW)).toBe("12 min old");
    expect(ageText("2026-10-14T15:00:00Z", NOW)).toBe("3 h old");
    expect(ageText("2026-10-14T19:00:00Z", NOW)).toBe("just now");
    expect(ageText("2026-10-12T19:00:00Z", NOW)).toBe("47 h old");
    expect(ageText("2026-10-12T18:00:00Z", NOW)).toBe("2 days old");
    expect(ageText("2026-08-13T18:00:00Z", NOW)).toBe("62 days old");
  });

  it("says what a trending player is worth to this roster", () => {
    const rest = { adds: 5, drop: null, toIr: null, overLimit: null, addable: null };
    const base = { player: player("1", "Ann"), ...rest };
    expect(trendWorth({ ...base, gain: -1, worthClaim: false })).toBe("");
    expect(trendWorth({ ...base, gain: 2, worthClaim: true })).toBe("+2.0 pts for you");
    expect(trendWorth({ ...base, gain: 2, worthClaim: true }, true)).toBe(
      "+2.0 pts for you, needs one more open spot",
    );
    // The server says whether it clears the floor; a rounded 2.0 may not.
    expect(trendWorth({ ...base, gain: 2, worthClaim: false })).toBe(
      "+2.0 pts for you over the next weeks. Not worth a claim yet",
    );
    expect(trendWorth({ ...base, gain: 2, worthClaim: false }, false, 4)).toBe(
      "+2.0 pts for you over the next 4 weeks. Not worth a claim yet",
    );
    expect(trendWorth({ ...base, gain: 2, worthClaim: false }, false, 1)).toBe(
      "+2.0 pts for you this week. Not worth a claim yet",
    );
    expect(trendWorth({ ...base, gain: 2, worthClaim: true, toIr: player("3", "Cy") })).toBe(
      "+2.0 pts for you, moving Cy to IR",
    );
  });
});

describe("loadAdvice", () => {
  it("asks for the league with the key and encodes the username", async () => {
    const { calls, fetch } = server();
    const loaded = await loadAdvice(fetch, "https://x.test", TOKEN, LEAGUE, " me ");
    expect(loaded).toEqual({ kind: "ok", advice: ADVICE });
    expect(calls).toEqual([
      {
        url: `https://x.test/api/v1/sleeper/leagues/${LEAGUE}/waivers?user=me`,
        auth: `Bearer ${TOKEN}`,
      },
    ]);
  });

  it("never sends the key over plain http to another computer", async () => {
    const { calls, fetch } = server();
    const loaded = await loadAdvice(fetch, "http://ontheclock.example", TOKEN, LEAGUE, "me");
    expect(calls[0]?.auth).toBeUndefined();
    expect(loaded).toEqual({ kind: "problem", message: NEEDS_HTTPS });
  });

  it.each([
    [404, "wasn't found"],
    [409, "no"],
    [429, "Too many"],
    [503, "503"],
  ])("explains a %i", async (status, text) => {
    const { fetch } = server(status);
    const loaded = await loadAdvice(fetch, "https://x.test", TOKEN, LEAGUE, "me");
    // A 409 is not a failure: calm, with a way to look again.
    expect(loaded.kind).toBe(status === 409 ? "stale" : "problem");
    expect(loaded.kind !== "ok" && loaded.kind !== "needs-key" && loaded.message).toContain(text);
  });

  it("refuses an answer of the wrong shape", async () => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, { week: "6" }));
    const loaded = await loadAdvice(fetch, "https://x.test", TOKEN, LEAGUE, "me");
    expect(loaded.kind).toBe("problem");
    expect(looksLikeAdvice(null)).toBe(false);
    expect(looksLikeAdvice(ADVICE)).toBe(true);
  });

  it("gives up after the timeout and never throws", async () => {
    const fetch: LeagueFetch = (_url, init) =>
      new Promise((_resolve, reject) => {
        init.signal?.addEventListener("abort", () => reject(new Error("aborted")));
      });
    const loaded = await loadAdvice(fetch, "https://x.test", TOKEN, LEAGUE, "me", 5);
    expect(loaded.kind).toBe("problem");
    const broken: LeagueFetch = () => Promise.reject(new Error("offline"));
    expect((await loadAdvice(broken, "https://x.test", "", LEAGUE, "me")).kind).toBe("problem");
  });
});

describe("LeagueApp", () => {
  function app(store: Store, fetch: LeagueFetch) {
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => NOW}
        tabHistory={startOn("waivers")}
      />,
    );
  }

  it("asks for a league first and loads nothing until then", () => {
    const { calls, fetch } = server();
    app(new Store(), fetch);
    expect(screen.getByLabelText("Your Sleeper username")).toBeTruthy();
    expect(screen.getByLabelText("Sleeper league link or number")).toBeTruthy();
    expect(calls).toEqual([]);
  });

  it("refuses a bad league or username without asking the server", () => {
    const { calls, fetch } = server();
    app(new Store(), fetch);
    fireEvent.input(screen.getByLabelText("Sleeper league link or number"), {
      target: { value: "not a league" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this league" }));
    expect(screen.getByRole("alert").textContent).toContain("league link");
    // A name that can't be one. With a league link it asks which team is theirs (team-pick).
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), {
      target: { value: "not a name" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    expect(screen.getByRole("alert").textContent).toContain("username");
    expect(calls).toEqual([]);
  });

  it("shows the remembered league's name on top, and the chooser only when asked", async () => {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    saveChoice(store, { leagueId: LEAGUE, username: "me", name: "Test league" });
    const { fetch } = server();
    app(store, fetch);
    expect(screen.getByText("Test league")).toBeTruthy();
    expect(screen.getByText("Sleeper · me")).toBeTruthy();
    expect(screen.queryByLabelText("Your Sleeper username")).toBeNull();
    const button = screen.getByRole("button", { name: "Switch league" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    await addLeague();
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByLabelText("Your Sleeper username")).toBeTruthy();
    expect(screen.getByLabelText("Sleeper league link or number")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^ESPN/ }));
    expect(screen.getByRole("button", { name: /^Sleeper/ })).toBeTruthy();
  });

  it("asks to sign in with the page's one card when Waivers' answer needs it", async () => {
    // The card notes the open tab for after the sign-in; a form inside the tab did not.
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "me", name: "Test league" });
    app(store, server().fetch);
    await screen.findByRole("heading", { name: "Sign in to see your league" });
    expect(screen.queryByRole("group", { name: "Section" })).toBeNull();
  });

  it("fades the edge of the section buttons while more are past it", async () => {
    const { fetch } = server();
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "me", name: "Test league" });
    app(store, fetch);
    const bar = screen.getByRole("group", { name: "Section" });
    const names = [...bar.querySelectorAll("button")].map((b) => b.textContent);
    expect(names).toEqual(["This week", "Lineup", "Waivers", "Trades", "More"]);
    Object.defineProperty(bar, "clientWidth", { value: 360, configurable: true });
    Object.defineProperty(bar, "scrollWidth", { value: 1300, configurable: true });
    for (const [left, more] of [
      [0, "right"],
      [400, "left right"],
      [940, "left"],
    ] as const) {
      bar.scrollLeft = left;
      fireEvent.scroll(bar);
      await waitFor(() => expect(bar.getAttribute("data-more")).toBe(more));
    }
  });

  it("asks for the key, then shows moves, roster and data age", async () => {
    const store = new Store();
    const { calls, fetch } = server();
    app(store, fetch);
    fireEvent.input(screen.getByLabelText("Sleeper league link or number"), {
      target: { value: `https://sleeper.com/leagues/${LEAGUE}/team` },
    });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), {
      target: { value: "me" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this league" }));
    await waitFor(() => screen.getByLabelText("Access key"));
    expect(loadChoice(store)).toEqual({ leagueId: LEAGUE, username: "me" });
    fireEvent.input(screen.getByLabelText("Access key"), { target: { value: TOKEN } });
    fireEvent.submit(screen.getByLabelText("Access key").closest("form")!);
    await waitFor(() => screen.getByText("Week 6 waiver moves"));
    expect(document.querySelector(".ots-about summary")?.textContent).toBe(
      "About these numbers · updated 2 h ago",
    );
    expect(screen.getByText("Waiver money (FAAB) left: $74.")).toBeTruthy();
    expect(screen.getByText("+8.3 pts")).toBeTruthy();
    expect(screen.getByText("Drop Ben Bench")).toBeTruthy();
    expect(screen.getByText(/^Bid \$12/)).toBeTruthy();
    expect(screen.getByText("Out", { selector: ".op-injury" })).toBeTruthy();
    expect(screen.queryByText("Start")).toBeNull();
    expect(screen.queryByText("Bench")).toBeNull();
    expect(screen.queryByRole("columnheader", { name: "Lineup" })).toBeNull();
    expect(screen.getByText("Trending on Sleeper, free in your league")).toBeTruthy();
    expect(screen.getByText("12,345").parentElement?.textContent).toBe("12,345 adds today");
    expect(
      screen.getByText(/The counts are Sleeper's, for the last 24 hours, 30 min old\./),
    ).toBeTruthy();
    expect(screen.getByText("+4.5 pts for you, dropping Ben Bench")).toBeTruthy();
    expect(
      screen.getByText("+1.2 pts for you over the next weeks. Not worth a claim yet"),
    ).toBeTruthy();
    expect(screen.queryByText("None of these would improve your lineup.")).toBeNull();
    const before = calls.length;
    // His name is a button, so the line is read whole from its paragraph.
    expect(
      screen.getByText(
        (_, at) =>
          at?.tagName === "P" && /^Sleeper's projection for .+: 3 h old\.$/.test(at.textContent),
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/injury news is checked/)).toBeNull(); // no news window
    expect(calls.at(-1)?.url).not.toContain("refresh");
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(calls.length).toBe(before + 1));
    expect(calls.at(-1)?.url).toContain("&refresh=true"); // Refresh asks for the newest news
  });

  it("loads the remembered league straight away and says when no move is worth it", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "me", name: "Test league" });
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    const fetch: LeagueFetch = () =>
      Promise.resolve(
        answer(200, {
          ...ADVICE,
          moves: [],
          projectionsAt: null,
          budgetLeft: null,
          trending: [],
          trendingAt: null,
        }),
      );
    app(store, fetch);
    await waitFor(() => screen.getByText(/No add beats your roster/));
    expect(screen.getByText("Projection age unknown.")).toBeTruthy();
    expect(screen.queryByText(/FAAB/)).toBeNull();
    expect(screen.queryByText(/Trending on Sleeper/)).toBeNull();
  });

  it("shows a problem with a way to try again", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "me", name: "Test league" });
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    const { calls, fetch } = server(404);
    app(store, fetch);
    await waitFor(() => screen.getByText("This league isn't here any more"));
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    // The league's state is asked once (the draft gate); the advice is asked twice.
    await waitFor(() =>
      expect(calls.filter((c) => !/\/(format|pictures)$/.test(c.url)).length).toBe(2),
    );
  });
});

describe("injured reserve", () => {
  const view = (advice: WaiverAdvice) => {
    render(<AdviceView advice={advice} now={NOW} onRefresh={() => undefined} />);
    return document.body.textContent;
  };
  const back = player("5", "Ira Back");
  const benched = player("2", "Ben Bench", { team: null });

  it("says what a doubtful player counts for, beside ESPN's number", () => {
    const hurt = player("7", "Quin Doubt", { injury: "Questionable", projected: 14, counted: 8.8 });
    const text = view({ ...ADVICE, roster: [hurt] });
    // The tag is printed once, beside the name, not again inside the counted note.
    expect(text).toContain("14.0 if he plays");
    expect(text).toContain("8.8");
    expect(text?.match(/Questionable/g)).toHaveLength(1);
    expect(text?.match(/14\.0/g)).toHaveLength(1);
    expect(text?.match(/8\.8/g)).toHaveLength(1);
  });

  it("says how to add a trending player only when he is worth a claim", () => {
    const row = (id: string, name: string, gain: number, worthClaim: boolean) => ({
      player: player(id, name),
      adds: 100,
      gain,
      worthClaim,
      addable: "now" as const,
      overLimit: null,
      drop: null,
      toIr: null,
    });
    const text = view({
      ...ADVICE,
      trending: [
        row("1", "Zed Zero", 0, false),
        row("2", "Sam Small", 0.4, false),
        row("3", "Walt Worth", 3, true),
      ],
    });
    expect(text).not.toContain("would improve your lineup"); // one of them does
    expect(text).toContain("+0.4 pts for you over the next weeks. Not worth a claim yet");
    expect(text).not.toContain("add Zed Zero now");
    expect(text).not.toContain("add Sam Small now");
    expect(text).toContain("Add Walt Worth now");
    expect(text).toContain("+3.0 pts for you");
  });

  it("says a trending player is suggested above when a move or stream has him", () => {
    const row = (p: ReturnType<typeof player>) => ({
      player: p,
      adds: 100,
      gain: 3,
      worthClaim: true,
      addable: "now" as const,
      overLimit: null,
      drop: null,
      toIr: null,
    });
    const inMove = ADVICE.moves[0]!.add;
    const stream = player("D", "Dee Fense", { position: "DEF" });
    const text = view({
      ...ADVICE,
      linesAt: "2026-10-14T16:00:00Z",
      streams: [
        {
          add: stream,
          addPoints: 9,
          current: null,
          currentPoints: 0,
          drop: null,
          needsDrop: false,
          bid: null,
          addable: null,
        },
      ],
      trending: [row(inMove), row(stream), row(player("L", "Lee Loose"))],
    });
    expect(text?.match(/Suggested above/g)).toHaveLength(2);
    expect(text).toContain("Add Lee Loose now");
    expect(text).not.toContain("add Cal Pickup now");
  });

  it("shows both numbers once, and the tag once, on a doubtful move and trending card", () => {
    const hurt = player("7", "Quin Doubt", { injury: "Questionable", projected: 14, counted: 8.8 });
    const text = view({
      ...ADVICE,
      moves: [{ ...ADVICE.moves[0]!, add: hurt }],
      trending: [{ ...ADVICE.trending[0]!, player: { ...hurt, playerId: "8" } }],
    });
    expect(text?.match(/8\.8 pts, 14\.0 if he plays/g)).toHaveLength(2);
    expect(text?.match(/Questionable/g)).toHaveLength(2);
  });

  it("shows a doubtful trending player's tag once", () => {
    const hurt = player("7", "Quin Doubt", { injury: "Questionable", projected: 14, counted: 8.8 });
    const text = view({
      ...ADVICE,
      trending: [{ ...ADVICE.trending[0]!, player: hurt }],
    });
    expect(text?.match(/Questionable/g)).toHaveLength(1);
  });

  it("still shows the moves of an answer with no irReturns", () => {
    const old = { ...ADVICE, irReturns: undefined } as unknown as typeof ADVICE;
    expect(view(old)).toContain(`Week ${ADVICE.week} waiver moves`);
  });

  it("says to take a player out of IR, and how room is made", () => {
    const text = view({
      ...ADVICE,
      irReturns: [{ player: back, drop: benched, toIr: null, noRoom: false }],
    });
    expect(text).toContain(`Move ${back.name} out of IR`);
    expect(text).toContain(`Drop ${benched.name} to make room.`);
  });

  it("just says to drop him when he is the one to cut", () => {
    const text = view({
      ...ADVICE,
      irReturns: [{ player: back, drop: back, toIr: null, noRoom: false }],
    });
    expect(text).toContain(`Drop ${back.name}. He may not stay in IR`);
    expect(text).not.toContain("out of IR");
  });

  it("prefers an IR slot to a drop, and says nothing about room when there is some", () => {
    const moved = view({
      ...ADVICE,
      irReturns: [{ player: back, drop: null, toIr: benched, noRoom: false }],
    });
    expect(moved).toContain(`Move ${benched.name} to IR to make room.`);
    cleanup();
    const open = view({
      ...ADVICE,
      irReturns: [{ player: back, drop: null, toIr: null, noRoom: false }],
    });
    expect(open).toContain("out of IR");
    expect(open).not.toContain("to make room");
  });

  it("says so when the roster is full and nobody can be dropped", () => {
    const stuck = { player: back, drop: null, toIr: null, noRoom: true };
    expect(view({ ...ADVICE, irReturns: [stuck] })).toContain("choose who goes yourself");
  });

  it("shows a move that sends someone to IR in place of a drop", () => {
    const [move] = ADVICE.moves;
    if (move === undefined) throw new Error("no move");
    const text = view({ ...ADVICE, moves: [{ ...move, drop: null, toIr: benched }] });
    expect(text).toContain(`Move ${benched.name} to IR`);
  });
});

describe("news windows", () => {
  const WINDOW = { ...ADVICE, newsWindow: "waiver run", refreshSeconds: 300 };

  it("says when news is checked often, and how often the page asks", () => {
    expect(newsWindowText(null, 300)).toBe("");
    expect(newsWindowText("waiver run", null)).toBe("");
    expect(newsWindowText("waiver run", 300)).toBe(
      "Waiver run soon: injury news is checked every 5 min while this page is open.",
    );
    expect(newsWindowText("game day", 20)).toBe(
      "Game day: injury news is checked every 1 min while this page is open.",
    );
    expect(autoRefreshMs(ADVICE)).toBeNull();
    expect(autoRefreshMs({ ...ADVICE, refreshSeconds: 300 })).toBeNull();
    expect(autoRefreshMs({ ...ADVICE, newsWindow: "game day" })).toBeNull();
    expect(autoRefreshMs(WINDOW)).toBe(300_000);
    expect(autoRefreshMs({ ...WINDOW, refreshSeconds: 5 })).toBe(60_000); // at most once a minute
  });

  it("asks for a refreshed answer only when told to", async () => {
    const { calls, fetch } = server();
    await loadAdvice(fetch, "https://x.test", TOKEN, LEAGUE, "me", undefined, true);
    expect(calls[0]?.url).toBe(
      `https://x.test/api/v1/sleeper/leagues/${LEAGUE}/waivers?user=me&refresh=true`,
    );
  });

  function visibility(state: "visible" | "hidden"): void {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  }

  afterEach(() => {
    vi.useRealTimers();
    visibility("visible");
  });

  function remembered(): Store {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "me", name: "Test league" });
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    store.setItem(COUNT_KEY, JSON.stringify({ n: 2, at: NOW })); // counted already
    store.setItem(DRAFTS_KEY, JSON.stringify({ at: NOW, drafts: [] })); // and no draft near
    return store;
  }

  it("checks the news on its own in a window, quietly and not while hidden", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const urls: string[] = [];
    let status = 200;
    const fetch: LeagueFetch = (url) => {
      // The draft gate's own read, the team pictures and the free players card aren't counted.
      if (FREE_READ.test(url)) return Promise.resolve(answer(200, NOBODY_FREE));
      if (!/\/(format|pictures)$/.test(url)) urls.push(url);
      return Promise.resolve(answer(status, WINDOW));
    };
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={remembered()}
        fetch={fetch}
        now={() => NOW}
        tabHistory={startOn("waivers")}
      />,
    );
    await vi.waitFor(() => screen.getByText(/Waiver run soon: injury news is checked every 5 min/));
    expect(urls).toHaveLength(1);
    visibility("hidden");
    await vi.advanceTimersByTimeAsync(300_000);
    expect(urls).toHaveLength(1); // a hidden page waits
    visibility("visible");
    status = 503;
    await vi.advanceTimersByTimeAsync(300_000);
    await vi.waitFor(() => expect(urls).toHaveLength(2));
    expect(urls[1]).not.toContain("refresh");
    expect(screen.getByText("Week 6 waiver moves")).toBeTruthy(); // a failed check keeps the page
    status = 200;
    await vi.advanceTimersByTimeAsync(300_000);
    await vi.waitFor(() => expect(urls).toHaveLength(3));
    expect(screen.getByText("Week 6 waiver moves")).toBeTruthy();
  });

  it("asks again every 5 minutes outside a window, while visible", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      // The draft gate's own read, the team pictures and the free players card aren't counted.
      if (FREE_READ.test(url)) return Promise.resolve(answer(200, NOBODY_FREE));
      if (!/\/(format|pictures)$/.test(url)) urls.push(url);
      return Promise.resolve(answer(200, ADVICE));
    };
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={remembered()}
        fetch={fetch}
        now={() => NOW}
        tabHistory={startOn("waivers")}
      />,
    );
    await vi.waitFor(() => screen.getByText("Week 6 waiver moves"));
    await vi.advanceTimersByTimeAsync(3_600_000);
    expect(urls).toHaveLength(12); // the first read, then one every 5 minutes (the hour's last is a hair late)
  });
});

describe("ESPN leagues", () => {
  const KEPT = [
    { leagueId: "1249989", season: 2026, readAt: "2026-10-14T17:50:00Z" },
    { leagueId: "1754697", season: 2026, readAt: "2026-10-14T12:00:00Z" },
  ];

  function espnServer(kept: unknown = KEPT) {
    const calls: string[] = [];
    const fetch: LeagueFetch = (url, init) => {
      calls.push(url);
      if (init.headers.Authorization !== `Bearer ${TOKEN}`) return Promise.resolve(answer(401));
      if (url.endsWith("/api/v1/espn/leagues")) return Promise.resolve(answer(200, kept));
      if (url.includes("/espn/leagues/1754697/")) return Promise.resolve(answer(404));
      return Promise.resolve(answer(200, ADVICE));
    };
    return { calls, fetch };
  }

  function espnApp(store: Store, fetch: LeagueFetch) {
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => NOW}
        tabHistory={startOn("waivers")}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /^ESPN/ }));
  }

  /** The same list from "Switch league", for someone already on ESPN: a first connection
   * that finds two leagues opens "Your leagues" instead. */
  async function espnSwitcher(store: Store, fetch: LeagueFetch) {
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    store.setItem("ontheclock.league.platform.v1", "espn");
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => NOW}
        tabHistory={startOn("waivers")}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Switch league" }));
  }

  it("lists the leagues the extension sent and shows the chosen one's moves", async () => {
    const store = new Store();
    const { calls, fetch } = espnServer();
    await espnSwitcher(store, fetch);
    fireEvent.click(await screen.findByRole("button", { name: /^ESPN league 1249989/ }));
    await waitFor(() => screen.getByText("Week 6 waiver moves"));
    expect(calls).toContain("https://x.test/api/v1/espn/leagues/1249989/waivers");
    expect(screen.getByText(/last time this league was open on ESPN/).textContent).toContain(
      "10 min old",
    );
    expect(store.getItem("ontheclock.league.platform.v1")).toBe("espn");
    expect(await screen.findByText("League 1249989 (2026)")).toBeTruthy(); // on top, in the bar
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    fireEvent.click(await screen.findByRole("button", { name: /^ESPN league 1754697/ }));
    await waitFor(() => screen.getByText(/We haven't read this league yet/));
    expect(screen.getByText("League 1754697 (2026)")).toBeTruthy();
    expect(store.getItem("ontheclock.league.espn.v1")).toBe("1754697");
  });

  it("calls an ESPN league by its own name once the practice copy has it", async () => {
    const { fetch } = espnServer();
    const named: LeagueFetch = (url, init) =>
      url.endsWith("/api/v1/practice/espn-leagues")
        ? Promise.resolve({
            status: 200,
            json: () =>
              Promise.resolve([
                { leagueId: "1249989", name: "Sunday League" },
                { leagueId: "1754697", name: "ESPN league 1754697" },
                { leagueId: 5, name: null },
                null,
              ]),
          })
        : fetch(url, init);
    await espnSwitcher(new Store(), named);
    fireEvent.click(await screen.findByRole("button", { name: /^Sunday League/ }));
    expect(await screen.findByText("Sunday League")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    expect(
      within(document.getElementById("otl-chooser")!).getByRole("button", {
        name: /^Sunday League/,
      }),
    ).toBeTruthy();
    // The stand-in name says no more than our own words, so those stay.
    expect(screen.getByRole("button", { name: /^ESPN league 1754697/ })).toBeTruthy();
  });

  it("lists a finished league whose waivers read is gone, so its tabs answer plainly", async () => {
    const over = "This league's season ended after week 17. The pages under More still work.";
    const finished = [
      { leagueId: "1249989", season: 2026, readAt: "2026-12-10T17:50:00Z", seasonOver: true },
    ];
    const fetch: LeagueFetch = (url) =>
      Promise.resolve(
        url.endsWith("/api/v1/espn/leagues")
          ? answer(200, finished)
          : answer(409, { detail: over }),
      );
    espnApp(new Store(), fetch);
    await waitFor(() => screen.getByText(over));
    expect(screen.queryByText(/open the league on ESPN on your computer/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Look again" })).toBeNull();
    expect(screen.queryByText("No ESPN league yet")).toBeNull();
    expect(screen.queryByRole("heading", { name: "It's been over a week" })).toBeNull();
  });

  it("explains how to send a league when there is none", async () => {
    const { fetch } = espnServer([]);
    espnApp(new Store(), fetch);
    await screen.findByText("Open your league on ESPN");
    expect(screen.getByRole("link", { name: "Get the extension" }).getAttribute("href")).toBe(
      "/app/extension/",
    );
    expect(screen.queryByRole("list", { name: "Your ESPN leagues" })).toBeNull();
  });

  it("says the read has expired when a league was known and its read is gone", async () => {
    const store = new Store();
    markSeen(store, TOKEN);
    const { fetch } = espnServer([]);
    espnApp(store, fetch);
    await waitFor(() => screen.getByRole("heading", { name: "It's been over a week" }));
    expect(screen.queryByText("No ESPN league yet")).toBeNull();
  });

  it("remembers that a league was listed, for the day its read expires", async () => {
    const store = new Store();
    await espnSwitcher(store, espnServer().fetch);
    await screen.findByRole("list", { name: "Your leagues" });
    await waitFor(() => expect(espnLeagueWasKnown(store, TOKEN)).toBe(true));
    expect(espnLeagueWasKnown(store, "another-account-key-000")).toBe(false);
  });

  it("does not tell another account in the same browser that its visit is old", async () => {
    const store = new Store();
    markSeen(store, "another-account-key-000");
    const { fetch } = espnServer([]);
    espnApp(store, fetch);
    await screen.findByText("Open your league on ESPN");
    expect(screen.queryByRole("heading", { name: "It's been over a week" })).toBeNull();
  });

  it("asks for the key, and refuses a list of the wrong shape", async () => {
    const store = new Store();
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={espnServer().fetch}
        now={() => NOW}
        tabHistory={startOn("waivers")}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /^ESPN/ }));
    await waitFor(() => screen.getByLabelText("Access key"));
    const odd = await loadEspnLeagues(
      espnServer([{ leagueId: "../x", season: 2026, readAt: "" }]).fetch,
      "https://x.test",
      TOKEN,
    );
    expect(odd.kind).toBe("problem");
    const ok = await loadEspnLeagues(espnServer().fetch, "https://x.test", TOKEN);
    expect(ok).toEqual({ kind: "ok", leagues: KEPT });
    const plain = await loadEspnLeagues(espnServer().fetch, "http://far.example", TOKEN);
    expect(plain).toEqual({ kind: "problem", message: NEEDS_HTTPS });
  });

  it("remembers the platform", () => {
    const store = new Store();
    expect(loadPlatform(store)).toBe("sleeper");
    store.setItem("ontheclock.league.platform.v1", "espn");
    expect(loadPlatform(store)).toBe("espn");
    store.setItem("ontheclock.league.platform.v1", "newsite");
    expect(loadPlatform(store)).toBe("sleeper");
  });
});

describe("where an ESPN league's answer comes from", () => {
  const now = Date.parse("2026-12-20T18:00:00Z");
  const readAt = "2026-12-17T03:12:00Z";

  it("names Sleeper's news and ESPN's read apart", () => {
    const line = espnSourceLine("2026-12-20T17:54:00Z", readAt, now);
    expect(line).toMatch(
      /^Injury news from Sleeper, 6 min ago\. Rosters and projections from ESPN/,
    );
    expect(line).toMatch(/(Wednesday|Thursday) \d{1,2}:12/);
  });

  it("says only how old ESPN's read is when there is no news", () => {
    expect(espnSourceLine(null, readAt, now)).toContain("open on ESPN with the extension (4 days");
    expect(espnSourceLine(undefined, readAt, now)).not.toContain("Sleeper");
  });
});

it("says when this week's numbers are not Sleeper's", () => {
  expect(weeklySourceText("sleeper")).toBe("");
  expect(weeklySourceText(undefined)).toBe("");
  render(<AdviceView advice={{ ...ADVICE, weeklySource: "own" }} now={0} onRefresh={() => {}} />);
  expect(document.body.textContent).toContain("haven't been compared with Sleeper's");
});

describe("whether this week's numbers are averaged", () => {
  it("is when a player on the roster, or one to add, has Sleeper's in it", () => {
    const plain = player("1", "A");
    const mixed = player("2", "B", { averaged: true });
    expect(isAveraged({ ...ADVICE, roster: [plain], moves: [] })).toBe(false);
    expect(isAveraged({ ...ADVICE, roster: [plain, mixed], moves: [] })).toBe(true);
    const move = { ...ADVICE.moves[0]!, add: mixed };
    expect(isAveraged({ ...ADVICE, roster: [plain], moves: [move] })).toBe(true);
  });
});

describe("how sure the waiver advice is", () => {
  const shown = async (advice: WaiverAdvice) => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "me" });
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, advice));
    const { container } = render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => NOW}
        tabHistory={startOn("waivers")}
      />,
    );
    await waitFor(() => screen.getByText(/Week 6 waiver moves/));
    return container;
  };

  it("says each thing once, all of it in the tab's one closed fold", async () => {
    const page = await shown(ADVICE);
    expect(page.querySelector(".otl-sure")?.textContent).toBe(
      "How sure: not proven to beat competitive managers.",
    );
    const folds = page.querySelectorAll("details.ots-about");
    expect(folds).toHaveLength(1);
    expect(folds[0]?.hasAttribute("open")).toBe(false);
    for (const words of [
      "How sure:",
      "Moves come from projected points",
      "This page never makes a claim for you.",
      "Points are the best lineup your roster can field",
    ]) {
      expect(page.textContent?.split(words)).toHaveLength(2);
      expect(folds[0]?.textContent).toContain(words);
    }
  });

  it("says once that no trending player helps, not on every row", async () => {
    const trending = ADVICE.trending.map((t) => ({ ...t, gain: 0, worthClaim: false }));
    const page = await shown({ ...ADVICE, moves: [], trending });
    expect(page.textContent?.split("None of these would improve your lineup.")).toHaveLength(2);
    expect(page.textContent).not.toContain("Wouldn't improve");
  });

  it("keeps 'tested on made-up leagues' for the late guillotine bid rule", async () => {
    const late = { ...ADVICE, moves: ADVICE.moves.map((m) => ({ ...m, weeksLeft: 4 })) };
    const page = await shown(late);
    expect(page.querySelector(".otl-sure")?.textContent).toContain("tested on made-up leagues");
  });
});

describe("an ESPN waiver read a week behind", () => {
  function espn(status: number) {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    store.setItem("ontheclock.league.platform.v1", "espn");
    const fetch: LeagueFetch = (url) =>
      Promise.resolve(
        url.endsWith("/api/v1/espn/leagues")
          ? answer(200, [{ leagueId: "1249989", season: 2026, readAt: "2026-10-14T17:50:00Z" }])
          : answer(status, { detail: "x" }),
      );
    return render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => NOW}
        tabHistory={startOn("waivers")}
      />,
    );
  }

  it("is plain text with a quiet Look again button, not an alert", async () => {
    const { container } = espn(409);
    await waitFor(() => screen.getByRole("heading", { name: "A new week has started" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(container.querySelector(".otd-problem")).toBeNull();
    const open = screen.getByRole("link", { name: "Open my league on ESPN" });
    expect(open.getAttribute("href")).toContain("leagueId=1249989");
    expect(screen.getByRole("button", { name: "Look again" })).toBeTruthy();
  });

  it("a server error is still an alert", async () => {
    espn(500);
    await waitFor(() => screen.getByRole("alert"));
    expect(screen.queryByText("A new week has started")).toBeNull();
  });
});
