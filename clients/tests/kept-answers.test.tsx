/** The League pages open on the last visit's answer (league/kept.ts): shown at once with its
 * age, replaced by the new one, and never another person's, another week's or a failure. */
import { act, cleanup, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, WaiverAdvice } from "../src/core/api.gen";
import { keptAdvice, keptLineup, stillGoodAdvice, type Whose } from "../src/league/kept";
import { LAST_ANSWER_KEY } from "../src/league/last-answer";
import { Lineup } from "../src/league/Lineup";
import type { LeagueFetch } from "../src/league/load";
import { ThisWeekView } from "../src/league/ThisWeek";
import { WEEK_CSS } from "../src/league/week.styles";
import { accountMark, forgetAccountProbe, probeAccount } from "../src/site/account-probe";
import { clearSavedLeague } from "../src/site/saved-league";

const NOW = Date.parse("2026-12-27T15:50:00Z"); // Sunday, 9:50 AM Central
const HOUR = 3_600_000;
const LEAGUE = "1180208371531350016";

const LINEUP: LineupOut = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.5,
  oddsBest: 0.5,
  oddsIfTheyFix: null,
  pointsSet: 100,
  pointsBest: 100,
  weeklySource: "sleeper",
  opponentPoints: 100,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [],
  projectionsAt: new Date(NOW).toISOString(),
  rainPending: false,
};
const seat = (name: string): LineupOut["best"][number] => ({
  slot: "RB",
  player: {
    playerId: name,
    name,
    position: "RB",
    team: "ATL",
    injury: null,
    projected: 10,
    low: 3,
    high: 18,
    locked: false,
    rain: false,
    counted: null,
  },
});
const OLD: LineupOut = { ...LINEUP, best: [seat("Old Starter")] };
const NEW: LineupOut = { ...LINEUP, best: [seat("New Starter")] };

const KEY = "key-0123456789abcdef";
/** A device with the access key saved on it. */
function memory() {
  const saved = new Map([["ontheclock.dashboard.v1", JSON.stringify({ token: KEY })]]);
  return {
    getItem: (key: string) => saved.get(key) ?? null,
    setItem: (key: string, value: string) => void saved.set(key, value),
  };
}
const whose = (storage: Whose["storage"], over: Partial<Whose> = {}): Whose => ({
  storage,
  token: KEY,
  platform: "sleeper",
  leagueId: LEAGUE,
  username: "me",
  ...over,
});

beforeEach(() => vi.useFakeTimers({ now: NOW, toFake: ["setTimeout", "clearTimeout", "Date"] }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  forgetAccountProbe();
});

/** A Lineup page whose server answers when the test says so. */
function open(storage: Whose["storage"], over: Partial<Whose> = {}) {
  let answer: (status: number, body?: unknown) => void = () => undefined;
  let lose: () => void = () => undefined;
  const asked: string[] = [];
  const fetch: LeagueFetch = (url) => {
    asked.push(url);
    return new Promise((resolve, reject) => {
      answer = (status, body = {}) => resolve({ status, json: () => Promise.resolve(body) });
      lose = () => reject(new Error("offline"));
    });
  };
  const view = render(
    <Lineup
      {...whose(storage, over)}
      serverUrl="https://a.example"
      fetch={fetch}
      now={() => Date.now()}
    />,
  );
  const settle = (act_: () => void): Promise<void> =>
    act(async () => {
      act_();
      await vi.advanceTimersByTimeAsync(1);
    });
  return {
    asked,
    text: () => view.container.textContent ?? "",
    answer: (status: number, body?: unknown) => settle(() => answer(status, body)),
    lose: () => settle(() => lose()),
  };
}

function savedAt(at: number, lineup = OLD) {
  const storage = memory();
  keptLineup(whose(storage)).keep({ kind: "ok", lineup }, at);
  return storage;
}

