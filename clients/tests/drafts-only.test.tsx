import { cleanup, render, screen } from "@testing-library/preact";
import { act } from "preact/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import { isSeasonOn, openingThursday } from "../src/league/kickoff";
import { parseDeepLink } from "../src/league/deep-link";
import { rememberOver } from "../src/league/over-leagues";
import { draftAhead, DraftsOnly, tabAddress } from "../src/site/DraftsOnly";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";
import { rememberFacts } from "../src/site/ready";

const DAY = 86_400_000;
const at = (date: string): number => Date.parse(`${date}T18:00:00Z`);
const SUNDAY = at("2026-10-04");

function store(seed: Record<string, string> = {}) {
  const map = new Map(Object.entries(seed));
  return {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
    removeItem: (k: string) => void map.delete(k),
  };
}

const sleeper: LeagueSetup = {
  ...DEFAULT_SETUP,
  source: { kind: "sleeper", id: "1000000000000000111" },
};
const espn: LeagueSetup = { ...DEFAULT_SETUP, source: { kind: "espn", id: "222" } };

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function shown(setup: LeagueSetup, now: number, storage = store()) {
  vi.useFakeTimers();
  vi.setSystemTime(now);
  const view = render(<DraftsOnly setup={setup} storage={storage} />);
  return view.container.textContent;
}

describe("when the season is on", () => {
  it("runs from the opening game until fantasy seasons are over", () => {
    const opening = openingThursday(2026);
    expect(isSeasonOn(opening - DAY)).toBe(false);
    expect(isSeasonOn(opening)).toBe(true);
    expect(isSeasonOn(SUNDAY)).toBe(true);
    expect(isSeasonOn(at("2027-01-03"))).toBe(true);
    expect(isSeasonOn(at("2027-01-20"))).toBe(false);
    expect(isSeasonOn(at("2027-05-01"))).toBe(false);
    expect(isSeasonOn(openingThursday(2027) - DAY)).toBe(false);
  });
});

describe("the line on the draft prep pages", () => {
  const LINE = "These pages are for drafts. For this week, see Lineup and Waivers.";

  it("shows on a Sunday in October, with or without a league", () => {
    expect(shown(DEFAULT_SETUP, SUNDAY)).toBe(LINE);
    cleanup();
    expect(shown(sleeper, SUNDAY)).toBe(LINE);
    expect(screen.getByRole("link", { name: "Lineup" }).getAttribute("href")).toBe(
      "/app/league/#lineup/sleeper/1000000000000000111",
    );
  });

  it("is left out the day before the opening game and in late January", () => {
    expect(shown(DEFAULT_SETUP, openingThursday(2026) - DAY)).toBe("");
    cleanup();
    expect(shown(DEFAULT_SETUP, at("2027-01-20"))).toBe("");
  });

  it("is left out for a league that hasn't drafted, even in week 2", () => {
    const storage = store();
    rememberFacts(storage, "sleeper:1000000000000000111", {
      dateMs: SUNDAY + 3 * DAY,
      readAt: SUNDAY - DAY,
      drafted: false,
    });
    expect(shown(sleeper, SUNDAY, storage)).toBe("");
  });

  it("goes by what is kept of the draft", () => {
    const facts = (dateMs: number | null, readAt: number, drafted: boolean) => {
      const storage = store();
      rememberFacts(storage, "espn:222", { dateMs, readAt, drafted });
      return draftAhead(storage, espn.source, SUNDAY);
    };
    expect(facts(null, SUNDAY - DAY, false)).toBe(true);
    expect(facts(SUNDAY + DAY, SUNDAY - DAY, true)).toBe(true); // this year's, rosters kept
    expect(facts(SUNDAY - 30 * DAY, SUNDAY - DAY, true)).toBe(false);
    // Read before a draft day now long gone: not known, so counted as drafted.
    expect(facts(SUNDAY - 30 * DAY, SUNDAY - 40 * DAY, false)).toBe(false);
    // Read after it, and still not drafted.
    expect(facts(SUNDAY - 30 * DAY, SUNDAY - DAY, false)).toBe(true);
    expect(draftAhead(store(), espn.source, SUNDAY)).toBe(false);
    expect(draftAhead(store(), DEFAULT_SETUP.source, SUNDAY)).toBe(false);
  });

  it("goes away when a read on the page finds the draft still to come", () => {
    const storage = store();
    expect(shown(sleeper, SUNDAY, storage)).toBe(LINE);
    void act(() => {
      rememberFacts(storage, "sleeper:1000000000000000111", {
        dateMs: null,
        readAt: SUNDAY,
        drafted: false,
      });
    });
    expect(document.body.textContent).toBe("");
  });

  it("points a finished league to its recap, and another one to its week (#3006)", () => {
    const storage = store();
    rememberOver({ storage, platform: "sleeper" }, "1000000000000000111");
    expect(shown(sleeper, SUNDAY, storage)).toBe("Your season is over. See the season recap.");
    expect(screen.getByRole("link", { name: "See the season recap" }).getAttribute("href")).toBe(
      "/app/league/#recap/sleeper/1000000000000000111",
    );
    cleanup();
    expect(shown(espn, SUNDAY, storage)).toBe(LINE);
    cleanup();
    expect(shown(DEFAULT_SETUP, SUNDAY, storage)).toBe(LINE);
    expect(parseDeepLink("#recap/espn/222")).toMatchObject({ tab: "recap", leagueId: "222" });
  });

  it("links to the chosen league's own tab", () => {
    const storage = store({ "ontheclock.keepers.sleeperUser.v1": "casey_plays" });
    const address = tabAddress("waivers", storage, sleeper.source);
    expect(address).toBe("/app/league/#waivers/sleeper/1000000000000000111/casey_plays");
    expect(parseDeepLink(address.slice(address.indexOf("#")))).toMatchObject({
      tab: "waivers",
      leagueId: "1000000000000000111",
      username: "casey_plays",
    });
    expect(tabAddress("lineup", store(), espn.source)).toBe("/app/league/#lineup/espn/222");
    expect(tabAddress("lineup", store(), DEFAULT_SETUP.source)).toBe("/app/league/#lineup");
  });
});
