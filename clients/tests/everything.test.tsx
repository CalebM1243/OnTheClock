/** "Everything" (/app/all/): every page in one group, what fits the date, and the filter. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import { readPages } from "../scripts/pages.mjs";
import { ENTRIES, GROUPS, isNew, matching } from "../src/everything/entries";
import { EverythingApp } from "../src/everything/EverythingApp";
import { noteOpened, opened, OPENED_KEY } from "../src/everything/opened";
import { fitting, FITS, groupsFor } from "../src/everything/season";
import { LEAGUE_PLACES } from "../src/site/jump-list";
import { LEAGUE_RELATED } from "../src/site/league-related-rows";
import { RELATED } from "../src/site/page-related-rows";
import { SeeAlso } from "../src/site/SeeAlso";
import { SIGNED_IN_NOTE } from "../src/site/signed-in-note";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const store = () => {
  const kept = new Map<string, string>();
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  };
};

describe("what is listed", () => {
  it("has every League tab and every page that says it belongs, each once, in a group", () => {
    const pages = readPages().filter((p) => p.everything !== null);
    expect(ENTRIES).toHaveLength(LEAGUE_PLACES.length + pages.length);
    for (const entry of ENTRIES) {
      expect(GROUPS, entry.label).toContain(entry.group);
      expect(entry.line, entry.label).toMatch(/\?$/);
    }
    expect(new Set(ENTRIES.map((e) => e.href)).size).toBe(ENTRIES.length);
  });

  it("links only to pages the build has", () => {
    for (const { href } of ENTRIES) {
      const folder = href.replace(/#.*$/, "").replace(/^\/app\//, "");
      expect(existsSync(resolve("src/dashboard", folder, "index.html")), href).toBe(true);
    }
    for (const href of FITS) expect(ENTRIES.map((e) => e.href)).toContain(href);
  });
});

describe("what fits the date", () => {
  it.each([
    ["2026-10-06T12:00", "/app/league/#waivers"], // Tuesday in the season
    ["2026-10-08T12:00", "/app/league/#lineup"], // Thursday
    ["2026-09-05T12:00", "/app/"], // the last draft weekend before the opening game
    ["2027-01-03T12:00", "/app/league/#lineup"], // title games: the season isn't over yet
    ["2027-01-10T12:00", "/app/nfl-playoffs/"],
    ["2027-02-14T12:00", "/app/nfl-playoffs/"], // the Super Bowl
    ["2027-03-10T12:00", "/app/dynasty/"],
    ["2027-07-10T12:00", "/app/board/"],
    ["2027-08-20T12:00", "/app/"],
  ])("%s puts %s first", (day, first) => {
    expect(fitting(new Date(day))[0]).toBe(first);
  });

  const DRAFT = "Getting ready to draft";
  const AFTER = "After the season";
  const summer = [
    "/app/board/",
    "/app/this-or-that/",
    "/app/strategies/",
    "/app/past-year/",
    "/app/who-is-it/",
  ];
  const july = [
    "/app/board/",
    "/app/practice/",
    "/app/scouting/",
    "/app/past-year/",
    "/app/who-is-it/",
  ];
  const august = [
    "/app/",
    "/app/board/",
    "/app/this-or-that/",
    "/app/practice/",
    "/app/cheatsheet/",
    "/app/scoring/",
  ];
  it.each([
    [5, summer, DRAFT],
    [6, summer, DRAFT],
    [7, july, DRAFT],
    [8, august, DRAFT],
  ])("month %i: its picks, and the draft's group first", (month, picks, first) => {
    const day = new Date(2027, month - 1, 15, 12);
    expect(fitting(day)).toEqual(picks);
    expect(picks.length).toBeLessThanOrEqual(6);
    expect(groupsFor(day, GROUPS, DRAFT, AFTER)[0]).toBe(first);
  });

  it.each([
    [1, AFTER],
    [2, AFTER],
    [3, AFTER],
    [4, AFTER],
    [9, "This week"],
    [10, "This week"],
    [11, "This week"],
    [12, "This week"],
  ])("month %i: %s first, the rest as listed", (month, first) => {
    const groups = groupsFor(new Date(2027, month - 1, 15, 12), GROUPS, DRAFT, AFTER);
    expect(groups).toEqual([first, ...GROUPS.filter((group) => group !== first)]);
  });

  it("turns from the draft to this week at the opening game, not on the first of September", () => {
    const first = (day: string) => groupsFor(new Date(day), GROUPS, DRAFT, AFTER)[0];
    expect(first("2027-09-08T12:00")).toBe(DRAFT);
    expect(first("2027-09-10T12:00")).toBe("This week");
    expect(first("2028-01-02T12:00")).toBe("This week");
  });

  it("offers the bracket, and no trades, in the fantasy playoffs", () => {
    const wednesday = fitting(new Date("2026-12-23T12:00"));
    expect(wednesday).toContain("/app/league/#odds");
    expect(wednesday).not.toContain("/app/league/#trade");
    expect(fitting(new Date("2026-11-18T12:00"))).toContain("/app/league/#trade");
  });

  it("is New for two weeks and no longer", () => {
    const entry = { ...ENTRIES[0]!, added: "2027-03-01" };
    expect(isNew(entry, new Date("2027-03-14T12:00"))).toBe(true);
    expect(isNew(entry, new Date("2027-03-15T12:00"))).toBe(false);
    expect(isNew(ENTRIES[0]!, new Date("2027-03-01T12:00"))).toBe(false);
  });
});

describe("the page in summer", () => {
  it("opens the draft's group and this week", () => {
    const { container } = render(
      <EverythingApp storage={store()} now={new Date("2027-08-20T12:00")} />,
    );
    const groups = [...container.querySelectorAll("details")];
    expect(groups[0]?.querySelector("h2")?.textContent).toBe("Getting ready to draft");
    expect(groups.map((g) => g.open)).toEqual(groups.map((_, at) => at < 2));
    expect(groups).toHaveLength(GROUPS.length);
  });
});

describe("the page", () => {
  const show = (storage = store()) =>
    render(<EverythingApp storage={storage} now={new Date("2026-10-08T12:00")} />);

  it("shows today's first, then the groups with the first two open", () => {
    const { container } = show();
    expect(screen.getByRole("region", { name: "Good for today" })).toBeTruthy();
    const groups = [...container.querySelectorAll("details")];
    expect(groups.map((g) => g.querySelector("h2")?.textContent)).toEqual([...GROUPS]);
    expect(groups.map((g) => g.open)).toEqual(GROUPS.map((_, at) => at < 2));
    expect(screen.queryByRole("region", { name: "Opened lately" })).toBeNull();
  });

  it.each([
    ["ontheclock.league.v1", JSON.stringify({ leagueId: "123456789012345678", username: "me" })],
    ["ontheclock.league.espn.v1", JSON.stringify({ leagueId: "42", name: "Ours" })],
  ])("asks for a league only while none is connected (%s)", (key, value) => {
    const note = "The League pages need your league connected.";
    expect(show().container.textContent).toContain(note);
    cleanup();
    const storage = store();
    storage.setItem(key, value);
    expect(show(storage).container.textContent).not.toContain(note);
  });

  it("filters as you type, and says when nothing fits", () => {
    show();
    const box = screen.getByRole("searchbox", { name: "Find a page" });
    fireEvent.input(box, { target: { value: "bench" } });
    expect(matching("bench").map((e) => e.label)).toEqual([
      "Lineup",
      "League rules",
      "Lineup regret",
    ]);
    expect(within(screen.getByRole("region", { name: "Found" })).getAllByRole("link")).toHaveLength(
      3,
    );
    fireEvent.input(box, { target: { value: "zzzz" } });
    expect(screen.getByRole("status").textContent).toContain("No page fits that");
  });

  it("keeps the pages opened lately, newest first", () => {
    const storage = store();
    noteOpened(storage, "/app/board/");
    noteOpened(storage, "/app/dynasty/");
    noteOpened(storage, "/app/board/");
    expect(opened(storage)).toEqual(["/app/board/", "/app/dynasty/"]);
    show(storage);
    const lately = screen.getByRole("region", { name: "Opened lately" });
    expect(within(lately).getAllByRole("link")).toHaveLength(2);
    storage.setItem(OPENED_KEY, "not json");
    expect(opened(storage)).toEqual([]);
  });
});

describe("see also", () => {
  const offered = (address: string) => {
    render(<SeeAlso address={address} />);
    const nav = screen.queryByRole("navigation", { name: "See also" });
    return nav === null
      ? []
      : within(nav)
          .getAllByRole("link")
          .map((a) => a.getAttribute("href"));
  };

  it("offers the pages chosen for this one and notes it as opened", () => {
    expect(offered("/app/board/")).toEqual(["/app/cheatsheet/", "/app/steady/", "/app/practice/"]);
    expect(localStorage.getItem(OPENED_KEY)).toContain("/app/board/");
  });

  it("offers what needs no account on the front page, and nothing to someone signed in", () => {
    expect(offered("/app/")).toEqual(["/app/host/", "/app/draft-order/", "/app/guide/"]);
    cleanup();
    localStorage.setItem(SIGNED_IN_NOTE, "1");
    expect(offered("/app/")).toEqual([]);
  });

  it("on League, follows the open tab and the time of year", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      const at = (day: string, view: string) => {
        cleanup();
        vi.setSystemTime(new Date(day));
        render(<SeeAlso address="/app/league/" view={view} />);
        return screen.getAllByRole("link").map((a) => a.getAttribute("href"));
      };
      expect(at("2026-11-15T12:00", "waivers")).toContain("/app/streamers/");
      expect(at("2026-11-15T12:00", "week")).toContain("/app/sunday-plan/");
      // No lineup to set in March, so nothing about setting one.
      expect(at("2027-03-15T12:00", "lineup")).toEqual([
        "/app/season/",
        "/app/yearbook/",
        "/app/career/",
      ]);
      // A page under More says its own, whatever the date.
      expect(at("2027-03-15T12:00", "draft")).toContain("/app/hindsight/");
    } finally {
      vi.useRealTimers();
    }
  });

  it("names only pages there are, on every League page", () => {
    const pages = new Set(RELATED.map(([href]) => href));
    // League pages are named by id (league-see-also.test.tsx); the rest by address.
    for (const [id, hrefs] of Object.entries(LEAGUE_RELATED))
      for (const href of hrefs.filter((h) => h.startsWith("/")))
        expect(pages.has(href), `${id}: ${href}`).toBe(true);
  });

  it("is absent where there is no page", () => {
    expect(offered("/app/nothing/")).toEqual([]);
  });
});

/** Pages no "See also" offers, each with why. */
const NEVER_OFFERED: Readonly<Record<string, string>> = {
  "/app/recap/": "opens only from a shared week's own link",
  "/app/try/": "behind the try_draft switch, off unless turned on: it would be a resting page",
  "/app/grade/": "behind the grade_draft switch, off unless turned on: it would be a resting page",
};
/** Pages for leagues that keep players: only each other offer them. */
const KEPT = ["/app/dynasty/", "/app/keepers/"];

describe("what each page offers (#2643)", () => {
  const pages = readPages();
  const addresses = pages.map((p) => p.address);

  it.each(pages.map((p) => [p.address, p] as const))("%s", (address, page) => {
    const related = page.related ?? [];
    expect([2, 3]).toContain(related.length);
    expect(new Set(related).size).toBe(related.length);
    expect(related).not.toContain(address);
    for (const other of related) expect(addresses).toContain(other);
    if (!KEPT.includes(address)) expect(related.filter((r) => KEPT.includes(r))).toEqual([]);
  });

  it("offers every page from some other one", () => {
    const offeredSomewhere = new Set(pages.flatMap((p) => p.related ?? []));
    const left = addresses.filter((a) => !offeredSomewhere.has(a) && !NEVER_OFFERED[a]);
    expect(left).toEqual([]);
  });
});