describe("the Lineup page on a second visit", () => {
  it("opens on the last lineup with its age, then shows the new one", async () => {
    const page = open(savedAt(NOW - HOUR));
    expect(page.text()).toContain("Old Starter");
    expect(page.text()).toMatch(/Checking for newer news\. This is from \d+:50 [AP]M\./);
    expect(page.asked).toHaveLength(1);
    await page.answer(200, NEW);
    expect(page.text()).toContain("New Starter");
    expect(page.text()).not.toContain("Old Starter");
    // The line stays, now true of the new answer, so nothing under it moves.
    expect(page.text()).toMatch(/Up to date\. Checked at \d+:50 [AP]M\./);
  });

  it("after a change of tab, shows the lineup of a moment ago without a word, and asks again", async () => {
    const page = open(savedAt(NOW - 60_000));
    expect(page.text()).toContain("Old Starter");
    expect(page.text()).toContain("already has the most projected points");
    expect(page.text()).not.toContain("Checking");
    expect(page.asked).toHaveLength(1);
    await page.answer(200, NEW);
    expect(page.text()).toContain("New Starter");
    expect(page.text()).not.toContain("Up to date");
  });

  it("names the day when the last look was not today", () => {
    const page = open(savedAt(NOW - 20 * HOUR));
    expect(page.text()).toMatch(/This is from Sat \d/);
  });

  it("never calls an old lineup fine", async () => {
    const page = open(savedAt(NOW - HOUR));
    expect(page.text()).toContain("Nothing to change at the last check.");
    expect(page.text()).not.toContain("already has the most projected points");
    await page.answer(200, NEW);
    expect(page.text()).toContain("already has the most projected points");
  });

  it("keeps it, and says it can't connect, when the read is lost", async () => {
    const page = open(savedAt(NOW - HOUR));
    await page.lose();
    expect(page.text()).toContain("Old Starter");
    expect(screen.getByRole("alert").textContent).toMatch(
      /We can't connect right now\. This is your lineup check from \d+:50 [AP]M\. Injuries since then are not in it\./,
    );
  });

  it.each([
    [503, "Sleeper is unavailable", "We can't reach Sleeper right now."],
    [503, "something else", "We can't get a new check right now."],
    [500, undefined, "We can't get a new check right now."],
  ])("says what it knows after a %i (%s)", async (status, detail, why) => {
    const page = open(savedAt(NOW - HOUR));
    await page.answer(status, { detail });
    expect(page.text()).toContain("Old Starter");
    expect(screen.getByRole("alert").textContent).toContain(`${why} This is your lineup check`);
  });

  it("greys the odds until the new answer is in", async () => {
    const page = open(savedAt(NOW - HOUR));
    const greyed = () => document.querySelectorAll("[data-old]").length;
    expect(greyed()).toBe(2); // the matchup, and the changes under it
    await page.answer(503, { detail: "Sleeper is unavailable" });
    expect(greyed()).toBe(2);
    cleanup();
    const again = open(savedAt(NOW - HOUR));
    await again.answer(200, NEW);
    expect(greyed()).toBe(0);
  });

  it("drops it, and forgets it, when the league is gone", async () => {
    const storage = savedAt(NOW - HOUR);
    const page = open(storage);
    await page.answer(404);
    expect(page.text()).not.toContain("Old Starter");
    expect(keptLineup(whose(storage)).find(NOW)).toBeNull();
  });

  it("drops it when the server says the league can't be read by this person", async () => {
    const page = open(savedAt(NOW - HOUR));
    await page.answer(401);
    expect(page.text()).not.toContain("Old Starter");
  });

  it("doesn't look for pickups for a spot that was empty last time", async () => {
    const hole = { slot: "RB", player: null, reason: "empty", fix: null };
    const page = open(savedAt(NOW - HOUR, { ...OLD, holes: [hole] }));
    expect(page.asked.filter((url) => url.includes("/waivers"))).toEqual([]);
    expect(page.text()).toContain("Looking on waivers…");
    await page.answer(200, { ...NEW, holes: [hole] });
    expect(page.asked.filter((url) => url.includes("/waivers"))).toHaveLength(1);
  });

  it("opens on nothing from another week, a day ago, or a first visit", () => {
    expect(open(savedAt(NOW - 25 * HOUR)).text()).not.toContain("Old Starter");
    cleanup();
    vi.setSystemTime(Date.parse("2026-12-29T15:00:00Z")); // Tuesday: a new week of games
    expect(open(savedAt(Date.parse("2026-12-29T04:00:00Z"))).text()).not.toContain("Old Starter");
    cleanup();
    expect(open(memory()).text()).toContain("Working out your lineup…");
  });
});

