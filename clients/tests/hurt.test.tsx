/** "Who is hurt" (issue #2078): the groups, the words and the fetch. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { HurtOut, HurtPlayerOut } from "../src/core/api.gen";
import { HurtView } from "../src/league/Hurt";
import { loadHurt } from "../src/league/hurt-load";
import {
  ageWords,
  handcuffWords,
  NOBODY,
  outStarter,
  tagOf,
  whenWords,
} from "../src/league/hurt-words";
import type { LeagueFetch } from "../src/league/load";
import { CREDIT, shortDays } from "../src/core/practice-marks";
import { Practice } from "../src/player/Practice";

afterEach(cleanup);

const NOW = Date.parse("2026-11-06T18:00:00Z");

const player = (over: Partial<HurtPlayerOut>): HurtPlayerOut => ({
  playerId: "p1",
  name: "Al Arm",
  position: "QB",
  team: "BUF",
  injury: "Questionable",
  bodyPart: null,
  group: "mine",
  owner: null,
  starter: false,
  kickoff: "2026-11-08T18:00:00Z",
  played: false,
  bye: false,
  handcuff: null,
  ...over,
});

const FOUND: HurtOut = {
  week: 9,
  readAt: "2026-11-06T16:00:00Z",
  espnReadAt: null,
  opponent: "Rex",
  players: [
    player({ playerId: "a", name: "Al Arm", injury: "Out", starter: true, bodyPart: "Knee" }),
    player({ playerId: "b", name: "Bo Back", position: "RB", group: "opponent", owner: "Rex" }),
    player({ playerId: "c", name: "Cy Catch", position: "WR", group: "free", injury: "Sus" }),
  ],
};

const answer =
  (status: number, body: unknown): LeagueFetch =>
  () =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });

describe("the words", () => {
  it("uses the site's tags, and the league site's word where there is none", () => {
    expect(tagOf(player({ injury: "Sus" }))).toBe("Suspended");
    expect(tagOf(player({ injury: "NA" }))).toBe("NA");
  });

  it("says when he plays, or that he has", () => {
    expect(whenWords(player({}), NOW)).toMatch(/^Kicks off Sunday /);
    expect(whenWords(player({ played: true }), NOW)).toBe("Played");
    expect(whenWords(player({ bye: true, kickoff: null }), NOW)).toBe("Bye");
    expect(whenWords(player({ kickoff: null }), NOW)).toBeNull();
    expect(whenWords(player({ kickoff: "2026-11-06T17:00:00Z" }), NOW)).toBe("Game has started");
  });

  it("counts only your starters who won't play", () => {
    expect(outStarter(player({ starter: true, injury: "Out" }))).toBe(true);
    expect(outStarter(player({ starter: true }))).toBe(false);
    expect(outStarter(player({ starter: true, injury: "Out", played: true }))).toBe(false);
    expect(outStarter(player({ injury: "IR" }))).toBe(false);
  });

  it("names the backup and who has him", () => {
    const with_ = (status: "yours" | "taken" | "free", owner: string | null) =>
      handcuffWords(player({ handcuff: { name: "Dee", status, owner } }));
    expect(with_("yours", null)).toBe("Backup: Dee (yours)");
    expect(with_("free", null)).toBe("Backup: Dee (free)");
    expect(with_("taken", "Rex")).toBe("Backup: Dee (Rex)");
    expect(handcuffWords(player({}))).toBeNull();
  });

  it("says how old the list is", () => {
    expect(ageWords(FOUND, NOW)).toBe("Statuses read 2h ago. A change since then may not show.");
    const espn = { ...FOUND, espnReadAt: "2026-11-06T17:30:00Z", readAt: null };
    expect(ageWords(espn, NOW)).toBe(
      "ESPN league read just now. A change since then may not show.",
    );
  });
});

describe("the page", () => {
  const titles = (): string[] =>
    screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent ?? "");

  it("groups in order, names the opponent, and leads to Lineup", () => {
    let opened = 0;
    render(<HurtView found={FOUND} now={NOW} onLineup={() => (opened += 1)} />);
    expect(titles()).toEqual(["On your team", "This week's opponent: Rex", "Free"]);
    // The page's title is not said again; focus lands on the part named after it (#3080).
    expect(screen.queryByRole("heading", { name: "Who is hurt" })).toBeNull();
    const part = screen.getByRole("region", { name: "Who is hurt" });
    expect(part.hasAttribute("data-page-heading")).toBe(true);
    expect(screen.getByText("BUF · QB · Knee")).toBeTruthy();
    const report = screen.getByRole("link", { name: /^Practice report/ });
    expect(report.getAttribute("href")).toBe("/app/injuries/");
    fireEvent.click(screen.getByRole("button", { name: "Go to Lineup" }));
    expect(opened).toBe(1);
  });

  it("filters by position and drops empty groups, the opponent's included", () => {
    render(<HurtView found={{ ...FOUND, opponent: null }} now={NOW} />);
    fireEvent.click(
      within(screen.getByRole("group", { name: "Position" })).getByRole("button", { name: "WR" }),
    );
    expect(titles()).toEqual(["Free"]);
    expect(screen.queryByRole("button", { name: "Go to Lineup" })).toBeNull();
  });

  it("is one calm line when nobody is hurt", () => {
    render(<HurtView found={{ ...FOUND, players: [] }} now={NOW} />);
    expect(screen.getByText(NOBODY)).toBeTruthy();
    expect(screen.queryByRole("group")).toBeNull();
  });
});

describe("the fetch", () => {
  const load = (fetch: LeagueFetch, platform: "sleeper" | "espn" = "sleeper") =>
    loadHurt(fetch, "https://s", "t", platform, "1", "me you");

  it("names the person for a Sleeper league only", async () => {
    const asked: string[] = [];
    const see: LeagueFetch = (url, init) => {
      asked.push(url);
      return answer(200, FOUND)(url, init);
    };
    expect((await load(see)).kind).toBe("ok");
    await load(see, "espn");
    expect(asked[0]).toContain("/sleeper/leagues/1/hurt?user=me%20you");
    expect(asked[1]).toMatch(/\/espn\/leagues\/1\/hurt$/);
  });

  it("refuses an answer that isn't the list", async () => {
    expect((await load(answer(200, {}))).kind).toBe("problem");
  });
});

const LINE = {
  published: "2026-11-06T07:01:00Z",
  days: [
    { day: "2026-11-04", mark: "none" },
    { day: "2026-11-05", mark: "limited" },
    { day: "2026-11-06", mark: "later" },
  ],
} as const;

describe("practice days", () => {
  it("names the days read, leaving off the ones to come", () => {
    expect(shortDays(LINE)).toBe("Wed no, Thu limited");
    expect(shortDays(undefined)).toBe("");
    expect(shortDays({ ...LINE, days: [{ day: "2026-11-04", mark: "unknown" }] })).toBe(
      "Wed not known",
    );
  });

  it("shows them on a row with nflverse's credit, and nothing without", () => {
    const { container, rerender } = render(
      <HurtView found={{ ...FOUND, players: [player({ practice: LINE })] }} now={NOW} />,
    );
    expect(container.textContent).toContain("Practice: Wed ○ No practice, Thu ◐ Limited");
    expect(screen.getByText(CREDIT)).toBeTruthy();
    rerender(<HurtView found={FOUND} now={NOW} />);
    expect(screen.queryByText(CREDIT)).toBeNull();
  });

  it("links the player view's line to his club's game", () => {
    render(<Practice line={LINE} team="BUF" />);
    const link = screen.getByRole("link", { name: "Practice: Wed no, Thu limited" });
    expect(link.getAttribute("href")).toBe("/app/injuries/#club-BUF");
    cleanup();
    const { container } = render(<Practice line={undefined} team="BUF" />);
    expect(container.textContent).toBe("");
  });
});
