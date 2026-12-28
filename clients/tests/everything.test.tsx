/** "Everything" (/app/all/): every page in one group, what fits the date, and the filter. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";

import { readPages } from "../scripts/pages.mjs";
import { ENTRIES, GROUPS, isNew, matching } from "../src/everything/entries";
import { EverythingApp } from "../src/everything/EverythingApp";
import { noteOpened, opened, OPENED_KEY } from "../src/everything/opened";
import { fitting, FITS } from "../src/everything/season";
import { LEAGUE_PLACES } from "../src/site/jump-list";
import { SeeAlso } from "../src/site/SeeAlso";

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
    for (const { hrefs } of FITS)
      for (const href of hrefs) expect(ENTRIES.map((e) => e.href)).toContain(href);
  });
});

describe("what fits the date", () => {
  it.each([
    ["2026-10-06T12:00", "/app/league/#waivers"], // Tuesday in the season
    ["2026-10-08T12:00", "/app/league/#lineup"], // Thursday
    ["2027-01-10T12:00", "/app/league/#recap"],
    ["2027-03-10T12:00", "/app/dynasty/"],
    ["2027-07-10T12:00", "/app/board/"],
    ["2027-08-20T12:00", "/app/"],
  ])("%s puts %s first", (day, first) => {
    expect(fitting(new Date(day))[0]).toBe(first);
  });

  it("is New for two weeks and no longer", () => {
    const entry = { ...ENTRIES[0]!, added: "2027-03-01" };
    expect(isNew(entry, new Date("2027-03-14T12:00"))).toBe(true);
    expect(isNew(entry, new Date("2027-03-15T12:00"))).toBe(false);
    expect(isNew(ENTRIES[0]!, new Date("2027-03-01T12:00"))).toBe(false);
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
    expect(matching("bench").map((e) => e.label)).toEqual(["Lineup regret"]);
    expect(within(screen.getByRole("region", { name: "Found" })).getAllByRole("link")).toHaveLength(
      1,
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
  it("names up to three of the same group and notes the page", () => {
    render(<SeeAlso address="/app/board/" />);
    const links = within(screen.getByRole("navigation", { name: "See also" })).getAllByRole("link");
    expect(links).toHaveLength(3);
    expect(links.map((a) => a.getAttribute("href"))).not.toContain("/app/board/");
    expect(localStorage.getItem(OPENED_KEY)).toContain("/app/board/");
  });

  it("is absent on a page Everything doesn't list", () => {
    render(<SeeAlso address="/app/privacy/" />);
    expect(screen.queryByRole("navigation")).toBeNull();
  });
});