describe("a page that opened before the server said who is signed in", () => {
  const EMAIL = "a@example.com";
  /** `/auth/me` answers when the test says so. */
  function late() {
    let say: (email: string) => void = () => undefined;
    vi.stubGlobal(
      "fetch",
      () =>
        new Promise((resolve) => {
          say = (email) =>
            resolve(new Response(JSON.stringify({ google: true, signedIn: true, email })));
        }),
    );
    forgetAccountProbe();
    return (email: string) =>
      act(async () => {
        say(email);
        await vi.advanceTimersByTimeAsync(1);
      });
  }
  /** What this browser kept for `EMAIL` an hour ago. */
  async function keptFor() {
    const storage = memory();
    const me = { google: true, signedIn: true, email: EMAIL };
    await probeAccount(() => Promise.resolve(new Response(JSON.stringify(me))));
    keptLineup(whose(storage, { token: "" })).keep({ kind: "ok", lineup: OLD }, NOW - HOUR);
    return storage;
  }
  afterEach(() => vi.unstubAllGlobals());

  it("shows the last lineup once it has, until the new one comes", async () => {
    const storage = await keptFor();
    const say = late();
    const page = open(storage, { token: "" });
    expect(page.text()).not.toContain("Old Starter");
    await say(EMAIL);
    expect(page.text()).toContain("Old Starter");
    expect(page.text()).toMatch(/Checking for newer news/);
    await page.answer(200, NEW);
    expect(page.text()).toContain("New Starter");
  });

  it("shows it in place of a lost read, and says so", async () => {
    const storage = await keptFor();
    const say = late();
    const page = open(storage, { token: "" });
    await page.lose();
    await say(EMAIL);
    expect(page.text()).toContain("Old Starter");
    expect(screen.getByRole("alert").textContent).toMatch(/^We can't connect right now\. This is /);
  });

  it("never shows it to another account", async () => {
    const storage = await keptFor();
    const say = late();
    const page = open(storage, { token: "" });
    await say("b@example.com");
    expect(page.text()).not.toContain("Old Starter");
  });

  it("keeps a new answer that came first", async () => {
    const storage = await keptFor();
    const say = late();
    const page = open(storage, { token: "" });
    await page.answer(200, NEW);
    await say(EMAIL);
    expect(page.text()).toContain("New Starter");
    expect(storage.getItem(LAST_ANSWER_KEY)).toContain("New Starter");
  });
});

describe("whose answer it is", () => {
  it("is found only with the same key, league, name and platform", () => {
    const storage = savedAt(NOW);
    const find = (over: Partial<Whose> = {}) => keptLineup(whose(storage, over)).find(NOW + 1);
    expect(find()?.savedAt).toBe(NOW);
    expect(find({ token: "another-key-0123456789" })).toBeNull();
    expect(find({ leagueId: "1" })).toBeNull();
    expect(find({ username: "you" })).toBeNull();
    expect(find({ platform: "espn", username: null })).toBeNull();
  });

  it("is not kept once the key has gone from the device: signed out in another tab", () => {
    const storage = savedAt(NOW);
    clearSavedLeague(storage);
    storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "" }));
    keptLineup(whose(storage)).keep({ kind: "ok", lineup: NEW }, NOW);
    const advice = { players: [] } as unknown as WaiverAdvice;
    keptAdvice(whose(storage)).keep({ kind: "ok", advice }, NOW);
    expect(storage.getItem(LAST_ANSWER_KEY)).toBeFalsy();
  });

  it("with a Google sign-in, waits for the server to say who is signed in", async () => {
    const storage = memory();
    const mine = keptLineup(whose(storage, { token: "" }));
    mine.keep({ kind: "ok", lineup: OLD }, NOW);
    expect(storage.getItem(LAST_ANSWER_KEY)).toBeNull();
    const signIn = async (email: string | null): Promise<void> => {
      forgetAccountProbe();
      const me = { google: true, signedIn: email !== null, email };
      await probeAccount(() => Promise.resolve(new Response(JSON.stringify(me))));
    };
    await signIn("a@example.com");
    mine.keep({ kind: "ok", lineup: OLD }, NOW);
    expect(storage.getItem(LAST_ANSWER_KEY)).not.toContain("a@example.com");
    expect(mine.find(NOW + 1)).not.toBeNull();
    await signIn("b@example.com");
    expect(mine.find(NOW + 1)).toBeNull();
    await signIn(null);
    expect(accountMark()).toBeNull();
    expect(mine.find(NOW + 1)).toBeNull();
  });

  it("is kept only when it is a good one", () => {
    const storage = memory();
    keptLineup(whose(storage)).keep({ kind: "problem", message: "no" }, NOW);
    keptAdvice(whose(storage)).keep({ kind: "stale", message: "old" }, NOW);
    expect(storage.getItem(LAST_ANSWER_KEY)).toBeNull();
  });
});

describe("a kept waiver answer", () => {
  const ADVICE = {
    week: 16,
    newsWindow: "Sunday",
    refreshSeconds: 60,
    lookAgain: new Date(NOW - HOUR).toISOString(),
  } as unknown as WaiverAdvice;

  it("drops what was only true then, and goes with its week", () => {
    const shown = stillGoodAdvice(ADVICE, NOW - 2 * HOUR, NOW);
    expect(shown).toMatchObject({ newsWindow: null, refreshSeconds: null, lookAgain: null });
    const ahead = { ...ADVICE, lookAgain: new Date(NOW + HOUR).toISOString() };
    expect(stillGoodAdvice(ahead, NOW, NOW)?.lookAgain).toBe(ahead.lookAgain);
    expect(stillGoodAdvice(ADVICE, NOW - 6 * 24 * HOUR, NOW)).toBeNull();
  });
});

describe("This week on a second visit", () => {
  const live = {
    known: true,
    unscored: false,
    ended: false,
    points: 7.1,
    opponentPoints: 0,
    left: 8,
    opponentLeft: 9,
  } as unknown as NonNullable<LineupOut["live"]>;
  const show = (kept: boolean) =>
    render(
      <ThisWeekView
        lineup={{ kind: "ok", lineup: { ...OLD, live } }}
        advice={null}
        platform="sleeper"
        kept={kept}
        notice={<p>This is from 9:00 AM.</p>}
        onOpen={() => undefined}
        onAgain={() => undefined}
        now={NOW}
      />,
    ).container;

  it("says the age above the scores, and calls none of them live", () => {
    const page = show(true);
    expect(page.querySelector(".otl-weekpage")?.firstElementChild?.textContent).toBe(
      "This is from 9:00 AM.",
    );
    const tag = page.querySelector(".otl-stage");
    // In its place, unseen and unread, so nothing moves when it is true again.
    expect(tag?.hasAttribute("data-held")).toBe(true);
    expect(tag?.getAttribute("aria-hidden")).toBe("true");
    expect(WEEK_CSS).toContain(".otl-stage[data-held] { visibility: hidden; }");
  });

  it("says Live again with the new answer", () => {
    expect(show(false).querySelector(".otl-stage")?.hasAttribute("data-held")).toBe(false);
  });
});
